"""Grievance endpoints. The SECOND safety layer lives in services/actions.py and is shared
with the agents: even if an agent misbehaves, AI resolution of sensitive / human-queue cases
is refused (HTTP 403, logged as BLOCKED), and only the citizen can close a case."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.dispute import run_dispute
from app.api.auth import require_officer
from app.api.schemas import AssignIn, CitizenConfirmIn, CitizenDisputeIn, GrievanceCreate, StatusIn
from app.db.models import AuditLog, Category, Grievance, StatusHistory
from app.db.session import get_db
from app.services.actions import ActionError, Actor, PolicyBlocked, assign_department, citizen_confirm, set_status
from app.services.geo import normalize_taluka
from app.services.grievance_service import UnknownCategory, create_grievance_record
from app.services.llm import get_llm
from app.services.messages import status_label
from app.services.notify import notifications_for
from app.services.privacy import is_protected
from app.services.tracing import trace_url
from app.utils import iso

router = APIRouter(prefix="/api/grievances", tags=["grievances"])


# ---------- helpers ----------

def get_grievance(db: Session, gid: str) -> Grievance:
    g = db.get(Grievance, gid)
    if not g:
        raise HTTPException(404, f"Grievance {gid} not found")
    return g


def grievance_view(g: Grievance, cat: Category | None, history: list[StatusHistory] | None = None) -> dict:
    """What officers and the citizen app see. Contact details are never returned; identity-hiding
    categories also hide the locality and exact coordinates (taluka level only)."""
    masked = is_protected(g, cat)
    view = {
        "id": g.id, "citizen_ref": g.citizen_ref, "identity_masked": masked,
        "channel": g.channel, "language": g.language, "raw_text": g.raw_text, "description": g.description,
        "category_id": g.category_id,
        "category": f"{cat.category} / {cat.subcategory}" if cat else None,
        "sensitive": bool(cat and cat.sensitive) or bool(g.sensitive_signal),
        "sensitive_signal": bool(g.sensitive_signal),
        "confidence": g.confidence,
        "taluka": g.taluka, "locality": None if masked else g.locality,
        "lat": None if masked else g.lat, "lng": None if masked else g.lng,
        "urgency": g.urgency, "priority_score": g.priority_score, "priority_breakdown": g.priority_breakdown,
        "sentiment": g.sentiment, "status": g.status,
        "assigned_dept": g.assigned_dept, "assignee": g.assignee, "incident_id": g.incident_id,
        "duplicate_suggestions": g.duplicate_suggestions,
        "due_at": iso(g.due_at), "breach_risk": g.breach_risk,
        "gate": {"decision": g.gate_decision, "rule": g.gate_rule, "reason": g.gate_reason},
        "resolution_text": g.resolution_text, "resolution_actor": g.resolution_actor,
        "citizen_confirmed": g.citizen_confirmed, "dispute_count": g.dispute_count,
        "trace_id": g.trace_id, "created_at": iso(g.created_at), "updated_at": iso(g.updated_at),
        "resolved_at": iso(g.resolved_at), "closed_at": iso(g.closed_at),
    }
    if history is not None:
        view["status_history"] = [
            {"old": h.old_status, "new": h.new_status, "actor": h.actor, "note": h.note, "timestamp": iso(h.timestamp)}
            for h in history
        ]
    return view


def _history(db: Session, gid: str) -> list[StatusHistory]:
    return list(db.scalars(select(StatusHistory).where(StatusHistory.grievance_id == gid).order_by(StatusHistory.id)))


# ---------- endpoints ----------

@router.post("", status_code=201, dependencies=[Depends(require_officer)])
def create_grievance(body: GrievanceCreate, db: Session = Depends(get_db)):
    """Direct filing with an optional known category (manual entry, tests). The agent flow
    uses POST /api/intake/draft then /api/intake/submit instead."""
    try:
        g = create_grievance_record(db, body)
    except UnknownCategory:
        raise HTTPException(422, f"Unknown category_id {body.category_id}")
    cat = db.get(Category, g.category_id) if g.category_id else None
    return grievance_view(g, cat, _history(db, g.id))


@router.get("", dependencies=[Depends(require_officer)])
def list_grievances(status: str | None = None, gate: str | None = None, department_id: str | None = None,
                    taluka: str | None = None, category_id: str | None = None, incident_id: str | None = None,
                    limit: int = Query(100, le=500), offset: int = 0, db: Session = Depends(get_db)):
    q = select(Grievance)
    if status:
        q = q.where(Grievance.status == status)
    if gate:
        q = q.where(Grievance.gate_decision == gate)
    if department_id:
        q = q.where(Grievance.assigned_dept == department_id)
    if taluka:
        q = q.where(Grievance.taluka == normalize_taluka(taluka))
    if category_id:
        q = q.where(Grievance.category_id == category_id)
    if incident_id:
        q = q.where(Grievance.incident_id == incident_id)
    q = q.order_by(Grievance.priority_score.desc().nulls_last(), Grievance.created_at.desc()).limit(limit).offset(offset)
    rows = list(db.scalars(q))
    cats = {c.category_id: c for c in db.scalars(select(Category))}
    return [grievance_view(g, cats.get(g.category_id)) for g in rows]


@router.get("/{gid}", dependencies=[Depends(require_officer)])
def read_grievance(gid: str, db: Session = Depends(get_db)):
    g = get_grievance(db, gid)
    return grievance_view(g, db.get(Category, g.category_id) if g.category_id else None, _history(db, gid))


@router.get("/{gid}/why", dependencies=[Depends(require_officer)])
def why_card(gid: str, db: Session = Depends(get_db)):
    """The "Why?" card: confidence breakdown, evidence, exact policy rule and the agent path.
    Everything AI-produced is labelled as a recommendation."""
    g = get_grievance(db, gid)
    cat = db.get(Category, g.category_id) if g.category_id else None
    d = g.ai_details or {}
    steps = db.scalars(select(AuditLog).where(AuditLog.record_id == gid).order_by(AuditLog.id)).all()
    return {
        "grievance_id": gid,
        "label": "AI recommendation - an officer can override any of this",
        "category": {"id": g.category_id, "name": f"{cat.category} / {cat.subcategory}" if cat else None,
                     "sensitive": bool(cat and cat.sensitive), "identity_hiding": bool(cat and cat.identity_hiding),
                     "sensitive_signal": bool(g.sensitive_signal), "identity_masked": is_protected(g, cat)},
        "confidence": {"value": g.confidence, **{k: d.get("classification", {}).get(k) for k in
                       ("llm_score", "knn_agree", "knn_votes", "formula", "alternates", "rationale", "error")}},
        "gate": {"decision": g.gate_decision, "rule": g.gate_rule, "reason": g.gate_reason},
        "evidence": {"summary": d.get("evidence_summary"), "similar_cases": (d.get("similar_cases") or [])[:3],
                     "note": "Past cases are evidence only; they never set the category or the policy decision."},
        "duplicates": {"incident_id": g.incident_id, "result": d.get("duplicate"),
                       "suggestions": g.duplicate_suggestions},
        "priority": {"score": g.priority_score, "breakdown": g.priority_breakdown},
        "safety_signals": d.get("signals"),
        "agent_path": [{"agent": s.agent or s.actor, "tool": s.tool, "model": s.model, "confidence": s.confidence,
                        "outcome": s.outcome, "summary": s.summary, "timestamp": s.timestamp} for s in steps],
        "trace_id": g.trace_id,
        "trace_url": trace_url(g.trace_id),
    }


def _actor(body) -> Actor:
    return Actor(actor=body.actor, agent=body.agent, model=body.model, confidence=body.confidence,
                 reason=body.reason, trace_id=body.trace_id, officer_id=body.officer_id)


def _run(db: Session, fn, *args, **kwargs):
    """Map action-layer outcomes to HTTP: policy block -> 403, lifecycle error -> 409/422."""
    try:
        return fn(*args, **kwargs)
    except PolicyBlocked as e:
        raise HTTPException(403, {"blocked": True, "rule": e.rule, "reason": e.reason})
    except ActionError as e:
        raise HTTPException(e.status_code, e.message)


def _view(db: Session, g: Grievance) -> dict:
    cat = db.get(Category, g.category_id) if g.category_id else None
    return grievance_view(g, cat, _history(db, g.id))


@router.patch("/{gid}/assign", dependencies=[Depends(require_officer)])
def assign(gid: str, body: AssignIn, db: Session = Depends(get_db)):
    g = get_grievance(db, gid)
    _run(db, assign_department, db, g, body.department_id, _actor(body), assignee=body.assignee)
    return _view(db, g)


@router.patch("/{gid}/status", dependencies=[Depends(require_officer)])
def update_status(gid: str, body: StatusIn, db: Session = Depends(get_db)):
    g = get_grievance(db, gid)
    _run(db, set_status, db, g, body.status, _actor(body), note=body.note, resolution_text=body.resolution_text)
    return _view(db, g)


@router.post("/{gid}/confirm")
def citizen_confirm_endpoint(gid: str, body: CitizenConfirmIn, db: Session = Depends(get_db)):
    """Citizen confirms the fix. This is the only way a case becomes CLOSED."""
    g = get_grievance(db, gid)
    _run(db, citizen_confirm, db, g, body.note)
    return _view(db, g)


@router.post("/{gid}/dispute")
def citizen_dispute(gid: str, body: CitizenDisputeIn, db: Session = Depends(get_db)):
    """Citizen disputes the fix. The Dispute agent reopens it, raises priority, sends it to a
    human, alerts the department and escalates to D020 when needed."""
    g = get_grievance(db, gid)
    result = _run(db, run_dispute, db, get_llm(), g, body.reason)
    return {**_view(db, g), "dispute": result}


@router.get("/{gid}/notifications", dependencies=[Depends(require_officer)])
def list_notifications(gid: str, db: Session = Depends(get_db)):
    """Every message sent about this grievance (recipient masked)."""
    get_grievance(db, gid)
    return [{"id": n.id, "event": n.event, "channel": n.channel, "language": n.language, "message": n.message,
             "recipient": n.recipient_masked, "provider": n.provider, "status": n.status,
             "created_at": iso(n.created_at)} for n in notifications_for(db, gid)]


@router.get("/{gid}/track")
def track(gid: str, lang: str | None = None, db: Session = Depends(get_db)):
    """Citizen tracking ("GRV-... status?"): status in the citizen's language, latest update and
    what they can do next. Text is ready for text-to-speech (Phase 5)."""
    g = get_grievance(db, gid)
    lang = lang or g.language
    in_app = [n for n in notifications_for(db, gid) if n.channel == "in_app"]
    # Citizen-safe: status labels and our own messages only; officer notes and gate reasons stay internal.
    timeline = [{"status": h.new_status, "label": status_label(h.new_status, lang), "at": iso(h.timestamp)}
                for h in _history(db, gid)]
    return {"id": g.id, "status": g.status, "status_label": status_label(g.status, lang), "language": g.language,
            "due_at": iso(g.due_at), "latest_message": in_app[-1].message if in_app else None,
            "messages": [{"event": n.event, "message": n.message, "at": iso(n.created_at)} for n in in_app],
            "timeline": timeline, "dispute_count": g.dispute_count,
            "can_confirm": g.status == "RESOLVED", "can_dispute": g.status in {"RESOLVED", "CLOSED"}}
