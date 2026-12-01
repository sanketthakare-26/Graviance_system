"""Read-only, PII-free views for "Ask the district" (text-to-SQL).

The SQL agent may ONLY read these views (enforced by the SQLite authorizer in sql_agent.py):
no complaint text, no contact, no citizen reference; locality is NULL for identity-hiding categories.
"""
from sqlalchemy import text
from sqlalchemy.engine import Engine

VIEWS: dict[str, str] = {
    "v_grievances": """
        SELECT g.id, g.category_id, c.category, c.subcategory, c.sensitive, g.taluka,
               CASE WHEN c.identity_hiding OR g.sensitive_signal THEN NULL ELSE g.locality END AS locality,
               g.status, g.gate_decision, g.gate_rule, g.priority_score, g.urgency, g.sentiment,
               g.channel, g.language, g.assigned_dept AS department_id, d.department_name,
               g.incident_id, g.dispute_count, g.breach_risk,
               g.created_at, g.due_at, g.resolved_at, g.closed_at,
               CASE WHEN g.due_at IS NULL THEN NULL
                    WHEN g.resolved_at IS NOT NULL THEN g.resolved_at > g.due_at
                    ELSE datetime('now') > g.due_at END AS breached_sla
        FROM grievances g
        LEFT JOIN categories c ON c.category_id = g.category_id
        LEFT JOIN departments d ON d.department_id = g.assigned_dept""",
    "v_history": """
        SELECT h.grievance_id, h.category_id, c.category, c.subcategory, c.sensitive, h.taluka, h.locality,
               h.department_id, d.department_name, h.submission_date, h.resolution_date, h.status,
               h.priority, h.sla_days, h.days_taken, h.breached_sla, h.citizen_feedback,
               h.resolution_actor, h.ai_auto_closed
        FROM history_cases h
        LEFT JOIN categories c ON c.category_id = h.category_id
        LEFT JOIN departments d ON d.department_id = h.department_id""",
    "v_alerts": """
        SELECT a.id, a.type, a.grievance_id, a.incident_id, a.risk, a.acknowledged, a.created_at
        FROM alerts a""",
    "v_departments": """
        SELECT department_id, department_name, service_scope FROM departments""",
    "v_categories": """
        SELECT category_id, category, subcategory, responsible_department_id AS department_id, sla_days,
               sensitive, identity_hiding, default_priority, auto_resolution_allowed
        FROM categories""",
}

SCHEMA_DOC = """v_grievances(id, category_id, category, subcategory, sensitive 0/1, taluka, locality, status
  [SUBMITTED|IN_REVIEW|ASSIGNED|IN_PROGRESS|RESOLVED|CLOSED|REOPENED], gate_decision [AUTO_ROUTE|HUMAN_REVIEW],
  gate_rule, priority_score 0-100, urgency [low|medium|high], sentiment, channel, language, department_id,
  department_name, incident_id, dispute_count, breach_risk 0-1, created_at, due_at, resolved_at, closed_at
  (datetimes 'YYYY-MM-DD HH:MM:SS'), breached_sla 0/1)   -- live complaints filed in PRATISAAD
v_history(grievance_id, category_id, category, subcategory, sensitive, taluka, locality, department_id,
  department_name, submission_date, resolution_date ('YYYY-MM-DD'), status, priority [LOW|MEDIUM|HIGH|CRITICAL],
  sla_days, days_taken, breached_sla 0/1, citizen_feedback, resolution_actor, ai_auto_closed 0/1)
  -- 800 past cases 2024-01 .. 2026-11 (synthetic)
v_alerts(id, type [SLA_RISK|SLA_BREACH|RECURRING|DISPUTE|ESCALATION|VERIFY_RESOLUTION|WORK_ORDER_FAILED],
  grievance_id, incident_id, risk, acknowledged 0/1, created_at)
v_departments(department_id, department_name, service_scope)
v_categories(category_id, category, subcategory, department_id, sla_days, sensitive, identity_hiding,
  default_priority, auto_resolution_allowed)
Talukas: Nanded, Ardhapur, Mudkhed, Bhokar, Biloli, Degloor, Kandhar, Loha, Naigaon, Hadgaon, Kinwat, Mahur,
  Dharmabad, Umri, Himayatnagar, Mukhed."""


def create_views(engine: Engine) -> None:
    if engine.dialect.name != "sqlite":
        return  # Postgres: create equivalent views + a read-only role before enabling "Ask the district"
    with engine.begin() as conn:
        for name, body in VIEWS.items():
            conn.execute(text(f"DROP VIEW IF EXISTS {name}"))
            conn.execute(text(f"CREATE VIEW {name} AS {body}"))
