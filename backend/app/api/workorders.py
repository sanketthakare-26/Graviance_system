from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.grievances import block, get_grievance
from app.api.schemas import WorkOrderIn
from app.db.models import Category, Department, WorkOrder
from app.db.session import get_db
from app.services.audit_chain import append_audit
from app.services.lifecycle import can_transition, change_status
from app.services.webhooks import deliver
from app.utils import iso

router = APIRouter(prefix="/api/work-orders", tags=["work-orders"])


def _next_wo_id(db: Session) -> str:
    last = db.scalar(select(WorkOrder.id).order_by(WorkOrder.id.desc()).limit(1))
    return f"WO-{(int(last.split('-')[1]) + 1) if last else 1:05d}"


def wo_dict(w: WorkOrder) -> dict:
    return {"id": w.id, "grievance_id": w.grievance_id, "department_id": w.department_id, "webhook_id": w.webhook_id,
            "payload": w.payload, "response": w.response, "status": w.status, "created_at": iso(w.created_at)}


@router.post("", status_code=201)
def create_work_order(body: WorkOrderIn, db: Session = Depends(get_db)):
    """Create a work order and fire the department's mock webhook."""
    g = get_grievance(db, body.grievance_id)
    cat = db.get(Category, g.category_id) if g.category_id else None
    dept_id = body.department_id or g.assigned_dept or (cat.responsible_department_id if cat else None)
    dept = db.get(Department, dept_id) if dept_id else None
    if not dept:
        raise HTTPException(422, "No department given and none could be inferred")
    if body.actor == "AI_SYSTEM" and g.gate_decision != "AUTO_ROUTE":
        block(db, body=body, record_id=g.id, tool="create_work_order", rule="API_GUARD_HUMAN_QUEUE",
              reason=f"{g.id} is in the human review queue (gate={g.gate_decision}).")

    masked = bool(cat and cat.identity_hiding)
    wo_id = _next_wo_id(db)
    payload = {
        "work_order_id": wo_id, "grievance_id": g.id, "category_id": g.category_id,
        "subcategory": cat.subcategory if cat else None, "taluka": g.taluka,
        "locality": None if masked else g.locality, "priority_score": g.priority_score,
        "due_at": iso(g.due_at), "details": body.details, "issued_by": body.actor,
    }
    wo = WorkOrder(id=wo_id, grievance_id=g.id, department_id=dept.department_id,
                   webhook_id=dept.mock_webhook_id, payload=payload)
    db.add(wo)
    wo.response = deliver(db, dept.mock_webhook_id, payload)
    wo.status = "SENT"
    if not g.assigned_dept:
        g.assigned_dept = dept.department_id
    if g.status != "IN_PROGRESS" and can_transition(g.status, "IN_PROGRESS"):
        change_status(db, g, "IN_PROGRESS", body.actor, note=f"Work order {wo_id} sent to {dept.department_id}")
    append_audit(db, **body.audit_kwargs(), tool="create_work_order+fire_webhook", record_id=g.id,
                 policy_rule=f"{g.gate_rule}: {g.gate_reason}" if g.gate_rule else None,
                 summary=f"{wo_id} sent to {dept.mock_webhook_id} ({dept.department_name}). {body.reason or ''}".strip())
    return wo_dict(wo)


@router.get("")
def list_work_orders(grievance_id: str | None = None, db: Session = Depends(get_db)):
    q = select(WorkOrder).order_by(WorkOrder.id.desc())
    if grievance_id:
        q = q.where(WorkOrder.grievance_id == grievance_id)
    return [wo_dict(w) for w in db.scalars(q.limit(200))]
