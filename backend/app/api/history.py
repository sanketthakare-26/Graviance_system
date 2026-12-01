import math
import re

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import require_officer
from app.db.models import HistoryCase
from app.db.session import get_db
from app.services.embeddings import embed_one, get_embedder, get_history_index
from app.services.pii import mask_pii

router = APIRouter(prefix="/api/history", tags=["history"], dependencies=[Depends(require_officer)])
_WORD = re.compile(r"\w+", re.UNICODE)
_STOP = {"the", "and", "for", "has", "have", "been", "near", "please", "this", "that", "with", "not", "are", "was", "from"}


def _tokens(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if len(w) > 2 and w not in _STOP}


def history_dict(h: HistoryCase) -> dict:
    return {
        "grievance_id": h.grievance_id, "complaint_text": h.complaint_text, "category_id": h.category_id,
        "department_id": h.department_id, "taluka": h.taluka, "locality": h.locality,
        "submission_date": h.submission_date.isoformat(),
        "resolution_date": h.resolution_date.isoformat() if h.resolution_date else None,
        "status": h.status, "resolution_text": h.resolution_text, "citizen_feedback": h.citizen_feedback,
        "priority": h.priority, "sla_days": h.sla_days, "days_taken": h.days_taken, "breached_sla": h.breached_sla,
        "resolution_actor": h.resolution_actor, "ai_auto_closed": h.ai_auto_closed,
    }


@router.get("")
def list_history(category_id: str | None = None, taluka: str | None = None, status: str | None = None,
                 limit: int = Query(50, le=800), offset: int = 0, db: Session = Depends(get_db)):
    q = select(HistoryCase)
    if category_id:
        q = q.where(HistoryCase.category_id == category_id)
    if taluka:
        q = q.where(HistoryCase.taluka == taluka)
    if status:
        q = q.where(HistoryCase.status == status)
    return [history_dict(h) for h in db.scalars(q.order_by(HistoryCase.grievance_id).limit(limit).offset(offset))]


@router.get("/search")
def search_history(q: str = Query(min_length=2), k: int = Query(5, ge=1, le=20), db: Session = Depends(get_db)):
    """Top-k similar past cases using multilingual embeddings (a Marathi or Hindi query matches
    the English history). Falls back to keyword overlap if the embedding service is down."""
    try:
        vec = embed_one(mask_pii(q)[0])
        idx = get_history_index(db)
        by_id = {h.grievance_id: h for h in db.scalars(select(HistoryCase))}
        return {"method": f"embedding cosine ({get_embedder().name})", "results": [
            {**history_dict(by_id[r["grievance_id"]]), "score": r["similarity"]} for r in idx.search(vec, k)]}
    except Exception:
        pass
    qt = _tokens(q)
    scored = []
    for h in db.scalars(select(HistoryCase)):
        ht = _tokens(h.complaint_text)
        overlap = len(qt & ht)
        if overlap:
            scored.append((overlap / math.sqrt(len(qt) * len(ht)), h))
    scored.sort(key=lambda x: x[0], reverse=True)
    return {"method": "keyword-overlap (fallback: embeddings unavailable)", "results": [
        {**history_dict(h), "score": round(s, 3)} for s, h in scored[:k]]}
