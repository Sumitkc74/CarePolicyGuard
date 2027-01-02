"""Critical audit events are transactional: the state change and its
ledger event commit in ONE transaction, so a ledger failure rolls the
state back too (and a state failure leaves no orphan ledger event).

Ledger failure is simulated by monkeypatching the ledger insert
(app.core.audit_ledger.record_audit_event, which the transactional
writer calls) to raise, exactly as a failed insert would surface.
"""
import secrets

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

import app.core.audit_ledger as audit_ledger
from app.core.audit_ledger import record_audit_event_transactional
from app.core.config import settings
from app.core.security import create_access_token, get_password_hash
from app.db.models import AdjudicationLog, AuditEvent, EvaluationRun, HumanAssessmentRecord, User
from app.db.session import SessionLocal
from main import app

client = TestClient(app)


def _upsert_user(username, *, role="Clinician", is_demo=False, verified=False):
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == username).first()
        if user is None:
            user = User(
                username=username,
                email=f"{username}@carepolicyguard.demo",
                hashed_password=get_password_hash("test-password-not-real"),
                role=role,
                is_active=True,
            )
            db.add(user)
        user.role = role
        user.is_active = True
        user.is_demo_user = is_demo
        user.is_verified_medical_pro = verified
        user.npi_number = "1234567890" if verified else None
        user.credential_title = "MD" if verified else None
        user.verification_method = None
        db.commit()
        db.refresh(user)
        return user.id
    finally:
        db.close()


def _verified_clinician():
    username = f"atomic_dr_{secrets.token_hex(4)}"
    return username, _upsert_user(username, verified=True)


def _case(owner_id, **overrides):
    case_id = f"CASE-ATOMIC-{secrets.token_hex(4)}"
    fields = dict(
        case_id=case_id,
        patient_id_masked="PT-***",
        policy_id="LCD-L33829",
        decision="APPROVED",
        raw_confidence=0.9,
        criterion_evaluations_json="[]",
        evidence_spans_json="[]",
        adversarial_audits_json="[]",
        audit_hash="a" * 64,
        sanitized_ehr_preview="Synthetic note.",
        full_ehr_text="Synthetic full note.",
        user_id=owner_id,
    )
    fields.update(overrides)
    db = SessionLocal()
    try:
        db.add(AdjudicationLog(**fields))
        db.commit()
    finally:
        db.close()
    return fields["case_id"]


def _headers(username, user_id, role="Clinician"):
    token = create_access_token({"sub": username, "role": role, "uid": user_id})
    return {"Authorization": f"Bearer {token}"}


def _fail_ledger(monkeypatch):
    def _raise(*args, **kwargs):
        raise RuntimeError("simulated ledger insert failure")

    monkeypatch.setattr(audit_ledger, "record_audit_event", _raise)


def _events(case_id, event_type):
    db = SessionLocal()
    try:
        return (
            db.query(AuditEvent)
            .filter(AuditEvent.case_id == case_id, AuditEvent.event_type == event_type)
            .count()
        )
    finally:
        db.close()


def _log(case_id):
    db = SessionLocal()
    try:
        log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
        if log is None:
            return None
        return {
            "decision": log.decision,
            "determination_stage": log.determination_stage,
            "is_releasable": log.is_releasable,
            "human_sign_off_status": log.human_sign_off_status,
            "signed_by": log.signed_by,
            "submission_status": log.submission_status,
            "payer_transaction_id": log.payer_transaction_id,
            "full_ehr_text": log.full_ehr_text,
        }
    finally:
        db.close()


# ---------------------------------------------------------------- sign-off

def test_verified_signoff_rolls_back_on_ledger_failure(monkeypatch):
    username, user_id = _verified_clinician()
    case_id = _case(user_id)
    headers = _headers(username, user_id)

    with monkeypatch.context() as m:
        _fail_ledger(m)
        res = client.post(
            f"/api/v1/determination/{case_id}/sign-off",
            headers=headers,
            json={"attestation_notes": "Reviewed."},
        )
    assert res.status_code == 500, res.text
    state = _log(case_id)
    assert state["determination_stage"] == "PROVISIONAL"
    assert state["is_releasable"] is False
    assert state["human_sign_off_status"] == "PENDING_CLINICAL_SIGN_OFF"
    assert state["signed_by"] is None
    assert state["submission_status"] == "PENDING_REVIEW"
    assert _events(case_id, "CLINICIAN_SIGN_OFF") == 0

    # Retry with a working ledger succeeds and records exactly one event.
    res = client.post(
        f"/api/v1/determination/{case_id}/sign-off",
        headers=headers,
        json={"attestation_notes": "Reviewed."},
    )
    assert res.status_code == 200, res.text
    assert _log(case_id)["determination_stage"] == "FINAL"
    assert _events(case_id, "CLINICIAN_SIGN_OFF") == 1


def test_simulated_signoff_rolls_back_on_ledger_failure(monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", True)
    demo_id = _upsert_user("demo.clinician", is_demo=True, verified=False)
    case_id = _case(demo_id)
    headers = _headers("demo.clinician", demo_id)

    with monkeypatch.context() as m:
        _fail_ledger(m)
        res = client.post(
            f"/api/v1/determination/{case_id}/sign-off",
            headers=headers,
            json={"attestation_notes": "Demo review."},
        )
    assert res.status_code == 500, res.text
    state = _log(case_id)
    assert state["determination_stage"] == "PROVISIONAL"
    assert state["human_sign_off_status"] == "PENDING_CLINICAL_SIGN_OFF"
    assert state["signed_by"] is None
    assert _events(case_id, "SIMULATED_SIGN_OFF") == 0


# -------------------------------------------------------------- submission

def test_submission_rolls_back_on_ledger_failure(monkeypatch):
    username, user_id = _verified_clinician()
    case_id = _case(
        user_id,
        determination_stage="FINAL",
        is_releasable=True,
        human_sign_off_status="SIGNED_OFF",
        submission_status="SIGNED_OFF",
        signed_by=f"{username}, MD",
    )
    headers = _headers(username, user_id)
    payload = {
        "case_id": case_id,
        "signed_by": f"{username}, MD",
        "clinician_notes": "Ready.",
    }

    with monkeypatch.context() as m:
        _fail_ledger(m)
        res = client.post("/api/v1/packet/submit", headers=headers, json=payload)
    assert res.status_code == 500, res.text
    state = _log(case_id)
    assert state["submission_status"] == "SIGNED_OFF"
    assert state["payer_transaction_id"] is None
    assert _events(case_id, "SUBMISSION_RECORDED_NOT_SENT") == 0

    res = client.post("/api/v1/packet/submit", headers=headers, json=payload)
    assert res.status_code == 200, res.text
    assert _log(case_id)["submission_status"] == "RECORDED_NOT_SENT_TO_PAYER"
    assert _events(case_id, "SUBMISSION_RECORDED_NOT_SENT") == 1


# ------------------------------------------------- other critical events

def test_override_rolls_back_on_ledger_failure(monkeypatch):
    from datetime import datetime, timezone

    from app.schemas.contracts import FinalAdjudication

    username, user_id = _verified_clinician()
    case_id = f"CASE-ATOMIC-{secrets.token_hex(4)}"
    adj_json = FinalAdjudication(
        case_id=case_id,
        patient_id_masked="PT-***",
        policy_id="LCD-L33829",
        policy_title="LCD-L33829",
        adjudication_decision="DENIED",
        abstention_status=False,
        raw_aggregate_confidence=0.9,
        audit_hash="a" * 64,
        sanitized_ehr_text="Synthetic note.",
        timestamp=datetime.now(timezone.utc),
    ).model_dump_json()
    case_id = _case(
        user_id, case_id=case_id, decision="DENIED",
        full_adjudication_json=adj_json)
    headers = _headers(username, user_id)

    with monkeypatch.context() as m:
        _fail_ledger(m)
        res = client.post(
            f"/api/v1/determination/{case_id}/override",
            headers=headers,
            json={
                "override_decision": "APPROVED",
                "override_reason": "Clinical override with documented rationale.",
            },
        )
    assert res.status_code == 500, res.text
    state = _log(case_id)
    assert state["decision"] == "DENIED"
    assert state["determination_stage"] == "PROVISIONAL"
    assert state["is_releasable"] is False
    assert _events(case_id, "CLINICIAN_OVERRIDE") == 0


def test_record_delete_rolls_back_on_ledger_failure(monkeypatch):
    username, user_id = _verified_clinician()
    case_id = _case(user_id)
    headers = _headers(username, user_id)

    with monkeypatch.context() as m:
        _fail_ledger(m)
        res = client.delete(f"/api/v1/audit-logs/{case_id}", headers=headers)
    assert res.status_code == 500, res.text
    assert _log(case_id) is not None
    assert _events(case_id, "RECORD_DELETED") == 0

    res = client.delete(f"/api/v1/audit-logs/{case_id}", headers=headers)
    assert res.status_code == 200, res.text
    assert _log(case_id) is None
    assert _events(case_id, "RECORD_DELETED") == 1


def test_erasure_rolls_back_on_ledger_failure(monkeypatch):
    username, user_id = _verified_clinician()
    case_id = _case(user_id)
    headers = _headers(username, user_id)

    with monkeypatch.context() as m:
        _fail_ledger(m)
        res = client.delete(f"/api/v1/determination/{case_id}", headers=headers)
    assert res.status_code == 500, res.text
    state = _log(case_id)
    assert state["full_ehr_text"] == "Synthetic full note."
    assert state["submission_status"] == "PENDING_REVIEW"
    assert _events(case_id, "RECORD_ERASED_TOMBSTONE") == 0


def test_purge_rolls_back_on_ledger_failure(monkeypatch):
    admin_name = f"atomic_admin_{secrets.token_hex(4)}"
    admin_id = _upsert_user(admin_name, role="Admin")
    case_id = _case(admin_id)
    headers = _headers(admin_name, admin_id, role="Admin")

    with monkeypatch.context() as m:
        _fail_ledger(m)
        res = client.delete("/api/v1/audit-logs/purge/all", headers=headers)
    assert res.status_code == 500, res.text
    # The staged bulk delete was rolled back with the failed event.
    assert _log(case_id) is not None


def test_human_assessment_rolls_back_on_ledger_failure(monkeypatch):
    username, user_id = _verified_clinician()
    case_id = _case(user_id)
    run_id = f"RUN-{case_id}-01"
    db = SessionLocal()
    try:
        db.add(EvaluationRun(
            run_id=run_id,
            case_id=case_id,
            run_number=1,
            policy_id="LCD-L33829",
            note_version="b" * 64,
            decision="APPROVED",
            audit_hash="a" * 64,
            sanitized_ehr_preview="Synthetic note.",
        ))
        db.commit()
    finally:
        db.close()
    headers = _headers(username, user_id)

    with monkeypatch.context() as m:
        _fail_ledger(m)
        res = client.post(
            f"/api/v1/adjudication/{case_id}/runs/{run_id}/assessment",
            headers=headers,
            json={
                "overall_agreement": "AGREE",
                "criterion_assessments": {},
                "clinical_rationale": "Agrees with the determination.",
            },
        )
    assert res.status_code == 500, res.text
    db = SessionLocal()
    try:
        count = (
            db.query(HumanAssessmentRecord)
            .filter(HumanAssessmentRecord.case_id == case_id)
            .count()
        )
    finally:
        db.close()
    assert count == 0
    assert _events(case_id, "HUMAN_ASSESSMENT_RECORDED") == 0


# ------------------------------------------------------------ unit level

def test_transactional_writer_shares_caller_transaction():
    """Rollback discards state + event; commit persists both; a state
    failure at commit leaves no orphan event (vice versa)."""
    case_id = f"CASE-ATOMIC-UNIT-{secrets.token_hex(4)}"
    db = SessionLocal()
    try:
        db.add(AdjudicationLog(
            case_id=case_id,
            patient_id_masked="PT-***",
            policy_id="LCD-L33829",
            decision="APPROVED",
            raw_confidence=0.9,
            criterion_evaluations_json="[]",
            evidence_spans_json="[]",
            adversarial_audits_json="[]",
            audit_hash="a" * 64,
            sanitized_ehr_preview="Synthetic note.",
        ))
        record_audit_event_transactional(db, "CLINICIAN_SIGN_OFF", case_id=case_id)
        db.rollback()
    finally:
        db.close()
    assert _log(case_id) is None
    assert _events(case_id, "CLINICIAN_SIGN_OFF") == 0

    # State insert failure (duplicate case_id) after the event was
    # flushed into the same transaction: neither survives.
    owner_case = _case(None)
    db = SessionLocal()
    try:
        record_audit_event_transactional(
            db, "CLINICIAN_SIGN_OFF", case_id=f"{owner_case}-ORPHAN-CHECK")
        db.add(AdjudicationLog(
            case_id=owner_case,  # duplicate unique case_id
            patient_id_masked="PT-***",
            policy_id="LCD-L33829",
            decision="APPROVED",
            raw_confidence=0.9,
            criterion_evaluations_json="[]",
            evidence_spans_json="[]",
            adversarial_audits_json="[]",
            audit_hash="a" * 64,
            sanitized_ehr_preview="Synthetic note.",
        ))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        db.close()
    assert _events(f"{owner_case}-ORPHAN-CHECK", "CLINICIAN_SIGN_OFF") == 0


def test_ephemeral_snapshot_restore():
    """In-memory sign-off state is restored when the DB txn rolls back."""
    from app.api import routes

    class _Stub:
        def __init__(self, stage):
            self.determination_stage = stage

        def model_copy(self, deep=False):
            return _Stub(self.determination_stage)

    case_id = f"CASE-ATOMIC-EPH-{secrets.token_hex(4)}"
    routes._EPHEMERAL_PACKETS[case_id] = _Stub("PROVISIONAL")
    try:
        snapshot = routes._snapshot_ephemeral(case_id)
        routes._EPHEMERAL_PACKETS[case_id].determination_stage = "FINAL"
        routes._EPHEMERAL_ADJUDICATIONS[case_id] = _Stub("FINAL")
        routes._restore_ephemeral(case_id, snapshot)
        assert routes._EPHEMERAL_PACKETS[case_id].determination_stage == "PROVISIONAL"
        assert case_id not in routes._EPHEMERAL_ADJUDICATIONS
    finally:
        routes._EPHEMERAL_PACKETS.pop(case_id, None)
        routes._EPHEMERAL_ADJUDICATIONS.pop(case_id, None)
