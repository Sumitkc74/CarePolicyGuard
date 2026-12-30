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
