"""Backend demo identity must not fabricate credentials or verification.

Demo accounts keep working for login/adjudication, but carry no invented
NPI, licence, credential title, specialty, organization, or verified
status. Appeal/FHIR/addendum defaults likewise show "Not recorded"
instead of a fabricated clinician identity.
"""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.security import get_password_hash, verify_password
from app.db.models import Base, User
from app.db.seed import seed_demo_users, seed_hosted_demo_clinician
from app.schemas.contracts import ClinicalAddendumRequest, CMSCoveragePacket
from app.services.appeal_generator import PeerToPeerAppealService
from app.services.fhir_exporter import FHIRExportService
from app.services.oauth_service import OAuthService

PW = "test-demo-password-not-real"
FABRICATED_NPI = "1043256787"


def _db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _assert_no_fabricated_identity(user):
    assert user.npi_number is None
    assert user.medical_license is None
    assert user.license_state is None
    assert user.credential_title is None
    assert user.is_verified_medical_pro is False
    assert user.verification_method is None


def test_hosted_demo_clinician_works_without_fabricated_identity(monkeypatch):
    monkeypatch.setattr(settings, "DEMO_CLINICIAN_PASSWORD", PW)
    db = _db()
    # Legacy row seeded by older code with fabricated verification.
    db.add(User(
        username="demo.clinician",
        email="demo.clinician@carepolicyguard.demo",
        hashed_password=get_password_hash("old"),
        role="Clinician",
        npi_number=FABRICATED_NPI,
        credential_title="MD",
        is_verified_medical_pro=True,
        verification_method="HOSTED_DEMO",
        is_demo_user=True,
    ))
    db.commit()

    seed_hosted_demo_clinician(db)  # reseed clears fabricated identity
    user = db.query(User).filter(User.username == "demo.clinician").one()
    assert verify_password(PW, user.hashed_password)
    assert user.role == "Clinician"
    assert user.mfa_enabled is True
    assert user.is_demo_user is True
    _assert_no_fabricated_identity(user)
    db.close()


def test_seed_demo_users_no_fabricated_identity(monkeypatch):
    monkeypatch.setattr(settings, "SEED_DEMO_USERS", True)
    for field in ("DEMO_ADMIN_PASSWORD", "DEMO_AUDITOR_PASSWORD",
                  "DEMO_CLINICIAN_PASSWORD", "DEMO_DOCTOR_PASSWORD"):
        monkeypatch.setattr(settings, field, PW)
    db = _db()
    seed_demo_users(db)
    clinicians = db.query(User).filter(User.role == "Clinician").all()
    assert len(clinicians) == 2
    for user in clinicians:
        _assert_no_fabricated_identity(user)
        assert user.specialty is None
        assert user.organization is None
    db.close()


def test_oauth_mock_names_not_invented(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "DEV_MOCK_OAUTH_ENABLED", True)
    google = OAuthService.verify_google_token("mock_google_sarah.jenkins@hospital.org")
    assert google["name"] == "Sarah Jenkins"  # supplied local part only
    apple = OAuthService.verify_apple_token("mock_apple_marcus.vance@hospital.org")
    assert apple["name"] == "Marcus Vance"


def test_addendum_request_defaults_not_fabricated():
    req = ClinicalAddendumRequest(addendum_text="Additional documented evidence.")
    assert req.clinician_name is None
    assert req.clinician_npi is None


def _packet(**overrides):
    data = {
        "packet_id": "PKT-1", "case_id": "CASE-1", "patient_id_masked": "PT-***",
        "policy_id": "NCD-20.4", "policy_title": "ICD", "jurisdiction": "National",
        "date_of_service": "2026-01-01", "icd10_codes": [], "cpt_hcpcs_codes": [],
        "clinical_summary": "Synthetic summary.", "criteria_sections": [],
        "adjudication_decision": "DEFERRED_TO_HUMAN", "abstention_status": True,
        "audit_hash": "abc", "submission_status": "PENDING_CLINICIAN_REVIEW",
    }
    data.update(overrides)
    return CMSCoveragePacket(**data)


def test_appeal_and_fhir_without_signer_identity():
    packet = _packet()
    letter = PeerToPeerAppealService.generate_appeal(packet)
    assert letter.physician_name == "Not recorded"
    assert letter.physician_npi is None
    assert FABRICATED_NPI not in letter.full_letter_text
    assert "NPI: Not recorded" in letter.full_letter_text

    bundle = FHIRExportService.generate_fhir_bundle(packet)
    practitioner = next(
        e["resource"] for e in bundle["entry"]
        if e["resource"]["resourceType"] == "Practitioner"
    )
    assert practitioner["identifier"] == []
    assert practitioner["name"][0]["text"] == "Not recorded"
    assert FABRICATED_NPI not in str(bundle)


def test_appeal_and_fhir_use_real_signer_npi_when_recorded():
    packet = _packet(signed_by="jane.doe, MD", signer_npi="1234567890")
    letter = PeerToPeerAppealService.generate_appeal(packet)
    assert letter.physician_npi == "1234567890"
    bundle = FHIRExportService.generate_fhir_bundle(packet)
    practitioner = next(
        e["resource"] for e in bundle["entry"]
        if e["resource"]["resourceType"] == "Practitioner"
    )
    assert practitioner["identifier"][0]["value"] == "1234567890"


def test_fhir_doc_status_and_simulated_ehr_receipt():
    # Provisional / simulated sign-off: preliminary, never final.
    for overrides in (
        {},
        {"determination_stage": "PROVISIONAL", "is_releasable": False,
         "human_sign_off_status": "SIMULATED_DEMO_SIGN_OFF"},
        {"determination_stage": "FINAL", "is_releasable": True,
         "human_sign_off_status": "SIMULATED_DEMO_SIGN_OFF"},
    ):
        bundle = FHIRExportService.generate_fhir_bundle(_packet(**overrides))
        doc = next(e["resource"] for e in bundle["entry"]
                   if e["resource"]["resourceType"] == "DocumentReference")
        assert doc["docStatus"] == "preliminary"
    final_packet = _packet(
        determination_stage="FINAL", is_releasable=True,
        human_sign_off_status="SIGNED_OFF",
        signed_by="jane.doe, MD", signer_npi="1234567890",
    )
    bundle = FHIRExportService.generate_fhir_bundle(final_packet)
    doc = next(e["resource"] for e in bundle["entry"]
               if e["resource"]["resourceType"] == "DocumentReference")
    assert doc["docStatus"] == "final"

    receipt = FHIRExportService.push_to_ehr(final_packet)
    assert receipt.status == "SIMULATED_NOT_SENT"
    assert receipt.simulated is True
    assert receipt.transmitted is False
    assert receipt.transmitted_at is None
    assert receipt.simulated_at is not None
    assert receipt.ehr_document_id.startswith("SIMULATED-")
    assert "EPIC-DOC-" not in receipt.ehr_document_id
    assert "nothing was sent" in receipt.message


def test_rebuild_packet_identity_bound_to_case_log():
    from datetime import datetime, timezone

    from app.api.release import rebuild_coverage_packet, require_releasable_determination
    from app.schemas.contracts import FinalAdjudication
    from fastapi import HTTPException
    import pytest

    adj = FinalAdjudication(
        case_id="CASE-1", patient_id_masked="PT-***1234", policy_id="NCD-20.4",
        policy_title="ICD", adjudication_decision="APPROVED",
        abstention_status=False, raw_aggregate_confidence=0.9,
        audit_hash="abc", sanitized_ehr_text="Synthetic.",
        timestamp=datetime.now(timezone.utc),
    )
    assert adj.policy_version is None  # no fabricated version default
    existing = _packet(
        patient_id="PT-REAL-1234", patient_name="Intake Name",
        patient_id_masked="PT-***1234",
    )

    class _Log:
        patient_id_masked = "PT-***1234"

    packet = rebuild_coverage_packet(adj, existing_packet=existing, log=_Log())
    assert packet.patient_id_masked == "PT-***1234"
    assert packet.patient_id == "PT-REAL-1234"
    assert packet.patient_name == "Intake Name"
    assert packet.policy_version is None

    # Identity from a different case must not be carried over.
    other = _packet(
        case_id="CASE-OTHER", patient_id="PT-OTHER", patient_name="Other Name",
        patient_id_masked="PT-***9999",
    )
    packet2 = rebuild_coverage_packet(adj, existing_packet=other, log=_Log())
    assert packet2.patient_id == "PT-***1234"
    assert packet2.patient_name == "Not on file"

    # Release gate rejects simulated sign-off even if marked FINAL.
    simulated_final = _packet(
        determination_stage="FINAL", is_releasable=True,
        human_sign_off_status="SIMULATED_DEMO_SIGN_OFF",
        signed_by="Simulated demo clinician (demo.clinician)",
    )
    with pytest.raises(HTTPException) as exc:
        require_releasable_determination(simulated_final)
    assert exc.value.status_code == 412
