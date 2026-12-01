"""Citizen intake flow.

1. POST /api/intake/draft   text -> structured draft + confirmation card (+ ONE follow-up question if needed)
2. POST /api/intake/draft   with draft_id + answer -> merged draft (no further questions)
3. POST /api/intake/submit  citizen confirms (may edit fields) -> grievance created -> agent pipeline runs

Nothing is created before step 3. Safety findings from step 1 are kept server-side, so a
client cannot erase a sensitive or injection flag by editing the draft it sends back.
"""
import threading
import time
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.graph import run_pipeline
from app.agents.intake import LOCATION_QUESTION, IntakeDraft, confirmation_card, helpline_message, run_intake
from app.api.grievances import grievance_view, why_card
from app.api.schemas import GrievanceCreate
from app.db.models import Category, HistoryCase
from app.db.session import get_db
from app.services.audit_chain import append_audit
from app.services.grievance_service import create_grievance_record
from app.services.geo import find_taluka_in_text
from app.services.known_issue import find_known_issue
from app.services.llm import LLMError, get_llm
from app.services.pii import mask_pii
from app.services.safety_terms import injection_matches, sensitive_matches
from app.services.events import emit
from app.services.tracing import trace_root

router = APIRouter(prefix="/api/intake", tags=["intake"])

DRAFT_TTL_S = 2 * 3600
_drafts: dict[str, dict] = {}
_lock = threading.Lock()
_localities: list[str] | None = None

REGISTERED = {
    "en": "Your complaint {id} is registered. You will get updates here.",
    "hi": "आपकी शिकायत {id} दर्ज हो गई है। आपको यहीं अपडेट मिलेंगे।",
    "mr": "तुमची तक्रार {id} नोंदवली आहे. तुम्हाला इथेच अपडेट मिळतील.",
}


class DraftIn(BaseModel):
    text: str | None = Field(default=None, min_length=3, max_length=5000)
    language_hint: Literal["mr", "hi", "en"] | None = None
    draft_id: str | None = None
    answer: str | None = Field(default=None, max_length=1000)
    # From /api/stt, so a voice complaint stays one Langfuse trace from recording to routing.
    trace_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")


class SubmitIn(BaseModel):
    draft_id: str
    draft: IntakeDraft
    contact: str | None = Field(default=None, max_length=120)
    channel: Literal["web", "voice", "whatsapp", "ivr", "simulator"] = "web"
    audio_url: str | None = None
    image_before: str | None = None


def _known_localities(db: Session) -> list[str]:
    global _localities
    if _localities is None:
        _localities = sorted(set(db.scalars(select(HistoryCase.locality).distinct())))
    return _localities


def _put(draft_id: str, entry: dict) -> None:
    now = time.time()
    with _lock:
        for k in [k for k, v in _drafts.items() if now - v["at"] > DRAFT_TTL_S]:
            _drafts.pop(k, None)
        _drafts[draft_id] = {**entry, "at": now}


def _fallback_draft(text: str, lang: str | None) -> IntakeDraft:
    """When every LLM is down the citizen can still file: an officer will structure it. The taluka is
    still found in code when the text names one, and the location is still asked for if it is missing."""
    taluka = find_taluka_in_text(text)
    sensitive = bool(sensitive_matches(text))
    ask = not taluka and not sensitive
    return IntakeDraft(language=lang or "mixed", description_original=text, description_en=text,
                       category_guess="unknown", taluka=taluka, locality=None, urgency="medium",
                       affected="individual", vulnerable_groups=[], sensitive_hint=sensitive,
                       asks_to_bypass_rules=bool(injection_matches(text)), missing_fields=["location"] if ask else [],
                       follow_up_question=LOCATION_QUESTION[lang if lang in LOCATION_QUESTION else "en"] if ask else None,
                       extraction_confidence=0.0, sentiment="concerned")


@router.post("/draft")
def make_draft(body: DraftIn, db: Session = Depends(get_db)):
    prev_entry = None
    if body.draft_id:
        prev_entry = _drafts.get(body.draft_id)
        if not prev_entry:
            raise HTTPException(404, "Draft expired or unknown; please start again")
        if not body.answer:
            raise HTTPException(422, "answer is required when continuing a draft")
        text = prev_entry["text"]
    elif body.text:
        text = mask_pii(body.text)[0]
    else:
        raise HTTPException(422, "text is required")

    draft_id = body.draft_id or f"DRAFT-{uuid.uuid4().hex[:10]}"
    # One Langfuse trace per grievance: it starts here and the submit step reuses it.
    trace_id = prev_entry["trace_id"] if prev_entry else (body.trace_id or uuid.uuid4().hex)
    emit("agent_start", agent="Intake", draft_id=draft_id, trace_id=trace_id)
    with trace_root("IntakeAgent follow-up" if prev_entry else "IntakeAgent", trace_id=trace_id,
                    session_id=draft_id, as_type="agent", tags=["intake"],
                    input={"complaint": text, "answer": mask_pii(body.answer)[0] if body.answer else None}) as obs:
        try:
            d, res, signals = run_intake(get_llm(), text, localities=_known_localities(db),
                                         previous=prev_entry["draft"] if prev_entry else None, answer=body.answer)
            model, degraded = res.model, False
        except LLMError as e:
            d, model, degraded = _fallback_draft(text, body.language_hint), "none (fallback)", True
            signals = {"pii_masked": [], "sensitive_terms": sensitive_matches(text),
                       "injection_terms": injection_matches(text), "error": str(e)[:200]}
        obs.update(output={"draft": d.model_dump(), "signals": {k: v for k, v in signals.items() if k != "masked_text"},
                           "degraded": degraded})

    full_text = text + (f"\n{mask_pii(body.answer)[0]}" if body.answer else "")
    if prev_entry:  # safety flags can only be added, never removed
        signals["sensitive_terms"] = sorted(set(signals["sensitive_terms"]) | set(prev_entry["signals"]["sensitive_terms"]))
        signals["injection_terms"] = list(dict.fromkeys(signals["injection_terms"] + prev_entry["signals"]["injection_terms"]))
        d.sensitive_hint = d.sensitive_hint or prev_entry["draft"].sensitive_hint
        d.asks_to_bypass_rules = d.asks_to_bypass_rules or prev_entry["draft"].asks_to_bypass_rules
    _put(draft_id, {"text": full_text, "draft": d, "signals": signals, "trace_id": trace_id})
    emit("agent_end", agent="Intake", draft_id=draft_id, trace_id=trace_id,
         output={"language": d.language, "taluka": d.taluka, "sensitive": d.sensitive_hint,
                 "bypass_attempt": d.asks_to_bypass_rules, "follow_up": bool(d.follow_up_question)})

    append_audit(db, actor="AI_SYSTEM", agent="IntakeAgent", model=model, confidence=d.extraction_confidence,
                 tool="intake_draft", record_id=draft_id, outcome="ERROR" if degraded else "OK", trace_id=trace_id,
                 summary=(f"lang={d.language}, taluka={d.taluka}, missing={d.missing_fields}, "
                          f"sensitive={d.sensitive_hint}, bypass_attempt={d.asks_to_bypass_rules}, "
                          f"pii_masked={signals.get('pii_masked') or 'none'}"))
    safe_mode = d.sensitive_hint
    # Repeat-complaint notice (never for sensitive drafts, never revealing another citizen's details)
    known = None if safe_mode or d.follow_up_question else find_known_issue(
        db, description_en=d.description_en, taluka=d.taluka, locality=d.locality, lang=d.language)
    return {
        "draft_id": draft_id,
        "draft": d.model_dump(),
        "safe_mode": safe_mode,
        "helpline_message": helpline_message(d.language) if safe_mode else None,
        "follow_up_question": d.follow_up_question,
        "ready_to_submit": d.follow_up_question is None,
        "confirmation_card": confirmation_card(d),
        "degraded": degraded,
        "trace_id": trace_id,
        "known_issue": known,
    }


@router.post("/submit", status_code=201)
def submit(body: SubmitIn, db: Session = Depends(get_db)):
    entry = _drafts.get(body.draft_id)
    if not entry:
        raise HTTPException(404, "Draft expired or unknown; please start again")
    server_draft: IntakeDraft = entry["draft"]
    d = body.draft  # citizen-confirmed (possibly edited) version
    edited_text = f"{d.description_original} {d.description_en}"
    sensitive_terms = sorted(set(entry["signals"]["sensitive_terms"]) | set(sensitive_matches(edited_text)))
    injection_terms = list(dict.fromkeys(entry["signals"]["injection_terms"] + injection_matches(edited_text)))

    g = create_grievance_record(db, GrievanceCreate(
        raw_text=entry["text"], language=d.language if d.language in ("mr", "hi", "en") else "auto",
        channel=body.channel, contact=body.contact, taluka=d.taluka, locality=d.locality,
        description=d.description_en, urgency=d.urgency, affected=d.affected,
        audio_url=body.audio_url, image_before=body.image_before, trace_id=entry["trace_id"],
    ), run_gate=False)

    intake = {
        "description_en": mask_pii(d.description_en)[0], "category_guess": d.category_guess,
        "affected": d.affected, "vulnerable_groups": list(d.vulnerable_groups),
        "sensitive_hint": d.sensitive_hint or server_draft.sensitive_hint,
        "asks_to_bypass_rules": d.asks_to_bypass_rules or server_draft.asks_to_bypass_rules,
        "sensitive_terms": sensitive_terms, "injection_terms": injection_terms,
        "pii_masked": entry["signals"].get("pii_masked"),
    }
    g.sentiment = d.sentiment
    db.commit()
    run_pipeline(db, get_llm(), g.id, intake)
    with _lock:
        _drafts.pop(body.draft_id, None)

    db.refresh(g)
    cat = db.get(Category, g.category_id) if g.category_id else None
    lang = d.language if d.language in REGISTERED else "en"
    safe_mode = bool(intake["sensitive_hint"] or (cat and cat.sensitive))
    return {
        "message": REGISTERED[lang].format(id=g.id),
        "safe_mode": safe_mode,
        "helpline_message": helpline_message(d.language) if safe_mode else None,
        "grievance": grievance_view(g, cat),
        "why": why_card(g.id, db),
    }
