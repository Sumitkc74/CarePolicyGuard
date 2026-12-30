"""No invented policy_version defaults (schema, ORM, migration)."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_declarative_policy_version_default_is_none():
    from app.schemas.declarative_policy import DeclarativePolicy

    pol = DeclarativePolicy(policy_id="NCD-TEST", title="t", description="d")
    assert pol.policy_version is None
    recorded = DeclarativePolicy(
        policy_id="NCD-TEST", title="t", description="d", policy_version="2024.1"
    )
    assert recorded.policy_version == "2024.1"  # genuinely recorded stays


def test_evaluation_run_column_has_no_default():
    from app.db.models import EvaluationRun

    col = EvaluationRun.__table__.c.policy_version
    assert col.nullable is True
    assert col.default is None
    assert col.server_default is None


def test_no_invented_2024_1_default_in_app_code():
    offenders = []
    for path in (ROOT / "app").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if re.search(r'default\s*=\s*"2024\.1"', text):
            offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []


def test_migration_chain_single_head_drops_default():
    versions = ROOT / "migrations" / "versions"
    revisions = {}
    downs = set()
    for path in versions.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        rev = re.search(r"^revision(?:: str)? = '([^']+)'", text, re.MULTILINE)
        down = re.search(r"^down_revision[^=]*= (?:'([^']+)'|None)", text, re.MULTILINE)
        assert rev, path.name
        revisions[rev.group(1)] = path
        if down and down.group(1):
            downs.add(down.group(1))
    heads = set(revisions) - downs
    assert heads == {"b7c9d2e41a08"}
    migration = revisions["b7c9d2e41a08"].read_text(encoding="utf-8")
    assert "down_revision" in migration and "a1b2c3d4e5f6" in migration
    assert "server_default=None" in migration
    # Existing rows untouched: no UPDATE that would erase recorded versions.
    assert "op.execute" not in migration


def test_route_helpers_reexported_from_routes():
    from app.api import route_helpers, routes

    assert routes.sanitize_audit_log_for_user is route_helpers.sanitize_audit_log_for_user
    assert routes.extract_text_from_upload is route_helpers.extract_text_from_upload
    assert routes._recorded_policy_version is route_helpers._recorded_policy_version
    assert routes._recorded_policy_version(None) is None
    assert routes.extract_text_from_upload("note.txt", b"hello") == "hello"
