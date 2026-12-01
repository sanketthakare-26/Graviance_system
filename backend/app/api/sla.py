"""SLA early-warning endpoints: run the watcher, explain one case's risk, district insights."""
from collections import defaultdict
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.auth import require_officer
from app.api.grievances import get_grievance
from app.config import settings
from app.db.models import Alert, Category, Department, Grievance, HistoryCase
from app.db.session import get_db
from app.jobs.sla_watcher import assess, risk_threshold, run_sla_check
from app.ml import sla as sla_model
from app.services.lifecycle import OPEN_STATUSES

router = APIRouter(prefix="/api/sla", tags=["sla"], dependencies=[Depends(require_officer)])


@router.post("/run")
def run(as_of: datetime | None = Query(None, description="Demo only: pretend it is this time (UTC)"),
        db: Session = Depends(get_db)):
    """Run the SLA watcher now (it also runs every few minutes in the background)."""
    if as_of is not None and not settings.demo_time_travel:
        raise HTTPException(403, "Time travel is disabled (DEMO_TIME_TRAVEL=false)")
    now = as_of.replace(tzinfo=None) if as_of else None
    return run_sla_check(db, now)


@router.get("/grievances/{gid}")
def grievance_risk(gid: str, as_of: datetime | None = None, db: Session = Depends(get_db)):
    """Breach risk for one case, with the reason in plain words."""
    g = get_grievance(db, gid)
    a = assess(db, g, as_of.replace(tzinfo=None) if as_of else None)
    if a is None:
        raise HTTPException(409, f"{gid} has no category or due date yet")
    return {**a, "label": "AI risk estimate - a ranking signal, not a promise"}


@router.get("/model")
def model_info():
    card = sla_model.model_card()
    if card is None:
        raise HTTPException(404, "Model not trained yet: POST /api/sla/train or run python -m app.ml.sla train")
    return {**card, "threshold_in_use": risk_threshold()}


@router.post("/train")
def retrain(db: Session = Depends(get_db)):
    card = sla_model.train(db)
    sla_model.reset()
    return {k: card[k] for k in ("trained_at", "rows", "base_rate", "cv", "chosen",
                                 "recommended_early_warning_threshold")}


@router.get("/insights")
def insights(db: Session = Depends(get_db)):
    """Where and why the district misses deadlines (history), plus the live early-warning picture."""
    hist = list(db.scalars(select(HistoryCase).where(HistoryCase.days_taken.is_not(None))))
    cats = {c.category_id: c for c in db.scalars(select(Category))}
    deps = {d.department_id: d for d in db.scalars(select(Department))}

    def rate(rows):
        return round(sum(bool(h.breached_sla) for h in rows) / len(rows), 3) if rows else None

    def group(key):
        g = defaultdict(list)
        for h in hist:
            g[key(h)].append(h)
        return g

    by_cat = sorted(({"category_id": k, "subcategory": cats[k].subcategory, "breach_rate": rate(v), "cases": len(v),
                      "median_days": median_days(v), "sla_days": cats[k].sla_days} for k, v in group(lambda h: h.category_id).items()
                     if len(v) >= 5), key=lambda r: -r["breach_rate"])
    by_taluka = sorted(({"taluka": k, "breach_rate": rate(v), "cases": len(v)} for k, v in group(lambda h: h.taluka).items()),
                       key=lambda r: -r["breach_rate"])
    by_priority = {k: {"breach_rate": rate(v), "cases": len(v)} for k, v in group(lambda h: h.priority).items()}
    by_month = {k: rate(v) for k, v in sorted(group(lambda h: h.submission_date.month).items())}

    live_load = dict(db.execute(select(Grievance.assigned_dept, func.count()).where(
        Grievance.status.in_(OPEN_STATUSES), Grievance.assigned_dept.is_not(None)).group_by(Grievance.assigned_dept)).all())
    bottlenecks = []
    for dep_id, rows in group(lambda h: h.department_id).items():
        by_c = defaultdict(list)
        for h in rows:
            by_c[h.category_id].append(h)
        worst = sorted(((c, rate(v)) for c, v in by_c.items() if len(v) >= 3), key=lambda x: -x[1])[:2]
        bottlenecks.append({
            "department_id": dep_id, "department": deps[dep_id].department_name, "breach_rate": rate(rows),
            "avg_days": round(sum(h.days_taken for h in rows) / len(rows), 1),
            "avg_delay_over_sla_days": round(sum(max(0, h.days_taken - h.sla_days) for h in rows) / len(rows), 1),
            "open_now": live_load.get(dep_id, 0),
            "top_breaching_categories": [{"category_id": c, "subcategory": cats[c].subcategory, "breach_rate": r}
                                         for c, r in worst]})
    bottlenecks.sort(key=lambda r: -r["avg_delay_over_sla_days"])

    # Live early warning: cases warned early that were then resolved before their deadline.
    warned_ids = set(db.scalars(select(Alert.grievance_id).where(Alert.type == "SLA_RISK")))
    prevented = 0
    for g in db.scalars(select(Grievance).where(Grievance.id.in_(warned_ids))) if warned_ids else []:
        if g.resolved_at and g.due_at and g.resolved_at <= g.due_at:
            prevented += 1
    alert_counts = dict(db.execute(select(Alert.type, func.count()).group_by(Alert.type)).all())
    return {
        "history": {"resolved_cases": len(hist), "breach_rate_resolved": rate(hist),
                    "note": "Unresolved history cases were all past SLA at the snapshot; with them the rate is ~78.5%.",
                    "by_category": by_cat, "by_taluka": by_taluka, "by_priority": by_priority, "by_month": by_month},
        "department_bottlenecks": bottlenecks,
        "live": {"alerts": alert_counts, "early_warned": len(warned_ids),
                 "breaches_prevented": prevented,
                 "breaches_prevented_definition": "warned by SLA_RISK, then resolved before the deadline"},
        "model": {"chosen": (sla_model.model_card() or {}).get("chosen"), "threshold_in_use": risk_threshold()},
    }


def median_days(rows) -> float:
    days = sorted(h.days_taken for h in rows)
    n = len(days)
    return float(days[n // 2]) if n % 2 else (days[n // 2 - 1] + days[n // 2]) / 2
