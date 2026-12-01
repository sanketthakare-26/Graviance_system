from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import audit, catalog, grievances, history, incidents_alerts, intake, mock_webhooks, stats, workorders
from app.config import settings
from app.db.seed import is_seeded, seed_all
from app.db.session import SessionLocal, init_db


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    if settings.auto_seed:
        with SessionLocal() as db:
            if not is_seeded(db):
                seed_all(db)
    yield


app = FastAPI(
    title="PRATISAAD API",
    description="Agentic grievance redressal for Nanded district (HackFusion 4.0). Mock backend + agents.",
    version="0.1.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)

for r in (catalog, history, intake, grievances, workorders, mock_webhooks, audit, incidents_alerts, stats):
    app.include_router(r.router)


@app.get("/api/health", tags=["meta"])
def health():
    return {"status": "ok", "app": settings.app_name}
