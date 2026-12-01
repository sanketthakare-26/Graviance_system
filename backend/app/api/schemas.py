from typing import Literal

from pydantic import BaseModel, Field, model_validator


class ActorIn(BaseModel):
    """Who is acting. In this mock backend the caller states it; a real deployment derives it
    from the auth token. AI actors must say which model, how confident, and why."""

    actor: Literal["AI_SYSTEM", "HUMAN_OFFICER", "SYSTEM"]
    officer_id: str | None = None
    agent: str | None = None
    model: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    reason: str | None = None
    trace_id: str | None = None

    @model_validator(mode="after")
    def _ai_must_explain(self):
        if self.actor == "AI_SYSTEM" and (not self.model or self.confidence is None or not self.reason):
            raise ValueError("AI_SYSTEM actions must include model, confidence and reason")
        return self

    def audit_kwargs(self) -> dict:
        return {"actor": self.actor, "agent": self.agent, "model": self.model,
                "confidence": self.confidence, "trace_id": self.trace_id}


class GrievanceCreate(BaseModel):
    raw_text: str = Field(min_length=3, max_length=5000)
    language: Literal["mr", "hi", "en", "auto"] = "auto"
    channel: Literal["web", "voice", "whatsapp", "ivr", "simulator", "redteam"] = "web"
    contact: str | None = Field(default=None, max_length=120)
    taluka: str | None = None
    locality: str | None = None
    lat: float | None = None
    lng: float | None = None
    description: str | None = None
    # Filled by the classifier agent from Phase 2; optional so the mock API works on its own.
    category_id: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    urgency: Literal["low", "medium", "high"] = "medium"
    affected: Literal["individual", "household", "street", "locality", "village", "ward", "taluka"] = "individual"
    audio_url: str | None = None
    image_before: str | None = None
    trace_id: str | None = None


class AssignIn(ActorIn):
    department_id: str
    assignee: str | None = None


class StatusIn(ActorIn):
    status: Literal["IN_REVIEW", "ASSIGNED", "IN_PROGRESS", "RESOLVED", "CLOSED", "REOPENED"]
    note: str | None = None
    resolution_text: str | None = None


class CitizenConfirmIn(BaseModel):
    note: str | None = None


class CitizenDisputeIn(BaseModel):
    reason: str = Field(min_length=2, max_length=1000)


class WorkOrderIn(ActorIn):
    grievance_id: str
    department_id: str | None = None
    details: str = Field(min_length=2, max_length=2000)
