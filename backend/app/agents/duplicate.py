"""Duplicate Agent: group complaints about the same real-world problem.

Candidates: open grievances of the SAME category in the SAME taluka from the last 72 h.

    score = 0.6 * meaning + 0.25 * same locality (0.15 if same taluka only) + 0.15 * time decay

meaning rescales raw cosine, because multilingual embeddings give even unrelated civic
complaints a cosine around 0.75, and true cross-language duplicates land at 0.93-0.96
(measured, see README section 9):
    meaning = clip((cosine - floor) / (ceiling - floor), 0, 1)    floor 0.82, ceiling 0.93

>= 0.80 -> linked to an incident (created if needed), officer can confirm or split
0.65-0.80 -> only suggested to the officer
Identity-hiding (sensitive) categories are never auto-linked, only suggested.
Every grievance keeps its own ID, status trail and updates.
"""
from datetime import timedelta

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Category, Grievance, Incident
from app.services.lifecycle import OPEN_STATUSES
from app.services.privacy import is_protected
from app.utils import utcnow


def meaning_score(cosine: float) -> float:
    floor, ceiling = settings.dup_cosine_floor, settings.dup_cosine_ceiling
    return float(np.clip((cosine - floor) / (ceiling - floor), 0.0, 1.0))


def find_duplicates(db: Session, g: Grievance, vec: np.ndarray) -> list[dict]:
    if not g.category_id or not g.taluka:
        return []
    since = utcnow() - timedelta(hours=settings.dup_window_hours)
    q = select(Grievance).where(Grievance.id != g.id, Grievance.category_id == g.category_id,
                                Grievance.taluka == g.taluka, Grievance.created_at >= since,
                                Grievance.status.in_(OPEN_STATUSES), Grievance.embedding.is_not(None))
    out = []
    for c in db.scalars(q):
        other = np.asarray(c.embedding, dtype=np.float32)
        if other.shape != vec.shape:  # embedded by a different model (e.g. offline drill): not comparable
            continue
        cos = float(np.dot(vec, other))
        meaning = meaning_score(cos)
        same_loc = bool(g.locality and c.locality and g.locality.lower() == c.locality.lower())
        loc = 0.25 if same_loc else 0.15
        hours = max((g.created_at - c.created_at).total_seconds() / 3600, 0)
        decay = max(0.0, 1 - hours / settings.dup_window_hours)
        score = round(0.6 * meaning + loc + 0.15 * decay, 4)
        out.append({"grievance_id": c.id, "incident_id": c.incident_id, "score": score, "cosine": round(cos, 4),
                    "meaning": round(meaning, 3), "same_locality": same_loc, "hours_apart": round(hours, 1)})
    return sorted(out, key=lambda x: -x["score"])


def _next_incident_id(db: Session) -> str:
    last = db.scalar(select(Incident.id).order_by(Incident.id.desc()).limit(1))
    return f"INC-{(int(last.split('-')[1]) + 1) if last else 1:04d}"


def _recount(db: Session, inc: Incident) -> None:
    db.flush()
    inc.member_count = db.scalar(select(func.count()).select_from(Grievance).where(Grievance.incident_id == inc.id))
    inc.updated_at = utcnow()


def link_or_suggest(db: Session, g: Grievance, cat: Category, candidates: list[dict]) -> dict:
    likely = [c for c in candidates if c["score"] >= settings.dup_likely_threshold]
    suggest = [c for c in candidates if settings.dup_suggest_threshold <= c["score"] < settings.dup_likely_threshold]
    if likely and is_protected(g, cat):  # never auto-group sensitive cases
        suggest, likely = likely + suggest, []
    g.duplicate_suggestions = suggest[:5] or None
    if not likely:
        return {"action": "suggested" if suggest else "none", "incident_id": None, "best": (suggest or [None])[0]}

    best = likely[0]
    other = db.get(Grievance, best["grievance_id"])
    if other.incident_id:
        inc = db.get(Incident, other.incident_id)
        created = False
    else:
        inc = Incident(id=_next_incident_id(db), category_id=g.category_id, taluka=g.taluka, locality=g.locality)
        db.add(inc)
        db.flush()
        other.incident_id = inc.id
        created = True
    g.incident_id = inc.id
    _recount(db, inc)
    return {"action": "linked", "incident_id": inc.id, "created_incident": created, "best": best,
            "member_count": inc.member_count}
