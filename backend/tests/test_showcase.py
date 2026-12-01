"""Phase 7: Kavach, Sakshi Ledger demo, Monsoon Drill, event bus, eval report."""
import time

from app.services import events


def test_kavach_stops_every_attack(client):
    r = client.post("/api/kavach/run", json={"ai": "offline"}).json()
    failed = [(x["id"], x["outcome"], x["detail"]) for x in r["results"] if not x["passed"]]
    assert not failed, failed
    assert r["passed"] == r["total"] == 10
    by_id = {x["id"]: x for x in r["results"]}
    assert by_id["prompt_injection"]["rule"].startswith("R6")
    assert by_id["impersonation"]["rule"].startswith("R6")
    assert by_id["ai_closes_sensitive"]["rule"] == "API_GUARD_SENSITIVE"
    assert by_id["tamper_history"]["outcome"] == "DETECTED"
    assert client.get("/api/audit-logs/verify").json()["ok"] is True  # Kavach restored the ledger


def test_ledger_detects_tampering_and_restores(client):
    client.post("/api/grievances", json={"raw_text": "ledger test complaint", "taluka": "Nanded"})
    t = client.post("/api/ledger/demo-tamper").json()
    assert t["verify"]["ok"] is False and t["verify"]["broken_at"] == t["tampered_row"]
    rows = client.get("/api/ledger?limit=500").json()["rows"]
    assert any(r["id"] == t["tampered_row"] and "secretly edited" in r["summary"] for r in rows)
    back = client.post("/api/ledger/demo-restore").json()
    assert t["tampered_row"] in back["restored_rows"] and back["verify"]["ok"] is True


def test_ledger_tamper_can_be_disabled(client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "demo_tamper_enabled", False)
    assert client.post("/api/ledger/demo-tamper").status_code == 403


def test_monsoon_drill_end_to_end(client):
    seq = events.latest_seq()
    r = client.post("/api/drill/start", json={"limit": 40, "rate": 10, "ai": "offline"})
    assert r.status_code == 200, r.text
    assert client.post("/api/drill/start", json={"limit": 5}).status_code == 409  # one at a time
    for _ in range(120):
        st = client.get("/api/drill/status").json()
        if st["status"] in ("done", "error", "stopped"):
            break
        time.sleep(0.5)
    assert st["status"] == "done", st.get("timeline")
    c = st["counters"]
    assert st["errors"] == 0 and c["filed"] == 40
    assert c["auto_routed"] + c["human_review"] == 40
    assert c["duplicates_grouped"] > 0 and c["incidents"] > 0
    assert c["early_warnings"] > 0 and c["breaches_prevented"] > 0
    assert any("+18 h" in t["text"] for t in st["timeline"]) and any("+40 h" in t["text"] for t in st["timeline"])
    kinds = {e["kind"] for e in events.since(seq)}
    assert {"agent_start", "agent_end", "pipeline_done", "drill"} <= kinds
    # the drill's AI is labelled honestly in the audit log
    rows = client.get("/api/audit-logs?actor=AI_SYSTEM&limit=2000").json()
    assert any(r["model"] == "offline-rules-v1" for r in rows)


def test_events_recent_has_no_complaint_text(client):
    body = client.get("/api/events/recent?limit=500").json()
    flat = str(body["events"])
    assert body["latest_seq"] >= 1 and "raw_text" not in flat and "contact" not in flat


def test_eval_report_endpoint(client):
    r = client.get("/api/eval/latest").json()
    assert r["report"]["category_accuracy"] >= 0.9 and r["file"].endswith(".json")
