"""v97 report-correction guard tests (Task 3(a))."""

import re
import subprocess
from pathlib import Path

V97_REPORT = Path("docs/agentic_v97_delivery_report.md")


def test_v97_report_states_v96_correction() -> None:
    """v97 report must state the v96 correction (575/1, v84 test, CI run IDs, 56-58/84 range)."""
    assert V97_REPORT.exists(), "docs/agentic_v97_delivery_report.md must exist"
    text = V97_REPORT.read_text(encoding="utf-8")
    lower = text.lower()
    assert "575 passed" in lower and "1 failed" in lower, (
        "v97 report must state host suite result 575 passed / 1 failed"
    )
    assert "test_v84_target_cases_rescue_kypho_and_cataract" in text, (
        "v97 report must name the failing v84 test"
    )
    assert "46317030683" in text and "46317073111" in text, (
        "v97 report must state CI workflow run IDs 46317030683 and 46317073111"
    )
    assert "56–58/84" in text or "56-58/84" in text, (
        "v97 report must state the 56-58/84 settled range"
    )
    assert "57/84" in text and "in place" in lower, (
        "v97 report must state 57/84 as central value and that v96 report was corrected in place"
    )


def test_v97_report_cites_report_commit() -> None:
    """v97 delivery report must cite its report commit with a real 40-char non-zero SHA-1 hash."""
    assert V97_REPORT.exists(), "docs/agentic_v97_delivery_report.md must exist"
    text = V97_REPORT.read_text(encoding="utf-8")
    assert "[pending" not in text.lower(), "v97 report must not contain pending commit placeholders"
    match = re.search(r"\*\*Report Commit\*\*:\s*`([0-9a-f]{40})`", text)
    assert match is not None, "v97 report must cite **Report Commit**: `<40-char-sha1>`"
    commit_hash = match.group(1)
    assert commit_hash != "0" * 40, "v97 report must not cite a 40-zero placeholder hash"
    obj_type = subprocess.check_output(
        ["git", "cat-file", "-t", commit_hash],
        text=True,
    ).strip()
    assert obj_type == "commit", f"Expected git object type 'commit' for {commit_hash}, got {obj_type}"


def test_v97_report_states_umls_verdict() -> None:
    """v97 delivery report must state the UMLS verdict and telemetry keys."""
    assert V97_REPORT.exists(), "docs/agentic_v97_delivery_report.md must exist"
    text = V97_REPORT.read_text(encoding="utf-8")
    assert "BLOCKED" in text or "PROVEN" in text or "API works but resolved nothing" in text, (
        "v97 report must state the UMLS verdict"
    )
    for key in (
        "umls_lookups_attempted",
        "umls_api_calls",
        "umls_version",
    ):
        assert key in text, f"v97 report must state telemetry key {key}"
