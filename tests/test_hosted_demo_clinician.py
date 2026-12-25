"""Hosted synthetic-demo clinician: clinician-only, env password,
password never exposed to browser, admin routes denied."""
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.deps import require_role
from app.core.config import settings
from app.core.security import UserRole, verify_password
from app.db.models import Base, User
from app.db.seed import seed_database, seed_hosted_demo_clinician

PW = "test-demo-password-not-real"


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


@pytest.fixture
def hosted(monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", True)
    monkeypatch.setattr(settings, "DEMO_CLINICIAN_PASSWORD", PW)
    monkeypatch.setattr(settings, "SEED_DEMO_USERS", True)


def test_seeds_clinician_only_idempotent(db, hosted):
    seed_database(db)
    seed_database(db)  # idempotent
    users = db.query(User).all()
    assert [u.username for u in users] == ["demo.clinician"]
    assert users[0].role == UserRole.CLINICIAN.value
    assert users[0].mfa_enabled is True
    assert users[0].mfa_method == "email_otp"
    assert users[0].is_demo_user is True


def test_login_password_comes_from_env(db, hosted):
    seed_hosted_demo_clinician(db)
    user = db.query(User).filter(User.username == "demo.clinician").one()
    assert verify_password(PW, user.hashed_password)
    assert not verify_password("wrong", user.hashed_password)


def test_missing_env_password_fails_closed(db, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_CLINICIAN_PASSWORD", "")
    with pytest.raises(ValueError):
        seed_hosted_demo_clinician(db)
    assert db.query(User).count() == 0


def test_health_never_exposes_demo_password(monkeypatch):
    from main import health_check

    monkeypatch.setattr(settings, "DEMO_CLINICIAN_PASSWORD", PW)
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", False)
    off = health_check()
    assert off["demo_clinician_username"] is None
    assert "demo_clinician_password" not in off
    assert PW not in str(off)

    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", True)
    on = health_check()
    assert on["demo_clinician_username"] == "demo.clinician"
    assert "demo_clinician_password" not in on
    assert PW not in str(on)


def test_demo_clinician_denied_admin(db, hosted):
    seed_hosted_demo_clinician(db)
    user = db.query(User).one()
    checker = require_role([UserRole.ADMIN.value])
    with pytest.raises(HTTPException) as exc:
        checker(current_user=user)
    assert exc.value.status_code == 403
