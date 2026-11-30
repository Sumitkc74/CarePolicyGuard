"""v101 report-correction guard tests (Task 3)."""

import re
import subprocess
from pathlib import Path

V101_REPORT = Path("docs/agentic_v101_delivery_report.md")


def test_v101_report_states_v100_correction() -> None:
    """v101 report must state the v100 CI correction (bbb216b run 46362325189 green, in place)."""
    assert V101_REPORT.exists(), "docs/agentic_v101_delivery_report.md must exist"
    text = V101_REPORT.read_text(encoding="utf-8")
    lower = text.lower()
    assert "bbb216b" in text and "46362325189" in text, (
        "v101 report must state bbb216b CI workflow run ID 46362325189"
    )
    assert "in place" in lower, "v101 report must state that v100 report was corrected in place"
    assert "all 3 jobs" in lower and "success" in lower, (
        "v101 report must state all 3 jobs succeeded on bbb216b"
    )


def test_v101_report_cites_report_commit() -> None:
    """v101 delivery report must cite its report commit with a real 40-char non-zero SHA-1 hash."""
    assert V101_REPORT.exists(), "docs/agentic_v101_delivery_report.md must exist"
    text = V101_REPORT.read_text(encoding="utf-8")
    assert "[pending" not in text.lower(), "v101 report must not contain pending commit placeholders"
    match = re.search(r"\*\*Report Commit\*\*:\s*`([0-9a-f]{40})`", text)
    assert match is not None, "v101 report must cite **Report Commit**: `<40-char-sha1>`"
    commit_hash = match.group(1)
    assert commit_hash != "0" * 40, "v101 report must not cite a 40-zero placeholder hash"
    obj_type = subprocess.check_output(
        ["git", "cat-file", "-t", commit_hash],
        text=True,
    ).strip()
    assert obj_type == "commit", f"Expected git object type 'commit' for {commit_hash}, got {obj_type}"


def test_v101_report_states_v84_findings() -> None:
    """v101 report must state Task 1 v84 investigation findings (latency, root cause, recommendation)."""
    assert V101_REPORT.exists(), "docs/agentic_v101_delivery_report.md must exist"
    text = V101_REPORT.read_text(encoding="utf-8")
    lower = text.lower()
    assert "test_v84_target_cases_rescue_kypho_and_cataract" in text, (
        "v101 report must name the v84 test"
    )
    assert "3128.0" in text or "66001.3" in text, (
        "v101 report must state the measured host Ollama latency / v84 timeout timing"
    )
    assert "no legitimate fix" in lower or "recommendation" in lower, (
        "v101 report must state the root cause and recommendation"
    )
