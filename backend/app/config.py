"""Central settings. Every threshold the agents or policy use lives here, so it can be
tuned with environment variables (or backend/.env) instead of editing code."""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    app_name: str = "PRATISAAD"

    # SQLite by default (zero setup). Set DATABASE_URL to a Postgres URL for deployment.
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'pratisaad.db').as_posix()}"
    data_dir: Path = BACKEND_DIR / "data"
    auto_seed: bool = True  # seed from data_dir on startup when the DB is empty

    # LLM + embeddings. Provider "fake" is an offline, deterministic stand-in used by tests.
    google_api_key: str = ""
    llm_provider: str = "gemini"
    llm_model: str = "gemini-3.5-flash"
    llm_fallback_model: str = "gemini-3.5-flash-lite"
    llm_timeout_s: float = 25.0
    embedding_provider: str = "gemini"
    embedding_model: str = "gemini-embedding-001"
    embedding_dim: int = 768
    embedding_cache_dir: Path = BACKEND_DIR / "data" / "cache"

    # Langfuse tracing. Off automatically when keys are missing (and in tests).
    langfuse_enabled: bool = True
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_base_url: str = "https://cloud.langfuse.com"
    langfuse_public_traces: bool = False  # true = every trace viewable by link (demo / judging)

    # Classifier: confidence = llm_weight * llm_score + (1 - llm_weight) * knn_agree
    classifier_llm_weight: float = 0.60
    memory_top_k: int = 5
    # An alternate sensitive category scoring at least this much sends the case to a human.
    sensitive_alternate_threshold: float = 0.20

    # Policy gate
    confidence_threshold: float = 0.80

    # Duplicate agent (used from Phase 2)
    dup_likely_threshold: float = 0.80
    dup_suggest_threshold: float = 0.65
    dup_window_hours: int = 72
    # Calibrated on gemini-embedding-001 (768-d), see README section 9:
    #   different issues (even same category/place): cosine 0.80-0.83 -> floor
    #   same issue, other language or paraphrase:    cosine 0.93-0.96 -> ceiling
    dup_cosine_floor: float = 0.82
    dup_cosine_ceiling: float = 0.93

    # SLA watcher (Phase 4)
    # None = use the threshold recommended by the model card (>=90% precision, <=30% flagged).
    sla_risk_threshold: float | None = None
    sla_elapsed_alert_ratio: float = 0.70
    sla_watcher_enabled: bool = True
    sla_watcher_interval_minutes: int = 5
    recurrence_min_count: int = 3          # same category + locality this many times ...
    recurrence_window_days: int = 30       # ... within this window -> RECURRING alert (C029)
    demo_time_travel: bool = True          # allow POST /api/sla/run?as_of=... (demo / simulation only)
    sla_model_dir: Path = BACKEND_DIR / "app" / "ml"   # sla_model.joblib + sla_model_card.json
    demo_tamper_enabled: bool = True       # Sakshi Ledger demo may edit+restore an audit row; false in production

    # Dispute handling
    dispute_priority_boost: float = 1.20
    dispute_window_days: int = 30          # a resolution can be disputed this long after it was resolved/closed
    escalate_after_disputes: int = 2       # this many disputes on one case -> escalate to D020
    escalation_department_id: str = "D020"  # District Grievance Coordination Cell

    # Action agent
    action_llm_drafts: bool = True         # LLM drafts work-order text (template fallback)

    # Salt for the masked citizen reference ("Citizen #A7F3C1"). Change it in production.
    citizen_ref_salt: str = "pratisaad-demo-salt"

    cors_origins: str = "http://localhost:3000"
    # Public deployment: shared secret for officer/admin/demo endpoints (empty = open, for local dev/tests)
    officer_access_token: str = ""


settings = Settings()
