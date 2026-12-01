from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import require_officer
from app.db.models import Alert, Category, Grievance, Incident
from app.db.session import get_db
from app.services.audit_chain import append_audit
from app.services.privacy import is_protected
from app.utils import iso

router = APIRouter(prefix="/api", tags=["incidents & alerts"], dependencies=[Depends(require_officer)])


@router.get("/incidents")
def list_incidents(status: str | None = None, db: Session = Depends(get_db)):
    q = select(Incident).order_by(Incident.created_at.desc())
    if status:
        q = q.where(Incident.status == status)
    return [{"id": i.id, "category_id": i.category_id, "taluka": i.taluka, "locality": i.locality,
             "status": i.status, "confirmed_by_officer": i.confirmed_by_officer, "member_count": i.member_count,
             "created_at": iso(i.created_at)} for i in db.scalars(q)]


@router.get("/incidents/{incident_id}")
def get_incident(incident_id: str, db: Session = Depends(get_db)):
    i = db.get(Incident, incident_id)
    if not i:
        raise HTTPException(404, f"Incident {incident_id} not found")
    rows = db.scalars(select(Grievance).where(Grievance.incident_id == incident_id).order_by(Grievance.created_at)).all()
    cat = db.get(Category, i.category_id)
    masked = bool(cat and cat.identity_hiding) or any(is_protected(g, cat) for g in rows)
    return {"id": i.id, "category_id": i.category_id, "subcategory": cat.subcategory if cat else None,
            "taluka": i.taluka, "locality": None if masked else i.locality,
            "status": i.status, "confirmed_by_officer": i.confirmed_by_officer, "members": [g.id for g in rows],
            "member_details": [{"id": g.id, "status": g.status, "created_at": iso(g.created_at),
                                "summary": None if is_protected(g, cat) else (g.description or g.raw_text)[:160],
                                "citizen_ref": g.citizen_ref} for g in rows]}


class OfficerIn(BaseModel):
    officer_id: str = Field(min_length=1, max_length=60)


class SplitIn(OfficerIn):
    grievance_id: str


@router.post("/incidents/{incident_id}/confirm")
def confirm_incident(incident_id: str, body: OfficerIn, db: Session = Depends(get_db)):
    """Officer confirms the AI's duplicate grouping."""
    i = db.get(Incident, incident_id)
    if not i:
        raise HTTPException(404, f"Incident {incident_id} not found")
    i.status, i.confirmed_by_officer = "CONFIRMED", True
    append_audit(db, actor="HUMAN_OFFICER", agent=body.officer_id, tool="confirm_incident", record_id=incident_id,
                 summary=f"Officer {body.officer_id} confirmed incident {incident_id} ({i.member_count} members)")
    return {"id": i.id, "status": i.status, "member_count": i.member_count}


@router.post("/incidents/{incident_id}/split")
def split_incident(incident_id: str, body: SplitIn, db: Session = Depends(get_db)):
    """Officer removes a grievance the AI wrongly grouped. The grievance keeps everything else."""
    i = db.get(Incident, incident_id)
    g = db.get(Grievance, body.grievance_id)
    if not i or not g or g.incident_id != incident_id:
        raise HTTPException(404, f"{body.grievance_id} is not in incident {incident_id}")
    g.incident_id = None
    db.flush()
    i.member_count = len(db.scalars(select(Grievance.id).where(Grievance.incident_id == incident_id)).all())
    if i.member_count <= 1:
        i.status = "SPLIT"
    append_audit(db, actor="HUMAN_OFFICER", agent=body.officer_id, tool="split_incident", record_id=body.grievance_id,
                 summary=f"Officer {body.officer_id} removed {body.grievance_id} from {incident_id}")
    return {"id": i.id, "status": i.status, "member_count": i.member_count}


@router.get("/alerts")
def list_alerts(acknowledged: bool | None = None, type: str | None = None,
                limit: int = Query(200, le=1000), db: Session = Depends(get_db)):
    q = select(Alert).order_by(Alert.id.desc())
    if acknowledged is not None:
        q = q.where(Alert.acknowledged == acknowledged)
    if type:
        q = q.where(Alert.type == type)
    return [{"id": a.id, "type": a.type, "grievance_id": a.grievance_id, "incident_id": a.incident_id,
             "risk": a.risk, "message": a.message, "explanation": a.explanation, "acknowledged": a.acknowledged,
             "created_at": iso(a.created_at)}
            for a in db.scalars(q.limit(limit))]


@router.patch("/alerts/{alert_id}/ack")
def ack_alert(alert_id: int, db: Session = Depends(get_db)):
    a = db.get(Alert, alert_id)
    if not a:
        raise HTTPException(404, f"Alert {alert_id} not found")
    a.acknowledged = True
    db.commit()
    return {"id": a.id, "acknowledged": True}
