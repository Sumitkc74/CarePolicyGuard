import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs/agentic_v114_delivery_report.md"


def report():
    assert REPORT.is_file(), "Missing v114 delivery report"
    return REPORT.read_text(encoding="utf-8").replace("**", "")


def test_v114_report_states_reconciliation():
    text = report()
    for criterion in (
        "CRIT-MRIB-02", "CRIT-MRIL-02", "CRIT-TAVR-01", "CRIT-TAVR-02",
        "CRIT-TAVR-EXCL-01", "CRIT-TAVR-EXCL-02", "CRIT-CCTA-01-TECH",
    ):
        assert criterion in text
    for label in ("Source passage", "Encoded rule", "Outcome", "Reviewer shortlist", "No rule diffs"):
        assert label in text


def test_v114_report_cites_report_commit():
    text = report()
    match = re.search(r"(?m)^-?\s*Report commit:\s*`([0-9a-f]{40})`", text)
    assert match and match[1] != "0" * 40 and "[pending]" not in text.lower()
    result = subprocess.run(
        ["git", "cat-file", "-t", match[1]], cwd=ROOT, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0 and result.stdout.strip() == "commit"


def test_v114_report_states_suite_outcome():
    text = report()
    for label in ("collected", "passed", "failed", "skipped", "errors"):
        assert re.search(rf"\b\d+ {label}\b", text)
    assert re.search(r"Wall time: \d+(?:\.\d+)? s", text)
    failures = text.split("### Failing and erroring tests", 1)[1].split("\n## ", 1)[0]
    for result, label in (("FAILED", "failed"), ("ERROR", "errors")):
        names = re.findall(rf"(?m)^- {result} (.*::\w+.*)", failures)
        assert len(names) == len(set(names)) == int(re.search(rf"\b(\d+) {label}\b", text)[1])
    ci = text.split("## Final CI", 1)[1]
    for label in ("Baseline", "Implementation", "Report"):
        assert re.search(
            rf"(?m)^- {label} .*? (No runs\.|Run \d+ .*?\b(?:success|failure|cancelled|skipped)\b.*)$",
            ci,
        )
