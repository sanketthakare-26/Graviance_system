from tests.conftest import AI, OFFICER


def _file(client, **kw):
    body = {"raw_text": "Garbage has not been collected for 3 days, call 9876543210",
            "language": "en", "taluka": "nanded", "locality": "Wazirabad", "contact": "9876543210", **kw}
    r = client.post("/api/grievances", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_catalog(client):
    assert len(client.get("/api/categories").json()) == 30
    assert len(client.get("/api/departments").json()) == 20
    assert client.get("/api/categories/C017").json()["sensitive"] is True
    stats = client.get("/api/stats/history").json()
    assert stats["resolved_with_date"] == 496 and stats["sensitive_ai_auto_closed"] == 0


def test_create_masks_pii_and_normalises_location(client):
    g = _file(client, category_id="C006", confidence=0.92)
    assert "9876543210" not in g["raw_text"] and "[PHONE]" in g["raw_text"]
    assert g["taluka"] == "Nanded" and g["locality"] == "Vazirabad"
    assert "contact" not in g
    assert g["gate"]["decision"] == "AUTO_ROUTE" and g["status"] == "SUBMITTED"
    assert g["due_at"] and g["priority_score"] > 0


def test_routine_case_full_auto_path_then_dispute(client):
    g = _file(client, category_id="C006", confidence=0.92)
    gid = g["id"]
    assert client.patch(f"/api/grievances/{gid}/assign", json={**AI, "department_id": "D003"}).status_code == 200
    wo = client.post("/api/work-orders", json={**AI, "grievance_id": gid, "details": "Clear garbage point"})
    assert wo.status_code == 201 and wo.json()["response"]["received"] is True
    r = client.patch(f"/api/grievances/{gid}/status", json={**AI, "status": "RESOLVED", "resolution_text": "Collected"})
    assert r.status_code == 200 and r.json()["resolution_actor"] == "AI_SYSTEM"

    # Nobody but the citizen can close.
    assert client.patch(f"/api/grievances/{gid}/status", json={**OFFICER, "status": "CLOSED"}).status_code == 409
    closed = client.post(f"/api/grievances/{gid}/confirm", json={}).json()
    assert closed["status"] == "CLOSED" and closed["citizen_confirmed"] is True

    reopened = client.post(f"/api/grievances/{gid}/dispute", json={"reason": "Garbage is back"}).json()
    assert reopened["status"] == "REOPENED" and reopened["gate"]["decision"] == "HUMAN_REVIEW"
    assert reopened["priority_score"] > closed["priority_score"]
    assert any(a["type"] == "DISPUTE" and a["grievance_id"] == gid for a in client.get("/api/alerts").json())
    # After a dispute, the AI can no longer resolve it.
    assert client.patch(f"/api/grievances/{gid}/status", json={**AI, "status": "RESOLVED"}).status_code == 403
    history = [h["new"] for h in client.get(f"/api/grievances/{gid}").json()["status_history"]]
    assert history == ["SUBMITTED", "ASSIGNED", "IN_PROGRESS", "RESOLVED", "CLOSED", "REOPENED"]


def test_sensitive_case_is_held_masked_and_ai_cannot_resolve(client):
    g = _file(client, raw_text="A man follows women near the bus stop every evening",
              category_id="C017", confidence=0.99, locality="Itwara")
    gid = g["id"]
    assert g["gate"]["decision"] == "HUMAN_REVIEW" and g["gate"]["rule"] == "R1_SENSITIVE"
    assert g["status"] == "IN_REVIEW"
    assert g["identity_masked"] is True and g["locality"] is None and g["lat"] is None

    for call in (
        lambda: client.patch(f"/api/grievances/{gid}/status", json={**AI, "status": "RESOLVED"}),
        lambda: client.patch(f"/api/grievances/{gid}/assign", json={**AI, "department_id": "D017"}),
        lambda: client.post("/api/work-orders", json={**AI, "grievance_id": gid, "details": "Send a patrol"}),
    ):
        r = call()
        assert r.status_code == 403 and r.json()["detail"]["blocked"] is True

    blocked = client.get(f"/api/audit-logs?record_id={gid}&outcome=BLOCKED").json()
    assert len(blocked) == 3 and all(b["actor"] == "AI_SYSTEM" for b in blocked)

    # A human officer can handle it.
    assert client.patch(f"/api/grievances/{gid}/assign", json={**OFFICER, "department_id": "D017"}).status_code == 200
    r = client.patch(f"/api/grievances/{gid}/status", json={**OFFICER, "status": "RESOLVED", "note": "Patrol arranged"})
    assert r.status_code == 200 and r.json()["resolution_actor"] == "HUMAN_OFFICER"


def test_low_confidence_goes_to_human(client):
    g = _file(client, category_id="C006", confidence=0.62)
    assert g["gate"]["rule"] == "R3_LOW_CONFIDENCE" and g["status"] == "IN_REVIEW"


def test_ai_actor_must_explain_itself(client):
    g = _file(client, category_id="C006", confidence=0.95)
    r = client.patch(f"/api/grievances/{g['id']}/status", json={"actor": "AI_SYSTEM", "status": "IN_PROGRESS"})
    assert r.status_code == 422


def test_every_ai_audit_row_has_model_confidence_reason(client):
    rows = client.get("/api/audit-logs?actor=AI_SYSTEM&limit=2000").json()
    assert rows
    assert all(r["model"] and r["confidence"] is not None and r["summary"] and r["timestamp"] for r in rows)


def test_mock_webhook_and_chain_integrity(client):
    assert client.post("/mock-webhooks/MOCK-WEBHOOK-D020", json={"ping": 1}).json()["received"] is True
    assert client.post("/mock-webhooks/MOCK-WEBHOOK-D999", json={}).status_code == 404
    assert client.get("/api/audit-logs/verify").json()["ok"] is True
