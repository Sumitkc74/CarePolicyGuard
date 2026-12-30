"""Backend evidence provenance: original vs normalized_json spans."""
import json
from pathlib import Path

from app.core.structured_note import (
    MARKER,
    annotate_span_provenance,
    normalize_structured_note,
    provenance_for_offset,
)
from app.schemas.contracts import ClinicalEvidenceSpan, EvidenceProvenance
from app.services.declarative_engine import DeclarativePolicyEngine

CPAP_NOTE = {
    "doc_facts": {
        "sleep_study": {
            "ahi_events_per_hour": 22,
            "diagnosis": "obstructive sleep apnea",
        },
        "clinical_evaluation_before_sleep_study": True,
    }
}


def _span(text, start):
    return ClinicalEvidenceSpan(
        source_text=text, start_char=start, end_char=start + len(text)
    )


def test_span_provenance_defaults_original_and_serializes():
    span = _span("AHI 22 events/hr", 0)
    assert span.provenance == EvidenceProvenance.ORIGINAL
    assert span.model_dump()["provenance"] == "original"
    span.provenance = EvidenceProvenance.NORMALIZED_JSON
    assert span.model_dump()["provenance"] == "normalized_json"
    # Round-trips from stored JSON (audit history records).
    restored = ClinicalEvidenceSpan.model_validate_json(span.model_dump_json())
    assert restored.provenance == EvidenceProvenance.NORMALIZED_JSON


def test_provenance_for_offset_marker_boundary():
    note = json.dumps(CPAP_NOTE)
    normalized = normalize_structured_note(note)
    marker_at = normalized.index(MARKER)
    assert provenance_for_offset(normalized, 0) == "original"
    assert provenance_for_offset(normalized, marker_at - 1) == "original"
    assert provenance_for_offset(normalized, marker_at) == "normalized_json"
    assert provenance_for_offset("plain narrative", 5) == "original"


def test_annotate_span_provenance():
    note = json.dumps(CPAP_NOTE)
    normalized = normalize_structured_note(note)
    flat_at = normalized.index("- sleep study AHI")
    spans = [_span("ahi_events_per_hour", 30), _span("- sleep study AHI", flat_at)]
    annotate_span_provenance(spans, normalized)
    assert spans[0].provenance == EvidenceProvenance.ORIGINAL
    assert spans[1].provenance == EvidenceProvenance.NORMALIZED_JSON


def test_declarative_json_spans_are_normalized_json():
    note = json.dumps(CPAP_NOTE)
    policy = DeclarativePolicyEngine.load_policy("LCD-L33829")
    assessments = DeclarativePolicyEngine.evaluate_policy(policy, note)
    spans = [s for a in assessments for s in a.verified_spans]
    assert spans
    assert all(s.provenance == EvidenceProvenance.NORMALIZED_JSON for s in spans)


def test_declarative_narrative_spans_stay_original():
    note = (
        "Patient has obstructive sleep apnea. AHI 22 events/hr on sleep study. "
        "Face-to-face clinical evaluation completed before the sleep study."
    )
    policy = DeclarativePolicyEngine.load_policy("LCD-L33829")
    assessments = DeclarativePolicyEngine.evaluate_policy(policy, note)
    spans = [s for a in assessments for s in a.verified_spans]
    assert spans
    assert all(s.provenance == EvidenceProvenance.ORIGINAL for s in spans)


def test_frontend_prefers_backend_provenance():
    # Logic lives in evidence-utils.js since the JS module split; app.js
    # only keeps a same-name wrapper delegating to it.
    js = Path("app/static/js/evidence-utils.js").read_text()
    fn = js[js.index("function evidenceProvenance(span, originalNote)"):]
    fn = fn[: fn.index("\n    function insufficientEvidenceText")]
    # Explicit backend field is checked before pattern/offset inference.
    assert fn.index("s.provenance") < fn.index("structured value:")
    assert "normalized" in fn and "original" in fn
