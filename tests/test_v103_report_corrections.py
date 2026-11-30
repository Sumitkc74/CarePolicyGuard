"""v103 report-correction guard tests (Task 2)."""

import re
import subprocess
from pathlib import Path

V103_REPORT = Path("docs/agentic_v103_delivery_report.md")


def test_v103_report_states_caching_change() -> None:
    """v103 report must state the Task 1 caching change, cold-build caveat, and CI verification."""
    assert V103_REPORT.exists(), "docs/agentic_v103_delivery_report.md must exist"
    text = V103_REPORT.read_text(encoding="utf-8")
    lower = text.lower()
    for token in (
        "cache-from: type=gha",
        "cache-to: type=gha,mode=max",
        ".github/workflows/ci.yml",
        "cold build",
    ):
        assert token in lower or token in text, f"v103 report must state {token}"
    assert "cache" in lower and ("size" in lower or "mb" in lower or "gb" in lower or "no cache" in lower), (
        "v103 report must state the Actions cache entry/size or that no cache entry appeared"
    )


def test_v103_report_cites_report_commit() -> None:
    """v103 delivery report must cite its report commit with a real 40-char non-zero SHA-1 hash."""
    assert V103_REPORT.exists(), "docs/agentic_v103_delivery_report.md must exist"
    text = V103_REPORT.read_text(encoding="utf-8")
    assert "[pending" not in text.lower(), "v103 report must not contain pending commit placeholders"
    match = re.search(r"\*\*Report Commit\*\*:\s*`([0-9a-f]{40})`", text)
    assert match is not None, "v103 report must cite **Report Commit**: `<40-char-sha1>`"
    commit_hash = match.group(1)
    assert commit_hash != "0" * 40, "v103 report must not cite a 40-zero placeholder hash"
    obj_type = subprocess.check_output(
        ["git", "cat-file", "-t", commit_hash],
        text=True,
    ).strip()
    assert obj_type == "commit", f"Expected git object type 'commit' for {commit_hash}, got {obj_type}"


def test_v103_report_states_suite_outcome() -> None:
    """v103 report must state Task 4 suite pass/fail counts and FINAL CI run IDs/conclusions."""
    assert V103_REPORT.exists(), "docs/agentic_v103_delivery_report.md must exist"
    text = V103_REPORT.read_text(encoding="utf-8")
    lower = text.lower()
    assert "final ci" in lower, "v103 report must have a FINAL CI section"
    assert "verified in task 4" not in lower, (
        "v103 report must not defer suite/CI results with 'verified in Task 4'"
    )
    assert re.search(r"\d+\s+passed", lower) is not None, (
        "v103 report must state Task 4 suite passed count"
    )
    assert re.search(r"workflow run `\d{8,}`", text) is not None, (
        "v103 report must state CI workflow run IDs for v103 commits"
    )
