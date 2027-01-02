import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text

from app.core.config import settings
from app.core.tau_value_model import resolve_operative_tau
from main import app

ROOT = Path(__file__).resolve().parents[1]


def test_docker_compose_and_requirements_postgres_driver_consistency():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    services = compose["services"]
    assert "db" in services and "carepolicyguard-api" in services
    assert "healthcheck" in services["db"] and "healthcheck" in services["carepolicyguard-api"]
    assert "postgresql://" in "\n".join(services["carepolicyguard-api"]["environment"])

    reqs = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    assert re.search(r"(?m)^psycopg2-binary==", reqs)
    assert re.search(r"(?m)^alembic==", reqs)


def test_health_endpoints_return_healthy_and_frozen_tau(monkeypatch):
    # Frozen operative tau is the derived default; a local .env may legitimately
    # override ABSTENTION_THRESHOLD/ENABLE_PHI_MASKING, so pin settings here and
    # assert the derivation itself separately instead of depending on local env.
    assert resolve_operative_tau()[0] == 0.858
    monkeypatch.setattr(settings, "ABSTENTION_THRESHOLD", 0.858)
    monkeypatch.setattr(settings, "ENABLE_PHI_MASKING", True)
    client = TestClient(app)
    for path in ("/health", "/api/v1/health"):
        resp = client.get(path)
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "healthy"
        assert body["tau_threshold"] == 0.858
        assert body["phi_masking"] is True


def test_backup_restore_sqlite_with_alembic_head(tmp_path):
    src_db = tmp_path / "src.db"
    bak_db = tmp_path / "src.db.bak"
    restored_db = tmp_path / "restored.db"

    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{src_db.as_posix()}"
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=env, check=True)

    shutil.copy2(src_db, bak_db)
    shutil.copy2(bak_db, restored_db)

    engine = create_engine(f"sqlite:///{restored_db.as_posix()}", connect_args={"check_same_thread": False})
    try:
        insp = inspect(engine)
        assert insp.has_table("login_throttle_records")
        with engine.connect() as conn:
            ver = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert ver == "e5f7a9b31c04"
    finally:
        engine.dispose()


def test_readme_links_powershell_syntax_and_synthetic_disclaimers():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    links = re.findall(r"\[[^\]]+\]\(([^)#]+)(?:#[^)]*)?\)", readme)
    missing = [l for l in links if not l.startswith(("http://", "https://")) and not (ROOT / l).exists()]
    assert not missing, f"Missing README local links: {missing}"
    # Full quickstart detail moved to docs/DEPLOYMENT.md; the PowerShell /
    # migration pins follow it there, unchanged.
    deployment = (ROOT / "docs" / "DEPLOYMENT.md").read_text(encoding="utf-8")
    assert "$env:SECRET_KEY = $(python -c" in deployment
    assert "alembic upgrade head" in deployment
    assert "e5f7a9b31c04" in deployment
    lower = readme.lower()
    assert "synthetic/author-labelled" in lower and "not held-out" in lower
