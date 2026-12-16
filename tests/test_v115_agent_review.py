import json
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parents[1] / "app/data"
PENDING = "PENDING_HUMAN_REVIEW"


def concept(**overrides):
    row = {
        "entry_id": "concept-1", "concept_id": "definition-1", "criterion_code": "criterion-1",
        "policy_id": "policy-1", "status": PENDING, "reviewer_decision": None,
        "governing_rule_check": "PASS_EQUIVALENCE", "is_exclusion": False, "grounding_quote": "Public source quote",
        "accepted_terms": ["alias"], "prohibited_near_misses": ["other"],
        "umls_evidence": {"terms": [{"term": "alias", "confirmed": True, "cui": "C123"}]},
    }
    return {"queue": "concept", "item": {**row, **overrides}, "duplicates": []}


def policy(**overrides):
    row = {
        "criterion_code": "criterion-1", "policy_id": "policy-1", "status": PENDING,
        "reviewer_decision": None, "verbatim_check": "PASS", "is_exclusion": False,
        "criterion_description": "Documented finding", "cms_document": "LCD L123",
        "source_text_excerpt": "Public source quote", "source_section": "Coverage",
    }
    return {
        "queue": "policy", "item": {**row, **overrides}, "duplicates": [],
        "criterion": {"criterion_code": "criterion-1", "description": "Documented finding",
                      "keywords": ["finding"], "min_score": .8, "is_exclusion": False},
        "source": {"document_id": "123", "version": "1", "effective_date": "12/01/2026"},
    }


def packet(inputs, **kwargs):
    from app.services.agent_review import build_packet

    return build_packet(inputs, **kwargs)


def test_concept_low_requires_full_evidence():
    assert packet(concept())["recommendation"] == "ACCEPT_CANDIDATE"
    assert packet(concept())["risk"] == "LOW"
    for overrides in (
        {"grounding_quote": ""}, {"umls_evidence": {}},
        {"prohibited_near_misses": []}, {"accepted_terms": ["alias", "Alias "]},
    ):
        assert packet(concept(**overrides))["recommendation"] != "ACCEPT_CANDIDATE"


def test_concept_high_risk_prevents_accept_candidate():
    for overrides in (
        {"governing_rule_check": "NEEDS_HUMAN_JUDGMENT"},
        {"is_exclusion": True}, {"prohibited_near_misses": ["ALIAS"]},
    ):
        result = packet(concept(**overrides))
        assert (result["risk"], result["recommendation"]) == ("HIGH", "UNRESOLVED")


def test_policy_low_requires_pass_and_source():
    assert packet(policy())["recommendation"] == "ACCEPT_CANDIDATE"
    assert packet({**policy(), "source": None})["risk"] == "HIGH"
    assert packet({**policy(), "reconciliation": "unresolved"})["recommendation"] == "UNRESOLVED"
    numeric = policy(criterion_description="Documented score >= 5")
    numeric["criterion"]["description"] = "Documented score >= 5"
    assert packet(numeric)["risk"] == "HIGH"


def test_policy_high_risk_refuses_approval(tmp_path):
    from app.services.agent_review import collect_inputs
    from scripts.agent_review_queue import BatchRefused, batch_approve

    scratch(tmp_path)
    for kwargs in ({"verbatim_check": "FAIL"}, {"verbatim_check": "NO_DOCUMENT"}, {"is_exclusion": True}):
        assert packet(policy(**kwargs))["risk"] == "HIGH"
    source = tmp_path / "policy_verification_records.json"
    source.write_text(json.dumps([policy(verbatim_check="FAIL")["item"]]))
    stored = [packet(i) for i in collect_inputs(tmp_path) if i["queue"] == "policy"]
    with pytest.raises(BatchRefused):
        batch_approve(tmp_path, stored, "policy", ["criterion-1"], "Test Reviewer", "Notes", apply=True)
    assert json.loads(source.read_text())[0]["status"] == PENDING


def test_reviewer_failure_fails_closed():
    def timeout(_):
        raise TimeoutError

    for reviewer in (lambda _: "broken JSON", timeout, lambda _: None):
        r = packet(concept(), reviewer=reviewer, challenger=lambda _: {"material_conflict": False, "rationale": "Clear"})
        assert r["recommendation"] == "UNRESOLVED" and r["risk"] != "LOW"
        assert r["reviewer"]["status"] == "failed"


def test_challenger_conflict_downgrades():
    reviewer = lambda _: {"recommendation": "ACCEPT_CANDIDATE", "risk": "LOW", "rationale": "Match",
                          "evidence_references": ["queue"], "uncertainty_flags": []}
    result = packet(concept(), reviewer=reviewer,
                    challenger=lambda _: {"material_conflict": True, "rationale": "Conflicting source"})
    assert (result["recommendation"], result["risk"]) == ("UNRESOLVED", "MEDIUM")


def test_packet_generation_resumes_by_hash():
    from app.services.agent_review import generate_packets

    old = generate_packets([concept()])
    result = generate_packets([concept(), concept(entry_id="bad", accepted_terms=23)], previous=old["packets"])
    assert (result["reused"], result["generated"], result["failed"], result["missing"]) == (1, 0, 1, ["concept:bad"])
    new = generate_packets([concept(grounding_quote="Revised public quote")], previous=old["packets"])
    assert new["generated"] == 1 and new["packets"][0]["input_hash"] != old["packets"][0]["input_hash"]


def scratch(root):
    (root / "concept_map").mkdir()
    path = root / "concept_map/draft_concept_entries.json"
    path.write_text(json.dumps([concept()["item"], concept(entry_id="concept-2", concept_id="definition-2",
        criterion_code="criterion-2", is_exclusion=True)["item"]]))
    (root / "policy_verification_records.json").write_text("[]")
    return path


def test_batch_dry_run_and_apply_are_atomic(tmp_path):
    from app.services.agent_review import collect_inputs
    from scripts.agent_review_queue import batch_approve

    path = scratch(tmp_path)
    before = path.read_bytes()
    packets = [packet(i) for i in collect_inputs(tmp_path)]
    opts = (tmp_path, packets, "concept", ["concept-1"], "Test Reviewer", "Evidence reviewed")
    assert batch_approve(*opts)["applied"] == 0
    assert path.read_bytes() == before
    assert batch_approve(*opts, apply=True)["applied"] == 1
    first, second = json.loads(path.read_text())
    assert (first["status"], first["reviewer_decision"], first["reviewed_by"]) == ("ACCEPTED", "ACCEPT", "Test Reviewer")
    old_first, old_second = json.loads(before)
    assert second == old_second
    assert {k for k in first if first[k] != old_first.get(k)} == {
        "status", "reviewer_decision", "reviewed_by", "reviewed_at", "reviewer_notes",
    }
    assert json.loads((tmp_path / "agent_review_batch_audit.json").read_text())[0]["item_ids"] == ["concept-1"]


def test_batch_refuses_invalid_items_without_partial_write(tmp_path):
    from app.services.agent_review import collect_inputs
    from scripts.agent_review_queue import BatchRefused, batch_approve

    path = scratch(tmp_path)
    packets = [packet(i) for i in collect_inputs(tmp_path)]
    before = path.read_bytes()
    stale = [{**packets[0], "input_hash": "stale"}, packets[1]]
    medium = [{**packets[0], "risk": "MEDIUM"}, packets[1]]
    for batch, ids, reviewer, notes in (
        (packets, ["concept-1"], "AI Agent", "notes"), (packets, ["concept-1"], "Reviewer", ""),
        (packets, ["concept-1", "concept-2"], "Reviewer", "notes"),
        (stale, ["concept-1"], "Reviewer", "notes"), (medium, ["concept-1"], "Reviewer", "notes"),
        (packets, ["concept-1", "missing"], "Reviewer", "notes"),
    ):
        with pytest.raises(BatchRefused):
            batch_approve(tmp_path, batch, "concept", ids, reviewer, notes, apply=True)
        assert path.read_bytes() == before
    assert not (tmp_path / "agent_review_batch_audit.json").exists()


def test_agent_review_preserves_queues_and_deterministic_dev_decisions():
    from app.agents.pipeline import MultiAgentVerificationPipeline
    from app.services.agent_review import QUEUE_PATHS, collect_inputs, generate_packets

    before = {q: (DATA / p).read_bytes() for q, p in QUEUE_PATHS.items()}
    result = generate_packets(collect_inputs(DATA))
    assert result["failed"] == 0 and len(result["packets"]) == 0
    assert len({(p["queue"], p["item_id"]) for p in result["packets"]}) == 0
    assert all(p["human_decision"] is None for p in result["packets"])
    assert before == {q: (DATA / p).read_bytes() for q, p in QUEUE_PATHS.items()}
    expected = json.loads((DATA / "agent_review_v115.json").read_text(encoding="utf-8"))["metadata"]["deterministic_dev_snapshot"]
    dev = json.loads((DATA / "policies_extended/dev_vignettes_extended.json").read_text(encoding="utf-8"))
    pipeline = MultiAgentVerificationPipeline(db=None)
    actual = {
        c["vignette_id"]: pipeline.adjudicate_sync(patient_id=c["vignette_id"], policy_id=c["policy_id"],
            ehr_narrative=c["ehr_narrative"], save_record=False, execution_mode="deterministic").adjudication_decision.value
        for c in dev
    }
    # Dec 15, 2026 FAIL-criteria rewrite: two gold-APPROVED cases now decide
    # APPROVED deterministically (MRI-BRAIN headache gate and RHINO duration
    # requirements removed as unsupported by their CMS sources).
    expected = dict(expected, **{"DEV-LCD-MRI-BRAIN-APP": "APPROVED", "DEV-OPD-RHINO-APP": "APPROVED"})
    # Dec 15, 2026: 5 non-CMS policies replaced; their 10 vignettes leave the
    # snapshot and 10 synthetic vignettes for the new CMS policies enter it
    # (deterministic: 9/10 gold-concordant, pancreas APP defers).
    expected = {k: v for k, v in expected.items() if k in {c["vignette_id"] for c in dev}}
    expected.update({
        "DEV-LCD-GLUCOSE-MONITOR-APP": "APPROVED", "DEV-LCD-GLUCOSE-MONITOR-NEG": "DENIED",
        "DEV-NCD-240.1-APP": "APPROVED", "DEV-NCD-240.1-NEG": "DENIED",
        "DEV-LCD-BREAST-PROSTHESIS-APP": "APPROVED", "DEV-LCD-BREAST-PROSTHESIS-NEG": "DENIED",
        "DEV-NCD-260.3-APP": "DEFERRED_TO_HUMAN", "DEV-NCD-260.3-NEG": "DENIED",
        "DEV-LCD-OSTOMY-APP": "APPROVED", "DEV-LCD-OSTOMY-NEG": "DENIED",
        # Dec 16, 2026: knee arthroscopy replaced by surgical dressings.
        "DEV-LCD-SURGICAL-DRESSINGS-APP": "APPROVED", "DEV-LCD-SURGICAL-DRESSINGS-NEG": "DENIED",
    })
    assert len(actual) == 84 and actual == expected
