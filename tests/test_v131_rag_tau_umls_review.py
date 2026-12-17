"""
v131 Behaviour Tests: Grounded RAG, Value-Oriented Tau, Concept Map vs UMLS, and Web Human-Review UI.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.agents.llm_proposer import LLMProposalAgent, LLMProposedSpan
from app.core.concept_map import get_concept_map
from app.core.config import settings
from app.core.llm_judge import ClinicalEquivalenceJudge
from app.core.security import UserRole, create_access_token, get_password_hash
from app.core.tau_value_model import (
    TauValueParameters,
    derive_tau_from_value_model,
    resolve_operative_tau,
)
from app.db.models import CredentialingAuditLog, User
from app.db.session import SessionLocal
from app.services.grounded_rag import validate_grounded_citations
from app.services.hybrid_retriever import HybridPolicyRetriever, validate_vector_store
from main import app


def test_vector_store_validates_and_fails_closed_on_stale_store():
    retriever = HybridPolicyRetriever(use_declarative_only=False)
    valid_res = validate_vector_store(expected_chunks=retriever.chunks)
    assert valid_res["valid"] is True
    assert valid_res["status"] == "VALID"
    assert valid_res["dimension"] == 768
    assert valid_res["chunk_count"] == len(retriever.chunks)
    assert valid_res["manifest_sha256"]

    stale_chunks = [dict(retriever.chunks[0], content="TAMPERED_POLICY_CONTENT")] + retriever.chunks[1:]
    stale_res = validate_vector_store(expected_chunks=stale_chunks)
    assert stale_res["valid"] is False
    assert stale_res["status"] == "STORE_INVALID"
    assert stale_res["errors"]


def test_grounded_rag_prompt_and_citation_validation_fail_closed():
    chunks = [
        {
            "chunk_id": "NCD-20.4::Criterion: CRIT-ICD-01",
            "policy_id": "NCD-20.4",
            "section": "Criterion: CRIT-ICD-01",
            "rerank_score": 0.0321,
            "content": "LVEF <= 35% with NYHA Class II or III heart failure.",
        }
    ]
    note = "Patient has ischemic cardiomyopathy with LVEF 30% and NYHA class III symptoms."
    prompt = LLMProposalAgent.build_prompt(
        ehr_text=note,
        ccode="CRIT-ICD-01",
        cname="LVEF <= 35%",
        cdesc="LVEF <= 35%",
        ctype="THRESHOLD",
        is_excl=False,
        retrieved_chunks=chunks,
    )
    assert "NCD-20.4::Criterion: CRIT-ICD-01" in prompt
    assert "cited_chunk_ids" in prompt

    judge = ClinicalEquivalenceJudge()
    j_prompt = judge.build_criterion_prompt(
        criterion={"criterion_code": "CRIT-ICD-01", "name": "LVEF <= 35%", "description": "LVEF <= 35%"},
        note_text=note,
        retrieved_chunks=chunks,
    )
    assert "NCD-20.4::Criterion: CRIT-ICD-01" in j_prompt

    # Uncited fails closed
    uncited = validate_grounded_citations([], [chunks[0]["chunk_id"]], "LVEF 30%", note)
    assert uncited.valid is False
    assert uncited.failure_code == "UNCITED_POLICY_CLAIM"

    # Unknown chunk ID fails closed
    unknown = validate_grounded_citations(["NCD-99.9::FAKE"], [chunks[0]["chunk_id"]], "LVEF 30%", note)
    assert unknown.valid is False
    assert unknown.failure_code == "UNKNOWN_CHUNK_ID"

    # Valid chunk ID + verbatim note span passes
    ok = validate_grounded_citations([chunks[0]["chunk_id"]], [chunks[0]["chunk_id"]], "LVEF 30%", note)
    assert ok.valid is True

    # Proposer gate rejects missing citation when allowed_chunk_ids is active
    span = LLMProposedSpan(
        criterion_code="CRIT-ICD-01",
        proposed_status="MET",
        claimed_text="LVEF 30%",
        char_start=note.index("LVEF 30%"),
        char_end=note.index("LVEF 30%") + len("LVEF 30%"),
        cited_chunk_ids=[],
    )
    gate_res = LLMProposalAgent.evaluate_proposal_through_gates(
        proposal=span,
        sanitized_ehr=note,
        criterion={"criterion_code": "CRIT-ICD-01", "name": "LVEF <= 35%"},
        allowed_chunk_ids=[chunks[0]["chunk_id"]],
    )
    assert gate_res.passed is False
    assert gate_res.failing_gate == "GATE_RAG_CITATION"


def test_normal_policy_id_path_retrieves_grounded_chunks():
    retriever = HybridPolicyRetriever(use_declarative_only=False)
    res = retriever.retrieve_grounded_chunks(
        "Patient with ischemic cardiomyopathy, LVEF 25%, NYHA class III, on GDMT for 4 months.",
        policy_id="NCD-20.4",
        top_k=5,
        fail_closed=True,
    )
    assert res["status"] == "OK"
    assert len(res["chunks"]) > 0
    for ch in res["chunks"]:
        assert ch["policy_id"] == "NCD-20.4"
        assert "chunk_id" in ch and "rerank_score" in ch and "dense_score" in ch and "bm25_score" in ch


def test_tau_value_model_derives_from_costs_and_recomputes():
    default_derived = derive_tau_from_value_model(TauValueParameters())
    assert default_derived["v2_used"] is False
    assert default_derived["validation_status"] == "dev-derived, not independently validated"
    assert default_derived["dev_evaluation"]["false_approvals"] == 0
    assert default_derived["platt_calibration"]["calibrated_oof_ece"] < default_derived["platt_calibration"]["uncalibrated_ece"]
    assert default_derived["artifact_hash"]

    higher_cost_tau, _ = resolve_operative_tau(cost_false_approval=25.0, cost_deferral=0.10)
    lower_cost_tau, _ = resolve_operative_tau(cost_false_approval=5.0, cost_deferral=0.50)
    assert higher_cost_tau > lower_cost_tau
    assert settings.TAU_VALUE_MODEL_METADATA["derived_tau"] == default_derived["derived_tau"]


def test_concept_map_order_and_offline_attestation():
    cmap = get_concept_map()
    is_eq, reason = cmap.verify_equivalence("prostate cancer", "prostate adenocarcinoma")
    assert is_eq is True
    assert reason.startswith("EQUIVALENCE_CONFIRMED")


def _seed_user(username: str, role: str) -> str:
    with SessionLocal() as db:
        u = db.query(User).filter(User.username == username).first()
        if not u:
            u = User(
                username=username,
                email=username,
                hashed_password=get_password_hash("TestPass!2026"),
                role=role,
                full_name=username,
                is_active=True,
                is_verified_medical_pro=True,
            )
            db.add(u)
            db.commit()
    return create_access_token({"sub": username, "role": role})


def test_web_review_api_rbac_disambiguation_decisions_and_batch(tmp_path: Path, monkeypatch):
    import shutil

    # Copy real queues into isolated scratch directory (never mutate real app/data queues)
    src_data = Path("app/data")
    shutil.copytree(src_data / "concept_map", tmp_path / "concept_map")
    shutil.copytree(src_data / "policies_extended", tmp_path / "policies_extended")
    shutil.copy2(src_data / "policy_verification_records.json", tmp_path / "policy_verification_records.json")
    shutil.copy2(src_data / "agent_review_v115.json", tmp_path / "agent_review_v115.json")

    packets_obj = json.loads((tmp_path / "agent_review_v115.json").read_text(encoding="utf-8"))
    low_pkt = next(
        p for p in packets_obj["packets"]
        if p.get("risk") == "LOW" and p.get("recommendation") == "ACCEPT_CANDIDATE"
    )
    policy_rows = json.loads((tmp_path / "policy_verification_records.json").read_text(encoding="utf-8"))
    for r in policy_rows:
        if r.get("criterion_code") == low_pkt["criterion_code"] and r.get("policy_id") == low_pkt["policy_id"]:
            r.update(status="PENDING_HUMAN_REVIEW", reviewer_decision=None, reviewed_by=None, reviewed_at=None, reviewer_notes=None)
    (tmp_path / "policy_verification_records.json").write_text(json.dumps(policy_rows), encoding="utf-8")
    # Queue is 0 blocked after v140; synthesize a FAIL row in scratch only.
    fail_row = next(r for r in policy_rows if r.get("criterion_code") != low_pkt["criterion_code"])
    fail_row.update(status="PENDING_HUMAN_REVIEW", verbatim_check="FAIL",
                    reviewer_decision=None, reviewed_by=None, reviewed_at=None, reviewer_notes=None)
    (tmp_path / "policy_verification_records.json").write_text(json.dumps(policy_rows), encoding="utf-8")
    low_id = low_pkt["item_id"]
    low_pol = low_pkt["policy_id"]
    low_queue = low_pkt["queue"]
    fail_id = fail_row["criterion_code"]
    fail_pol = fail_row["policy_id"]
    fail_queue = "policy"

    monkeypatch.setenv("CAREPOLICYGUARD_REVIEW_QUEUE_DIR", str(tmp_path))

    clinician_tok = _seed_user("v131_clinician@hospital.org", UserRole.CLINICIAN.value)
    auditor_tok = _seed_user("v131_auditor@cms.gov", UserRole.AUDITOR.value)
    client = TestClient(app)

    # 1. Access denial for Clinician & unauthenticated
    assert client.get("/api/v1/admin/review/queues").status_code == 401
    assert client.get(
        "/api/v1/admin/review/queues",
        headers={"Authorization": f"Bearer {clinician_tok}"},
    ).status_code == 403

    # 2. Auditor lists & filters (126 concept, 183 policy, 309 agent packets)
    res = client.get(
        f"/api/v1/admin/review/queues?tab={low_queue}&risk=LOW&recommendation=ACCEPT_CANDIDATE",
        headers={"Authorization": f"Bearer {auditor_tok}"},
    )
    assert res.status_code == 200
    counts = res.json()["counts"]
    assert counts["concept"] == 126
    assert counts["policy"] == 183
    assert counts["agent_packets"] == 309
    assert res.json()["total_filtered"] >= 1
    assert any(r["item_id"] == low_id for r in res.json()["items"])

    # 3. Duplicate CPAP disambiguation by policy_id + criterion_code
    ambig = client.get(
        "/api/v1/admin/review/detail?tab=policy&item_id=CRIT-CPAP-01",
        headers={"Authorization": f"Bearer {auditor_tok}"},
    )
    assert ambig.status_code == 409
    disambig = client.get(
        "/api/v1/admin/review/detail?tab=policy&item_id=CRIT-CPAP-01&policy_id=NCD-240.4",
        headers={"Authorization": f"Bearer {auditor_tok}"},
    )
    assert disambig.status_code == 200
    assert disambig.json()["policy_id"] == "NCD-240.4"

    # 4. FAIL / NO_DOCUMENT approval blocked
    fail_resp = client.post(
        "/api/v1/admin/review/decide",
        headers={"Authorization": f"Bearer {auditor_tok}"},
        json={"tab": fail_queue, "item_id": fail_id, "policy_id": fail_pol, "decision": "ACCEPT", "notes": "Trying"},
    )
    assert fail_resp.status_code == 400

    # 5. Batch dry-run + atomic apply for LOW ACCEPT_CANDIDATE, and atomic refusal for HIGH/FAIL
    bad_batch = client.post(
        "/api/v1/admin/review/batch-approve",
        headers={"Authorization": f"Bearer {auditor_tok}"},
        json={"queue": low_queue, "ids": [low_id, fail_id], "notes": "Audit", "dry_run": True},
    )
    assert bad_batch.status_code == 400

    dry = client.post(
        "/api/v1/admin/review/batch-approve",
        headers={"Authorization": f"Bearer {auditor_tok}"},
        json={"queue": low_queue, "ids": [low_id], "notes": "Sample audited", "dry_run": True},
    )
    assert dry.status_code == 200
    assert dry.json()["dry_run"] is True and dry.json()["validated"] == 1 and dry.json()["applied"] == 0

    apply_res = client.post(
        "/api/v1/admin/review/batch-approve",
        headers={"Authorization": f"Bearer {auditor_tok}"},
        json={"queue": low_queue, "ids": [low_id], "notes": "Sample audited", "dry_run": False},
    )
    assert apply_res.status_code == 200
    assert apply_res.json()["applied"] == 1

    # 6. Overwrite without confirm refused; overwrite with confirm + rationale succeeds
    no_ov = client.post(
        "/api/v1/admin/review/decide",
        headers={"Authorization": f"Bearer {auditor_tok}"},
        json={"tab": low_queue, "item_id": low_id, "policy_id": low_pol, "decision": "REJECT", "notes": "Change"},
    )
    assert no_ov.status_code == 400

    yes_ov = client.post(
        "/api/v1/admin/review/decide",
        headers={"Authorization": f"Bearer {auditor_tok}"},
        json={
            "tab": low_queue,
            "item_id": low_id,
            "policy_id": low_pol,
            "decision": "REJECT",
            "notes": "Re-evaluated",
            "confirm_overwrite": True,
            "overwrite_rationale": "Superseded by explicit policy criterion",
        },
    )
    assert yes_ov.status_code == 200
    assert yes_ov.json()["reviewer"] == "v131_auditor@cms.gov"

    with SessionLocal() as db:
        logs = db.query(CredentialingAuditLog).filter(
            CredentialingAuditLog.actor_username == "v131_auditor@cms.gov"
        ).all()
        assert len(logs) >= 2
