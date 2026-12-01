"""Phase 9: officer token for a public deployment. Citizen endpoints stay open."""
import pytest

from app.config import settings

TOKEN = "demo-secret-123"


@pytest.fixture
def locked(monkeypatch):
    monkeypatch.setattr(settings, "officer_access_token", TOKEN)


def test_officer_endpoints_need_the_token(client, locked):
    for method, path in [("get", "/api/grievances"), ("get", "/api/officer/summary"), ("get", "/api/alerts"),
                         ("get", "/api/audit-logs"), ("get", "/api/ledger"), ("post", "/api/kavach/run"),
                         ("get", "/api/drill/status"), ("get", "/api/sla/insights"), ("get", "/api/history"),
                         ("get", "/api/events/recent"), ("get", "/api/eval/latest")]:
        r = getattr(client, method)(path, **({"json": {}} if method == "post" else {}))
        assert r.status_code == 401, (path, r.status_code)
    ok = client.get("/api/officer/summary", headers={"X-Officer-Token": TOKEN})
    assert ok.status_code == 200
    assert client.get(f"/api/events/recent?token={TOKEN}").status_code == 200  # EventSource style
    assert client.get("/api/officer/summary", headers={"X-Officer-Token": "wrong"}).status_code == 401


def test_citizen_endpoints_stay_open(client, locked):
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/categories").status_code == 200
    d = client.post("/api/intake/draft", json={"text": "Household waste not collected near Itwara, Nanded"})
    assert d.status_code == 200
    body = d.json()
    s = client.post("/api/intake/submit", json={"draft_id": body["draft_id"], "draft": body["draft"]})
    assert s.status_code == 201
    gid = s.json()["grievance"]["id"]
    assert client.get(f"/api/grievances/{gid}/track").status_code == 200
    # ...but the officer view of the same case is protected
    assert client.get(f"/api/grievances/{gid}").status_code == 401


def test_no_token_configured_means_open(client):
    assert settings.officer_access_token == ""
    assert client.get("/api/officer/summary").status_code == 200
