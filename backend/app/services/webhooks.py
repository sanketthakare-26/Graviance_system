"""Mock department webhooks (MOCK-WEBHOOK-D001 ... D020).

The department directory's webhook IDs are placeholders, so the backend receives them
itself and stores every delivery in webhook_events. Swap deliver() for an HTTP POST to
n8n later without changing callers.
"""
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Department, WebhookEvent


class UnknownWebhook(LookupError):
    pass


def deliver(db: Session, webhook_id: str, payload: dict) -> dict:
    exists = db.scalar(select(Department.department_id).where(Department.mock_webhook_id == webhook_id))
    if not exists:
        raise UnknownWebhook(webhook_id)
    event = WebhookEvent(webhook_id=webhook_id, payload=payload)
    db.add(event)
    db.flush()
    return {"received": True, "webhook_id": webhook_id, "event_id": event.id,
            "ack_id": f"ACK-{secrets.token_hex(4).upper()}", "department_id": exists}
