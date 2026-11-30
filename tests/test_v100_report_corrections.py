"""v100 report-correction guard tests (Task 2)."""

import re
import subprocess
from pathlib import Path

V100_REPORT = Path("docs/agentic_v100_delivery_report.md")


def test_v100_report_states_v87_fix() -> None:
    """v100 report must state the v87 test-only fix, mechanism, and 3/3 key-configured pass."""
    assert V100_REPORT.exists(), "docs/agentic_v100_delivery_report.md must exist"
    text = V100_REPORT.read_text(encoding="utf-8")
    lower = text.lower()
    for test_name in (
        "test_v87_judge_still_rejects_advocacy_in_gold_denied_case",
        "test_v89_invariance_and_safety_checks_pass",
        "test_v90_prior_tests_and_invariants_pass",
    ):
        assert test_name in text, f"v100 report must name {test_name}"
    assert "physical therapy" in lower and "cui" in lower, (
        "v100 report must explain the pre-judge UMLS CUI lookup mechanism for 'physical therapy'"
    )
    assert "test-only" in lower and "unchanged" in lower, (
        "v100 report must state the fix is test-only with assertion unchanged"
    )
    assert "3 passed" in lower, "v100 report must state all three tests pass with key configured"


def test_v100_report_cites_report_commit() -> None:
    """v100 delivery report must cite its report commit with a real 40-char non-zero SHA-1 hash."""
    assert V100_REPORT.exists(), "docs/agentic_v100_delivery_report.md must exist"
    text = V100_REPORT.read_text(encoding="utf-8")
    assert "[pending" not in text.lower(), "v100 report must not contain pending commit placeholders"
    match = re.search(r"\*\*Report Commit\*\*:\s*`([0-9a-f]{40})`", text)
    assert match is not None, "v100 report must cite **Report Commit**: `<40-char-sha1>`"
    commit_hash = match.group(1)
    assert commit_hash != "0" * 40, "v100 report must not cite a 40-zero placeholder hash"
    obj_type = subprocess.check_output(
        ["git", "cat-file", "-t", commit_hash],
        text=True,
    ).strip()
    assert obj_type == "commit", f"Expected git object type 'commit' for {commit_hash}, got {obj_type}"


def test_v100_report_states_suite_outcome() -> None:
    """v100 report must state Task 4 suite pass/fail counts and FINAL CI run IDs/conclusions."""
    assert V100_REPORT.exists(), "docs/agentic_v100_delivery_report.md must exist"
    text = V100_REPORT.read_text(encoding="utf-8")
    lower = text.lower()
    assert "final ci" in lower, "v100 report must have a FINAL CI section"
    assert "verified in task 4" not in lower, (
        "v100 report must not defer suite/CI results with 'verified in Task 4'"
    )
    assert re.search(r"\d+\s+passed", lower) is not None, (
        "v100 report must state Task 4 suite passed count"
    )
    assert re.search(r"workflow run `\d{8,}`", text) is not None, (
        "v100 report must state CI workflow run IDs for v100 commits"
    )
