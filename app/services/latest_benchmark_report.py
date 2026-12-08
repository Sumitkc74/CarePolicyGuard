"""Read and validate the pinned synthetic development benchmark from disk."""

import json
import re
from math import fsum, isfinite
from pathlib import Path

from app.schemas.contracts import (
    LatestBenchmarkArmMetrics,
    LatestBenchmarkCaseResult,
    LatestBenchmarkReportResponse,
)

BENCHMARK_DIR = Path(__file__).resolve().parents[1] / "data/benchmarks"


def _latest_artifact_path():
    candidates = []
    for path in BENCHMARK_DIR.glob("agentic_v*_three_mode_run.json"):
        match = re.match(r"agentic_v(\d+)", path.name)
        if match:
            candidates.append((int(match.group(1)), path))
    if not candidates:
        raise LatestBenchmarkReportError("Latest benchmark report unavailable")
    return max(candidates)[1]
ELAPSED_TOLERANCE_SECONDS = 0.10
DECISIONS = {"APPROVED", "DENIED", "DEFERRED_TO_HUMAN"}
ARMS = (
    ("deterministic_run", "deterministic", "Deterministic", "deterministic"),
    ("declarative_run", "declarative_committed", "Declarative, committed map", "declarative"),
    ("declarative_131_run", "declarative_merged", "Declarative, merged map", "declarative_131"),
    ("agentic_run", "agentic", "Agentic", "agentic"),
)


class LatestBenchmarkReportError(Exception):
    """The pinned artifact is unavailable or failed validation."""


def _check(condition):
    if not condition:
        raise ValueError("Inconsistent benchmark artifact")


def _count(value):
    _check(type(value) is int and value >= 0)
    return value


def _seconds(value):
    _check(type(value) in (int, float) and isfinite(value) and value >= 0)
    return value


def _text(value):
    _check(isinstance(value, str) and bool(value.strip()))
    return value


def _optional_count(mapping, key):
    _check(isinstance(mapping, dict))
    return _count(mapping[key]) if key in mapping else None


def _arm_metrics(section, key, label, concept_map):
    cases = section["cases"]
    _check(isinstance(cases, list) and bool(cases))
    by_id = {}
    for case in cases:
        vignette = _text(case["vignette_id"])
        _check(vignette not in by_id)
        _text(case["policy_id"])
        expected, actual = case["expected_decision"], case["actual_decision"]
        _check(expected in DECISIONS and actual in DECISIONS)
        _check(case["is_concordant"] is (expected == actual))
        _seconds(case["case_wall_time_seconds"])
        if key == "agentic":
            _count(case["judge_calls"])
        by_id[vignette] = case

    total = len(cases)
    times = [case["case_wall_time_seconds"] for case in cases]
    values = {
        "total_cases": total,
        "concordant_decisions": sum(case["is_concordant"] for case in cases),
        "false_approvals": sum(
            c["expected_decision"] == "DENIED" and c["actual_decision"] == "APPROVED" for c in cases
        ),
        "false_denials": sum(
            c["expected_decision"] == "APPROVED" and c["actual_decision"] == "DENIED" for c in cases
        ),
        "deferrals": sum(c["actual_decision"] == "DEFERRED_TO_HUMAN" for c in cases),
    }
    for field, value in values.items():
        _check(_count(section[field]) == value)
    elapsed = _seconds(section["elapsed_seconds"])
    _check(abs(elapsed - fsum(times)) <= ELAPSED_TOLERANCE_SECONDS)
    metrics = LatestBenchmarkArmMetrics(
        key=key, label=label, concept_map=concept_map, **values,
        concordance_pct=round(100 * values["concordant_decisions"] / total, 2),
        elapsed_seconds=elapsed, mean_case_wall_time_seconds=round(fsum(times) / total, 3),
        cases_over_60s=sum(t > 60 for t in times),
    )
    if key == "agentic":
        metrics.judge_calls = sum(c["judge_calls"] for c in cases)
        stored_calls = _optional_count(section.get("routing", {}), "total_judge_calls")
        _check(stored_calls is None or stored_calls == metrics.judge_calls)
        telemetry = section.get("budget_and_latency", {})
        if "mean_judge_latency_ms" in telemetry:
            metrics.mean_judge_latency_ms = _seconds(telemetry["mean_judge_latency_ms"])
        metrics.budget_halts = _optional_count(telemetry, "total_budget_halts")
    return metrics, by_id


def _build_report(data, filename):
    _check(isinstance(data, dict))
    meta = data["metadata"]
    head = _text(meta["git_head_full"])
    _check(re.fullmatch(r"[0-9a-fA-F]{40}", head) is not None)
    _check(type(meta["baselines_reused"]) is bool)

    arms, indexes = [], []
    for section, key, label, map_key in ARMS:
        arm, index = _arm_metrics(data[section], key, label, _text(meta["maps"][map_key]))
        arms.append(arm)
        indexes.append(index)
    baseline = indexes[0]
    _check(all(index.keys() == baseline.keys() for index in indexes))
    cases = []
    for vignette, first in baseline.items():
        aligned = [index[vignette] for index in indexes]
        _check(all(
            case["policy_id"] == first["policy_id"]
            and case["expected_decision"] == first["expected_decision"] for case in aligned
        ))
        cases.append(LatestBenchmarkCaseResult(
            vignette_id=vignette, policy_id=first["policy_id"], expected_decision=first["expected_decision"],
            **{f"{arm.key}_decision": case["actual_decision"] for arm, case in zip(arms, aligned, strict=True)},
            agentic_wall_time_seconds=aligned[-1]["case_wall_time_seconds"],
            agentic_judge_calls=aligned[-1]["judge_calls"],
        ))

    retrieval = data.get("retrieval_sanity", {})
    gold = retrieval.get("gold_accuracy", {})
    top1 = _optional_count(gold, "top1_count")
    top3 = _optional_count(gold, "top3_count")
    total = _optional_count(retrieval, "total_cases")
    if top1 is not None or top3 is not None:
        _check(top1 is not None and top3 is not None and total is not None and top1 <= top3 <= total)
    best = max(arms, key=lambda arm: arm.concordant_decisions)
    agentic = arms[-1]
    errors = "; ".join(
        f"{a.label}: {a.false_approvals} false approvals and {a.false_denials} false denials" for a in arms
    )
    analysis = (
        f"These {len(cases)} author-written synthetic dev cases are not held-out or clinical validation. "
        f"{best.label} had the highest concordance ({best.concordant_decisions}/{len(cases)}). "
        f"Observed errors by arm: {errors}. "
        f"Agentic deferred {agentic.deferrals} cases, compared with {arms[0].deferrals} in deterministic mode, "
        f"and took {agentic.elapsed_seconds:,.2f} s versus {arms[0].elapsed_seconds:,.2f} s "
        f"across the arm. {agentic.cases_over_60s} agentic cases exceeded 60 s wall time."
    )
    return LatestBenchmarkReportResponse(
        artifact_filename=filename, measured_git_head=head[:7], measured_git_head_full=head,
        execution_timestamp=_text(meta["execution_timestamp"]), dataset_label=_text(meta["dataset"]),
        model=_text(meta["model"]), budget=_text(meta["budget"]), baselines_reused=meta["baselines_reused"],
        catalog_size=_text(meta["catalog_size"]), umls_version=meta.get("umls_version"),
        umls_api_calls=_optional_count(meta, "umls_api_calls"),
        umls_confirmed_by_cui=_optional_count(meta, "umls_equivalence_confirmed_by_cui"),
        umls_resolved_by_judge=_optional_count(meta, "umls_equivalence_resolved_by_judge"),
        retrieval_top1_count=top1, retrieval_top3_count=top3, retrieval_total_cases=total,
        arms=arms, cases=cases, comparative_analysis=analysis,
    )


def load_latest_benchmark_report(path: Path | None = None) -> LatestBenchmarkReportResponse:
    """Return a validated report, or reject the artifact as a whole."""
    path = Path(path) if path is not None else _latest_artifact_path()
    try:
        return _build_report(json.loads(path.read_text(encoding="utf-8")), path.name)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        raise LatestBenchmarkReportError("Latest benchmark report unavailable") from None
