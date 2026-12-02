import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs/agentic_v113_delivery_report.md"


def _report():
    assert REPORT.is_file(), "Missing v113 delivery report"
    return REPORT.read_text(encoding="utf-8").replace("**", "")


def test_v113_report_states_suite_outcome():
    text = _report()
    for label in ("collected", "passed", "failed", "skipped", "errors"):
        assert re.search(rf"\b\d+ {label}\b", text)
    assert re.search(r"Wall time: \d+(?:\.\d+)? s", text)
    failures = text.split("### Failing and erroring tests", 1)[1].split("\n## ", 1)[0]
    for result, label in (("FAILED", "failed"), ("ERROR", "errors")):
        names = re.findall(rf"(?m)^- {result} (.*::\w+.*)", failures)
        expected = re.search(rf"\b(\d+) {label}\b", text)
        assert len(names) == len(set(names)) == int(expected[1])
    if not re.search(r"(?m)^- (FAILED|ERROR)", failures):
        assert "- None." in failures


def test_v113_report_cites_report_commit():
    text = _report()
    assert "[pending]" not in text.lower()
    match = re.search(r"(?m)^-?\s*Report commit:\s*`([0-9a-f]{40})`", text)
    assert match and match[1] != "0" * 40
    result = subprocess.run(["git", "cat-file", "-t", match[1]], cwd=ROOT, capture_output=True, text=True, check=False)
    assert result.returncode == 0 and result.stdout.strip() == "commit"


def test_v113_report_states_final_ci():
    section = _report().split("## Final CI", 1)[1]
    for label in ("Baseline", "Implementation", "Report"):
        matches = re.findall(rf"(?m)^- {label} .*? (No runs\.|Run \d+ .*?)$", section)
        assert matches
        assert all(m == "No runs." or re.search(r"\b(success|failure|cancelled|skipped|in_progress|queued)\b", m) for m in matches)
