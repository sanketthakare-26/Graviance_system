"""Phase 5 backend: voice intake, repeat-complaint notice, citizen tracking."""
import re


def _stt(client, spoken: str, mime="audio/wav", **form):
    # The fake LLM "transcribes" by decoding the bytes, so tests can choose what was said.
    return client.post("/api/stt", files={"file": ("complaint.wav", spoken.encode("utf-8"), mime)}, data=form)


def test_voice_transcript_and_one_trace_from_recording_to_grievance(client):
    r = _stt(client, "आमच्या भागात कचरा उचलला नाही, नांदेड इतवारा", language_hint="mr")
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["language"] == "mr" and "कचरा" in t["text"] and re.fullmatch(r"[0-9a-f]{32}", t["trace_id"])
    d = client.post("/api/intake/draft", json={"text": t["text"], "trace_id": t["trace_id"]}).json()
    assert d["trace_id"] == t["trace_id"]
    g = client.post("/api/intake/submit", json={"draft_id": d["draft_id"], "draft": d["draft"], "channel": "voice"}).json()
    assert g["grievance"]["trace_id"] == t["trace_id"] and g["grievance"]["channel"] == "voice"
    # the audit row for speech never contains the words spoken
    rows = [a for a in client.get("/api/audit-logs?actor=AI_SYSTEM&limit=2000").json() if a["tool"] == "speech_to_text"]
    assert rows and all("कचरा" not in a["summary"] for a in rows)


def test_voice_input_validation(client):
    assert _stt(client, "x", mime="audio/webm").status_code == 415
    assert client.post("/api/stt", files={"file": ("a.wav", b"", "audio/wav")}).status_code == 422
    big = client.post("/api/stt", files={"file": ("a.wav", b"0" * (5 * 1024 * 1024 + 1), "audio/wav")})
    assert big.status_code == 413
    assert client.post("/api/intake/draft", json={"text": "hello there", "trace_id": "not-a-trace"}).status_code == 422


def test_repeat_complaint_notice_without_revealing_the_other_citizen(client):
    text = "Drain is blocked near the bus depot and dirty water is overflowing in Taroda, Nanded"
    first = client.post("/api/intake/draft", json={"text": text}).json()
    assert first["known_issue"] is None
    filed = client.post("/api/intake/submit", json={"draft_id": first["draft_id"], "draft": first["draft"],
                                                    "contact": "9000000001"}).json()["grievance"]
    second = client.post("/api/intake/draft", json={"text": text}).json()
    k = second["known_issue"]
    assert k and k["can_still_file"] is True and k["category"]
    assert filed["id"] not in str(k) and "9000000001" not in str(k) and "depot" not in str(k)


def test_no_notice_for_sensitive_cases(client):
    text = "A man keeps harassing girls at the bus stop in Itwara, Nanded"
    first = client.post("/api/intake/draft", json={"text": text}).json()
    client.post("/api/intake/submit", json={"draft_id": first["draft_id"], "draft": first["draft"]})
    again = client.post("/api/intake/draft", json={"text": text}).json()
    assert again["safe_mode"] is True and again["known_issue"] is None


def test_track_is_citizen_safe_and_localised(client):
    d = client.post("/api/intake/draft", json={"text": "आमच्या भागात कचरा उचलला नाही, नांदेड इतवारा"}).json()
    gid = client.post("/api/intake/submit", json={"draft_id": d["draft_id"], "draft": d["draft"]}).json()["grievance"]["id"]
    t = client.get(f"/api/grievances/{gid}/track").json()
    assert t["language"] == "mr" and t["timeline"][0]["label"] == "नोंदवली"
    assert t["messages"] and t["latest_message"] == t["messages"][-1]["message"]
    flat = str(t)
    for internal in ("gate", "R3_", "R4_", "note", "officer_id", "contact", "raw_text"):
        assert internal not in flat
    assert client.get(f"/api/grievances/{gid}/track", params={"lang": "hi"}).json()["timeline"][0]["label"] == "दर्ज"
