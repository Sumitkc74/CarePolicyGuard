import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = "agentic_v112_pre_6732f50_three_mode_run.json"
URL = "/api/v1/benchmark/latest-report"


def test_latest_report_recomputes_four_arm_metrics():
    from app.services.latest_benchmark_report import load_latest_benchmark_report
    report = load_latest_benchmark_report()
    data = json.loads((ROOT / "app/data/benchmarks" / report.artifact_filename).read_text(encoding="utf-8"))
    for arm, key in zip(report.arms, ("deterministic_run", "declarative_run", "declarative_131_run", "agentic_run")):
        cases = data[key]["cases"]
        assert arm.concordant_decisions == sum(c["expected_decision"] == c["actual_decision"] for c in cases)
        assert arm.false_approvals == sum(c["expected_decision"] == "DENIED" and c["actual_decision"] == "APPROVED" for c in cases)
        assert arm.false_denials == sum(c["expected_decision"] == "APPROVED" and c["actual_decision"] == "DENIED" for c in cases)
        assert arm.deferrals == sum(c["actual_decision"] == "DEFERRED_TO_HUMAN" for c in cases)
    assert report.arms[-1].judge_calls == sum(c["judge_calls"] for c in data["agentic_run"]["cases"])


def test_latest_report_provenance_and_safe_payload():
    from app.services.latest_benchmark_report import load_latest_benchmark_report

    r = load_latest_benchmark_report()
    data = json.loads((ROOT / "app/data/benchmarks" / r.artifact_filename).read_text(encoding="utf-8"))
    meta = data["metadata"]
    assert r.measured_git_head_full == meta["git_head_full"]
    assert r.dataset_label == meta["dataset"]
    assert r.model == meta["model"]
    assert r.budget == meta["budget"]
    assert r.baselines_reused == meta["baselines_reused"]
    assert (r.umls_version, r.umls_api_calls) == (meta["umls_version"], meta["umls_api_calls"])
    assert r.retrieval_total_cases == len(r.cases)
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


def _fake_benchmark_runner(provenance):
    from app.schemas.contracts import BenchmarkConfigMetrics, BenchmarkResponse

    result = BenchmarkResponse(
        dataset_size=1,
        total_evaluations=4,
        abstention_threshold=0.85,
        configs=[
            BenchmarkConfigMetrics(
                config_name=f"Config {letter}",
                label=f"Config {letter}",
                description="test double",
                accuracy=0.8,
                evidence_faithfulness=1.0 if letter == "D" else 0.6,
                expected_calibration_error=0.05,
                abstention_rate=0.1,
                latency_ms=1.0,
                clinical_safety_score=0.9,
                metric_provenance=provenance,
            )
            for letter in "ABCD"
        ],
        comparative_analysis="test double",
    )

    class FakeBenchmarkRunner:
        def run_benchmark(self):
            return result

    return FakeBenchmarkRunner


def test_legacy_benchmark_endpoint_requires_admin_or_auditor(role_client, monkeypatch):
    # Mock the runner: measured results return 200, simulated results fail
    # NOT_MEASURED. Neither depends on a local Ollama model being available.
    monkeypatch.setattr(
        "app.api.routes.BenchmarkRunner",
        _fake_benchmark_runner("Measured span grounding: 1/1 spans verified."),
    )
    monkeypatch.setattr("app.api.routes.save_legacy_run", lambda payload: None)
    client, role = role_client
    url = "/api/v1/benchmark/run"
    role("Clinician")
    assert client.post(url).status_code == 403
    from app.api.deps import get_current_user
    from main import app
    app.dependency_overrides.pop(get_current_user)
    assert client.post(url).status_code == 401
    for allowed in ("Admin", "Auditor"):
        role(allowed)
        response = client.post(url)
        assert response.status_code == 200
        assert len(response.json()["configs"]) == 4
        assert all(c["metric_provenance"] for c in response.json()["configs"])

    monkeypatch.setattr(
        "app.api.routes.BenchmarkRunner",
        _fake_benchmark_runner("Simulated fallback: local model unavailable."),
    )
    role("Admin")
    response = client.post(url)
    assert response.status_code == 503
    assert "NOT_MEASURED" in response.json()["detail"]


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
    assert "Legacy 10-case diagnostic" in html and 'id="bench-panel-legacy"' in html
    assert 'id="legacy-benchmark-results" hidden' in html
    assert "No diagnostic results yet." in html
    for letter in "abcd":
        assert f"Config {letter.upper()}" in html
        for kind in ("abst", "faith-bar"):
            assert f'id="b{letter}-{kind}"' in html
    assert 'metric + "-bar"' in js and "abstention_rate" in js and "metric_provenance" in js
    assert "measured directly from verified EHR character-offset" in html
    for legacy_const in ("0.680", "0.875", "1.000/0.950"):
        assert legacy_const not in html
