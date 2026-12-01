from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import require_officer
from app.db.models import AuditLog
from app.db.session import get_db
from app.services.audit_chain import verify_chain

router = APIRouter(prefix="/api/audit-logs", tags=["audit"], dependencies=[Depends(require_officer)])


@router.get("")
def list_audit(record_id: str | None = None, actor: str | None = None, outcome: str | None = None,
               limit: int = Query(200, le=2000), db: Session = Depends(get_db)):
    q = select(AuditLog).order_by(AuditLog.id.desc())
    if record_id:
        q = q.where(AuditLog.record_id == record_id)
    if actor:
        q = q.where(AuditLog.actor == actor)
    if outcome:
        q = q.where(AuditLog.outcome == outcome)
    return [{c: getattr(r, c) for c in ("id", "actor", "agent", "model", "confidence", "tool", "record_id",
                                         "policy_rule", "summary", "outcome", "trace_id", "timestamp",
                                         "prev_hash", "hash")} for r in db.scalars(q.limit(limit))]


@router.get("/verify")
def verify(db: Session = Depends(get_db)):
    """Walk the hash chain. ok=false names the first row that was edited, deleted or reordered."""
    return verify_chain(db)
