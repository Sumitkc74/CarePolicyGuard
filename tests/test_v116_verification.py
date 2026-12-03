import re
from pathlib import Path
from types import SimpleNamespace

from app.agents.benchmark_engine import BenchmarkRunner
from app.agents.empirical_harness import EmpiricalResearchHarness
from app.services.latest_benchmark_report import load_latest_benchmark_report

ROOT = Path(__file__).resolve().parents[1]


def test_latest_benchmark_kpis_and_filter_counts_recompute():
    report = load_latest_benchmark_report()
    by_key = {arm.key: arm for arm in report.arms}
    det, ag = by_key["deterministic"], by_key["agentic"]

    assert (ag.concordant_decisions, ag.total_cases, ag.concordance_pct) == (56, 84, 66.67)
    assert (det.concordant_decisions, det.total_cases, det.concordance_pct) == (37, 84, 44.05)
    assert round(ag.concordance_pct - det.concordance_pct, 2) == 22.62
    assert ag.false_approvals == 0
    assert (ag.false_denials, det.false_denials, det.false_denials - ag.false_denials) == (0, 2, 2)
    assert (ag.deferrals, det.deferrals) == (28, 45)
    assert round((det.deferrals - ag.deferrals) / det.deferrals * 100, 1) == 37.8

    decisions = lambda c: [
        c.deterministic_decision,
        c.declarative_committed_decision,
        c.declarative_merged_decision,
        c.agentic_decision,
    ]
    assert sum(any(d != c.expected_decision for d in decisions(c)) for c in report.cases) == 50
    assert sum("DEFERRED_TO_HUMAN" in decisions(c) for c in report.cases) == 48
    assert sum(c.expected_decision == "APPROVED" and "DENIED" in decisions(c) for c in report.cases) == 2


def test_legacy_span_faithfulness_ratios_and_empty_spans():
    assert EmpiricalResearchHarness._span_faithfulness_counts([], "sample text") == (0, 0)
    fake = [SimpleNamespace(verified_spans=[
        SimpleNamespace(start_char=0, end_char=6, source_text="sample"),
        SimpleNamespace(start_char=0, end_char=6, source_text="mismatch"),
        SimpleNamespace(start_char=0, end_char=99, source_text="oob"),
    ])]
    assert EmpiricalResearchHarness._span_faithfulness_counts(fake, "sample text") == (1, 3)

    response = BenchmarkRunner().run_benchmark()
    by_name = {cfg.config_name: cfg for cfg in response.configs}
    assert by_name["Config B"].evidence_faithfulness == 0.735
    assert "25/34" in by_name["Config B"].metric_provenance
    assert by_name["Config C"].evidence_faithfulness == 1.0
    assert "37/37" in by_name["Config C"].metric_provenance
    assert by_name["Config D"].evidence_faithfulness == 1.0
    assert "39/39" in by_name["Config D"].metric_provenance


def test_frontend_no_stray_async_and_legacy_collapsed_by_default():
    js = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    html = (ROOT / "app/static/index.html").read_text(encoding="utf-8")
    assert not re.search(r"(?m)^\s*async\s*//", js)
    match = re.search(r'<details\b[^>]*id="legacy-benchmark-disclosure"[^>]*>', html)
    assert match is not None
    assert "open" not in match.group(0).split()
    assert "ensureLegacyBenchmarkLoaded()" in match.group(0)
