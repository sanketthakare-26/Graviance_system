"""In-process event bus. Agents publish start/end events here; Mission Control streams them to the
browser (GET /api/events/stream, Server-Sent Events) so the live agent graph lights up.

Events carry ids, agent names and small outputs (category, confidence, gate) - never complaint text,
contact details or anything a bystander watching the big screen should not see.
"""
import itertools
import threading
from collections import deque
from typing import Callable

from app.utils import iso, utcnow

_listeners: list[Callable[[dict], None]] = []
_recent: deque = deque(maxlen=2000)
_lock = threading.Lock()
_seq = itertools.count(1)


def subscribe(fn: Callable[[dict], None]) -> None:
    with _lock:
        _listeners.append(fn)


def emit(kind: str, **data) -> None:
    with _lock:
        event = {"seq": next(_seq), "kind": kind, "at": iso(utcnow()), **data}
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


def since(seq: int, limit: int = 500) -> list[dict]:
    with _lock:
        return [e for e in _recent if e["seq"] > seq][:limit]


def latest_seq() -> int:
    with _lock:
        return _recent[-1]["seq"] if _recent else 0
