from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import require_officer
from app.agents.policy_gate import GATE_VERSION
from app.api.grievances import _run
from app.db.models import Grievance, WebhookEvent, WorkOrder
from app.db.session import get_db
from app.services.actions import Actor, complete_work_order
from app.services.tracing import flush, trace_root
from app.services.webhooks import UnknownWebhook, deliver
from app.utils import iso

router = APIRouter(prefix="/mock-webhooks", tags=["mock-webhooks"], dependencies=[Depends(require_officer)])


class CompletionIn(BaseModel):
    work_order_id: str
    success: bool = True
    note: str | None = Field(default=None, max_length=1000)


@router.post("/{webhook_id}")
def receive(webhook_id: str, payload: dict = Body(default_factory=dict), db: Session = Depends(get_db)):
    """Stand-in for a department system (MOCK-WEBHOOK-D001 ... D020)."""
    try:
        ack = deliver(db, webhook_id, payload)
    except UnknownWebhook:
        raise HTTPException(404, f"Unknown webhook {webhook_id}")
    db.commit()
    return ack


@router.post("/{webhook_id}/complete")
def department_reports_back(webhook_id: str, body: CompletionIn, db: Session = Depends(get_db)):
    """The mock department reports a work order done (or failed).
    AUTO-path case -> the Action agent marks it RESOLVED and asks the citizen to confirm/dispute.
    Human-handled case -> an officer is asked to verify (the AI never resolves those).
    Failed -> back to an officer (R7_WORK_ORDER_FAILED)."""
    wo = db.get(WorkOrder, body.work_order_id)
    if not wo or wo.webhook_id != webhook_id:
        raise HTTPException(404, f"Work order {body.work_order_id} was not sent to {webhook_id}")
    g = db.get(Grievance, wo.grievance_id)
    actor = Actor(actor="AI_SYSTEM", agent="ActionAgent", model=GATE_VERSION, confidence=g.confidence or 0.0,
                  trace_id=g.trace_id, reason=f"Department {wo.department_id} reported {wo.id} complete")
    with trace_root("DepartmentUpdate", trace_id=g.trace_id, session_id=g.id, as_type="agent", tags=["department"],
                    input=body.model_dump()) as root:
        result = _run(db, complete_work_order, db, wo, success=body.success, note=body.note, actor=actor)
        root.update(output=result)
    flush()
    return {"work_order_id": wo.id, "work_order_status": wo.status, "grievance_id": g.id, **result}


@router.get("/events")
def events(webhook_id: str | None = None, limit: int = Query(50, le=500), db: Session = Depends(get_db)):
    q = select(WebhookEvent).order_by(WebhookEvent.id.desc())
    if webhook_id:
        q = q.where(WebhookEvent.webhook_id == webhook_id)
    return [{"id": e.id, "webhook_id": e.webhook_id, "payload": e.payload, "received_at": iso(e.received_at)}
            for e in db.scalars(q.limit(limit))]
