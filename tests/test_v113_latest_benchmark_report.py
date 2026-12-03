import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = "agentic_v112_pre_6732f50_three_mode_run.json"
URL = "/api/v1/benchmark/latest-report"


def test_latest_report_recomputes_four_arm_metrics():
    from app.services.latest_benchmark_report import load_latest_benchmark_report

    arms = load_latest_benchmark_report().arms
    assert [(a.concordant_decisions, a.false_approvals, a.false_denials, a.deferrals,
             a.elapsed_seconds, a.cases_over_60s) for a in arms] == [
        (37, 0, 2, 45, 6.25, 0), (39, 0, 0, 45, 1689.40, 0),
        (48, 0, 0, 36, 615.38, 0), (56, 0, 0, 28, 2466.53, 31),
    ]
    assert arms[-1].judge_calls == 107


def test_latest_report_provenance_and_safe_payload():
    from app.services.latest_benchmark_report import load_latest_benchmark_report

    r = load_latest_benchmark_report()
    assert r.artifact_filename == ARTIFACT
    assert r.measured_git_head_full == "6732f50eda6d190e91ab265c8a9ebc8eeb6e61f8"
    assert r.dataset_label.startswith("84 dev vignettes")
    assert r.model == "qwen2.5:3b (local Ollama)"
    assert r.budget == "8 calls / 60s per case (agentic mode)"
    assert not r.baselines_reused
    assert (r.umls_version, r.umls_api_calls, r.umls_confirmed_by_cui, r.umls_resolved_by_judge) == ("2024AB", 867, 1, 1)
    assert (r.retrieval_top1_count, r.retrieval_top3_count, r.retrieval_total_cases) == (68, 82, 84)
    assert not any(s in r.model_dump_json() for s in ("database_path", "message_board_transcript", "criterion_assessments", ":\\\\"))


def test_latest_report_cases_align_all_four_arms():
    from app.services.latest_benchmark_report import load_latest_benchmark_report

    cases = load_latest_benchmark_report().cases
    assert len(cases) == len({c.vignette_id for c in cases}) == 84
    for case in cases:
        assert all(d in {"APPROVED", "DENIED", "DEFERRED_TO_HUMAN"} for d in (
            case.expected_decision, case.deterministic_decision, case.declarative_committed_decision,
            case.declarative_merged_decision, case.agentic_decision))


def test_latest_report_mismatch_fails_closed(tmp_path):
    from app.services.latest_benchmark_report import (
        LatestBenchmarkReportError,
        load_latest_benchmark_report,
    )

    data = json.loads((ROOT / "app/data/benchmarks" / ARTIFACT).read_text(encoding="utf-8"))
    data["agentic_run"]["concordant_decisions"] += 1
    p = tmp_path / "mismatch.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(LatestBenchmarkReportError):
        load_latest_benchmark_report(p)


@pytest.fixture
def role_client():
    from types import SimpleNamespace

    from fastapi.testclient import TestClient

    from app.api.deps import get_current_user
    from main import app

    client = TestClient(app)
    def role(name):
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(role=name)
    try:
        yield client, role
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_latest_report_endpoint_role_access(role_client):
    client, role = role_client
    assert client.get(URL).status_code == 401
    role("Clinician")
    assert client.get(URL).status_code == 403
    for allowed in ("Admin", "Auditor"):
        role(allowed)
        response = client.get(URL)
        assert response.status_code == 200
        assert len(response.json()["cases"]) == 84


def test_legacy_benchmark_endpoint_requires_admin_or_auditor(role_client, monkeypatch):
    from app.agents.empirical_harness import EmpiricalResearchHarness

    monkeypatch.setattr(EmpiricalResearchHarness, "_resolve_llm_endpoint", lambda *args: None, raising=False)
    client, role = role_client
    url = "/api/v1/benchmark/run"
    role("Clinician")
    assert client.post(url).status_code == 403
    from app.api.deps import get_current_user
    from main import app
    app.dependency_overrides.pop(get_current_user)
    assert client.post(url).status_code == 401
    role("Admin")
    response = client.post(url)
    assert response.status_code == 200
    assert len(response.json()["configs"]) == 4
    assert all(c["metric_provenance"] for c in response.json()["configs"])


def test_admin_benchmark_primary_report_is_latest_84_case():
    html = (ROOT / "app/static/index.html").read_text(encoding="utf-8")
    js = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    ids = ("status", "provenance", "cards", "analysis", "filter", "cases-body")
    assert all(f'id="latest-benchmark-{name}"' in html for name in ids)
    assert html.index('id="latest-benchmark-status"') < html.index('id="run-bench-btn"')
    assert 'id="refresh-latest-benchmark-btn"' in html
    assert 'loadLatestBenchmarkReport();' in js.split('function switchMainTab', 1)[1][:5000]
    loader = js.split('async function loadLatestBenchmarkReport', 1)[1].split('\nfunction ', 1)[0]
    assert URL in loader and "Authorization" in loader
    assert "66.7%" not in html and "completely eliminating" not in html


def test_legacy_benchmark_retained_as_labelled_diagnostic():
    html = (ROOT / "app/static/index.html").read_text(encoding="utf-8")
    js = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    assert "Legacy 10-case diagnostic" in html and "not the latest benchmark" in html
    assert 'id="benchmark-narrative">Not run</div>' in html
    for letter in "abcd":
        assert f"Config {letter.upper()}" in html
        for kind in ("abst", "faith-bar"):
            assert f'id="b{letter}-{kind}"' in html
    assert 'metric + "-bar"' in js and "abstention_rate" in js and "metric_provenance" in js
    assert "measured directly from verified EHR character-offset" in html
    for legacy_const in ("0.680", "0.875", "1.000/0.950"):
        assert legacy_const not in html
