"""In-process event bus. Each agent node publishes start/end events here; Mission Control
(Phase 7) will forward them over a WebSocket so the live agent graph lights up."""
import threading
from collections import deque
from typing import Callable

from app.utils import iso, utcnow

_listeners: list[Callable[[dict], None]] = []
_recent: deque = deque(maxlen=500)
_lock = threading.Lock()


def subscribe(fn: Callable[[dict], None]) -> None:
    with _lock:
        _listeners.append(fn)


def emit(kind: str, **data) -> None:
    event = {"kind": kind, "at": iso(utcnow()), **data}
    with _lock:
        _recent.append(event)
        listeners = list(_listeners)
    for fn in listeners:
        try:
            fn(event)
        except Exception:
            pass  # a broken listener must never break the pipeline


def recent(limit: int = 100) -> list[dict]:
    with _lock:
        return list(_recent)[-limit:]
