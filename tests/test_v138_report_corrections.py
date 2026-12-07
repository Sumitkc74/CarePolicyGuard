"""
v138 Report Guards (exactly 3 tests): verify docs/agentic_v138_delivery_report.md
states the v135 vs v137 comparison, provisional=True, 0.65-0.95 tau sweep,
re-measurements/diffs, logging fix, queue invariance, report commit, and CI outcomes.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = ROOT / "docs" / "agentic_v138_delivery_report.md"


def _read_report() -> str:
    assert REPORT_PATH.is_file(), f"Missing v138 delivery report: {REPORT_PATH}"
    return REPORT_PATH.read_text(encoding="utf-8")


def test_v138_report_states_tau_comparison_sweep_and_provisional():
    text = _read_report()
    for required in (
        "0.8580",
        "0.9245",
        "provisional=True",
        "10/18",
        "9/36",
        "0.0443",
        "0.65",
        "0.95",
        "18.5",
        "17.25",
        "309",
    ):
        assert required in text, f"v138 report missing required token: {required}"


def test_v138_report_cites_report_commit():
    text = _read_report()
    assert re.search(r"Report commit:\s*`[0-9a-f]{40}`", text), "Missing 40-char Report commit SHA"
    assert re.search(r"Implementation commit:\s*`[0-9a-f]{40}`", text), "Missing 40-char Implementation commit SHA"
    m = re.search(r"Report commit:\s*`([0-9a-f]{40})`", text)
    assert m is not None
    sha = m.group(1)
    rc = subprocess.run(["git", "cat-file", "-e", f"{sha}^{{commit}}"], cwd=ROOT, check=False)
    assert rc.returncode == 0, f"Report commit {sha} is not a reachable git commit"


def test_v138_report_states_measurements_diffs_and_ci():
    text = _read_report()
    for required in (
        "55/84",
        "18/30",
        "SYN2-NCD-CCTA-APP",
        "calibrated_confidence",
        "Run ",
        "Final CI",
    ):
        assert required in text, f"v138 report missing measurement/CI token: {required}"
