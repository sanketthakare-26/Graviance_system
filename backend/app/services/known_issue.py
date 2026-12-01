"""Repeat-complaint notice: before a citizen files, tell them if the same problem is already
being handled nearby ("Known incident INC-0007, Sanitation Department, expected by ...").

Uses the Duplicate agent's scoring (meaning + place + time), without a category because the
draft has not been classified yet. The citizen can still file: nothing is blocked, and
filing anyway simply joins the incident through the normal pipeline.

Privacy: never reveals another citizen's text, ID or contact; sensitive / identity-hiding
cases are never shown at all.
"""
from datetime import timedelta

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.duplicate import meaning_score
from app.config import settings
from app.db.models import Category, Department, Grievance
from app.services.embeddings import embed_one
from app.services.lifecycle import OPEN_STATUSES
from app.services.messages import status_label
from app.services.privacy import is_protected
from app.utils import utcnow


def find_known_issue(db: Session, *, description_en: str, taluka: str | None, locality: str | None,
                     lang: str | None) -> dict | None:
    if not taluka or not description_en:
        return None
    try:
        vec = embed_one(description_en)
    except Exception:
        return None  # the notice is a convenience; never block intake on it
    now = utcnow()
    since = now - timedelta(hours=settings.dup_window_hours)
    cats = {c.category_id: c for c in db.scalars(select(Category))}
    best, best_score = None, 0.0
    for g in db.scalars(select(Grievance).where(Grievance.taluka == taluka, Grievance.created_at >= since,
                                                Grievance.status.in_(OPEN_STATUSES), Grievance.embedding.is_not(None))):
        cat = cats.get(g.category_id)
        if cat is None or is_protected(g, cat):
            continue
        other = np.asarray(g.embedding, dtype=np.float32)
        if other.shape != vec.shape:
            continue
        cos = float(np.dot(vec, other))
        same_loc = bool(locality and g.locality and locality.lower() == g.locality.lower())
        hours = max((now - g.created_at).total_seconds() / 3600, 0)
        score = 0.6 * meaning_score(cos) + (0.25 if same_loc else 0.15) + 0.15 * max(0.0, 1 - hours / settings.dup_window_hours)
        if score > best_score:
            best, best_score = g, score
    if best is None or best_score < settings.dup_likely_threshold:
        return None
    dept = db.get(Department, best.assigned_dept) if best.assigned_dept else None
    return {"incident_id": best.incident_id, "category": cats[best.category_id].subcategory,
            "status": best.status, "status_label": status_label(best.status, lang),
            "department": dept.department_name if dept else None,
            "expected_by": best.due_at.date().isoformat() if best.due_at else None,
            "score": round(best_score, 3), "can_still_file": True}
