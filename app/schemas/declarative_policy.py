from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CriterionType(str, Enum):
    NUMERIC_THRESHOLD = "NUMERIC_THRESHOLD"
    ORDINAL_RANK = "ORDINAL_RANK"
    TEMPORAL_DURATION = "TEMPORAL_DURATION"
    FINDING_PRESENCE = "FINDING_PRESENCE"
    EXCLUSION_SYMPTOM = "EXCLUSION_SYMPTOM"

class DeclarativeCriterion(BaseModel):
    """
    Policy-as-Data Declarative Criterion Schema.
    Decouples clinical policy definition from procedural execution code.
    Enables zero-code addition of new CMS LCDs/NCDs via structured JSON/YAML.
    """
    model_config = ConfigDict(from_attributes=True)

    criterion_code: str = Field(..., description="Unique criterion code e.g. CRIT-ICD-01")
    name: str = Field(..., description="Human-readable criterion title")
    description: str = Field(..., description="Official statutory criterion narrative")
    clinical_intent: str = Field(default="Statutory Medicare coverage requirement", description="Clinical justification")
    criterion_type: CriterionType = Field(default=CriterionType.NUMERIC_THRESHOLD, description="Operational evaluation paradigm")
    entity_names: list[str] = Field(default_factory=list, description="Clinical synonyms, abbreviations, and trade names")
    operator: str | None = Field(default=None, description="Relational operator: <=, >=, <, >, ==, in")
    threshold: float | None = Field(default=None, description="Numeric cutoff e.g. 35.0 for LVEF or 15.0 for AHI")
    target_unit: str | None = Field(default=None, description="Expected unit e.g. %, events/hr, mm Hg")
    ordinal_allowed: list[str] | None = Field(default=None, description="Qualifying ordinal classes e.g. ['II', 'III', 'IV']")
    min_duration_days: int | None = Field(default=None, description="Minimum duration required e.g. 90 days for GDMT")
    is_exclusion: bool = Field(default=False, description="True if meeting this condition disqualifies coverage")
    negation_sensitive: bool = Field(default=True, description="Enforces ConText/NegEx clinical scope analysis")
    required_temporal_window: str | None = Field(default="Within past 12 months", description="Statutory window")
    icd10_preconditions: list[str] = Field(default_factory=list, description="Diagnostic ICD-10 code patterns")
    cpt_preconditions: list[str] = Field(default_factory=list, description="Procedure CPT code patterns")
    min_score: float = Field(default=0.85, description="Evidence sufficiency weight")
    keywords: list[str] = Field(default_factory=list, description="Legacy keywords list alias for backward compatibility")
    cms_document: str = Field(default="CMS National Coverage Determination (NCD)", description="Governing CMS manual or document")
    source_section: str | None = Field(default=None, description="CMS policy section (e.g., Section B.1)")
    source_paragraph: str | None = Field(default=None, description="Specific CMS paragraph or clause")
    source_traceability_status: str = Field(default="CLAIMED_UNVERIFIED", description="CLAIMED_UNVERIFIED, UNVERIFIED, or VERIFIED_BY_INDEPENDENT_AUDIT")
    source_text_excerpt: str | None = Field(default=None, description="Verbatim citation excerpt from CMS policy text")
    or_group: str | None = Field(default=None, description="Optional disjunctive OR-group identifier; satisfied if any member is MET")
    exempt_when_criterion_met: str | None = Field(default=None, description="Criterion code in the same policy whose MET status satisfies/exempts this criterion")
    criterion_role: str = Field(default="medical_necessity", description="Criterion role: 'medical_necessity' (coverage gate) or 'technical' (non-blocking flag)")

    @model_validator(mode="after")
    def sync_keywords_alias(self):
        if not self.keywords and self.entity_names:
            self.keywords = list(self.entity_names)
        elif not self.entity_names and self.keywords:
            self.entity_names = list(self.keywords)
        if self.criterion_role not in {"medical_necessity", "technical"}:
            raise ValueError(
                f"Invalid criterion_role '{self.criterion_role}' for criterion '{self.criterion_code}'; must be 'medical_necessity' or 'technical'."
            )
        if self.is_exclusion and self.or_group is not None:
            raise ValueError(
                f"Exclusion criterion '{self.criterion_code}' cannot be placed in an or_group ('{self.or_group}')."
            )
        return self

class DeclarativePolicy(BaseModel):
    """
    Full Policy-as-Data Container representing a complete Medicare NCD/LCD.
    """
    model_config = ConfigDict(from_attributes=True)

    policy_id: str = Field(..., description="CMS Policy Identifier e.g. NCD-20.4 or LCD-L33829")
    title: str = Field(..., description="Official Policy Title")
    jurisdiction: str = Field(default="National Coverage Determination (NCD)", description="Jurisdiction")
    effective_date: str | None = Field(default=None, description="Statutory effective date recorded on the policy definition; null when not recorded (never invented)")
    category: str = Field(default="General Medicine", description="Clinical domain")
    description: str = Field(..., description="Summary of policy coverage")
    policy_version: str | None = Field(default=None, description="Policy version recorded on the policy definition; null when not recorded (never invented)")
    change_log: list[dict[str, Any]] = Field(default_factory=list, description="Policy change history and CMS revisions")
    criteria: list[DeclarativeCriterion] = Field(default_factory=list, description="Declarative criteria set")
    statutory_waiting_periods: list[dict[str, Any]] = Field(default_factory=list, description="Longitudinal timeline rules")
    cms_reference: dict[str, Any] | None = Field(default=None, description="Official CMS identifier, MCD document citation, and URL")
    status: str = Field(default="ACTIVE", description="Lifecycle status: ACTIVE, DRAFT, RETIRED")
    concept_map: dict[str, list[str]] = Field(default_factory=dict, description="Synonym, subtype, paraphrase, and abbreviation mappings")

    @model_validator(mode="after")
    def validate_combination_references(self):
        codes = {c.criterion_code for c in self.criteria}
        for c in self.criteria:
            if c.exempt_when_criterion_met is not None and c.exempt_when_criterion_met not in codes:
                raise ValueError(
                    f"Criterion '{c.criterion_code}' references nonexistent exempt_when_criterion_met "
                    f"'{c.exempt_when_criterion_met}' in policy '{self.policy_id}'."
                )
        return self

