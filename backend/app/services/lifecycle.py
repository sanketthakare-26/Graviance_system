"""Grievance status machine. Every change writes a status_history row for that grievance.

SUBMITTED -> IN_REVIEW | ASSIGNED
IN_REVIEW -> ASSIGNED | IN_PROGRESS | RESOLVED
ASSIGNED  -> IN_REVIEW | IN_PROGRESS | RESOLVED
IN_PROGRESS -> IN_REVIEW | RESOLVED
RESOLVED  -> CLOSED (citizen confirms) | REOPENED (citizen disputes) | IN_PROGRESS
CLOSED    -> REOPENED (citizen disputes)
REOPENED  -> IN_REVIEW | ASSIGNED | IN_PROGRESS | RESOLVED

There is deliberately no REJECTED state: the AI can never reject a complaint.
"""
from sqlalchemy.orm import Session

from app.db.models import Grievance, StatusHistory
from app.utils import utcnow

TRANSITIONS: dict[str, set[str]] = {
    "SUBMITTED": {"IN_REVIEW", "ASSIGNED"},
    "IN_REVIEW": {"ASSIGNED", "IN_PROGRESS", "RESOLVED"},
    "ASSIGNED": {"IN_REVIEW", "IN_PROGRESS", "RESOLVED"},
    "IN_PROGRESS": {"IN_REVIEW", "RESOLVED"},
    "RESOLVED": {"CLOSED", "REOPENED", "IN_PROGRESS"},
    "CLOSED": {"REOPENED"},
    "REOPENED": {"IN_REVIEW", "ASSIGNED", "IN_PROGRESS", "RESOLVED"},
}
STATUSES = list(TRANSITIONS)
OPEN_STATUSES = {"SUBMITTED", "IN_REVIEW", "ASSIGNED", "IN_PROGRESS", "REOPENED"}


class InvalidTransition(ValueError):
    pass


def can_transition(old: str, new: str) -> bool:
    return new in TRANSITIONS.get(old, set())


def change_status(db: Session, g: Grievance, new: str, actor: str, note: str | None = None) -> None:
    old = g.status
    if not can_transition(old, new):
        raise InvalidTransition(f"{g.id}: cannot go from {old} to {new}")
    now = utcnow()
    g.status = new
    g.updated_at = now
    if new == "RESOLVED":
        g.resolved_at = now
    if new == "CLOSED":
        g.closed_at = now
    if new == "REOPENED":
        g.resolved_at = None
        g.closed_at = None
        g.citizen_confirmed = False
    db.add(StatusHistory(grievance_id=g.id, old_status=old, new_status=new, actor=actor, note=note, timestamp=now))
