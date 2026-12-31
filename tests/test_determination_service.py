"""Determination service split: immutable-ID scoping, fallback honesty."""
from types import SimpleNamespace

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


def test_clinician_scope_immutable_ids_only():
    from app.db.models import AdjudicationLog
    from app.services.determination_service import (
        clinician_case_scope_filter, clinician_handled_case)
    db = _db()
    _log(db, "MINE", user_id=3)
    _log(db, "SIGNED-MINE", user_id=9, signer_user_id=3)
    # Partial username/email text in signed_by must NOT authorize.
    theirs = _log(db, "THEIRS", user_id=9, signer_user_id=9,
                  signed_by="demo.clinician demo@example.com")
    user = SimpleNamespace(id=3, username="demo.clinician", email="demo@example.com")
    cases = {l.case_id for l in db.query(AdjudicationLog).filter(
        clinician_case_scope_filter(user)).all()}
    assert cases == {"MINE", "SIGNED-MINE"}
    assert clinician_handled_case(theirs, user) is False
    assert clinician_handled_case(SimpleNamespace(user_id=9, signer_user_id=3), user) is True
    assert clinician_handled_case(None, user) is False


def test_deferral_filter_and_response_builders():
    from app.services.determination_service import (
        build_extract_text_response, build_trace_response,
        filter_deferral_items_for_clinician)
    items = [SimpleNamespace(case_id="A", assigned_to_user_id=None),
             SimpleNamespace(case_id="B", assigned_to_user_id=3),
             SimpleNamespace(case_id="C", assigned_to_user_id=9)]
    kept = filter_deferral_items_for_clinician(items, {"A"}, 3)
    assert [i.case_id for i in kept] == ["A", "B"]
    resp = build_extract_text_response(
        "n.pdf", 1, "hello", {"status": "SELECTION_REQUIRED", "shortlist": [1]}, {"ok": True})
    assert resp["suggested_policy_id"] is None and resp["candidates"] == [1]
    resp = build_extract_text_response(
        "n.pdf", 2, "hello world",
        {"status": "PRESELECTED", "preselected_policy_id": "LCD-L33829",
         "preselected_policy_title": "PAP", "shortlist": []}, {})
    assert resp["suggested_policy_id"] == "LCD-L33829" and resp["character_count"] == 11
    trace = build_trace_response("C1", None, {"run_id": "R1"}, [{"a": 1}])
    assert trace == {"case_id": "C1", "run_id": "R1", "traces": [{"a": 1}]}


def test_fallback_determination_simulated_never_final():
    from app.services.determination_service import (
        build_fallback_determination, reconstitute_adjudication_from_log)
    packet = SimpleNamespace(
        patient_id_masked="PT-***1", policy_id="LCD-L33829", policy_title="PAP",
        adjudication_decision="APPROVED", abstention_status=False, sufficiency_score=0.9,
        calibrated_confidence=None, score_type="sufficiency", sufficiency_formula="f",
        determination_stage="FINAL", signed_by="Simulated Demo Clinician",
        signed_at=None, audit_hash="h" * 64)
    log = SimpleNamespace(human_sign_off_status="SIMULATED_DEMO_SIGN_OFF",
                          signed_by="Simulated Demo Clinician", signed_at=None,
                          determination_stage="FINAL", is_releasable=True,
                          full_adjudication_json=None)
    out = build_fallback_determination("C1", log, packet, "SIMULATED_DEMO_SIGN_OFF")
    assert out.determination_stage == "PROVISIONAL" and out.is_releasable is False
    assert reconstitute_adjudication_from_log(log) is None
    bad = SimpleNamespace(full_adjudication_json="{not json")
    assert reconstitute_adjudication_from_log(bad) is None
