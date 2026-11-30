"""v102 report-correction guard tests (Task 2)."""

import re
import subprocess
from pathlib import Path

V102_REPORT = Path("docs/agentic_v102_delivery_report.md")


def test_v102_report_states_docker_findings() -> None:
    """v102 report must state Task 1 Docker investigation findings, durations, and recommendation."""
    assert V102_REPORT.exists(), "docs/agentic_v102_delivery_report.md must exist"
    text = V102_REPORT.read_text(encoding="utf-8")
    lower = text.lower()
    for token in ("304.0s", "351.0s", "335.0s", "46365654492", "46365737245", "46367109276"):
        assert token in text, f"v102 report must state Docker investigation detail {token}"
    assert "no real defect" in lower and "recommendation" in lower, (
        "v102 report must state no real defect exists and give the recommendation"
    )


def test_v102_report_cites_report_commit() -> None:
    """v102 delivery report must cite its report commit with a real 40-char non-zero SHA-1 hash."""
    assert V102_REPORT.exists(), "docs/agentic_v102_delivery_report.md must exist"
    text = V102_REPORT.read_text(encoding="utf-8")
    assert "[pending" not in text.lower(), "v102 report must not contain pending commit placeholders"
    match = re.search(r"\*\*Report Commit\*\*:\s*`([0-9a-f]{40})`", text)
    assert match is not None, "v102 report must cite **Report Commit**: `<40-char-sha1>`"
    commit_hash = match.group(1)
    assert commit_hash != "0" * 40, "v102 report must not cite a 40-zero placeholder hash"
    obj_type = subprocess.check_output(
        ["git", "cat-file", "-t", commit_hash],
        text=True,
    ).strip()
    assert obj_type == "commit", f"Expected git object type 'commit' for {commit_hash}, got {obj_type}"


def test_v102_report_states_suite_outcome() -> None:
    """v102 report must state Task 4 suite pass/fail counts and FINAL CI run IDs/conclusions."""
    assert V102_REPORT.exists(), "docs/agentic_v102_delivery_report.md must exist"
    text = V102_REPORT.read_text(encoding="utf-8")
    lower = text.lower()
    assert "final ci" in lower, "v102 report must have a FINAL CI section"
    assert "verified in task 4" not in lower, (
        "v102 report must not defer suite/CI results with 'verified in Task 4'"
    )
    assert re.search(r"\d+\s+passed", lower) is not None, (
        "v102 report must state Task 4 suite passed count"
    )
    assert re.search(r"workflow run `\d{8,}`", text) is not None, (
        "v102 report must state CI workflow run IDs for v102 commits"
    )
