"""Catalog consistency validation against repo official-ID registry.

No external facts are invented: checks internal consistency only
(official id vs cms_reference, jurisdiction type vs official type,
duplicate source documents, missing provenance/effective-date basis).
"""
import json
from collections import Counter
from pathlib import Path

_DATA = Path(__file__).resolve().parent.parent / "data"

def load_catalog():
    ids = json.loads((_DATA / "official_cms_ids.json").read_text())
    docs = {}
    for d in ("policies", "policies_extended"):
        for f in (_DATA / d).glob("*.json"):
            try:
                j = json.loads(f.read_text())
            except (OSError, ValueError):
                continue
            if isinstance(j, dict) and j.get("policy_id") in ids:
                docs.setdefault(j["policy_id"], j)
    return ids, docs

def validate_catalog():
    ids, docs = load_catalog()
    issues = []
    counts = Counter(ids.values())
    for pid, official in sorted(ids.items()):
        doc = docs.get(pid)
        if doc is None:
            issues.append({"policy_id": pid, "issue": "missing_policy_doc"})
            continue
        ref = doc.get("cms_reference") or {}
        if ref.get("real_cms_id") != official:
            issues.append({"policy_id": pid, "issue": "official_id_mismatch",
                           "registry": official, "cms_reference": ref.get("real_cms_id")})
        typ = official.split()[0]
        jur = doc.get("jurisdiction") or ""
        if typ == "LCD" and "National Coverage" in jur:
            issues.append({"policy_id": pid, "issue": "jurisdiction_type_mismatch", "jurisdiction": jur})
        if typ == "NCD" and ("Local Coverage" in jur or "MAC) LCD" in jur):
            issues.append({"policy_id": pid, "issue": "jurisdiction_type_mismatch", "jurisdiction": jur})
        if not ref.get("provenance_status") or not ref.get("checked_date"):
            issues.append({"policy_id": pid, "issue": "missing_provenance"})
        if doc.get("effective_date") and not ref.get("effective_date"):
            issues.append({"policy_id": pid, "issue": "effective_date_not_source_verified",
                           "effective_date": doc.get("effective_date")})
        if ref.get("effective_date"):
            # A source-verified claim needs its basis, cms.gov source URL
            # and checked date; a bare date is not verification.
            if (ref.get("effective_date_basis") != "source_verified_cms_official_page"
                    or not str(ref.get("effective_date_source_url") or "").startswith(
                        "https://www.cms.gov/")
                    or not ref.get("effective_date_checked_date")):
                issues.append({"policy_id": pid,
                               "issue": "effective_date_source_incomplete",
                               "effective_date": ref.get("effective_date")})
            if doc.get("effective_date") != ref.get("effective_date"):
                issues.append({"policy_id": pid,
                               "issue": "effective_date_mismatch_catalog_vs_cms_reference",
                               "catalog": doc.get("effective_date"),
                               "cms_reference": ref.get("effective_date")})
            if (ref.get("original_effective_date")
                    and ref["original_effective_date"] != ref["effective_date"]):
                issues.append({"policy_id": pid,
                               "issue": "original_effective_date_mismatch",
                               "effective_date": ref.get("effective_date"),
                               "original_effective_date": ref.get("original_effective_date")})
        if counts[official] > 1:
            issues.append({"policy_id": pid, "issue": "shared_source_document",
                           "official_id": official, "rule_sets": counts[official]})
        for c in doc.get("criteria", []):
            if not c.get("source_section") or not c.get("source_text_excerpt"):
                issues.append({"policy_id": pid, "issue": "criterion_missing_source",
                               "criterion_code": c.get("criterion_code")})
    return {"entries": len(ids), "unique_official_documents": len(set(ids.values())),
            "issues": issues}
