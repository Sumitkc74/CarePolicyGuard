"""
Measurable explainability helpers for CarePolicyGuard (Task 1).

Computes per-case explainability fields and run-level aggregates strictly
from pipeline outputs without altering any decision, threshold, or prompt.
"""

from __future__ import annotations

import math
from typing import Any

DEFERRAL_REASON_ENUM: tuple[str, ...] = (
    "insufficient_evidence",
    "tau_gate",
    "budget_exhausted",
    "retrieval",
    "critic_disagreement",
    "other",
)


def _classify_deferral_reason(
    decision: str,
    abstention_reason: str | None,
    unproven_mandatory: list[str],
    tau_passed: bool,
) -> tuple[str | None, str | None]:
    if decision in ("APPROVED", "DENIED"):
        return None, None
    detail = abstention_reason.strip() if abstention_reason else None
    reason_l = (abstention_reason or "").lower()
    if "operational budget" in reason_l or "budget exhausted" in reason_l or "execution bounds" in reason_l:
        return "budget_exhausted", detail
    if "no governing policy" in reason_l or "retrieval" in reason_l:
        return "retrieval", detail
    if "critic" in reason_l or "disagreement" in reason_l or "modality violation" in reason_l:
        return "critic_disagreement", detail
    if unproven_mandatory or "insufficient evidence" in reason_l or "mandatory" in reason_l:
        return "insufficient_evidence", detail
    if not tau_passed or "below safety threshold" in reason_l or "falls below" in reason_l or "tau" in reason_l:
        return "tau_gate", detail
    return "other", detail


def _extract_llm_calls(res: Any) -> int | str:
    trail = getattr(res, "agentic_audit_trail", None)
    prop_meta = getattr(res, "llm_proposal_metadata", None)
    mode = getattr(res, "execution_mode", None)
    if isinstance(trail, dict) and any(
        k in trail for k in ("total_llm_calls", "judge_calls_used", "proposer_calls_used", "critic_calls_used")
    ):
        if "total_llm_calls" in trail and trail["total_llm_calls"] is not None:
            return int(trail["total_llm_calls"])
        return (
            int(trail.get("proposer_calls_used", 0) or 0)
            + int(trail.get("judge_calls_used", 0) or 0)
            + int(trail.get("critic_calls_used", 0) or 0)
        )
    if isinstance(prop_meta, dict) and any(k in prop_meta for k in ("llm_calls", "calls_used")):
        val = prop_meta.get("llm_calls", prop_meta.get("calls_used"))
        if val is not None:
            return int(val)
    if mode == "deterministic":
        return 0
    return "not_measured"


def build_case_explainability(res: Any) -> dict[str, Any]:
    """Builds the Task 1 measurable explainability dict from a FinalAdjudication."""
    decision = res.adjudication_decision.value if hasattr(res.adjudication_decision, "value") else str(res.adjudication_decision)
    assessments = list(getattr(res, "criterion_assessments", []) or [])

    counts = {"MET": 0, "NOT_MET": 0, "INSUFFICIENT_EVIDENCE": 0}
    unproven_mandatory: list[str] = []
    missing_items: list[str] = []
    met_mandatory = 0
    total_mandatory = 0

    for ca in assessments:
        st = ca.status.value if hasattr(ca.status, "value") else str(ca.status)
        if st in counts:
            counts[st] += 1
        else:
            counts["INSUFFICIENT_EVIDENCE"] += 1
        if not getattr(ca, "is_exclusion", False):
            total_mandatory += 1
            if st == "MET":
                met_mandatory += 1
            else:
                code = getattr(ca, "criterion_code", "UNKNOWN")
                unproven_mandatory.append(code)
                title = getattr(ca, "criterion_title", "") or getattr(ca, "clinical_rationale", "") or code
                missing_items.append(f"{code}: Provide clinical documentation confirming {title}.")

    tau = float(getattr(res, "abstention_threshold", 0.858) or 0.858)
    raw_conf = float(
        getattr(res, "sufficiency_score", None)
        if getattr(res, "sufficiency_score", None) is not None
        else (getattr(res, "raw_aggregate_confidence", 0.0) or 0.0)
    )
    tau_passed = raw_conf >= tau

    cal_val = getattr(res, "calibrated_aggregate_confidence", None)
    if cal_val is not None:
        calibrated_confidence: float | str = float(cal_val)
    else:
        cal_expl = getattr(res, "calibrated_confidence_explanation", None) or (
            "No empirical calibration model fitted on held-out validation data"
        )
        calibrated_confidence = f"not_calibrated: {cal_expl}"

    deferral_reason, deferral_detail = _classify_deferral_reason(
        decision=decision,
        abstention_reason=getattr(res, "abstention_reason", None),
        unproven_mandatory=unproven_mandatory,
        tau_passed=tau_passed,
    )

    llm_calls = _extract_llm_calls(res)
    wall_seconds = round(float(getattr(res, "execution_time_ms", 0.0) or 0.0) / 1000.0, 2)

    if decision == "APPROVED":
        why = (
            f"Approved because {met_mandatory} of {total_mandatory} mandatory criteria were proven "
            f"with no exclusions met (score {raw_conf:.3f} >= tau {tau:.3f})."
        )
    elif decision == "DENIED":
        why = (
            f"Denied because a policy exclusion criterion was met "
            f"(score {raw_conf:.3f}, tau {tau:.3f})."
        )
    else:
        why = (
            f"Deferred because {deferral_reason}: {met_mandatory} of {total_mandatory} mandatory criteria proven "
            f"(score {raw_conf:.3f}, needed {tau:.3f})."
        )

    return {
        "decision": decision,
        "deferral_reason": deferral_reason,
        "deferral_detail": deferral_detail,
        "criteria_counts": counts,
        "unproven_mandatory": unproven_mandatory,
        "raw_confidence": round(raw_conf, 4),
        "tau": tau,
        "tau_passed": tau_passed,
        "calibrated_confidence": calibrated_confidence,
        "llm_calls": llm_calls,
        "wall_seconds": wall_seconds,
        "why": why,
        "missing_items": missing_items,
    }


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = (len(sorted_vals) - 1) * pct
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(sorted_vals[lo], 2)
    frac = idx - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac, 2)


def compute_run_aggregates(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Recomputes all Task 1 run-level aggregates strictly from per-case rows."""
    total = len(cases)
    exp_deny = [c for c in cases if c.get("expected_decision") == "DENIED"]
    exp_pend = [c for c in cases if c.get("expected_decision") == "DEFERRED_TO_HUMAN"]
    exp_app = [c for c in cases if c.get("expected_decision") == "APPROVED"]

    fa = sum(1 for c in exp_deny if c.get("actual_decision") == "APPROVED")
    pend_app = sum(1 for c in exp_pend if c.get("actual_decision") == "APPROVED")
    pend_den = sum(1 for c in exp_pend if c.get("actual_decision") == "DENIED")
    fd = sum(1 for c in exp_app if c.get("actual_decision") == "DENIED")

    decided = [c for c in cases if c.get("actual_decision") in ("APPROVED", "DENIED")]
    concordant_total = sum(1 for c in cases if c.get("actual_decision") == c.get("expected_decision"))
    concordant_decided = sum(1 for c in decided if c.get("actual_decision") == c.get("expected_decision"))

    deferred = [c for c in cases if c.get("actual_decision") == "DEFERRED_TO_HUMAN"]
    def_reasons: dict[str, int] = {}
    for c in deferred:
        r = c.get("deferral_reason") or "unspecified"
        def_reasons[r] = def_reasons.get(r, 0) + 1

    walls = sorted(float(c.get("wall_seconds", c.get("wall_time_seconds", 0.0)) or 0.0) for c in cases)
    numeric_calls = [int(c["llm_calls"]) for c in cases if isinstance(c.get("llm_calls"), int)]
    llm_calls_total: int | str = sum(numeric_calls) if numeric_calls else "not_measured"
    llm_calls_mean: float | str = round(sum(numeric_calls) / len(numeric_calls), 2) if numeric_calls else "not_measured"

    confusion: dict[str, int] = {}
    for c in cases:
        key = f"{c.get('expected_decision')}->{c.get('actual_decision')}"
        confusion[key] = confusion.get(key, 0) + 1

    return {
        "total": total,
        "decided": len(decided),
        "concordance": f"{concordant_total}/{total}",
        "coverage": f"{len(decided)}/{total}",
        "selective_accuracy": f"{concordant_decided}/{len(decided)}" if decided else "0/0",
        "false_approvals": f"{fa}/{len(exp_deny)}",
        "pend_approvals": f"{pend_app}/{len(exp_pend)}",
        "pend_denials": f"{pend_den}/{len(exp_pend)}",
        "false_denials": f"{fd}/{len(exp_app)}",
        "deferrals_total": len(deferred),
        "deferral_reasons": def_reasons,
        "latency_p50_seconds": _percentile(walls, 0.50),
        "latency_p95_seconds": _percentile(walls, 0.95),
        "llm_calls_total": llm_calls_total,
        "llm_calls_mean": llm_calls_mean,
        "confusion_matrix": confusion,
    }
