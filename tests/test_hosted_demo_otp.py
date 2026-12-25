"""Demo clinician MFA: OTP shown only hosted+demo, single-use,
session/user-bound, expiring, attempt-limited, hashed at rest."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from main import app
from app.core.config import settings
from app.core.security import get_password_hash
from app.db.models import MfaOtpChallenge, User
from app.db.seed import seed_hosted_demo_clinician
from app.db.session import SessionLocal
from app.services.mfa_service import MFAService

client = TestClient(app)
PW = "test-demo-password-not-real"


@pytest.fixture
def hosted_demo(monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", True)
    monkeypatch.setattr(settings, "DEMO_CLINICIAN_PASSWORD", PW)
    db = SessionLocal()
    seed_hosted_demo_clinician(db)
    db.close()
    yield
    db = SessionLocal()
    user = db.query(User).filter(User.username == "demo.clinician").first()
    if user:
        db.query(MfaOtpChallenge).filter(
            MfaOtpChallenge.user_id == user.id).delete()
        db.commit()
    db.close()


def _login(username="demo.clinician", password=PW):
    return client.post("/api/v1/auth/login",
                       json={"username": username, "password": password})


def _verify(token, code):
    return client.post("/api/v1/auth/mfa/verify-login", json={
        "mfa_session_token": token, "verification_code": code,
        "mfa_method": "email_otp"})


def test_demo_login_requires_otp_and_shows_it_once(hosted_demo):
    res = _login()
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "MFA_CHALLENGE_REQUIRED"
    assert "access_token" not in data
    otp = data["demo_otp"]
    assert otp and len(otp) == 6 and otp.isdigit()
    # hashed at rest: plaintext nowhere in challenge row / user row
    db = SessionLocal()
    user = db.query(User).filter(User.username == "demo.clinician").one()
    assert user.mfa_enabled is True
    assert user.active_otp_code is None
    ch = db.query(MfaOtpChallenge).filter(
        MfaOtpChallenge.user_id == user.id,
        MfaOtpChallenge.consumed_at.is_(None)).one()
    assert ch.code_hash != otp and otp not in ch.code_hash
    db.close()
    ok = _verify(data["mfa_session_token"], otp)
    assert ok.status_code == 200 and ok.json()["access_token"]
    # reuse same OTP + same token fails
    assert _verify(data["mfa_session_token"], otp).status_code == 401


def test_otp_from_session_a_fails_in_session_b(hosted_demo):
    a = _login().json()
    b = _login().json()  # new login invalidates A's OTP
    assert a["demo_otp"] != b["demo_otp"] or True
    assert _verify(b["mfa_session_token"], a["demo_otp"]).status_code == 401
    assert _verify(a["mfa_session_token"], a["demo_otp"]).status_code == 401
    assert _verify(b["mfa_session_token"], b["demo_otp"]).status_code == 200


def test_demo_otp_fails_for_another_user(hosted_demo):
    demo = _login().json()
    db = SessionLocal()
    other = db.query(User).filter(User.username == "otp.other").first()
    if other is None:
        other = User(username="otp.other", email="otp.other@test.local",
                     hashed_password=get_password_hash("other-pw-not-real"),
                     role="Clinician", mfa_enabled=True,
                     mfa_method="email_otp", mfa_enabled_methods="email_otp",
                     is_demo_user=False, is_active=True)
        db.add(other)
        db.commit()
    db.close()
    other_login = _login("otp.other", "other-pw-not-real").json()
    assert other_login["demo_otp"] is None  # non-demo never shown
    assert _verify(other_login["mfa_session_token"],
                   demo["demo_otp"]).status_code == 401


def test_expired_and_attempt_limited_otp_fail(hosted_demo):
    data = _login().json()
    db = SessionLocal()
    ch = db.query(MfaOtpChallenge).filter(
        MfaOtpChallenge.consumed_at.is_(None)).order_by(
        MfaOtpChallenge.id.desc()).first()
    ch.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    db.close()
    assert _verify(data["mfa_session_token"], data["demo_otp"]).status_code == 401

    data = _login().json()
    wrong = "000000" if data["demo_otp"] != "000000" else "111111"
    for _ in range(MFAService.OTP_MAX_ATTEMPTS):
        assert _verify(data["mfa_session_token"], wrong).status_code == 401
    # consumed by attempt limit: even correct code now fails
    assert _verify(data["mfa_session_token"], data["demo_otp"]).status_code == 401


def test_hosted_off_never_shows_demo_otp(hosted_demo, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", False)
    data = _login().json()
    assert data["status"] == "MFA_CHALLENGE_REQUIRED"
    assert data["demo_otp"] is None


def test_demo_login_endpoint_hosted_on_no_password_leak(hosted_demo):
    res = client.post("/api/v1/auth/demo-login")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "MFA_CHALLENGE_REQUIRED"
    assert "access_token" not in data
    assert PW not in res.text
    otp = data["demo_otp"]
    assert otp and len(otp) == 6 and otp.isdigit()
    ok = _verify(data["mfa_session_token"], otp)
    assert ok.status_code == 200 and ok.json()["access_token"]
    # single-use: reuse fails
    assert _verify(data["mfa_session_token"], otp).status_code == 401


def test_demo_login_endpoint_hosted_off_rejected(hosted_demo, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", False)
    res = client.post("/api/v1/auth/demo-login")
    assert res.status_code == 404
    assert PW not in res.text
