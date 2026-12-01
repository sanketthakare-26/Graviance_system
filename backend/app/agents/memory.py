"""Memory Agent: top-k similar past cases, returned as EVIDENCE.

The evidence is shown to officers and used for the kNN confidence vote, but it is never
allowed to set the category or change the policy decision.
"""
from statistics import median

import numpy as np
from sqlalchemy.orm import Session

from app.config import settings
from app.services.embeddings import get_history_index


def recall(db: Session, query_vec: np.ndarray, k: int | None = None) -> list[dict]:
    return get_history_index(db).search(query_vec, k or settings.memory_top_k)


def evidence_summary(cases: list[dict], category_id: str | None = None) -> str:
    resolved = [c for c in cases if c["days_taken"] is not None]
    if not cases:
        return "No similar past cases found."
    if not resolved:
        ids = ", ".join(c["grievance_id"] for c in cases[:3])
        return f"Similar past cases {ids} are still open; no resolution evidence yet."
    parts = [f'{c["grievance_id"]} ({c["days_taken"]} days: "{c["resolution_text"][:70]}")' for c in resolved[:3]]
    days = [c["days_taken"] for c in resolved if category_id is None or c["category_id"] == category_id]
    typical = f" Typical time for matching cases: {median(days):g} days." if days else ""
    return "Similar past cases: " + "; ".join(parts) + "." + typical
