"""
Task 1 Tests: Measurable explainability fields, aggregate recomputation,
decision invariance, and frozen hash preservation.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from app.core.explainability import (
    DEFERRAL_REASON_ENUM,
    build_case_explainability,
    compute_run_aggregates,
)
from app.schemas.contracts import AdjudicationDecision, DeterminationStatus

ROOT = Path(__file__).resolve().parents[1]


def _mock_res(
    decision: AdjudicationDecision,
    statuses: list[tuple[str, DeterminationStatus, bool]],
    raw_conf: float,
    tau: float = 0.858,
    abstention_reason: str | None = None,
    cal_conf: float | None = None,
):
    assessments = [
        SimpleNamespace(criterion_code=c, status=st, is_exclusion=excl, criterion_title=c, clinical_rationale=c)
        for c, st, excl in statuses
    ]
    return SimpleNamespace(
        adjudication_decision=decision,
        criterion_assessments=assessments,
        abstention_threshold=tau,
        sufficiency_score=raw_conf,
        raw_aggregate_confidence=raw_conf,
        calibrated_aggregate_confidence=cal_conf,
        calibrated_confidence_explanation="No empirical calibration model fitted on held-out validation data",
        abstention_reason=abstention_reason,
        agentic_audit_trail={"judge_calls_used": 2},
        execution_time_ms=1250.0,
    )


def test_explainability_decided_and_deferred_reasons():
    app_res = _mock_res(
        AdjudicationDecision.APPROVED,
        [("C1", DeterminationStatus.MET, False), ("C2", DeterminationStatus.NOT_MET, True)],
        0.92,
    )
    e_app = build_case_explainability(app_res)
    assert e_app["decision"] == "APPROVED"
    assert e_app["deferral_reason"] is None
    assert sum(e_app["criteria_counts"].values()) == 2
    assert e_app["unproven_mandatory"] == []
    assert e_app["tau_passed"] is True
    assert isinstance(e_app["calibrated_confidence"], str) and e_app["calibrated_confidence"].startswith("not_calibrated:")

    ins_res = _mock_res(
        AdjudicationDecision.DEFERRED_TO_HUMAN,
        [("C1", DeterminationStatus.MET, False), ("C2", DeterminationStatus.INSUFFICIENT_EVIDENCE, False)],
        0.65,
        abstention_reason="Insufficient evidence for mandatory criteria",
    )
    e_ins = build_case_explainability(ins_res)
    assert e_ins["deferral_reason"] == "insufficient_evidence"
    assert e_ins["unproven_mandatory"] == ["C2"]
    assert len(e_ins["missing_items"]) == 1

    tau_res = _mock_res(
        AdjudicationDecision.DEFERRED_TO_HUMAN,
        [("C1", DeterminationStatus.MET, False)],
        0.82,
        abstention_reason="Calibrated confidence (0.82) falls below safety threshold tau (0.858)",
    )
    e_tau = build_case_explainability(tau_res)
    assert e_tau["deferral_reason"] == "tau_gate"
    assert e_tau["tau_passed"] is False


def test_compute_run_aggregates_and_frozen_hashes():
    rows = [
        {"expected_decision": "APPROVED", "actual_decision": "APPROVED", "deferral_reason": None, "wall_seconds": 1.0, "llm_calls": 1},
        {"expected_decision": "DENIED", "actual_decision": "APPROVED", "deferral_reason": None, "wall_seconds": 2.0, "llm_calls": 2},
        {"expected_decision": "DEFERRED_TO_HUMAN", "actual_decision": "DEFERRED_TO_HUMAN", "deferral_reason": "insufficient_evidence", "wall_seconds": 3.0, "llm_calls": 3},
    ]
    agg = compute_run_aggregates(rows)
    assert agg["total"] == 3
    assert agg["decided"] == 2
    assert agg["concordance"] == "2/3"
    assert agg["coverage"] == "2/3"
    assert agg["selective_accuracy"] == "1/2"
    assert agg["false_approvals"] == "1/1"
    assert agg["deferral_reasons"] == {"insufficient_evidence": 1}

    inp_sha = hashlib.sha256((ROOT / "app/data/benchmarks/external_prior_auth_bench_frozen_input.json").read_bytes()).hexdigest()
    gold_sha = hashlib.sha256((ROOT / "app/data/benchmarks/external_prior_auth_bench_gold.json").read_bytes()).hexdigest()
    manifest = json.loads((ROOT / "app/data/benchmarks/external_prior_auth_bench_manifest.json").read_text(encoding="utf-8"))
    assert inp_sha == manifest["input_sha256"]
    assert gold_sha == manifest["gold_sha256"]


def test_llm_calls_recorded_and_deferral_reason_enum_untruncated():
    # Mocked LLM calls (proposer + judge + critic) record exact count
    llm_res = _mock_res(
        AdjudicationDecision.APPROVED,
        [("C1", DeterminationStatus.MET, False)],
        0.92,
    )
    llm_res.agentic_audit_trail = {"proposer_calls_used": 1, "judge_calls_used": 2, "critic_calls_used": 1}
    e_llm = build_case_explainability(llm_res)
    assert e_llm["llm_calls"] == 4

    # Deterministic mode with no LLM trail records 0
    det_res = _mock_res(AdjudicationDecision.APPROVED, [("C1", DeterminationStatus.MET, False)], 0.92)
    det_res.execution_mode = "deterministic"
    det_res.agentic_audit_trail = None
    assert build_case_explainability(det_res)["llm_calls"] == 0

    # Agentic mode without call telemetry records 'not_measured', never 0
    unm_res = _mock_res(AdjudicationDecision.APPROVED, [("C1", DeterminationStatus.MET, False)], 0.92)
    unm_res.execution_mode = "agentic"
    unm_res.agentic_audit_trail = {}
    assert build_case_explainability(unm_res)["llm_calls"] == "not_measured"

    # Critic disagreement uses enum and preserves full untruncated detail
    long_msg = "Critic modality violation: " + ("x" * 200)
    crit_res = _mock_res(
        AdjudicationDecision.DEFERRED_TO_HUMAN,
        [("C1", DeterminationStatus.MET, False)],
        0.70,
        abstention_reason=long_msg,
    )
    e_crit = build_case_explainability(crit_res)
    assert e_crit["deferral_reason"] in DEFERRAL_REASON_ENUM
    assert e_crit["deferral_reason"] == "critic_disagreement"
    assert e_crit["deferral_detail"] == long_msg
