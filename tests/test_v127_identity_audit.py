import json
import shutil
from pathlib import Path

import pytest

from scripts.agent_review_queue import BatchRefused, batch_approve

ROOT = Path(__file__).resolve().parents[1]
AGENT_REVIEW = ROOT / "app/data/agent_review_v115.json"
CONCEPT_QUEUE = ROOT / "app/data/concept_map/draft_concept_entries.json"
POLICY_QUEUE = ROOT / "app/data/policy_verification_records.json"
BENCH_ARTIFACT = ROOT / "app/data/benchmarks/agentic_v112_pre_6732f50_three_mode_run.json"


def test_batch_approve_disambiguated_policy_id_raises_batch_refused_not_keyerror(tmp_path):
    # Copy app/data essentials into scratch root
    data_dir = tmp_path
    (data_dir / "concept_map").mkdir(parents=True, exist_ok=True)
    shutil.copy2(CONCEPT_QUEUE, data_dir / "concept_map/draft_concept_entries.json")
    shutil.copy2(POLICY_QUEUE, data_dir / "policy_verification_records.json")
    if (ROOT / "app/data/policy_reconciliation_v114.json").is_file():
        shutil.copy2(ROOT / "app/data/policy_reconciliation_v114.json", data_dir / "policy_reconciliation_v114.json")
    if (ROOT / "app/data/policies_extended").is_dir():
        shutil.copytree(ROOT / "app/data/policies_extended", data_dir / "policies_extended")

    packets = json.loads(AGENT_REVIEW.read_text(encoding="utf-8"))["packets"]

    # Previously raised KeyError('NCD-240.4/CRIT-CPAP-01') because targets was keyed by criterion_code.
    # Now resolves by (policy_id, criterion_code) and fails closed with BatchRefused (HIGH risk, not LOW).
    with pytest.raises(BatchRefused):
        batch_approve(
            data_dir,
            packets,
            "policy",
            ["NCD-240.4/CRIT-CPAP-01"],
            "Dr. Scratch Reviewer",
            "Verify fail-closed BatchRefused",
            apply=False,
        )


def test_identity_uniqueness_across_queues_packets_and_benchmark():
    concept = json.loads(CONCEPT_QUEUE.read_text(encoding="utf-8"))
    policy = json.loads(POLICY_QUEUE.read_text(encoding="utf-8"))
    review = json.loads(AGENT_REVIEW.read_text(encoding="utf-8"))
    bench = json.loads(BENCH_ARTIFACT.read_text(encoding="utf-8"))

    assert len({x["entry_id"] for x in concept}) == len(concept) == 126
    assert len({x["concept_id"] for x in concept}) == len(concept) == 126
    assert len({(x["policy_id"], x["criterion_code"]) for x in policy}) == len(policy) == 183

    packets = review["packets"]
    assert len({(p["queue"], p["item_id"]) for p in packets}) == len(packets) == 309
    low = [p for p in packets if p["risk"] == "LOW"]
    assert len({p["item_id"] for p in low}) == len(low) == 15

    for arm in ("deterministic_run", "declarative_run", "declarative_131_run", "agentic_run"):
        cases = bench[arm].get("cases", bench[arm].get("results", []))
        vids = [c.get("vignette_id") or c.get("case_id") for c in cases]
        assert len(set(vids)) == len(vids) == 84
