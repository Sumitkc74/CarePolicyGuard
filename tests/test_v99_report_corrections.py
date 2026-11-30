"""v99 report-correction guard tests (Task 2)."""

import re
import subprocess
from pathlib import Path

V99_REPORT = Path("docs/agentic_v99_delivery_report.md")


def test_v99_report_states_v98_correction() -> None:
    """v99 report must state the v98 correction (ea59e02/eff1257 CI, 24778eb vs 01d439f, in place)."""
    assert V99_REPORT.exists(), "docs/agentic_v99_delivery_report.md must exist"
    text = V99_REPORT.read_text(encoding="utf-8")
    lower = text.lower()
    assert "46339978829" in text and "46340173428" in text, (
        "v99 report must state CI workflow run IDs 46339978829 (ea59e02) and 46340173428 (eff1257)"
    )
    assert "24778eb" in text and "01d439fa0af9180d46f0114a23ca9d949b5d5f06" in text, (
        "v99 report must state that measurement ran at 24778eb and cite full 01d439f hash"
    )
    assert "byte-identical" in lower or "identical" in lower, (
        "v99 report must state the code-identity mitigation between 01d439f and 24778eb"
    )
    assert "in place" in lower, "v99 report must state that v98 report was corrected in place"


def test_v99_report_cites_report_commit() -> None:
    """v99 delivery report must cite its report commit with a real 40-char non-zero SHA-1 hash."""
    assert V99_REPORT.exists(), "docs/agentic_v99_delivery_report.md must exist"
    text = V99_REPORT.read_text(encoding="utf-8")
    assert "[pending" not in text.lower(), "v99 report must not contain pending commit placeholders"
    match = re.search(r"\*\*Report Commit\*\*:\s*`([0-9a-f]{40})`", text)
    assert match is not None, "v99 report must cite **Report Commit**: `<40-char-sha1>`"
    commit_hash = match.group(1)
    assert commit_hash != "0" * 40, "v99 report must not cite a 40-zero placeholder hash"
    obj_type = subprocess.check_output(
        ["git", "cat-file", "-t", commit_hash],
        text=True,
    ).strip()
    assert obj_type == "commit", f"Expected git object type 'commit' for {commit_hash}, got {obj_type}"


def test_v99_report_states_v98_final_ci() -> None:
    """v99 delivery report must state FINAL CI run IDs and conclusions for every v99 commit."""
    assert V99_REPORT.exists(), "docs/agentic_v99_delivery_report.md must exist"
    text = V99_REPORT.read_text(encoding="utf-8")
    lower = text.lower()
    assert "final ci" in lower, "v99 report must have a FINAL CI section"
    assert "verified in task 4" not in lower, (
        "v99 report must not defer CI results with 'verified in Task 4'"
    )
    assert re.search(r"workflow run `\d{8,}`", text) is not None, (
        "v99 report must state CI workflow run IDs for v99 commits"
    )
    assert "success" in lower and ("failure" in lower or "all 3 jobs" in lower), (
        "v99 report must state CI job conclusions"
    )
