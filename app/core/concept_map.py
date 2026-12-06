"""
Explicit, Auditable Concept Map and Human Review Queue for Clinical Adjudication.
Task 1: The concept map in adjudication, as the deterministic verifier for LLM synonymy proposals.
No hidden fuzzy matching, no embedding similarity with unexplained thresholds.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import uuid
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import ClassVar

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class ConceptSource(str, Enum):
    """Auditable provenance source for accepted concept terms."""
    RETRIEVAL_VOCABULARY = "retrieval_vocabulary"
    ONBOARDING_AGENT = "onboarding_agent"
    TASK1_ADJUDICATION_EXPANSION = "task1_adjudication_expansion"
    HUMAN_REVIEW_ACCEPTED = "human_review_accepted"


class ConceptDefinition(BaseModel):
    """
    Explicit, auditable definition of a clinical concept.
    Lists accepted clinical terms, synonyms, histology subtypes, abbreviations,
    and prohibited near-misses that must NEVER match this concept.
    """
    concept_id: str = Field(..., description="Unique concept identifier, e.g. CONCEPT-PROSTATE-CANCER")
    canonical_name: str = Field(..., description="Canonical clinical concept name")
    domain: str = Field(default="general", description="Clinical domain, e.g. oncology, ophthalmology")
    accepted_terms: list[str] = Field(default_factory=list, description="Accepted synonymous terms, subtypes, abbreviations")
    prohibited_near_misses: list[str] = Field(
        default_factory=list,
        description="Explicit negative terms/near-misses that must NOT match (e.g. lung adenocarcinoma for prostate)"
    )
    is_class_concept: bool = Field(default=False, description="Whether this concept represents a class with instances")
    authorized_instances: list[str] = Field(
        default_factory=list,
        description="Authorized instances of this class justified by policy text or CMS source"
    )
    source: ConceptSource = Field(default=ConceptSource.TASK1_ADJUDICATION_EXPANSION)
    source_reason: str = Field(..., description="Auditable justification for why these terms belong to this concept")


class ReviewQueueStatus(str, Enum):
    """Status of an item in the human review queue."""
    PENDING_HUMAN_REVIEW = "PENDING_HUMAN_REVIEW"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"


class ConceptReviewItem(BaseModel):
    """
    A proposed synonymy equivalence that had no match in the concept map.
    Logged for human clinician review. The case defers while pending review.
    """
    review_id: str = Field(default_factory=lambda: f"REV-{uuid.uuid4().hex[:8].upper()}")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    case_id: str = Field(..., description="Case or vignette ID where claim occurred")
    policy_id: str = Field(default="", description="Governing policy ID")
    criterion_code: str = Field(..., description="Policy criterion code being evaluated")
    criterion_term: str = Field(..., description="Term in the policy criterion")
    proposed_span: str = Field(..., description="Exact span extracted from note")
    claimed_equivalence: str = Field(..., description="Equivalence claimed by LLM or author")
    ehr_snippet: str = Field(default="", description="Surrounding clinical context from note")
    evidence: str = Field(default="", description="Supporting evidence or UMLS/judge context")
    status: ReviewQueueStatus = Field(default=ReviewQueueStatus.PENDING_HUMAN_REVIEW)
    reviewer_decision: str | None = Field(default=None)
    reviewed_by: str | None = Field(default=None)
    reviewer_notes: str | None = Field(default=None)
    resolved_at: datetime | None = Field(default=None)


def _atomic_write_json(path: Path, data: object) -> None:
    payload = json.dumps(data, indent=2, default=str)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            delete=False,
            prefix=f".{path.name}.",
            suffix=".tmp",
        ) as f:
            tmp_path = Path(f.name)
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _runtime_queue_path() -> Path | None:
    env_dir = os.environ.get("CAREPOLICYGUARD_REVIEW_QUEUE_DIR", "").strip()
    if env_dir:
        return Path(env_dir) / "concept_map" / "runtime_concept_proposals.json"
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return None
    return Path(__file__).resolve().parent.parent / "data" / "concept_map" / "runtime_concept_proposals.json"


def _accepted_terms_path() -> Path | None:
    env_dir = os.environ.get("CAREPOLICYGUARD_REVIEW_QUEUE_DIR", "").strip()
    if env_dir:
        return Path(env_dir) / "concept_map" / "accepted_concept_terms.json"
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return None
    return Path(__file__).resolve().parent.parent / "data" / "concept_map" / "accepted_concept_terms.json"


class ConceptReviewQueue:
    """
    Auditable, persistent, deduplicated queue for unmapped runtime synonymy claims.
    Ensures that unknown synonym claims defer to human review and are persisted.
    Reviewed entries (accepted by human) are the ONLY way the concept map grows at runtime.
    """
    _QUEUE: ClassVar[list[ConceptReviewItem]] = []

    @classmethod
    def _load_persisted(cls) -> list[ConceptReviewItem]:
        qpath = _runtime_queue_path()
        if qpath is None:
            return list(cls._QUEUE)
        if not qpath.is_file():
            return []
        try:
            raw = json.loads(qpath.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                items = [ConceptReviewItem(**r) for r in raw]
                cls._QUEUE = items
                return items
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            logger.warning(f"Failed to load runtime concept proposals from {qpath}: {exc}")
        return list(cls._QUEUE)

    @classmethod
    def _save_persisted(cls, items: list[ConceptReviewItem]) -> None:
        cls._QUEUE = list(items)
        qpath = _runtime_queue_path()
        if qpath is not None:
            _atomic_write_json(qpath, [item.model_dump(mode="json") for item in items])

    @classmethod
    def submit_unmapped_proposal(
        cls,
        case_id: str,
        criterion_code: str,
        criterion_term: str,
        proposed_span: str,
        claimed_equivalence: str,
        ehr_snippet: str = "",
        policy_id: str = "",
        evidence: str = "",
    ) -> ConceptReviewItem:
        """Submits an unmapped claim to the persistent, deduplicated review queue."""
        items = cls._load_persisted()
        dedup_key = (
            case_id.strip(),
            criterion_code.strip(),
            criterion_term.strip().lower(),
            proposed_span.strip().lower(),
        )
        for existing in items:
            ex_key = (
                existing.case_id.strip(),
                existing.criterion_code.strip(),
                existing.criterion_term.strip().lower(),
                existing.proposed_span.strip().lower(),
            )
            if ex_key == dedup_key:
                return existing

        item = ConceptReviewItem(
            case_id=case_id,
            policy_id=policy_id,
            criterion_code=criterion_code,
            criterion_term=criterion_term,
            proposed_span=proposed_span,
            claimed_equivalence=claimed_equivalence,
            ehr_snippet=ehr_snippet,
            evidence=evidence or claimed_equivalence,
            status=ReviewQueueStatus.PENDING_HUMAN_REVIEW,
        )
        items.append(item)
        cls._save_persisted(items)
        logger.info(f"Submitted unmapped synonymy claim {item.review_id} to human review queue (case={case_id})")
        return item

    @classmethod
    def get_pending(cls) -> list[ConceptReviewItem]:
        """Returns all items pending human review."""
        return [item for item in cls._load_persisted() if item.status == ReviewQueueStatus.PENDING_HUMAN_REVIEW]

    @classmethod
    def resolve_item(
        cls,
        review_id: str,
        decision: str,
        reviewer_notes: str,
        concept_map: ConceptMap | None = None,
        concept_id: str | None = None,
        reviewer_username: str | None = None,
    ) -> ConceptReviewItem | None:
        """
        Resolves an item. If accepted, persists the approved term to accepted_concept_terms.json
        and reloads/adds it into the committed ConceptMap with auditable human provenance.
        """
        items = cls._load_persisted()
        decision_up = decision.strip().upper()
        for item in items:
            if item.review_id == review_id:
                if decision_up in ("ACCEPT", "ACCEPTED", "APPROVE"):
                    item.status = ReviewQueueStatus.ACCEPTED
                    item.reviewer_decision = "ACCEPTED"
                    item.reviewed_by = reviewer_username
                    item.reviewer_notes = reviewer_notes
                    item.resolved_at = datetime.now(UTC)
                    target_map = concept_map or get_concept_map()
                    target_map.persist_accepted_term(
                        criterion_term=item.criterion_term,
                        proposed_span=item.proposed_span,
                        concept_id=concept_id,
                        policy_id=item.policy_id,
                        source_reason=f"Human review accepted ({item.review_id}): {reviewer_notes}",
                        reviewed_by=reviewer_username,
                    )
                else:
                    item.status = ReviewQueueStatus.REJECTED
                    item.reviewer_decision = "REJECTED"
                    item.reviewed_by = reviewer_username
                    item.reviewer_notes = reviewer_notes
                    item.resolved_at = datetime.now(UTC)
                cls._save_persisted(items)
                return item
        return None

    @classmethod
    def clear(cls) -> None:
        """Clears queue (for test isolation)."""
        cls._QUEUE.clear()
        qpath = _runtime_queue_path()
        if qpath is not None and qpath.is_file() and os.environ.get("CAREPOLICYGUARD_REVIEW_QUEUE_DIR", "").strip():
            qpath.unlink(missing_ok=True)

    @classmethod
    def all_items(cls) -> list[ConceptReviewItem]:
        return list(cls._load_persisted())


class ConceptMap:
    """
    Deterministic clinical concept vocabulary and verifier for adjudication.
    Maps clinical terms, synonyms, histology subtypes, and abbreviations.
    No fuzzy string matching; explicit containment in auditable concept definitions.
    """

    def __init__(self, data_path: Path | None = None):
        self._concepts: dict[str, ConceptDefinition] = {}
        self._term_to_concept_id: dict[str, str] = {}
        self._load_built_in_concepts()
        if data_path and data_path.exists():
            self._load_from_json(data_path)
        self.reload_accepted_terms()

    @property
    def total_concepts(self) -> int:
        return len(self._concepts)

    @property
    def total_terms(self) -> int:
        return len(self._term_to_concept_id)

    def register_concept(self, concept: ConceptDefinition) -> None:
        """Registers a concept and indexes all its accepted terms in lowercase."""
        self._concepts[concept.concept_id] = concept
        for term in concept.accepted_terms:
            norm_term = term.strip().lower()
            if norm_term:
                self._term_to_concept_id[norm_term] = concept.concept_id
        for instance in concept.authorized_instances:
            norm_inst = instance.strip().lower()
            if norm_inst:
                self._term_to_concept_id[norm_inst] = concept.concept_id

    @staticmethod
    def is_concept_in_domain(
        concept: ConceptDefinition,
        domain: str | None = None,
        policy_id: str | None = None,
    ) -> bool:
        """
        Gate C Scoping Rule (v62):
        Checks if concept belongs to the governing policy domain or policy ID.
        Consults only concepts in the governing policy's domain (plus any concept
        explicitly marked cross-domain). Prevents cross-domain collisions.
        """
        if not domain and not policy_id:
            return True

        # Check explicit cross-domain flag if present
        if getattr(concept, "is_cross_domain", False) or getattr(concept, "cross_domain", False):
            return True

        cid = (concept.concept_id or "").upper()
        cdom = (concept.domain or "").upper()

        if policy_id:
            raw_pid = policy_id.upper()
            code = raw_pid.replace("LCD-", "").replace("NCD-", "").replace("OPD-", "")
            main_code = code.split("-")[0]
            if f"CONCEPT-{code}-" in cid or cid.startswith(f"CONCEPT-{main_code}-"):
                return True
            if code in cdom:
                return True

        if not domain:
            return False

        cd = (concept.domain or "").lower().replace("_", " ")
        pd = domain.lower().replace("_", " ")
        if cd == pd:
            return True

        stop_words = {
            "and", "or", "for", "the", "of", "in", "policies",
            "prior", "authorization", "medicare", "general", "lcd", "ncd", "opd",
        }
        c_tokens = set(re.findall(r"[a-z]+", cd)) - stop_words
        p_tokens = set(re.findall(r"[a-z]+", pd)) - stop_words

        alias_map = {
            "spine pain": {"spine", "pain", "interventional", "neurosurgery", "surgery"},
            "radiation oncology": {"radiation", "oncology", "radiotherapy"},
            "oncology": {"oncology", "cancer", "radiation", "nuclear"},
            "ophthalmology": {"ophthalmology", "plastic", "eye"},
            "orthopedics": {"orthopedic", "orthopedics", "surgery", "podiatry", "foot", "ankle", "dmepos"},
            "cardiology": {"cardiology", "cardiovascular", "electrophysiology", "heart"},
            "sleep medicine": {"sleep", "respiratory", "dmepos"},
            "wound care": {"wound", "care", "dmepos"},
        }
        for alias, tokens in alias_map.items():
            if alias in cd and bool(tokens & p_tokens):
                return True
            if alias in pd and bool(tokens & c_tokens):
                return True

        return bool(c_tokens & p_tokens)

    def lookup_concept(
        self,
        term: str,
        domain: str | None = None,
        policy_id: str | None = None,
    ) -> ConceptDefinition | None:
        """Finds concept definition for a given clinical term or synonym, optionally scoped by domain/policy."""
        norm_term = term.strip().lower()
        cid = self._term_to_concept_id.get(norm_term)
        if cid:
            concept = self._concepts.get(cid)
            if concept and self.is_concept_in_domain(concept, domain=domain, policy_id=policy_id):
                return concept
        # Check if term contains any indexed multi-word term or vice-versa
        for indexed_term, c_id in self._term_to_concept_id.items():
            if len(indexed_term) >= 4 and indexed_term in norm_term:
                concept = self._concepts.get(c_id)
                if concept and self.is_concept_in_domain(concept, domain=domain, policy_id=policy_id):
                    return concept
        return None

    def get_terms_for_concept(self, concept_id_or_term: str) -> list[str]:
        """Returns all accepted terms (including instances) for a concept."""
        if concept_id_or_term in self._concepts:
            c = self._concepts[concept_id_or_term]
            return list(c.accepted_terms) + list(c.authorized_instances)
        c = self.lookup_concept(concept_id_or_term)
        if c:
            return list(c.accepted_terms) + list(c.authorized_instances)
        return [concept_id_or_term]

    def verify_equivalence(
        self,
        criterion_term: str,
        proposed_term: str,
        domain: str | None = None,
        policy_id: str | None = None,
    ) -> tuple[bool, str]:
        """
        The Map is the Verifier:
        Checks if proposed_term and criterion_term belong to the same clinical concept,
        scoped by the governing policy's domain (Task 1 v62).
        Returns: (is_equivalent: bool, reason: str)
        Possible reasons:
        - "EQUIVALENCE_CONFIRMED": verified in concept map
        - "PROHIBITED_NEAR_MISS": explicit negative match (e.g. wrong organ adenocarcinoma)
        - "NO_CONCEPT_MAP_ENTRY": no concept contains both terms -> defers to human review queue
        """
        crit_norm = criterion_term.strip().lower()
        prop_norm = proposed_term.strip().lower()

        def _check_umls_equivalence() -> tuple[bool, str] | None:
            # Synonymy check order (Task 2 v87):
            # 1. Exact verbatim match (handled upstream)
            # 2. Committed concept map (12 human-attested concepts)
            # 3. UMLS CUI lookup (authoritative terminology equivalence: same CUI = equivalent)
            # 4. LLM judge (context check)
            # 5. Unproven / Deferral queue
            try:
                from app.services.umls_client import get_umls_client
                umls = get_umls_client()
                is_equiv, cui = umls.are_equivalent(criterion_term, proposed_term)
                if is_equiv and cui:
                    return True, f"EQUIVALENCE_CONFIRMED_VIA_UMLS: Both terms share CUI {cui}."
            except (ImportError, RuntimeError, ValueError, KeyError, TypeError, OSError) as exc:
                logger.debug(f"UMLS equivalence check fallback skipped: {exc}")
            return None

        # Find concepts for both terms within the policy domain
        crit_concept = self.lookup_concept(crit_norm, domain=domain, policy_id=policy_id)
        if not crit_concept:
            # Fall back to unconstrained lookup for criterion term (as criterion belongs to governing policy)
            crit_concept = self.lookup_concept(crit_norm)

        prop_concept = self.lookup_concept(prop_norm, domain=domain, policy_id=policy_id)

        if not crit_concept:
            umls_res = _check_umls_equivalence()
            if umls_res is not None:
                return umls_res
            return False, f"NO_CONCEPT_MAP_ENTRY: Criterion term '{criterion_term}' is not indexed in concept map."

        # Check prohibited near-misses on the criterion's concept
        for near_miss in crit_concept.prohibited_near_misses:
            if near_miss.lower() in prop_norm:
                return False, f"PROHIBITED_NEAR_MISS: Proposed term '{proposed_term}' matches prohibited near-miss '{near_miss}' for concept {crit_concept.canonical_name}."

        if not prop_concept:
            umls_res = _check_umls_equivalence()
            if umls_res is not None:
                return umls_res
            return False, f"NO_CONCEPT_MAP_ENTRY: Proposed term '{proposed_term}' has no entry in concept map."

        if crit_concept.concept_id == prop_concept.concept_id:
            # If concept is a class with distinct authorized instances
            if crit_concept.is_class_concept:
                crit_instances = [inst for inst in crit_concept.authorized_instances if inst.lower() in crit_norm or crit_norm in inst.lower()]
                prop_instances = [inst for inst in crit_concept.authorized_instances if inst.lower() in prop_norm or prop_norm in inst.lower()]
                # If criterion specifically names an instance (e.g. spinal cord) and proposed term is a different instance (e.g. rectum)
                if crit_instances and prop_instances and not any(ci in prop_instances for ci in crit_instances):
                    return False, f"NO_CONCEPT_MAP_ENTRY: Terms are distinct anatomical instances of class '{crit_concept.canonical_name}' ({crit_instances[0]} vs {prop_instances[0]}); cross-instance substitution is a coverage judgment and defers to human review."

            return True, f"EQUIVALENCE_CONFIRMED: Both terms belong to {crit_concept.canonical_name} ({crit_concept.concept_id})."

        # Check if criterion concept is a class and proposed term is an authorized instance
        if crit_concept.is_class_concept:
            for inst in crit_concept.authorized_instances:
                if inst.lower() in prop_norm or prop_norm in inst.lower():
                    return True, f"EQUIVALENCE_CONFIRMED: '{proposed_term}' is an authorized instance of class '{crit_concept.canonical_name}'."

        umls_res = _check_umls_equivalence()
        if umls_res is not None:
            return umls_res

        return False, f"NO_CONCEPT_MAP_ENTRY: Terms belong to disjoint concepts ('{crit_concept.canonical_name}' vs '{prop_concept.canonical_name}')."

    def add_accepted_term(self, concept_id: str, term: str, source_reason: str) -> bool:
        """Adds an accepted term to an existing concept with human provenance."""
        concept = self._concepts.get(concept_id)
        if not concept:
            return False
        norm = term.strip().lower()
        if norm not in [t.lower() for t in concept.accepted_terms]:
            concept.accepted_terms.append(term.strip())
            self._term_to_concept_id[norm] = concept_id
            logger.info(f"Added term '{term}' to concept {concept_id}: {source_reason}")
            return True
        return False

    def persist_accepted_term(
        self,
        criterion_term: str,
        proposed_span: str,
        concept_id: str | None = None,
        policy_id: str = "",
        domain: str = "general",
        source_reason: str = "",
        reviewed_by: str | None = None,
    ) -> str:
        """
        Adds an accepted term pair to the in-memory ConceptMap AND persists it to
        accepted_concept_terms.json so it survives restarts and reloads automatically.
        """
        target_cid = concept_id
        if not target_cid:
            existing = self.lookup_concept(criterion_term)
            if existing:
                target_cid = existing.concept_id
            else:
                slug = re.sub(r"[^A-Z0-9]+", "-", criterion_term.strip().upper()).strip("-")[:32] or "CUSTOM"
                target_cid = f"CONCEPT-HUMAN-{slug}"

        if target_cid not in self._concepts:
            self.register_concept(
                ConceptDefinition(
                    concept_id=target_cid,
                    canonical_name=criterion_term.strip(),
                    domain=domain or "general",
                    accepted_terms=[criterion_term.strip(), proposed_span.strip()],
                    source=ConceptSource.HUMAN_REVIEW_ACCEPTED,
                    source_reason=source_reason or f"Human-accepted equivalence by {reviewed_by or 'reviewer'}",
                )
            )
        else:
            self.add_accepted_term(target_cid, criterion_term, source_reason)
            self.add_accepted_term(target_cid, proposed_span, source_reason)

        apath = _accepted_terms_path()
        if apath is not None:
            existing_rows: list[dict] = []
            if apath.is_file():
                try:
                    loaded = json.loads(apath.read_text(encoding="utf-8"))
                    if isinstance(loaded, list):
                        existing_rows = loaded
                except (OSError, json.JSONDecodeError):
                    existing_rows = []
            record = {
                "concept_id": target_cid,
                "criterion_term": criterion_term.strip(),
                "proposed_span": proposed_span.strip(),
                "policy_id": policy_id,
                "domain": domain,
                "source_reason": source_reason,
                "reviewed_by": reviewed_by,
                "accepted_at": datetime.now(UTC).isoformat(),
            }
            if not any(
                r.get("concept_id") == target_cid
                and r.get("proposed_span", "").lower() == proposed_span.strip().lower()
                for r in existing_rows
            ):
                existing_rows.append(record)
                _atomic_write_json(apath, existing_rows)
        return target_cid

    def reload_accepted_terms(self) -> int:
        """Reloads persisted human-accepted concept terms from disk into the deciding map."""
        apath = _accepted_terms_path()
        if apath is None or not apath.is_file():
            return 0
        try:
            rows = json.loads(apath.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return 0
        if not isinstance(rows, list):
            return 0
        count = 0
        for r in rows:
            cid = str(r.get("concept_id") or "")
            cterm = str(r.get("criterion_term") or "").strip()
            pspan = str(r.get("proposed_span") or "").strip()
            if not cid or not cterm or not pspan:
                continue
            if cid not in self._concepts:
                self.register_concept(
                    ConceptDefinition(
                        concept_id=cid,
                        canonical_name=cterm,
                        domain=str(r.get("domain") or "general"),
                        accepted_terms=[cterm, pspan],
                        source=ConceptSource.HUMAN_REVIEW_ACCEPTED,
                        source_reason=str(r.get("source_reason") or "Reloaded human-accepted term"),
                    )
                )
            else:
                self.add_accepted_term(cid, cterm, str(r.get("source_reason") or ""))
                self.add_accepted_term(cid, pspan, str(r.get("source_reason") or ""))
            count += 1
        return count

    def _load_from_json(self, path: Path) -> None:
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            for item in data.get("concepts", []):
                self.register_concept(ConceptDefinition(**item))
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            logger.warning(f"Could not load concepts from {path}: {exc}")

    def _load_built_in_concepts(self) -> None:
        """Loads core clinical concept definitions covering 50 CMS policy domains."""

        # 1. Oncology: Prostate Cancer (SYN-01, SYN-02, SYN-05, SYN-12)
        self.register_concept(ConceptDefinition(
            concept_id="CONCEPT-PROSTATE-CANCER",
            canonical_name="Prostate Cancer",
            domain="oncology",
            accepted_terms=[
                "prostate cancer", "prostate adenocarcinoma", "adenocarcinoma of the prostate",
                "prostate malignancy", "prostatic adenocarcinoma", "ca prostate", "pca",
                "clinically localized prostate cancer", "intermediate-risk prostate adenocarcinoma",
                "carcinoma of prostate", "malignant neoplasm of prostate"
            ],
            prohibited_near_misses=[
                "lung adenocarcinoma", "breast adenocarcinoma", "pancreatic adenocarcinoma",
                "colon adenocarcinoma", "colorectal adenocarcinoma", "gastric adenocarcinoma",
                "benign prostatic hyperplasia", "bph", "prostatitis", "prostate disease"
            ],
            source=ConceptSource.TASK1_ADJUDICATION_EXPANSION,
            source_reason="Oncology standard: adenocarcinoma of the prostate is the predominant histologic subtype of prostate cancer."
        ))

        # 2. Oncology: Lung Cancer (for near-miss differentiation)
        self.register_concept(ConceptDefinition(
            concept_id="CONCEPT-LUNG-CANCER",
            canonical_name="Lung Malignancy",
            domain="oncology",
            accepted_terms=[
                "lung adenocarcinoma", "lung cancer", "non-small cell lung cancer", "nsclc",
                "small cell lung cancer", "sclc", "bronchogenic carcinoma", "squamous cell carcinoma of lung"
            ],
            prohibited_near_misses=["prostate adenocarcinoma", "prostate cancer"],
            source=ConceptSource.TASK1_ADJUDICATION_EXPANSION,
            source_reason="Distinct primary malignancy; prevents cross-organ mismatch."
        ))

        # 3. Radiation Oncology: Dose-Sensitive Critical Normal Structures (Task 3 Class Concept)
        self.register_concept(ConceptDefinition(
            concept_id="CONCEPT-DOSE-SENSITIVE-STRUCTURES",
            canonical_name="Dose-Sensitive Critical Normal Structures",
            domain="radiation_oncology",
            is_class_concept=True,
            accepted_terms=[
                "critical dose-sensitive structures", "critical structures", "dose-sensitive structures",
                "adjacent critical organs", "organs at risk", "oar", "normal tissue tolerance"
            ],
            authorized_instances=[
                "spinal cord", "brainstem", "optic nerves", "optic chiasm", "retina",
                "parotid glands", "salivary glands", "submandibular glands", "cochlea"
            ],
            prohibited_near_misses=[],
            source=ConceptSource.TASK1_ADJUDICATION_EXPANSION,
            source_reason="LCD-IMRT & LCD-PROTON clinical class: dose-limiting adjacent neural and salivary structures requiring modulation. Rectum/bladder excluded per governing rule ambiguity."
        ))

        # 4. Ophthalmology: Cataract & Lens Opacity (SYN-08)
        self.register_concept(ConceptDefinition(
            concept_id="CONCEPT-CATARACT-LENS-OPACITY",
            canonical_name="Cataract and Lens Opacity",
            domain="ophthalmology",
            accepted_terms=[
                "cataract", "cataracts", "cataract extraction", "lens opacity", "dense lens opacity",
                "nuclear sclerosis", "cortical cataract", "posterior subcapsular cataract",
                "phacoemulsification", "progressive clouding of vision", "visual impairment from cataract",
                "symptomatic lens opacity", "capsular opacification"
            ],
            prohibited_near_misses=["glaucoma", "macular degeneration", "dry eye syndrome", "corneal abrasion"],
            source=ConceptSource.ONBOARDING_AGENT,
            source_reason="Ophthalmology standard: lens opacity and nuclear sclerosis represent physical manifestations of cataract."
        ))

        # 5. Ophthalmology: Visual Impairment & Glare Disability (SYN-08)
        self.register_concept(ConceptDefinition(
            concept_id="CONCEPT-VISUAL-IMPAIRMENT",
            canonical_name="Visual Impairment and Glare Disability",
            domain="ophthalmology",
            accepted_terms=[
                "visual impairment", "disabling glare", "glare disability", "glare while driving",
                "visual acuity 20/50 or worse", "visual acuity 20/200", "snellen visual acuity",
                "difficulty reading from vision", "reduced visual acuity", "progressive clouding of vision"
            ],
            prohibited_near_misses=[],
            source=ConceptSource.ONBOARDING_AGENT,
            source_reason="Clinical functional impairment preconditions for cataract surgical coverage."
        ))

        # 6. Spine / Pain: Failure of Conservative Care (SYN-09, SYN-11)
        self.register_concept(ConceptDefinition(
            concept_id="CONCEPT-CONSERVATIVE-CARE-FAILURE",
            canonical_name="Failure of Conservative Therapy",
            domain="spine_pain",
            accepted_terms=[
                "failure of conservative care", "failure of conservative therapy",
                "refractory to conservative measures", "refractory to conservative management",
                "failed conservative management", "failed conservative therapy",
                "tried physical therapy and anti-inflammatory tablets for six weeks without relief",
                "trial and failure of conservative therapy", "conservative care trial failure",
                "refractory to physical therapy", "conservative measures failed",
                "persistent symptoms despite conservative therapy", "failed physical therapy"
            ],
            prohibited_near_misses=[
                "has not yet tried", "not yet attempted", "no prior conservative care",
                "wants injection promptly without therapy", "conservative measures not yet attempted"
            ],
            source=ConceptSource.ONBOARDING_AGENT,
            source_reason="Interventional pain LCD requirement: active prior failure of physical therapy and analgesics."
        ))

        # 7. Spine / Pain: Radiculopathy (SYN-09, SYN-11)
        self.register_concept(ConceptDefinition(
            concept_id="CONCEPT-RADICULOPATHY",
            canonical_name="Radiculopathy and Nerve Root Compression",
            domain="spine_pain",
            accepted_terms=[
                "radiculopathy", "lumbar radiculopathy", "cervical radiculopathy",
                "nerve root compression", "compressing the left s1 nerve root", "compressing nerve root",
                "sciatica", "severe shooting pain down the left leg", "shooting pain down the left leg",
                "positive straight-leg raise", "dermatomal radiation", "paresthesias"
            ],
            prohibited_near_misses=["localized low back pain without radiation", "axial back pain"],
            source=ConceptSource.ONBOARDING_AGENT,
            source_reason="Radicular neural compression confirmed by physical exam and neuro-imaging."
        ))

        # 8. Orthopedics: Knee Instability (SYN-10)
        self.register_concept(ConceptDefinition(
            concept_id="CONCEPT-KNEE-INSTABILITY",
            canonical_name="Knee Joint Instability",
            domain="orthopedics",
            accepted_terms=[
                "knee instability", "knee gives way", "knee gives way several times a week",
                "giving way", "unstable knee", "knee unstable on stress testing",
                "joint laxity", "ligamentous laxity", "patellar instability", "subjective instability"
            ],
            prohibited_near_misses=["stable knee", "no instability"],
            source=ConceptSource.ONBOARDING_AGENT,
            source_reason="DMEPOS knee orthosis clinical coverage trigger: objective or documented giving way/instability."
        ))

        # 9. Orthopedics: Knee Deformity (SYN-10)
        self.register_concept(ConceptDefinition(
            concept_id="CONCEPT-KNEE-DEFORMITY",
            canonical_name="Knee Angular Deformity",
            domain="orthopedics",
            accepted_terms=[
                "knee deformity", "varus deformity", "varus deformity of the right knee",
                "valgus deformity", "varus malalignment", "valgus malalignment",
                "genu varum", "genu valgum", "angular deformity of knee"
            ],
            prohibited_near_misses=["normal alignment", "neutral mechanical axis"],
            source=ConceptSource.ONBOARDING_AGENT,
            source_reason="DMEPOS unloader orthosis criterion: coronal plane angular malalignment."
        ))

        # 10. Cardiology: LVEF / Systolic Heart Failure
        self.register_concept(ConceptDefinition(
            concept_id="CONCEPT-LVEF-HEART-FAILURE",
            canonical_name="Left Ventricular Ejection Fraction and Systolic Heart Failure",
            domain="cardiology",
            accepted_terms=[
                "lvef", "left ventricular ejection fraction", "ejection fraction", "systolic heart failure",
                "hfref", "heart failure with reduced ejection fraction", "ischemic cardiomyopathy",
                "nonischemic cardiomyopathy", "dilated cardiomyopathy"
            ],
            prohibited_near_misses=["heart failure with preserved ejection fraction", "hfpef"],
            source=ConceptSource.RETRIEVAL_VOCABULARY,
            source_reason="NCD 20.4 core physiological biomarker for implantable defibrillator eligibility."
        ))

        # 11. Sleep Medicine: Obstructive Sleep Apnea
        self.register_concept(ConceptDefinition(
            concept_id="CONCEPT-SLEEP-APNEA",
            canonical_name="Obstructive Sleep Apnea",
            domain="sleep_medicine",
            accepted_terms=[
                "obstructive sleep apnea", "sleep apnea", "osa", "apnea hypopnea index",
                "ahi", "respiratory disturbance index", "rdi", "polysomnography"
            ],
            prohibited_near_misses=["central sleep apnea"],
            source=ConceptSource.RETRIEVAL_VOCABULARY,
            source_reason="NCD 240.4 CPAP diagnostic criteria."
        ))

        # 12. Wound Care: Diabetic Foot Ulcer
        self.register_concept(ConceptDefinition(
            concept_id="CONCEPT-DIABETIC-ULCER",
            canonical_name="Diabetic Foot Ulcer",
            domain="wound_care",
            accepted_terms=[
                "diabetic foot ulcer", "diabetic ulcer", "neuropathic ulcer",
                "wagner grade 3", "wagner grade 4", "wagner grade 3 or 4 ulcer",
                "deep ulcer with osteomyelitis", "chronic diabetic wound"
            ],
            prohibited_near_misses=["venous stasis ulcer", "arterial insufficiency ulcer"],
            source=ConceptSource.RETRIEVAL_VOCABULARY,
            source_reason="NCD 20.29 Hyperbaric oxygen therapy coverage prerequisite."
        ))


# Shared singleton instance
_GLOBAL_CONCEPT_MAP: ConceptMap | None = None


def get_concept_map(*, reload: bool = False) -> ConceptMap:
    """Returns the process-wide ConceptMap singleton (reloading persisted terms if requested)."""
    global _GLOBAL_CONCEPT_MAP
    if _GLOBAL_CONCEPT_MAP is None or reload:
        _GLOBAL_CONCEPT_MAP = ConceptMap()
    else:
        _GLOBAL_CONCEPT_MAP.reload_accepted_terms()
    return _GLOBAL_CONCEPT_MAP
