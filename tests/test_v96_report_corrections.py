"""v96 report-correction guard tests (Task 3(a))."""

import re
from pathlib import Path

V96_REPORT = Path("docs/agentic_v96_delivery_report.md")


def test_v96_report_states_settled_number() -> None:
    """v96 delivery report must state the settled agentic number (57/84) and CATARACT verdict."""
    assert V96_REPORT.exists(), "docs/agentic_v96_delivery_report.md must exist"
    text = V96_REPORT.read_text(encoding="utf-8")
    lower = text.lower()
    assert "57/84" in text, "v96 report must state the settled agentic number 57/84"
    assert "deferred_to_human" in lower, "v96 report must state CATARACT verdict DEFERRED_TO_HUMAN"
    assert "2 of 2" in lower or "2/2" in lower, (
        "v96 report must state the 2-of-2 repeat count for the fallback full-run repeats"
    )


def test_v96_report_cites_report_commit() -> None:
    """v96 delivery report must cite its report commit with a full 40-character SHA-1 hash."""
    assert V96_REPORT.exists(), "docs/agentic_v96_delivery_report.md must exist"
    text = V96_REPORT.read_text(encoding="utf-8")
    assert "[pending" not in text.lower(), "v96 report must not contain pending commit placeholders"
    match = re.search(r"\*\*Report Commit\*\*:\s*`([0-9a-f]{40})`", text)
    assert match is not None, "v96 report must cite **Report Commit**: `<40-char-sha1>`"


def test_v96_report_states_repeat_table() -> None:
    """v96 delivery report must include the CATARACT repeat-run table with all required fields."""
    assert V96_REPORT.exists(), "docs/agentic_v96_delivery_report.md must exist"
    text = V96_REPORT.read_text(encoding="utf-8")
    for token in (
        "70.52",
        "68.45",
        "CRIT-CAT-01",
        "CRIT-CAT-02",
        "CRIT-CAT-EXCL-01",
        "DEFERRED_TO_HUMAN",
    ):
        assert token in text, f"v96 report repeat table must include {token}"
