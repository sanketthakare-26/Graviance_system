"""Langfuse tracing: one trace per grievance, one observation per agent step.

    trace (id = grievance.trace_id, created at intake draft time)
    ├── IntakeAgent            (agent)      -> Gemini generation
    ├── IntakeAgent follow-up  (agent)      -> Gemini generation
    └── AgentPipeline          (chain)
        ├── Memory             (retriever)  -> embedding
        ├── Classifier         (agent)      -> Gemini generation
        ├── Duplicate          (tool)
        ├── PolicyGate         (guardrail)
        └── ActionAgent / HumanQueue

Rules:
- Tracing never breaks the app: every call is guarded, and with no keys it is a no-op.
- Only PII-masked text is passed in, and the client's mask hook runs mask_pii over
  everything again before export (defence in depth).

CLI:  python -m app.services.tracing check   (auth check + a "hello" trace, prints its URL)
"""
import sys
import threading
from contextlib import contextmanager
from typing import Any

from app.config import settings
from app.services.pii import mask_pii

_client = None
_client_lock = threading.Lock()
_disabled = False


def _mask(data: Any = None, **_kw) -> Any:
    if isinstance(data, str):
        return mask_pii(data)[0]
    if isinstance(data, dict):
        return {k: _mask(v) for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        return [_mask(v) for v in data]
    return data


def enabled() -> bool:
    return bool(settings.langfuse_enabled and settings.langfuse_public_key and settings.langfuse_secret_key
                and not _disabled)


def get_client():
    """The Langfuse client, or None when tracing is off or the SDK fails to start."""
    global _client, _disabled
    if not enabled():
        return None
    if _client is None:
        with _client_lock:
            if _client is None:
                try:
                    from langfuse import Langfuse

                    _client = Langfuse(public_key=settings.langfuse_public_key,
                                       secret_key=settings.langfuse_secret_key,
                                       base_url=settings.langfuse_base_url, mask=_mask,
                                       release="pratisaad-phase2")
                except Exception:
                    _disabled = True
                    return None
    return _client


class _Obs:
    """Wraps a Langfuse observation so update() can never raise into app code."""

    def __init__(self, obs=None):
        self._obs = obs

    def update(self, **kw) -> None:
        if self._obs is not None:
            try:
                self._obs.update(**kw)
            except Exception:
                pass


@contextmanager
def observe(name: str, *, as_type: str = "span", trace_id: str | None = None, input: Any = None,
            metadata: Any = None, model: str | None = None):
    """Start an observation. Pass trace_id only for a top-level step (it pins the trace);
    nested steps attach to the current observation automatically."""
    client = get_client()
    if client is None:
        yield _Obs()
        return
    kwargs: dict[str, Any] = {"name": name, "as_type": as_type, "input": input, "metadata": metadata}
    if model:
        kwargs["model"] = model
    if trace_id:
        kwargs["trace_context"] = {"trace_id": trace_id}
    try:
        cm = client.start_as_current_observation(**kwargs)
        obs = cm.__enter__()
    except Exception:
        yield _Obs()
        return
    if settings.langfuse_public_traces:
        # EVERY span must carry it: with propagate_attributes, each child span re-sends trace attributes
        # and the last one wins. Marking only the root made traces public for a few seconds and then
        # private again (verified anonymously against Langfuse Cloud, 2026-12-01).
        try:
            obs.set_trace_as_public()
        except Exception:
            pass
    exc_info = (None, None, None)
    try:
        yield _Obs(obs)
    except BaseException:
        exc_info = sys.exc_info()
        raise
    finally:
        try:
            cm.__exit__(*exc_info)
        except Exception:
            pass


@contextmanager
def trace_root(name: str, *, trace_id: str, session_id: str | None = None, tags: list[str] | None = None,
               input: Any = None, metadata: Any = None, as_type: str = "chain"):
    """A top-level step of the grievance trace, with trace name / session / tags set."""
    client = get_client()
    if client is None:
        yield _Obs()
        return
    try:
        from langfuse import propagate_attributes

        attrs = propagate_attributes(trace_name="grievance", session_id=session_id, tags=tags or [])
        attrs.__enter__()
    except Exception:
        attrs = None
    try:
        with observe(name, as_type=as_type, trace_id=trace_id, input=input, metadata=metadata) as obs:
            yield obs  # observe() marks every span public when LANGFUSE_PUBLIC_TRACES is on
    finally:
        if attrs is not None:
            try:
                attrs.__exit__(None, None, None)
            except Exception:
                pass


_url_cache: dict[str, str] = {}


def trace_url(trace_id: str | None) -> str | None:
    client = get_client()
    if client is None or not trace_id:
        return None
    if trace_id not in _url_cache:
        try:
            url = client.get_trace_url(trace_id=trace_id)
        except Exception:
            url = None
        if not url:
            return None
        _url_cache[trace_id] = url
    return _url_cache[trace_id]


def flush() -> None:
    client = get_client()
    if client is not None:
        try:
            client.flush()
        except Exception:
            pass


if __name__ == "__main__":
    import uuid

    c = get_client()
    if c is None:
        print("Tracing is OFF (set LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY in backend/.env)")
        raise SystemExit(1)
    print("auth_check:", c.auth_check())
    tid = uuid.uuid4().hex
    with trace_root("hello", trace_id=tid, session_id="setup-check", tags=["setup"],
                    input={"message": "PRATISAAD tracing check, call me at 9876543210"}) as o:
        o.update(output={"ok": True})
    flush()
    print("trace:", trace_url(tid))
