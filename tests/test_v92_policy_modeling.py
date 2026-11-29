"""
Unit tests for Suggestion Prompt v92 Policy Modeling:
- OR-groups, conditional exemptions, and medical_necessity vs technical roles.
- Note: MRI-BRAIN (test vii) and MRI-LUMBAR (test viii) vignette flip tests are OMITTED
  because Task 0 LCD verification returned NOT SUPPORTED (L34425) and PARTIAL (L34220).
- CCTA decoupling (test ix) IS included because Task 0 returned SUPPORTED (L33947).
"""

from __future__ import annotations

from app.agents.abstention_gate import (
    CalibratedAbstentionGate,
    evaluate_criteria_combination,
)
from app.schemas.contracts import (
    AdjudicationDecision,
    CriterionAssessment,
    DeterminationStatus,
    VerificationAuditResult,
)


def _make_assessment(
    code: str,
    status: DeterminationStatus,
    *,
    is_exclusion: bool = False,
    or_group: str | None = None,
    exempt_when_criterion_met: str | None = None,
    criterion_role: str = "medical_necessity",
    conf: float | None = None,
) -> CriterionAssessment:
    raw_conf = conf if conf is not None else (0.95 if status != DeterminationStatus.INSUFFICIENT_EVIDENCE else 0.50)
    return CriterionAssessment(
        criterion_id=code,
        criterion_code=code,
        name=code,
        description=f"Criterion {code}",
        is_exclusion=is_exclusion,
        status=status,
        clinical_rationale=f"Status {status.value}",
        raw_confidence=raw_conf,
        or_group=or_group,
        exempt_when_criterion_met=exempt_when_criterion_met,
        criterion_role=criterion_role,
    )


def _make_audit(code: str, conf: float = 0.95) -> VerificationAuditResult:
    return VerificationAuditResult(
        criterion_code=code,
        grounding_status=True,
        hallucination_flag=False,
        unverified_omission_flag=False,
        offset_drift_detected=False,
        semantic_support_passed=True,
        audit_notes="Verified",
        calibrated_confidence=conf,
    )


def test_v92_or_group_satisfied_by_one_met_member():
    """(i) An or_group with one MET member and one INSUFFICIENT member counts as satisfied."""
    items = [
        _make_assessment("CRIT-A", DeterminationStatus.MET, or_group="GRP-1"),
        _make_assessment("CRIT-B", DeterminationStatus.INSUFFICIENT_EVIDENCE, or_group="GRP-1"),
    ]
    combo = evaluate_criteria_combination(items)
    assert combo.or_groups_satisfied["GRP-1"] is True
    assert combo.all_mandatory_satisfied is True
    assert combo.insufficient_codes == []
    assert "CRIT-B" in combo.satisfied_via_combination_codes


def test_v92_or_group_insufficient_only_when_all_insufficient():
    """(ii) An or_group with ALL members INSUFFICIENT_EVIDENCE counts as INSUFFICIENT."""
    items = [
        _make_assessment("CRIT-A", DeterminationStatus.INSUFFICIENT_EVIDENCE, or_group="GRP-1"),
        _make_assessment("CRIT-B", DeterminationStatus.INSUFFICIENT_EVIDENCE, or_group="GRP-1"),
    ]
    combo = evaluate_criteria_combination(items)
    assert combo.or_groups_satisfied["GRP-1"] is False
    assert combo.all_mandatory_satisfied is False
    assert set(combo.insufficient_codes) == {"CRIT-A", "CRIT-B"}


def test_v92_exemption_applies_when_source_met():
    """(iii) A criterion with exempt_when_criterion_met counts as satisfied when its source criterion is MET."""
    items = [
        _make_assessment("CRIT-SRC", DeterminationStatus.MET),
        _make_assessment(
            "CRIT-DEP",
            DeterminationStatus.INSUFFICIENT_EVIDENCE,
            exempt_when_criterion_met="CRIT-SRC",
        ),
    ]
    combo = evaluate_criteria_combination(items)
    assert combo.all_mandatory_satisfied is True
    assert combo.insufficient_codes == []
    assert "CRIT-DEP" in combo.satisfied_via_combination_codes


def test_v92_exemption_does_not_apply_when_source_not_met():
    """(iv) A criterion with exempt_when_criterion_met does NOT count as satisfied when source is NOT_MET or INSUFFICIENT."""
    for src_status in (DeterminationStatus.NOT_MET, DeterminationStatus.INSUFFICIENT_EVIDENCE):
        items = [
            _make_assessment("CRIT-SRC", src_status),
            _make_assessment(
                "CRIT-DEP",
                DeterminationStatus.INSUFFICIENT_EVIDENCE,
                exempt_when_criterion_met="CRIT-SRC",
            ),
        ]
        combo = evaluate_criteria_combination(items)
        assert combo.all_mandatory_satisfied is False
        assert "CRIT-DEP" in combo.insufficient_codes
        assert "CRIT-DEP" not in combo.satisfied_via_combination_codes


def test_v92_technical_insufficient_does_not_trigger_gate():
    """(v) An INSUFFICIENT criterion with role 'technical' does not trigger the abstention gate's insufficiency deferral."""
    assessments = [
        _make_assessment("CRIT-MED", DeterminationStatus.MET),
        _make_assessment("CRIT-TECH", DeterminationStatus.INSUFFICIENT_EVIDENCE, criterion_role="technical"),
    ]
    audits = [
        _make_audit("CRIT-MED", conf=0.95),
        _make_audit("CRIT-TECH", conf=0.50),
    ]
    gate = CalibratedAbstentionGate(tau=0.85)
    decision, abstention, _raw, _cal, _reason, _notes = gate.evaluate(assessments, audits)
    assert decision == AdjudicationDecision.APPROVED
    assert abstention is False


def test_v92_technical_insufficient_is_recorded_as_flag():
    """(vi) An INSUFFICIENT technical criterion is recorded on the case/gate as a technical flag."""
    assessments = [
        _make_assessment("CRIT-MED", DeterminationStatus.MET),
        _make_assessment("CRIT-TECH", DeterminationStatus.INSUFFICIENT_EVIDENCE, criterion_role="technical"),
    ]
    audits = [
        _make_audit("CRIT-MED", conf=0.95),
        _make_audit("CRIT-TECH", conf=0.50),
    ]
    gate = CalibratedAbstentionGate(tau=0.85)
    decision, _abstention, _raw, _cal, _reason, notes = gate.evaluate(assessments, audits)
    assert decision == AdjudicationDecision.APPROVED
    assert "CRIT-TECH" in gate.last_technical_flags
    assert "CRIT-TECH" in (notes or "")


def test_v92_ccta_vignette_flips_to_approved():
    """(ix) Using v91 recorded assessments for DEV-NCD-CCTA-APP with split criteria, gate returns APPROVED."""
    assessments = [
        _make_assessment("CRIT-CCTA-01", DeterminationStatus.MET, criterion_role="medical_necessity"),
        _make_assessment("CRIT-CCTA-01-TECH", DeterminationStatus.INSUFFICIENT_EVIDENCE, criterion_role="technical"),
        _make_assessment("CRIT-CCTA-02", DeterminationStatus.MET, criterion_role="medical_necessity"),
        _make_assessment("CRIT-CCTA-EXCL-01", DeterminationStatus.NOT_MET, is_exclusion=True),
    ]
    audits = [
        _make_audit("CRIT-CCTA-01", conf=0.95),
        _make_audit("CRIT-CCTA-01-TECH", conf=0.50),
        _make_audit("CRIT-CCTA-02", conf=0.95),
        _make_audit("CRIT-CCTA-EXCL-01", conf=0.95),
    ]
    gate = CalibratedAbstentionGate(tau=0.85)
    decision, abstention, _raw, _cal, _reason, notes = gate.evaluate(assessments, audits)
    assert decision == AdjudicationDecision.APPROVED
    assert abstention is False
    assert "CRIT-CCTA-01-TECH" in gate.last_technical_flags
    assert "CRIT-CCTA-01-TECH" in (notes or "")


def test_v92_exemption_boundary_refractory_only_met():
    """
    (x) Boundary test: when MRIL-01 is MET via the 6-week-refractory branch ONLY (no red flag),
    a criterion configured with exempt_when_criterion_met='CRIT-MRIL-01' IS exempted because the
    mechanism checks criterion-level MET status and does not discriminate disjunctive sub-branches.
    """
    items = [
        _make_assessment("CRIT-MRIL-01", DeterminationStatus.MET),
        _make_assessment(
            "CRIT-MRIL-02",
            DeterminationStatus.INSUFFICIENT_EVIDENCE,
            exempt_when_criterion_met="CRIT-MRIL-01",
        ),
        _make_assessment("CRIT-MRIL-EXCL-01", DeterminationStatus.NOT_MET, is_exclusion=True),
    ]
    combo = evaluate_criteria_combination(items)
    assert combo.all_mandatory_satisfied is True
    assert "CRIT-MRIL-02" in combo.satisfied_via_combination_codes
