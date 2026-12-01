from collections import Counter, defaultdict

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.auth import require_officer
from app.db.models import AuditLog, Category, Grievance, HistoryCase
from app.db.session import get_db

router = APIRouter(prefix="/api/stats", tags=["stats"], dependencies=[Depends(require_officer)])


@router.get("/history")
def history_stats(db: Session = Depends(get_db)):
    """The numbers for the pitch, computed live from the history (not hard-coded)."""
    rows = list(db.scalars(select(HistoryCase)))
    resolved = [h for h in rows if h.days_taken is not None]
    breached = [h for h in resolved if h.breached_sla]
    by_cat: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for h in resolved:
        by_cat[h.category_id][1] += 1
        by_cat[h.category_id][0] += int(bool(h.breached_sla))
    names = {c.category_id: c.subcategory for c in db.scalars(select(Category))}
    worst = sorted(({"category_id": k, "subcategory": names.get(k), "breached": b, "resolved": n,
                     "breach_rate": round(b / n, 3)} for k, (b, n) in by_cat.items() if n >= 5),
                   key=lambda x: -x["breach_rate"])
    return {
        "total": len(rows),
        "resolved_with_date": len(resolved),
        "breached_sla": len(breached),
        "breach_rate": round(len(breached) / len(resolved), 3) if resolved else None,
        "worst_categories": worst[:8],
        "status": Counter(h.status for h in rows),
        "feedback": Counter(h.citizen_feedback for h in rows),
        "ai_auto_closed": sum(h.ai_auto_closed for h in rows),
        "sensitive_ai_auto_closed": sum(h.ai_auto_closed and h.sensitive for h in rows),
    }


@router.get("/live")
def live_stats(db: Session = Depends(get_db)):
    def counts(col):
        return {k or "NONE": v for k, v in db.execute(select(col, func.count()).group_by(col))}
    return {
        "grievances_by_status": counts(Grievance.status),
        "grievances_by_gate": counts(Grievance.gate_decision),
        "audit_rows": db.scalar(select(func.count()).select_from(AuditLog)),
        "blocked_actions": db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.outcome == "BLOCKED")),
    }
