"""Structured-output LLM calls.

generate(system, prompt, schema) returns a validated Pydantic object plus which model
answered and how long it took (both go into the audit row). The primary model is tried
first; on timeout, overload (503), rate limit (429) or invalid JSON it falls back.

Provider "fake" is a deterministic offline stand-in so tests never touch the network.
"""
import re
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Generic, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from app.config import settings
from app.services.tracing import observe

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    pass


@dataclass
class LLMResult(Generic[T]):
    data: T
    model: str
    latency_ms: int


class LLM(Protocol):
    def generate(self, *, system: str, prompt: str, schema: type[T], task: str) -> LLMResult[T]: ...


class GeminiLLM:
    def __init__(self, api_key: str, models: list[str], timeout_s: float):
        from google import genai
        from google.genai import types

        if not api_key:
            raise LLMError("GOOGLE_API_KEY is not set (backend/.env)")
        self._types = types
        self._client = genai.Client(api_key=api_key,
                                    http_options=types.HttpOptions(timeout=int(timeout_s * 1000)))
        self.models = [m for m in models if m]

    def generate(self, *, system: str, prompt: str, schema: type[T], task: str) -> LLMResult[T]:
        errors = []
        for model in self.models:
            for attempt in range(2):  # one short retry per model on "busy" / rate-limit errors
                start = time.perf_counter()
                with observe(f"gemini:{task}", as_type="generation", model=model,
                             input={"system": system, "prompt": prompt},
                             metadata={"attempt": attempt + 1, "schema": schema.__name__}) as gen:
                    try:
                        resp = self._client.models.generate_content(
                            model=model, contents=prompt,
                            config=self._types.GenerateContentConfig(
                                system_instruction=system, temperature=0,
                                response_mime_type="application/json", response_schema=schema),
                        )
                        data = resp.parsed if isinstance(resp.parsed, schema) else schema.model_validate_json(resp.text or "")
                        u = getattr(resp, "usage_metadata", None)
                        gen.update(output=data.model_dump(), usage_details={
                            "input": int(getattr(u, "prompt_token_count", 0) or 0),
                            "output": int(getattr(u, "candidates_token_count", 0) or 0)} if u else None)
                        return LLMResult(data, model, int((time.perf_counter() - start) * 1000))
                    except (ValidationError, ValueError) as e:
                        errors.append(f"{model}: invalid output ({str(e)[:120]})")
                        gen.update(level="ERROR", status_message=errors[-1])
                        break
                    except Exception as e:  # network, 429, 503, timeout
                        msg = str(e)
                        errors.append(f"{model}: {type(e).__name__} {msg[:160]}")
                        gen.update(level="ERROR", status_message=errors[-1])
                        retry = attempt == 0 and any(s in msg for s in ("429", "503", "RESOURCE_EXHAUSTED", "UNAVAILABLE"))
                if retry:
                    m = re.search(r"retry in ([\d.]+)s", msg)
                    time.sleep(min(float(m.group(1)) + 0.5 if m else 2.0, 8.0))
                    continue
                break
        raise LLMError(f"{task} failed on all models: " + " | ".join(errors))


@lru_cache(maxsize=1)
def get_llm() -> LLM:
    if settings.llm_provider == "fake":
        from app.services.fake_ai import FakeLLM

        return FakeLLM()
    return GeminiLLM(settings.google_api_key, [settings.llm_model, settings.llm_fallback_model], settings.llm_timeout_s)
