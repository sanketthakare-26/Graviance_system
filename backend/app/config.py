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

    # SLA watcher (used from Phase 4)
    sla_risk_threshold: float = 0.60
    sla_elapsed_alert_ratio: float = 0.70

    # Dispute handling
    dispute_priority_boost: float = 1.20

    # Salt for the masked citizen reference ("Citizen #A7F3C1"). Change it in production.
    citizen_ref_salt: str = "pratisaad-demo-salt"

    cors_origins: str = "http://localhost:3000"


settings = Settings()
