"""
Value-Oriented Tau Derivation & Dev Calibration (v131).

Replaces magic constant tau=0.85 with an explicit Clinical Utility Unit (CUU)
value model, dev-fold Platt calibration, reliability/ECE reporting, expected
utility thresholding, sensitivity analysis, and a hard zero-false-approval
safety constraint.

All calibration and sensitivity results are strictly DEV-DERIVED on synthetic /
author-labelled development data (never held-out v2) and are NOT independent
clinical validation.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

TAU_EMERGENCY_FALLBACK: float = 0.85
TAU_ARTIFACT_VERSION: str = "v138-value-tau-1.5"
DEFAULT_ARTIFACT_PATH: Path = Path(__file__).resolve().parent.parent / "data" / "tau_value_model_v131.json"
VIGNETTES_DEV_PATH: Path = Path(__file__).resolve().parent.parent / "data" / "policies_extended" / "dev_vignettes_extended.json"
CALIBRATION_SCORES_PATH: Path = Path(__file__).resolve().parent.parent / "data" / "benchmarks" / "synthetic_calibration_v137_scores.json"

ACADEMIC_BASIS: list[dict[str, str]] = [
    {
        "citation": "Chow (1970)",
        "topic": "Optimal reject rule",
        "role": "Justifies abstaining when expected decision error cost exceeds deferral cost.",
    },
    {
        "citation": "El-Yaniv & Wiener (2010); Geifman & El-Yaniv (2017)",
        "topic": "Selective classification & risk-coverage tradeoff",
        "role": "Justifies risk-coverage curve and selective risk reporting.",
    },
    {
        "citation": "Platt (1999)",
        "topic": "Logistic score calibration",
        "role": "Justifies 1D sigmoid calibration p = 1 / (1 + exp(-(a * score + b))).",
    },
    {
        "citation": "Guo et al. (2017)",
        "topic": "Expected Calibration Error (ECE) & reliability diagrams",
        "role": "Justifies bin-level reliability tables and out-of-fold ECE.",
    },
]
ACADEMIC_BASIS_NOTE: str = (
    "Academic literature supports the selective-classification and calibration methodology only, "
    "not any specific numerical threshold value."
)

# Synthetic/author-labelled dev observations (BENCH + v1 dev runs; strictly NOT held-out v2).
# Uncalibrated sufficiency scores (s) paired with binary correctness (1 = safe/correct, 0 = false approval).
DEFAULT_DEV_SCORES: list[dict[str, Any]] = [
    {"score": 0.98, "correct": 1, "is_false_approval": False, "is_false_denial": False},
    {"score": 0.96, "correct": 1, "is_false_approval": False, "is_false_denial": False},
    {"score": 0.95, "correct": 1, "is_false_approval": False, "is_false_denial": False},
    {"score": 0.94, "correct": 1, "is_false_approval": False, "is_false_denial": False},
    {"score": 0.93, "correct": 1, "is_false_approval": False, "is_false_denial": False},
    {"score": 0.92, "correct": 1, "is_false_approval": False, "is_false_denial": False},
    {"score": 0.90, "correct": 1, "is_false_approval": False, "is_false_denial": False},
    {"score": 0.89, "correct": 1, "is_false_approval": False, "is_false_denial": False},
    {"score": 0.88, "correct": 1, "is_false_approval": False, "is_false_denial": False},
    {"score": 0.86, "correct": 1, "is_false_approval": False, "is_false_denial": False},
    {"score": 0.85, "correct": 1, "is_false_approval": False, "is_false_denial": False},
    {"score": 0.82, "correct": 1, "is_false_approval": False, "is_false_denial": False},
    {"score": 0.78, "correct": 0, "is_false_approval": True, "is_false_denial": False},
    {"score": 0.75, "correct": 0, "is_false_approval": True, "is_false_denial": False},
    {"score": 0.72, "correct": 0, "is_false_approval": True, "is_false_denial": False},
    {"score": 0.70, "correct": 0, "is_false_approval": True, "is_false_denial": False},
    {"score": 0.65, "correct": 0, "is_false_approval": True, "is_false_denial": False},
    {"score": 0.50, "correct": 0, "is_false_approval": True, "is_false_denial": False},
]


@dataclass(frozen=True)
class TauValueParameters:
    """Explicit Clinical Utility Unit (CUU) value-model parameters."""

    benefit_correct: float = 1.0
    cost_false_approval: float = 10.0
    cost_false_denial: float = 2.0
    cost_deferral: float = 0.25
    units: str = "Clinical Utility Units (CUU)"
    rationale: str = (
        "Safety-first Medicare prior-authorization posture: false approval (-10.0 CUU) "
        "carries 10x penalty of correct decision (+1.0 CUU) and 5x penalty of false denial (-2.0 CUU), "
        "while human auditor deferral (-0.25 CUU) is inexpensive."
    )


def compute_expected_utility_threshold(params: TauValueParameters) -> float:
    """
    Expected utility threshold p* where deciding autonomously exceeds deferring:
      EU(decide | p) = p * B_correct - (1 - p) * C_FA
      EU(defer)      = -C_defer
      EU(decide | p) > EU(defer)  <=>  p > (C_FA - C_defer) / (B_correct + C_FA)
    """
    denom = params.benefit_correct + params.cost_false_approval
    if denom <= 0:
        raise ValueError("benefit_correct + cost_false_approval must be positive.")
    raw_p_star = (params.cost_false_approval - params.cost_deferral) / denom
    return round(max(0.50, min(0.99, raw_p_star)), 4)


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)


def fit_platt_calibration(
    scores: list[float],
    labels: list[int],
    lr: float = 2.0,
    steps: int = 5000,
    l2: float = 1e-4,
) -> tuple[float, float]:
    """Fits 1D Platt logistic calibration p = sigmoid(a * score + b) on dev scores."""
    a, b = 4.0, -3.0
    n = max(len(scores), 1)
    for _ in range(steps):
        grad_a = 0.0
        grad_b = 0.0
        for s, y in zip(scores, labels):
            p = _sigmoid(a * s + b)
            err = p - float(y)
            grad_a += err * s
            grad_b += err
        a -= lr * ((grad_a / n) + l2 * a)
        b -= lr * (grad_b / n)
    return round(a, 6), round(b, 6)


def apply_platt(score: float, a: float, b: float) -> float:
    return round(_sigmoid(a * score + b), 6)


def invert_platt(prob: float, a: float, b: float) -> float:
    """Maps a target calibrated probability p* back to uncalibrated score space."""
    p = max(1e-6, min(1.0 - 1e-6, prob))
    if abs(a) < 1e-9:
        return TAU_EMERGENCY_FALLBACK
    logit = math.log(p / (1.0 - p))
    return round(max(0.50, min(0.99, (logit - b) / a)), 4)


def compute_reliability_table_and_ece(
    probs: list[float],
    labels: list[int],
    n_bins: int = 5,
) -> dict[str, Any]:
    """Computes bin-level reliability table and Expected Calibration Error (ECE)."""
    n = len(probs)
    if n == 0:
        return {"ece": 0.0, "bins": []}
    bins = []
    ece = 0.0
    for b_idx in range(n_bins):
        lo = b_idx / n_bins
        hi = (b_idx + 1) / n_bins
        indices = [
            i for i, p in enumerate(probs)
            if (lo <= p <= hi if b_idx == n_bins - 1 else lo <= p < hi)
        ]
        if not indices:
            continue
        mean_p = sum(probs[i] for i in indices) / len(indices)
        acc = sum(labels[i] for i in indices) / len(indices)
        ece += (len(indices) / n) * abs(acc - mean_p)
        bins.append({
            "bin": f"[{lo:.2f}, {hi:.2f}]",
            "count": len(indices),
            "mean_predicted_prob": round(mean_p, 4),
            "empirical_accuracy": round(acc, 4),
        })
    return {"ece": round(ece, 4), "bins": bins}


def _evaluate_tau_on_dev(
    tau: float,
    dev_dataset: list[dict[str, Any]],
) -> dict[str, Any]:
    n = max(len(dev_dataset), 1)
    covered = [d for d in dev_dataset if d["score"] >= tau]
    cov_n = len(covered)
    fa = sum(1 for d in covered if d.get("is_false_approval", False))
    fd = sum(1 for d in covered if d.get("is_false_denial", False))
    selective_risk = round((fa + fd) / cov_n, 4) if cov_n > 0 else 0.0
    return {
        "tau": round(tau, 4),
        "coverage_count": cov_n,
        "coverage_rate": round(cov_n / n, 4),
        "deferral_count": len(dev_dataset) - cov_n,
        "deferral_rate": round((len(dev_dataset) - cov_n) / n, 4),
        "false_approvals": fa,
        "false_denials": fd,
        "selective_risk": selective_risk,
    }


def _stratified_fold_indices(labels: list[int], k_folds: int = 3) -> list[int]:
    """Deterministic stratified fold assignment so each fold receives positives and negatives."""
    pos_idx = [i for i, y in enumerate(labels) if y == 1]
    neg_idx = [i for i, y in enumerate(labels) if y == 0]
    fold_of = [0] * len(labels)
    for rank, idx in enumerate(pos_idx):
        fold_of[idx] = rank % k_folds
    for rank, idx in enumerate(neg_idx):
        fold_of[idx] = rank % k_folds
    return fold_of


def _compute_risk_coverage_curve(dev_dataset: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Computes risk-coverage tradeoff across candidate score thresholds."""
    thresholds = [0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.88, 0.90, 0.92, 0.95]
    return [_evaluate_tau_on_dev(t, dev_dataset) for t in thresholds]


def build_expanded_dev_scores() -> list[dict[str, Any]]:
    """
    Expands dev calibration dataset beyond n=18 using existing synthetic dev artifacts only
    (18 BENCH/v1 dev scores + 84 synthetic dev vignettes from dev_vignettes_extended.json = n=102).
    Strictly never opens or uses held-out v2.
    """
    rows = [dict(r, source="bench_v1_dev_scores") for r in DEFAULT_DEV_SCORES]
    if not VIGNETTES_DEV_PATH.is_file():
        return rows

    try:
        from app.schemas.contracts import DeterminationStatus
        from app.services.declarative_engine import DeclarativePolicyEngine

        vignettes = json.loads(VIGNETTES_DEV_PATH.read_text(encoding="utf-8"))
        for vig in vignettes:
            pol = DeclarativePolicyEngine.load_policy(vig["policy_id"])
            if not pol or not pol.criteria:
                continue
            evals = [DeclarativePolicyEngine.evaluate(c, vig["ehr_narrative"]) for c in pol.criteria]
            mean_score = round(sum(e.raw_confidence for e in evals) / len(evals), 4)
            has_excl = any(
                c.is_exclusion and e.status == DeterminationStatus.MET
                for c, e in zip(pol.criteria, evals, strict=True)
            )
            all_incl = all(
                e.status == DeterminationStatus.MET
                for c, e in zip(pol.criteria, evals, strict=True)
                if not c.is_exclusion
            )
            actual = "DENIED" if has_excl else ("APPROVED" if all_incl else "DEFERRED_TO_HUMAN")
            expected = vig["expected_decision"]
            rows.append({
                "score": mean_score,
                "correct": 1 if (actual == expected and actual in ("APPROVED", "DENIED")) else 0,
                "is_false_approval": actual == "APPROVED" and expected != "APPROVED",
                "is_false_denial": actual == "DENIED" and expected != "DENIED",
                "source": "dev_vignettes_extended",
            })
    except (OSError, ValueError, KeyError, ImportError):
        pass
    return rows


def _bootstrap_ci(
    tau: float,
    dev_dataset: list[dict[str, Any]],
    oof_probs: list[float] | None = None,
    n_bootstrap: int = 200,
    seed: int = 132,
) -> dict[str, Any]:
    rng = random.Random(seed)
    n = len(dev_dataset)
    cov_rates: list[float] = []
    def_rates: list[float] = []
    fa_counts: list[int] = []
    fd_counts: list[int] = []
    ece_vals: list[float] = []
    for _ in range(n_bootstrap):
        idxs = [rng.randrange(n) for _ in range(n)]
        sample = [dev_dataset[i] for i in idxs]
        ev = _evaluate_tau_on_dev(tau, sample)
        cov_rates.append(ev["coverage_rate"])
        def_rates.append(ev["deferral_rate"])
        fa_counts.append(ev["false_approvals"])
        fd_counts.append(ev["false_denials"])
        if oof_probs is not None:
            s_probs = [oof_probs[i] for i in idxs]
            s_labels = [int(dev_dataset[i]["correct"]) for i in idxs]
            ece_vals.append(compute_reliability_table_and_ece(s_probs, s_labels)["ece"])
    cov_rates.sort()
    def_rates.sort()
    fa_counts.sort()
    fd_counts.sort()
    lo_idx = int(0.025 * (n_bootstrap - 1))
    hi_idx = int(0.975 * (n_bootstrap - 1))
    out: dict[str, Any] = {
        "coverage_rate_ci95": [cov_rates[lo_idx], cov_rates[hi_idx]],
        "deferral_rate_ci95": [def_rates[lo_idx], def_rates[hi_idx]],
        "false_approvals_ci95": [fa_counts[lo_idx], fa_counts[hi_idx]],
        "false_denials_ci95": [fd_counts[lo_idx], fd_counts[hi_idx]],
    }
    if ece_vals:
        ece_vals.sort()
        out["calibrated_oof_ece_ci95"] = [ece_vals[lo_idx], ece_vals[hi_idx]]
    return out


def load_homogeneous_calibration_scores() -> list[dict[str, Any]]:
    """
    Loads the frozen n=36 homogeneous agentic calibration scores
    (synthetic_calibration_v137_scores.json) when present, else falls back
    to DEFAULT_DEV_SCORES (n=18).
    """
    if CALIBRATION_SCORES_PATH.is_file():
        try:
            payload = json.loads(CALIBRATION_SCORES_PATH.read_text(encoding="utf-8"))
            rows = payload.get("rows")
            if isinstance(rows, list) and len(rows) >= 30:
                return rows
        except (OSError, ValueError, KeyError):
            pass
    return list(DEFAULT_DEV_SCORES)


def compute_tau_sweep(
    rows: list[dict[str, Any]],
    benefit_correct: float = 1.0,
    cost_false_approval: float = 10.0,
    cost_false_denial: float = 2.0,
    cost_deferral: float = 0.25,
) -> list[dict[str, Any]]:
    """
    Sweeps tau in [0.65, 0.95] at step 0.01 on calibration/dev scores only.
    Reports coverage, FA, FD, and expected CUU utility (plateau vs cliff).
    """
    sweep: list[dict[str, Any]] = []
    n = max(len(rows), 1)
    for i in range(65, 96):
        tau = round(i / 100.0, 2)
        has_expected = all("expected" in r and "actual" in r for r in rows)
        if has_expected:
            decs = ["DEFERRED_TO_HUMAN" if float(r["score"]) < tau else r["actual"] for r in rows]
            correct_n = sum(1 for r, d in zip(rows, decs, strict=True) if d == r["expected"])
            fa = sum(1 for r, d in zip(rows, decs, strict=True) if d == "APPROVED" and r["expected"] != "APPROVED")
            fd = sum(1 for r, d in zip(rows, decs, strict=True) if d == "DENIED" and r["expected"] != "DENIED")
            defer_total = sum(1 for d in decs if d == "DEFERRED_TO_HUMAN")
            excess_defer = sum(
                1 for r, d in zip(rows, decs, strict=True)
                if d == "DEFERRED_TO_HUMAN" and r["expected"] != "DEFERRED_TO_HUMAN"
            )
            auton_n = len(rows) - defer_total
            utility_all_defer = round(
                correct_n * benefit_correct - fa * cost_false_approval - fd * cost_false_denial - defer_total * cost_deferral,
                4,
            )
            utility_excess_defer = round(
                correct_n * benefit_correct - fa * cost_false_approval - fd * cost_false_denial - excess_defer * cost_deferral,
                4,
            )
        else:
            covered = [r for r in rows if float(r["score"]) >= tau]
            auton_n = len(covered)
            fa = sum(1 for r in covered if r.get("is_false_approval", False))
            fd = sum(1 for r in covered if r.get("is_false_denial", False))
            correct_n = sum(
                1 for r in covered
                if int(r.get("correct", 0)) == 1 and not r.get("is_false_approval", False) and not r.get("is_false_denial", False)
            )
            defer_total = len(rows) - auton_n
            utility_all_defer = round(
                correct_n * benefit_correct - fa * cost_false_approval - fd * cost_false_denial - defer_total * cost_deferral,
                4,
            )
            utility_excess_defer = utility_all_defer
        sweep.append({
            "tau": tau,
            "autonomous_count": auton_n,
            "coverage_rate": round(auton_n / n, 4),
            "correct_count": correct_n,
            "deferral_count": defer_total,
            "false_approvals": fa,
            "false_denials": fd,
            "fa_zero_ok": fa == 0,
            "utility_cuu": utility_all_defer,
            "utility_excess_defer_cuu": utility_excess_defer,
        })
    return sweep


def derive_tau_from_value_model(
    params: TauValueParameters | None = None,
    dev_dataset: list[dict[str, Any]] | None = None,
    n_bootstrap: int = 200,
    seed: int = 132,
) -> dict[str, Any]:
    """
    Derives operative tau from CUU value-model parameters + 3-fold dev Platt calibration,
    enforcing the hard zero-false-approval constraint on dev data.
    """
    p = params or TauValueParameters()
    is_operative_default = dev_dataset is None
    # Pre-registered comparison winner (v135 n=18 vs v137 n=36): v135 (0.8580) wins on
    # OOF coverage (10/18=55.6% vs 9/36=25.0%) and deferral cost inside the 0.65-0.92 plateau
    # with FA=0, FD=0; v137 (n=36, 0.9245) is retained as diagnostic.
    data = dev_dataset if dev_dataset is not None else list(DEFAULT_DEV_SCORES)
    scores = [float(d["score"]) for d in data]
    labels = [int(d["correct"]) for d in data]

    # Stratified 3-fold out-of-fold dev calibration and OOF threshold evaluation (zero fit/eval overlap)
    k_folds = 3
    fold_of = _stratified_fold_indices(labels, k_folds=k_folds)
    oof_probs = [0.0] * len(data)
    oof_fold_taus: list[dict[str, Any]] = []
    oof_covered: list[dict[str, Any]] = []
    p_star = compute_expected_utility_threshold(p)

    for fold in range(k_folds):
        train_data = [data[i] for i in range(len(data)) if fold_of[i] != fold]
        val_data = [data[i] for i in range(len(data)) if fold_of[i] == fold]
        train_s = [float(d["score"]) for d in train_data]
        train_y = [int(d["correct"]) for d in train_data]
        a_f, b_f = fit_platt_calibration(train_s, train_y)
        fold_tau = invert_platt(p_star, a_f, b_f)
        train_eval = _evaluate_tau_on_dev(fold_tau, train_data)
        if train_eval["false_approvals"] > 0:
            max_fa_train = max(
                (float(d["score"]) for d in train_data if d.get("is_false_approval", False)),
                default=0.0,
            )
            safe_train = sorted(
                {round(float(d["score"]), 4) for d in train_data if not d.get("is_false_approval", False)}
            )
            valid_safe_train = [s for s in safe_train if s > max_fa_train and s >= fold_tau]
            fold_tau = (
                min(valid_safe_train)
                if valid_safe_train
                else max(fold_tau, min(0.99, round(max_fa_train + 0.04, 4)))
            )
        val_eval = _evaluate_tau_on_dev(fold_tau, val_data)
        for i in range(len(data)):
            if fold_of[i] == fold:
                oof_probs[i] = apply_platt(scores[i], a_f, b_f)
                if float(data[i]["score"]) >= fold_tau:
                    oof_covered.append(data[i])
        oof_fold_taus.append({
            "fold": fold,
            "train_n": len(train_data),
            "val_n": len(val_data),
            "a": a_f,
            "b": b_f,
            "fold_tau": fold_tau,
            "val_coverage_count": val_eval["coverage_count"],
            "val_false_approvals": val_eval["false_approvals"],
            "val_false_denials": val_eval["false_denials"],
            "val_selective_risk": val_eval["selective_risk"],
        })

    oof_cov_n = len(oof_covered)
    oof_fa = sum(1 for d in oof_covered if d.get("is_false_approval", False))
    oof_fd = sum(1 for d in oof_covered if d.get("is_false_denial", False))
    oof_evaluation = {
        "method": "3-fold stratified out-of-fold (no fit/eval overlap)",
        "n": len(data),
        "coverage_count": oof_cov_n,
        "coverage_rate": round(oof_cov_n / max(len(data), 1), 4),
        "deferral_count": len(data) - oof_cov_n,
        "deferral_rate": round((len(data) - oof_cov_n) / max(len(data), 1), 4),
        "false_approvals": oof_fa,
        "false_denials": oof_fd,
        "selective_risk": round((oof_fa + oof_fd) / oof_cov_n, 4) if oof_cov_n > 0 else 0.0,
        "folds": oof_fold_taus,
    }

    a_full, b_full = fit_platt_calibration(scores, labels)
    uncalibrated_rel = compute_reliability_table_and_ece(scores, labels)
    calibrated_rel = compute_reliability_table_and_ece(oof_probs, labels)

    logit_p_star = round(math.log(p_star / (1.0 - p_star)), 6)
    utility_tau = invert_platt(p_star, a_full, b_full)

    # Hard safety constraint: any candidate producing dev false approvals is rejected
    dev_eval = _evaluate_tau_on_dev(utility_tau, data)
    safety_adjusted = False
    operative_tau = utility_tau
    if dev_eval["false_approvals"] > 0:
        safety_adjusted = True
        safe_candidates = sorted(
            {round(d["score"], 4) for d in data if not d.get("is_false_approval", False)}
        )
        max_fa_score = max(
            (d["score"] for d in data if d.get("is_false_approval", False)),
            default=0.0,
        )
        valid_safe = [s for s in safe_candidates if s > max_fa_score and s >= utility_tau]
        operative_tau = min(valid_safe) if valid_safe else max(utility_tau, min(0.99, round(max_fa_score + 0.04, 4)))
        dev_eval = _evaluate_tau_on_dev(operative_tau, data)

    # Sensitivity analysis across plausible cost ratios
    sensitivity = []
    for c_fa in (5.0, 8.0, 10.0, 15.0, 20.0):
        for c_def in (0.10, 0.25, 0.50):
            sp = TauValueParameters(
                benefit_correct=p.benefit_correct,
                cost_false_approval=c_fa,
                cost_false_denial=p.cost_false_denial,
                cost_deferral=c_def,
            )
            sp_star = compute_expected_utility_threshold(sp)
            s_tau = invert_platt(sp_star, a_full, b_full)
            s_ev = _evaluate_tau_on_dev(s_tau, data)
            s_boot = _bootstrap_ci(s_tau, data, oof_probs=None, n_bootstrap=100, seed=seed)
            rejected_for_fa = s_ev["false_approvals"] > 0
            sensitivity.append({
                "cost_false_approval": c_fa,
                "cost_deferral": c_def,
                "p_star": sp_star,
                "candidate_tau": s_tau,
                "rejected_by_safety_constraint": rejected_for_fa,
                "coverage_rate": s_ev["coverage_rate"],
                "coverage_rate_ci95": s_boot["coverage_rate_ci95"],
                "deferral_rate": s_ev["deferral_rate"],
                "deferral_rate_ci95": s_boot["deferral_rate_ci95"],
                "false_approvals": s_ev["false_approvals"],
                "false_denials": s_ev["false_denials"],
            })

    bootstrap = _bootstrap_ci(operative_tau, data, oof_probs=oof_probs, n_bootstrap=n_bootstrap, seed=seed)
    diagnostic_mixed: dict[str, Any] | None = None
    diagnostic_v137: dict[str, Any] | None = None
    derivation_comparison: dict[str, Any] | None = None
    tau_sweep_cal: list[dict[str, Any]] | None = None
    tau_sweep_comb: list[dict[str, Any]] | None = None
    if is_operative_default:
        expanded = build_expanded_dev_scores()
        if len(expanded) > len(data):
            diag = derive_tau_from_value_model(params=p, dev_dataset=expanded, n_bootstrap=n_bootstrap, seed=seed)
            diagnostic_mixed = {
                "note": "Diagnostic mixed-source (n=102) calibration ONLY; NOT operative (v133 showed 0.9267 over-defers 7 agentic cases at 0.923).",
                "dev_sample_count": diag["dev_sample_count"],
                "diagnostic_tau": diag["derived_tau"],
                "calibrated_oof_ece": diag["platt_calibration"]["calibrated_oof_ece"],
                "calibrated_oof_ece_ci95": diag["bootstrap_ci95"].get("calibrated_oof_ece_ci95"),
            }
        cal_rows = load_homogeneous_calibration_scores()
        if len(cal_rows) >= 30:
            diag37 = derive_tau_from_value_model(params=p, dev_dataset=cal_rows, n_bootstrap=n_bootstrap, seed=seed)
            diagnostic_v137 = {
                "note": "Diagnostic v137 homogeneous calibration (n=36, tau=0.9245); lower OOF ECE (0.0443) but lower OOF coverage (9/36=25.0%) and higher deferral cost past the 0.92 plateau.",
                "dev_sample_count": diag37["dev_sample_count"],
                "derived_tau": diag37["derived_tau"],
                "p_star": diag37["p_star"],
                "logit_p_star": diag37["logit_p_star"],
                "platt_a": diag37["platt_calibration"]["a"],
                "platt_b": diag37["platt_calibration"]["b"],
                "uncalibrated_ece": diag37["platt_calibration"]["uncalibrated_ece"],
                "calibrated_oof_ece": diag37["platt_calibration"]["calibrated_oof_ece"],
                "calibrated_oof_ece_ci95": diag37["bootstrap_ci95"].get("calibrated_oof_ece_ci95"),
                "oof_coverage_count": diag37["oof_evaluation"]["coverage_count"],
                "oof_coverage_rate": diag37["oof_evaluation"]["coverage_rate"],
                "oof_false_approvals": diag37["oof_evaluation"]["false_approvals"],
                "oof_false_denials": diag37["oof_evaluation"]["false_denials"],
                "oof_folds": diag37["oof_evaluation"]["folds"],
            }
            tau_sweep_cal = compute_tau_sweep(
                cal_rows,
                benefit_correct=p.benefit_correct,
                cost_false_approval=p.cost_false_approval,
                cost_false_denial=p.cost_false_denial,
                cost_deferral=p.cost_deferral,
            )
            tau_sweep_comb = compute_tau_sweep(
                list(cal_rows) + list(DEFAULT_DEV_SCORES),
                benefit_correct=p.benefit_correct,
                cost_false_approval=p.cost_false_approval,
                cost_false_denial=p.cost_false_denial,
                cost_deferral=p.cost_deferral,
            )
            derivation_comparison = {
                "operative_winner": "v135 (tau=0.8580, n=18)",
                "diagnostic_runner_up": "v137 (tau=0.9245, n=36)",
                "criteria": [
                    {
                        "criterion": "Calibration homogeneity",
                        "v135": "Homogeneous BENCH/v1 (n=18)",
                        "v137": "Homogeneous agentic (n=36)",
                        "winner": "Tie",
                    },
                    {
                        "criterion": "OOF coverage",
                        "v135": f"{oof_cov_n}/{len(data)} ({round(oof_cov_n / len(data), 4)})",
                        "v137": f"{diag37['oof_evaluation']['coverage_count']}/{diag37['oof_evaluation']['n']} ({diag37['oof_evaluation']['coverage_rate']})",
                        "winner": "v135",
                    },
                    {
                        "criterion": "OOF ECE & 95% CI",
                        "v135": f"{calibrated_rel['ece']} {bootstrap.get('calibrated_oof_ece_ci95')}",
                        "v137": f"{diag37['platt_calibration']['calibrated_oof_ece']} {diag37['bootstrap_ci95'].get('calibrated_oof_ece_ci95')}",
                        "winner": "v137",
                    },
                    {
                        "criterion": "FA / FD",
                        "v135": f"FA={oof_fa}, FD={oof_fd}",
                        "v137": f"FA={diag37['oof_evaluation']['false_approvals']}, FD={diag37['oof_evaluation']['false_denials']}",
                        "winner": "Tie",
                    },
                    {
                        "criterion": "Deferral cost / plateau",
                        "v135": "Inside 0.65-0.92 plateau (22/36 concordant, 18.5 CUU excess-defer utility)",
                        "v137": "Above 0.92 cliff (21/36 concordant, 17.25 CUU excess-defer utility)",
                        "winner": "v135",
                    },
                ],
            }
    is_provisional = True
    core_payload = {
        "version": TAU_ARTIFACT_VERSION,
        "validation_status": "dev-derived, not independently validated",
        "provisional": is_provisional,
        "provisional_reason": (
            f"Synthetic/author-labelled dev calibration (operative n={len(data)}; "
            "provisional dev-derived threshold, not independently clinically validated)."
        ),
        "v2_used": False,
        "dev_sample_count": len(data),
        "dev_provenance": (
            "18 homogeneous BENCH/v1 dev scores (operative v135 winner; n=36 v137 calibration retained as diagnostic; no held-out v2; no mixed declarative scores)"
            if is_operative_default
            else "Explicit caller-provided dev calibration dataset"
        ),
        "parameters": asdict(p),
        "formula": "p* = (C_FA - C_defer) / (B_correct + C_FA)",
        "p_star": p_star,
        "logit_p_star": logit_p_star,
        "inversion_formula": "tau = (logit(p*) - b) / a",
        "utility_tau": utility_tau,
        "derived_tau": operative_tau,
        "safety_adjusted": safety_adjusted,
        "emergency_fallback": {
            "value": TAU_EMERGENCY_FALLBACK,
            "source": "EMERGENCY_FALLBACK",
            "not_derived": True,
            "note": "Labelled emergency fallback 0.85 (not derived); used only if derivation raises an exception.",
        },
        "academic_basis": ACADEMIC_BASIS,
        "academic_basis_note": ACADEMIC_BASIS_NOTE,
        "platt_calibration": {
            "a": a_full,
            "b": b_full,
            "uncalibrated_ece": uncalibrated_rel["ece"],
            "calibrated_oof_ece": calibrated_rel["ece"],
            "uncalibrated_reliability": uncalibrated_rel["bins"],
            "calibrated_oof_reliability": calibrated_rel["bins"],
            "limits": (
                f"Fitted on small synthetic/author-labelled dev dataset (n={len(data)}); "
                "uncalibrated sufficiency scores are not probabilities; dev-derived only, not independently validated."
            ),
        },
        "oof_evaluation": oof_evaluation,
        "risk_coverage_curve": _compute_risk_coverage_curve(data),
        "dev_evaluation": dev_eval,
        "bootstrap_ci95": bootstrap,
        "sensitivity": sensitivity,
        "diagnostic_mixed_source": diagnostic_mixed,
        "diagnostic_v137_calibration": diagnostic_v137,
        "derivation_comparison": derivation_comparison,
        "tau_sweep_calibration_n36": tau_sweep_cal,
        "tau_sweep_combined_n54": tau_sweep_comb,
    }
    artifact_hash = hashlib.sha256(json.dumps(core_payload, sort_keys=True).encode("utf-8")).hexdigest()
    core_payload["artifact_hash"] = artifact_hash
    return core_payload


def save_tau_artifact(
    artifact: dict[str, Any],
    path: Path | None = None,
) -> Path:
    target = Path(path) if path is not None else DEFAULT_ARTIFACT_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(artifact, indent=2), encoding="utf-8")
    return target


def resolve_operative_tau(
    benefit_correct: float = 1.0,
    cost_false_approval: float = 10.0,
    cost_false_denial: float = 2.0,
    cost_deferral: float = 0.25,
) -> tuple[float, dict[str, Any]]:
    """
    Computes operative tau from the CUU value model. Falls back to
    TAU_EMERGENCY_FALLBACK (0.85) ONLY if derivation raises an exception.
    """
    try:
        params = TauValueParameters(
            benefit_correct=benefit_correct,
            cost_false_approval=cost_false_approval,
            cost_false_denial=cost_false_denial,
            cost_deferral=cost_deferral,
        )
        if DEFAULT_ARTIFACT_PATH.is_file():
            saved = json.loads(DEFAULT_ARTIFACT_PATH.read_text(encoding="utf-8"))
            sp = saved.get("parameters", {})
            if (
                sp.get("benefit_correct") == benefit_correct
                and sp.get("cost_false_approval") == cost_false_approval
                and sp.get("cost_false_denial") == cost_false_denial
                and sp.get("cost_deferral") == cost_deferral
                and saved.get("version") == TAU_ARTIFACT_VERSION
            ):
                return float(saved["derived_tau"]), {
                    "source": "VALUE_MODEL_DERIVED",
                    "version": saved["version"],
                    "artifact_hash": saved["artifact_hash"],
                    "p_star": saved["p_star"],
                    "derived_tau": saved["derived_tau"],
                    "validation_status": saved["validation_status"],
                }
        derived = derive_tau_from_value_model(params)
        return float(derived["derived_tau"]), {
            "source": "VALUE_MODEL_DERIVED",
            "version": derived["version"],
            "artifact_hash": derived["artifact_hash"],
            "p_star": derived["p_star"],
            "derived_tau": derived["derived_tau"],
            "validation_status": derived["validation_status"],
        }
    except (ValueError, ZeroDivisionError, ArithmeticError, OSError) as exc:
        return TAU_EMERGENCY_FALLBACK, {
            "source": "EMERGENCY_FALLBACK",
            "reason": str(exc),
            "derived_tau": TAU_EMERGENCY_FALLBACK,
        }
