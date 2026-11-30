import re
from pathlib import Path

REPORT_PATH = Path(__file__).resolve().parent.parent / "docs" / "agentic_v105_delivery_report.md"


def _read_report() -> str:
    assert REPORT_PATH.exists(), f"Missing delivery report: {REPORT_PATH}"
    return REPORT_PATH.read_text(encoding="utf-8")


def test_v105_report_states_derived_tau() -> None:
    text = _read_report()
    assert "0.75" in text, "v105 report must state candidate tau = 0.75"
    assert "REJECTED" in text, "v105 report must state held-out v2 validation outcome (REJECTED)"
    assert "0.85" in text, "v105 report must state final ABSTENTION_THRESHOLD (0.85)"
    assert re.search(r"FA\s*[=:]\s*3|false_approvals[^\n]*3", text, re.IGNORECASE), (
        "v105 report must record the held-out v2 FA = 3 result"
    )


def test_v105_report_cites_report_commit() -> None:
    text = _read_report()
    assert "[pending" not in text.lower(), "v105 report must not contain [pending] placeholders"
    assert "0" * 40 not in text, "v105 report must not contain 40-zero placeholder hashes"
    m = re.search(r"Report commit:\s*`([0-9a-f]{40})`", text)
    assert m is not None, "v105 report must cite its own 40-char Report commit hash"


def test_v105_report_states_suite_outcome() -> None:
    text = _read_report()
    assert re.search(r"pytest\s+tests/", text), "v105 report must record the Task 6 pytest suite run"
    assert re.search(r"passed", text, re.IGNORECASE), "v105 report must record the pytest suite outcome"
    assert "BENCH/v1" in text or "5/5" in text, "v105 report must record the BENCH/v1 outcome"
