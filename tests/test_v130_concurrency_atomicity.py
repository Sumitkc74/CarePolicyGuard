import json
import secrets
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.rate_limiter import limiter
from main import app
from scripts import review_concept_queue, review_policy_queue
from scripts.agent_review_queue import BatchRefused, batch_approve

ROOT = Path(__file__).resolve().parents[1]
AGENT_REVIEW = ROOT / "app/data/agent_review_v115.json"
CONCEPT_QUEUE = ROOT / "app/data/concept_map/draft_concept_entries.json"
POLICY_QUEUE = ROOT / "app/data/policy_verification_records.json"


def test_save_queue_atomic_preserves_original_on_serialization_failure(tmp_path, monkeypatch):
    concept_file = tmp_path / "draft_concept_entries.json"
    concept_original = '[{"entry_id": "KEEP"}]'
    concept_file.write_text(concept_original, encoding="utf-8")
    monkeypatch.setattr(review_concept_queue, "QUEUE_FILE", concept_file)

    with pytest.raises(TypeError):
        review_concept_queue.save_queue([{"bad": object()}])
    assert concept_file.read_text(encoding="utf-8") == concept_original
    assert list(tmp_path.glob("*.tmp")) == []

    policy_file = tmp_path / "policy_verification_records.json"
    policy_original = '[{"criterion_code": "KEEP"}]'
    policy_file.write_text(policy_original, encoding="utf-8")

    with pytest.raises(TypeError):
        review_policy_queue.save_queue([{"bad": object()}], queue_path=policy_file)
    assert policy_file.read_text(encoding="utf-8") == policy_original
    assert list(tmp_path.glob("*.tmp")) == []


def test_concurrent_failed_logins_lockout_and_no_500():
    limiter.reset_all()
    uname = f"v130_conc_{secrets.token_hex(4)}@scratch.local"
    client = TestClient(app)

    def _attempt(_idx: int) -> int:
        return client.post("/api/v1/auth/login", json={"username": uname, "password": "WrongPassword!1"}).status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        statuses = list(pool.map(_attempt, range(8)))

    assert all(code in (401, 429) for code in statuses), f"Unexpected status codes: {statuses}"
    assert statuses.count(401) == 5 and statuses.count(429) == 3, f"Expected 5x401 and 3x429, got {statuses}"


def test_batch_approve_refuses_partial_update_atomically(tmp_path):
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
    before_bytes = (data_dir / "policy_verification_records.json").read_bytes()

    with pytest.raises(BatchRefused):
        batch_approve(
            data_dir,
            packets,
            "policy",
            [low_policy, "NONEXISTENT-CRIT-V130"],
            "Dr. Scratch Reviewer",
            "Verify atomic refusal",
            apply=True,
        )

    assert (data_dir / "policy_verification_records.json").read_bytes() == before_bytes
