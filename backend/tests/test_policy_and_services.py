from sqlalchemy import select

from app.agents.policy_gate import ai_may_resolve, policy_gate
from app.db.models import AuditLog, Category
from app.services.audit_chain import AuditError, append_audit, verify_chain
from app.services.pii import citizen_ref, mask_pii
from app.services.priority import compute_priority

import pytest


def test_seed_report(seeded_db):
    assert seeded_db["departments"] == 20
    assert seeded_db["categories"] == 30
    assert seeded_db["history_cases"] == 800
    assert seeded_db["sensitive_categories"] == ["C010", "C017", "C018", "C026", "C030"]


def test_every_flagged_category_goes_to_human_even_at_full_confidence(db):
    # Reads flags from the DB (the category master), not from a hard-coded list.
    for cat in db.scalars(select(Category)):
        d = policy_gate(cat, 1.0)
        if cat.sensitive or cat.identity_hiding or not cat.auto_resolution_allowed:
            assert d.decision == "HUMAN_REVIEW", cat.category_id
            assert not ai_may_resolve(cat)
        else:
            assert d.decision == "AUTO_ROUTE", cat.category_id


def test_gate_confidence_threshold(db):
    garbage = db.get(Category, "C006")
    assert policy_gate(garbage, 0.92).decision == "AUTO_ROUTE"
    assert policy_gate(garbage, 0.79).rule == "R3_LOW_CONFIDENCE"
    assert policy_gate(garbage, None).rule == "R3_LOW_CONFIDENCE"
    assert policy_gate(None, 0.99).rule == "R0_UNKNOWN_CATEGORY"
    assert policy_gate(db.get(Category, "C017"), 0.99).rule == "R1_SENSITIVE"


def test_audit_chain_detects_tampering(db):
    for i in range(3):
        append_audit(db, actor="SYSTEM", summary=f"chain test {i}", record_id="TEST")
    assert verify_chain(db)["ok"]

    row = db.scalars(select(AuditLog).where(AuditLog.record_id == "TEST").order_by(AuditLog.id)).first()
    original = row.summary
    row.summary = "edited by someone"
    db.commit()
    result = verify_chain(db)
    assert not result["ok"] and result["broken_at"] == row.id

    row.summary = original
    db.commit()
    assert verify_chain(db)["ok"]


def test_ai_audit_rows_require_model_and_confidence(db):
    with pytest.raises(AuditError):
        append_audit(db, actor="AI_SYSTEM", summary="no model given")


@pytest.mark.parametrize("text,label", [
    ("call me on 9876543210 please", "PHONE"),
    ("my number is +91 98765 43210", "PHONE"),
    ("aadhaar 1234 5678 9012", "ID_NUMBER"),
    ("mail ramesh.p@gmail.com", "EMAIL"),
    ("My name is Ramesh Patil and the road is broken", "NAME"),
    ("माझे नाव सुनीता पाटील आहे, रस्ता खराब आहे", "NAME"),
    ("मेरा नाम राजेश है", "NAME"),
])
def test_pii_masking(text, label):
    masked, found = mask_pii(text)
    assert label in found
    assert f"[{label}]" in masked


def test_pii_leaves_normal_text_alone():
    text = "I am facing water problem in Vazirabad for 3 days"
    assert mask_pii(text) == (text, [])


@pytest.mark.parametrize("text,expected", [
    ("Work has begun on the road, skill centre closed", []),
    ("A man with a gun threatened us", ["threat"]),
    ("He keeps harassing girls", ["harassment"]),
    ("खुला तार लटक रहा है", ["electrical_hazard"]),
    ("शाळेजवळ मुलींचा पाठलाग करतो", ["harassment"]),
])
def test_sensitive_terms_word_boundaries(text, expected):
    from app.services.safety_terms import sensitive_matches
    assert sensitive_matches(text) == expected


def test_citizen_ref_is_stable_and_masked():
    a, b = citizen_ref("9876543210"), citizen_ref("9876543210")
    assert a == b and a.startswith("Citizen #") and "9876" not in a


def test_priority_depends_only_lightly_on_report_count():
    one = compute_priority(default_priority="HIGH", urgency="high", report_count=1).score
    many = compute_priority(default_priority="HIGH", urgency="high", report_count=1000).score
    assert many <= one * 1.15 + 0.1
    child = compute_priority(default_priority="HIGH", urgency="high", text="near the school, children walk here").score
    assert child > one
