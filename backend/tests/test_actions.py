"""Phase 3: Action agent, department callback, notifications, Dispute agent."""
from datetime import timedelta

from app.db.models import Grievance
from app.utils import utcnow
from tests.conftest import OFFICER

ROUTINE = "Household waste has not been collected from the collection point near Itwara, Nanded"


def _file(client, text=ROUTINE, contact="9876543210", **kw):
    d = client.post("/api/intake/draft", json={"text": text, **kw}).json()
    r = client.post("/api/intake/submit", json={"draft_id": d["draft_id"], "draft": d["draft"], "contact": contact})
    assert r.status_code == 201, r.text
    return r.json()["grievance"]


def _wo(client, gid):
    return client.get(f"/api/work-orders?grievance_id={gid}").json()[0]


def _notes(client, gid):
    return client.get(f"/api/grievances/{gid}/notifications").json()


def test_auto_path_assigns_drafts_work_order_fires_webhook_and_notifies(client):
    g = _file(client)
    assert g["status"] == "IN_PROGRESS" and g["assigned_dept"] == "D003"
    wo = _wo(client, g["id"])
    assert wo["status"] == "SENT" and wo["webhook_id"] == "MOCK-WEBHOOK-D003"
    assert wo["drafted_by"] == "fake-llm" and wo["title"]
    assert wo["estimated_days"] <= 2  # clamped to the C006 SLA even though the LLM said 99
    assert len(wo["payload"]["checklist"]) <= 4
    events = client.get("/mock-webhooks/events?webhook_id=MOCK-WEBHOOK-D003").json()
    assert any(e["payload"].get("work_order_id") == wo["id"] for e in events)

    notes = _notes(client, g["id"])
    assert [n["event"] for n in notes] == ["registered_auto", "registered_auto"]  # one event, two channels
    assert {n["channel"] for n in notes} == {"in_app", "whatsapp"}
    wa = next(n for n in notes if n["channel"] == "whatsapp")
    assert wa["recipient"] == "******3210" and "9876543210" not in str(notes)
    assert wo["id"] in wa["message"] and "Sanitation" in wa["message"]


def test_department_done_then_citizen_confirms_closes_as_ai(client):
    g = _file(client)
    wo = _wo(client, g["id"])
    r = client.post(f"/mock-webhooks/{wo['webhook_id']}/complete",
                    json={"work_order_id": wo["id"], "note": "Garbage point cleared"}).json()
    assert r["outcome"] == "resolved_awaiting_citizen" and r["status"] == "RESOLVED"
    got = client.get(f"/api/grievances/{g['id']}").json()
    assert got["resolution_actor"] == "AI_SYSTEM" and got["resolution_text"] == "Garbage point cleared"
    resolved_msg = [n for n in _notes(client, g["id"]) if n["event"] == "resolved"][0]["message"]
    assert "Garbage point cleared" in resolved_msg and "dispute" in resolved_msg

    track = client.get(f"/api/grievances/{g['id']}/track").json()
    assert track["can_confirm"] and track["status"] == "RESOLVED"

    closed = client.post(f"/api/grievances/{g['id']}/confirm", json={}).json()
    assert closed["status"] == "CLOSED" and closed["resolution_actor"] == "AI_SYSTEM"
    assert _notes(client, g["id"])[-1]["event"] == "closed"
    # a callback can't be replayed
    again = client.post(f"/mock-webhooks/{wo['webhook_id']}/complete", json={"work_order_id": wo["id"]})
    assert again.status_code == 409


def test_failed_work_order_goes_to_officer(client):
    g = _file(client)
    wo = _wo(client, g["id"])
    r = client.post(f"/mock-webhooks/{wo['webhook_id']}/complete",
                    json={"work_order_id": wo["id"], "success": False, "note": "Truck broke down"}).json()
    assert r["outcome"] == "sent_to_officer"
    got = client.get(f"/api/grievances/{g['id']}").json()
    assert got["status"] == "IN_REVIEW" and got["gate"]["rule"] == "R7_WORK_ORDER_FAILED"
    assert any(a["type"] == "WORK_ORDER_FAILED" and a["grievance_id"] == g["id"] for a in client.get("/api/alerts").json())


def test_sensitive_case_neutral_message_and_masked_duty_officer_alert(client):
    g = _file(client, text="एक आदमी रोज़ स्कूल के पास लड़कियों का पीछा करता है, नांदेड")
    assert g["gate"]["decision"] == "HUMAN_REVIEW"
    notes = _notes(client, g["id"])
    assert {n["event"] for n in notes} == {"registered_sensitive"}
    msg = notes[0]["message"]
    assert "112" in msg and "पीछा" not in msg and "गोपनीय" in msg  # Hindi, confidential, no details
    events = client.get("/mock-webhooks/events?webhook_id=MOCK-WEBHOOK-D017").json()
    alert = next(e["payload"] for e in events if e["payload"].get("grievance_id") == g["id"])
    assert alert["event"] == "HUMAN_REVIEW_REQUIRED" and alert["locality"] is None
    assert "पीछा" not in str(alert)  # complaint text never leaves in a webhook


def test_department_done_on_human_case_needs_officer_verification(client):
    g = _file(client, text="एक आदमी रोज़ स्कूल के पास लड़कियों का पीछा करता है, नांदेड")
    client.patch(f"/api/grievances/{g['id']}/assign", json={**OFFICER, "department_id": "D017"})
    wo = client.post("/api/work-orders", json={**OFFICER, "grievance_id": g["id"], "details": "Patrol near school"}).json()
    r = client.post(f"/mock-webhooks/{wo['webhook_id']}/complete", json={"work_order_id": wo["id"], "note": "Patrol done"}).json()
    assert r["outcome"] == "officer_must_verify"
    assert client.get(f"/api/grievances/{g['id']}").json()["status"] != "RESOLVED"


def _resolved(client):
    g = _file(client)
    wo = _wo(client, g["id"])
    client.post(f"/mock-webhooks/{wo['webhook_id']}/complete", json={"work_order_id": wo["id"], "note": "Cleared"})
    return g


def test_dispute_agent_reopens_alerts_department_and_escalates_on_repeat(client):
    g = _resolved(client)
    r = client.post(f"/api/grievances/{g['id']}/dispute", json={"reason": "The garbage is back again"}).json()
    assert r["status"] == "REOPENED" and r["gate"]["rule"] == "R5_DISPUTED"
    assert r["dispute"]["analysis"]["dispute_type"] == "recurred" and r["dispute"]["escalated"] is False
    assert _notes(client, g["id"])[-1]["event"] == "reopened"
    d003 = client.get("/mock-webhooks/events?webhook_id=MOCK-WEBHOOK-D003").json()
    assert any(e["payload"].get("event") == "DISPUTE" and e["payload"]["grievance_id"] == g["id"] for e in d003)

    # officer resolves again, citizen disputes again -> escalation to D020
    client.patch(f"/api/grievances/{g['id']}/status", json={**OFFICER, "status": "RESOLVED", "note": "Cleared again"})
    r2 = client.post(f"/api/grievances/{g['id']}/dispute", json={"reason": "Still not cleared"}).json()
    assert r2["dispute_count"] == 2 and r2["dispute"]["escalated"] is True
    assert "disputed 2 times" in r2["dispute"]["escalation_reasons"]
    d020 = client.get("/mock-webhooks/events?webhook_id=MOCK-WEBHOOK-D020").json()
    assert any(e["payload"].get("event") == "ESCALATION" and e["payload"]["grievance_id"] == g["id"] for e in d020)
    assert any(a["type"] == "ESCALATION" and a["grievance_id"] == g["id"] for a in client.get("/api/alerts").json())
    why = client.get(f"/api/grievances/{g['id']}/why").json()
    assert any(s["agent"] == "DisputeAgent" for s in why["agent_path"])


def test_dispute_with_safety_concern_escalates_immediately(client):
    g = _resolved(client)
    r = client.post(f"/api/grievances/{g['id']}/dispute",
                    json={"reason": "Nobody came, and now there is a live wire hanging in the garbage"}).json()
    assert r["dispute"]["analysis"]["safety_concern"] is True and r["dispute"]["escalated"] is True


def test_dispute_window(client, db):
    g = _resolved(client)
    row = db.get(Grievance, g["id"])
    row.resolved_at = utcnow() - timedelta(days=31)
    db.commit()
    r = client.post(f"/api/grievances/{g['id']}/dispute", json={"reason": "Not fixed"})
    assert r.status_code == 409 and "30-day" in r.json()["detail"]


def test_email_contact_and_marathi_messages(client):
    g = _file(client, text="आमच्या भागात कचरा उचलला नाही, नांदेड इतवारा", contact="ramesh.p@example.com")
    notes = _notes(client, g["id"])
    email = next(n for n in notes if n["channel"] == "email")
    assert email["recipient"] == "r***@example.com" and email["language"] == "mr"
    assert email["message"].startswith("प्रतिसाद: तुमची तक्रार")
