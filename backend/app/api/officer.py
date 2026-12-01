"""Officer dashboard endpoints: correct a category, escalate, copilot reply, queue summary,
hotspot map, and "Ask the district". Contact details never leave the backend."""
import uuid
from collections import defaultdict
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.auth import require_officer
from app.agents.copilot import draft_reply
from app.agents.sql_agent import AskError, ask
from app.api.grievances import _run, _view, get_grievance
from app.db.models import Alert, Category, Grievance, OfficerCorrection
from app.db.session import get_db
from app.services.actions import change_category, escalate
from app.services.audit_chain import append_audit
from app.services.geo import TALUKA_COORDS
from app.services.lifecycle import OPEN_STATUSES
from app.services.llm import LLMError, get_llm
from app.services.notify import notify_officer_reply
from app.services.privacy import is_protected
from app.services.tracing import flush, trace_root
from app.utils import utcnow

router = APIRouter(tags=["officer"], dependencies=[Depends(require_officer)])


class CategoryIn(BaseModel):
    officer_id: str = Field(min_length=1, max_length=60)
    category_id: str
    reason: str = Field(min_length=2, max_length=500)


class EscalateIn(BaseModel):
    officer_id: str = Field(min_length=1, max_length=60)
    reason: str = Field(min_length=2, max_length=500)


class DraftReplyIn(BaseModel):
    officer_id: str = Field(min_length=1, max_length=60)
    note: str | None = Field(default=None, max_length=500)


class ReplyIn(BaseModel):
    officer_id: str = Field(min_length=1, max_length=60)
    message: str = Field(min_length=2, max_length=1500)


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    officer_id: str | None = None


@router.patch("/api/grievances/{gid}/category")
def correct_category(gid: str, body: CategoryIn, db: Session = Depends(get_db)):
    """Officer fixes the AI's category; saved as a classifier example (learning loop)."""
    g = get_grievance(db, gid)
    _run(db, change_category, db, g, body.category_id, body.officer_id, body.reason)
    return _view(db, g)


@router.post("/api/grievances/{gid}/escalate")
def escalate_case(gid: str, body: EscalateIn, db: Session = Depends(get_db)):
    g = get_grievance(db, gid)
    ack = escalate(db, g, body.officer_id, body.reason)
    return {**_view(db, g), "escalation": ack}


@router.post("/api/grievances/{gid}/draft-reply")
def copilot_draft(gid: str, body: DraftReplyIn, db: Session = Depends(get_db)):
    """AI draft of a reply in the citizen's language. Nothing is sent until the officer approves."""
    g = get_grievance(db, gid)
    with trace_root("OfficerCopilot", trace_id=g.trace_id, session_id=g.id, as_type="agent", tags=["copilot"],
                    input={"grievance_id": g.id, "note": body.note}) as obs:
        try:
            draft, model = draft_reply(get_llm(), db, g, body.note)
        except LLMError:
            raise HTTPException(503, "The copilot is busy; please write the reply yourself or try again.")
        obs.update(output=draft)
    append_audit(db, actor="AI_SYSTEM", agent="OfficerCopilot", model=model, confidence=0.8, tool="draft_reply",
                 record_id=g.id, trace_id=g.trace_id,
                 summary=f"Drafted a {draft['language']} reply for {body.officer_id} to review (not sent)")
    flush()
    return draft


@router.post("/api/grievances/{gid}/reply")
def officer_reply(gid: str, body: ReplyIn, db: Session = Depends(get_db)):
    """Send the officer-approved message (in-app + WhatsApp/email; sensitive cases in-app only)."""
    g = get_grievance(db, gid)
    sent = notify_officer_reply(db, g, body.message.strip(), body.officer_id)
    return {"sent": [{"channel": n.channel, "status": n.status, "recipient": n.recipient_masked} for n in sent]}


@router.get("/api/officer/summary")
def summary(db: Session = Depends(get_db)):
    """Headline numbers for the dashboard."""
    now = utcnow()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)

    def count(*where):
        return db.scalar(select(func.count()).select_from(Grievance).where(*where)) or 0

    open_ = Grievance.status.in_(OPEN_STATUSES)
    return {
        "open": count(open_),
        "human_queue": count(open_, Grievance.gate_decision == "HUMAN_REVIEW"),
        "auto_routed_today": count(Grievance.gate_decision == "AUTO_ROUTE", Grievance.created_at >= today),
        "filed_today": count(Grievance.created_at >= today),
        "overdue": count(open_, Grievance.due_at < now),
        "due_24h": count(open_, Grievance.due_at >= now, Grievance.due_at < now + timedelta(hours=24)),
        "unacknowledged_alerts": db.scalar(select(func.count()).select_from(Alert).where(Alert.acknowledged.is_(False))) or 0,
        "open_incidents": db.scalar(select(func.count(func.distinct(Grievance.incident_id))).where(
            open_, Grievance.incident_id.is_not(None))) or 0,
        "officer_corrections": db.scalar(select(func.count()).select_from(OfficerCorrection)) or 0,
    }


@router.get("/api/map/hotspots")
def hotspots(days: int = Query(30, ge=1, le=365), db: Session = Depends(get_db)):
    """Complaints per taluka (taluka centres only; never exact points, so sensitive cases stay anonymous)."""
    since = utcnow() - timedelta(days=days)
    cats = {c.category_id: c for c in db.scalars(select(Category))}
    agg: dict[str, dict] = defaultdict(lambda: {"total": 0, "open": 0, "sensitive": 0, "overdue": 0,
                                                "by_category": defaultdict(int), "risk_sum": 0.0, "risk_n": 0})
    now = utcnow()
    for g in db.scalars(select(Grievance).where(Grievance.created_at >= since, Grievance.taluka.is_not(None))):
        a = agg[g.taluka]
        a["total"] += 1
        cat = cats.get(g.category_id)
        if g.status in OPEN_STATUSES:
            a["open"] += 1
            if g.due_at and g.due_at < now:
                a["overdue"] += 1
            if g.breach_risk is not None:
                a["risk_sum"] += g.breach_risk
                a["risk_n"] += 1
        if is_protected(g, cat):
            a["sensitive"] += 1
        else:  # sensitive categories are counted, never itemised on the map
            a["by_category"][cat.subcategory if cat else "Unclassified"] += 1
    out = []
    for taluka, (lat, lng) in TALUKA_COORDS.items():
        a = agg.get(taluka)
        if not a:
            out.append({"taluka": taluka, "lat": lat, "lng": lng, "total": 0, "open": 0, "sensitive": 0,
                        "overdue": 0, "avg_breach_risk": None, "top_categories": []})
            continue
        top = sorted(a["by_category"].items(), key=lambda kv: -kv[1])[:3]
        out.append({"taluka": taluka, "lat": lat, "lng": lng, "total": a["total"], "open": a["open"],
                    "sensitive": a["sensitive"], "overdue": a["overdue"],
                    "avg_breach_risk": round(a["risk_sum"] / a["risk_n"], 2) if a["risk_n"] else None,
                    "top_categories": [{"name": n, "count": c} for n, c in top]})
    return {"days": days, "talukas": out}


@router.post("/api/ask")
def ask_the_district(body: AskIn, db: Session = Depends(get_db)):
    """Plain-language question -> read-only SQL over PII-free views -> rows + chart hint."""
    with trace_root("AskTheDistrict", trace_id=uuid.uuid4().hex, as_type="agent", tags=["sql"],
                    input={"question": body.question}) as obs:
        try:
            result = ask(get_llm(), body.question)
        except LLMError:
            raise HTTPException(503, "The assistant is busy; please try again.")
        except AskError as e:
            raise HTTPException(422, str(e))
        obs.update(output={k: result[k] for k in ("sql", "explanation", "columns", "truncated")})
    append_audit(db, actor="AI_SYSTEM", agent="SQLAgent", model=result["model"], confidence=0.8, tool="ask_the_district",
                 summary=f"Q: {body.question[:200]} | SQL: {result['sql'][:280]}")
    flush()
    return result
