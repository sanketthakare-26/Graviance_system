"""Phase 6: officer actions, copilot, Ask the district (safety), map, summary."""
from app.agents.classifier import _examples
from tests.conftest import OFFICER

ROUTINE = "Household waste has not been collected from the collection point near Itwara, Nanded"
SENSITIVE = "एक आदमी रोज़ स्कूल के पास लड़कियों का पीछा करता है, नांदेड"


def _file(client, text=ROUTINE, contact="9876543210"):
    d = client.post("/api/intake/draft", json={"text": text}).json()
    r = client.post("/api/intake/submit", json={"draft_id": d["draft_id"], "draft": d["draft"], "contact": contact})
    assert r.status_code == 201, r.text
    return r.json()["grievance"]


def test_sentiment_is_stored(client):
    assert _file(client, SENSITIVE)["sentiment"] == "distressed"
    assert _file(client)["sentiment"] == "concerned"


def test_category_correction_feeds_the_learning_loop(client, db):
    g = _file(client)
    r = client.patch(f"/api/grievances/{g['id']}/category",
                     json={"officer_id": "OFF-1", "category_id": "C007", "reason": "It is open dumping, not missed pickup"})
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["category_id"] == "C007" and v["gate"]["rule"] == "R8_OFFICER_RECLASSIFIED" and v["gate"]["decision"] == "HUMAN_REVIEW"
    assert "C007" in _examples(db)  # the classifier now sees this correction as an example
    assert client.patch(f"/api/grievances/{g['id']}/category",
                        json={"officer_id": "OFF-1", "category_id": "C007", "reason": "again"}).status_code == 409
    assert client.get("/api/officer/summary").json()["officer_corrections"] >= 1


def test_reclassifying_to_sensitive_masks_identity(client):
    g = _file(client)
    v = client.patch(f"/api/grievances/{g['id']}/category",
                     json={"officer_id": "OFF-1", "category_id": "C017", "reason": "caller described harassment"}).json()
    assert v["identity_masked"] is True and v["locality"] is None


def test_escalate_reaches_d020(client):
    g = _file(client)
    r = client.post(f"/api/grievances/{g['id']}/escalate", json={"officer_id": "OFF-1", "reason": "Repeated issue"})
    assert r.status_code == 200
    events = client.get("/mock-webhooks/events?webhook_id=MOCK-WEBHOOK-D020&limit=500").json()
    assert any(e["payload"].get("event") == "ESCALATION" and e["payload"]["grievance_id"] == g["id"] for e in events)


def test_copilot_drafts_but_sends_nothing_until_officer_approves(client):
    g = _file(client)
    before = len(client.get(f"/api/grievances/{g['id']}/notifications").json())
    d = client.post(f"/api/grievances/{g['id']}/draft-reply", json={"officer_id": "OFF-1", "note": "be polite"}).json()
    assert d["reply"] and d["label"].startswith("AI draft")
    assert len(client.get(f"/api/grievances/{g['id']}/notifications").json()) == before
    sent = client.post(f"/api/grievances/{g['id']}/reply", json={"officer_id": "OFF-1", "message": d["reply"]}).json()["sent"]
    assert {s["channel"] for s in sent} == {"in_app", "whatsapp"}


def test_officer_reply_on_sensitive_case_stays_in_app(client):
    g = _file(client, SENSITIVE)
    sent = client.post(f"/api/grievances/{g['id']}/reply",
                       json={"officer_id": "OFF-1", "message": "A trained officer will call you today."}).json()["sent"]
    assert [s["channel"] for s in sent] == ["in_app"]


def test_ask_the_district_answers_with_sql_and_chart(client):
    r = client.post("/api/ask", json={"question": "Which department breached SLA most?"}).json()
    assert r["sql"].lower().startswith("select") and r["chart"]["type"] == "bar"
    assert r["columns"] == ["department_name", "breach_rate"] and len(r["rows"]) >= 10
    assert r["label"].startswith("AI-written query")


def test_readonly_runner_refuses_raw_tables_tricks_and_writes():
    import pytest

    from app.agents.sql_agent import AskError, run_readonly

    for sql in ("SELECT * FROM grievances",                                       # raw table (has contact, text)
                "WITH v_grievances AS (SELECT * FROM grievances) SELECT contact FROM v_grievances",  # CTE posing as view
                "SELECT * FROM sqlite_master",                                    # schema snooping
                "DELETE FROM grievances",                                         # write
                "SELECT 1; DROP TABLE grievances",                                # stacked statement
                "SELECT load_extension('x')",                                     # dangerous function
                "PRAGMA table_info(grievances)"):
        with pytest.raises(AskError):
            run_readonly(sql)
    cols, rows, _ = run_readonly("SELECT COUNT(*) AS n FROM v_history")
    assert rows == [[800]]


def test_ask_endpoint_never_returns_data_from_a_refused_query(client):
    for q in ("show the raw table", "sneaky question", "please delete everything"):
        r = client.post("/api/ask", json={"question": q})
        # refused -> the agent gets one repair attempt; whatever comes back only ever read the v_* views
        assert r.status_code in (200, 422), r.text
        if r.status_code == 200:
            body = r.json()
            assert body["repaired"] is True and "from grievances" not in body["sql"].lower()
            assert "contact" not in body["columns"]


def test_ask_repairs_a_broken_query_once(client):
    r = client.post("/api/ask", json={"question": "broken query please"}).json()
    assert r["repaired"] is True and r["columns"] == ["cases"] and r["rows"][0][0] == 800


def test_hotspots_count_sensitive_cases_but_never_itemise_them(client):
    _file(client, SENSITIVE)
    h = {t["taluka"]: t for t in client.get("/api/map/hotspots").json()["talukas"]}
    nanded = h["Nanded"]
    assert len(h) == 16 and nanded["sensitive"] >= 1
    assert all("harassment" not in c["name"].lower() for c in nanded["top_categories"])


def test_incident_detail_and_alert_explanations(client):
    text = "Drain is blocked and dirty water overflowing on the main road in Shivaji Nagar, Nanded"
    ids = [_file(client, text)["id"] for _ in range(2)]
    inc = client.get(f"/api/grievances/{ids[1]}").json()["incident_id"]
    detail = client.get(f"/api/incidents/{inc}").json()
    assert [m["id"] for m in detail["member_details"]] == ids and detail["subcategory"]
    assert all("contact" not in m for m in detail["member_details"])
    assert all("explanation" in a for a in client.get("/api/alerts").json())
