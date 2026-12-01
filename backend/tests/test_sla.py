"""Phase 4: SLA model, watcher (early warning, breach, recurrence), insights."""
from datetime import datetime, timedelta

from app.config import settings
from app.ml import sla as sla_model


def _file(client, category_id="C004", locality="Islapur", taluka="Kinwat", text="Water supply irregular for a week"):
    r = client.post("/api/grievances", json={"raw_text": text, "category_id": category_id, "confidence": 0.95,
                                             "taluka": taluka, "locality": locality})
    assert r.status_code == 201, r.text
    return r.json()


def _at(g, days: float) -> str:
    created = datetime.fromisoformat(g["created_at"].rstrip("Z"))
    return (created + timedelta(days=days)).isoformat()


def _resolve(client, gid, dept):
    officer = {"actor": "HUMAN_OFFICER", "officer_id": "OFF-1"}
    assert client.patch(f"/api/grievances/{gid}/assign", json={**officer, "department_id": dept}).status_code == 200
    r = client.patch(f"/api/grievances/{gid}/status", json={**officer, "status": "RESOLVED", "note": "done"})
    assert r.status_code == 200, r.text


def _alerts(client, gid, kind=None):
    return [a for a in client.get("/api/alerts?limit=1000").json()
            if a["grievance_id"] == gid and (kind is None or a["type"] == kind)]


def test_model_card_compares_three_models_and_recommends_threshold(db):
    card = sla_model.train(db)
    sla_model.reset()
    assert set(card["cv"]) == {"baseline", "logistic", "lightgbm"}
    assert card["chosen"] in card["cv"] and card["rows"] == 800
    assert 0.5 <= card["recommended_early_warning_threshold"] <= 0.9
    chosen_auc = card["cv"][card["chosen"]]["auc"]
    assert chosen_auc == max(r["auc"] for r in card["cv"].values())


def test_risk_endpoint_explains_in_plain_words(client):
    g = _file(client)
    r = client.get(f"/api/sla/grievances/{g['id']}").json()
    assert 0 <= r["risk"] <= 1 and r["elapsed_ratio"] < 0.1 and r["overdue"] is False
    assert "historically takes" in r["explanation"] and "x the SLA" in r["explanation"]
    assert r["label"].startswith("AI risk estimate")


def test_watcher_warns_at_70_percent_then_breach_and_escalates_to_d020(client):
    g = _file(client)  # C004: SLA 5 days
    client.post("/api/sla/run", params={"as_of": _at(g, 1)})
    assert _alerts(client, g["id"], "SLA_RISK") == [] or "early warning" in _alerts(client, g["id"], "SLA_RISK")[0]["message"]

    client.post("/api/sla/run", params={"as_of": _at(g, 3.6)})  # 72% elapsed
    risk = _alerts(client, g["id"], "SLA_RISK")
    assert len(risk) == 1 and "historically takes" in risk[0]["message"]
    client.post("/api/sla/run", params={"as_of": _at(g, 3.8)})  # no duplicate alert
    assert len(_alerts(client, g["id"], "SLA_RISK")) == 1

    client.post("/api/sla/run", params={"as_of": _at(g, 5.5)})
    breach = _alerts(client, g["id"], "SLA_BREACH")
    assert len(breach) == 1 and "deadline passed" in breach[0]["message"]
    d020 = client.get("/mock-webhooks/events?webhook_id=MOCK-WEBHOOK-D020&limit=500").json()
    kinds = {e["payload"]["event"] for e in d020 if e["payload"].get("grievance_id") == g["id"]}
    assert {"SLA_RISK", "SLA_BREACH"} <= kinds
    audit = client.get(f"/api/audit-logs?record_id={g['id']}").json()
    assert any(r["agent"] == "SLAWatcher" and r["model"].startswith("sla-") for r in audit)


def test_early_warning_at_filing_for_high_predicted_risk(client, monkeypatch):
    monkeypatch.setattr(settings, "sla_risk_threshold", 0.0)  # every case counts as high risk
    g = _file(client, locality="Dhanora")
    client.post("/api/sla/run", params={"as_of": _at(g, 0.01)})
    risk = _alerts(client, g["id"], "SLA_RISK")
    assert len(risk) == 1 and "early warning at filing" in risk[0]["message"]


def test_resolved_cases_are_not_watched(client):
    g = _file(client, category_id="C006", locality="Taroda", taluka="Nanded", text="Garbage not collected")
    _resolve(client, g["id"], "D003")
    client.post("/api/sla/run", params={"as_of": _at(g, 10)})
    # no SLA alerts for a resolved case (it may still count towards a RECURRING group, which is correct)
    assert _alerts(client, g["id"], "SLA_RISK") == [] and _alerts(client, g["id"], "SLA_BREACH") == []


def test_recurrence_raises_c029_alert_once(client):
    ids = [_file(client, category_id="C009", locality="Wai", taluka="Mahur", text="Streetlight not working")["id"]
           for _ in range(3)]
    client.post("/api/sla/run")
    rec = [a for a in client.get("/api/alerts?type=RECURRING").json() if a["grievance_id"] in ids]
    assert len(rec) == 1 and "C029" in rec[0]["message"] and "3 times" in rec[0]["message"]
    client.post("/api/sla/run")
    assert len([a for a in client.get("/api/alerts?type=RECURRING").json() if a["grievance_id"] in ids]) == 1


def test_insights_and_breaches_prevented(client, monkeypatch):
    monkeypatch.setattr(settings, "sla_risk_threshold", 0.0)
    g = _file(client, category_id="C001", locality="Sonkhed", taluka="Loha", text="Pothole on main road")
    client.post("/api/sla/run", params={"as_of": _at(g, 0.01)})
    before = client.get("/api/sla/insights").json()["live"]["breaches_prevented"]
    _resolve(client, g["id"], "D001")
    ins = client.get("/api/sla/insights").json()
    assert ins["live"]["breaches_prevented"] == before + 1
    assert ins["history"]["breach_rate_resolved"] == 0.653
    b = ins["department_bottlenecks"]
    assert b and b == sorted(b, key=lambda r: -r["avg_delay_over_sla_days"])
    assert client.get("/api/sla/model").json()["chosen"] in ("baseline", "logistic", "lightgbm")


def test_time_travel_can_be_disabled(client, monkeypatch):
    monkeypatch.setattr(settings, "demo_time_travel", False)
    assert client.post("/api/sla/run", params={"as_of": "2030-01-01T00:00:00"}).status_code == 403
