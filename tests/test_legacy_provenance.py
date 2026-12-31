from app.core.legacy_provenance import audit_legacy_rows, effective_date_provenance, policy_version_provenance

def test_policy_version_labels():
    assert policy_version_provenance(None, "2026.1") == "not_recorded"
    assert policy_version_provenance("2024.1", "2026.1") == "legacy_default_suspect"
    assert policy_version_provenance("2024.1", None) == "legacy_default_suspect"
    assert policy_version_provenance("2024.1", "2024.1") == "indistinguishable_legacy_or_recorded"
    assert policy_version_provenance("2026.1", "2026.1") == "recorded_matches_catalog"
    assert policy_version_provenance("2025.9", "2026.1") == "stored_differs_from_catalog"
    assert policy_version_provenance("2025.9", None) == "stored_unverified_no_catalog"

def test_effective_date_labels():
    assert effective_date_provenance("2024-01-01", "2015-10-01") == "legacy_default_suspect"
    assert effective_date_provenance("2024-01-01", "2024-01-01") == "indistinguishable_legacy_or_recorded"

def test_audit_counts_without_mutating():
    rows=[{"policy_version":"2024.1","recorded_policy_version":"2026.1","effective_date":"2024-01-01","recorded_effective_date":"2024-01-01"}]
    out=audit_legacy_rows(rows)
    assert out["policy_version"]["legacy_default_suspect"]==1
    assert out["effective_date"]["indistinguishable_legacy_or_recorded"]==1
    assert rows[0]["policy_version"]=="2024.1"

def test_workflow_utils():
    import shutil, subprocess, pathlib
    node=shutil.which("node"); assert node
    script='const w=require(process.argv[1]);const a=require("assert");a.strictEqual(w.parseHashRoute("#/Batch?x=1"),"batch");a.strictEqual(w.isStepCompletedFromState(1,{noteLength:20}),true);a.strictEqual(w.maxUnlockedStepFromState({noteLength:30,hasResult:true},1),4);a.strictEqual(w.maxUnlockedStepFromState({},5),5);'
    r=subprocess.run([node,"-e",script,str(pathlib.Path("app/static/js/workflow-utils.js").resolve())],capture_output=True,text=True)
    assert r.returncode==0, r.stderr


def test_policy_out_and_audit_builders():
    from types import SimpleNamespace
    from app.api import route_helpers, routes
    # Re-export identity after routes split.
    assert routes.build_audit_trail_response is route_helpers.build_audit_trail_response
    assert routes.build_fhir_audit_bundle is route_helpers.build_fhir_audit_bundle
    assert routes.build_audit_trail_csv is route_helpers.build_audit_trail_csv
    log = SimpleNamespace(id=7, case_id="CASE-7", policy_id="NCD-20.4", decision="APPROVED",
                          submission_status="RECORDED_NOT_SENT_TO_PAYER", signed_by=None,
                          patient_id_masked="PT-***", calibrated_confidence=None,
                          audit_hash="hash7", created_at=None)
    resp = route_helpers.build_audit_trail_response([log])
    assert resp.total_events == 1 and resp.events[0].event_id == "AUD-EVT-00007"
    bundle = route_helpers.build_fhir_audit_bundle([log], "CarePolicyGuard vtest")
    assert bundle["total"] == 1
    assert bundle["entry"][0]["resource"]["source"]["observer"]["display"] == "CarePolicyGuard vtest"
    csv_text = route_helpers.build_audit_trail_csv([log])
    assert csv_text.startswith("Event ID,") and "AUD-EVT-00007" in csv_text
    # PolicyOut carries version provenance (catalog-recorded or not recorded).
    from app.schemas.contracts import PolicyOut
    assert "policy_version_provenance" in PolicyOut.model_fields
    from app.schemas.contracts import FinalAdjudication
    assert "policy_version_provenance" in FinalAdjudication.model_fields


def test_run_and_assessment_builders():
    from datetime import UTC, datetime
    from types import SimpleNamespace
    from app.api import route_helpers, routes
    assert routes.build_human_assessment_out is route_helpers.build_human_assessment_out
    assert routes.build_legacy_evaluation_run_out is route_helpers.build_legacy_evaluation_run_out
    assert routes.build_evaluation_run_detail is route_helpers.build_evaluation_run_detail
    now = datetime(2026, 12, 30, tzinfo=UTC)
    # List-shaped stored assessments key by criterion code; dict shape kept.
    a = SimpleNamespace(
        assessment_id="HA-1", case_id="C1", run_id="R1", reviewer_username="demo",
        reviewer_name="Demo", reviewer_role="", overall_agreement="AGREE",
        criterion_assessments_json='[{"criterion_code": "CRIT-1", "verdict": "MET"}]',
        clinical_rationale="ok", created_at=now)
    out = route_helpers.build_human_assessment_out(a)
    assert out.criterion_assessments == {"CRIT-1": {"criterion_code": "CRIT-1", "verdict": "MET"}}
    a.criterion_assessments_json = '{"CRIT-2": {"verdict": "UNMET"}}'
    assert route_helpers.build_human_assessment_out(a).criterion_assessments["CRIT-2"]["verdict"] == "UNMET"
    # Legacy synthesized run: catalog-recorded version labelled as such.
    log = SimpleNamespace(policy_id="LCD-L33829", full_ehr_text="note",
                          sanitized_ehr_preview=None, decision="APPROVED",
                          determination_stage=None, is_releasable=0,
                          audit_hash=None, created_at=now)
    legacy = route_helpers.build_legacy_evaluation_run_out(log, "CASE123456")
    assert legacy.run_id.startswith("LEGACY-RECONSTRUCTED-") and legacy.is_reconstructed
    assert legacy.policy_version is None and legacy.engine_version is None
    assert legacy.policy_version_provenance == "not_recorded"
    assert legacy.determination_stage == "PROVISIONAL" and legacy.is_releasable is False
    # Run detail: unreadable stored JSON reads as None, provenance labelled.
    run = SimpleNamespace(
        run_id="R1", case_id="C1", run_number=1, policy_id="LCD-L33829",
        policy_version="2024.1", engine_version="eng", note_version="n",
        decision="APPROVED", determination_stage="PROVISIONAL", is_releasable=False,
        human_sign_off_status="PENDING", audit_hash="h", sanitized_ehr_preview="p",
        full_adjudication_json="{bad", full_packet_json='{"x": 1}', created_at=now)
    detail = route_helpers.build_evaluation_run_detail(run)
    assert detail["adjudication"] is None and detail["packet"] == {"x": 1}
    assert detail["policy_version_provenance"] in (
        "legacy_default_suspect", "indistinguishable_legacy_or_recorded")


def test_clinician_scoped_audit_query():
    from types import SimpleNamespace
    from app.api import route_helpers, routes
    assert routes.clinician_scoped_audit_query is route_helpers.clinician_scoped_audit_query

    class FakeQuery:
        def __init__(self):
            self.filters = []
        def filter(self, clause):
            self.filters.append(clause)
            return self

    class FakeDB:
        def __init__(self):
            self.query_obj = FakeQuery()
            self.queried = None
        def query(self, model):
            self.queried = model
            return self.query_obj

    # Clinician: scoped with a filter clause.
    db = FakeDB()
    clinician = SimpleNamespace(role="Clinician", id=3,
                                username="demo.clinician", email="demo@example.com")
    out = route_helpers.clinician_scoped_audit_query(db, clinician)
    assert out is db.query_obj and len(db.query_obj.filters) == 1
    from app.db.models import AdjudicationLog
    assert db.queried is AdjudicationLog
    # Clinician without username/email still scoped by user id alone.
    db = FakeDB()
    route_helpers.clinician_scoped_audit_query(
        db, SimpleNamespace(role="Clinician", id=3, username=None, email=None))
    assert len(db.query_obj.filters) == 1
    # Auditor/Admin: unscoped (endpoint role checks govern).
    for role in ("Auditor", "Admin"):
        db = FakeDB()
        route_helpers.clinician_scoped_audit_query(
            db, SimpleNamespace(role=role, id=1, username="a", email="a@example.com"))
        assert db.query_obj.filters == []
