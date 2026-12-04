"""Multilingual embeddings + the in-memory history index (case memory).

The 800 history texts (690 unique) are embedded once and cached on disk under
data/cache/, keyed by model + dimension + text hash, so restarts cost nothing.
Vectors are L2-normalised, so cosine similarity is a dot product.

CLI:  python -m app.services.embeddings build     (embed + cache history now)
      python -m app.services.embeddings calibrate (print cosine spread, same vs different category)
"""
import hashlib
import json
import re
import sys
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from typing import Protocol

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import HistoryCase

BATCH = 90  # free tier counts every text: 100 texts/minute
EMBED_USAGE = {"calls": 0, "texts": 0}  # for cost per grievance in eval/
_embed_lock = threading.Lock()


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> np.ndarray: ...


def _normalise(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v, axis=1, keepdims=True)
    n[n == 0] = 1.0
    return (v / n).astype(np.float32)


class GeminiEmbedder:
    def __init__(self, api_key: str, model: str, dim: int, timeout_s: float):
        from google import genai
        from google.genai import types

        self._types = types
        # SDK retries off: we retry ourselves, patiently for batch builds and briefly inside a citizen's request.
        self._client = genai.Client(api_key=api_key, http_options=types.HttpOptions(
            timeout=int(timeout_s * 1000), retry_options=types.HttpRetryOptions(attempts=1)))
        self.model, self.dim = model, dim
        self.name = f"{model}-{dim}"

    def embed(self, texts: list[str], patient: bool | None = None) -> np.ndarray:
        """patient=True (default for batches: the one-off history build) waits out rate limits for minutes.
        A single text is a live request: one short retry (<= 3 s), then fail fast so the pipeline's
        fail-safe takes over instead of a citizen waiting minutes (seen when the free quota ran out)."""
        patient = len(texts) > 1 if patient is None else patient
        max_wait_retries, max_wait = (6, 65.0) if patient else (1, 3.0)
        out = []
        for i in range(0, len(texts), BATCH):
            for attempt in range(max_wait_retries + 1):
                try:
                    resp = self._client.models.embed_content(
                        model=self.model, contents=texts[i:i + BATCH],
                        config=self._types.EmbedContentConfig(task_type="SEMANTIC_SIMILARITY",
                                                              output_dimensionality=self.dim))
                    break
                except Exception as e:  # free tier: 100 texts/minute -> wait as told, then retry
                    if "RESOURCE_EXHAUSTED" not in str(e) or attempt == max_wait_retries:
                        raise
                    m = re.search(r"retry in ([\d.]+)s", str(e))
                    wait = min(float(m.group(1)) + 1 if m else 30.0, max_wait)
                    if not patient and m and float(m.group(1)) > max_wait:
                        raise  # quota will not come back within a request's patience
                    time.sleep(wait)
            out.extend(e.values for e in resp.embeddings)
            with _embed_lock:
                EMBED_USAGE["texts"] += len(texts[i:i + BATCH])
                EMBED_USAGE["calls"] += 1
        return _normalise(np.array(out, dtype=np.float32))


_override: ContextVar["Embedder | None"] = ContextVar("embedder_override", default=None)


@contextmanager
def use_embedder(embedder: "Embedder"):
    """Context-local embedder override (offline drill). The history index is cached per embedder."""
    token = _override.set(embedder)
    try:
        yield embedder
    finally:
        _override.reset(token)


def get_embedder() -> Embedder:
    return _override.get() or _configured_embedder()


@lru_cache(maxsize=1)
def _configured_embedder() -> Embedder:
    if settings.embedding_provider == "fake" or not settings.google_api_key.strip():
        # no key -> every Gemini embedding call would fail; the offline embedder keeps memory + duplicates working
        from app.services.fake_ai import FakeEmbedder

        return FakeEmbedder()
    return GeminiEmbedder(settings.google_api_key, settings.embedding_model, settings.embedding_dim, settings.llm_timeout_s)


def embed_one(text: str) -> np.ndarray:
    return get_embedder().embed([text])[0]


class HistoryIndex:
    """All history cases + their vectors, held in memory (800 rows: a dot product takes ~1 ms)."""

    def __init__(self, rows: list[dict], vectors: np.ndarray):
        self.rows, self.vectors = rows, vectors

    def search(self, query_vec: np.ndarray, k: int) -> list[dict]:
        scores = self.vectors @ query_vec
        top = np.argsort(-scores)[:k]
        return [{**self.rows[i], "similarity": round(float(scores[i]), 4)} for i in top]


_indexes: dict[str, HistoryIndex] = {}  # one per embedder (vectors of different models never mix)
_index_lock = threading.Lock()


def _row(h: HistoryCase) -> dict:
    return {"grievance_id": h.grievance_id, "complaint_text": h.complaint_text, "category_id": h.category_id,
            "taluka": h.taluka, "locality": h.locality, "status": h.status, "resolution_text": h.resolution_text,
            "days_taken": h.days_taken, "sla_days": h.sla_days, "breached_sla": h.breached_sla,
            "citizen_feedback": h.citizen_feedback}


def build_history_index(db: Session) -> HistoryIndex:
    embedder = get_embedder()
    rows = [_row(h) for h in db.scalars(select(HistoryCase).order_by(HistoryCase.grievance_id))]
    unique = sorted({r["complaint_text"] for r in rows})
    use_cache = settings.embedding_provider != "fake"
    # One cache file per embedding model; texts are matched exactly, so changed data re-embeds only new texts.
    cache = settings.embedding_cache_dir / f"history_{embedder.name}.npz"

    known: dict[str, np.ndarray] = {}
    if use_cache and cache.exists():
        data = np.load(cache, allow_pickle=False)
        known = dict(zip(data["texts"].tolist(), data["vectors"]))

    missing = [t for t in unique if t not in known]
    for i in range(0, len(missing), BATCH):  # save after every batch so an interrupted build resumes
        chunk = missing[i:i + BATCH]
        known.update(zip(chunk, embedder.embed(chunk)))
        if use_cache:
            cache.parent.mkdir(parents=True, exist_ok=True)
            texts = list(known)
            np.savez_compressed(cache, texts=np.array(texts), vectors=np.stack([known[t] for t in texts]))

    return HistoryIndex(rows, np.stack([known[r["complaint_text"]] for r in rows]).astype(np.float32))


def get_history_index(db: Session) -> HistoryIndex:
    name = get_embedder().name
    if name not in _indexes:
        with _index_lock:
            if name not in _indexes:
                _indexes[name] = build_history_index(db)
    return _indexes[name]


def reset_history_index() -> None:
    _indexes.clear()


def _calibrate(db: Session) -> None:
    idx = get_history_index(db)
    cats = np.array([r["category_id"] for r in idx.rows])
    sims = idx.vectors @ idx.vectors.T
    texts = np.array([r["complaint_text"] for r in idx.rows])
    mask_pair = np.triu(np.ones_like(sims, dtype=bool), 1) & (texts[:, None] != texts[None, :])
    same = sims[mask_pair & (cats[:, None] == cats[None, :])]
    diff = sims[mask_pair & (cats[:, None] != cats[None, :])]
    pct = [5, 25, 50, 75, 95, 99]
    print(json.dumps({
        "same_category": {f"p{p}": round(float(np.percentile(same, p)), 3) for p in pct},
        "different_category": {f"p{p}": round(float(np.percentile(diff, p)), 3) for p in pct},
    }, indent=2))


if __name__ == "__main__":
    from app.db.session import SessionLocal, init_db

    init_db()
    with SessionLocal() as s:
        if len(sys.argv) > 1 and sys.argv[1] == "calibrate":
            _calibrate(s)
        else:
            print(f"Indexed {len(get_history_index(s).rows)} history cases with {get_embedder().name}")
