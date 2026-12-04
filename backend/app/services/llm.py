"""Structured-output LLM calls.

generate(system, prompt, schema) returns a validated Pydantic object plus which model
answered and how long it took (both go into the audit row). The primary model is tried
first; on timeout, overload (503), rate limit (429) or invalid JSON it falls back.

Provider "fake" is a deterministic offline stand-in so tests never touch the network.
"""
import re
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from typing import Generic, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from app.config import settings
from app.services.tracing import observe

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    pass


# ---- usage accounting (for cost per grievance in eval/) ----
_usage_lock = threading.Lock()
_usage = {"calls": 0, "failed_attempts": 0, "input_tokens": 0, "output_tokens": 0, "by_model": {}}


def record_usage(model: str, input_tokens: int, output_tokens: int, ok: bool = True) -> None:
    with _usage_lock:
        if ok:
            _usage["calls"] += 1
            _usage["input_tokens"] += input_tokens
            _usage["output_tokens"] += output_tokens
            m = _usage["by_model"].setdefault(model, {"calls": 0, "input_tokens": 0, "output_tokens": 0})
            m["calls"] += 1
            m["input_tokens"] += input_tokens
            m["output_tokens"] += output_tokens
        else:
            _usage["failed_attempts"] += 1


def usage_snapshot() -> dict:
    import copy

    with _usage_lock:
        return copy.deepcopy(_usage)


@dataclass
class LLMResult(Generic[T]):
    data: T
    model: str
    latency_ms: int


class LLM(Protocol):
    def generate(self, *, system: str, prompt: str, schema: type[T], task: str,
                 media: tuple[bytes, str] | None = None) -> LLMResult[T]: ...


class GeminiLLM:
    def __init__(self, api_key: str, models: list[str], timeout_s: float):
        from google import genai
        from google.genai import types

        if not api_key:
            raise LLMError("GOOGLE_API_KEY is not set (backend/.env)")
        self._types = types
        # SDK retries off: our own loop does one short retry per model, then fails over (bounded latency).
        self._client = genai.Client(api_key=api_key, http_options=types.HttpOptions(
            timeout=int(timeout_s * 1000), retry_options=types.HttpRetryOptions(attempts=1)))
        self.models = [m for m in models if m]

    def generate(self, *, system: str, prompt: str, schema: type[T], task: str,
                 media: tuple[bytes, str] | None = None) -> LLMResult[T]:
        """media = (bytes, mime_type), e.g. a WAV recording for transcription. The trace records only
        its type and size, never the audio itself."""
        errors = []
        contents = [self._types.Part.from_bytes(data=media[0], mime_type=media[1]), prompt] if media else prompt
        traced_input = {"system": system, "prompt": prompt,
                        **({"media": f"{media[1]}, {len(media[0]) // 1024} KB (not traced)"} if media else {})}
        for model in self.models:
            for attempt in range(2):  # one short retry per model on "busy" / rate-limit errors
                start = time.perf_counter()
                with observe(f"gemini:{task}", as_type="generation", model=model,
                             input=traced_input,
                             metadata={"attempt": attempt + 1, "schema": schema.__name__}) as gen:
                    try:
                        resp = self._client.models.generate_content(
                            model=model, contents=contents,
                            config=self._types.GenerateContentConfig(
                                system_instruction=system, temperature=0,
                                response_mime_type="application/json", response_schema=schema),
                        )
                        data = resp.parsed if isinstance(resp.parsed, schema) else schema.model_validate_json(resp.text or "")
                        u = getattr(resp, "usage_metadata", None)
                        tin = int(getattr(u, "prompt_token_count", 0) or 0) if u else 0
                        tout = int(getattr(u, "candidates_token_count", 0) or 0) if u else 0
                        record_usage(model, tin, tout)
                        gen.update(output=data.model_dump(), usage_details={"input": tin, "output": tout} if u else None)
                        return LLMResult(data, model, int((time.perf_counter() - start) * 1000))
                    except (ValidationError, ValueError) as e:
                        errors.append(f"{model}: invalid output ({str(e)[:120]})")
                        gen.update(level="ERROR", status_message=errors[-1])
                        break
                    except Exception as e:  # network, 429, 503, timeout
                        msg = str(e)
                        errors.append(f"{model}: {type(e).__name__} {msg[:160]}")
                        record_usage(model, 0, 0, ok=False)
                        gen.update(level="ERROR", status_message=errors[-1])
                        retry = attempt == 0 and any(s in msg for s in ("429", "503", "RESOURCE_EXHAUSTED", "UNAVAILABLE"))
                if retry:
                    m = re.search(r"retry in ([\d.]+)s", msg)
                    if m and float(m.group(1)) > 8.0:
                        break  # quota exhausted for longer than a request can wait: go to the fallback model
                    time.sleep(min(float(m.group(1)) + 0.5 if m else 2.0, 8.0))
                    continue
                break
        raise LLMError(f"{task} failed on all models: " + " | ".join(errors))


_override: ContextVar["LLM | None"] = ContextVar("llm_override", default=None)


@contextmanager
def use_llm(llm: "LLM"):
    """Run a block (e.g. the Monsoon Drill or Kavach in offline mode) with a different model.
    Context-local: other requests keep using the configured model."""
    token = _override.set(llm)
    try:
        yield llm
    finally:
        _override.reset(token)


def get_llm() -> LLM:
    return _override.get() or _configured_llm()


def gemini_key_missing() -> bool:
    return not settings.google_api_key.strip()


@lru_cache(maxsize=1)
def _configured_llm() -> LLM:
    if settings.llm_provider == "fake":
        from app.services.fake_ai import FakeLLM

        return FakeLLM()
    if gemini_key_missing():
        # Without a key every Gemini call fails (drafts degrade, Ask returns 503). Use the offline keyword rules
        # instead - the same ones the quota-free drill uses - labelled "offline-rules-v1" in the audit log.
        import logging

        from app.services.fake_ai import OfflineRulesLLM

        logging.getLogger(__name__).warning(
            "GOOGLE_API_KEY is empty: using the offline keyword rules (offline-rules-v1) instead of Gemini. "
            "Set GOOGLE_API_KEY in backend/.env to use Gemini.")
        return OfflineRulesLLM()
    return GeminiLLM(settings.google_api_key, [settings.llm_model, settings.llm_fallback_model], settings.llm_timeout_s)


def ai_mode() -> str:
    """What powers the AI agents right now (shown by /api/health)."""
    if settings.llm_provider == "fake":
        return "offline (LLM_PROVIDER=fake)"
    if gemini_key_missing():
        return "offline-rules (GOOGLE_API_KEY not set)"
    return f"gemini ({settings.llm_model})"
