from contextlib import asynccontextmanager
from datetime import datetime, timedelta

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (audit, catalog, grievances, history, incidents_alerts, intake, mock_webhooks, officer, showcase,
                     sla, speech, stats, workorders)
from app.config import settings
from app.db.seed import is_seeded, seed_all
from app.db.session import SessionLocal, init_db
from app.services.tracing import flush as flush_traces


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    if settings.auto_seed:
        with SessionLocal() as db:
            if not is_seeded(db):
                seed_all(db)
    scheduler = None
    if settings.sla_watcher_enabled:
        from apscheduler.schedulers.background import BackgroundScheduler

        from app.jobs.sla_watcher import scheduled_job

        scheduler = BackgroundScheduler(daemon=True)
        scheduler.add_job(scheduled_job, "interval", minutes=settings.sla_watcher_interval_minutes,
                          id="sla_watcher", max_instances=1, coalesce=True,
                          next_run_time=datetime.now() + timedelta(seconds=20))
        scheduler.start()
    yield
    if scheduler:
        scheduler.shutdown(wait=False)
    flush_traces()  # send any buffered Langfuse spans before the server stops


app = FastAPI(
    title="PRATISAAD API",
    description="Agentic grievance redressal for Nanded district (HackFusion 4.0). Mock backend + agents.",
    version="0.1.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    # browsers send the Origin without a trailing slash, so "https://x.vercel.app/" in the setting would never match
    allow_origins=[o.strip().rstrip("/") for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)

for r in (catalog, history, speech, intake, grievances, officer, workorders, mock_webhooks, audit, incidents_alerts,
          sla, stats, showcase):
    app.include_router(r.router)


@app.get("/api/health", tags=["meta"])
def health():
    from app.services.llm import ai_mode

    return {"status": "ok", "app": settings.app_name, "ai": ai_mode()}
