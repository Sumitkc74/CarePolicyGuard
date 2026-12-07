"""
v138 Delivery Report Guards (exactly 3 tests):
1. Tau comparison (v135 0.858 operative vs v137 0.9245 diagnostic), provisional=True, and 0.65-0.95 sweep.
2. Measurements (54/84 dev, 18/30 synthetic, FA=0), calibrated_confidence logging fix, and 309/0 queue invariance.
3. Report commit citation, defects first, and CI Run IDs.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = ROOT / "docs" / "agentic_v138_delivery_report.md"


def test_v138_report_states_tau_comparison_sweep_and_provisional():
    assert REPORT_PATH.is_file(), "docs/agentic_v138_delivery_report.md must exist"
    text = REPORT_PATH.read_text(encoding="utf-8")
    for token in (
        "0.858",
        "0.9245",
        "provisional",
        "18.5",
        "17.25",
        "0.65",
        "0.95",
        "diagnostic",
        "operative",
    ):
        assert token in text, f"Missing tau/sweep detail in v138 report: {token}"


def test_v138_report_states_measurements_diffs_logging_fix_and_queue():
    assert REPORT_PATH.is_file(), "docs/agentic_v138_delivery_report.md must exist"
    text = REPORT_PATH.read_text(encoding="utf-8")
    for token in (
        "54/84",
        "18/30",
        "calibrated_confidence",
        "309",
        "126",
        "183",
        "Playwright",
        "SYN2-NCD-CCTA-APP",
        "DEV-LCD-PCI-APP",
    ):
        assert token in text, f"Missing measurement/queue detail in v138 report: {token}"


def test_v138_report_cites_report_commit_and_ci_runs():
    assert REPORT_PATH.is_file(), "docs/agentic_v138_delivery_report.md must exist"
    text = REPORT_PATH.read_text(encoding="utf-8")
    assert "## Defects & Blockers" in text or "## Defects" in text
    assert "## Final CI" in text
    assert "6c8ffddb2675e2c7033d0cccbb5cbd06e6bee487" in text
    match = re.search(r"Report commit:\s*`([0-9a-f]{40})`", text)
    assert match, "Report must cite 40-char Report commit SHA"
    rc = subprocess.run(
        ["git", "cat-file", "-e", f"{match.group(1)}^{{commit}}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert rc.returncode == 0, f"Report commit {match.group(1)} is not a reachable commit"
