from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import WebhookEvent
from app.db.session import get_db
from app.services.webhooks import UnknownWebhook, deliver
from app.utils import iso

router = APIRouter(prefix="/mock-webhooks", tags=["mock-webhooks"])


@router.post("/{webhook_id}")
def receive(webhook_id: str, payload: dict = Body(default_factory=dict), db: Session = Depends(get_db)):
    """Stand-in for a department system (MOCK-WEBHOOK-D001 ... D020)."""
    try:
        ack = deliver(db, webhook_id, payload)
    except UnknownWebhook:
        raise HTTPException(404, f"Unknown webhook {webhook_id}")
    db.commit()
    return ack


@router.get("/events")
def events(webhook_id: str | None = None, limit: int = Query(50, le=500), db: Session = Depends(get_db)):
    q = select(WebhookEvent).order_by(WebhookEvent.id.desc())
    if webhook_id:
        q = q.where(WebhookEvent.webhook_id == webhook_id)
    return [{"id": e.id, "webhook_id": e.webhook_id, "payload": e.payload, "received_at": iso(e.received_at)}
            for e in db.scalars(q.limit(limit))]
