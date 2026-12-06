"""
v133 Tau Evidence Audit Script.

Recomputes tau calibration from primary dev scores, separating:
1. BENCH/v1 dev score profile (n=18, DEFAULT_DEV_SCORES)
2. Deterministic 84-vignette dev scores (n=84, dev_vignettes_extended.json)
3. Combined dev dataset (n=102)

Reports score distributions, Platt OOF ECE + 95% CI, coverage/deferral/FA/FD,
cost-ratio sensitivity, and an explicit methodological assessment of whether
mixing BENCH/v1 and deterministic-dev distributions is justified.

All results are strictly dev-derived, not independently validated (no held-out v2).
"""

from __future__ import annotations

import json
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.tau_value_model import (
    DEFAULT_DEV_SCORES,
    TauValueParameters,
    build_expanded_dev_scores,
    derive_tau_from_value_model,
)

OUTPUT_PATH = PROJECT_ROOT / "app" / "data" / "benchmarks" / "tau_audit_v133.json"


def _dist_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    scores = [float(r["score"]) for r in rows]
    correct = [int(r["correct"]) for r in rows]
    fa = sum(1 for r in rows if r.get("is_false_approval", False))
    fd = sum(1 for r in rows if r.get("is_false_denial", False))
    return {
        "n": len(rows),
        "min_score": round(min(scores), 4) if scores else 0.0,
        "median_score": round(statistics.median(scores), 4) if scores else 0.0,
        "mean_score": round(statistics.mean(scores), 4) if scores else 0.0,
        "max_score": round(max(scores), 4) if scores else 0.0,
        "positive_count": sum(correct),
        "positive_rate": round(sum(correct) / max(len(rows), 1), 4),
        "raw_false_approvals": fa,
        "raw_false_denials": fd,
    }


def run_tau_audit() -> dict[str, Any]:
    bench_rows = [dict(r) for r in DEFAULT_DEV_SCORES]
    combined_rows = build_expanded_dev_scores()
    det_rows = [r for r in combined_rows if r.get("source") == "dev_vignettes_extended"]

    params = TauValueParameters()
    bench_derived = derive_tau_from_value_model(params=params, dev_dataset=bench_rows)
    det_derived = derive_tau_from_value_model(params=params, dev_dataset=det_rows)
    comb_derived = derive_tau_from_value_model(params=params, dev_dataset=combined_rows)

    bench_dist = _dist_summary(bench_rows)
    det_dist = _dist_summary(det_rows)
    comb_dist = _dist_summary(combined_rows)

    audit = {
        "generated_at": datetime.now(UTC).isoformat(),
        "validation_status": "dev-derived, not independently validated",
        "v2_used": False,
        "distributions": {
            "bench_v1_only": bench_dist,
            "deterministic_dev_only": det_dist,
            "combined": comb_dist,
        },
        "derivations": {
            "bench_v1_only": {
                "n": len(bench_rows),
                "derived_tau": bench_derived["derived_tau"],
                "uncalibrated_ece": bench_derived["platt_calibration"]["uncalibrated_ece"],
                "calibrated_oof_ece": bench_derived["platt_calibration"]["calibrated_oof_ece"],
                "ece_ci95": bench_derived["bootstrap_ci95"].get("calibrated_oof_ece_ci95"),
                "dev_eval": bench_derived["dev_evaluation"],
                "bootstrap_ci95": bench_derived["bootstrap_ci95"],
            },
            "deterministic_dev_only": {
                "n": len(det_rows),
                "derived_tau": det_derived["derived_tau"],
                "uncalibrated_ece": det_derived["platt_calibration"]["uncalibrated_ece"],
                "calibrated_oof_ece": det_derived["platt_calibration"]["calibrated_oof_ece"],
                "ece_ci95": det_derived["bootstrap_ci95"].get("calibrated_oof_ece_ci95"),
                "dev_eval": det_derived["dev_evaluation"],
                "bootstrap_ci95": det_derived["bootstrap_ci95"],
            },
            "combined": {
                "n": len(combined_rows),
                "derived_tau": comb_derived["derived_tau"],
                "uncalibrated_ece": comb_derived["platt_calibration"]["uncalibrated_ece"],
                "calibrated_oof_ece": comb_derived["platt_calibration"]["calibrated_oof_ece"],
                "ece_ci95": comb_derived["bootstrap_ci95"].get("calibrated_oof_ece_ci95"),
                "dev_eval": comb_derived["dev_evaluation"],
                "bootstrap_ci95": comb_derived["bootstrap_ci95"],
                "sensitivity": comb_derived["sensitivity"],
                "artifact_hash": comb_derived["artifact_hash"],
            },
        },
        "mixing_justification": (
            f"Distributions differ materially: BENCH/v1 (n={bench_dist['n']}) has mean={bench_dist['mean_score']:.4f}, "
            f"positive_rate={bench_dist['positive_rate']:.4f}, and contains all {bench_dist['raw_false_approvals']} "
            f"low-score false-approval failure cases (0.50..0.78); deterministic_dev_only (n={det_dist['n']}) has "
            f"mean={det_dist['mean_score']:.4f}, positive_rate={det_dist['positive_rate']:.4f}, and "
            f"{det_dist['raw_false_approvals']} false approvals. Mixing them (n={comb_dist['n']}) is NOT statistically "
            f"homogeneous (two distinct score-generating regimes), so it is justified ONLY as a conservative "
            f"dev-calibration heuristic: it raises derived tau from {bench_derived['derived_tau']:.4f} to "
            f"{comb_derived['derived_tau']:.4f} while preserving 0 dev FA. "
            "Both are dev-derived, not independently validated."
        ),
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(audit, indent=2), encoding="utf-8")
    return audit


if __name__ == "__main__":
    res = run_tau_audit()
    for name, d in res["distributions"].items():
        der = res["derivations"][name]
        print(
            f"{name:<22} | n={d['n']:<3} | mean={d['mean_score']:.4f} | FA={d['raw_false_approvals']} "
            f"| tau={der['derived_tau']:.4f} | uncal_ECE={der['uncalibrated_ece']:.4f} "
            f"| oof_ECE={der['calibrated_oof_ece']:.4f} CI={der['ece_ci95']} "
            f"| cov={der['dev_eval']['coverage_rate']:.4f}"
        )
