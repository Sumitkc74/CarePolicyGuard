import re
import subprocess
from pathlib import Path

REPORT_PATH = Path(__file__).resolve().parent.parent / "docs" / "agentic_v104_delivery_report.md"


def _read_report() -> str:
    assert REPORT_PATH.exists(), f"Missing delivery report: {REPORT_PATH}"
    return REPORT_PATH.read_text(encoding="utf-8")


def test_v104_report_states_enrichment() -> None:
    text = _read_report()
    assert "126" in text, "v104 report must state true draft count (126)"
    assert "119" in text and "7" in text, (
        "v104 report must reconcile 119-vs-126 (119 PASS_EQUIVALENCE merged + 7 NEEDS_HUMAN_JUDGMENT excluded)"
    )
    assert "FIRST_QUICK_APPROVAL" in text and "SECOND_PARTIAL_CONFIRMATION" in text and "THIRD_CAREFUL_REVIEW" in text, (
        "v104 report must state the review_priority groups and counts"
    )
    assert "1031" in text and "164" in text and "910" in text, (
        "v104 report must state UMLS API usage (terms checked, cache hits, live API calls)"
    )
    assert re.search(r"no entry.{0,30}status|no status or reviewer decision changed|0 entries", text, re.IGNORECASE), (
        "v104 report must state that no entry's status or reviewer decision changed"
    )


def test_v104_report_cites_report_commit() -> None:
    text = _read_report()
    assert "[pending" not in text.lower(), "v104 report must not contain [pending] placeholders"
    assert "0" * 40 not in text, "v104 report must not contain 40-zero placeholder hashes"
    m = re.search(r"Report commit\**:?\s*`([0-9a-f]{40})`", text)
    assert m is not None, "v104 report must cite its own 40-char Report commit hash"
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


def test_v104_report_states_suite_outcome() -> None:
    text = _read_report()
    assert re.search(r"pytest\s+tests/", text), "v104 report must record the Task 4 pytest suite run"
    assert re.search(r"\d+\s+passed", text, re.IGNORECASE), "v104 report must record passed count"
    assert "BENCH/v1" in text or "14 passed" in text, "v104 report must record BENCH/v1 outcome"
    assert re.search(r"FINAL CI|Check-runs", text, re.IGNORECASE) and re.search(r"\b\d{10,}\b", text), (
        "v104 report must record FINAL CI run IDs and conclusions"
    )
