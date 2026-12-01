from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import require_officer
from app.api.grievances import _actor, _run, get_grievance
from app.api.schemas import WorkOrderIn
from app.db.models import WorkOrder
from app.db.session import get_db
from app.services.actions import create_work_order as create_wo
from app.utils import iso

router = APIRouter(prefix="/api/work-orders", tags=["work-orders"], dependencies=[Depends(require_officer)])


def wo_dict(w: WorkOrder) -> dict:
    return {"id": w.id, "grievance_id": w.grievance_id, "department_id": w.department_id, "webhook_id": w.webhook_id,
            "title": w.title, "instructions": w.instructions, "estimated_days": w.estimated_days,
            "drafted_by": w.drafted_by, "payload": w.payload, "response": w.response, "status": w.status,
            "created_at": iso(w.created_at), "completed_at": iso(w.completed_at), "completion_note": w.completion_note}


@router.post("", status_code=201)
def create_work_order(body: WorkOrderIn, db: Session = Depends(get_db)):
    """Create a work order and fire the department's mock webhook (officer or agent)."""
    g = get_grievance(db, body.grievance_id)
    wo = _run(db, create_wo, db, g, _actor(body), details=body.details, department_id=body.department_id)
    return wo_dict(wo)


@router.get("")
def list_work_orders(grievance_id: str | None = None, db: Session = Depends(get_db)):
    q = select(WorkOrder).order_by(WorkOrder.id.desc())
    if grievance_id:
        q = q.where(WorkOrder.grievance_id == grievance_id)
    return [wo_dict(w) for w in db.scalars(q.limit(200))]
