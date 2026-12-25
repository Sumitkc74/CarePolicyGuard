"""Verifier on/off toggle (paired ablation): default ON unchanged, OFF
bypasses Agent 3 audit/debate + semantic disqualification, Gate A exact-span
grounding stays in both arms, production/hosted forces ON."""
import pytest

from app.agents.adversarial_verifier import AdversarialVerificationAgent, verifier_enabled
from app.core.config import settings
from app.schemas.contracts import ClinicalEvidenceSpan, CriterionAssessment, DeterminationStatus

NOTE = "FAMILY HISTORY: Father had severe heart failure and documented LVEF 22%."


def _assessment(span_text, note=NOTE, status=DeterminationStatus.MET):
    start = note.find(span_text)
    span = ClinicalEvidenceSpan(
        source_text=span_text,
        start_char=start if start >= 0 else 0,
        end_char=(start + len(span_text)) if start >= 0 else len(span_text),
        clinical_section="Family History",
    )
    return CriterionAssessment(
        criterion_id="CRIT-LVEF",
        criterion_code="CRIT-LVEF",
        name="LVEF <= 35%",
        description="Left ventricular ejection fraction <= 35%",
        is_exclusion=False,
        status=status,
        verified_spans=[span],
        clinical_rationale="LVEF cited.",
        raw_confidence=1.0,
    )


@pytest.fixture
def verifier_off(monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_VERIFIER", False)
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", False)
    assert verifier_enabled() is False


def test_default_verifier_on():
    assert settings.ENABLE_VERIFIER is True
    assert verifier_enabled() is True


def test_on_semantic_disqualification_unchanged():
    # Family-history span is exact (Gate A passes) but semantically invalid:
    # ON arm disqualifies it.
    agent = AdversarialVerificationAgent()
    assessment = _assessment("LVEF 22%")
    audit = agent.audit_assessment(assessment, {}, NOTE)
    assert audit.grounding_status is True
    assert audit.semantic_support_passed is False
    assert assessment.status == DeterminationStatus.INSUFFICIENT_EVIDENCE


def test_off_bypasses_semantic_disqualification(verifier_off):
    agent = AdversarialVerificationAgent()
    assessment = _assessment("LVEF 22%")
    audit = agent.audit_assessment(assessment, {}, NOTE)
    assert audit.grounding_status is True
    assert "VERIFIER OFF" in audit.audit_notes
    assert "not run" in (audit.semantic_audit_notes or "")
    # No disqualification in the off arm.
    assert assessment.status == DeterminationStatus.MET


def test_off_gate_a_still_rejects_ungrounded(verifier_off):
    agent = AdversarialVerificationAgent()
    assessment = _assessment("LVEF 10%")  # fabricated: not in NOTE
    audit = agent.audit_assessment(assessment, {}, NOTE)
    assert audit.hallucination_flag is True
    assert audit.grounding_status is False
    assert assessment.status == DeterminationStatus.INSUFFICIENT_EVIDENCE
    assert assessment.verified_spans == []


def test_off_debate_loop_bypassed(verifier_off):
    agent = AdversarialVerificationAgent()
    assessment = _assessment("LVEF 22%")
    audits, debates = agent.debate_and_verify(
        assessments=[assessment], criteria_defs=[{}], ehr_narrative=NOTE, max_rounds=3
    )
    assert debates == []
    assert audits[0].debate_rounds == []
    assert assessment.status == DeterminationStatus.MET


def test_hosted_and_production_force_on(monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_VERIFIER", False)
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", True)  # hosted demo
    assert verifier_enabled() is True
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", False)
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert verifier_enabled() is True


def test_settings_validator_forces_on_in_production(monkeypatch):
    from app.core.config import Settings

    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("ENABLE_VERIFIER", "false")
    monkeypatch.delenv("ENABLE_REMOTE_LLM_EGRESS", raising=False)
    assert Settings().ENABLE_VERIFIER is True
