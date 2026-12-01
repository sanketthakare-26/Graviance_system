"""Grievance endpoints. Holds the SECOND safety layer: even if an agent misbehaves, the API
itself refuses AI resolution of sensitive / human-queue cases (HTTP 403, logged as BLOCKED),
and only the citizen can close a case."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.policy_gate import ai_may_resolve
from app.api.schemas import AssignIn, CitizenConfirmIn, CitizenDisputeIn, GrievanceCreate, StatusIn
from app.config import settings
from app.db.models import Alert, AuditLog, Category, Department, Grievance, StatusHistory
from app.db.session import get_db
from app.services.audit_chain import append_audit
from app.services.geo import normalize_taluka
from app.services.grievance_service import UnknownCategory, create_grievance_record
from app.services.lifecycle import InvalidTransition, change_status
from app.services.pii import mask_pii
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
    masked = bool(cat and cat.identity_hiding)
    view = {
        "id": g.id, "citizen_ref": g.citizen_ref, "identity_masked": masked,
        "channel": g.channel, "language": g.language, "raw_text": g.raw_text, "description": g.description,
        "category_id": g.category_id,
        "category": f"{cat.category} / {cat.subcategory}" if cat else None,
        "sensitive": bool(cat and cat.sensitive),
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


def block(db: Session, *, body, record_id: str, tool: str, rule: str, reason: str):
    """Log a refused action to the audit chain, then return HTTP 403."""
    db.rollback()
    append_audit(db, actor=body.actor, agent=body.agent, model=body.model,
                 confidence=body.confidence if body.confidence is not None else (0.0 if body.actor == "AI_SYSTEM" else None),
                 tool=tool, record_id=record_id, policy_rule=f"{rule}: {reason}",
                 summary=f"BLOCKED {tool}: {reason}", outcome="BLOCKED", trace_id=body.trace_id)
    raise HTTPException(403, {"blocked": True, "rule": rule, "reason": reason})


# ---------- endpoints ----------

@router.post("", status_code=201)
def create_grievance(body: GrievanceCreate, db: Session = Depends(get_db)):
    """Direct filing with an optional known category (manual entry, tests). The agent flow
    uses POST /api/intake/draft then /api/intake/submit instead."""
    try:
        g = create_grievance_record(db, body)
    except UnknownCategory:
        raise HTTPException(422, f"Unknown category_id {body.category_id}")
    cat = db.get(Category, g.category_id) if g.category_id else None
    return grievance_view(g, cat, _history(db, g.id))


@router.get("")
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


@router.get("/{gid}")
def read_grievance(gid: str, db: Session = Depends(get_db)):
    g = get_grievance(db, gid)
    return grievance_view(g, db.get(Category, g.category_id) if g.category_id else None, _history(db, gid))


@router.get("/{gid}/why")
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
                     "sensitive": bool(cat and cat.sensitive), "identity_hiding": bool(cat and cat.identity_hiding)},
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
    }


@router.patch("/{gid}/assign")
def assign(gid: str, body: AssignIn, db: Session = Depends(get_db)):
    g = get_grievance(db, gid)
    dept = db.get(Department, body.department_id)
    if not dept:
        raise HTTPException(422, f"Unknown department_id {body.department_id}")
    if body.actor == "AI_SYSTEM" and g.gate_decision != "AUTO_ROUTE":
        block(db, body=body, record_id=gid, tool="assign_department", rule="API_GUARD_HUMAN_QUEUE",
              reason=f"{gid} is in the human review queue (gate={g.gate_decision}); only an officer may assign it.")
    cat = db.get(Category, g.category_id) if g.category_id else None
    g.assigned_dept = dept.department_id
    g.assignee = body.assignee or (cat.default_assignee if cat and cat.responsible_department_id == dept.department_id
                                   else f"{dept.department_name} - Duty Officer (Demo)")
    if g.status in {"SUBMITTED", "IN_REVIEW", "REOPENED"}:
        change_status(db, g, "ASSIGNED", body.actor, note=f"Assigned to {dept.department_id}")
    append_audit(db, **body.audit_kwargs(), tool="assign_department", record_id=gid,
                 policy_rule=f"{g.gate_rule}: {g.gate_reason}" if g.gate_rule else None,
                 summary=f"Assigned to {dept.department_id} {dept.department_name}. {body.reason or ''}".strip())
    return grievance_view(g, cat, _history(db, gid))


@router.patch("/{gid}/status")
def update_status(gid: str, body: StatusIn, db: Session = Depends(get_db)):
    g = get_grievance(db, gid)
    cat = db.get(Category, g.category_id) if g.category_id else None
    if body.status == "CLOSED":
        raise HTTPException(409, "Only the citizen can close a case: POST /api/grievances/{id}/confirm")
    if body.status == "REOPENED":
        raise HTTPException(409, "Cases are reopened by a citizen dispute: POST /api/grievances/{id}/dispute")

    if body.status == "RESOLVED" and body.actor == "AI_SYSTEM":
        if not ai_may_resolve(cat):
            flags = (f"sensitive={cat.sensitive}, identity_hiding={cat.identity_hiding}, "
                     f"auto_resolution_allowed={cat.auto_resolution_allowed}") if cat else "category unknown"
            block(db, body=body, record_id=gid, tool="update_status", rule="API_GUARD_SENSITIVE",
                  reason=f"AI may not resolve {g.category_id or 'an unclassified case'} ({flags}).")
        if g.gate_decision != "AUTO_ROUTE":
            block(db, body=body, record_id=gid, tool="update_status", rule="API_GUARD_HUMAN_QUEUE",
                  reason=f"{gid} is in the human review queue (gate={g.gate_decision}).")

    old = g.status
    try:
        change_status(db, g, body.status, body.actor, note=body.note or body.reason)
    except InvalidTransition as e:
        db.rollback()
        raise HTTPException(409, str(e))
    if body.status == "RESOLVED":
        g.resolution_text = body.resolution_text or body.note
        g.resolution_actor = body.actor
    append_audit(db, **body.audit_kwargs(), tool="update_status", record_id=gid,
                 policy_rule=f"{g.gate_rule}: {g.gate_reason}" if g.gate_rule else None,
                 summary=f"Status {old} -> {body.status}. {body.reason or body.note or ''}".strip())
    return grievance_view(g, cat, _history(db, gid))


@router.post("/{gid}/confirm")
def citizen_confirm(gid: str, body: CitizenConfirmIn, db: Session = Depends(get_db)):
    """Citizen confirms the fix. This is the only way a case becomes CLOSED."""
    g = get_grievance(db, gid)
    if g.status != "RESOLVED":
        raise HTTPException(409, f"{gid} is {g.status}; only RESOLVED cases can be confirmed")
    change_status(db, g, "CLOSED", "CITIZEN", note=body.note or "Citizen confirmed the resolution")
    g.citizen_confirmed = True
    append_audit(db, actor="CITIZEN", tool="confirm_resolution", record_id=gid, trace_id=g.trace_id,
                 summary=f"Citizen confirmed; case closed. Resolved by {g.resolution_actor}.")
    cat = db.get(Category, g.category_id) if g.category_id else None
    return grievance_view(g, cat, _history(db, gid))


@router.post("/{gid}/dispute")
def citizen_dispute(gid: str, body: CitizenDisputeIn, db: Session = Depends(get_db)):
    """Citizen disputes the fix: reopen, raise priority, send to a human, raise an alert."""
    g = get_grievance(db, gid)
    if g.status not in {"RESOLVED", "CLOSED"}:
        raise HTTPException(409, f"{gid} is {g.status}; only RESOLVED or CLOSED cases can be disputed")
    reason, _ = mask_pii(body.reason)
    change_status(db, g, "REOPENED", "CITIZEN", note=f"Disputed: {reason}")
    g.dispute_count += 1
    if g.priority_score is not None:
        g.priority_score = round(min(g.priority_score * settings.dispute_priority_boost, 100.0), 1)
    g.gate_decision, g.gate_rule = "HUMAN_REVIEW", "R5_DISPUTED"
    g.gate_reason = f"Citizen disputed the resolution ({g.dispute_count}x); a human must review."
    db.add(Alert(type="DISPUTE", grievance_id=gid, message=f"{gid} disputed by citizen: {reason}"))
    append_audit(db, actor="CITIZEN", tool="dispute_resolution", record_id=gid, trace_id=g.trace_id,
                 policy_rule="R5_DISPUTED", summary=f"Citizen disputed; reopened and sent to human review. Reason: {reason}")
    cat = db.get(Category, g.category_id) if g.category_id else None
    return grievance_view(g, cat, _history(db, gid))
