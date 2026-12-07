"""
v135 Behaviour Tests: CI post-rewrite helper, unbiased OOF tau derivation,
independent synthetic test set, and /admin/tau-derivation RBAC endpoint.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.tau_value_model import (
    ACADEMIC_BASIS,
    DEFAULT_DEV_SCORES,
    TAU_ARTIFACT_VERSION,
    derive_tau_from_value_model,
)
from main import app
from tests.git_report_guard_utils import verify_report_commit_or_skip_historical

ROOT = Path(__file__).resolve().parents[1]
SYN_PATH = ROOT / "app" / "data" / "benchmarks" / "synthetic_independent_v135.json"


def test_ci_helper_skips_unreachable_historical_commit_with_reason():
    with pytest.raises(pytest.skip.Exception) as exc_info:
        verify_report_commit_or_skip_historical("deadbeef" * 5, cwd=ROOT)
    assert "unreachable in fresh post-rewrite checkout" in str(exc_info.value)


def test_unbiased_oof_tau_derivation_includes_full_math_and_academic_basis():
    art = derive_tau_from_value_model()
    assert art["version"] == TAU_ARTIFACT_VERSION
    assert art["v2_used"] is False
    assert art["provisional"] is True
    assert art["dev_sample_count"] == 18
    assert art["diagnostic_v137_calibration"]["dev_sample_count"] == 36
    assert art["diagnostic_v137_calibration"]["derived_tau"] == 0.9245
    art_small = derive_tau_from_value_model(dev_dataset=DEFAULT_DEV_SCORES)
    assert art_small["provisional"] is True
    assert art_small["dev_sample_count"] == 18
    assert art["oof_evaluation"]["method"].startswith("3-fold stratified out-of-fold")
    assert len(art["oof_evaluation"]["folds"]) == 3
    assert art["oof_evaluation"]["false_approvals"] == 0
    assert art["emergency_fallback"]["value"] == 0.85
    assert art["emergency_fallback"]["not_derived"] is True
    assert len(art["risk_coverage_curve"]) >= 10
    citations = " ".join(x["citation"] for x in ACADEMIC_BASIS)
    for author in ("Chow (1970)", "El-Yaniv", "Platt (1999)", "Guo et al. (2017)"):
        assert author in citations


def test_independent_synthetic_set_frozen_balanced_and_leakage_free():
    assert SYN_PATH.is_file()
    data = json.loads(SYN_PATH.read_text(encoding="utf-8"))
    assert data["synthetic"] is True
    assert data["frozen_before_tau_derivation"] is True
    assert data["total_cases"] == 30
    assert data["label_counts"] == {"APPROVED": 10, "DENIED": 10, "DEFERRED_TO_HUMAN": 10}
    assert data["leakage_check_vs_84_dev"]["exact_narrative_matches"] == 0
    assert data["leakage_check_vs_84_dev"]["max_5gram_overlap_rate"] < 0.25
    expected_hash = hashlib.sha256(
        json.dumps(data["cases"], sort_keys=True).encode("utf-8")
    ).hexdigest()
    assert data["dataset_hash"] == expected_hash


def test_admin_tau_derivation_endpoint_allows_admin_auditor_and_denies_clinician():
    from app.api.deps import get_current_user
    from app.core.security import UserRole
    from app.db.models import User

    client = TestClient(app)

    def _mock_user(role: str):
        return lambda: User(
            id=1,
            username=f"test_{role}",
            email=f"test_{role}@example.com",
            hashed_password="x",
            role=role,
            is_active=True,
        )

    try:
        app.dependency_overrides[get_current_user] = _mock_user(UserRole.ADMIN.value)
        r_admin = client.get("/api/v1/admin/tau-derivation")
        assert r_admin.status_code == 200
        assert "oof_evaluation" in r_admin.json()

        app.dependency_overrides[get_current_user] = _mock_user(UserRole.AUDITOR.value)
        r_aud = client.get("/api/v1/admin/tau-derivation")
        assert r_aud.status_code == 200

        app.dependency_overrides[get_current_user] = _mock_user(UserRole.CLINICIAN.value)
        r_clin = client.get("/api/v1/admin/tau-derivation")
        assert r_clin.status_code == 403
    finally:
        app.dependency_overrides.clear()
