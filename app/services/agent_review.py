"""Evidence packets for queue review. This module never records review decisions."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

QUEUE_PATHS = {
    "concept": Path("concept_map/draft_concept_entries.json"),
    "policy": Path("policy_verification_records.json"),
}
PENDING = "PENDING_HUMAN_REVIEW"
SCHEMA_VERSION = 2
RISKS = ("LOW", "MEDIUM", "HIGH")
RECOMMENDATIONS = ("ACCEPT_CANDIDATE", "REJECT_CANDIDATE", "UNRESOLVED")
REVIEW_FIELDS = {"reviewer_notes", "reviewed_by", "reviewed_at"}
CRITERION_FIELDS = (
    "criterion_code", "description", "clinical_intent", "criterion_type", "keywords", "entity_names",
    "min_score", "is_exclusion", "threshold", "operator", "target_unit", "required_temporal_window",
    "min_duration_days", "ordinal_allowed", "or_group", "exempt_when_criterion_met", "criterion_role",
    "cms_document", "source_text_excerpt", "source_section",
)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _source_metadata(root, pid, citation):
    cache = root / "policies_extended/mcd_cache" / f"{pid}.json"
    if not cache.is_file():
        return None
    doc = read_json(cache)
    if doc.get("lcd_id"):
        ident = str(doc["lcd_id"])
        compatible = bool(re.search(rf"\bL{re.escape(ident)}\b", citation or "", re.IGNORECASE))
        return {"document_id": ident, "version": doc.get("lcd_version"), "effective_date": doc.get("rev_eff_date"),
                "reference": cache.relative_to(root).as_posix(), "matches_citation": compatible}
    if doc.get("document_id"):
        section = str(doc.get("document_display_id", ""))
        ident = str(doc["document_id"])
        compatible = bool(section and re.search(rf"\b{re.escape(section)}\b", citation or ""))
        return {"document_id": ident, "manual_section": section, "version": doc.get("document_version"),
                "effective_date": doc.get("effective_date"), "reference": cache.relative_to(root).as_posix(),
                "matches_citation": compatible}
    return None


def item_id(inputs):
    row = inputs["item"]
    if inputs["queue"] == "concept":
        return row["entry_id"]
    code = row["criterion_code"]
    if "criterion_code" in inputs.get("duplicates", []):
        return f"{row['policy_id']}/{code}"
    return code


def collect_inputs(root):
    """Read queue records and linked public/synthetic evidence without contacting services."""
    policies = {}
    reconciliation = root / "policy_reconciliation_v114.json"
    findings = {}
    if reconciliation.is_file():
        data = read_json(reconciliation)
        findings = {f["criterion_code"]: f["outcome"] for f in data["findings"]}
        tech = data.get("tech_queue_record")
        if tech is not None:
            findings[tech["criterion_code"]] = "unresolved" if tech["verbatim_check"] != "PASS" else "citation_patch"

    inputs = []
    for queue, relative in QUEUE_PATHS.items():
        rows = read_json(root / relative)
        identity = "entry_id" if queue == "concept" else "criterion_code"
        keys = Counter(r[identity] for r in rows)
        concept_keys = Counter(r.get("concept_id") for r in rows)
        criterion_keys = Counter((r.get("policy_id"), r.get("criterion_code")) for r in rows)
        for row in rows:
            if row["status"] != PENDING:
                continue
            duplicates = [identity] if keys[row[identity]] > 1 else []
            if queue == "concept":
                if row.get("concept_id") and concept_keys[row["concept_id"]] > 1:
                    duplicates.append("concept_id")
                if criterion_keys[(row.get("policy_id"), row.get("criterion_code"))] > 1:
                    duplicates.append("policy/criterion")
            item = {key: v for key, v in row.items() if key not in REVIEW_FIELDS}
            entry = {"queue": queue, "item": item, "duplicates": duplicates, "queue_reference": relative.as_posix()}
            if queue == "policy":
                pid = row["policy_id"]
                if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", pid):
                    raise ValueError("Invalid policy identifier")
                if pid not in policies:
                    paths = (root / folder / f"{pid}.json" for folder in ("policies_extended", "policies"))
                    path = next((candidate for candidate in paths if candidate.is_file()), None)
                    policies[pid] = (read_json(path), path.relative_to(root).as_posix()) if path else ({}, None)
                document, policy_path = policies[pid]
                criterion = next((c for c in document.get("criteria", []) if c["criterion_code"] == row[identity]), None)
                entry.update(
                    criterion={k: criterion[k] for k in CRITERION_FIELDS if k in criterion} if criterion else None,
                    policy_reference=policy_path,
                    source=_source_metadata(root, pid, row.get("cms_document")),
                    reconciliation=findings.get(row[identity]),
                )
            inputs.append(entry)
    return inputs


def input_hash(inputs):
    packed = json.dumps([SCHEMA_VERSION, inputs], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(packed.encode("utf-8")).hexdigest()


def _check(checks, name, passed, reason):
    checks[name] = {"result": "not_applicable" if passed is None else ("pass" if passed else "fail"), "reason": reason}


def _terms(values):
    if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
        raise ValueError("Invalid term list")
    return [v.strip().casefold() for v in values if v.strip()]


def _concept_checks(row, checks):
    accepted = _terms(row.get("accepted_terms", []))
    near = _terms(row.get("prohibited_near_misses", []))
    overlap = sorted(set(accepted).intersection(near))
    grounded = bool((row.get("grounding_quote") or "").strip())
    governing = row.get("governing_rule_check") == "PASS_EQUIVALENCE"
    evidence = defaultdict(set)
    for term in (row.get("umls_evidence") or {}).get("terms", []):
        key = term["term"].strip().casefold()
        if key in accepted:
            confirmed = term.get("confirmed") is True
            evidence[key].add((confirmed, term.get("cui") if confirmed else None))
    confirmed = {key for key, records in evidence.items() if any(is_confirmed for is_confirmed, _ in records)}
    cuis = sorted({cui for records in evidence.values() for ok, cui in records if ok and cui})
    conflict = any(len(records) > 1 for records in evidence.values()) or len(cuis) > 1
    complete = bool(accepted) and confirmed == set(accepted)
    _check(checks, "governing_rule", governing, row.get("governing_rule_check") or "Missing governing rule")
    _check(checks, "grounding", grounded, "Grounding quote must be present")
    _check(checks, "accepted_terms", bool(accepted) and len(accepted) == len(set(accepted)),
           f"{len(set(accepted))} distinct nonblank accepted terms. Duplicates must be resolved.")
    _check(checks, "near_misses", bool(near) and not overlap, "Prohibited terms must be present and separate")
    _check(checks, "umls_confirmation", complete, "Each accepted term requires recorded confirmation for LOW risk")
    _check(checks, "umls_conflict", not conflict, "Conflicting confirmation or distinct CUIs require review")
    return not governing or not grounded or bool(overlap) or conflict, {
        "terms_checked": sorted(evidence),
        "terms_confirmed": sorted(confirmed),
        "terms_unconfirmed": sorted(set(accepted) - confirmed),
        "distinct_cuis": cuis, "accepted_near_miss_overlap": overlap,
    }


def _policy_checks(inputs, checks):
    row, source = inputs["item"], inputs.get("source") or {}
    criterion = inputs.get("criterion") or {}
    verbatim = row.get("verbatim_check") == "PASS"
    source_matches = bool(row.get("cms_document") and row.get("source_section") and source.get("document_id")
                          and source.get("matches_citation", True))
    encoded = bool(criterion.get("description") and (criterion.get("keywords") or criterion.get("entity_names"))
                   and isinstance(criterion.get("min_score"), (int, float))
                   and criterion.get("is_exclusion") is row.get("is_exclusion")
                   and criterion["description"] == row.get("criterion_description")
                   and all(criterion.get(field) == row.get(field)
                           for field in ("cms_document", "source_text_excerpt") if field in criterion))
    temporal = (criterion.get("required_temporal_window") or "").strip()
    threshold = any(criterion.get(k) is not None for k in ("threshold", "operator", "min_duration_days"))
    temporal_judgment = bool(re.search(r"\d|\b(?:unless|except|or)\b", temporal, re.IGNORECASE))
    combination = bool(criterion.get("or_group") or criterion.get("exempt_when_criterion_met"))
    description = criterion.get("description") or ""
    embedded_threshold = bool(re.search(
        r"(?:[<>??]=?\s*\d|\bwithin\s+\d|\b(?:grade|stage|class|category)\s+(?:[IVX]+|\d))",
        description, re.IGNORECASE,
    ))
    source_conflict = bool(re.search(r"\bsource status is (?:MISMATCH|unverified)\b", description, re.IGNORECASE))
    judgment = threshold or temporal_judgment or combination or embedded_threshold
    unresolved = inputs.get("reconciliation") in {"unresolved", "rule_diff"}
    _check(checks, "verbatim", verbatim, row.get("verbatim_check") or "Missing verbatim status")
    _check(checks, "source_identity", source_matches, "Queue citation must match a source document; cache supplies version and date when present")
    _check(checks, "source_conflict", not source_conflict, "Encoded source mismatch requires human review")
    _check(checks, "encoded_rule", encoded, "Compare description, terms, minimum score and exclusion flag to the policy")
    _check(checks, "threshold_window_combination", not judgment, "Explicit numeric, temporal or combination judgments require human review")
    _check(checks, "v114_reconciliation", not unresolved if inputs.get("reconciliation") else None,
           inputs.get("reconciliation") or "Outside the v114 findings")
    _check(checks, "approval_gate", verbatim and not unresolved, "FAIL, NO_DOCUMENT and unresolved findings block batch approval")
    return not verbatim or not source_matches or source_conflict or judgment or unresolved or not encoded


def _references(inputs):
    refs = {"queue": inputs.get("queue_reference", "queue record")}
    if inputs.get("policy_reference"):
        refs["policy_criterion"] = inputs["policy_reference"]
    if inputs.get("source"):
        refs["mcd_cache"] = inputs["source"].get("reference", "MCD source identity")
    if inputs.get("reconciliation"):
        refs["v114_reconciliation"] = "policy_reconciliation_v114.json"
    if inputs["item"].get("umls_evidence"):
        refs["umls_evidence"] = "Recorded UMLS evidence on queue item"
    return refs


def _agent_response(call, payload, *, reviewer):
    try:
        value = call(payload)
        data = json.loads(value) if isinstance(value, str) else value
        if not isinstance(data, dict) or not isinstance(data.get("rationale"), str) or not data["rationale"].strip():
            raise ValueError
        if reviewer:
            if data.get("recommendation") not in RECOMMENDATIONS or data.get("risk") not in RISKS:
                raise ValueError
            refs, flags = data.get("evidence_references"), data.get("uncertainty_flags")
            if (not isinstance(refs, list) or not refs or not all(isinstance(r, str) and r in payload["references"] for r in refs)
                or not isinstance(flags, list) or not all(isinstance(flag, str) for flag in flags)):
                raise ValueError
            return {"status": "completed", **{key: data[key] for key in (
                "recommendation", "risk", "rationale", "evidence_references", "uncertainty_flags")}}
        if type(data.get("material_conflict")) is not bool:
            raise ValueError
        return {"status": "completed", "material_conflict": data["material_conflict"], "rationale": data["rationale"]}
    except TimeoutError:
        return {"status": "failed", "reason": "Agent timed out"}
    except (ValueError, TypeError):
        return {"status": "failed", "reason": "Invalid structured output or missing evidence references"}
    except (OSError, RuntimeError):
        return {"status": "failed", "reason": "Local model unavailable"}


def build_packet(inputs, *, reviewer=None, challenger=None):
    queue, row = inputs["queue"], inputs["item"]
    checks = {}
    evidence = {}
    if queue == "concept":
        high, evidence = _concept_checks(row, checks)
    elif queue == "policy":
        high = _policy_checks(inputs, checks)
    else:
        raise ValueError("Unknown queue")
    exclusion = row.get("is_exclusion")
    _check(checks, "non_exclusion", exclusion is False, "Exclusions and missing flags require human review")
    duplicates = inputs.get("duplicates", [])
    _check(checks, "unique", not duplicates, "Duplicate keys: " + ", ".join(duplicates) if duplicates else "No duplicate keys")
    pending = row.get("status") == PENDING and row.get("reviewer_decision") is None
    _check(checks, "pending", pending, "Queue record must be pending and undecided")
    high = high or exclusion is not False or bool(duplicates) or not pending
    risk = "HIGH" if high else ("MEDIUM" if any(c["result"] == "fail" for c in checks.values()) else "LOW")
    recommendation = "ACCEPT_CANDIDATE" if risk == "LOW" else "UNRESOLVED"
    rationale = ("Recorded evidence satisfies the deterministic candidate checks."
                 if risk == "LOW" else "A human reviewer must assess the failed deterministic checks.")
    refs = _references(inputs)
    review = {"status": "not_run", "reason": "Deterministic-only packet"}
    challenge = dict(review)
    if reviewer is not None or challenger is not None:
        payload = {"inputs": inputs, "checks": checks, "references": refs, "deterministic_risk": risk}
        review = _agent_response(reviewer, payload, reviewer=True) if reviewer else {"status": "failed", "reason": "Reviewer unavailable"}
        challenge = _agent_response(challenger, {**payload, "review": review}, reviewer=False) if challenger else {
            "status": "failed", "reason": "Challenger unavailable"
        }
        if review["status"] == "completed":
            risk = max(risk, review["risk"], key=RISKS.index)
        concern = (review["status"] != "completed" or challenge["status"] != "completed"
                   or review.get("recommendation") != "ACCEPT_CANDIDATE" or review.get("uncertainty_flags")
                   or challenge.get("material_conflict"))
        if concern:
            risk = max(risk, "MEDIUM", key=RISKS.index)
        if risk != "LOW" or concern:
            recommendation = "UNRESOLVED"
            rationale = "Agent evidence or deterministic risk requires human review."
    return {
        "queue": queue, "item_id": item_id(inputs), "policy_id": row.get("policy_id"),
        "criterion_code": row.get("criterion_code"), "references": refs, "checks": checks,
        "evidence_summary": evidence, "source": inputs.get("source"),
        "reconciliation": inputs.get("reconciliation"), "recommendation": recommendation, "risk": risk,
        "rationale": rationale, "reviewer": review, "challenge": challenge,
        "input_hash": input_hash(inputs), "generated_at": datetime.now(UTC).isoformat(),
        "provenance": "deterministic and injected reviewers" if reviewer or challenger else "deterministic",
        "human_decision": None,
    }


def generate_packets(inputs, previous=()):
    existing = {(p["queue"], p["item_id"]): p for p in previous}
    packets, missing, failures = [], [], []
    reused = 0
    for entry in inputs:
        key = entry["queue"], item_id(entry)
        prior = existing.get(key)
        try:
            if prior and prior.get("input_hash") == input_hash(entry):
                packets.append(prior)
                reused += 1
            else:
                packets.append(build_packet(entry))
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            missing.append(":".join(key))
            failures.append({"item": ":".join(key), "reason": type(exc).__name__})
    return {"packets": packets, "generated": len(packets) - reused, "reused": reused,
            "failed": len(missing), "missing": missing, "failures": failures}
