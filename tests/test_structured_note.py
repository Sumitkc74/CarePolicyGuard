"""Structured JSON / doc_facts note handling (criteria-gym bottleneck)."""
import json

from app.core.structured_note import (
    MARKER,
    flatten_structured_facts,
    normalize_structured_note,
)
from app.schemas.contracts import DeterminationStatus
from app.services.declarative_engine import DeclarativePolicyEngine

CPAP_NOTE = {
    "doc_facts": {
        "sleep_study": {
            "ahi_events_per_hour": 22,
            "diagnosis": "obstructive sleep apnea",
        },
        "clinical_evaluation_before_sleep_study": True,
        "excessive_daytime_sleepiness": True,
        "patient_name": "Jane Doe",
        "mrn": "123456",
    }
}


def test_json_doc_facts_flattened_original_prefix_preserved():
    note = json.dumps(CPAP_NOTE)
    out = normalize_structured_note(note)
    assert out.startswith(note)  # existing offsets stay valid
    assert MARKER in out
    assert "sleep study AHI events per hour: 22" in out
    assert "clinical evaluation before sleep study: present" in out
    # Identifier keys never become evidence lines.
    assert "Jane Doe" not in out.split(MARKER, 1)[1]
    assert "123456" not in out.split(MARKER, 1)[1]


def test_narrative_and_invalid_json_unchanged_and_idempotent():
    narrative = "Patient has obstructive sleep apnea. AHI 22 events/hr."
    assert normalize_structured_note(narrative) == narrative
    assert normalize_structured_note("{not json") == "{not json"
    once = normalize_structured_note(json.dumps(CPAP_NOTE))
    assert normalize_structured_note(once) == once


def test_embedded_and_stringified_doc_facts():
    embedded = 'Intake export follows.\ndoc_facts: {"ahi": 18, "hypertension": false}'
    out = normalize_structured_note(embedded)
    assert "AHI: 18" in out
    assert "hypertension: absent" in out
    stringified = json.dumps({"doc_facts": json.dumps({"lvef_percent": 26})})
    assert "LVEF percent: 26" in normalize_structured_note(stringified)


def test_flatten_lists_and_nested():
    lines = flatten_structured_facts(
        {"diagnoses": ["hypertension", "stroke"], "meds": [{"name": "carvedilol"}]}
    )
    assert any("diagnoses: hypertension, stroke" in line for line in lines)
    assert any("carvedilol" in line for line in lines)


def test_declarative_engine_extracts_from_json_with_grounded_spans():
    note = json.dumps(CPAP_NOTE)
    normalized = normalize_structured_note(note)
    policy = DeclarativePolicyEngine.load_policy("LCD-L33829")
    assessments = DeclarativePolicyEngine.evaluate_policy(policy, note)
    by_code = {a.criterion_code: a for a in assessments}
    assert by_code["CRIT-CPAP-01"].status == DeterminationStatus.MET
    assert by_code["CRIT-CPAP-02"].status == DeterminationStatus.MET
    for assessment in assessments:
        for span in assessment.verified_spans:
            assert normalized[span.start_char:span.end_char] == span.source_text


def test_declarative_engine_json_below_threshold_not_met():
    note = json.dumps({"doc_facts": {"sleep_study": {"ahi_events_per_hour": 3}}})
    policy = DeclarativePolicyEngine.load_policy("LCD-L33829")
    ahi = next(
        a for a in DeclarativePolicyEngine.evaluate_policy(policy, note)
        if a.criterion_code == "CRIT-CPAP-01"
    )
    assert ahi.status == DeterminationStatus.NOT_MET


def test_signature_gate_json_notes():
    signed_note = json.dumps({"doc_facts": [{"kind": "order", "fields": {"signed": True}}]})
    unsigned_note = json.dumps({"doc_facts": [{"kind": "order", "fields": {"signed": False}}]})
    assert "signed order: yes (practitioner signature present)" in normalize_structured_note(signed_note)
    assert "unsigned order: signature missing (not signed)" in normalize_structured_note(unsigned_note)


def test_criteria_evaluator_json_ahi_events_per_hour():
    from app.agents.criteria_evaluator import CriteriaEvaluationAgent

    crit = {
        "criterion_code": "CRIT-CPAP-01",
        "name": "Diagnostic Polysomnography AHI/RDI",
        "description": "AHI >= 15 events/hr",
    }
    note = json.dumps({"doc_facts": {"ahi_events_per_hour": 22, "clinical_evaluation": True}})
    normalized = normalize_structured_note(note)
    result = CriteriaEvaluationAgent().evaluate_criterion(crit, normalized)
    assert result.status == DeterminationStatus.MET
    assert result.verified_spans
    span = result.verified_spans[0]
    assert normalized[span.start_char:span.end_char] == span.source_text
    assert "22" in span.source_text

    low = json.dumps({"doc_facts": {"ahi_events_per_hour": 3}})
    low_result = CriteriaEvaluationAgent().evaluate_criterion(
        crit, normalize_structured_note(low)
    )
    assert low_result.status == DeterminationStatus.NOT_MET
