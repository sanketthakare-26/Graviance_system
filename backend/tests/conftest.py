import os
import tempfile
from pathlib import Path

# Point the app at a throwaway database BEFORE anything imports app.config.
_TMP = Path(tempfile.mkdtemp(prefix="pratisaad-test-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["AUTO_SEED"] = "false"
# Offline, deterministic AI stand-ins: tests never call Gemini or spend quota.
os.environ["LLM_PROVIDER"] = "fake"
os.environ["EMBEDDING_PROVIDER"] = "fake"
os.environ["LANGFUSE_ENABLED"] = "false"  # never send test traces to Langfuse
os.environ["SLA_WATCHER_ENABLED"] = "false"  # tests call the watcher directly
os.environ["SLA_MODEL_DIR"] = str(_TMP / "ml")  # never overwrite the real trained model

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db.seed import seed_all  # noqa: E402
from app.db.session import Base, SessionLocal, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def seeded_db():
    from app.db import models  # noqa: F401

    Base.metadata.drop_all(engine)
    init_db()
    with SessionLocal() as db:
        report = seed_all(db)
    yield report


@pytest.fixture
def db():
    with SessionLocal() as s:
        yield s


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


AI = {"actor": "AI_SYSTEM", "agent": "ActionAgent", "model": "test-model", "confidence": 0.93,
      "reason": "test action"}
OFFICER = {"actor": "HUMAN_OFFICER", "officer_id": "OFF-01"}
