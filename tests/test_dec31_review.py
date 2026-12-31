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


def test_ledger_events_in_all_audit_exports():
    from app.api.route_helpers import (build_audit_trail_csv,
                                       build_audit_trail_response,
                                       build_fhir_audit_bundle,
                                       scoped_ledger_events)
    from app.core.audit_ledger import record_audit_event, record_audit_event_safe
    db = _db()
    log = _log(db, "C1", user_id=3, signer_user_id=3, signed_by="Dr Later")
    actor = SimpleNamespace(id=3, role="Clinician")
    record_audit_event(db, "EVALUATION_CREATED", case_id="C1", actor=actor,
                       details="created", audit_hash="h" * 64)
    record_audit_event(db, "CLINICAL_ADDENDUM_APPLIED", case_id="C1", actor=actor,
                       details="addendum")
    record_audit_event(db, "PACKET_PDF_EXPORTED", case_id="C1", actor=actor,
                       details="pdf")
    events = scoped_ledger_events(db, actor, [log])
    assert {e.event_type for e in events} == {
        "EVALUATION_CREATED", "CLINICAL_ADDENDUM_APPLIED", "PACKET_PDF_EXPORTED"}
    # Another clinician sees none of these (immutable actor/case scoping).
    other = SimpleNamespace(id=9, role="Clinician")
    assert scoped_ledger_events(db, other, []) == []

    trail = build_audit_trail_response([log], events=events)
    types = {e.event_type for e in trail.events}
    assert {"EVALUATION_CREATED", "CLINICAL_ADDENDUM_APPLIED",
            "PACKET_PDF_EXPORTED"} <= types
    assert trail.total_events == len(trail.events)

    bundle = build_fhir_audit_bundle([log], "CarePolicyGuard", events=events)
    codes = {e["resource"]["subtype"][0]["code"] for e in bundle["entry"]}
    assert "EVALUATION_CREATED" in codes and bundle["total"] == len(bundle["entry"])
    derived = bundle["entry"][0]["resource"]
    assert "Dr Later" not in derived["agent"][0]["who"]["identifier"]["value"]
    assert "Signer (later event" in derived["outcomeDesc"]

    csv_text = build_audit_trail_csv([log], events=events)
    for event_type in ("EVALUATION_CREATED", "CLINICAL_ADDENDUM_APPLIED",
                       "PACKET_PDF_EXPORTED"):
        assert event_type in csv_text
    assert "Signer (later event, if any): Dr Later" in csv_text

    # Safe recorder never raises, even on a broken session.
    class Broken:
        def add(self, _): raise RuntimeError("boom")
        def rollback(self): pass
    assert record_audit_event_safe(Broken(), "X") is None
    assert record_audit_event_safe(None, "X") is None


def test_ledger_wiring_sites_present():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[1]
    routes = (root / "app/api/routes.py").read_text()
    for event_type in ("EVALUATION_CREATED", "CLINICAL_ADDENDUM_APPLIED",
                       "CLINICIAN_OVERRIDE", "HUMAN_ASSESSMENT_RECORDED",
                       "APPEAL_DRAFT_GENERATED", "FHIR_BUNDLE_EXPORTED",
                       "EHR_PUSH_SIMULATED_NOT_SENT", "RECORD_DELETED",
                       "RECORD_ERASED_TOMBSTONE", "AUDIT_LOGS_PURGED",
                       "AUDIT_TRAIL_EXPORTED_FHIR", "AUDIT_TRAIL_EXPORTED_CSV"):
        assert event_type in routes, event_type
    pdf = (root / "app/api/pdf_routes.py").read_text()
    assert "PACKET_PDF_EXPORTED" in pdf and "APPEAL_PDF_EXPORTED" in pdf
    batch = (root / "app/api/batch_routes.py").read_text()
    assert "EVALUATION_CREATED" in batch


def test_domain_services_reexport_identity():
    from app.api import route_helpers
    from app.services import audit_trail_service, evaluation_run_service
    assert route_helpers.build_audit_trail_csv is audit_trail_service.build_audit_trail_csv
    assert route_helpers.clinician_scoped_audit_query is audit_trail_service.clinician_scoped_audit_query
    assert route_helpers.scoped_ledger_events is audit_trail_service.scoped_ledger_events
    assert route_helpers.build_legacy_evaluation_run_out is evaluation_run_service.build_legacy_evaluation_run_out
    assert route_helpers.policy_snapshot_json is evaluation_run_service.policy_snapshot_json


def test_case_status_plain_english():
    import json
    import shutil
    import subprocess
    from pathlib import Path
    node = shutil.which("node")
    assert node
    root = Path(__file__).resolve().parents[1]
    script = """
const d = require(process.argv[1]);
const cases = [
  {adjudication_decision: "DEFERRED_TO_HUMAN"},
  {adjudication_decision: "APPROVED", determination_stage: "PROVISIONAL",
   human_sign_off_status: "PENDING_CLINICAL_SIGN_OFF", is_releasable: false},
  {determination_stage: "PROVISIONAL", is_releasable: false,
   human_sign_off_status: "SIMULATED_DEMO_SIGN_OFF"},
  {determination_stage: "FINAL", is_releasable: true,
   human_sign_off_status: "SIGNED_OFF"},
  {determination_stage: "FINAL", is_releasable: true,
   human_sign_off_status: "OVERRIDDEN_FINAL"},
  // FINAL stage alone must never read as final without verified sign-off.
  {determination_stage: "FINAL", is_releasable: false,
   human_sign_off_status: "SIMULATED_DEMO_SIGN_OFF"},
];
console.log(JSON.stringify(cases.map(c => d.caseStatus(c).key)));
console.log(d.historicalMetadataLine({policy_version: "2024.1", engine_version: "m1"}));
console.log(d.historicalMetadataLine({}));
"""
    res = subprocess.run([node, "-e", script,
                          str(root / "app/static/js/determination-utils.js")],
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    keys = json.loads(res.stdout.splitlines()[0])
    assert keys == ["deferred", "draft", "reviewed", "final", "final", "reviewed"]
    assert "policy version 2024.1, model m1" in res.stdout
    assert "policy version not recorded, model not recorded" in res.stdout
    html = (root / "app/static/index.html").read_text()
    assert 'id="status-legend"' in html and 'id="case-status-detail"' in html
    assert 'id="historical-policy-line"' in html
