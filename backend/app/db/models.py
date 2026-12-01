"""Database tables. Categories and departments are loaded from the organisers' CSVs and are
the source of truth for SLA days and policy flags: nothing about them is hard-coded."""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.utils import utcnow


class Department(Base):
    __tablename__ = "departments"
    department_id: Mapped[str] = mapped_column(String(8), primary_key=True)
    department_name: Mapped[str] = mapped_column(String(120))
    service_scope: Mapped[str] = mapped_column(Text, default="")
    jurisdiction_type: Mapped[str] = mapped_column(String(60), default="")
    jurisdiction_talukas: Mapped[list] = mapped_column(JSON, default=list)
    contact_email_demo: Mapped[str] = mapped_column(String(120), default="")
    contact_channel: Mapped[str] = mapped_column(String(120), default="")
    mock_webhook_id: Mapped[str] = mapped_column(String(40), unique=True)
    is_real_contact: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str] = mapped_column(Text, default="")


class Category(Base):
    __tablename__ = "categories"
    category_id: Mapped[str] = mapped_column(String(8), primary_key=True)
    category: Mapped[str] = mapped_column(String(120))
    subcategory: Mapped[str] = mapped_column(String(160))
    responsible_department_id: Mapped[str] = mapped_column(ForeignKey("departments.department_id"))
    responsible_department: Mapped[str] = mapped_column(String(120))
    default_assignee: Mapped[str] = mapped_column(String(160))
    sla_days: Mapped[int] = mapped_column(Integer)
    sensitive: Mapped[bool] = mapped_column(Boolean)
    identity_hiding: Mapped[bool] = mapped_column(Boolean)
    default_priority: Mapped[str] = mapped_column(String(10))
    auto_resolution_allowed: Mapped[bool] = mapped_column(Boolean)
    policy_note: Mapped[str] = mapped_column(Text, default="")


class HistoryCase(Base):
    """The 800 synthetic past grievances. Used as evidence (case memory) and for SLA stats."""

    __tablename__ = "history_cases"
    grievance_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    complaint_text: Mapped[str] = mapped_column(Text)
    category_id: Mapped[str] = mapped_column(ForeignKey("categories.category_id"))
    department_id: Mapped[str] = mapped_column(ForeignKey("departments.department_id"))
    taluka: Mapped[str] = mapped_column(String(60))
    locality: Mapped[str] = mapped_column(String(80))
    submission_date: Mapped[date] = mapped_column(Date)
    resolution_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20))
    resolution_text: Mapped[str] = mapped_column(Text, default="")
    citizen_feedback: Mapped[str] = mapped_column(String(40), default="")
    priority: Mapped[str] = mapped_column(String(10))
    sla_days: Mapped[int] = mapped_column(Integer)
    sensitive: Mapped[bool] = mapped_column(Boolean)
    identity_hiding: Mapped[bool] = mapped_column(Boolean)
    resolution_actor: Mapped[str] = mapped_column(String(20))
    ai_auto_closed: Mapped[bool] = mapped_column(Boolean)
    # Derived at seed time
    days_taken: Mapped[int | None] = mapped_column(Integer, nullable=True)
    breached_sla: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # Filled by the embedding step (Phase 2)
    embedding: Mapped[list | None] = mapped_column(JSON, nullable=True)


class Incident(Base):
    """A group of grievances about the same real-world problem. Members keep their own IDs."""

    __tablename__ = "incidents"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)  # INC-0001
    category_id: Mapped[str] = mapped_column(ForeignKey("categories.category_id"))
    taluka: Mapped[str] = mapped_column(String(60))
    locality: Mapped[str | None] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="OPEN")  # OPEN/CONFIRMED/SPLIT/RESOLVED
    confirmed_by_officer: Mapped[bool] = mapped_column(Boolean, default=False)
    member_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Grievance(Base):
    __tablename__ = "grievances"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)  # GRV-2026-00001
    citizen_ref: Mapped[str] = mapped_column(String(24))  # masked, e.g. "Citizen #A7F3C1"
    contact: Mapped[str | None] = mapped_column(String(120), nullable=True)  # never returned by the API
    channel: Mapped[str] = mapped_column(String(16), default="web")  # web/voice/whatsapp/ivr
    language: Mapped[str] = mapped_column(String(8), default="auto")
    raw_text: Mapped[str] = mapped_column(Text)  # PII-masked before storage
    audio_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    image_before: Mapped[str | None] = mapped_column(String(300), nullable=True)
    image_after: Mapped[str | None] = mapped_column(String(300), nullable=True)

    description: Mapped[str | None] = mapped_column(Text, nullable=True)  # English summary
    category_id: Mapped[str | None] = mapped_column(ForeignKey("categories.category_id"), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    taluka: Mapped[str | None] = mapped_column(String(60), nullable=True)
    locality: Mapped[str | None] = mapped_column(String(80), nullable=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lng: Mapped[float | None] = mapped_column(Float, nullable=True)

    urgency: Mapped[str] = mapped_column(String(10), default="medium")
    priority_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    priority_breakdown: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    sentiment: Mapped[str | None] = mapped_column(String(20), nullable=True)

    status: Mapped[str] = mapped_column(String(20), default="SUBMITTED")
    assigned_dept: Mapped[str | None] = mapped_column(ForeignKey("departments.department_id"), nullable=True)
    assignee: Mapped[str | None] = mapped_column(String(160), nullable=True)
    incident_id: Mapped[str | None] = mapped_column(ForeignKey("incidents.id"), nullable=True)

    due_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    breach_risk: Mapped[float | None] = mapped_column(Float, nullable=True)

    gate_decision: Mapped[str | None] = mapped_column(String(16), nullable=True)  # AUTO_ROUTE/HUMAN_REVIEW
    gate_rule: Mapped[str | None] = mapped_column(String(40), nullable=True)
    gate_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    resolution_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolution_actor: Mapped[str | None] = mapped_column(String(20), nullable=True)
    citizen_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    dispute_count: Mapped[int] = mapped_column(Integer, default=0)

    # True when the complaint itself looked sensitive although its category is ordinary (see services/privacy.py)
    sensitive_signal: Mapped[bool | None] = mapped_column(Boolean, nullable=True, default=False)
    # Phase 2: what the agents found, kept for the "Why?" card
    ai_details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    duplicate_suggestions: Mapped[list | None] = mapped_column(JSON, nullable=True)
    embedding: Mapped[list | None] = mapped_column(JSON, nullable=True)

    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class StatusHistory(Base):
    """Per-grievance update trail. Every grievance gets its own, even inside an incident."""

    __tablename__ = "status_history"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    grievance_id: Mapped[str] = mapped_column(ForeignKey("grievances.id"), index=True)
    old_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    new_status: Mapped[str] = mapped_column(String(20))
    actor: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class WorkOrder(Base):
    __tablename__ = "work_orders"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)  # WO-00001
    grievance_id: Mapped[str] = mapped_column(ForeignKey("grievances.id"), index=True)
    department_id: Mapped[str] = mapped_column(ForeignKey("departments.department_id"))
    webhook_id: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(JSON)
    response: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="CREATED")  # CREATED/SENT/COMPLETED/FAILED
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    # Phase 3: AI-drafted work order + the department's report back
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    estimated_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    drafted_by: Mapped[str | None] = mapped_column(String(60), nullable=True)  # model name or "template"
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completion_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class Notification(Base):
    """Every message sent to a citizen (or a department duty officer). Doubles as the outbox.
    Recipient is stored masked; message bodies never contain personal data."""

    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    grievance_id: Mapped[str] = mapped_column(ForeignKey("grievances.id"), index=True)
    event: Mapped[str] = mapped_column(String(30))       # registered_auto / resolved / reopened / ...
    channel: Mapped[str] = mapped_column(String(16))     # in_app / email / whatsapp
    language: Mapped[str] = mapped_column(String(8))
    message: Mapped[str] = mapped_column(Text)
    recipient_masked: Mapped[str | None] = mapped_column(String(80), nullable=True)
    provider: Mapped[str] = mapped_column(String(30))    # in-app / mock-email / mock-whatsapp
    status: Mapped[str] = mapped_column(String(12))      # SENT / FAILED
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class WebhookEvent(Base):
    """What the mock department webhooks received. Stands in for real department systems."""

    __tablename__ = "webhook_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    webhook_id: Mapped[str] = mapped_column(String(40), index=True)
    payload: Mapped[dict] = mapped_column(JSON)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # SLA_RISK / SLA_BREACH / RECURRING / DISPUTE / ESCALATION / VERIFY_RESOLUTION / WORK_ORDER_FAILED
    type: Mapped[str] = mapped_column(String(20))
    grievance_id: Mapped[str | None] = mapped_column(ForeignKey("grievances.id"), nullable=True)
    incident_id: Mapped[str | None] = mapped_column(ForeignKey("incidents.id"), nullable=True)
    risk: Mapped[float | None] = mapped_column(Float, nullable=True)
    message: Mapped[str] = mapped_column(Text)
    key: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)  # dedupe key
    explanation: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AuditLog(Base):
    """Hash-chained audit trail ("Sakshi Ledger"). hash = sha256(prev_hash + entry)."""

    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor: Mapped[str] = mapped_column(String(20))  # AI_SYSTEM/HUMAN_OFFICER/CITIZEN/SYSTEM
    agent: Mapped[str | None] = mapped_column(String(40), nullable=True)
    model: Mapped[str | None] = mapped_column(String(60), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    tool: Mapped[str | None] = mapped_column(String(40), nullable=True)
    record_id: Mapped[str | None] = mapped_column(String(24), nullable=True, index=True)
    policy_rule: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(String(10), default="OK")  # OK/BLOCKED/ERROR
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    timestamp: Mapped[str] = mapped_column(String(32))  # ISO string so the hash is stable
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


class DemoTamper(Base):
    """Original text of an audit row edited by the Sakshi Ledger demo, so it can always be restored."""

    __tablename__ = "demo_tamper"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    audit_id: Mapped[int] = mapped_column(Integer, unique=True)
    original_summary: Mapped[str] = mapped_column(Text)


class OfficerCorrection(Base):
    """Officer category fixes. Fed back to the classifier as examples (learning loop)."""

    __tablename__ = "officer_corrections"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    grievance_id: Mapped[str] = mapped_column(ForeignKey("grievances.id"))
    old_category: Mapped[str | None] = mapped_column(String(8), nullable=True)
    new_category: Mapped[str] = mapped_column(String(8))
    officer: Mapped[str] = mapped_column(String(60))
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
