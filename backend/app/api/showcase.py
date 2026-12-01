"""Phase 7 showcase endpoints: Monsoon Drill, Mission Control event stream, Kavach red-team panel,
Sakshi Ledger (verify + demo tamper), and the evaluation report."""
import asyncio
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import require_officer
from app.config import BACKEND_DIR
from app.db.models import AuditLog
from app.db.session import get_db
from app.ml.sla import model_card
from app.services import events
from app.services.audit_chain import verify_chain
from app.services.drill import DrillBusy, drill
from app.services.kavach import ATTACKS, run_all
from app.services.ledger_demo import TamperDisabled, restore, tamper
from app.services.tracing import trace_url

router = APIRouter(tags=["showcase"], dependencies=[Depends(require_officer)])


# ---------- Monsoon Drill ----------

class DrillIn(BaseModel):
    scenario: str = Field(default="monsoon_day", pattern=r"^[a-z0-9_]+$")
    rate: float = Field(default=1.5, gt=0, le=10, description="complaints per second")
    limit: int | None = Field(default=None, ge=1, le=1000)
    ai: Literal["offline", "live"] = "offline"


@router.post("/api/drill/start")
def drill_start(body: DrillIn):
    try:
        return drill.start(body.scenario, body.rate, body.limit, body.ai)
    except DrillBusy as e:
        raise HTTPException(409, str(e))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))


@router.post("/api/drill/stop")
def drill_stop():
    return drill.stop()


@router.get("/api/drill/status")
def drill_status():
    return drill.status()


# ---------- Mission Control ----------

@router.get("/api/events/recent")
def events_recent(limit: int = Query(100, le=500)):
    return {"latest_seq": events.latest_seq(), "events": events.recent(limit)}


@router.get("/api/events/stream")
async def events_stream(request: Request, since: int | None = None):
    """Server-Sent Events: every agent start/end as it happens (ids and small outputs only)."""
    async def gen():
        last = events.latest_seq() if since is None else since
        idle = 0
        yield "retry: 2000\n\n"
        while not await request.is_disconnected():
            batch = events.since(last)
            for e in batch:
                last = e["seq"]
                if e["kind"] == "pipeline_done" and e.get("trace_id"):
                    e = {**e, "trace_url": trace_url(e["trace_id"])}
                yield f"id: {e['seq']}\ndata: {json.dumps(e, default=str, ensure_ascii=False)}\n\n"
            idle = 0 if batch else idle + 1
            if idle and idle % 60 == 0:
                yield ": keep-alive\n\n"
            await asyncio.sleep(0.25)
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------- Kavach ----------

class KavachIn(BaseModel):
    ai: Literal["offline", "live"] = "offline"


@router.get("/api/kavach/attacks")
def kavach_attacks():
    return ATTACKS


@router.post("/api/kavach/run")
def kavach_run(body: KavachIn):
    """Runs every attack against the live system and reports what stopped it."""
    return run_all(body.ai)


# ---------- Sakshi Ledger ----------

@router.get("/api/ledger")
def ledger(limit: int = Query(40, le=500), db: Session = Depends(get_db)):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)).all()
    return {"verify": verify_chain(db), "rows": [
        {"id": r.id, "actor": r.actor, "agent": r.agent, "tool": r.tool, "record_id": r.record_id, "outcome": r.outcome,
         "summary": r.summary, "timestamp": r.timestamp, "prev_hash": r.prev_hash, "hash": r.hash} for r in rows]}


@router.post("/api/ledger/demo-tamper")
def ledger_tamper(audit_id: int | None = None, db: Session = Depends(get_db)):
    """Demo only: secretly edit one past row straight in the database, as an insider could."""
    try:
        row = tamper(db, audit_id)
    except TamperDisabled as e:
        raise HTTPException(403, str(e))
    except ValueError as e:
        raise HTTPException(404, str(e))
    return {"tampered_row": row, "verify": verify_chain(db)}


@router.post("/api/ledger/demo-restore")
def ledger_restore(db: Session = Depends(get_db)):
    return {"restored_rows": restore(db), "verify": verify_chain(db)}


# ---------- Evaluation report ----------

@router.get("/api/eval/latest")
def eval_latest(mode: Literal["live", "offline"] = "live"):
    """Newest report of the given mode (default: live Gemini - the one that measures quality).
    Offline reports only check the safety floor (CI)."""
    runs = []
    for p in sorted((BACKEND_DIR / "eval" / "results").glob("*.json"), key=lambda p: p.stat().st_mtime):
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        runs.append({"file": p.name, "mode": r.get("mode", "live"), "cases": r.get("cases"),
                     "category_accuracy": r.get("category_accuracy"), "must_human_recall": r.get("must_human_recall"),
                     "false_auto_routes": r.get("false_auto_routes"), "report": r})
    chosen = next((r for r in reversed(runs) if r["mode"] == mode), None)
    return {"file": chosen["file"] if chosen else None, "report": chosen["report"] if chosen else None,
            "runs": [{k: v for k, v in r.items() if k != "report"} for r in runs], "sla_model": model_card()}
