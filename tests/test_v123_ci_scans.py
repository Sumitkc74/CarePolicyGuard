from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/ci.yml"


def _load_workflow() -> dict:
    assert WORKFLOW.is_file(), "Missing .github/workflows/ci.yml"
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def test_ci_workflow_has_pinned_dependency_audit_and_secret_scan():
    data = _load_workflow()
    assert data.get("permissions") == {"contents": "read"}

    jobs = data["jobs"]
    assert "dependency-audit" in jobs
    dep_job = jobs["dependency-audit"]
    assert dep_job.get("permissions") == {"contents": "read"}
    dep_run = "\n".join(s.get("run", "") for s in dep_job["steps"])
    assert "pip-audit==2.10.1" in dep_run
    assert "pip-audit -r requirements.txt" in dep_run

    assert "secret-scan" in jobs
    sec_job = jobs["secret-scan"]
    assert sec_job.get("permissions") == {"contents": "read"}
    checkout_steps = [s for s in sec_job["steps"] if str(s.get("uses", "")).startswith("actions/checkout@")]
    assert checkout_steps and checkout_steps[0].get("with", {}).get("fetch-depth") == 0
    sec_run = "\n".join(s.get("run", "") for s in sec_job["steps"])
    assert "v8.30.1" in sec_run
    assert "gitleaks dir ." in sec_run and "--redact" in sec_run
    assert "gitleaks git ." in sec_run


def test_ci_workflow_triggers_on_push_and_pr():
    data = _load_workflow()
    triggers = data.get(True) or data.get("on")
    assert "main" in triggers["push"]["branches"]
    assert "main" in triggers["pull_request"]["branches"]
