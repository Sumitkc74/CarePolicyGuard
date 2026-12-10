import json

import pytest

from app.services.legacy_benchmark_store import load_latest_legacy_run, save_legacy_run


def payload(acc):
    return {"dataset_size": 10, "configs": [{"config_name": "Config A", "accuracy": acc, "metric_provenance": "live Ollama qwen2.5:3b"}]}


def test_versioned_runs_keep_history_and_latest(tmp_path):
    first = save_legacy_run(payload(0.6), tmp_path)
    second = save_legacy_run(payload(0.7), tmp_path)
    assert first != second and first.exists() and second.exists()
    assert (tmp_path / "legacy_latest.json").exists()
    assert load_latest_legacy_run(tmp_path)["configs"][0]["accuracy"] == 0.7


def test_simulated_and_malformed_are_rejected(tmp_path):
    with pytest.raises(ValueError):
        save_legacy_run({"configs": [{"metric_provenance": "simulated fallback"}]}, tmp_path)
    (tmp_path / "legacy_latest.json").write_text(json.dumps("repr text"))
    assert load_latest_legacy_run(tmp_path) is None
