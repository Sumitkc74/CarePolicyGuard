import json
import shutil
from pathlib import Path

import pytest

from scripts import review_policy_queue

ROOT = Path(__file__).resolve().parents[1]
POLICY_QUEUE = ROOT / "app/data/policy_verification_records.json"


def test_policy_queue_disambiguates_duplicate_criterion_codes_and_fails_closed(tmp_path):
    scratch = tmp_path / "policy_verification_records.json"
    rows = json.loads(POLICY_QUEUE.read_text(encoding="utf-8"))
    for r in rows: r.update(status="PENDING_HUMAN_REVIEW", reviewer_decision=None, reviewed_by=None, reviewed_at=None, reviewer_notes=None)
    scratch.write_text(json.dumps(rows), encoding="utf-8")

    # Ambiguous criterion_code without policy_id must fail closed
    ok_ambig, msg_ambig = review_policy_queue.record_review(
        "CRIT-CPAP-01",
        "APPROVE",
        "Dr. Scratch Reviewer",
        "Ambiguous check",
        queue_path=scratch,
    )
    assert ok_ambig is False
    assert "ambiguous" in msg_ambig.lower()
    assert "LCD-L33829" in msg_ambig and "NCD-240.4" in msg_ambig

    # Disambiguation via POLICY_ID/CRIT_CODE targets NCD-240.4 specifically
    ok_ncd, _ = review_policy_queue.record_review(
        "NCD-240.4/CRIT-CPAP-01",
        "APPROVE",
        "Dr. Scratch Reviewer",
        "Target NCD-240.4 only",
        queue_path=scratch,
    )
    assert ok_ncd is True

    # Disambiguation via explicit policy_id= targets LCD-L33829 specifically
    ok_lcd, _ = review_policy_queue.record_review(
        "CRIT-CPAP-02",
        "REJECT",
        "Dr. Scratch Reviewer",
        "Target LCD-L33829 only",
        queue_path=scratch,
        policy_id="LCD-L33829",
    )
    assert ok_lcd is True

    items = review_policy_queue.load_queue(scratch)
    by_key = {(x["policy_id"], x["criterion_code"]): x for x in items}
    assert by_key[("NCD-240.4", "CRIT-CPAP-01")]["status"] == "ACCEPTED"
    assert by_key[("LCD-L33829", "CRIT-CPAP-01")]["status"] == "PENDING_HUMAN_REVIEW"
    assert by_key[("LCD-L33829", "CRIT-CPAP-02")]["status"] == "REJECTED"
    assert by_key[("NCD-240.4", "CRIT-CPAP-02")]["status"] == "PENDING_HUMAN_REVIEW"

    # Real queue remains untouched
    real_items = json.loads(POLICY_QUEUE.read_text(encoding="utf-8"))
    assert len(real_items) == 183
    assert sum(x.get("status") == "ACCEPTED" for x in real_items) == 159
    assert sum(x.get("status") == "PENDING_HUMAN_REVIEW" for x in real_items) == 24


def test_show_criterion_respects_policy_id_and_fails_closed_on_ambiguity(tmp_path, capsys):
    scratch = tmp_path / "policy_verification_records.json"
    shutil.copy2(POLICY_QUEUE, scratch)

    with pytest.raises(SystemExit):
        review_policy_queue.show_criterion("CRIT-CPAP-01", queue_path=scratch)
    assert "ambiguous" in capsys.readouterr().out.lower()

    review_policy_queue.show_criterion("CRIT-CPAP-01", queue_path=scratch, policy_id="NCD-240.4")
    out = capsys.readouterr().out
    assert "Policy ID:           NCD-240.4" in out
