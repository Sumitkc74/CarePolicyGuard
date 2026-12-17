"""
v141 Behaviour Tests: All-CMS Catalog 84-case three-mode benchmark artifact,
confidence presence, tau=0.858 provisional sweep, and Admin latest-benchmark loader.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.core.tau_value_model import derive_tau_from_value_model
from app.services.latest_benchmark_report import load_latest_benchmark_report

ROOT = Path(__file__).resolve().parents[1]
V140_RUN_PATH = ROOT / "app" / "data" / "benchmarks" / "agentic_v140_three_mode_run.json"


def test_v141_all_cms_benchmark_artifact_integrity():
    assert V140_RUN_PATH.is_file()
    data = json.loads(V140_RUN_PATH.read_text(encoding="utf-8"))
    meta = data["metadata"]
    assert meta["git_head_full"] == "cd0b86024b3b532fbdbd05c9f8413e8ed605343c"
    assert "qwen2.5:3b" in meta["model"]
    assert "8 calls / 60s" in meta["budget"]

    for arm in ("deterministic_run", "declarative_run", "declarative_131_run", "agentic_run"):
        cases = data[arm]["cases"]
        assert len(cases) == 84
        assert all(c.get("calibrated_confidence") is not None for c in cases)

    ag = data["agentic_run"]
    assert ag["concordant_decisions"] == 59
    assert ag["false_approvals"] == 0
    assert ag["false_denials"] == 0
    assert ag["deferrals"] == 25

    tau_art = derive_tau_from_value_model()
    assert tau_art["derived_tau"] == 0.858
    assert tau_art["provisional"] is True


def test_v141_latest_benchmark_report_loads_v140_artifact():
    report = load_latest_benchmark_report()
    assert report.artifact_filename == "agentic_v140_three_mode_run.json"
    assert len(report.arms) == 4
