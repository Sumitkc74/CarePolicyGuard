"""
v138 Behaviour Tests: Operative tau correction (0.8580 vs diagnostic 0.9245),
provisional=True, 0.65-0.95 tau sweep, calibrated_confidence logging fix,
and human review queue invariance.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.core.tau_value_model import (
    DEFAULT_ARTIFACT_PATH,
    TAU_ARTIFACT_VERSION,
    derive_tau_from_value_model,
)
from app.services.human_review_service import get_review_paths

ROOT = Path(__file__).resolve().parents[1]
DEV_RUN_PATH = ROOT / "app" / "data" / "benchmarks" / "agentic_v138_three_mode_run.json"
SYN_RUN_PATH = ROOT / "app" / "data" / "benchmarks" / "synthetic_independent_v138_run.json"


def test_v138_operative_tau_comparison_provisional_and_sweep():
    art = derive_tau_from_value_model()
    assert art["version"] == TAU_ARTIFACT_VERSION
    assert art["provisional"] is True
    assert art["v2_used"] is False
    assert art["derived_tau"] == 0.858
    assert art["dev_sample_count"] == 18

    d37 = art["diagnostic_v137_calibration"]
    assert d37["derived_tau"] == 0.9245
    assert d37["dev_sample_count"] == 36
    assert d37["oof_false_approvals"] == 0

    cmp_data = art["derivation_comparison"]
    assert "0.8580" in cmp_data["operative_winner"]
    assert "0.9245" in cmp_data["diagnostic_runner_up"]
    assert len(cmp_data["criteria"]) == 5

    sweep = art["tau_sweep_calibration_n36"]
    assert len(sweep) == 31
    assert sweep[0]["tau"] == 0.65
    assert sweep[-1]["tau"] == 0.95
    plateau = [r for r in sweep if 0.65 <= r["tau"] <= 0.92]
    assert all(r["correct_count"] == 22 and r["utility_excess_defer_cuu"] == 18.5 and r["false_approvals"] == 0 for r in plateau)

    saved = json.loads(DEFAULT_ARTIFACT_PATH.read_text(encoding="utf-8"))
    assert saved["derived_tau"] == 0.858
    assert saved["provisional"] is True


def test_v138_benchmark_logging_and_queue_invariance():
    for path, expected_n in ((DEV_RUN_PATH, 84), (SYN_RUN_PATH, 30)):
        data = json.loads(path.read_text(encoding="utf-8"))
        ag = data["agentic_run"]
        assert len(ag["cases"]) == expected_n
        assert ag["false_approvals"] == 0
        assert ag["false_denials"] == 0
        assert all(c["calibrated_confidence"] is not None for c in ag["cases"])

    paths = get_review_paths()
    concept = json.loads(paths["concept"].read_text(encoding="utf-8"))
    policy = json.loads(paths["policy"].read_text(encoding="utf-8"))
    packets = json.loads(paths["packets"].read_text(encoding="utf-8"))["packets"]
    assert len(concept) == 126
    assert len(policy) == 183
    assert len(packets) == 309
    # The batch-audit file is local runtime state (created by review approvals
    # on a developer machine), not repo state; queue invariance is the counts
    # above. If present locally it must still be a valid audit list.
    if paths["audit"].exists():
        assert isinstance(json.loads(paths["audit"].read_text(encoding="utf-8")), list)
