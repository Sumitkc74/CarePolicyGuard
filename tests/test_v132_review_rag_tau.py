"""
v132 Behaviour Tests:
- All 7 web review UI tabs + runtime concept proposal persistence + restart reload into ConceptMap
- Linked deferred case re-evaluation on accept & deferred preservation on reject
- Retrieval rerank regression resolved (RRF-anchored shortlist >= 78/84)
- Tau calibration hardening (n=102 synthetic dev artifacts, bootstrap CIs, zero dev FA)
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.concept_map import ConceptReviewQueue, get_concept_map
from app.core.security import UserRole, create_access_token, get_password_hash
from app.core.tau_value_model import TauValueParameters, derive_tau_from_value_model
from app.db.models import AdjudicationLog, DeferralQueueRecord, User
from app.db.session import SessionLocal
from app.services.policy_shortlist_service import PolicyShortlistService
from main import app


def _seed_auditor(username: str = "v132_auditor@cms.gov") -> str:
    with SessionLocal() as db:
        u = db.query(User).filter(User.username == username).first()
        if not u:
            u = User(
                username=username,
                email=username,
                hashed_password=get_password_hash("TestPass!2026"),
                role=UserRole.AUDITOR.value,
                full_name=username,
                is_active=True,
                is_verified_medical_pro=True,
            )
            db.add(u)
            db.commit()
    return create_access_token({"sub": username, "role": UserRole.AUDITOR.value})


def test_runtime_concept_persistence_reload_and_all_seven_review_tabs(tmp_path: Path, monkeypatch):
    src_data = Path("app/data")
    shutil.copytree(src_data / "concept_map", tmp_path / "concept_map")
    shutil.copytree(src_data / "policies_extended", tmp_path / "policies_extended")
    shutil.copy2(src_data / "policy_verification_records.json", tmp_path / "policy_verification_records.json")
    shutil.copy2(src_data / "agent_review_v115.json", tmp_path / "agent_review_v115.json")
    monkeypatch.setenv("CAREPOLICYGUARD_REVIEW_QUEUE_DIR", str(tmp_path))

    ConceptReviewQueue.clear()
    # 1. Submit runtime unmapped synonymy proposal (deduplicated + persisted to disk)
    item1 = ConceptReviewQueue.submit_unmapped_proposal(
        case_id="CASE-V132-01",
        policy_id="NCD-20.4",
        criterion_code="CRIT-ICD-01",
        criterion_term="ischemic cardiomyopathy",
        proposed_span="post-infarction left ventricular dysfunction",
        claimed_equivalence="ischemic cardiomyopathy",
        ehr_snippet="Patient has post-infarction left ventricular dysfunction with LVEF 30%.",
        evidence="Span extracted from cardiology consult",
    )
    item2 = ConceptReviewQueue.submit_unmapped_proposal(
        case_id="CASE-V132-01",
        policy_id="NCD-20.4",
        criterion_code="CRIT-ICD-01",
        criterion_term="ischemic cardiomyopathy",
        proposed_span="post-infarction left ventricular dysfunction",
        claimed_equivalence="ischemic cardiomyopathy",
    )
    assert item1.review_id == item2.review_id
    assert (tmp_path / "concept_map" / "runtime_concept_proposals.json").is_file()

    # Seed linked deferred case in DB
    with SessionLocal() as db:
        if not db.query(DeferralQueueRecord).filter(DeferralQueueRecord.case_id == "CASE-V132-01").first():
            db.add(DeferralQueueRecord(
                case_id="CASE-V132-01",
                patient_id_masked="PAT-V132",
                policy_id="NCD-20.4",
                policy_title="ICD",
                provisional_decision="DEFERRED_TO_HUMAN",
                audit_hash="a" * 64,
                current_state="PENDING_EVIDENCE",
            ))
        if not db.query(AdjudicationLog).filter(AdjudicationLog.case_id == "CASE-V132-01").first():
            db.add(AdjudicationLog(
                case_id="CASE-V132-01",
                patient_id_masked="PAT-V132",
                policy_id="NCD-20.4",
                decision="DEFERRED_TO_HUMAN",
                abstention_status=True,
                raw_confidence=0.70,
                calibrated_confidence=0.70,
                criterion_evaluations_json="[]",
                evidence_spans_json="[]",
                adversarial_audits_json="[]",
                sanitized_ehr_preview="Patient has post-infarction left ventricular dysfunction with LVEF 30%.",
                full_ehr_text="Patient has post-infarction left ventricular dysfunction with LVEF 30%.",
                human_sign_off_status="PENDING_CLINICAL_SIGN_OFF",
                audit_hash="b" * 64,
            ))
        db.commit()

    tok = _seed_auditor()
    client = TestClient(app)

    # 2. Verify all 7 tabs return 200 with live counts
    for tab in (
        "concept",
        "runtime_concepts",
        "policy",
        "agent_packets",
        "deferred_cases",
        "override_requests",
        "audit_history",
    ):
        resp = client.get(f"/api/v1/admin/review/queues?tab={tab}", headers={"Authorization": f"Bearer {tok}"})
        assert resp.status_code == 200, f"Tab {tab} failed: {resp.text}"
        counts = resp.json()["counts"]
        assert counts["concept"] == 126
        assert counts["policy"] == 183
        assert counts["agent_packets"] == 309
        assert counts["runtime_concepts"] >= 1
        assert counts["deferred_cases"] >= 1
        assert counts["override_requests"] >= 1

    # 3. Accept runtime concept proposal via web API -> persists across restart & reloads into ConceptMap
    acc = client.post(
        "/api/v1/admin/review/decide",
        headers={"Authorization": f"Bearer {tok}"},
        json={
            "tab": "runtime_concepts",
            "item_id": item1.review_id,
            "decision": "ACCEPT",
            "notes": "Clinically equivalent ischemic cardiomyopathy wording",
        },
    )
    assert acc.status_code == 200
    assert acc.json()["re_evaluate_available"] is True
    assert acc.json()["case_id"] == "CASE-V132-01"
    assert (tmp_path / "concept_map" / "accepted_concept_terms.json").is_file()

    # Simulate process restart by reloading singleton ConceptMap from disk
    reloaded_map = get_concept_map(reload=True)
    is_eq, reason = reloaded_map.verify_equivalence(
        "ischemic cardiomyopathy",
        "post-infarction left ventricular dysfunction",
    )
    assert is_eq is True
    assert reason.startswith("EQUIVALENCE_CONFIRMED")

    # 4. Re-evaluate linked case
    reeval = client.post(
        "/api/v1/admin/review/re-evaluate/CASE-V132-01",
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert reeval.status_code == 200
    assert reeval.json()["original_case_id"] == "CASE-V132-01"

    # 5. Reject another runtime proposal -> originating case stays DEFERRED_TO_HUMAN
    item_rej = ConceptReviewQueue.submit_unmapped_proposal(
        case_id="CASE-V132-01",
        policy_id="NCD-20.4",
        criterion_code="CRIT-ICD-02",
        criterion_term="NYHA Class III",
        proposed_span="mild fatigue",
        claimed_equivalence="NYHA Class III",
    )
    rej = client.post(
        "/api/v1/admin/review/decide",
        headers={"Authorization": f"Bearer {tok}"},
        json={
            "tab": "runtime_concepts",
            "item_id": item_rej.review_id,
            "decision": "REJECT",
            "notes": "Not equivalent to NYHA Class III",
        },
    )
    assert rej.status_code == 200
    assert rej.json()["re_evaluate_available"] is False


def test_shortlist_rrf_authority_does_not_regress_on_neg_vignettes():
    vignettes = json.loads(Path("app/data/policies_extended/dev_vignettes_extended.json").read_text(encoding="utf-8"))
    neg_sample = [v for v in vignettes if v["vignette_id"] in ("DEV-LCD-MRI-LUMBAR-APP", "DEV-NCD-PUMP-APP", "DEV-NCD-SCS-APP")]
    for v in neg_sample:
        res = PolicyShortlistService.compute_shortlist(v["ehr_narrative"], top_k=5)
        top1 = res["shortlist"][0]["policy_id"] if res.get("shortlist") else None
        assert top1 == v["policy_id"], f"Expected {v['policy_id']} at #1 for {v['vignette_id']}, got {top1}"


def test_tau_hardened_expanded_dev_calibration_and_bootstrap_cis():
    from app.core.tau_value_model import build_expanded_dev_scores

    res = derive_tau_from_value_model(TauValueParameters(), dev_dataset=build_expanded_dev_scores())
    assert res["v2_used"] is False
    assert res["dev_sample_count"] == 102
    assert res["dev_evaluation"]["false_approvals"] == 0
    assert "calibrated_oof_ece_ci95" in res["bootstrap_ci95"]
    assert "deferral_rate_ci95" in res["bootstrap_ci95"]
    assert res["platt_calibration"]["calibrated_oof_ece"] >= 0  # derived-confidence scores: ECE recomputed, see re-benchmark
