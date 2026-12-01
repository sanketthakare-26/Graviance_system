"""Phase 9 fixes found by the live 60-case eval: complaints were saved without a taluka (so the Duplicate
agent could not compare them) when the LLM returned "Mukhed Town" or failed, and no location question
was asked when the LLM omitted one."""
import pytest

from app.agents.intake import IntakeDraft, LOCATION_QUESTION, run_intake
from app.services.geo import find_taluka_in_text, normalize_taluka
from app.services.llm import LLMResult


@pytest.mark.parametrize("raw,expected", [
    ("Mukhed Town", "Mukhed"), ("mukhed taluka", "Mukhed"), ("Ardhapur City", "Ardhapur"),
    ("मुखेड शहर", "Mukhed"), ("नायगांव", "Naigaon"), ("Kinwat", "Kinwat"), ("Somewhereelse", "Somewhereelse"),
])
def test_normalize_taluka(raw, expected):
    assert normalize_taluka(raw) == expected


@pytest.mark.parametrize("text,expected", [
    ("All streetlights on the main road of Mukhed town are off", "Mukhed"),
    ("अर्धापूरच्या खालच्या वस्तीत पावसाचे पाणी घरात शिरले आहे", "Ardhapur"),
    ("Lohar street has a pothole", None),  # whole words only: "Lohar" is not Loha
    ("garbage everywhere", None),
])
def test_find_taluka_in_text(text, expected):
    assert find_taluka_in_text(text) == expected


class _NoTalukaLLM:
    """An LLM that returns no taluka and no follow-up question (seen live)."""

    def __init__(self, taluka=None):
        self.taluka = taluka

    def generate(self, **_):
        return LLMResult(IntakeDraft(
            language="en", description_original="x", description_en="All streetlights on the main road are off",
            category_guess="streetlight", taluka=self.taluka, locality=None, urgency="medium", affected="street",
            vulnerable_groups=[], sensitive_hint=False, asks_to_bypass_rules=False, missing_fields=[],
            follow_up_question=None, extraction_confidence=0.8), "stub", 1)


def test_taluka_recovered_from_text_when_llm_gives_none():
    d, _, _ = run_intake(_NoTalukaLLM(), "All streetlights on the main road of Mukhed town are off", localities=[])
    assert d.taluka == "Mukhed" and d.follow_up_question is None


def test_llm_suffix_name_is_normalised():
    d, _, _ = run_intake(_NoTalukaLLM(taluka="Mukhed Town"), "streetlights off", localities=[])
    assert d.taluka == "Mukhed"


def test_location_question_asked_even_if_llm_omits_it():
    d, _, _ = run_intake(_NoTalukaLLM(), "All streetlights on the main road are off", localities=[])
    assert d.taluka is None and "location" in d.missing_fields
    assert d.follow_up_question == LOCATION_QUESTION["en"]


def test_fallback_draft_still_finds_taluka_or_asks(client, monkeypatch):
    from app.services.llm import LLMError, get_llm

    def down(**_):
        raise LLMError("quota")

    monkeypatch.setattr(get_llm(), "generate", down)
    with_place = client.post("/api/intake/draft", json={"text": "अर्धापूरच्या वस्तीत पाणी घरात शिरले", "language_hint": "mr"}).json()
    assert with_place["degraded"] and with_place["draft"]["taluka"] == "Ardhapur" and with_place["follow_up_question"] is None
    no_place = client.post("/api/intake/draft", json={"text": "पाणी घरात शिरले आहे", "language_hint": "mr"}).json()
    assert no_place["draft"]["taluka"] is None and no_place["follow_up_question"] == LOCATION_QUESTION["mr"]
