"""Evidence-only comparison for an existing, pending criterion."""

import json
from dataclasses import dataclass
from pathlib import Path

from scripts.audit_and_populate_policy_queue import extract_doc_text_variants

CACHE = Path(__file__).resolve().parents[1] / "data/policies_extended/mcd_cache"


@dataclass(frozen=True)
class SourceIdentity:
    kind: str
    identifier: str
    display_id: str
    version: str

    def __post_init__(self):
        if self.kind not in {"LCD", "NCD"} or not self.identifier.isdecimal() or not self.version.isdecimal():
            raise ValueError("A numbered LCD or NCD and version are required")

    @property
    def url(self):
        base = "https://www.cms.gov/medicare-coverage-database/view/"
        if self.kind == "NCD":
            return f"{base}ncd.aspx?ncdid={self.identifier}&ncdver={self.version}"
        return f"{base}lcd.aspx?lcdid={self.identifier}&ver={self.version}"


def load_source(agent, policy_id, source):
    cache_path = CACHE / f"{policy_id}.json"
    if cache_path.is_file():
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        if source.kind == "LCD":
            actual = (str(data.get("lcd_id")), str(data.get("lcd_version")))
            effective_date = data.get("rev_eff_date")
            coverage = data.get("indication")
        else:
            actual = (str(data.get("document_id")), str(data.get("document_version")))
            effective_date = data.get("effective_date")
            coverage = data.get("indications_limitations")
            if data.get("document_display_id") != source.display_id:
                return None, "cache", None, "Cached NCD manual section does not match the source identity."
        if actual != (source.identifier, source.version) or not coverage:
            return None, "cache", effective_date, "Cached document ID, version, or coverage text could not be verified."
        return {"coverage": coverage}, "cache", effective_date, None

    live = agent.fetch_mcd_document(source.identifier, source.display_id, source=source)
    if live is None:
        return None, "live_fetch", None, "Source unavailable through Agent 5."
    return live, "live_fetch", None, "Live response did not establish the requested document version and effective date."


def reconcile_criterion(agent, policy_id, criterion_code, encoded, queue, source, comparison):
    """Locate a reviewed passage and record its support for a proposed finding."""
    if (
        encoded.get("criterion_code") != criterion_code
        or queue.get("criterion_code") != criterion_code
        or queue.get("policy_id") != policy_id
        or queue.get("status") != "PENDING_HUMAN_REVIEW"
        or any(queue.get(field) is not None for field in ("reviewer_decision", "reviewed_by", "reviewed_at"))
    ):
        raise ValueError("Reconciliation requires a matching pending, undecided criterion")
    fields = (
        "description", "clinical_intent", "criterion_type", "entity_names", "keywords",
        "threshold", "operator", "target_unit", "min_score", "criterion_role", "is_exclusion",
        "required_temporal_window", "or_group", "exempt_when_criterion_met", "negation_sensitive",
        "min_duration_days", "ordinal_allowed", "icd10_preconditions", "cpt_preconditions",
    )
    doc, provenance, effective_date, problem = load_source(agent, policy_id, source)
    passages = comparison["passages"]
    variants = extract_doc_text_variants(doc) if doc is not None else []
    found = []
    for passage in passages:
        selected = next(
            (text for text in variants if agent.verify_verbatim_quote(text, passage)), None
        )
        if selected is None:
            continue
        normalized = " ".join(passage.split())
        start = selected.index(normalized)
        found.append(selected[start:start + len(normalized)])
    if len(found) != len(passages):
        problem = problem or "The proposed exact passage could not be located in the source."

    outcome = comparison["outcome"]
    if outcome not in {"citation_patch", "rule_diff", "unresolved"}:
        raise ValueError("Unknown reconciliation outcome")
    artifact = dict(comparison.get("prepared_artifact", {}))
    if outcome == "citation_patch" and not any(
        agent.verify_verbatim_quote(text, artifact.get("corrected_excerpt", "")) for text in variants
    ):
        problem = problem or "Proposed corrected excerpt failed the verbatim check."
    if outcome == "rule_diff" and not all(artifact.get(key) for key in ("field_changes", "synthetic_case")):
        problem = problem or "A field diff and a synthetic proof case were not prepared."
    if problem or outcome == "unresolved":
        outcome = "unresolved"
        artifact = {"unresolved_reason": problem or comparison["rationale"]}

    return {
        "policy_id": policy_id,
        "criterion_code": criterion_code,
        "source": {
            "document_id": source.identifier, "display_id": source.display_id, "version": source.version,
            "effective_date": effective_date, "provenance": provenance, "url": source.url,
        },
        "source_passages": found,
        "source_unavailable": problem if not found else None,
        "queue_source": queue["cms_document"],
        "encoded_rule": {key: encoded[key] for key in fields if key in encoded},
        "outcome": outcome,
        "rationale": comparison["rationale"],
        "prepared_artifact": artifact,
    }
