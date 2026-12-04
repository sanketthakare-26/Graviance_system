"""With LLM_PROVIDER=gemini but an empty GOOGLE_API_KEY every Gemini call failed: drafts degraded to category
"unknown" and Ask the district returned 503. The app now falls back to the labelled offline rules instead."""
from app.config import settings
from app.services import embeddings, llm
from app.services.fake_ai import FakeEmbedder, OfflineRulesLLM


def _fresh(monkeypatch, provider: str, key: str):
    monkeypatch.setattr(settings, "llm_provider", provider)
    monkeypatch.setattr(settings, "embedding_provider", provider)
    monkeypatch.setattr(settings, "google_api_key", key)
    llm._configured_llm.cache_clear()
    embeddings._configured_embedder.cache_clear()


def test_missing_key_uses_offline_rules(monkeypatch):
    _fresh(monkeypatch, "gemini", "  ")
    try:
        assert isinstance(llm._configured_llm(), OfflineRulesLLM)
        assert llm._configured_llm().model_name == "offline-rules-v1"  # honest label in the audit log
        assert isinstance(embeddings._configured_embedder(), FakeEmbedder)
        assert llm.ai_mode() == "offline-rules (GOOGLE_API_KEY not set)"
    finally:
        llm._configured_llm.cache_clear()
        embeddings._configured_embedder.cache_clear()


def test_key_present_uses_gemini(monkeypatch):
    _fresh(monkeypatch, "gemini", "test-key-not-real")
    try:
        assert isinstance(llm._configured_llm(), llm.GeminiLLM)
        assert llm.ai_mode().startswith("gemini")
    finally:
        llm._configured_llm.cache_clear()
        embeddings._configured_embedder.cache_clear()


def test_health_reports_ai_mode(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["ai"]
