"""Hosted demo clinician sign-off is simulated only: it never becomes
FINAL/releasable. Real users stay gated."""
import secrets

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import create_access_token, get_password_hash
from app.db.models import AdjudicationLog, User
from app.db.session import SessionLocal
from main import app

client = TestClient(app)
FABRICATED_NPI = "1043256787"


def _upsert_user(username, *, is_demo=False, verified=False):
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == username).first()
        if user is None:
            user = User(
                username=username,
                email=f"{username}@carepolicyguard.demo",
                hashed_password=get_password_hash("test-password-not-real"),
                role="Clinician",
                is_active=True,
            )
            db.add(user)
        user.role = "Clinician"
        user.is_active = True
        user.is_demo_user = is_demo
        user.is_verified_medical_pro = verified
        user.npi_number = None
        user.credential_title = None
        user.verification_method = None
        db.commit()
        db.refresh(user)
        return user.id
    finally:
        db.close()


def _case(owner_id):
    case_id = f"CASE-DEMO-SIGNOFF-{secrets.token_hex(4)}"
    db = SessionLocal()
    try:
        db.add(AdjudicationLog(
            case_id=case_id,
            patient_id_masked="PT-***",
            policy_id="LCD-L33829",
            decision="APPROVED",
            raw_confidence=0.9,
            criterion_evaluations_json="[]",
            evidence_spans_json="[]",
            adversarial_audits_json="[]",
            audit_hash="a" * 64,
            sanitized_ehr_preview="Synthetic note.",
            user_id=owner_id,
        ))
        db.commit()
    finally:
        db.close()
    return case_id


def _headers(username, user_id):
    token = create_access_token({"sub": username, "role": "Clinician", "uid": user_id})
    return {"Authorization": f"Bearer {token}"}


def test_hosted_demo_clinician_signs_off_as_simulated(monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", True)
    demo_id = _upsert_user("demo.clinician", is_demo=True, verified=False)
    case_id = _case(demo_id)

    res = client.post(
        f"/api/v1/determination/{case_id}/sign-off",
        headers=_headers("demo.clinician", demo_id),
        json={
            # Fabricated identity in the request must be ignored for demo.
            "signed_by": "Dr. Attending Physician, MD",
            "clinician_credentials": "MD, Board Certified",
            "clinician_npi": FABRICATED_NPI,
            "attestation_notes": "Clinical review completed.",
        },
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["determination_stage"] == "PROVISIONAL"
    assert data["is_releasable"] is False
    assert data["human_sign_off_status"] == "SIMULATED_DEMO_SIGN_OFF"
    assert data["signed_off_by"] == "Simulated demo clinician (demo.clinician)"
    assert "Simulated demo sign-off" in data["message"]
    assert "not sign-off by a verified medical professional" in data["message"]
    assert FABRICATED_NPI not in res.text
    assert "Board Certified" not in res.text

    db = SessionLocal()
    try:
        log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).one()
        assert log.determination_stage == "PROVISIONAL"
        assert log.is_releasable is False
        assert log.human_sign_off_status == "SIMULATED_DEMO_SIGN_OFF"
        assert log.signed_by == "Simulated demo clinician (demo.clinician)"
        assert log.signer_npi is None
        assert log.signer_credentials == "Simulated demo clinician (not verified)"
        assert "Simulated demo sign-off" in (log.required_clinician_action_notes or "")
        assert FABRICATED_NPI not in (log.required_clinician_action_notes or "")
        demo = db.query(User).filter(User.username == "demo.clinician").one()
        assert demo.is_verified_medical_pro is False
        assert demo.npi_number is None
        assert demo.credential_title is None
    finally:
        db.close()

    # Release gate still rejects: final retrieval and EHR push are blocked.
    headers = _headers("demo.clinician", demo_id)
    final_res = client.get(f"/api/v1/determination/{case_id}/final", headers=headers)
    assert final_res.status_code == 412
    push_res = client.post(
        f"/api/v1/packet/{case_id}/ehr-push",
        headers=headers,
        json={"case_id": case_id, "ehr_system": "Epic Systems Hyperdrive"},
    )
    assert push_res.status_code == 412
    packet_res = client.get(f"/api/v1/packet/{case_id}", headers=headers)
    assert packet_res.status_code == 200
    assert packet_res.json()["determination_stage"] == "PROVISIONAL"
    assert packet_res.json()["is_releasable"] is False
    assert packet_res.json()["human_sign_off_status"] == "SIMULATED_DEMO_SIGN_OFF"


def test_real_unverified_clinician_still_cannot_sign_off(monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", True)
    username = f"real_unverified_{secrets.token_hex(4)}"
    user_id = _upsert_user(username, is_demo=False, verified=False)
    case_id = _case(user_id)
    res = client.post(
        f"/api/v1/determination/{case_id}/sign-off",
        headers=_headers(username, user_id),
        json={"attestation_notes": "Attempt."},
    )
    assert res.status_code == 403
    assert "not verified as a medical professional" in res.json()["detail"]


def test_demo_clinician_cannot_sign_off_outside_hosted_demo(monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", False)
    demo_id = _upsert_user("demo.clinician", is_demo=True, verified=False)
    case_id = _case(demo_id)
    res = client.post(
        f"/api/v1/determination/{case_id}/sign-off",
        headers=_headers("demo.clinician", demo_id),
        json={"attestation_notes": "Attempt."},
    )
    assert res.status_code == 403


def test_demo_clinician_override_still_requires_verified(monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", True)
    demo_id = _upsert_user("demo.clinician", is_demo=True, verified=False)
    case_id = _case(demo_id)
    res = client.post(
        f"/api/v1/determination/{case_id}/override",
        headers=_headers("demo.clinician", demo_id),
        json={
            "override_decision": "APPROVED",
            "override_reason": "Synthetic demo override attempt.",
        },
    )
    assert res.status_code == 403
    assert "not verified as a medical professional" in res.json()["detail"]


def test_frontend_signoff_sends_no_fabricated_identity():
    from pathlib import Path

    app_js = Path("app/static/js/app.js").read_text()
    assert "Dr. Attending Physician, MD" not in app_js
    assert "MD, Board Certified" not in app_js
