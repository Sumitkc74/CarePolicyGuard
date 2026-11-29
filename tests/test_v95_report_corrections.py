"""v95 report-correction guard tests (Task 3(a))."""

from pathlib import Path
import re

V92_REPORT = Path("docs/agentic_v92_delivery_report.md")
V95_REPORT = Path("docs/agentic_v95_delivery_report.md")


def test_v95_v92_report_states_measurement_superseded() -> None:
    """Corrected v92 report must state the v92 measurement ran while red and is superseded by v95."""
    assert V92_REPORT.exists(), "docs/agentic_v92_delivery_report.md must exist"
    text = V92_REPORT.read_text(encoding="utf-8")
    lower = text.lower()
    assert "superseded" in lower, "v92 report must state the v92 measurement is superseded"
    assert "54dbc54" in text, "v92 report must reference v92 measurement git_head 54dbc54"
    assert "red" in lower and "precondition" in lower, (
        "v92 report must state the v92 measurement ran while the suite was red (precondition violation)"
    )
    assert "agentic_v95_three_mode_run.json" in text, (
        "v92 report must name the superseding v95 run JSON"
    )
    assert "2846ffb" in text, (
        "v92 report must name the superseding v95 measurement git_head (2846ffb)"
    )


def test_v95_report_cites_report_commit() -> None:
    """v95 delivery report must cite its report commit with a full 40-character SHA-1 hash."""
    assert V95_REPORT.exists(), "docs/agentic_v95_delivery_report.md must exist"
    text = V95_REPORT.read_text(encoding="utf-8")
    assert "[pending" not in text.lower(), "v95 report must not contain pending commit placeholders"
    match = re.search(r"\*\*Report Commit\*\*:\s*`([0-9a-f]{40})`", text)
    assert match is not None, (
        "v95 report must cite **Report Commit**: `<40-char-sha1>`"
    )


def test_v95_report_states_judge_call_analysis() -> None:
    """v95 delivery report must state the v95 judge-call total, Task 1 cause, and <=108 bound status."""
    assert V95_REPORT.exists(), "docs/agentic_v95_delivery_report.md must exist"
    text = V95_REPORT.read_text(encoding="utf-8")
    lower = text.lower()
    assert "121" in text, "v95 report must state the v95 recomputed judge-call total (121)"
    assert "108" in text and "missed" in lower, (
        "v95 report must state plainly that the <= 108 judge-call bound is still missed"
    )
    assert "CRIT-CCTA-01-TECH" in text, (
        "v95 report must attribute the CCTA +1 judge call to CRIT-CCTA-01-TECH"
    )
    assert "60" in text and ("wall" in lower or "budget" in lower), (
        "v95 report must explain the +13 -NEG cases completing under the 60s wall-time budget"
    )
