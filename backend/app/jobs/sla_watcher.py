"""SLA Watcher: runs every 5 minutes (APScheduler) and on demand (POST /api/sla/run).

For every open grievance with a due date:
  SLA_BREACH  the deadline has passed                                  -> alert + escalate to D020
  SLA_RISK    >= 70% of the SLA time used, OR predicted breach risk
              >= the model card's recommended threshold (early warning) -> alert + escalate to D020
                                                                          and the assigned department
Each grievance gets at most one alert of each type (dedupe key), so officers are not spammed.

Recurrence: the same category at the same locality >= 3 times in 30 days -> RECURRING alert,
treated as C029 "Repeated unresolved civic issue" and sent to D020.

Every alert carries a plain-language explanation built from the history, e.g.
  "risk 0.91: Irregular water supply in Kinwat historically takes 2.0x the SLA (median 10 vs 5 days);
   72% of the SLA already used"
"""
import logging
import uuid
from datetime import datetime, timedelta
from statistics import median

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Alert, Category, Grievance, HistoryCase
from app.ml.sla import features_for, model_card, predict_breach
from app.services.actions import Actor, alert_department
from app.services.events import emit
from app.services.privacy import is_protected
from app.services.lifecycle import OPEN_STATUSES
from app.services.tracing import flush, trace_root
from app.utils import iso, utcnow

log = logging.getLogger("pratisaad.sla")
_stats_cache: dict | None = None


def _history_stats(db: Session) -> dict:
    """Median days_taken / sla_days per (category, taluka) and per category, from resolved history."""
    global _stats_cache
    if _stats_cache is None:
        by_ct: dict[tuple, list] = {}
        by_c: dict[str, list] = {}
        for h in db.scalars(select(HistoryCase).where(HistoryCase.days_taken.is_not(None))):
            by_ct.setdefault((h.category_id, h.taluka), []).append(h.days_taken)
            by_c.setdefault(h.category_id, []).append(h.days_taken)
        _stats_cache = {"ct": by_ct, "c": by_c}
    return _stats_cache


def history_explanation(db: Session, cat: Category, taluka: str | None) -> dict:
    s = _history_stats(db)
    days = s["ct"].get((cat.category_id, taluka), [])
    scope = f"in {taluka}"
    if len(days) < 3:  # too few local cases: fall back to the whole district
        days, scope = s["c"].get(cat.category_id, []), "across the district"
    if not days:
        return {"text": f"No history for {cat.subcategory}.", "ratio": None}
    md = median(days)
    ratio = md / cat.sla_days
    return {"text": f"{cat.subcategory} {scope} historically takes {ratio:.1f}x the SLA "
                    f"(median {md:g} vs {cat.sla_days} days, {len(days)} past cases)",
            "ratio": round(ratio, 2), "median_days": md, "cases": len(days), "scope": scope}


def risk_threshold() -> float:
    if settings.sla_risk_threshold is not None:
        return settings.sla_risk_threshold
    card = model_card() or {}
    return float(card.get("recommended_early_warning_threshold", 0.9))


def assess(db: Session, g: Grievance, now: datetime | None = None) -> dict | None:
    """Breach risk + timing for one grievance, with an explanation."""
    now = now or utcnow()
    cat = db.get(Category, g.category_id) if g.category_id else None
    if not cat or not g.due_at:
        return None
    dept = g.assigned_dept or cat.responsible_department_id
    load = db.scalar(select(func.count()).select_from(Grievance).where(
        Grievance.status.in_(OPEN_STATUSES), Grievance.id != g.id,
        (Grievance.assigned_dept == dept) | ((Grievance.assigned_dept.is_(None)) & (Grievance.category_id == cat.category_id))))
    X = features_for(category_id=cat.category_id, taluka=g.taluka, department_id=dept,
                     priority_label=cat.default_priority, sla_days=cat.sla_days, filed_at=g.created_at, open_load=load or 0)
    p, info = predict_breach(db, X)
    total = (g.due_at - g.created_at).total_seconds() or 1.0
    elapsed = max(0.0, (now - g.created_at).total_seconds() / total)
    hist = history_explanation(db, cat, g.taluka)
    sentence = f"risk {p:.2f}: {hist['text']}; {min(elapsed, 9.99):.0%} of the SLA used"
    return {"grievance_id": g.id, "risk": round(p, 3), "model": info["model"], "drivers": info["drivers"],
            "threshold": risk_threshold(), "elapsed_ratio": round(elapsed, 3),
            "hours_left": round((g.due_at - now).total_seconds() / 3600, 1), "overdue": now >= g.due_at,
            "due_at": iso(g.due_at), "open_load": load or 0, "history": hist, "explanation": sentence}


def _has_alert(db: Session, key: str) -> bool:
    return db.scalar(select(Alert.id).where(Alert.key == key).limit(1)) is not None


def _fire(db: Session, g: Grievance, kind: str, a: dict, trigger: str) -> None:
    message = f"{kind} {g.id}: {trigger}. {a['explanation']}"
    actor = Actor(actor="AI_SYSTEM", agent="SLAWatcher", model=f"sla-{a['model']}", confidence=a["risk"],
                  trace_id=g.trace_id, reason=trigger)
    with trace_root("SLAWatcher", trace_id=g.trace_id or uuid.uuid4().hex, session_id=g.id, as_type="agent",
                    tags=["sla"], input={"grievance_id": g.id, "kind": kind, "trigger": trigger}) as obs:
        db.add(Alert(type=kind, grievance_id=g.id, risk=a["risk"], message=message, key=f"{kind}:{g.id}",
                     explanation={k: a[k] for k in ("risk", "model", "drivers", "threshold", "elapsed_ratio",
                                                    "hours_left", "history")} | {"trigger": trigger}))
        targets = [settings.escalation_department_id]
        if g.assigned_dept and g.assigned_dept not in targets:
            targets.append(g.assigned_dept)
        for dept in targets:
            alert_department(db, g, dept, kind, actor, message, extra={"risk": a["risk"], "hours_left": a["hours_left"]})
        obs.update(output={"alert": kind, "sent_to": targets, "explanation": a["explanation"]})
    emit("agent_end", agent="SLAWatcher", grievance_id=g.id, trace_id=g.trace_id,
         output={"alert": kind, "risk": a["risk"], "sent_to": targets})


def _check_recurrence(db: Session, now: datetime) -> int:
    since = now - timedelta(days=settings.recurrence_window_days)
    rows = db.execute(
        select(Grievance.category_id, Grievance.taluka, func.lower(Grievance.locality), func.count())
        .where(Grievance.created_at >= since, Grievance.created_at <= now, Grievance.locality.is_not(None),
               Grievance.category_id.is_not(None))
        .group_by(Grievance.category_id, Grievance.taluka, func.lower(Grievance.locality))
        .having(func.count() >= settings.recurrence_min_count)).all()
    fired = 0
    for cid, taluka, loc, n in rows:
        key = f"RECURRING:{cid}:{taluka}:{loc}"
        recent = db.scalar(select(Alert.id).where(Alert.key == key, Alert.created_at >= utcnow() - timedelta(
            days=settings.recurrence_window_days)).limit(1))
        if recent:
            continue
        members = db.scalars(select(Grievance).where(
            Grievance.category_id == cid, Grievance.taluka == taluka, func.lower(Grievance.locality) == loc,
            Grievance.created_at >= since).order_by(Grievance.created_at)).all()
        cat = db.get(Category, cid)
        place = taluka if any(is_protected(m, cat) for m in members) else f"{members[-1].locality}, {taluka}"
        message = (f"RECURRING: {cat.subcategory} reported {n} times at {place} in "
                   f"{settings.recurrence_window_days} days -> treat as C029 repeated unresolved issue")
        anchor = members[-1]
        actor = Actor(actor="AI_SYSTEM", agent="SLAWatcher", model="recurrence-rule-v1", confidence=1.0,
                      trace_id=anchor.trace_id, reason="recurrence rule")
        db.add(Alert(type="RECURRING", grievance_id=anchor.id, incident_id=anchor.incident_id, message=message,
                     key=key, explanation={"count": n, "category_id": cid, "taluka": taluka,
                                           "grievances": [m.id for m in members], "as_category": "C029"}))
        alert_department(db, anchor, settings.escalation_department_id, "RECURRING_ISSUE", actor, message,
                         extra={"related_grievances": [m.id for m in members], "as_category": "C029"})
        fired += 1
    return fired


def run_sla_check(db: Session, now: datetime | None = None) -> dict:
    now = now or utcnow()
    threshold = risk_threshold()
    summary = {"as_of": iso(now), "checked": 0, "sla_risk_alerts": 0, "sla_breach_alerts": 0,
               "recurring_alerts": 0, "threshold": threshold}
    open_cases = db.scalars(select(Grievance).where(Grievance.status.in_(OPEN_STATUSES),
                                                    Grievance.due_at.is_not(None))).all()
    for g in open_cases:
        a = assess(db, g, now)
        if a is None:
            continue
        summary["checked"] += 1
        g.breach_risk = a["risk"]
        if a["overdue"]:
            if not _has_alert(db, f"SLA_BREACH:{g.id}"):
                _fire(db, g, "SLA_BREACH", a, "deadline passed")
                summary["sla_breach_alerts"] += 1
        elif not _has_alert(db, f"SLA_RISK:{g.id}"):
            trigger = None
            if a["elapsed_ratio"] >= settings.sla_elapsed_alert_ratio:
                trigger = f"{a['elapsed_ratio']:.0%} of the SLA used (rule >= {settings.sla_elapsed_alert_ratio:.0%})"
            elif a["risk"] >= threshold:
                trigger = f"predicted breach risk {a['risk']:.2f} >= {threshold:.2f} (early warning at filing)"
            if trigger:
                _fire(db, g, "SLA_RISK", a, trigger)
                summary["sla_risk_alerts"] += 1
    summary["recurring_alerts"] = _check_recurrence(db, now)
    db.commit()
    flush()
    return summary


def scheduled_job() -> None:
    """Entry point for APScheduler: its own DB session; errors never kill the scheduler."""
    from app.db.session import SessionLocal

    try:
        with SessionLocal() as db:
            summary = run_sla_check(db)
        if summary["sla_risk_alerts"] or summary["sla_breach_alerts"] or summary["recurring_alerts"]:
            log.info("SLA watcher: %s", summary)
    except Exception:
        log.exception("SLA watcher run failed")  # logged, never kills the scheduler
