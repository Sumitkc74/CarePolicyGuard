"""External-review fixes: ownership, replay binding, batch auth/webhook,
simulated PAS/submission status, README claims, external-bench reporting."""
import hashlib
import json
import secrets
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from main import app
from tests.operator_headers import operator_headers

client = TestClient(app)
ROOT = Path(__file__).resolve().parent.parent
NOTE = ("68-year-old male ischemic cardiomyopathy, LVEF 28%, NYHA II, "
        "GDMT over 6 months, MI over 3 years ago, no shock.")


def test_ownerless_case_not_readable_and_substring_signer_rejected():
    from app.api.deps import verify_case_record_access
    user = SimpleNamespace(id=99, username="dr.smith", email="dr.smith@x.med",
                           role="Clinician", npi_number=None)
    ownerless = SimpleNamespace(user_id=None, assigned_to_user_id=None,
                                signed_by=None, signer_npi=None, signer_user_id=None)
    with pytest.raises(HTTPException) as e:
        verify_case_record_access("CASE1", ownerless, user, db=None)
    assert e.value.status_code == 404
    substring = SimpleNamespace(user_id=7, assigned_to_user_id=None,
                                signed_by="dr.smithson, MD", signer_npi=None,
                                signer_user_id=None)
    with pytest.raises(HTTPException):
        verify_case_record_access("CASE2", substring, user, db=None)
    exact = SimpleNamespace(user_id=7, assigned_to_user_id=None,
                            signed_by="dr.smith, MD", signer_npi=None,
                            signer_user_id=None)
    assert verify_case_record_access("CASE3", exact, user, db=None) is exact
    by_id = SimpleNamespace(user_id=7, assigned_to_user_id=None,
                            signed_by="someone else", signer_npi=None,
                            signer_user_id=99)
    assert verify_case_record_access("CASE4", by_id, user, db=None) is by_id


def test_replay_bound_to_caller_and_payload():
    from app.core.idempotency import idempotency_engine
    idempotency_engine.clear()
    key = f"adj:1:{secrets.token_hex(4)}"
    idempotency_engine.store_result(key, {"a": 1}, payload_hash="hash-a")
    assert idempotency_engine.get_existing(key, payload_hash="hash-a")[0] == {"a": 1}
    with pytest.raises(ValueError):
        idempotency_engine.get_existing(key, payload_hash="hash-b")
    # Different caller scope never sees the record.
    assert idempotency_engine.get_existing(key.replace("adj:1:", "adj:2:"),
                                           payload_hash="hash-a") is None
    idempotency_engine.clear()


def test_anonymous_adjudication_production_rejected(monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", False)
    r = client.post("/api/v1/adjudicate",
                    json={"patient_id": "PT-1", "policy_id": "NCD-20.4",
                          "ehr_narrative": NOTE})
    assert r.status_code == 401


def test_batch_requires_operator_and_approved_webhook(monkeypatch):
    payload = {"items": [{"patient_id": "PT-1", "policy_id": "NCD-20.4",
                          "clinical_narrative": NOTE}]}
    assert client.post("/api/v1/adjudicate/batch", json=payload).status_code in (401, 403)
    demo = operator_headers(is_demo_user=True)
    assert client.post("/api/v1/adjudicate/batch", json=payload,
                       headers=demo).status_code == 403
    bad_hook = dict(payload, webhook_url="https://evil.example.com/hook")
    r = client.post("/api/v1/adjudicate/batch", json=bad_hook,
                    headers=operator_headers())
    assert r.status_code == 400


def test_webhook_ssrf_guard():
    from app.services.webhook_service import WebhookService
    for url in ("http://example.com/hook", "https://127.0.0.1/hook",
                "https://10.0.0.5/hook", "https://169.254.169.254/latest",
                "https://localhost/hook", "https://svc.internal/hook"):
        assert WebhookService.dispatch_webhook(url, {"x": 1}) is False


def test_pas_simulated_no_auth_reference():
    r = client.post("/api/v1/pas/submit", json={
        "resourceType": "Claim", "use": "preauthorization",
        "patient": {"reference": "Patient/PT-1"},
        "provider": {"reference": "Practitioner/example"},
        "item": [{"sequence": 1, "productOrService": {
            "coding": [{"code": "33249"}], "text": "ICD"}}],
        "supportingInfo": [{"valueString": NOTE}],
    }, headers=operator_headers())
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["preAuthRef"] is None
    assert data["adjudication_summary"]["simulated"] is True
    assert data["adjudication_summary"]["payer_action"] is None


def test_readme_no_overclaims():
    # README is now a concise summary; the detailed benchmark tables (with
    # the tau-sweep and exact-span caveats) moved to BENCHMARKS.md. The
    # no-overclaim assertions stay on the README and the caveat pins follow
    # the moved text — neither is weakened.
    text = (ROOT / "README.md").read_text()
    assert "eliminates dangerous false approvals" not in text
    assert "100% Evidence Faithfulness" not in text
    assert "Zero Clawback Risk" not in text
    benchmarks = (ROOT / "BENCHMARKS.md").read_text()
    assert "tau sweep **flat**" in benchmarks
    assert "exact-span" in benchmarks.lower()
    assert "exact-span" in text.lower()


def test_external_bench_reporting_and_frozen_bytes():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "ext_bench", ROOT / "scripts" / "run_external_prior_auth_bench.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    m = mod.metrics([
        {"expected_decision": "DEFERRED_TO_HUMAN", "actual_decision": "APPROVED"},
        {"expected_decision": "DENIED", "actual_decision": "APPROVED"},
        {"expected_decision": "APPROVED", "actual_decision": "DENIED"},
    ])
    assert m["pend_approvals"] == 1 and m["false_approvals"] == 1
    assert m["false_denials"] == 1
    manifest = json.loads((ROOT / "app/data/benchmarks/external_prior_auth_bench_manifest.json").read_text())
    for name, key in (("external_prior_auth_bench_frozen_input.json", "input_sha256"),
                      ("external_prior_auth_bench_gold.json", "gold_sha256")):
        data = (ROOT / "app/data/benchmarks" / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == manifest[key]
    assert manifest["exact_vs_mapped"] == {"exact_id": 36, "jurisdiction_mapped": 42}
    assert "policy_catalog_sha256_at_freeze_check" in manifest
    attrs = (ROOT / ".gitattributes").read_text()
    assert "external_prior_auth_bench_frozen_input.json binary" in attrs
    src = (ROOT / "scripts/run_external_prior_auth_bench.py").read_text()
    assert "LOCAL_LLM_JUDGE_MODEL" in src and "snapshot_hashes" in src
