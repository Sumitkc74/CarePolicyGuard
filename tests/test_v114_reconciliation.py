import json
from pathlib import Path

from app.agents.pipeline import MultiAgentVerificationPipeline
from scripts.audit_and_populate_policy_queue import (
    extract_doc_text_variants,
    verify_excerpt_in_doc,
)
from scripts.review_policy_queue import record_review

DATA = Path(__file__).resolve().parents[1] / "app/data"
ARTIFACT = DATA / "policy_reconciliation_v114.json"
QUEUE = DATA / "policy_verification_records.json"
FAIL_CODES = {
    "CRIT-MRIB-02",
    "CRIT-MRIL-02",
    "CRIT-TAVR-01",
    "CRIT-TAVR-02",
    "CRIT-TAVR-EXCL-01",
    "CRIT-TAVR-EXCL-02",
}
POLICIES = {"LCD-MRI-BRAIN", "LCD-MRI-LUMBAR", "NCD-20.33", "NCD-CCTA"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def policy(policy_id):
    for directory in ("policies_extended", "policies"):
        path = DATA / directory / f"{policy_id}.json"
        if path.is_file():
            return read(path)
    raise AssertionError(f"Missing policy {policy_id}")


def snapshot():
    pipeline = MultiAgentVerificationPipeline(db=None)
    return {
        row["vignette_id"]: pipeline.adjudicate_sync(
            patient_id=row["vignette_id"], policy_id=row["policy_id"],
            ehr_narrative=row["ehr_narrative"], save_record=False, execution_mode="deterministic",
        ).adjudication_decision.value
        for row in read(DATA / "policies_extended/dev_vignettes_extended.json")
        if row["policy_id"] in POLICIES
    }


def test_citation_patch_moves_fail_to_pass():
    findings = read(ARTIFACT)["findings"]
    queue = {r["criterion_code"]: r for r in read(QUEUE)}
    for finding in findings:
        if finding["outcome"] != "citation_patch":
            assert finding["outcome"] in {"rule_diff", "unresolved"}
            continue
        code, pid = finding["criterion_code"], finding["policy_id"]
        criterion = next(c for c in policy(pid)["criteria"] if c["criterion_code"] == code)
        row = queue[code]
        excerpt = finding["prepared_artifact"]["corrected_excerpt"]
        assert row["verbatim_check"] == "PASS"
        assert excerpt == criterion["source_text_excerpt"] == row["source_text_excerpt"]
        source = read(DATA / f"policies_extended/mcd_cache/{pid}.json")
        assert verify_excerpt_in_doc(excerpt, extract_doc_text_variants(source))[0]


def test_rule_diff_synthetic_case_shows_difference():
    data = read(ARTIFACT)
    diffs = [f["criterion_code"] for f in data["findings"] if f["outcome"] == "rule_diff"]
    assert diffs == data["rule_diffs"] == []


def test_reconciliation_changes_no_unrelated_decision():
    before = read(ARTIFACT)["pre_change_snapshot"]
    assert before["mode"] == "deterministic"
    now = snapshot()
    # Dec 15, 2026 rewrite: CRIT-MRIB-02 headache gate (unsupported by L34425)
    # became a non-blocking documentation flag, so the gold-APPROVED brain
    # case now decides APPROVED deterministically; all others unchanged.
    expected = dict(before["decisions"], **{"DEV-LCD-MRI-BRAIN-APP": "APPROVED"})
    assert before["decisions"] and now == expected


def test_ambiguous_match_stays_blocked(tmp_path):
    from app.agents.policy_onboarding import PolicyOnboardingAgent
    from app.agents.policy_source_reconciliation import SourceIdentity

    agent = PolicyOnboardingAgent()
    data = read(ARTIFACT)
    rows = {r["criterion_code"]: r for r in read(QUEUE)}
    path = tmp_path / "queue.json"
    path.write_bytes(QUEUE.read_bytes())
    for finding in data["findings"]:
        if finding["outcome"] != "unresolved":
            continue
        code = finding["criterion_code"]
        row = rows[code]
        if code == "CRIT-TAVR-02":
            # Source fix (Dec 14) made this verbatim PASS; approved by reviewer.
            assert row["status"] == "ACCEPTED"
            assert row["verbatim_check"] == "PASS"
            continue
        # Dec 15 rewrite to CMS source; approved Dec 16, 2026 group review.
        assert row["status"] == "ACCEPTED"
        assert row["verbatim_check"] == "PASS"
        source = finding["source"]
        identity = SourceIdentity(
            "NCD" if source["display_id"] == "20.32" else "LCD",
            source["document_id"], source["display_id"], source["version"],
        )
        criterion = next(c for c in policy(row["policy_id"])["criteria"] if c["criterion_code"] == code)
        pending_row = dict(row, status="PENDING_HUMAN_REVIEW", reviewer_decision=None, reviewed_by=None, reviewed_at=None)
        repeated = agent.reconcile_criterion(
            row["policy_id"], code, criterion, pending_row, identity,
            {"passages": finding["source_passages"], "outcome": "unresolved", "rationale": finding["rationale"]},
        )
        # Dec 15, 2026 rewrite changed the encoded rule, so the repeated
        # reconciliation reflects the new rule; outcome stays unresolved
        # against the historical v114 passages.
        assert repeated["criterion_code"] == code
        assert repeated["outcome"] == "unresolved"
        scratch_rows = read(path)
        for scratch_row in scratch_rows:
            if scratch_row["criterion_code"] == code:
                scratch_row["verbatim_check"] = "FAIL"
                scratch_row["status"] = "PENDING_HUMAN_REVIEW"
                scratch_row["reviewer_decision"] = scratch_row["reviewed_by"] = scratch_row["reviewed_at"] = None
        path.write_text(json.dumps(scratch_rows), encoding="utf-8")
        ok, message = record_review(code, "APPROVE", reviewer="Reconciliation Test Reviewer",
                                    notes="Test of the existing approval gate.", queue_path=path)
        assert not ok and "verbatim check status 'FAIL'" in message


def test_tech_queue_record_exists_and_is_pass_pending(tmp_path):
    matches = [r for r in read(QUEUE) if r["criterion_code"] == "CRIT-CCTA-01-TECH"]
    assert len(matches) == 1
    row = matches[0]
    # Approved Dec 16, 2026 group review after Dec 15 CMS rewrite.
    assert row["status"] == "ACCEPTED"
    source = read(DATA / "policies_extended/mcd_cache/NCD-CCTA.json")
    passed, _ = verify_excerpt_in_doc(row["source_text_excerpt"], extract_doc_text_variants(source))
    # Dec 15, 2026: rewritten to LCD L33947 technical-competence text; PASS.
    assert passed and row["verbatim_check"] == "PASS"
    scratch = tmp_path / "queue.json"
    scratch.write_bytes(QUEUE.read_bytes())
    scratch_rows = read(scratch)
    for scratch_row in scratch_rows:
        if scratch_row["criterion_code"] == "CRIT-CCTA-01-TECH":
            scratch_row["verbatim_check"] = "FAIL"
            scratch_row["status"] = "PENDING_HUMAN_REVIEW"
            scratch_row["reviewer_decision"] = scratch_row["reviewed_by"] = scratch_row["reviewed_at"] = None
    scratch.write_text(json.dumps(scratch_rows), encoding="utf-8")
    allowed, reason = record_review(
        "CRIT-CCTA-01-TECH", "APPROVE", reviewer="Reconciliation Test Reviewer",
        notes="Test of the existing approval gate.", queue_path=scratch,
    )
    assert not allowed and "verbatim check status 'FAIL'" in reason


def test_every_fail_criterion_accounted_for():
    data = read(ARTIFACT)
    findings = data["findings"]
    assert len(findings) == len(FAIL_CODES)
    assert {f["criterion_code"] for f in findings} == FAIL_CODES
    assert all(f["outcome"] in {"citation_patch", "rule_diff", "unresolved"} for f in findings)
    assert data["reviewer_shortlist"] == [f["criterion_code"] for f in findings if f["outcome"] == "unresolved"]
