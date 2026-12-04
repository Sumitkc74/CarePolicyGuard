import secrets

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.rate_limiter import limiter
from app.core.security import get_password_hash
from app.db.models import User
from app.db.session import SessionLocal
from app.services.umls_client import UMLSClient
from main import app

client = TestClient(app)


def _create_scratch_user(password: str) -> str:
    db = SessionLocal()
    uname = f"v121_user_{secrets.token_hex(4)}@scratch.local"
    db.add(
        User(
            username=uname,
            email=uname,
            hashed_password=get_password_hash(password),
            role="Clinician",
            is_active=True,
            mfa_enabled=False,
            is_verified_medical_pro=True,
            verification_method="NPPES_API_VERIFIED",
        )
    )
    db.commit()
    db.close()
    return uname


def test_bad_login_throttling_lockout_and_reset():
    limiter.reset_all()
    uname = _create_scratch_user("CorrectPass!1234")

    # 5 bad attempts -> 401; 6th+ -> 429 Too Many Requests (same for unknown account: anti-enumeration)
    for _ in range(5):
        r = client.post("/api/v1/auth/login", json={"username": uname, "password": "WrongPassword!1"})
        assert r.status_code == 401
    locked = client.post("/api/v1/auth/login", json={"username": uname, "password": "WrongPassword!1"})
    assert locked.status_code == 429
    assert "Retry-After" in locked.headers

    # Even unknown username gets identical 401 x5 -> 429 (no account enumeration)
    ghost = f"v121_ghost_{secrets.token_hex(4)}@scratch.local"
    for _ in range(5):
        assert client.post("/api/v1/auth/login", json={"username": ghost, "password": "WrongPassword!1"}).status_code == 401
    ghost_locked = client.post("/api/v1/auth/login", json={"username": ghost, "password": "WrongPassword!1"})
    assert ghost_locked.status_code == 429
    assert ghost_locked.json()["detail"] == locked.json()["detail"]

    # Correct login before threshold works and resets failure counter
    uname2 = _create_scratch_user("CorrectPass!1234")
    for _ in range(3):
        assert client.post("/api/v1/auth/login", json={"username": uname2, "password": "WrongPassword!1"}).status_code == 401
    ok = client.post("/api/v1/auth/login", json={"username": uname2, "password": "CorrectPass!1234"})
    assert ok.status_code == 200
    # After reset, 3 more failures still return 401 (counter was reset to 0)
    for _ in range(3):
        assert client.post("/api/v1/auth/login", json={"username": uname2, "password": "WrongPassword!1"}).status_code == 401


def test_umls_env_file_precedence_over_stale_inherited_env(tmp_path, monkeypatch):
    from app.core.config import resolve_umls_api_key

    env_file = tmp_path / ".env"
    env_file.write_text("UMLS_API_KEY=dotenv-valid-key-placeholder\n", encoding="utf-8")
    monkeypatch.setenv("UMLS_API_KEY", "stale-inherited-env-key")
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)

    key, source = resolve_umls_api_key(env_file)
    assert key == "dotenv-valid-key-placeholder"
    assert source == ".env"

    # Unconfigured path fails closed
    empty_env = tmp_path / "empty.env"
    empty_env.write_text("", encoding="utf-8")
    monkeypatch.delenv("UMLS_API_KEY", raising=False)
    key2, source2 = resolve_umls_api_key(empty_env)
    assert key2 == "" and source2 == "none"
    assert UMLSClient(api_key=key2, cache_path=None).is_configured is False
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "1")
    monkeypatch.setenv("UMLS_API_KEY", "")
    assert Settings(SECRET_KEY="v121-test-secret-key-0123456789abcdef").UMLS_API_KEY == ""
