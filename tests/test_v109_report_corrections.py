import re
import subprocess
from pathlib import Path

REPORT_PATH = Path(__file__).resolve().parent.parent / "docs" / "agentic_v109_delivery_report.md"


def _read_report() -> str:
    assert REPORT_PATH.exists(), f"Missing delivery report: {REPORT_PATH}"
    return REPORT_PATH.read_text(encoding="utf-8")


def test_v109_report_states_walkthrough() -> None:
    text = _read_report()
    for term in [
        "BLOCKED",
        "chrome_devtools",
        "read_file",
        "no bugs found",
        "test_v109_walkthrough.py",
        "DEFERRED_TO_HUMAN",
        "APPROVED",
    ]:
        assert term in text, f"v109 report missing required walkthrough/status detail: {term}"
    assert "NOT verified" in text or "not verified" in text.lower(), (
        "v109 report must state plainly that Step 4 live browser walkthrough is NOT verified"
    )


def test_v109_report_cites_report_commit() -> None:
    text = _read_report()
    assert "[pending" not in text.lower(), "v109 report must not contain [pending] placeholders"
    assert "0" * 40 not in text, "v109 report must not contain 40-zero placeholder hashes"
    m = re.search(r"Report commit\**:?\s*`([0-9a-f]{40})`", text)
    assert m is not None, "v109 report must cite its own 40-char Report commit hash"
    commit_hash = m.group(1)
    res = subprocess.run(
        ["git", "cat-file", "-t", commit_hash],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0 and res.stdout.strip() == "commit", (
        f"Report commit {commit_hash} is not a real git commit: {res.stderr}"
    )


def test_v109_report_states_suite_outcome() -> None:
    text = _read_report()
    assert re.search(r"pytest\s+tests/", text), "v109 report must record the Task 11 pytest suite run"
    assert re.search(r"\d+\s+passed", text, re.IGNORECASE), "v109 report must record passed count"
    assert "BENCH/v1" in text or "14 passed" in text, "v109 report must record BENCH/v1 outcome"
    assert re.search(r"FINAL CI|Check-runs", text, re.IGNORECASE) and re.search(r"\b\d{10,}\b", text), (
        "v109 report must record FINAL CI run IDs and conclusions"
    )
