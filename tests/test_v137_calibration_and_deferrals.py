"""
v137 Behaviour Tests: Larger homogeneous calibration set (n=36),
leakage checks vs 84 dev and 30 synthetic, and unbiased tau=0.9245 derivation.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from app.core.tau_value_model import DEFAULT_ARTIFACT_PATH, derive_tau_from_value_model

ROOT = Path(__file__).resolve().parents[1]
CAL_PATH = ROOT / "app" / "data" / "benchmarks" / "synthetic_calibration_v137.json"
CAL_SCORES_PATH = ROOT / "app" / "data" / "benchmarks" / "synthetic_calibration_v137_scores.json"


def test_v137_calibration_dataset_frozen_balanced_and_leakage_checked():
    assert CAL_PATH.is_file()
    data = json.loads(CAL_PATH.read_text(encoding="utf-8"))
    assert data["synthetic"] is True
    assert data["frozen_before_scoring"] is True
    assert data["total_cases"] == 36
    assert data["label_counts"] == {"APPROVED": 12, "DENIED": 12, "DEFERRED_TO_HUMAN": 12}
    assert data["leakage_check_vs_84_dev"]["exact_narrative_matches"] == 0
    assert data["leakage_check_vs_30_syn"]["exact_narrative_matches"] == 0
    expected_hash = hashlib.sha256(json.dumps(data["cases"], sort_keys=True).encode("utf-8")).hexdigest()
    assert data["dataset_hash"] == expected_hash


def test_v137_homogeneous_calibration_scores_and_unbiased_tau_derivation():
    assert CAL_SCORES_PATH.is_file()
    sc = json.loads(CAL_SCORES_PATH.read_text(encoding="utf-8"))
    assert sc["total_cases"] == 36
    assert sc["false_approvals"] == 0
    assert sc["false_denials"] == 0

    art = derive_tau_from_value_model()
    assert art["dev_sample_count"] == 18
    assert art["provisional"] is True
    assert art["derived_tau"] == 0.858
    assert art["diagnostic_v137_calibration"]["derived_tau"] == 0.9245
    assert art["diagnostic_v137_calibration"]["oof_false_approvals"] == 0
    assert art["diagnostic_v137_calibration"]["dev_sample_count"] == 36
    assert art["oof_evaluation"]["false_approvals"] == 0

    saved = json.loads(DEFAULT_ARTIFACT_PATH.read_text(encoding="utf-8"))
    assert saved["derived_tau"] == 0.858
    assert saved["provisional"] is True
    assert saved["diagnostic_v137_calibration"]["derived_tau"] == 0.9245
    assert saved["diagnostic_v137_calibration"]["dev_sample_count"] == 36
