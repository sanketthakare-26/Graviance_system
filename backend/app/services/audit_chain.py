"""Sakshi Ledger: a hash-chained audit log.

Each row stores hash = sha256(prev_hash + canonical_json(entry)). Editing, deleting or
re-ordering any past row breaks the chain from that row on, and verify_chain() reports it.

Rule from the problem statement: every AI action writes a row with model, confidence,
timestamp and reason. append_audit() refuses an AI_SYSTEM row that lacks any of them.
"""
import hashlib
import json
import threading

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLog
from app.utils import iso, utcnow

GENESIS_HASH = "0" * 64
ACTORS = {"AI_SYSTEM", "HUMAN_OFFICER", "CITIZEN", "SYSTEM"}
HASHED_FIELDS = ("actor", "agent", "model", "confidence", "tool", "record_id",
                 "policy_rule", "summary", "outcome", "trace_id", "timestamp")

# Serialises appends inside one process. For several Postgres workers, swap this for
# pg_advisory_xact_lock so two writers cannot read the same prev_hash.
_lock = threading.Lock()


class AuditError(ValueError):
    pass


def _canonical(entry: dict) -> str:
    return json.dumps({k: entry.get(k) for k in HASHED_FIELDS}, sort_keys=True,
                      ensure_ascii=False, separators=(",", ":"))


def compute_hash(prev_hash: str, entry: dict) -> str:
    return hashlib.sha256((prev_hash + _canonical(entry)).encode("utf-8")).hexdigest()


def append_audit(db: Session, *, actor: str, summary: str, agent: str | None = None,
                 model: str | None = None, confidence: float | None = None,
                 tool: str | None = None, record_id: str | None = None,
                 policy_rule: str | None = None, outcome: str = "OK",
                 trace_id: str | None = None) -> AuditLog:
    """Append one row and COMMIT the session (so pending changes land with their audit row)."""
    if actor not in ACTORS:
        raise AuditError(f"unknown actor {actor!r}")
    if not summary:
        raise AuditError("summary (the reason) is required")
    if actor == "AI_SYSTEM" and (not model or confidence is None):
        raise AuditError("AI_SYSTEM audit rows need model and confidence")

    with _lock:
        last = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(1)).first()
        prev_hash = last.hash if last else GENESIS_HASH
        entry = {
            "actor": actor, "agent": agent, "model": model,
            "confidence": round(float(confidence), 4) if confidence is not None else None,
            "tool": tool, "record_id": record_id, "policy_rule": policy_rule,
            "summary": summary, "outcome": outcome, "trace_id": trace_id,
            "timestamp": iso(utcnow()),
        }
        row = AuditLog(**entry, prev_hash=prev_hash, hash=compute_hash(prev_hash, entry))
        db.add(row)
        db.commit()
    return row


def verify_chain(db: Session) -> dict:
    prev_hash = GENESIS_HASH
    checked = 0
    for row in db.scalars(select(AuditLog).order_by(AuditLog.id)):
        checked += 1
        if row.prev_hash != prev_hash:
            return {"ok": False, "checked": checked, "broken_at": row.id,
                    "reason": "link to previous row is broken (a row was deleted or reordered)"}
        entry = {k: getattr(row, k) for k in HASHED_FIELDS}
        if compute_hash(prev_hash, entry) != row.hash:
            return {"ok": False, "checked": checked, "broken_at": row.id,
                    "reason": "row content was changed after it was written"}
        prev_hash = row.hash
    return {"ok": True, "checked": checked, "broken_at": None, "head_hash": prev_hash}
