import json
import shutil
from pathlib import Path

from scripts import review_concept_queue, review_policy_queue

ROOT = Path(__file__).resolve().parents[1]
CONCEPT_QUEUE = ROOT / "app/data/concept_map/draft_concept_entries.json"
POLICY_QUEUE = ROOT / "app/data/policy_verification_records.json"
AGENT_REVIEW = ROOT / "app/data/agent_review_v115.json"
V78_REPORT = ROOT / "docs/agentic_v78_delivery_report.md"
V78_ARTIFACT = ROOT / "app/data/benchmarks/agentic_v78_three_mode_run.json"


def test_concept_queue_load_filter_and_scratch_record_decision(tmp_path, monkeypatch, capsys):
    scratch = tmp_path / "draft_concept_entries.json"
    rows = json.loads(CONCEPT_QUEUE.read_text(encoding="utf-8"))
    for r in rows: r.update(status="PENDING_HUMAN_REVIEW", reviewer_decision=None, reviewed_by=None, reviewed_at=None, reviewer_notes=None)
    # CRIT-CCTA-01-TECH is verbatim PASS since the Dec 15, 2026 rewrite;
    # flip it on the scratch copy to keep FAIL-gate coverage.
    for r in rows:
        if r["criterion_code"] == "CRIT-CCTA-01-TECH": r["verbatim_check"] = "FAIL"
    scratch.write_text(json.dumps(rows), encoding="utf-8")
    monkeypatch.setattr(review_concept_queue, "QUEUE_FILE", scratch)

    items = review_concept_queue.load_queue()
    assert len(items) == 126
    assert all(x.get("status") == "PENDING_HUMAN_REVIEW" for x in items)

    review_concept_queue.list_entries(policy_id="LCD-ESI", status_filter="PENDING_HUMAN_REVIEW")
    out = capsys.readouterr().out
    assert "CONCEPT MAP REVIEW QUEUE" in out

    target_id = items[0]["entry_id"]
    review_concept_queue.record_review(target_id, "ACCEPT", "Dr. Scratch Reviewer", "Scratch readiness check")
    updated = review_concept_queue.load_queue()
    assert next(x for x in updated if x["entry_id"] == target_id)["status"] == "ACCEPTED"

    # Real queue remains untouched
    real_items = json.loads(CONCEPT_QUEUE.read_text(encoding="utf-8"))
    assert len(real_items) == 126
    assert all(x.get("status") == "ACCEPTED" for x in real_items)


def test_policy_queue_load_filter_and_scratch_record_decision(tmp_path, capsys):
    scratch = tmp_path / "policy_verification_records.json"
    rows = json.loads(POLICY_QUEUE.read_text(encoding="utf-8"))
    for r in rows: r.update(status="PENDING_HUMAN_REVIEW", reviewer_decision=None, reviewed_by=None, reviewed_at=None, reviewer_notes=None)
    # CRIT-CCTA-01-TECH is verbatim PASS since the Dec 15, 2026 rewrite;
    # flip it on the scratch copy to keep FAIL-gate coverage.
    for r in rows:
        if r["criterion_code"] == "CRIT-CCTA-01-TECH": r["verbatim_check"] = "FAIL"
    scratch.write_text(json.dumps(rows), encoding="utf-8")

    items = review_policy_queue.load_queue(scratch)
    assert len(items) == 183
    assert all(x.get("status") == "PENDING_HUMAN_REVIEW" for x in items)

    review_policy_queue.list_entries(policy_id="NCD-20.4", status_filter="PENDING_HUMAN_REVIEW", queue_path=scratch)
    out = capsys.readouterr().out
    assert "POLICY VERIFICATION REVIEW QUEUE" in out

    # FAIL verbatim check remains blocked from approval
    ok_fail, msg_fail = review_policy_queue.record_review(
        "CRIT-CCTA-01-TECH", "APPROVE", "Dr. Scratch Reviewer", "Should block", queue_path=scratch
    )
    assert ok_fail is False and "verbatim check" in msg_fail.lower()

    # Valid PASS criterion can be recorded on scratch copy
    pass_item = next(x for x in items if x.get("verbatim_check") == "PASS")
    ok_pass, _ = review_policy_queue.record_review(
        pass_item["criterion_code"],
        "APPROVE",
        "Dr. Scratch Reviewer",
        "Scratch readiness check",
        queue_path=scratch,
    )
    assert ok_pass is True
    updated = review_policy_queue.load_queue(scratch)
    assert next(x for x in updated if x["criterion_code"] == pass_item["criterion_code"])["status"] == "ACCEPTED"

    # Real queue remains untouched
    real_items = json.loads(POLICY_QUEUE.read_text(encoding="utf-8"))
    assert len(real_items) == 183
    assert sum(x.get("status") == "ACCEPTED" for x in real_items) == 183
    assert sum(x.get("status") == "PENDING_HUMAN_REVIEW" for x in real_items) == 0


def test_agent_review_packets_match_queues_and_separate_low_candidates():
    review = json.loads(AGENT_REVIEW.read_text(encoding="utf-8"))
    concept = json.loads(CONCEPT_QUEUE.read_text(encoding="utf-8"))
    policy = json.loads(POLICY_QUEUE.read_text(encoding="utf-8"))

    packets = review["packets"]
    assert len(packets) == 309
    assert all(p.get("human_decision") is None for p in packets)

    c_pkts = [p for p in packets if p["queue"] == "concept"]
    p_pkts = [p for p in packets if p["queue"] == "policy"]
    assert len(c_pkts) == 126
    assert len(p_pkts) == 183
    assert {p["item_id"] for p in c_pkts} == {x["entry_id"] for x in concept}
    assert {(p["policy_id"], p["criterion_code"]) for p in p_pkts} == {
        (x["policy_id"], x["criterion_code"]) for x in policy
    }

    low = [p for p in packets if p["risk"] == "LOW"]
    non_low = [p for p in packets if p["risk"] != "LOW"]
    assert len(low) == 27  # 15 original + 12 new-policy packets Dec 15-16, 2026
    assert len(non_low) == 282
    assert all(p["recommendation"] == "ACCEPT_CANDIDATE" for p in low)
    assert all(p["recommendation"] == "UNRESOLVED" for p in non_low)


def test_v78_report_corrections_match_primary_artifact():
    text = V78_REPORT.read_text(encoding="utf-8")
    art = json.loads(V78_ARTIFACT.read_text(encoding="utf-8"))
    assert "[v124 Correction:" in text
    assert "esophageal adenocarcinoma" in text
    assert "CRIT-KYPHO-02" in text
    assert art["agentic_run"]["guard_cost_audit"]["concession_arm_count"] == 2
    assert "**2** (0 / 2)" in text
