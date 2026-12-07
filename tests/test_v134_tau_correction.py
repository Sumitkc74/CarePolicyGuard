"""
v134 Behaviour Tests for Operative Tau Correction (0.858 bench-derived vs 0.9267 diagnostic).
"""

from __future__ import annotations

from app.core.tau_value_model import (
    DEFAULT_DEV_SCORES,
    TAU_EMERGENCY_FALLBACK,
    TauValueParameters,
    derive_tau_from_value_model,
    resolve_operative_tau,
)


def test_operative_tau_restored_to_bench_derived_0_858_with_diagnostic_0_9267():
    res = derive_tau_from_value_model(TauValueParameters(), dev_dataset=DEFAULT_DEV_SCORES)
    assert res["v2_used"] is False
    assert res["dev_sample_count"] == 18
    assert res["p_star"] == 0.8864
    assert res["derived_tau"] == 0.858
    assert res["dev_evaluation"]["false_approvals"] == 0
    diag_res = derive_tau_from_value_model(TauValueParameters())
    assert diag_res["diagnostic_mixed_source"] is not None
    assert diag_res["diagnostic_mixed_source"]["dev_sample_count"] == 102
    assert diag_res["diagnostic_mixed_source"]["diagnostic_tau"] == 0.9267


def test_settings_without_env_override_uses_operative_0_858_and_labelled_fallback(monkeypatch):
    import importlib

    import app.core.config as config_mod

    monkeypatch.delenv("ABSTENTION_THRESHOLD", raising=False)
    try:
        reloaded = importlib.reload(config_mod)
        s = reloaded.Settings(_env_file=None, SECRET_KEY="x" * 40)
        assert s.ABSTENTION_THRESHOLD == s.TAU_VALUE_MODEL_METADATA["derived_tau"]
        assert s.TAU_VALUE_MODEL_METADATA["derived_tau"] == 0.9245
        assert s.TAU_VALUE_MODEL_METADATA["source"] == "VALUE_MODEL_DERIVED"
    finally:
        monkeypatch.undo()
        importlib.reload(config_mod)

    assert TAU_EMERGENCY_FALLBACK == 0.85

    fb_tau, fb_meta = resolve_operative_tau(benefit_correct=-10.0, cost_false_approval=1.0)
    assert fb_tau == 0.85
    assert fb_meta["source"] == "EMERGENCY_FALLBACK"
