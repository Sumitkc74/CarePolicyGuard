"""
Behavior tests for v107 (Milestone Step 2: Close Access / Erasure Gaps).

Written fail-first before Tasks 1-5 fixes:
(i)   test_ephemeral_packet_read_requires_case_access
(ii)  test_human_assessment_write_requires_owner_or_assigned
(iii) test_addendum_replay_binds_authenticated_caller
(iv)  test_erasure_removes_runs_assessments_and_caches
(v)   test_appeal_letter_pdf_with_run_id_exports_selected_run
(vi)  test_delete_audit_log_requires_case_access
"""

import secrets
from datetime import timedelta

from fastapi.testclient import TestClient

from app.core.security import create_access_token, get_password_hash
from app.db.models import (
    AdjudicationLog,
    DeferralQueueRecord,
    EvaluationRun,
    HumanAssessmentRecord,
    User,
)
from app.db.session import SessionLocal
from main import app

client = TestClient(app)

NOTE_RUN_1 = (
    "68-year-old male with ischemic cardiomyopathy and prior MI in 2021. "
    "Transthoracic echocardiogram demonstrates LVEF 25%. "
    "Patient reports NYHA Class III dyspnea. "
    "No cardiogenic shock."
)
ADDENDUM_RUN_2 = (
    "Addendum: Pharmacy records confirm >120 days compliance on guideline-directed medical therapy "
    "(GDMT) including Metoprolol succinate 100mg and Sacubitril/Valsartan 49/51mg."
)


def _create_user(
    role: str = "Clinician",
    *,
    is_verified: bool = True,
    credential_title: str = "MD",
    npi: str = "1234567890",
) -> tuple[dict[str, str], User]:
    db = SessionLocal()
    uname = f"v107_{role.lower()}_{secrets.token_hex(4)}"
    user = User(
        username=uname,
        email=f"{uname}@carepolicyguard.med",
        hashed_password=get_password_hash(secrets.token_hex(16)),
        role=role,
        is_active=True,
        is_verified_medical_pro=is_verified,
        credential_title=credential_title,
        npi_number=npi,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token(
        {"sub": uname, "role": role, "uid": user.id},
        expires_delta=timedelta(minutes=30),
    )
    db.close()
    return {"Authorization": f"Bearer {token}"}, user


def _create_two_run_case(headers: dict[str, str]) -> tuple[str, str, str]:
    r1 = client.post(
        "/api/v1/adjudicate",
        json={
            "patient_id": f"PT-V107-{secrets.token_hex(3)}",
            "policy_id": "NCD-20.4",
            "ehr_narrative": NOTE_RUN_1,
            "cpt_codes": ["33249"],
        },
        headers=headers,
    )
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    case_id = d1["case_id"]
    run_1_id = d1["run_id"]

    r2 = client.post(
        f"/api/v1/packet/{case_id}/addendum",
        json={"addendum_text": ADDENDUM_RUN_2},
        headers=headers,
    )
    assert r2.status_code == 200, r2.text
    run_2_id = r2.json()["updated_adjudication"]["run_id"]
    return case_id, run_1_id, run_2_id


def test_ephemeral_packet_read_requires_case_access() -> None:
    owner_headers, _ = _create_user("Clinician", npi="1111111111")
    other_headers, _ = _create_user("Clinician", npi="2222222222")
    auditor_headers, _ = _create_user("Auditor", is_verified=False)

    r = client.post(
        "/api/v1/adjudicate",
        json={
            "patient_id": f"PT-ZERO-{secrets.token_hex(3)}",
            "patient_name": "Jane Synthetic",
            "policy_id": "NCD-20.4",
            "ehr_narrative": NOTE_RUN_1,
            "cpt_codes": ["33249"],
            "options": {"save_record": False},
        },
        headers=owner_headers,
    )
    assert r.status_code == 200, r.text
    case_id = r.json()["case_id"]

    # Owner reads ephemeral-only case -> 200
    owner_pkt = client.get(f"/api/v1/packet/{case_id}", headers=owner_headers)
    assert owner_pkt.status_code == 200
    assert owner_pkt.json()["case_id"] == case_id

    # Unrelated authenticated clinician -> identical 404 (anti-enumeration)
    other_pkt = client.get(f"/api/v1/packet/{case_id}", headers=other_headers)
    assert other_pkt.status_code == 404, f"Expected 404 for unrelated clinician, got {other_pkt.status_code}"

    other_det = client.get(f"/api/v1/determination/{case_id}", headers=other_headers)
    assert other_det.status_code == 404, f"Expected 404 on /determination for unrelated clinician, got {other_det.status_code}"

    # Auditor -> 200 with redacted patient name
    aud_pkt = client.get(f"/api/v1/packet/{case_id}", headers=auditor_headers)
    assert aud_pkt.status_code == 200
    assert aud_pkt.json()["patient_name"] == "[REDACTED (Auditor Mode)]"


def test_human_assessment_write_requires_owner_or_assigned() -> None:
    owner_headers, _ = _create_user("Clinician", npi="1111111111")
    signer_headers, signer_user = _create_user("Clinician", npi="3333333333")
    assigned_headers, assigned_user = _create_user("Clinician", npi="4444444444")

    case_id, run_1_id, run_2_id = _create_two_run_case(owner_headers)

    # Make signer read-authorized via signed_by on AdjudicationLog (NOT owner/assigned)
    # and record DB-backed DeferralQueueRecord assignment for assigned_user
    db = SessionLocal()
    try:
        log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
        assert log is not None
        log.signed_by = f"{signer_user.username}, MD"
        q_rec = DeferralQueueRecord(
            case_id=case_id,
            patient_id_masked=log.patient_id_masked,
            policy_id="NCD-20.4",
            policy_title="Implantable Automatic Defibrillators",
            provisional_decision="DEFERRED_TO_HUMAN",
            audit_hash=log.audit_hash,
            assigned_to_user_id=assigned_user.id,
        )
        db.add(q_rec)
        db.commit()
    finally:
        db.close()

    payload = {
        "overall_agreement": "AGREE",
        "clinical_rationale": "Verified criteria review.",
        "criterion_assessments": {},
    }

    # Read-authorized signer (not owner/assigned) -> 403
    signer_res = client.post(
        f"/api/v1/adjudication/{case_id}/runs/{run_2_id}/assessment",
        json=payload,
        headers=signer_headers,
    )
    assert signer_res.status_code == 403, f"Expected 403 for read-only signer, got {signer_res.status_code}"

    # Owner -> 200
    owner_res = client.post(
        f"/api/v1/adjudication/{case_id}/runs/{run_1_id}/assessment",
        json=payload,
        headers=owner_headers,
    )
    assert owner_res.status_code == 200, owner_res.text

    # DB-assigned clinician -> 200
    assigned_res = client.post(
        f"/api/v1/adjudication/{case_id}/runs/{run_2_id}/assessment",
        json=payload,
        headers=assigned_headers,
    )
    assert assigned_res.status_code == 200, assigned_res.text


def test_addendum_replay_binds_authenticated_caller() -> None:
    owner_headers, owner_user = _create_user("Clinician", credential_title="MD", npi="5555555555")
    signer_headers, signer_user = _create_user("Clinician", npi="6666666666")

    r1 = client.post(
        "/api/v1/adjudicate",
        json={
            "patient_id": f"PT-ADD-{secrets.token_hex(3)}",
            "policy_id": "NCD-20.4",
            "ehr_narrative": NOTE_RUN_1,
            "cpt_codes": ["33249"],
        },
        headers=owner_headers,
    )
    assert r1.status_code == 200
    case_id = r1.json()["case_id"]

    # Make signer read-authorized via signed_by (not owner/assigned)
    db = SessionLocal()
    try:
        log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
        log.signed_by = f"{signer_user.username}, MD"
        db.commit()
    finally:
        db.close()

    # Read-authorized non-owner posting addendum -> 403
    unauth_add = client.post(
        f"/api/v1/packet/{case_id}/addendum",
        json={"addendum_text": ADDENDUM_RUN_2},
        headers=signer_headers,
    )
    assert unauth_add.status_code == 403, f"Expected 403 for non-owner addendum, got {unauth_add.status_code}"

    # Owner supplies a DIFFERENT clinician_name/NPI in payload -> must NOT attest as that other person
    impersonated_name = "Dr. Impersonator"
    impersonated_npi = "9999999999"
    r2 = client.post(
        f"/api/v1/packet/{case_id}/addendum",
        json={
            "addendum_text": ADDENDUM_RUN_2,
            "clinician_name": impersonated_name,
            "clinician_npi": impersonated_npi,
        },
        headers=owner_headers,
    )
    assert r2.status_code == 200, r2.text
    upd = r2.json()["updated_adjudication"]
    run_2_id = upd["run_id"]
    assert run_2_id == f"RUN-{case_id}-02"

    db = SessionLocal()
    try:
        run_rec = db.query(EvaluationRun).filter(
            EvaluationRun.case_id == case_id,
            EvaluationRun.run_id == run_2_id,
        ).first()
        assert run_rec is not None
        assert run_rec.run_number == 2
        log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
        assert log is not None and log.user_id == owner_user.id
        preview = run_rec.sanitized_ehr_preview or ""
        assert impersonated_name not in preview
        assert impersonated_npi not in preview
        assert owner_user.username in preview
    finally:
        db.close()


def test_erasure_removes_runs_assessments_and_caches() -> None:
    owner_headers, _ = _create_user("Clinician", npi="7777777777")
    case_1, _run_1a, run_1b = _create_two_run_case(owner_headers)
    ha_res = client.post(
        f"/api/v1/adjudication/{case_1}/runs/{run_1b}/assessment",
        json={"overall_agreement": "AGREE", "clinical_rationale": "ok", "criterion_assessments": {}},
        headers=owner_headers,
    )
    assert ha_res.status_code == 200

    # Erase case_1 via DELETE /determination/{case_id} (tombstone retained, evidence deleted)
    del1 = client.delete(f"/api/v1/determination/{case_1}", headers=owner_headers)
    assert del1.status_code == 200

    db = SessionLocal()
    try:
        assert db.query(EvaluationRun).filter(EvaluationRun.case_id == case_1).count() == 0
        assert db.query(HumanAssessmentRecord).filter(HumanAssessmentRecord.case_id == case_1).count() == 0
        log1 = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_1).first()
        assert log1 is not None
        assert log1.submission_status == "ERASED_TOMBSTONE"
        assert log1.full_adjudication_json is None
        assert log1.full_packet_json is None
    finally:
        db.close()

    assert client.get(f"/api/v1/adjudication/{case_1}/runs", headers=owner_headers).json() == []
    assert client.get(f"/api/v1/adjudication/{case_1}/runs/{run_1b}", headers=owner_headers).status_code == 404
    assert client.get(f"/api/v1/adjudication/{case_1}/trace?run_id={run_1b}", headers=owner_headers).status_code == 404
    assert client.get(f"/api/v1/packet/{case_1}/pdf?run_id={run_1b}", headers=owner_headers).status_code == 404

    # Erase case_2 via DELETE /audit-logs/{case_id} (log + runs + assessments deleted)
    case_2, run_2a, _run_2b = _create_two_run_case(owner_headers)
    ha_res2 = client.post(
        f"/api/v1/adjudication/{case_2}/runs/{run_2a}/assessment",
        json={"overall_agreement": "AGREE", "clinical_rationale": "ok", "criterion_assessments": {}},
        headers=owner_headers,
    )
    assert ha_res2.status_code == 200

    del2 = client.delete(f"/api/v1/audit-logs/{case_2}", headers=owner_headers)
    assert del2.status_code == 200

    db = SessionLocal()
    try:
        assert db.query(EvaluationRun).filter(EvaluationRun.case_id == case_2).count() == 0
        assert db.query(HumanAssessmentRecord).filter(HumanAssessmentRecord.case_id == case_2).count() == 0
        assert db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_2).first() is None
    finally:
        db.close()


def test_appeal_letter_pdf_with_run_id_exports_selected_run() -> None:
    owner_headers, _ = _create_user("Clinician", npi="8888888888")
    case_id, _run_1_id, run_2_id = _create_two_run_case(owner_headers)

    # Happy path with run_id
    res2 = client.get(f"/api/v1/packet/{case_id}/appeal-letter/pdf?run_id={run_2_id}", headers=owner_headers)
    assert res2.status_code == 200
    assert res2.content.startswith(b"%PDF-1.4")
    assert run_2_id in res2.headers.get("content-disposition", "")

    # Discriminating half: unknown run_id -> 404 naming run and case
    unknown = "RUN-DOES-NOT-EXIST"
    res_unknown = client.get(f"/api/v1/packet/{case_id}/appeal-letter/pdf?run_id={unknown}", headers=owner_headers)
    assert res_unknown.status_code == 404, f"Expected 404 for unknown run_id, got {res_unknown.status_code}"
    detail = res_unknown.json().get("detail", "")
    assert unknown in detail and case_id in detail


def test_delete_audit_log_requires_case_access() -> None:
    owner_headers, _ = _create_user("Clinician", npi="1212121212")
    other_headers, _ = _create_user("Clinician", npi="3434343434")
    auditor_headers, _ = _create_user("Auditor", is_verified=False)

    case_id, _, _ = _create_two_run_case(owner_headers)

    # Unrelated clinician -> 403
    other_del = client.delete(f"/api/v1/audit-logs/{case_id}", headers=other_headers)
    assert other_del.status_code == 403, f"Expected 403 for unrelated clinician, got {other_del.status_code}"

    # Auditor -> 403
    aud_del = client.delete(f"/api/v1/audit-logs/{case_id}", headers=auditor_headers)
    assert aud_del.status_code == 403

    # Nonexistent case -> 404
    missing_del = client.delete("/api/v1/audit-logs/CASE-DOES-NOT-EXIST", headers=owner_headers)
    assert missing_del.status_code == 404, f"Expected 404 for nonexistent case, got {missing_del.status_code}"

    # Owner -> 200 and log row gone
    owner_del = client.delete(f"/api/v1/audit-logs/{case_id}", headers=owner_headers)
    assert owner_del.status_code == 200
    db = SessionLocal()
    try:
        assert db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first() is None
    finally:
        db.close()
