"""v98 report-correction guard tests (Task 3(b))."""

import re
import subprocess
from pathlib import Path

V98_REPORT = Path("docs/agentic_v98_delivery_report.md")


def test_v98_report_states_v97_correction() -> None:
    """v98 report must state the v97 CI correction (all 3 commits/run IDs green, corrected in place)."""
    assert V98_REPORT.exists(), "docs/agentic_v98_delivery_report.md must exist"
    text = V98_REPORT.read_text(encoding="utf-8")
    lower = text.lower()
    for run_id in ("46326947700", "46326992541", "46327947038"):
        assert run_id in text, f"v98 report must state v97 CI workflow run ID {run_id}"
    assert "in place" in lower, "v98 report must state that v97 report was corrected in place"
    assert "success" in lower, "v98 report must state all 3 jobs succeeded on each v97 commit"


def test_v98_report_cites_report_commit() -> None:
    """v98 delivery report must cite its report commit with a real 40-char non-zero SHA-1 hash."""
    assert V98_REPORT.exists(), "docs/agentic_v98_delivery_report.md must exist"
    text = V98_REPORT.read_text(encoding="utf-8")
    assert "[pending" not in text.lower(), "v98 report must not contain pending commit placeholders"
    match = re.search(r"\*\*Report Commit\*\*:\s*`([0-9a-f]{40})`", text)
    assert match is not None, "v98 report must cite **Report Commit**: `<40-char-sha1>`"
    commit_hash = match.group(1)
    assert commit_hash != "0" * 40, "v98 report must not cite a 40-zero placeholder hash"
    obj_type = subprocess.check_output(
        ["git", "cat-file", "-t", commit_hash],
        text=True,
    ).strip()
    assert obj_type == "commit", f"Expected git object type 'commit' for {commit_hash}, got {obj_type}"


def test_v98_report_states_umls_verdict() -> None:
    """v98 delivery report must state the UMLS verdict and telemetry keys."""
    assert V98_REPORT.exists(), "docs/agentic_v98_delivery_report.md must exist"
    text = V98_REPORT.read_text(encoding="utf-8")
    assert "BLOCKED" in text or "PROVEN" in text or "API works but resolved nothing" in text, (
        "v98 report must state the UMLS verdict"
    )
    for key in (
        "umls_lookups_attempted",
        "umls_api_calls",
        "umls_version",
    ):
        assert key in text, f"v98 report must state telemetry key {key}"
