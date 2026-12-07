"""
v137 Delivery Report Guard Tests (exactly 3 guards).
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = ROOT / "docs" / "agentic_v137_delivery_report.md"


def _read_report() -> str:
    assert REPORT_PATH.is_file(), f"Missing v137 delivery report: {REPORT_PATH}"
    return REPORT_PATH.read_text(encoding="utf-8")


def test_v137_report_states_deferrals_calibration_synthetic_and_queue():
    text = _read_report()
    for required in (
        "## Deferral Root-Cause Analysis",
        "## Larger Homogeneous Calibration Set & Tau Derivation",
        "## Synthetic & Dev Evaluation at Derived Tau",
        "## Human Queue Readiness & Browser Verification",
        "0.9245",
        "Chow (1970)",
        "Platt (1999)",
        "Guo et al. (2017)",
        "No held-out v2",
        "There is no production-readiness finding",
    ):
        assert required in text, f"Missing required section/statement: {required}"


def test_v137_report_cites_report_commit():
    text = _read_report()
    m_base = re.search(r"Baseline head:\s*`([0-9a-f]{40})`", text)
    m_impl = re.search(r"Implementation commit:\s*`([0-9a-f]{40})`", text)
    m_rep = re.search(r"Report commit:\s*`([0-9a-f]{40})`", text)
    assert m_base and m_impl and m_rep, "Report must cite 40-char baseline, implementation, and report SHAs."
    assert m_rep.group(1) != "0" * 40 and "[pending]" not in text.lower()
    res = subprocess.run(
        ["git", "cat-file", "-t", m_rep.group(1)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0 and res.stdout.strip() == "commit"


def test_v137_report_states_suite_and_ci_outcome():
    text = _read_report()
    assert "## Test and Coverage Verification" in text
    assert "## Final CI" in text
    assert "### Failing and erroring tests" in text
    ci = text.split("## Final CI", 1)[1]
    for label in ("Baseline", "Implementation", "Report"):
        assert re.search(
            rf"(?m)^- {label} .*? (No runs\.|Run \d+ .*?\b(?:success|failure|cancelled|skipped)\b.*)$",
            ci,
        ), f"Missing CI status line for {label}"
