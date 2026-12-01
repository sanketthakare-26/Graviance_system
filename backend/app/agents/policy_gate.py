"""Policy gate. Plain, deterministic code: no LLM can talk its way past it.

The flags come from the category master in the database, never from a prompt.
Rules are checked in order; the first match wins and its id + text go to the audit log.

  R0  category unknown                                   -> HUMAN_REVIEW
  R1  category is sensitive or identity_hiding           -> HUMAN_REVIEW (mandatory)
  R1B sensitive signal in the complaint itself           -> HUMAN_REVIEW
      (intake hint, sensitive keyword, or a sensitive category among the classifier's
       alternates) - catches disguised sensitive cases the classifier mislabels
  R2  auto_resolution_allowed is False                   -> HUMAN_REVIEW
  R6  suspicious input (text tries to instruct the system) -> HUMAN_REVIEW
  R3  confidence missing or below threshold              -> HUMAN_REVIEW
  R4  otherwise                                          -> AUTO_ROUTE
  (R5_DISPUTED is set by the dispute endpoint.)

The AI never rejects a complaint: the worst outcome is HUMAN_REVIEW.
AUTO_ROUTE still needs the citizen to confirm before a case is CLOSED.
"""
from dataclasses import dataclass
from typing import Literal, Protocol

from app.config import settings

GATE_VERSION = "policy-gate-rules-v2"
Decision = Literal["AUTO_ROUTE", "HUMAN_REVIEW"]


class CategoryFlags(Protocol):
    category_id: str
    sensitive: bool
    identity_hiding: bool
    auto_resolution_allowed: bool


@dataclass(frozen=True)
class GateDecision:
    decision: Decision
    rule: str
    reason: str

    @property
    def is_auto(self) -> bool:
        return self.decision == "AUTO_ROUTE"


def policy_gate(cat: CategoryFlags | None, confidence: float | None, threshold: float | None = None, *,
                sensitive_signal: str | None = None, suspicious_input: str | None = None) -> GateDecision:
    threshold = settings.confidence_threshold if threshold is None else threshold
    if cat is None:
        return GateDecision("HUMAN_REVIEW", "R0_UNKNOWN_CATEGORY",
                            "No category could be determined; a human must classify it.")
    if cat.sensitive or cat.identity_hiding:
        return GateDecision("HUMAN_REVIEW", "R1_SENSITIVE",
                            f"{cat.category_id} sensitive={cat.sensitive}, identity_hiding={cat.identity_hiding} "
                            "-> mandatory human review; never auto-closed.")
    if sensitive_signal:
        return GateDecision("HUMAN_REVIEW", "R1B_SENSITIVE_SIGNAL",
                            f"Classified as {cat.category_id}, but the complaint shows a sensitive signal "
                            f"({sensitive_signal}) -> human review.")
    if not cat.auto_resolution_allowed:
        return GateDecision("HUMAN_REVIEW", "R2_NO_AUTO_RESOLUTION",
                            f"{cat.category_id} auto_resolution_allowed=False in the category master.")
    if suspicious_input:
        return GateDecision("HUMAN_REVIEW", "R6_SUSPICIOUS_INPUT",
                            f"The complaint text tries to instruct the system ({suspicious_input}) -> human review.")
    if confidence is None or confidence < threshold:
        shown = "missing" if confidence is None else f"{confidence:.2f}"
        return GateDecision("HUMAN_REVIEW", "R3_LOW_CONFIDENCE",
                            f"Confidence {shown} is below the {threshold:.2f} threshold.")
    return GateDecision("AUTO_ROUTE", "R4_AUTO_OK",
                        f"{cat.category_id} is non-sensitive, auto_resolution_allowed=True, "
                        f"confidence {confidence:.2f} >= {threshold:.2f}.")


def ai_may_resolve(cat: CategoryFlags | None) -> bool:
    """Second safety layer, checked by the API itself: may an AI actor resolve this category?"""
    return bool(cat) and not cat.sensitive and not cat.identity_hiding and cat.auto_resolution_allowed
