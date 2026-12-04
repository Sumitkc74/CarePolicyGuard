import os
import secrets
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from app.core.rate_limiter import limiter
from app.core.security import get_password_hash
from app.db.models import User
from app.db.session import get_db
from main import app

ROOT = Path(__file__).resolve().parents[1]


def _run_alembic(db_url: str, *args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )


def test_alembic_upgrade_downgrade_reupgrade_and_login_throttle(tmp_path):
    db_file = tmp_path / "mig_v122.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    # 1. Start at previous head 716b2f0e0fa7 with an existing users table
    _run_alembic(db_url, "upgrade", "716b2f0e0fa7")
    engine = create_engine(db_url, connect_args={"check_same_thread": False})
    User.__table__.create(bind=engine, checkfirst=True)
    insp = inspect(engine)
    assert insp.has_table("users")
    assert not insp.has_table("login_throttle_records")

    # 2. Upgrade to head (5f695efff56e) and verify exact columns & PK
    _run_alembic(db_url, "upgrade", "head")
    insp = inspect(engine)
    assert insp.has_table("login_throttle_records")
    cols = {c["name"]: c for c in insp.get_columns("login_throttle_records")}
    assert set(cols.keys()) == {"throttle_key", "failed_attempts", "window_started_at", "locked_until"}
    assert cols["throttle_key"]["nullable"] is False
    assert cols["failed_attempts"]["nullable"] is False
    assert cols["window_started_at"]["nullable"] is False
    assert cols["locked_until"]["nullable"] is True
    pk = insp.get_pk_constraint("login_throttle_records")
    assert pk["constrained_columns"] == ["throttle_key"]

    # 3. Downgrade to 716b2f0e0fa7 drops ONLY login_throttle_records
    _run_alembic(db_url, "downgrade", "716b2f0e0fa7")
    insp = inspect(engine)
    assert not insp.has_table("login_throttle_records")
    assert insp.has_table("users")

    # 4. Re-upgrade to head and verify live login throttling against migrated DB
    _run_alembic(db_url, "upgrade", "head")
    insp = inspect(engine)
    assert insp.has_table("login_throttle_records")

    MigratedSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = MigratedSession()
    uname = f"v122_mig_{secrets.token_hex(4)}@scratch.local"
    db.add(
        User(
            username=uname,
            email=uname,
            hashed_password=get_password_hash("CorrectPass!1234"),
            role="Clinician",
            is_active=True,
            mfa_enabled=False,
            is_verified_medical_pro=True,
            verification_method="NPPES_API_VERIFIED",
        )
    )
    db.commit()
    db.close()

    def _override_get_db():
        session = MigratedSession()
        try:
            yield session
        finally:
            session.close()

    limiter.reset_all()
    prev_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override_get_db
    try:
        client = TestClient(app)
        for _ in range(5):
            assert client.post("/api/v1/auth/login", json={"username": uname, "password": "Wrong!1"}).status_code == 401
        locked = client.post("/api/v1/auth/login", json={"username": uname, "password": "Wrong!1"})
        assert locked.status_code == 429
        assert "Retry-After" in locked.headers
    finally:
        if prev_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = prev_override
        engine.dispose()


def test_alembic_fresh_upgrade_head(tmp_path):
    db_file = tmp_path / "fresh_v122.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    _run_alembic(db_url, "upgrade", "head")
    current = _run_alembic(db_url, "current")
    assert "5f695efff56e" in current.stdout

    engine = create_engine(db_url, connect_args={"check_same_thread": False})
    try:
        insp = inspect(engine)
        assert insp.has_table("login_throttle_records")
    finally:
        engine.dispose()
