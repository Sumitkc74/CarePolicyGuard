import re
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DeterminationStatus(str, Enum):
    MET = "MET"
    NOT_MET = "NOT_MET"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"

class AdjudicationDecision(str, Enum):
    APPROVED = "APPROVED"
    DENIED = "DENIED"
    DEFERRED_TO_HUMAN = "DEFERRED_TO_HUMAN"

class EvidenceProvenance(str, Enum):
    """Where an evidence span's text came from.

    ORIGINAL: verbatim slice of the note as submitted.
    NORMALIZED_JSON: slice of a flattened evidence line generated from
    structured JSON/doc_facts input -- not a verbatim original quotation.
    """
    ORIGINAL = "original"
    NORMALIZED_JSON = "normalized_json"

class ClinicalEvidenceSpan(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source_text: str = Field(..., description="Exact clinical text extracted from patient note")
    start_char: int = Field(..., description="Exact 0-indexed start character offset in original note")
    end_char: int = Field(..., description="Exact 0-indexed end character offset in original note")
    clinical_section: str = Field(default="Clinical Note", description="EHR section where evidence was found")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Confidence in this span")
    semantic_support_passed: bool = Field(default=True, description="True if semantic validation (subject, timing, modality, negation, range) passes")
    subject_valid: bool = Field(default=True, description="True if experiencer is the patient, not family history or other party")
    timing_valid: bool = Field(default=True, description="True if event is actual/current, not future planned or resolved historical")
    modality_valid: bool = Field(default=True, description="True if modality is confirmed, not hypothetical or conditional")
    negation_valid: bool = Field(default=True, description="True if unnegated in active clinical clause")
    value_in_range: bool = Field(default=True, description="True if numeric measurement falls within statutory threshold")
    semantic_invalidation_reasons: list[str] = Field(default_factory=list, description="Specific semantic failure reasons if disqualified")
    provenance: EvidenceProvenance = Field(default=EvidenceProvenance.ORIGINAL, description="original = verbatim submitted note text; normalized_json = generated flattened line from structured JSON/doc_facts")

    @model_validator(mode="after")
    def derive_confidence(self):
        checks = [self.semantic_support_passed, self.subject_valid, self.timing_valid, self.modality_valid, self.negation_valid, self.value_in_range, self.end_char - self.start_char == len(self.source_text)]
        self.confidence = sum(checks) / len(checks)
        return self

class CriterionAssessment(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    criterion_id: int | str = Field(..., description="Unique criterion identifier")
    criterion_code: str = Field(..., description="Short code, e.g. CRIT-ICD-01")
    name: str = Field(default="", description="Criterion display name")
    description: str = Field(..., description="Full text description of policy criterion")
    is_exclusion: bool = Field(default=False, description="True if meeting this criterion excludes coverage")
    required_temporal_window: str = Field(default="Not specified", description="Required temporal preconditions")
    status: DeterminationStatus = Field(..., description="Evaluation status (MET, NOT_MET, INSUFFICIENT_EVIDENCE)")
    verified_spans: list[ClinicalEvidenceSpan] = Field(default_factory=list, description="Verified character-anchored clinical citations")
    clinical_rationale: str = Field(..., description="Reasoning mapping clinical facts to policy requirement")
    raw_confidence: float = Field(..., ge=0.0, le=1.0, description="Uncalibrated model confidence score")
    temporal_window_met: bool | None = Field(default=None, description="Whether temporal prerequisite was satisfied")
    tool_selection: dict[str, Any] | None = Field(default=None, description="Agent 2 autonomous tool selection decisions (methods, order, rationale)")
    debate_rounds: list[dict[str, Any]] = Field(default_factory=list, description="Agent 3 multi-round adversarial verification debate audit trail")
    or_group: str | None = Field(default=None, description="Optional disjunctive OR-group identifier")
    exempt_when_criterion_met: str | None = Field(default=None, description="Criterion code whose MET status satisfies/exempts this criterion")
    criterion_role: str = Field(default="medical_necessity", description="Criterion role: 'medical_necessity' or 'technical'")

    @model_validator(mode="after")
    def derive_raw_confidence(self):
        # Evidence score, not a guessed probability: decided + grounded = 1; undecided = 0.
        self.raw_confidence = 1.0 if self.status in (DeterminationStatus.MET, DeterminationStatus.NOT_MET) else 0.0
        return self

class VerificationAuditResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    criterion_code: str = Field(..., description="Code of audited criterion")
    grounding_status: bool = Field(..., description="True if evidence spans match character-for-character against source text")
    hallucination_flag: bool = Field(..., description="True if claimed evidence does not exist in EHR note")
    unverified_omission_flag: bool = Field(..., description="True if criterion was marked NOT_MET but salient clinical terms exist in note without citation")
    offset_drift_detected: bool = Field(..., description="True if text exists but start/end offsets drift from slice")
    discordance_flag: bool = Field(default=False, description="True if conflicting diagnostic measurements or internal contradictions exist across sections")
    contradiction_detected: bool = Field(default=False, description="True if semantic contradiction detected")
    healed_offset_drift: bool = Field(default=False, description="True if offset drift was autonomously healed by feedback loop")
    semantic_support_passed: bool = Field(default=True, description="True if all supporting evidence spans pass semantic integrity checks")
    semantic_audit_notes: str | None = Field(default=None, description="Detailed semantic breakdown (subject, timing, modality, negation, range)")
    discordance_details: str | None = Field(default=None, description="Specific details of conflicting clinical values or dates")
    audit_notes: str = Field(..., description="Detailed adversarial verification audit findings")
    calibrated_confidence: float | None = Field(default=None, ge=0.0, le=1.0, description="Confidence recalibrated after adversarial penalization (null if uncalibrated)")
    sufficiency_score: float = Field(default=0.0, ge=0.0, le=1.0, description="Heuristic sufficiency score for this criterion")
    debate_rounds: list[dict[str, Any]] = Field(default_factory=list, description="Agent 3 multi-round adversarial verification debate audit trail")

class CodingMatch(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    description: str
    status: str  # "COVERED", "NON_COVERED", "UNSPECIFIED"
    rationale: str

class BillingValidationResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    policy_id: str
    is_billing_compliant: bool
    is_cpt_covered: bool
    is_icd10_covered: bool
    detected_cpt_codes: list[CodingMatch] = Field(default_factory=list)
    detected_icd10_codes: list[CodingMatch] = Field(default_factory=list)
    carc_codes: list[dict[str, str]] = Field(default_factory=list)
    rarc_codes: list[dict[str, str]] = Field(default_factory=list)
    billing_advisory: str

class TimelineMilestone(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_type: str
    event_label: str
    event_date: str
    evaluation_date: str
    elapsed_days: int
    required_days: int
    deficit_days: int
    status: str  # "SATISFIED", "WAITING_PERIOD_UNMET", "NOT_SPECIFIED"
    citation: str
    advisory: str

class TimelineAnalysisResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    policy_id: str
    all_waiting_periods_satisfied: bool
    milestones: list[TimelineMilestone] = Field(default_factory=list)
    overall_timeline_advisory: str

class FinalAdjudication(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    case_id: str = Field(..., description="Unique deterministic case adjudication identifier")
    patient_id: str | None = Field(default=None, description="Authentic unmasked patient identifier / MRN for licensed clinical signers")
    patient_name: str | None = Field(default=None, description="Patient legal name for licensed clinician attestation")
    patient_id_masked: str = Field(..., description="Sanitized/masked patient identifier")
    policy_id: str = Field(..., description="Governing Medicare policy ID (e.g., NCD-20.4)")
    policy_title: str = Field(..., description="Full official Medicare policy title")
    adjudication_decision: AdjudicationDecision = Field(..., description="Final decision: APPROVED, DENIED, or DEFERRED_TO_HUMAN")
    abstention_status: bool = Field(..., description="True if autonomous decision was withheld and deferred to human review")
    raw_aggregate_confidence: float = Field(..., ge=0.0, le=1.0, description="Average uncalibrated extraction confidence")
    calibrated_aggregate_confidence: float | None = Field(default=None, ge=0.0, le=1.0, description="Empirical post-hoc calibrated confidence (only populated when fitted on held-out validation data; null otherwise)")
    calibrated_confidence_explanation: str | None = Field(default="No empirical calibration model fitted on held-out validation data; reporting heuristic sufficiency score", description="Explanation of calibration provenance or why calibrated_aggregate_confidence is null")
    abstention_threshold: float = Field(default=0.85, description="Operating sufficiency threshold tau below which system abstains")
    abstention_reason: str | None = Field(default=None, description="Detailed trigger rationale if abstention was activated")
    criterion_assessments: list[CriterionAssessment] = Field(default_factory=list, description="Criterion-by-criterion evaluation breakdown")
    verification_audits: list[VerificationAuditResult] = Field(default_factory=list, description="Adversarial verification results per criterion")
    audit_hash: str = Field(..., description="Cryptographic SHA-256 chain-of-custody seal over adjudication bundle")
    required_clinician_action_notes: str | None = Field(default=None, description="Actionable checklist items for clinical auditor")
    execution_time_ms: float = Field(default=0.0, description="Total pipeline latency in milliseconds")
    sanitized_ehr_text: str = Field(..., description="PHI-sanitized patient EHR note used in evaluation")
    timestamp: datetime = Field(..., description="Adjudication execution timestamp")
    billing_validation: BillingValidationResult | None = None
    timeline_analysis: TimelineAnalysisResult | None = None
    carc_codes: list[dict[str, str]] = Field(default_factory=list)
    rarc_codes: list[dict[str, str]] = Field(default_factory=list)
    execution_mode: str = Field(default="deterministic", description="Adjudication engine utilized: deterministic or state_machine")
    state_transitions: list[dict[str, Any]] | None = Field(default=None, description="State machine audit transitions if executed under state_machine mode")
    retrieval_insights: dict[str, Any] | None = Field(default=None, description="Hybrid retrieval candidate ranking if policy was auto-discovered")
    technical_flags: list[str] = Field(default_factory=list, description="Technical criteria with INSUFFICIENT_EVIDENCE recorded for visibility")

    # Honest Scope & Sign-off Gate Architecture (Task 1 & Task 6)
    determination_stage: str = Field(
        default="PROVISIONAL",
        description="Determination release lifecycle stage: 'PROVISIONAL' (system output, non-releasable pre-check) or 'FINAL' (released only after recorded human sign-off)"
    )
    is_releasable: bool = Field(
        default=False,
        description="True only if human sign-off has occurred; provisional determinations cannot be released or exported as final"
    )
    determination_scope: str = Field(
        default="Checked: curated CMS statutory criteria. Not checked: plan-specific rules, member eligibility, network status. Requires human clinical review and sign-off before official transmission.",
        description="Explicit scope of checked CMS criteria vs unchecked plan/eligibility rules"
    )
    human_sign_off_status: str = Field(
        default="PENDING_CLINICAL_SIGN_OFF",
        description="Human sign-off status: PENDING_CLINICAL_SIGN_OFF, SIGNED_OFF, or OVERRIDDEN"
    )
    signed_off_by: str | None = Field(default=None, description="Name or identifier of licensed clinician who reviewed and signed off")
    signed_off_at: str | None = Field(default=None, description="Timestamp of clinical sign-off")
    audit_hash_type: str = Field(
        default="tamper_evident_integrity_seal",
        description="Tamper-evident record hash certifying post-creation integrity and reproducibility, not medical correctness"
    )
    plain_language_disclaimer: str = Field(
        default=(
            "Notice: This coverage determination pre-check is based solely on curated CMS coverage criteria. "
            "Plan-specific coverage rules and real-time patient eligibility were not evaluated. "
            "This output requires review and sign-off by a licensed clinical professional before any authorization or claim submission."
        ),
        description="Mandatory plain-language clinical disclaimer"
    )

    # Heuristic Sufficiency Reporting (Task 2)
    score_type: str = Field(
        default="sufficiency_score",
        description="Explicit classification of confidence score: sufficiency_score (heuristic criteria weight) rather than calibrated probability"
    )
    sufficiency_score: float = Field(default=0.0, ge=0.0, le=1.0, description="Heuristic sufficiency score based on verified criteria")
    sufficiency_formula: str = Field(
        default="criteria_sufficiency_weighted_sum / total_applicable_criteria",
        description="Documented formula for sufficiency score computation"
    )
    criteria_met_count: int = Field(default=0, description="Count of criteria meeting statutory requirements")
    criteria_total_count: int = Field(default=0, description="Total criteria evaluated")
    missing_criteria: list[str] = Field(default_factory=list, description="Codes of missing criteria required for coverage")
    insufficient_criteria: list[str] = Field(default_factory=list, description="Codes of criteria with insufficient documentation")
    deferral_reason: str | None = Field(default=None, description="Clinical reason for deferral if deferred to human")

    # Multi-Agent Coordination & Disagreement Tracking (Task 4)
    critic_findings: dict[str, Any] | None = Field(default=None, description="Critic agent counter-evidence and falsification audit findings")
    agent_disagreements: list[dict[str, Any]] = Field(default_factory=list, description="Recorded agent disagreements resolved by deterministic veto")
    action_required_questions: list[str] = Field(default_factory=list, description="Targeted clinical questions formulated by MissingEvidenceAgent for human reviewer")
    human_override: dict[str, Any] | None = Field(default=None, description="Recorded human override preserving original system determination")
    original_system_output_json: str | None = Field(default=None, description="Byte-identical JSON serialization of original system determination prior to human override")

    # Task 1 & Task 2: Gated LLM Proposal & Autonomous Agentic Decisions
    llm_proposal_metadata: dict[str, Any] | None = Field(default=None, description="LLM proposal runtime audit: enabled flag, model, timeout, proposal counts, gate outcomes")
    agentic_audit_trail: dict[str, Any] | None = Field(default=None, description="Autonomous agentic decisions: Agent 2 tool selections, Agent 3 multi-round debates, Agent 4 queue priority")
    candidate_tau_analysis: dict[str, Any] | None = Field(default=None, description="Agent 4 candidate tau derived on development data reported alongside operative 0.85")
    message_board: list[dict[str, Any]] | None = Field(default=None, description="Task 1: Shared chronological message board recording all agent communication")
    policy_shortlist: list[dict[str, Any]] | None = Field(default=None, description="Task 5: Shortlist of candidate Medicare policies evaluated with unified scores and criteria coverage")
    policy_choice_metadata: dict[str, Any] | None = Field(default=None, description="Task 5: Persistence of who chose the policy (clinician vs auto), margin, coverage, and timestamp")
    explainability: dict[str, Any] | None = Field(default=None, description="Task 1: Measurable explainability fields (deferral_reason, criteria_counts, unproven_mandatory, calibrated_confidence, why, missing_items)")
    policy_version: str | None = Field(default=None, description="Governing Medicare policy version; null when not recorded on the policy definition")
    policy_version_provenance: str | None = Field(default=None, description="Legacy-default provenance label for policy_version (see app.core.legacy_provenance); label only, stored rows never rewritten")
    engine_version: str | None = Field(default=None, description="Model/pipeline version recorded at evaluation; null when not recorded")
    note_version: str | None = Field(default=None, description="SHA-256 integrity hash of sanitized EHR note text")
    run_id: str | None = Field(default=None, description="Unique execution run identifier")
    run_number: int = Field(default=1, description="Sequential evaluation run index for this case")
    evaluation_label: str = Field(default="Coverage Criteria Evaluation", description="Official report type label")
    agent_trace: list[dict[str, Any]] | None = Field(default=None, description="Detailed per-criterion agent debate & verification trace")
    human_assessment: dict[str, Any] | None = Field(default=None, description="Separate clinician assessment record attached to run")

# Request / Response DTOs
class PolicyShortlistCandidate(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    rank: int = Field(..., description="Shortlist rank index (1-based)")
    policy_id: str = Field(..., description="CMS Policy Identifier, e.g. LCD-ACDF or NCD-20.4")
    policy_title: str = Field(..., description="Official title of the Medicare policy")
    unified_score: float = Field(..., description="Fused lexical-semantic score before coverage adjustment")
    reranked_score: float = Field(..., description="Final shortlist score after criteria-coverage reranking")
    coverage_display: str = Field(..., description="Human-readable coverage string, e.g. '2 of 4 criteria have supporting text'")
    supported_criteria_count: int = Field(..., description="Number of statutory criteria supported in note")
    total_criteria_count: int = Field(..., description="Total non-exclusion criteria in policy")
    coverage_ratio: float = Field(..., description="Proportion of criteria supported [0.0, 1.0]")
    matching_phrases: list[str] = Field(default_factory=list, description="Direct quoted matching text snippets from clinical record")

    @property
    def met_criteria(self) -> int:
        return self.supported_criteria_count

    @property
    def total_criteria(self) -> int:
        return self.total_criteria_count

class PolicyShortlistRequest(BaseModel):
    ehr_narrative: str = Field(..., description="Clinical documentation narrative")
    patient_id: str | None = Field(default=None, description="Patient identifier; null when not supplied")
    top_k: int = Field(default=5, ge=1, le=10, description="Maximum shortlist entries to return (3-5)")

class PolicyShortlistResponse(BaseModel):
    status: str = Field(..., description="'PRESELECTED' | 'SELECTION_REQUIRED' | 'NO_GOVERNING_POLICY'")
    preselected_policy_id: str | None = Field(default=None, description="Policy ID if preselected under margin rule")
    preselected_policy_title: str | None = Field(default=None, description="Policy title if preselected")
    preselection_margin: float | None = Field(default=None, description="Score difference between candidate #1 and #2; null when there is no runner-up")
    score_margin: float | None = Field(default=None, description="Alias of preselection_margin, serialized for API consumers; null when unavailable (fewer than 2 candidates)")
    runner_up_policy_id: str | None = Field(default=None, description="Candidate #2 policy id; null when there is no runner-up")
    preselection_coverage_ratio: float | None = Field(default=None, description="Coverage ratio of candidate #1")
    shortlist: list[PolicyShortlistCandidate] = Field(default_factory=list, description="Ranked shortlist of qualifying candidate policies")
    message: str = Field(..., description="Clinical status message or documentation alert")
    margin_threshold: float = Field(default=0.08, description="Stated uncalibrated margin threshold for auto-preselection")
    coverage_floor: float = Field(default=0.33, description="Stated uncalibrated coverage floor for auto-preselection")
    execution_time_ms: float = Field(default=0.0, description="Shortlist execution latency in milliseconds")

    @property
    def candidates(self) -> list[PolicyShortlistCandidate]:
        return self.shortlist

    @model_validator(mode="after")
    def _sync_score_margin(self):
        # A margin needs a runner-up: with fewer than 2 candidates it is
        # unavailable and must serialize as null, whatever the caller set.
        if len(self.shortlist) < 2:
            self.preselection_margin = None
            self.score_margin = None
            self.runner_up_policy_id = None
        else:
            if self.score_margin is None:
                self.score_margin = self.preselection_margin
            if self.preselection_margin is None:
                self.preselection_margin = self.score_margin
            if self.runner_up_policy_id is None:
                self.runner_up_policy_id = self.shortlist[1].policy_id
        return self

class PolicyMatchSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    policy_id: str
    policy_title: str
    category: str
    decision: AdjudicationDecision
    calibrated_confidence: float | None = None
    score_type: str = "sufficiency_score"
    sufficiency_score: float = 0.0
    sufficiency_formula: str = "criteria_sufficiency_weighted_sum / total_applicable_criteria"
    relevance_score: float = 0.0
    total_criteria: int
    met_criteria: int
    unmet_criteria: int
    is_best_match: bool = False
    clinical_rationale: str
    adjudication: FinalAdjudication

class MultiPolicyScanRequest(BaseModel):
    patient_id: str | None = Field(default=None, description="Patient or record identifier; null when not supplied, never a fabricated default")
    ehr_narrative: str = Field(..., min_length=20, description="Raw clinical EHR documentation / progress note")
    options: dict[str, Any] | None = Field(default_factory=dict, description="Pipeline configuration overrides (e.g. tau, debug)")

class MultiPolicyScanResponse(BaseModel):
    patient_id_masked: str
    total_policies_scanned: int
    approved_count: int
    denied_count: int
    deferred_count: int
    best_match_policy_id: str | None = None
    best_match_title: str | None = None
    all_matches: list[PolicyMatchSummary]
    multi_morbidity_insights: list[str] = Field(default_factory=list)
    execution_time_ms: float
    timestamp: datetime

class AdjudicationRequest(BaseModel):
    patient_id: str | None = Field(default=None, description="Patient or record identifier; null when not supplied, never a fabricated default")
    patient_name: str | None = Field(default=None, description="Patient legal name for clinical attestation")
    policy_id: str | None = Field(default="AUTO", description="Selected Medicare LCD or NCD policy ID (e.g., NCD-20.4), or 'AUTO' for hybrid retrieval auto-discovery")
    ehr_narrative: str = Field(default="", description="Raw clinical EHR documentation / progress note")
    cpt_codes: list[str] | None = Field(default=None, description="Optional procedure codes to validate")
    icd10_codes: list[str] | None = Field(default=None, description="Optional diagnosis codes to validate")
    execution_mode: str | None = Field(
        default="deterministic",
        description="Adjudication engine: 'deterministic' (production rule pipeline), 'declarative' (production declarative schema engine), or 'state_machine' [EXPERIMENTAL] (multi-pass extractor with explicit state transitions). Note: state_machine mode is labeled EXPERIMENTAL due to lower precision and safety vulnerability on unconstrained clinical phrasing."
    )
    options: dict[str, Any] | None = Field(default_factory=dict, description="Pipeline configuration overrides (e.g. tau, debug)")

class LoginRequest(BaseModel):
    username: str
    password: str
    mfa_code: str | None = None

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    username: str
    expires_in_seconds: int
    full_name: str | None = None
    npi_number: str | None = None
    credential_title: str | None = None
    specialty: str | None = None
    organization: str | None = None
    must_change_password: bool = False
    must_setup_mfa: bool = False

class UserCreate(BaseModel):
    username: str
    email: str
    password: str
    role: str = "Clinician"
    # Medical Professional Verification Fields
    full_name: str | None = None
    npi_number: str | None = None
    credential_title: str | None = None  # MD, DO, NP, PA-C, MBBS, CRNA, PharmD
    medical_license: str | None = None
    license_state: str | None = None
    specialty: str | None = None
    organization: str | None = None

class MedicalVerificationRequest(BaseModel):
    npi_number: str
    email: str
    credential_title: str
    medical_license: str
    license_state: str
    organization: str | None = None

class MedicalVerificationResponse(BaseModel):
    is_verified: bool
    npi_valid: bool
    email_valid: bool
    credentials_valid: bool
    state_license_valid: bool
    organization_valid: bool
    message: str
    reasons: list[str] = []

class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: str
    role: str
    is_active: bool
    full_name: str | None = None
    npi_number: str | None = None
    credential_title: str | None = None
    license_state: str | None = None
    specialty: str | None = None
    organization: str | None = None
    is_verified_medical_pro: bool = False
    verification_method: str | None = None
    verified_at: datetime | None = None
    verification_expires_at: datetime | None = None
    provisioned_by: str | None = None
    must_change_password: bool = False
    must_setup_mfa: bool = False
    created_at: datetime

# =============================================================================
# ADMIN PROVISIONING & CREDENTIALING VERIFICATION CONTRACTS
# =============================================================================

class AdminInviteClinicianRequest(BaseModel):
    email: str
    full_name: str | None = None
    initial_password: str | None = None

class AdminCreateAdminRequest(BaseModel):
    email: str
    username: str | None = None
    full_name: str | None = None
    password: str

class BootstrapSetupRequest(BaseModel):
    new_password: str

class UserStatusUpdateRequest(BaseModel):
    is_active: bool
    reason: str | None = None

class NppesVerificationRequest(BaseModel):
    clinician_id: int | None = None  # Optional if clinician verifying self
    npi_number: str
    full_name: str | None = None

class NppesVerificationResponse(BaseModel):
    is_verified: bool
    npi_number: str
    verification_method: str
    registry_reference: str | None = None
    verified_at: str | None = None
    expires_at: str | None = None
    message: str
    reasons: list[str] = []

class ManualCredentialingRequest(BaseModel):
    clinician_id: int
    decision: str  # "APPROVED" or "REJECTED"
    evidence_checked: list[str]  # e.g. ["NPI", "LICENSE", "STATE", "ORGANIZATION"]
    evidence_reference: str
    notes: str | None = None
    npi_number: str | None = None
    medical_license: str | None = None
    license_state: str | None = None
    credential_title: str | None = None
    organization: str | None = None

class RevokeVerificationRequest(BaseModel):
    reason: str
    mandatory_review_notes: str | None = None

class CredentialingAuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: str
    clinician_id: int
    clinician_email: str
    actor_id: int | None = None
    actor_username: str
    actor_role: str
    action: str
    verification_method: str
    evidence_reference: str | None = None
    previous_state: str | None = None
    new_state: str
    notes: str | None = None
    audit_hash: str
    created_at: datetime

class ClauseType(str, Enum):
    """Kind of policy clause shown for a criterion (evidence alignment).

    A definition clause only defines terms; it must never be presented as
    proof that a numeric threshold or coverage requirement was met.
    """

    DEFINITION = "definition"
    THRESHOLD = "threshold"
    REQUIREMENT = "requirement"


_DEFINITION_RE = re.compile(r"\b(is defined as|defined as|definition of|means)\b", re.IGNORECASE)
_THRESHOLD_RE = re.compile(
    r"\b(threshold|at least|no more than|greater than|less than|exceeds?|minimum of|maximum of)\b[^.]{0,40}\d"
    r"|(?:>=|<=|\u2265|\u2264|>|<)\s*\d",
    re.IGNORECASE,
)


def derive_clause_type(
    source_section: str | None = None,
    source_text_excerpt: str | None = None,
    description: str | None = None,
    clinical_intent: str | None = None,
    threshold: float | None = None,
    criterion_type: str | None = None,
) -> ClauseType:
    """Derive clause_type server-side from section/threshold/text.

    The displayed excerpt decides first: a definitional excerpt is a
    definition clause even when the criterion itself carries a numeric
    threshold (e.g. an AHI definition quoted for a >=15 events/hr rule),
    so the UI cannot present the definition as threshold proof. Without a
    definitional excerpt, an explicit threshold / NUMERIC_THRESHOLD type,
    then numeric threshold wording, marks a threshold clause; anything
    else is a plain coverage requirement clause.
    """
    section = source_section or ""
    excerpt = source_text_excerpt or ""
    if re.search(r"definition|glossary", section, re.IGNORECASE):
        return ClauseType.DEFINITION
    if excerpt and _DEFINITION_RE.search(excerpt):
        return ClauseType.DEFINITION
    if threshold is not None or str(criterion_type or "").upper() == "NUMERIC_THRESHOLD":
        return ClauseType.THRESHOLD
    text = " ".join(part for part in (section, excerpt, description or "", clinical_intent or "") if part)
    if _THRESHOLD_RE.search(text):
        return ClauseType.THRESHOLD
    if not excerpt and _DEFINITION_RE.search(text):
        return ClauseType.DEFINITION
    return ClauseType.REQUIREMENT


class CriterionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    criterion_code: str
    name: str
    description: str
    clinical_intent: str
    is_exclusion: bool
    required_temporal_window: str
    keywords: str
    min_score: float
    source_text_excerpt: str | None = None
    source_section: str | None = None
    source_traceability_status: str | None = None
    criterion_role: str | None = "medical_necessity"
    clause_type: ClauseType | None = Field(
        default=None,
        description="Server-derived clause kind: definition, threshold, or requirement",
    )

    @model_validator(mode="after")
    def derive_clause_type_if_missing(self):
        if self.clause_type is None:
            self.clause_type = derive_clause_type(
                source_section=self.source_section,
                source_text_excerpt=self.source_text_excerpt,
                description=self.description,
                clinical_intent=self.clinical_intent,
            )
        return self

class PolicyOut(BaseModel):
    """Policy as exposed by GET /policies and GET /policies/{policy_id}.

    Identity/metadata fields come from the centralized registry
    (app.core.policy_metadata): internal id, official CMS id/type/title,
    jurisdiction + authority, version/effective date, and the official
    source URL.  Any field without source data is null, never defaulted
    or invented (policy_version previously defaulted to "2024.1").
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    policy_id: str
    title: str
    jurisdiction: str
    effective_date: str | None = None
    description: str
    category: str
    policy_version: str | None = None
    official_cms_id: str | None = None
    # Centralized metadata (see PolicyMetadata); null when not on record.
    internal_id: str | None = None
    official_id: str | None = None
    policy_type: str | None = None
    official_document_number: str | None = None
    mcd_id: int | None = None
    mcd_id_kind: str | None = None
    official_title: str | None = None
    jurisdiction_authority: str | None = None
    version: str | None = None
    official_source_url: str | None = None
    source_url_basis: str | None = None
    provenance_status: str | None = None
    provenance_checked_date: str | None = None
    # Stored DB effective_date vs catalog: legacy_default_suspect /
    # indistinguishable_legacy_or_recorded / recorded_matches_catalog /
    # stored_differs_from_catalog / stored_unverified_no_catalog / not_recorded.
    # Label only; stored rows are never rewritten.
    effective_date_provenance: str | None = None
    # Catalog version provenance: recorded_matches_catalog when the registry
    # carries a recorded version, not_recorded otherwise (no DB column).
    policy_version_provenance: str | None = None
    internal_rule_set_version: str | None = None
    official_policy_version: str | None = None
    effective_date_basis: str | None = None
    is_shared_source_document: bool = False
    shared_source_rule_set_count: int = 1
    criteria: list[CriterionOut]

    @model_validator(mode="after")
    def _sync_identity_aliases(self):
        if self.internal_id is None:
            self.internal_id = self.policy_id
        if self.official_id is None:
            self.official_id = self.official_cms_id
        if self.official_cms_id is None:
            self.official_cms_id = self.official_id
        if self.version is None:
            self.version = self.policy_version
        if self.policy_version is None:
            self.policy_version = self.version
        return self

class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: str
    patient_id_masked: str
    policy_id: str
    decision: str
    abstention_status: bool
    abstention_reason: str | None
    calibrated_confidence: float | None = None
    sufficiency_score: float | None = None
    raw_confidence: float
    criterion_evaluations_json: str
    evidence_spans_json: str
    adversarial_audits_json: str
    required_clinician_action_notes: str | None
    audit_hash: str
    sanitized_ehr_preview: str
    execution_time_ms: float
    submission_status: str | None = "PENDING_REVIEW"
    signed_by: str | None = None
    signed_at: datetime | None = None
    payer_transaction_id: str | None = None
    created_at: datetime


class LatestBenchmarkArmMetrics(BaseModel):
    key: str
    label: str
    concept_map: str
    total_cases: int
    concordant_decisions: int
    concordance_pct: float
    false_approvals: int
    false_denials: int
    deferrals: int
    elapsed_seconds: float
    mean_case_wall_time_seconds: float
    cases_over_60s: int
    judge_calls: int | None = None
    mean_judge_latency_ms: float | None = None
    budget_halts: int | None = None


class LatestBenchmarkCaseResult(BaseModel):
    vignette_id: str
    policy_id: str
    expected_decision: str
    deterministic_decision: str
    declarative_committed_decision: str
    declarative_merged_decision: str
    agentic_decision: str
    agentic_wall_time_seconds: float
    agentic_judge_calls: int


class LatestBenchmarkReportResponse(BaseModel):
    artifact_filename: str
    execution_timestamp: datetime
    measured_git_head: str
    measured_git_head_full: str
    dataset_label: str
    model: str
    budget: str
    baselines_reused: bool
    catalog_size: str
    umls_version: str | None
    umls_api_calls: int | None
    umls_confirmed_by_cui: int | None
    umls_resolved_by_judge: int | None
    retrieval_top1_count: int | None
    retrieval_top3_count: int | None
    retrieval_total_cases: int | None
    arms: list[LatestBenchmarkArmMetrics]
    cases: list[LatestBenchmarkCaseResult]
    comparative_analysis: str


class BenchmarkConfigMetrics(BaseModel):
    config_name: str
    label: str
    description: str
    accuracy: float
    evidence_faithfulness: float
    expected_calibration_error: float
    abstention_rate: float
    latency_ms: float
    clinical_safety_score: float
    metric_provenance: str = ""

class VignetteEvaluationResult(BaseModel):
    vignette_id: str
    policy_id: str
    name: str
    clinical_domain: str
    gold_decision: str
    config_a_decision: str
    config_b_decision: str
    config_c_decision: str
    config_d_decision: str
    config_d_confidence: float
    config_d_grounded: bool
    config_d_abstain: bool
    status_match: bool

class BenchmarkResponse(BaseModel):
    dataset_size: int
    total_evaluations: int
    abstention_threshold: float
    configs: list[BenchmarkConfigMetrics]
    vignette_results: list[VignetteEvaluationResult] = Field(default_factory=list)
    comparative_analysis: str

# Document Prior Authorization & Insurance Submission Models
class FilledCriterionSection(BaseModel):
    criterion_code: str
    name: str
    status: str
    required_temporal_window: str
    extracted_evidence_quote: str
    clinical_rationale: str
    physician_attestation: str

class CMSCoveragePacket(BaseModel):
    packet_id: str
    case_id: str
    patient_id: str | None = None
    patient_name: str | None = None
    patient_id_masked: str
    policy_id: str
    policy_title: str
    jurisdiction: str
    date_of_service: str
    icd10_codes: list[str]
    cpt_hcpcs_codes: list[str]
    clinical_summary: str
    criteria_sections: list[FilledCriterionSection]
    adjudication_decision: str
    abstention_status: bool
    calibrated_confidence: float | None = None
    calibrated_confidence_explanation: str | None = "No empirical calibration model fitted on held-out validation data; reporting heuristic sufficiency score"
    score_type: str = "sufficiency_score"
    sufficiency_score: float = 0.0
    sufficiency_formula: str = "criteria_sufficiency_weighted_sum / total_applicable_criteria"
    determination_stage: str = Field(default="PROVISIONAL", description="Determination release lifecycle stage: 'PROVISIONAL' or 'FINAL'")
    is_releasable: bool = Field(default=False, description="True only after recorded human sign-off")
    human_sign_off_status: str = Field(default="PENDING_CLINICAL_SIGN_OFF", description="Sign-off status")
    audit_hash: str
    submission_status: str  # PENDING_CLINICIAN_REVIEW, RECORDED_NOT_SENT_TO_PAYER (simulated)
    signed_by: str | None = None
    signer_npi: str | None = None
    signed_at: str | None = None
    payer_transaction_id: str | None = None
    clinician_action_notes: str | None = None
    authorization_validity_period: str | None = "180 calendar days from date of determination"
    shared_decision_making_attestation: str | None = None
    policy_version: str | None = Field(default=None, description="Governing Medicare policy version; null when not recorded on the policy definition")
    engine_version: str | None = Field(default=None, description="Model/pipeline version recorded at evaluation; null when not recorded")
    note_version: str | None = Field(default=None, description="SHA-256 integrity hash of sanitized EHR note text")
    run_id: str | None = Field(default=None, description="Unique execution run identifier")
    evaluation_label: str = Field(default="Coverage Criteria Evaluation", description="Official report type label")
    human_assessment: dict[str, Any] | None = Field(default=None, description="Separate clinician assessment record attached to run")
    user_id: int | None = Field(default=None, description="Submitting owner user ID for ephemeral access checks")

class HumanAssessmentCreate(BaseModel):
    overall_agreement: str = Field(..., description="Overall reviewer agreement: AGREE, DISAGREE, PARTIALLY_AGREE, or NEEDS_CLARIFICATION")
    criterion_assessments: dict[str, Any] = Field(default_factory=dict, description="Per-criterion reviewer agreement and rationales")
    clinical_rationale: str = Field(..., description="Clinician reviewer's detailed clinical reasoning and judgment")

class HumanAssessmentOut(BaseModel):
    assessment_id: str
    case_id: str
    run_id: str
    reviewer_username: str
    reviewer_name: str
    reviewer_role: str
    overall_agreement: str
    criterion_assessments: dict[str, Any] = Field(default_factory=dict)
    clinical_rationale: str
    created_at: str

class EvaluationRunOut(BaseModel):
    run_id: str
    case_id: str
    run_number: int
    policy_id: str
    policy_version: str | None = None
    policy_version_provenance: str | None = None
    engine_version: str | None = None
    is_reconstructed: bool = False
    record_source: str = "stored_evaluation_run"
    note_version: str
    decision: str
    determination_stage: str
    is_releasable: bool
    audit_hash: str
    created_at: str
    human_assessments: list[HumanAssessmentOut] = Field(default_factory=list)

class SignOffRequest(BaseModel):
    signed_by: str | None = Field(default=None, description="Optional clinician name; verified user profile identity is authoritatively used")
    clinician_npi: str | None = Field(default=None, description="Clinician NPI")
    clinician_credentials: str | None = Field(default=None, description="Clinician title e.g. MD, DO, FACC")
    attestation_notes: str | None = Field(default=None, description="Clinical attestation or sign-off notes")

class SignOffResponse(BaseModel):
    case_id: str
    # Honest defaults: a response object alone never claims FINAL/releasable.
    # Real verified sign-off passes FINAL/SIGNED_OFF/True explicitly;
    # simulated demo sign-off passes PROVISIONAL/SIMULATED_DEMO_SIGN_OFF/False.
    determination_stage: str = "PROVISIONAL"
    human_sign_off_status: str = "PENDING_CLINICAL_SIGN_OFF"
    is_releasable: bool = False
    signed_off_by: str
    signed_off_at: str
    message: str

class SubmitPacketRequest(BaseModel):
    case_id: str
    signed_by: str
    clinician_notes: str | None = None
    payer_name: str | None = "CMS Medicare MAC Gateway"

class SubmissionReceipt(BaseModel):
    case_id: str
    packet_id: str
    payer_transaction_id: str
    local_submission_reference: str | None = None
    submission_status: str
    signed_by: str
    signed_at: str
    payer_name: str
    audit_hash: str
    message: str

class PeerToPeerAppealRequest(BaseModel):
    case_id: str
    physician_name: str | None = None
    physician_npi: str | None = None
    physician_specialty: str | None = None
    reconsideration_notes: str | None = None

class PeerToPeerAppealLetter(BaseModel):
    appeal_id: str
    case_id: str
    patient_id_masked: str
    policy_id: str
    policy_title: str
    physician_name: str
    physician_npi: str | None = None
    date_of_service: str
    appeal_date: str
    denial_rationale: str
    statutory_legal_basis: str
    clinical_guideline_citations: list[str]
    peer_to_peer_talking_points: list[str]
    full_letter_text: str
    audit_hash: str

class EHRPushRequest(BaseModel):
    case_id: str
    ehr_system: str | None = "Epic Systems FHIR R4 / Da Vinci PAS"
    encounter_id: str | None = None

class EHRPushReceipt(BaseModel):
    status: str
    ehr_system: str
    ehr_document_id: str
    case_id: str
    patient_id_masked: str
    fhir_resource_type: str = "Bundle"
    # No real EHR gateway exists: receipts are simulated and nothing is
    # transmitted. transmitted_at stays null; simulated_at records when the
    # simulated receipt was produced. Extra fields are backwards compatible.
    transmitted_at: str | None = None
    simulated_at: str | None = None
    simulated: bool = True
    transmitted: bool = False
    audit_hash: str
    message: str

class ClinicalAddendumRequest(BaseModel):
    criterion_code: str | None = Field(default=None, description="Criterion code being addressed, e.g. CRIT-ICD-04")
    addendum_text: str = Field(..., min_length=10, description="Clinician's attested addendum narrative")
    clinician_name: str | None = Field(default=None, description="Optional clinician name; authenticated caller identity is authoritative")
    clinician_npi: str | None = Field(default=None, description="Optional clinician NPI; authenticated caller record is authoritative")

class ClinicalAddendumResponse(BaseModel):
    case_id: str
    status: str
    addendum_id: str
    criterion_addressed: str | None
    appended_at: str
    signed_by: str
    signed_npi: str | None = None
    prior_decision: str
    updated_decision: str
    updated_confidence: float | None = None
    updated_sufficiency_score: float | None = None
    audit_hash: str
    updated_adjudication: FinalAdjudication
    message: str

class AuditTrailEvent(BaseModel):
    event_id: str
    timestamp: str
    event_type: str  # ADJUDICATION, AMENDMENT, AUTHENTICATION, SUBMISSION, EHR_PUSH, ERASURE
    case_id: str | None
    patient_id_masked: str | None
    actor: str
    actor_role: str
    action_details: str
    audit_hash: str
    audit_seal_certifies: str = Field(
        default="tamper_evident_integrity_and_reproducibility",
        description="Certifies post-creation record immutability and deterministic reproducibility, not clinical correctness"
    )

class AuditTrailResponse(BaseModel):
    total_events: int
    system_mode: str
    events: list[AuditTrailEvent]

class BatchAdjudicationItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    patient_id: str | None = Field(default=None, description="Patient identifier (will be masked under HIPAA Safe Harbor)")
    policy_id: str = Field(..., description="Target policy ID, e.g. NCD-20.4 or LCD-L33829")
    clinical_narrative: str = Field(..., min_length=15, max_length=100000, description="De-identified or raw clinical progress note")
    requested_procedure_code: str | None = Field(default=None, description="CPT/HCPCS code, e.g. 33249")
    metadata: dict[str, Any] | None = Field(default_factory=dict, description="Custom metadata or roster tags")

class BatchAdjudicationRequest(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    batch_name: str | None = Field(default="Clinical Roster Batch", description="Label for this multi-patient cohort")
    items: list[BatchAdjudicationItem] = Field(..., min_length=1, max_length=50, description="List of patient notes to adjudicate")
    webhook_url: str | None = Field(default=None, description="Optional outbound HTTPS webhook URL for notification upon batch completion")
    webhook_secret: str | None = Field(default=None, description="Shared secret for signing webhook payload with HMAC-SHA256")

class BatchAdjudicationItemResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    index: int
    patient_id_masked: str
    policy_id: str
    decision: AdjudicationDecision
    score_type: str = "sufficiency_score"
    sufficiency_score: float | None = None
    calibrated_confidence: float | None = None
    raw_confidence: float
    abstention_status: bool
    adjudication: FinalAdjudication

class BatchAdjudicationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    batch_id: str
    batch_name: str
    total_patients: int
    approved_count: int
    denied_count: int
    deferred_count: int
    processing_time_ms: float
    timestamp: str
    webhook_delivered: bool | None = Field(default=None, description="Whether the outbound completion webhook was successfully dispatched")
    results: list[BatchAdjudicationItemResult]


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int
    case_id: str
    policy_id: str
    decision: str
    title: str
    message: str
    is_read: bool
    created_at: datetime


class OverrideRequest(BaseModel):
    override_decision: str = Field(..., description="Target decision: 'APPROVED' or 'DENIED'")
    override_reason: str = Field(..., min_length=10, description="Mandatory detailed clinical rationale justifying human override")


class OverrideResponse(BaseModel):
    case_id: str
    original_decision: str
    override_decision: str
    override_reason: str
    determination_stage: str
    is_releasable: bool
    human_sign_off_status: str
    overridden_by: str
    audit_hash: str
    timestamp: str



