import json
import shutil
from pathlib import Path

import pytest

from scripts import review_policy_queue
from scripts.agent_review_queue import BatchRefused, batch_approve

ROOT = Path(__file__).resolve().parents[1]
AGENT_REVIEW = ROOT / "app/data/agent_review_v115.json"
CONCEPT_QUEUE = ROOT / "app/data/concept_map/draft_concept_entries.json"
POLICY_QUEUE = ROOT / "app/data/policy_verification_records.json"


def test_policy_queue_load_queue_fails_closed_on_malformed_and_non_list_json(tmp_path):
    bad = tmp_path / "bad_policy.json"
    bad.write_text("{not-json", encoding="utf-8")
    with pytest.raises(ValueError):
        review_policy_queue.load_queue(bad)

    non_list = tmp_path / "obj_policy.json"
    non_list.write_text("{}", encoding="utf-8")
    with pytest.raises(TypeError):
        review_policy_queue.load_queue(non_list)


def test_policy_queue_record_review_parity_notes_overwrite_and_cpap(tmp_path):
    scratch = tmp_path / "policy_verification_records.json"
    rows = json.loads(POLICY_QUEUE.read_text(encoding="utf-8"))
    for r in rows: r.update(status="PENDING_HUMAN_REVIEW", reviewer_decision=None, reviewed_by=None, reviewed_at=None, reviewer_notes=None)
    scratch.write_text(json.dumps(rows), encoding="utf-8")

    # Empty notes refused
    ok_notes, msg_notes = review_policy_queue.record_review(
        "CRIT-ACDF-01", "APPROVE", "Dr. Scratch Reviewer", "   ", queue_path=scratch
    )
    assert ok_notes is False and "notes" in msg_notes.lower()

    # Valid PASS criterion succeeds once, then refuses silent overwrite
    ok1, _ = review_policy_queue.record_review(
        "CRIT-ACDF-01", "APPROVE", "Dr. Scratch Reviewer", "Valid rationale", queue_path=scratch
    )
    assert ok1 is True
    ok2, msg2 = review_policy_queue.record_review(
        "CRIT-ACDF-01", "REJECT", "Dr. Scratch Reviewer", "Silent overwrite", queue_path=scratch
    )
    assert ok2 is False and "overwrite" in msg2.lower()

    # Duplicate CPAP identity fails closed without policy_id, succeeds with policy_id
    ok_amb, _ = review_policy_queue.record_review(
        "CRIT-CPAP-01", "REJECT", "Dr. Scratch Reviewer", "Ambiguous", queue_path=scratch
    )
    assert ok_amb is False
    ok_ncd, _ = review_policy_queue.record_review(
        "NCD-240.4/CRIT-CPAP-01", "REJECT", "Dr. Scratch Reviewer", "Target NCD-240.4", queue_path=scratch
    )
    assert ok_ncd is True

    # Real queue remains untouched
    real_items = json.loads(POLICY_QUEUE.read_text(encoding="utf-8"))
    assert len(real_items) == 183
    assert sum(x.get("status") == "ACCEPTED" for x in real_items) == 146
    assert sum(x.get("status") == "PENDING_HUMAN_REVIEW" for x in real_items) == 37


def test_agent_review_batch_approve_rejects_malformed_or_non_list_queue_with_batch_refused(tmp_path):
    data_dir = tmp_path
    (data_dir / "concept_map").mkdir(parents=True, exist_ok=True)
    shutil.copy2(CONCEPT_QUEUE, data_dir / "concept_map/draft_concept_entries.json")
    shutil.copy2(POLICY_QUEUE, data_dir / "policy_verification_records.json")
    if (ROOT / "app/data/policy_reconciliation_v114.json").is_file():
        shutil.copy2(ROOT / "app/data/policy_reconciliation_v114.json", data_dir / "policy_reconciliation_v114.json")
    if (ROOT / "app/data/policies_extended").is_dir():
        shutil.copytree(ROOT / "app/data/policies_extended", data_dir / "policies_extended")

    packets = json.loads(AGENT_REVIEW.read_text(encoding="utf-8"))["packets"]
    low_policy = next(p["item_id"] for p in packets if p["queue"] == "policy" and p["risk"] == "LOW")

    for bad_content in ("{}", "{not-json"):
        (data_dir / "policy_verification_records.json").write_text(bad_content, encoding="utf-8")
        with pytest.raises(BatchRefused):
            batch_approve(
                data_dir,
                packets,
                "policy",
                [low_policy],
                "Dr. Scratch Reviewer",
                "Verify malformed queue refusal",
                apply=False,
            )
