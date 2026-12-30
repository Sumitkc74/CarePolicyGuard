"""Backend clause_type on CriterionOut (evidence alignment).

The clause kind is derived server-side from source_section/threshold/text so
the frontend no longer has to guess: a definition clause must never be
presented as proof a threshold/requirement was met.
"""
from pathlib import Path

from app.schemas.contracts import ClauseType, CriterionOut, derive_clause_type

ROOT = Path(__file__).resolve().parents[1]


def test_definition_section_is_definition():
    assert derive_clause_type(source_section="Definitions") is ClauseType.DEFINITION
    assert derive_clause_type(source_section="Glossary of Terms") is ClauseType.DEFINITION


def test_definitional_excerpt_wins_over_threshold():
    # CPAP/AHI shape: threshold criterion quoting a definition excerpt.
    kind = derive_clause_type(
        source_section="Indications and Limitations of Coverage",
        source_text_excerpt=(
            "The apnea-hypopnea index (AHI) is defined as the average number "
            "of episodes of apnea and hypopnea per hour of sleep."
        ),
        description="AHI or RDI >= 15 events/hr",
        threshold=15.0,
        criterion_type="NUMERIC_THRESHOLD",
    )
    assert kind is ClauseType.DEFINITION


def test_explicit_threshold_is_threshold():
    assert derive_clause_type(
        source_text_excerpt="AHI or RDI >= 15 events/hr.",
        threshold=15.0,
    ) is ClauseType.THRESHOLD
    assert derive_clause_type(criterion_type="NUMERIC_THRESHOLD") is ClauseType.THRESHOLD


def test_threshold_wording_is_threshold():
    assert derive_clause_type(
        description="Documented ejection fraction of at least 35 percent.",
    ) is ClauseType.THRESHOLD
    assert derive_clause_type(description="BMI ≥ 35 kg/m2.") is ClauseType.THRESHOLD


def test_plain_requirement():
    assert derive_clause_type(
        source_section="Indications and Limitations of Coverage",
        source_text_excerpt="In-person clinical re-evaluation by the treating practitioner.",
        description="Documented face-to-face clinical evaluation prior to the sleep study.",
    ) is ClauseType.REQUIREMENT


def _criterion(**overrides):
    data = dict(
        id=1,
        criterion_code="CRIT-TEST-01",
        name="Test criterion",
        description="Documented face-to-face clinical evaluation.",
        clinical_intent="Confirm evaluation happened",
        is_exclusion=False,
        required_temporal_window="Prior to study",
        keywords="face-to-face",
        min_score=0.8,
    )
    data.update(overrides)
    return CriterionOut(**data)


def test_criterion_out_derives_clause_type_when_missing():
    assert _criterion().clause_type is ClauseType.REQUIREMENT
    assert _criterion(description="AHI >= 15 events/hr").clause_type is ClauseType.THRESHOLD
    assert _criterion(source_section="Definitions").clause_type is ClauseType.DEFINITION


def test_criterion_out_keeps_explicit_clause_type_and_serializes_value():
    crit = _criterion(clause_type="threshold")
    assert crit.clause_type is ClauseType.THRESHOLD
    assert crit.model_dump(mode="json")["clause_type"] == "threshold"


def test_frontend_prefers_backend_clause_type():
    # Logic lives in evidence-utils.js since the JS module split; app.js
    # only keeps a same-name wrapper delegating to it.
    js = (ROOT / "app/static/js/evidence-utils.js").read_text(encoding="utf-8")
    body = js.split("function classifyPolicyClause(clause, crit) {", 1)[1].split(
        "\n    function evidenceProvenance", 1
    )[0]
    assert "clause.clause_type" in body
    # Backend field is consulted before the text heuristic fallback.
    assert body.index("clause_type") < body.index("source_section")
