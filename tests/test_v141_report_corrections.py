"""
v141 Report Guards (exactly 3 tests): verify docs/agentic_v141_delivery_report.md
records the all-CMS catalog 4-mode table, tau=0.858 provisional sweep,
no same-set comparison caveat, and verification outcomes.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = ROOT / "docs" / "agentic_v141_delivery_report.md"


def _read_report() -> str:
    assert REPORT_PATH.is_file(), f"Missing v141 delivery report: {REPORT_PATH}"
    return REPORT_PATH.read_text(encoding="utf-8")


def test_v141_report_states_four_modes_and_new_set_caveat():
    text = _read_report()
    for required in (
        "cd0b86024b3b532fbdbd05c9f8413e8ed605343c",
        "41/84",
        "37/84",
        "47/84",
        "59/84",
        "12 dev cases are new policies",
        "8 criteria changed semantics",
    ):
        assert required in text, f"v141 report missing required token: {required}"


def test_v141_report_states_tau_provisional_and_sweep():
    text = _read_report()
    for required in ("0.858", "provisional", "0.65", "0.95", "52.75"):
        assert required in text, f"v141 report missing tau/sweep token: {required}"


def test_v141_report_states_suite_and_synthetic_labelling():
    text = _read_report()
    for required in (
        "project-authored synthetic",
        "not held-out",
        "not clinical validation",
        "77%",
    ):
        assert required in text, f"v141 report missing labelling/suite token: {required}"
