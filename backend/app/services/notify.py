"""Citizen notifications: in-app always, plus email or WhatsApp depending on the contact.

Providers are mocks for now: they record the message in the `notifications` table (the
outbox) and report SENT. A real provider (Twilio WhatsApp sandbox, Resend/Mailtrap email)
plugs in at _deliver() without changing callers.

Rules:
- Messages come from fixed templates (services/messages.py), never free LLM text.
- Sensitive (identity-hiding) cases get neutral templates that never name the problem.
- The recipient is stored masked ("******3210"); message bodies contain no personal data.
- One SYSTEM audit row per event (templated sends are not an AI decision).
"""
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Category, Department, Grievance, Notification
from app.services.audit_chain import append_audit
from app.services.events import emit
from app.services.messages import render
from app.services.privacy import is_protected
from app.services.tracing import observe

PHONE_RE = re.compile(r"^\+?(?:91)?[\s-]?[6-9]\d{4}[\s-]?\d{5}$")
EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+(?:\.[\w-]+)+$")
SENSITIVE_VARIANTS = {"registered_human": "registered_sensitive", "resolved": "resolved_sensitive"}


def external_channel(contact: str | None) -> str | None:
    if not contact:
        return None
    c = contact.strip()
    if EMAIL_RE.match(c):
        return "email"
    if PHONE_RE.match(c):
        return "whatsapp"
    return None


def mask_recipient(contact: str, channel: str) -> str:
    c = contact.strip()
    if channel == "email":
        user, _, domain = c.partition("@")
        return f"{user[:1]}***@{domain}"
    digits = re.sub(r"\D", "", c)
    return "******" + digits[-4:]


def _deliver(channel: str, contact: str | None, message: str) -> tuple[str, str, str | None]:
    """Returns (provider, status, error). Mock providers always succeed."""
    if channel == "in_app":
        return "in-app", "SENT", None
    if channel == "email":
        return "mock-email", "SENT", None
    if channel == "whatsapp":
        return "mock-whatsapp", "SENT", None
    return "none", "FAILED", f"unknown channel {channel}"


def notify_citizen(db: Session, g: Grievance, event: str, **fields) -> list[Notification]:
    cat = db.get(Category, g.category_id) if g.category_id else None
    sensitive = is_protected(g, cat)
    if sensitive and event in SENSITIVE_VARIANTS:
        event = SENSITIVE_VARIANTS[event]
    dept = db.get(Department, g.assigned_dept) if g.assigned_dept else None
    values = {"id": g.id, "dept": dept.department_name if dept else None,
              "due": g.due_at.date().isoformat() if g.due_at else None, **fields}
    if sensitive:
        values["resolution"] = None  # never repeat details of a sensitive case outside the app
    message = render(event, g.language, **values)

    channels = ["in_app"]
    ext = external_channel(g.contact)
    if ext:
        channels.append(ext)

    sent = []
    with observe(f"notify:{event}", as_type="tool", input={"grievance_id": g.id, "channels": channels}) as obs:
        for ch in channels:
            provider, status, error = _deliver(ch, g.contact, message)
            n = Notification(grievance_id=g.id, event=event, channel=ch, language=g.language, message=message,
                             recipient_masked=mask_recipient(g.contact, ch) if ch != "in_app" and g.contact else None,
                             provider=provider, status=status, error=error)
            db.add(n)
            sent.append(n)
        obs.update(output={"event": event, "channels": channels, "message": message})
    append_audit(db, actor="SYSTEM", agent="Notifier", tool="notify", record_id=g.id, trace_id=g.trace_id,
                 summary=f"{event} -> " + ", ".join(f"{n.channel}:{n.status}" for n in sent))
    emit("agent_end", agent="Notify", grievance_id=g.id, trace_id=g.trace_id,
         output={"event": event, "channels": [n.channel for n in sent]})
    return sent


def notify_officer_reply(db: Session, g: Grievance, message: str, officer_id: str) -> list[Notification]:
    """A message an officer reviewed and approved (possibly drafted by the copilot).
    Sensitive cases: in-app only, so details never land on a possibly shared phone."""
    cat = db.get(Category, g.category_id) if g.category_id else None
    sensitive = is_protected(g, cat)
    channels = ["in_app"]
    ext = external_channel(g.contact)
    if ext and not sensitive:
        channels.append(ext)
    sent = []
    for ch in channels:
        provider, status, error = _deliver(ch, g.contact, message)
        n = Notification(grievance_id=g.id, event="officer_reply", channel=ch, language=g.language, message=message,
                         recipient_masked=mask_recipient(g.contact, ch) if ch != "in_app" and g.contact else None,
                         provider=provider, status=status, error=error)
        db.add(n)
        sent.append(n)
    append_audit(db, actor="HUMAN_OFFICER", agent=officer_id, tool="officer_reply", record_id=g.id, trace_id=g.trace_id,
                 summary=f"Officer reply sent -> " + ", ".join(f"{n.channel}:{n.status}" for n in sent)
                         + (" (sensitive: in-app only)" if sensitive else ""))
    return sent


def notifications_for(db: Session, gid: str) -> list[Notification]:
    return list(db.scalars(select(Notification).where(Notification.grievance_id == gid).order_by(Notification.id)))
