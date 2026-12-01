"""Sakshi Ledger demo: show that the hash chain catches a secret edit.

tamper() edits one past audit row DIRECTLY in the database, the way a dishonest insider with
database access would (bypassing the app). verify_chain() then names that row. restore() puts the
original text back, after which the chain verifies again. The original is kept in demo_tamper so a
restart cannot leave the ledger broken. Disabled with DEMO_TAMPER_ENABLED=false (production).
"""
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import AuditLog, DemoTamper

FAKE = "Closed by the AI without citizen confirmation (this text was secretly edited)"


class TamperDisabled(RuntimeError):
    pass


def tamper(db: Session, audit_id: int | None = None) -> int:
    if not settings.demo_tamper_enabled:
        raise TamperDisabled("Demo tampering is disabled")
    if audit_id is None:  # a recent, ordinary row (not the very last, so the break is "in the past")
        ids = list(db.scalars(select(AuditLog.id).where(AuditLog.outcome == "OK").order_by(AuditLog.id.desc()).limit(10)))
        if not ids:
            raise ValueError("No audit rows to tamper with yet")
        audit_id = ids[min(4, len(ids) - 1)]
    row = db.get(AuditLog, audit_id)
    if row is None:
        raise ValueError(f"Audit row {audit_id} not found")
    if db.scalar(select(DemoTamper.id).where(DemoTamper.audit_id == audit_id)) is None:
        db.add(DemoTamper(audit_id=audit_id, original_summary=row.summary))
    db.execute(update(AuditLog).where(AuditLog.id == audit_id).values(summary=FAKE))  # bypasses the app on purpose
    db.commit()
    return audit_id


def restore(db: Session) -> list[int]:
    restored = []
    for t in db.scalars(select(DemoTamper)).all():
        db.execute(update(AuditLog).where(AuditLog.id == t.audit_id).values(summary=t.original_summary))
        restored.append(t.audit_id)
        db.delete(t)
    db.commit()
    return restored
