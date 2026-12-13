import json
import secrets
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.security import create_access_token, get_password_hash
from app.db.models import User
from app.db.session import SessionLocal
from app.services.latest_benchmark_report import (
    LatestBenchmarkReportError,
    load_latest_benchmark_report,
)
from main import app
from scripts import review_concept_queue

ROOT = Path(__file__).resolve().parents[1]
CONCEPT_QUEUE = ROOT / "app/data/concept_map/draft_concept_entries.json"


def test_concept_queue_record_review_refuses_empty_notes_and_overwrite(tmp_path, monkeypatch):
    scratch = tmp_path / "draft_concept_entries.json"
    rows = json.loads(CONCEPT_QUEUE.read_text(encoding="utf-8"))
    for r in rows: r.update(status="PENDING_HUMAN_REVIEW", reviewer_decision=None, reviewed_by=None, reviewed_at=None, reviewer_notes=None)
    scratch.write_text(json.dumps(rows), encoding="utf-8")
    monkeypatch.setattr(review_concept_queue, "QUEUE_FILE", scratch)

    items = review_concept_queue.load_queue()
    target_id = items[0]["entry_id"]

    # Empty or whitespace-only notes must fail closed
    with pytest.raises(SystemExit):
        review_concept_queue.record_review(target_id, "ACCEPT", "Dr. Scratch Reviewer", "   ")
    assert next(x for x in review_concept_queue.load_queue() if x["entry_id"] == target_id)["status"] == "PENDING_HUMAN_REVIEW"

    # First valid review succeeds
    review_concept_queue.record_review(target_id, "ACCEPT", "Dr. Scratch Reviewer", "Valid rationale")
    assert next(x for x in review_concept_queue.load_queue() if x["entry_id"] == target_id)["status"] == "ACCEPTED"

    # Re-review without overwrite=True must fail closed
    with pytest.raises(SystemExit):
        review_concept_queue.record_review(target_id, "REJECT", "Dr. Scratch Reviewer", "Attempt silent overwrite")
    assert next(x for x in review_concept_queue.load_queue() if x["entry_id"] == target_id)["status"] == "ACCEPTED"

    # Explicit overwrite=True succeeds
    review_concept_queue.record_review(target_id, "REJECT", "Dr. Scratch Reviewer", "Intentional update", overwrite=True)
    assert next(x for x in review_concept_queue.load_queue() if x["entry_id"] == target_id)["status"] == "REJECTED"

    # Real queue remains untouched
    real_items = json.loads(CONCEPT_QUEUE.read_text(encoding="utf-8"))
    assert len(real_items) == 126
    assert all(x.get("status") == "ACCEPTED" for x in real_items)


def test_concept_queue_load_queue_fails_closed_on_malformed_json(tmp_path, monkeypatch):
    bad = tmp_path / "bad_concept.json"
    bad.write_text("{not-json", encoding="utf-8")
    monkeypatch.setattr(review_concept_queue, "QUEUE_FILE", bad)
    with pytest.raises(ValueError):
        review_concept_queue.load_queue()

    non_list = tmp_path / "obj_concept.json"
    non_list.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(review_concept_queue, "QUEUE_FILE", non_list)
    with pytest.raises(TypeError):
        review_concept_queue.load_queue()


def test_fail_closed_malformed_benchmark_and_missing_run_pdf(tmp_path):
    bad_art = tmp_path / "bad_bench.json"
    bad_art.write_text("{broken", encoding="utf-8")
    with pytest.raises(LatestBenchmarkReportError):
        load_latest_benchmark_report(bad_art)

    db = SessionLocal()
    uname = f"v128_auditor_{secrets.token_hex(4)}@scratch.local"
    db.add(
        User(
            username=uname,
            email=uname,
            hashed_password=get_password_hash("CorrectPass!1234"),
            role="Auditor",
            is_active=True,
            mfa_enabled=False,
            is_verified_medical_pro=True,
            verification_method="NPPES_API_VERIFIED",
        )
    )
    db.commit()
    db.close()

    token = create_access_token({"sub": uname, "role": "Auditor"})
    client = TestClient(app)
    resp = client.get(
        "/api/v1/packet/CASE-NONEXISTENT-V128/pdf?run_id=RUN-MISSING",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404
