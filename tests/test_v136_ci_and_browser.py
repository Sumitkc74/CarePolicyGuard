"""
v136 Behaviour Tests: CI post-rewrite caca385 root-cause fix and tau/synthetic integrity.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from unittest.mock import patch

from app.core.tau_value_model import DEFAULT_ARTIFACT_PATH, derive_tau_from_value_model
from tests import test_v90_report_corrections

ROOT = Path(__file__).resolve().parents[1]
SYN_PATH = ROOT / "app" / "data" / "benchmarks" / "synthetic_independent_v135.json"


def test_v90_guard_passes_when_pre_rewrite_caca385_is_unreachable():
    """Simulate fresh post-rewrite CI checkout where `git cat-file -t caca385` fails."""
    real_run = subprocess.run

    def fake_run(cmd, *args, **kwargs):
        if isinstance(cmd, list) and cmd[:3] == ["git", "cat-file", "-t"] and "caca385" in cmd:
            return subprocess.CompletedProcess(cmd, returncode=128, stdout="", stderr="fatal: Not a valid object name")
        return real_run(cmd, *args, **kwargs)

    with patch.object(test_v90_report_corrections.subprocess, "run", side_effect=fake_run):
        test_v90_report_corrections.test_v90_v88_report_telemetry_and_file_counts()


def test_v136_preserves_provisional_tau_and_synthetic_set_integrity():
    art = derive_tau_from_value_model()
    assert art["derived_tau"] == 0.858
    assert art["provisional"] is True
    assert art["dev_sample_count"] == 18
    assert art["diagnostic_v137_calibration"]["derived_tau"] == 0.9245
    assert art["diagnostic_v137_calibration"]["dev_sample_count"] == 36

    saved = json.loads(DEFAULT_ARTIFACT_PATH.read_text(encoding="utf-8"))
    assert saved["derived_tau"] == 0.858
    assert saved["provisional"] is True

    syn = json.loads(SYN_PATH.read_text(encoding="utf-8"))
    assert syn["total_cases"] == 30
    assert syn["frozen_before_tau_derivation"] is True
    expected_hash = hashlib.sha256(json.dumps(syn["cases"], sort_keys=True).encode("utf-8")).hexdigest()
    assert syn["dataset_hash"] == expected_hash
