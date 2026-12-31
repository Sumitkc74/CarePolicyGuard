"""Dec 31 review: audit auth, fabricated history/PDF/appeal, ledger, UI honesty."""
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def _db():
    from app.db.models import Base
    eng = create_engine("sqlite://")
    Base.metadata.create_all(eng)
    return sessionmaker(bind=eng)()


def _log(db, case, user_id=None, signer_user_id=None, signed_by=None):
    from app.db.models import AdjudicationLog
    log = AdjudicationLog(case_id=case, patient_id_masked="PT-***1", policy_id="LCD-L33829",
                          decision="APPROVED", raw_confidence=0.9, criterion_evaluations_json="[]",
                          evidence_spans_json="[]", adversarial_audits_json="[]", audit_hash="h" * 64,
                          sanitized_ehr_preview="x", user_id=user_id,
                          signer_user_id=signer_user_id, signed_by=signed_by)
    db.add(log); db.commit(); return log


def test_audit_cross_account_isolation_immutable_ids():
    from app.api.route_helpers import clinician_scoped_audit_query
    db = _db()
    _log(db, "MINE", user_id=3)
    _log(db, "SIGNED-MINE", user_id=9, signer_user_id=3)
    # Partial username/email text match must NOT authorize (old ilike bug).
    _log(db, "THEIRS", user_id=9, signer_user_id=9, signed_by="demo.clinician demo@example.com")
    clinician = SimpleNamespace(role="Clinician", id=3, username="demo.clinician", email="demo@example.com")
    cases = {l.case_id for l in clinician_scoped_audit_query(db, clinician).all()}
    assert cases == {"MINE", "SIGNED-MINE"}


def test_audit_role_allowlist_denies_credentialing():
    from app.api.route_helpers import clinician_scoped_audit_query
    db = _db()
    for role in ("Credentialing", "Unknown", ""):
        with pytest.raises(HTTPException) as e:
            clinician_scoped_audit_query(db, SimpleNamespace(role=role, id=1, username="x", email="x@y"))
        assert e.value.status_code == 403
    for role in ("Admin", "Auditor"):
        assert clinician_scoped_audit_query(db, SimpleNamespace(role=role, id=1, username="x", email="x@y")) is not None


def test_legacy_reconstructed_no_fabricated_metadata():
    from app.api.route_helpers import build_legacy_evaluation_run_out
    log = SimpleNamespace(policy_id="LCD-L33829", full_ehr_text="note", sanitized_ehr_preview=None,
                          decision="APPROVED", determination_stage=None, is_releasable=0,
                          audit_hash=None, created_at=datetime(2026, 12, 30, tzinfo=UTC))
    out = build_legacy_evaluation_run_out(log, "CASE123456")
    assert out.is_reconstructed is True and out.record_source == "reconstructed_from_legacy_record"
    assert out.policy_version is None and out.engine_version is None and out.run_number == 0
    assert out.run_id.startswith("LEGACY-RECONSTRUCTED-")


def _packet(**kw):
    from app.schemas.contracts import CMSCoveragePacket, FilledCriterionSection
    base = dict(packet_id="P1", case_id="C1", patient_id="RAW-123", patient_name="Jane Doe",
                patient_id_masked="PT-***1", policy_id="LCD-L33829", policy_title="PAP",
                jurisdiction="National", date_of_service="2026-01-01", icd10_codes=[],
                cpt_hcpcs_codes=[], clinical_summary="s", adjudication_decision="DENIED",
                abstention_status=False, audit_hash="h" * 64, submission_status="PENDING_REVIEW",
                criteria_sections=[FilledCriterionSection(
                    criterion_code="CRIT-1", name="AHI", status="UNMET", required_temporal_window="",
                    clinical_rationale="low", extracted_evidence_quote="AHI 3", physician_attestation="")])
    base.update(kw); return CMSCoveragePacket(**base)


def test_pdf_no_fallback_codes_or_safety_pass():
    from app.services.pdf_generator import PDFPacketGeneratorService
    text = PDFPacketGeneratorService.generate_coverage_packet_pdf(_packet()).decode("latin1")
    for bad in ("33249", "I25.2", "Passed (threshold", "RAW-123", "RUN-INITIAL", "Generated on Electronic Push"):
        assert bad not in text, bad
    assert "Not recorded" in text and "PT-***1" in text


def test_appeal_unmet_is_deficiency_draft_not_necessity_claim():
    from app.services.appeal_generator import PeerToPeerAppealService
    appeal = PeerToPeerAppealService.generate_appeal(_packet())
    blob = appeal.full_letter_text + " ".join(appeal.peer_to_peer_talking_points)
    assert "NOT met" in blob and "does not claim medical necessity" in blob
    assert "medically indispensable" not in blob and "certify under penalty of perjury" not in blob
    assert "Unsigned draft" in blob


def test_ledger_append_only_and_snapshot_helper():
    from app.core.audit_ledger import record_audit_event
    from app.db.models import AuditEvent
    from app.api.route_helpers import policy_snapshot_json
    db = _db()
    ev = record_audit_event(db, "CLINICIAN_SIGN_OFF", case_id="C1", actor=SimpleNamespace(id=3, role="Clinician"))
    assert db.query(AuditEvent).count() == 1 and ev.actor_user_id == 3
    snap = policy_snapshot_json("LCD-L33829")
    assert snap and "LCD-L33829" in snap


def test_fhir_audit_bundle_shape():
    from app.api.route_helpers import build_fhir_audit_bundle
    db = _db(); log = _log(db, "C1", user_id=3)
    bundle = build_fhir_audit_bundle([log], "CarePolicyGuard")
    assert bundle["resourceType"] == "Bundle"
    res = bundle["entry"][0]["resource"]
    assert res["resourceType"] == "AuditEvent" and "recorded" in res and "agent" in res


def test_ui_honesty_strings():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[1]
    app = (root / "app/static/js/app.js").read_text()
    assert "Model at evaluation:" in app and "Unsigned - no signature recorded" in app
    assert "Legacy record (reconstructed" in app
    prov = (root / "app/static/js/provenance-utils.js").read_text()
    assert 'tabindex="0"' in prov and "aria-label" in prov
    panels = (root / "app/static/js/panels-utils.js").read_text()
    assert "unknown - not checked" in panels and "Unknown - date not recorded" in panels
