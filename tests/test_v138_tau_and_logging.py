"""
v138 Behaviour Tests: Operative tau correction (v135 0.8580 vs v137 0.9245 diagnostic),
provisional=True, 0.65-0.95 tau sweep, calibrated_confidence logging fix,
dev 84 + synthetic 30 remeasurements, RBAC, and queue invariance (309/0).
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.security import UserRole, create_access_token, get_password_hash
from app.core.tau_value_model import (
    DEFAULT_ARTIFACT_PATH,
    TAU_ARTIFACT_VERSION,
    derive_tau_from_value_model,
)
from app.db.models import User
from app.db.session import SessionLocal
from app.services.human_review_service import get_review_paths
from main import app

ROOT = Path(__file__).resolve().parents[1]
DEV_RUN_PATH = ROOT / "app" / "data" / "benchmarks" / "agentic_v138_three_mode_run.json"
SYN_RUN_PATH = ROOT / "app" / "data" / "benchmarks" / "synthetic_independent_v138_run.json"


def test_v138_operative_tau_comparison_provisional_and_sweep():
    art = derive_tau_from_value_model()
    assert art["version"] == TAU_ARTIFACT_VERSION
    assert art["derived_tau"] == 0.858
    assert art["provisional"] is True
    assert art["dev_sample_count"] == 18
    assert art["v2_used"] is False
    assert art["oof_evaluation"]["false_approvals"] == 0

    diag37 = art["diagnostic_v137_calibration"]
    assert diag37["derived_tau"] == 0.9245
    assert diag37["dev_sample_count"] == 36
    assert diag37["oof_false_approvals"] == 0
    assert art["derivation_comparison"]["operative_winner"] == "v135 (tau=0.8580, n=18)"

    sweep = art["tau_sweep_calibration_n36"]
    assert len(sweep) == 31
    assert sweep[0]["tau"] == 0.65
    assert sweep[-1]["tau"] == 0.95
    plateau = [r for r in sweep if 0.65 <= r["tau"] <= 0.92]
    assert all(r["correct_count"] == 22 and r["utility_excess_defer_cuu"] == 18.5 and r["fa_zero_ok"] for r in plateau)

    saved = json.loads(DEFAULT_ARTIFACT_PATH.read_text(encoding="utf-8"))
    assert saved["derived_tau"] == 0.858
    assert saved["provisional"] is True
    assert saved["diagnostic_v137_calibration"]["derived_tau"] == 0.9245


def test_v138_benchmarks_logging_fix_safety_and_queue_invariance():
    dev = json.loads(DEV_RUN_PATH.read_text(encoding="utf-8"))
    syn = json.loads(SYN_RUN_PATH.read_text(encoding="utf-8"))

    for mode_key in ("deterministic_run", "declarative_run", "declarative_131_run", "agentic_run"):
        for c in dev[mode_key]["cases"]:
            assert c["calibrated_confidence"] is not None
        for c in syn[mode_key]["cases"]:
            assert c["calibrated_confidence"] is not None

    assert dev["agentic_run"]["concordant_decisions"] == 54
    assert dev["agentic_run"]["total_cases"] == 84
    assert dev["agentic_run"]["false_approvals"] == 0
    assert dev["agentic_run"]["false_denials"] == 0

    assert syn["agentic_run"]["concordant_decisions"] == 18
    assert syn["agentic_run"]["total_cases"] == 30
    assert syn["agentic_run"]["false_approvals"] == 0
    assert syn["agentic_run"]["false_denials"] == 0

    paths = get_review_paths()
    c_raw = json.loads(paths["concept"].read_text(encoding="utf-8"))
    p_raw = json.loads(paths["policy"].read_text(encoding="utf-8"))
    pk_raw = json.loads(paths["packets"].read_text(encoding="utf-8"))
    c_list = c_raw.get("items", c_raw) if isinstance(c_raw, dict) else c_raw
    p_list = p_raw.get("items", p_raw) if isinstance(p_raw, dict) else p_raw
    pk_list = pk_raw.get("packets", pk_raw.get("items", pk_raw)) if isinstance(pk_raw, dict) else pk_raw
    dec = sum(1 for x in pk_list if x.get("human_decision") or x.get("status") in ("ACCEPTED", "REJECTED"))
    assert len(c_list) == 126
    assert len(p_list) == 183
    assert len(pk_list) == 309
    assert dec == 0


def _ensure_user(username: str, role: str) -> str:
    with SessionLocal() as db:
        u = db.query(User).filter(User.username == username).first()
        if not u:
            db.add(User(
                username=username,
                email=f"{username}@example.org",
                hashed_password=get_password_hash("TestPass!2026"),
                role=role,
                full_name=username,
                is_active=True,
                is_bootstrap=True,
                is_verified_medical_pro=True,
                verification_method="nppes_api",
            ))
            db.commit()
    return create_access_token({"sub": username, "role": role})


def test_v138_tau_derivation_endpoint_rbac():
    client = TestClient(app)
    clin_tok = _ensure_user("v138_clinician", UserRole.CLINICIAN.value)
    resp_clin = client.get("/api/v1/admin/tau-derivation", headers={"Authorization": f"Bearer {clin_tok}"})
    assert resp_clin.status_code == 403

    aud_tok = _ensure_user("v138_auditor", UserRole.AUDITOR.value)
    resp_aud = client.get("/api/v1/admin/tau-derivation", headers={"Authorization": f"Bearer {aud_tok}"})
    assert resp_aud.status_code == 200
    payload = resp_aud.json()
    assert payload["derived_tau"] == 0.858
    assert payload["provisional"] is True
    assert payload["diagnostic_v137_calibration"]["derived_tau"] == 0.9245
