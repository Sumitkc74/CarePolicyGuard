"""Focused backend tests: centralized policy metadata, shared numerical
extraction (operators/ranges/units/negation/historical/conflicting), and
score_margin null when unavailable."""


import pytest
from fastapi.testclient import TestClient

from main import app
from app.agents.criteria_evaluator import CriteriaEvaluationAgent
from app.agents.critic_agent import CriticAgent
from app.core.clinical_core import ClinicalCoreEvaluator
from app.core.numerical_extraction import (
    AHI_TERMS,
    AhiClassification,
    classify_ahi_mentions,
    combine_mentions,
    extract_numeric_mentions,
    usable_mentions,
)
from app.core.policy_metadata import (
    PolicyMetadataRegistry,
    build_policy_metadata,
    derive_official_source_url,
    parse_official_id,
)
from app.schemas.contracts import (
    AdjudicationDecision,
    CriterionAssessment,
    DeterminationStatus,
    PolicyOut,
    PolicyShortlistResponse,
)

client = TestClient(app)

AHI_CRITERION = {
    "criterion_code": "CRIT-CPAP-01",
    "name": "Diagnostic Polysomnography (AHI/RDI)",
    "description": "AHI or RDI >= 15 events/hr, or AHI 5-14 with comorbidity",
    "required_temporal_window": "Diagnostic sleep study",
}
LVEF_CRITERION = {
    "criterion_code": "CRIT-ICD-01",
    "name": "Severe LV Systolic Dysfunction (LVEF)",
    "description": "LVEF <= 35%",
    "required_temporal_window": "Within past 12 months",
}


def _ahi_status(text):
    core = ClinicalCoreEvaluator.evaluate(AHI_CRITERION, text)
    agent = CriteriaEvaluationAgent().evaluate_criterion(AHI_CRITERION, text)
    assert core.status is agent.status, (text, core.clinical_rationale, agent.clinical_rationale)
    return core.status


# ---------------------------------------------------------------------------
# Shared numerical extraction component
# ---------------------------------------------------------------------------

def test_less_than_is_a_bound_not_the_exact_value():
    (mention,) = extract_numeric_mentions("AHI <15 events/hr", AHI_TERMS)
    assert mention.operator == "<"
    assert mention.value is None
    assert mention.bound == 15.0
    assert mention.high == 15.0 and not mention.high_inclusive
    assert mention.unit == "events/hr"
    assert mention.satisfies(">=", 15.0) is False
    assert mention.describe() == "<15 events/hr"


def test_operator_forms_and_interval_logic():
    cases = [
        ("AHI >= 15", ">=", True),
        ("AHI at least 15", ">=", True),
        ("AHI > 14", ">=", None),       # could be 14.5 or 20
        ("AHI < 20", ">=", None),       # straddles 15
        ("AHI no more than 14", ">=", False),
        ("AHI less than 5", ">=", False),
        ("AHI 15", ">=", True),
        ("LVEF >35%", "<=", False),
        ("LVEF <= 35%", "<=", True),
        ("LVEF < 40%", "<=", None),
    ]
    for text, operator, expected in cases:
        terms = AHI_TERMS if "AHI" in text else ("lvef",)
        threshold = 15.0 if "AHI" in text else 35.0
        (mention,) = extract_numeric_mentions(text, terms)
        assert mention.satisfies(operator, threshold) is expected, text


def test_ranges_units_and_formats():
    (mention,) = extract_numeric_mentions("AHI 5-14 events/hr", AHI_TERMS)
    assert (mention.low, mention.high, mention.value) == (5.0, 14.0, None)
    assert classify_ahi_mentions([mention]).classification is AhiClassification.BAND

    (mention,) = extract_numeric_mentions("AHI between 5 and 14", AHI_TERMS)
    assert (mention.low, mention.high) == (5.0, 14.0)

    (mention,) = extract_numeric_mentions(
        "Apnea-Hypopnea Index (AHI): 28.4 events per hour", AHI_TERMS
    )
    assert mention.value == 28.4 and mention.unit == "events/hr"

    (mention,) = extract_numeric_mentions("ahi_events_per_hour: 22", AHI_TERMS)
    assert mention.value == 22.0 and mention.unit == "events/hr"

    (mention,) = extract_numeric_mentions("AHI ~15 events/hr", AHI_TERMS)
    assert mention.is_approximate and mention.value == 15.0

    # A scale denominator is not a measurement.
    assert extract_numeric_mentions("AHI 16/24", AHI_TERMS) == []


def test_negation_historical_family_hypothetical_flags():
    (mention,) = extract_numeric_mentions("No AHI 34 documented.", AHI_TERMS)
    assert mention.is_negated and usable_mentions([mention]) == []

    (mention,) = extract_numeric_mentions("AHI was 34 in 2019.", AHI_TERMS)
    assert mention.is_historical
    assert classify_ahi_mentions([mention]).classification is AhiClassification.HISTORICAL_ONLY

    mentions = extract_numeric_mentions("Previously AHI 34, now AHI 8.", AHI_TERMS)
    assert [m.is_historical for m in mentions] == [True, False]
    assert classify_ahi_mentions(mentions).classification is AhiClassification.BAND

    # Negation of a different finding does not negate the measurement.
    (mention,) = extract_numeric_mentions("No hypertension, AHI 34.", AHI_TERMS)
    assert not mention.is_negated

    (mention,) = extract_numeric_mentions("Mother has AHI 40.", AHI_TERMS)
    assert mention.is_family_history

    (mention,) = extract_numeric_mentions("If AHI >= 15 then start CPAP.", AHI_TERMS)
    assert mention.is_hypothetical


def test_conflicting_and_consistent_mentions():
    mentions = extract_numeric_mentions("AHI 8. Repeat study AHI 34.", AHI_TERMS)
    assert combine_mentions(mentions) is None
    assert classify_ahi_mentions(mentions).classification is AhiClassification.CONFLICTING

    mentions = extract_numeric_mentions("AHI 20 events/hr. AHI >= 15 confirmed.", AHI_TERMS)
    combined = combine_mentions(mentions)
    assert combined is not None and combined.value == 20.0


# ---------------------------------------------------------------------------
# Wired AHI / LVEF sites (clinical_core + criteria_evaluator agree)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "text,expected",
    [
        ("Diagnostic PSG shows AHI <15 events/hr.", DeterminationStatus.INSUFFICIENT_EVIDENCE),
        ("Diagnostic PSG shows AHI >= 15 events/hr.", DeterminationStatus.MET),
        ("Diagnostic PSG shows AHI 34.2 events/hr.", DeterminationStatus.MET),
        ("AHI 5-14 events/hr with hypertension.", DeterminationStatus.MET),
        ("AHI 8 events/hr. Denies hypertension, stroke and daytime sleepiness.",
         DeterminationStatus.NOT_MET),
        ("AHI <5 events/hr.", DeterminationStatus.NOT_MET),
        ("AHI 8 events/hr. Repeat AHI 34 events/hr.", DeterminationStatus.INSUFFICIENT_EVIDENCE),
        ("AHI was 34 events/hr in 2019.", DeterminationStatus.INSUFFICIENT_EVIDENCE),
        ("No AHI 34 documented.", DeterminationStatus.INSUFFICIENT_EVIDENCE),
        ("AHI >10 events/hr with hypertension.", DeterminationStatus.MET),
        ("AHI >10 events/hr.", DeterminationStatus.INSUFFICIENT_EVIDENCE),
    ],
)
def test_ahi_sites(text, expected):
    # criteria_evaluator NOT_MET for explicitly negated comorbidities is
    # stricter than clinical_core's deferral; both are non-MET.
    if expected is DeterminationStatus.NOT_MET and "Denies" in text:
        core = ClinicalCoreEvaluator.evaluate(AHI_CRITERION, text)
        agent = CriteriaEvaluationAgent().evaluate_criterion(AHI_CRITERION, text)
        assert core.status is DeterminationStatus.INSUFFICIENT_EVIDENCE
        assert agent.status is DeterminationStatus.NOT_MET
        return
    if text.startswith("No AHI"):
        # Explicitly negated measurement: core defers, agent's generic
        # negation pre-check marks NOT_MET.  Neither may call it MET.
        core = ClinicalCoreEvaluator.evaluate(AHI_CRITERION, text)
        agent = CriteriaEvaluationAgent().evaluate_criterion(AHI_CRITERION, text)
        assert core.status is DeterminationStatus.INSUFFICIENT_EVIDENCE
        assert agent.status is DeterminationStatus.NOT_MET
        return
    assert _ahi_status(text) is expected


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Echocardiogram shows LVEF >35%.", DeterminationStatus.NOT_MET),
        ("Echocardiogram shows LVEF <= 35%.", DeterminationStatus.MET),
        ("Echocardiogram shows LVEF 30%.", DeterminationStatus.MET),
        ("Echocardiogram shows LVEF <40%.", DeterminationStatus.INSUFFICIENT_EVIDENCE),
        ("LVEF 55%. Repeat LVEF 25%.", DeterminationStatus.INSUFFICIENT_EVIDENCE),
        ("LVEF was 25% in 2019.", DeterminationStatus.INSUFFICIENT_EVIDENCE),
    ],
)
def test_lvef_sites(text, expected):
    core = ClinicalCoreEvaluator.evaluate(LVEF_CRITERION, text)
    agent = CriteriaEvaluationAgent().evaluate_criterion(LVEF_CRITERION, text)
    assert core.status is expected, core.clinical_rationale
    assert agent.status is expected, agent.clinical_rationale


def test_declarative_engine_operator_handling():
    from app.services.declarative_engine import DeclarativePolicyEngine

    policy = DeclarativePolicyEngine.load_policy("LCD-L33829")
    criterion = next(c for c in policy.criteria if c.criterion_code == "CRIT-CPAP-01")
    assert DeclarativePolicyEngine.evaluate(
        criterion, "Sleep study AHI <15 events/hr."
    ).status is DeterminationStatus.INSUFFICIENT_EVIDENCE
    assert DeclarativePolicyEngine.evaluate(
        criterion, "Sleep study AHI >= 15 events/hr."
    ).status is DeterminationStatus.MET


def _assessment(code, name, status):
    return CriterionAssessment(
        criterion_id=code,
        criterion_code=code,
        name=name,
        description="",
        is_exclusion=False,
        required_temporal_window="",
        status=status,
        verified_spans=[],
        clinical_rationale="",
        raw_confidence=1.0,
    )


def test_critic_denial_challenge_respects_operators():
    critic = CriticAgent()
    unmet = [_assessment("CRIT-CPAP-01", "Diagnostic Polysomnography (AHI)", DeterminationStatus.NOT_MET)]
    # A bound below the threshold never challenges the denial.
    result = critic.critique(
        AdjudicationDecision.DENIED, unmet,
        "Diagnostic studies: polysomnography AHI <15 events/hr.", "LCD-L33829",
    )
    assert result["falsification_detected"] is False
    # A bound at/above the threshold does.
    result = critic.critique(
        AdjudicationDecision.DENIED, unmet,
        "Diagnostic studies: polysomnography AHI >= 15 events/hr.", "LCD-L33829",
    )
    assert result["falsification_detected"] is True


def test_critic_discordance_is_per_entity_and_interval_aware():
    critic = CriticAgent()
    met = [_assessment("CRIT-CPAP-01", "AHI", DeterminationStatus.MET)]
    # Different entities with distant values are not a discordance.
    result = critic.critique(
        AdjudicationDecision.APPROVED, met,
        "LVEF 20%. AHI 40 events/hr.", "LCD-L33829",
    )
    assert not any("discordance" in o for o in result["objections"])
    # Same entity, disjoint with a wide gap: discordance.
    result = critic.critique(
        AdjudicationDecision.APPROVED, met,
        "AHI 8 events/hr. Repeat study AHI 40 events/hr.", "LCD-L33829",
    )
    assert any("discordance" in o for o in result["objections"])
    # Adjacent bounds disagree but have no numeric swing: no discordance.
    result = critic.critique(
        AdjudicationDecision.APPROVED, met,
        "AHI <15 events/hr. AHI >= 15 events/hr.", "LCD-L33829",
    )
    assert not any("discordance" in o for o in result["objections"])


# ---------------------------------------------------------------------------
# Centralized policy metadata
# ---------------------------------------------------------------------------

def test_registry_covers_catalog_with_official_fields():
    all_metadata = PolicyMetadataRegistry.all()
    assert len(all_metadata) == 60
    for meta in all_metadata:
        assert meta.internal_id
        assert meta.official_id, meta.internal_id
        assert meta.policy_type in ("LCD", "NCD"), meta.internal_id
        assert meta.title and meta.jurisdiction, meta.internal_id
        assert meta.version and meta.effective_date, meta.internal_id
        assert meta.official_source_url, meta.internal_id
        assert meta.source_url_basis == "cms_reference.url", meta.internal_id
        # Stored URL always matches the verified MCD pattern for its id.
        assert meta.official_source_url == derive_official_source_url(
            meta.mcd_id, meta.mcd_id_kind
        ), meta.internal_id


def test_official_type_can_differ_from_internal_prefix():
    meta = PolicyMetadataRegistry.get("LCD-L33829")
    assert meta.official_id == "LCD L33718 (MCD lcdid=33718)"
    assert meta.policy_type == "LCD" and meta.mcd_id == 33718
    assert meta.official_source_url.endswith("/view/lcd.aspx?lcdid=33718")

    meta = PolicyMetadataRegistry.get("NCD-CATARACT")
    assert meta.policy_type == "LCD"  # officially an LCD despite the prefix

    meta = PolicyMetadataRegistry.get("LCD-LUMBAR-DECOMP")
    assert meta.policy_type == "NCD"
    assert meta.official_source_url.endswith("/view/ncd.aspx?ncdid=358")


def test_unknown_policy_metadata_is_null_not_invented():
    meta = PolicyMetadataRegistry.get("NOPE-404")
    assert meta.internal_id == "NOPE-404"
    assert meta.official_id is None and meta.policy_type is None
    assert meta.official_source_url is None and meta.source_url_basis is None
    assert meta.version is None and meta.effective_date is None


def test_url_derivation_only_from_parseable_mcd_id():
    meta = build_policy_metadata(
        "LCD-EXAMPLE", official_id="LCD L12345 (MCD lcdid=12345)", policy_doc={}
    )
    assert meta.official_source_url == (
        "https://www.cms.gov/medicare-coverage-database/view/lcd.aspx?lcdid=12345"
    )
    assert meta.source_url_basis == "derived_from_mcd_id"

    # Unparseable or internally inconsistent citations derive nothing.
    assert parse_official_id("LCD L12345")["mcd_id"] is None
    assert parse_official_id("LCD L12345 (MCD ncdid=12345)")["mcd_id"] is None
    assert derive_official_source_url(None, "lcdid") is None
    meta = build_policy_metadata("X", official_id="not a citation", policy_doc={})
    assert meta.official_source_url is None and meta.policy_type is None


def test_policies_endpoint_exposes_centralized_metadata():
    res = client.get("/api/v1/policies")
    assert res.status_code == 200
    policies = {p["policy_id"]: p for p in res.json()}
    cpap = policies["LCD-L33829"]
    assert cpap["internal_id"] == "LCD-L33829"
    assert cpap["official_id"] == "LCD L33718 (MCD lcdid=33718)"
    assert cpap["official_cms_id"] == cpap["official_id"]
    assert cpap["policy_type"] == "LCD"
    assert cpap["official_document_number"] == "L33718"
    assert cpap["mcd_id"] == 33718 and cpap["mcd_id_kind"] == "lcdid"
    assert cpap["official_title"]
    assert cpap["jurisdiction"] and cpap["jurisdiction_authority"]
    assert cpap["version"] == cpap["policy_version"]
    assert cpap["effective_date"] == "2015-10-01"
    assert cpap["official_source_url"].endswith("/view/lcd.aspx?lcdid=33718")
    assert cpap["source_url_basis"] == "cms_reference.url"

    single = client.get("/api/v1/policies/NCD-240.2")
    assert single.status_code == 200
    body = single.json()
    assert body["policy_type"] == "NCD"
    assert body["official_source_url"].endswith("/view/ncd.aspx?ncdid=169")


def test_policy_out_version_not_defaulted():
    out = PolicyOut(
        id=1, policy_id="X-1", title="t", jurisdiction="j",
        effective_date="2024-01-01", description="d", category="c", criteria=[],
    )
    assert out.policy_version is None and out.version is None
    assert out.internal_id == "X-1" and out.official_id is None


# ---------------------------------------------------------------------------
# score_margin null when unavailable
# ---------------------------------------------------------------------------

def _candidate(policy_id, score):
    return {
        "rank": 1, "policy_id": policy_id, "policy_title": policy_id,
        "unified_score": score, "reranked_score": score,
        "coverage_display": "1 of 2 criteria have supporting text",
        "supported_criteria_count": 1, "total_criteria_count": 2,
        "coverage_ratio": 0.5, "matching_phrases": ["x"],
    }


def test_score_margin_null_without_runner_up():
    single = PolicyShortlistResponse(
        status="PRESELECTED", preselection_margin=1.0, score_margin=1.0,
        shortlist=[_candidate("NCD-20.4", 0.9)], message="m",
    )
    assert single.score_margin is None
    assert single.preselection_margin is None
    assert single.runner_up_policy_id is None
    assert single.model_dump()["score_margin"] is None

    empty = PolicyShortlistResponse(status="NO_GOVERNING_POLICY", message="m")
    assert empty.score_margin is None and empty.runner_up_policy_id is None

    pair = PolicyShortlistResponse(
        status="PRESELECTED", preselection_margin=0.2,
        shortlist=[_candidate("NCD-20.4", 0.9), _candidate("NCD-20.7", 0.7)],
        message="m",
    )
    assert pair.score_margin == 0.2
    assert pair.runner_up_policy_id == "NCD-20.7"


def test_shortlist_service_margin_null_for_empty_and_single(monkeypatch):
    from app.services import policy_shortlist_service as service_module
    from app.services.policy_shortlist_service import PolicyShortlistService

    empty = PolicyShortlistService.compute_shortlist("")
    assert empty["score_margin"] is None
    assert empty["preselection_margin"] is None
    assert empty["runner_up_policy_id"] is None

    # Single qualifying candidate (retrievers faked to one hit so the test
    # needs no embedding model): no runner-up, so every margin is null,
    # never the previously fabricated 1.0.
    class FakeHybrid:
        def __init__(self, db=None):
            pass

        def retrieve_hybrid(self, text, top_k=30):
            return [{"policy_id": "LCD-L33829", "rrf_score": 0.03}]

    class FakeRetriever:
        def __init__(self, db=None):
            pass

        def _lexical_taxonomy_search(self, text):
            return [{
                "policy_id": "LCD-L33829",
                "relevance_score": 0.9,
                "matched_terms": ["ahi", "cpap"],
            }]

    monkeypatch.setattr(service_module, "HybridPolicyRetriever", FakeHybrid)
    monkeypatch.setattr(service_module, "PolicyRetrievalAgent", FakeRetriever)

    single = PolicyShortlistService.compute_shortlist(
        "Severe obstructive sleep apnea. Diagnostic polysomnography AHI 34 "
        "events/hr. Face-to-face evaluation completed. Prescribing CPAP.",
        top_k=5,
    )
    assert len(single["shortlist"]) == 1
    assert single["score_margin"] is None
    assert single["preselection_margin"] is None
    assert single["pre_margin"] is None
    assert single["post_margin"] is None
    assert single["runner_up_policy_id"] is None
    assert "1.000" not in single["message"]
