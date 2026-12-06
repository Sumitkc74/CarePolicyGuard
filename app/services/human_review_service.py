"""
Authenticated Web Human-Review Service (v131).

Reuses the exact CLI queue loaders, atomic savers, and safety guards from:
- scripts/review_concept_queue.py
- scripts/review_policy_queue.py
- scripts/agent_review_queue.py

Never duplicates decision logic in frontend code.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from scripts import agent_review_queue as arq
from scripts import review_concept_queue as rcq
from scripts import review_policy_queue as rpq

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def get_review_paths(queue_dir_override: Path | str | None = None) -> dict[str, Path]:
    """
    Resolves queue artifact paths. Uses CAREPOLICYGUARD_REVIEW_QUEUE_DIR when set
    (for isolated scratch verification) or defaults to repository app/data paths.
    """
    env_dir = os.environ.get("CAREPOLICYGUARD_REVIEW_QUEUE_DIR", "").strip()
    base = Path(queue_dir_override) if queue_dir_override else (Path(env_dir) if env_dir else None)
    if base is not None:
        return {
            "root": base,
            "concept": base / "concept_map" / "draft_concept_entries.json",
            "policy": base / "policy_verification_records.json",
            "packets": base / "agent_review_v115.json",
            "audit": base / arq.AUDIT,
        }
    return {
        "root": arq.ROOT,
        "concept": rcq.QUEUE_FILE,
        "policy": rpq.QUEUE_FILE,
        "packets": arq.ROOT / arq.FILENAME,
        "audit": arq.ROOT / arq.AUDIT,
    }


def _load_packets_data(packets_path: Path) -> list[dict[str, Any]]:
    if not packets_path.is_file():
        return []
    raw = json.loads(packets_path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        return list(raw.get("packets", []))
    if isinstance(raw, list):
        return raw
    return []


def _packet_lookup(packets: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    lookup: dict[tuple[str, str], dict[str, Any]] = {}
    for pkt in packets:
        pid = str(pkt.get("policy_id") or "")
        iid = str(pkt.get("item_id") or pkt.get("criterion_code") or pkt.get("entry_id") or "")
        if iid:
            lookup[(pid, iid)] = pkt
            lookup.setdefault(("", iid), pkt)
    return lookup


def _load_audit_history(audit_path: Path) -> list[dict[str, Any]]:
    if not audit_path.is_file():
        return []
    try:
        data = json.loads(audit_path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def _extract_flag(item: dict[str, Any], pkt: dict[str, Any] | None) -> str:
    if pkt and pkt.get("flag"):
        return str(pkt["flag"])
    if item.get("verification_flag"):
        return str(item["verification_flag"])
    if item.get("verbatim_check"):
        return str(item["verbatim_check"])
    return ""


def _matches_filters(
    row: dict[str, Any],
    status: str | None = None,
    risk: str | None = None,
    recommendation: str | None = None,
    policy_id: str | None = None,
    flag: str | None = None,
    search: str | None = None,
) -> bool:
    if status and str(row.get("status", "")).upper() != status.strip().upper():
        return False
    if risk and str(row.get("risk", "")).upper() != risk.strip().upper():
        return False
    if recommendation and str(row.get("recommendation", "")).upper() != recommendation.strip().upper():
        return False
    if policy_id and str(row.get("policy_id", "")).upper() != policy_id.strip().upper():
        return False
    if flag and flag.strip().upper() not in str(row.get("flag", "")).upper():
        return False
    if search:
        q = search.strip().lower()
        haystack = " ".join([
            str(row.get("item_id", "")),
            str(row.get("policy_id", "")),
            str(row.get("criterion_code", "")),
            str(row.get("term", "")),
            str(row.get("title", "")),
        ]).lower()
        if q not in haystack:
            return False
    return True


def list_review_items(
    tab: str = "concept",
    status: str | None = None,
    risk: str | None = None,
    recommendation: str | None = None,
    policy_id: str | None = None,
    flag: str | None = None,
    search: str | None = None,
    queue_dir_override: Path | str | None = None,
) -> dict[str, Any]:
    paths = get_review_paths(queue_dir_override)
    concept_items = rcq.load_queue(paths["concept"]) if paths["concept"].is_file() else []
    policy_items = rpq.load_queue(paths["policy"]) if paths["policy"].is_file() else []
    packets = _load_packets_data(paths["packets"])
    pkt_map = _packet_lookup(packets)

    rows: list[dict[str, Any]] = []
    if tab == "concept":
        for item in concept_items:
            iid = str(item.get("entry_id") or "")
            pid = str(item.get("policy_id") or "")
            pkt = pkt_map.get((pid, iid)) or pkt_map.get(("", iid))
            rows.append({
                "tab": "concept",
                "item_id": iid,
                "policy_id": pid,
                "criterion_code": str(item.get("criterion_code") or ""),
                "term": str(item.get("proposed_term") or item.get("canonical_name") or ""),
                "title": str(item.get("canonical_name") or ""),
                "status": str(item.get("status") or "PENDING_HUMAN_REVIEW"),
                "risk": str((pkt or {}).get("risk") or item.get("review_priority") or ""),
                "recommendation": str((pkt or {}).get("recommendation") or ""),
                "flag": _extract_flag(item, pkt),
                "reviewed_by": item.get("reviewed_by"),
                "reviewer_decision": item.get("reviewer_decision"),
                "reviewed_at": item.get("reviewed_at"),
            })
    elif tab == "policy":
        for item in policy_items:
            iid = str(item.get("criterion_code") or "")
            pid = str(item.get("policy_id") or "")
            pkt = pkt_map.get((pid, iid)) or pkt_map.get(("", iid))
            rows.append({
                "tab": "policy",
                "item_id": iid,
                "policy_id": pid,
                "criterion_code": iid,
                "term": str(item.get("name") or ""),
                "title": str(item.get("policy_title") or item.get("name") or ""),
                "status": str(item.get("status") or "PENDING_HUMAN_REVIEW"),
                "risk": str((pkt or {}).get("risk") or ""),
                "recommendation": str((pkt or {}).get("recommendation") or ""),
                "flag": _extract_flag(item, pkt),
                "reviewed_by": item.get("reviewed_by"),
                "reviewer_decision": item.get("reviewer_decision"),
                "reviewed_at": item.get("reviewed_at"),
            })
    elif tab == "agent_packets":
        for pkt in packets:
            iid = str(pkt.get("item_id") or pkt.get("criterion_code") or pkt.get("entry_id") or "")
            pid = str(pkt.get("policy_id") or "")
            rows.append({
                "tab": "agent_packets",
                "queue": str(pkt.get("queue") or ""),
                "item_id": iid,
                "policy_id": pid,
                "criterion_code": str(pkt.get("criterion_code") or iid),
                "term": str(pkt.get("proposed_term") or pkt.get("name") or ""),
                "title": str(pkt.get("title") or pkt.get("policy_title") or iid),
                "status": str(pkt.get("status") or "PENDING_HUMAN_REVIEW"),
                "risk": str(pkt.get("risk") or ""),
                "recommendation": str(pkt.get("recommendation") or ""),
                "flag": str(pkt.get("flag") or pkt.get("verbatim_check") or ""),
                "reviewed_by": pkt.get("reviewed_by"),
                "reviewer_decision": pkt.get("reviewer_decision"),
                "reviewed_at": pkt.get("reviewed_at"),
            })
    else:
        raise ValueError(f"Unsupported review tab: {tab}")

    filtered = [
        r for r in rows
        if _matches_filters(
            r,
            status=status,
            risk=risk,
            recommendation=recommendation,
            policy_id=policy_id,
            flag=flag,
            search=search,
        )
    ]
    return {
        "tab": tab,
        "counts": {
            "concept": len(concept_items),
            "policy": len(policy_items),
            "agent_packets": len(packets),
        },
        "total_filtered": len(filtered),
        "items": filtered,
    }


def get_review_detail(
    tab: str,
    item_id: str,
    policy_id: str | None = None,
    queue_dir_override: Path | str | None = None,
) -> dict[str, Any] | None:
    paths = get_review_paths(queue_dir_override)
    packets = _load_packets_data(paths["packets"])
    pkt_map = _packet_lookup(packets)
    audit_history = _load_audit_history(paths["audit"])

    pid_key = (policy_id or "").strip()
    if tab == "concept":
        items = rcq.load_queue(paths["concept"]) if paths["concept"].is_file() else []
        match = next(
            (
                i for i in items
                if i.get("entry_id") == item_id and (not pid_key or i.get("policy_id") == pid_key)
            ),
            None,
        )
        if not match:
            return None
        pid = str(match.get("policy_id") or "")
        pkt = pkt_map.get((pid, item_id)) or pkt_map.get(("", item_id)) or {}
        return {
            "tab": "concept",
            "item_id": item_id,
            "policy_id": pid,
            "raw_item": match,
            "packet": pkt,
            "grounding_excerpt": match.get("source_quote") or pkt.get("source_excerpt") or "",
            "encoded_rule": match.get("source_reason") or "",
            "umls_evidence": match.get("umls_evidence") or pkt.get("umls_evidence") or {},
            "recommendation": pkt.get("recommendation"),
            "risk": pkt.get("risk"),
            "risk_reasons": pkt.get("risk_reasons") or [],
            "audit_history": [a for a in audit_history if item_id in a.get("item_ids", [])],
        }

    if tab == "policy":
        items = rpq.load_queue(paths["policy"]) if paths["policy"].is_file() else []
        match, err = rpq._resolve_criterion_match(items, item_id, policy_id=policy_id)
        if err or not match:
            return {"error": err or "Criterion not found"} if err else None
        pid = str(match.get("policy_id") or "")
        ccode = str(match.get("criterion_code") or item_id)
        pkt = pkt_map.get((pid, ccode)) or pkt_map.get(("", ccode)) or {}
        return {
            "tab": "policy",
            "item_id": ccode,
            "policy_id": pid,
            "raw_item": match,
            "packet": pkt,
            "grounding_excerpt": match.get("source_quote") or match.get("verbatim_quote") or pkt.get("source_excerpt") or "",
            "encoded_rule": match.get("description") or match.get("rule") or "",
            "umls_evidence": pkt.get("umls_evidence") or {},
            "recommendation": pkt.get("recommendation"),
            "risk": pkt.get("risk"),
            "risk_reasons": pkt.get("risk_reasons") or [],
            "audit_history": [a for a in audit_history if ccode in a.get("item_ids", [])],
        }

    if tab == "agent_packets":
        pkt = pkt_map.get((pid_key, item_id)) or pkt_map.get(("", item_id))
        if not pkt:
            return None
        return {
            "tab": "agent_packets",
            "item_id": item_id,
            "policy_id": str(pkt.get("policy_id") or ""),
            "raw_item": pkt,
            "packet": pkt,
            "grounding_excerpt": pkt.get("source_excerpt") or pkt.get("source_quote") or "",
            "encoded_rule": pkt.get("encoded_rule") or pkt.get("description") or "",
            "umls_evidence": pkt.get("umls_evidence") or {},
            "recommendation": pkt.get("recommendation"),
            "risk": pkt.get("risk"),
            "risk_reasons": pkt.get("risk_reasons") or [],
            "audit_history": [a for a in audit_history if item_id in a.get("item_ids", [])],
        }

    raise ValueError(f"Unsupported review tab: {tab}")


def record_human_decision(
    tab: str,
    item_id: str,
    decision: str,
    reviewer_username: str,
    notes: str,
    policy_id: str | None = None,
    confirm_overwrite: bool = False,
    overwrite_rationale: str = "",
    queue_dir_override: Path | str | None = None,
) -> tuple[bool, str]:
    """
    Records a human review decision by delegating to the CLI queue guard modules.
    Requires non-empty notes; overwrite requires explicit confirm_overwrite + rationale.
    """
    if not notes or not notes.strip():
        return False, "Reviewer notes are required."
    if confirm_overwrite and not overwrite_rationale.strip():
        return False, "Overwrite rationale is required when overwriting an existing decision."

    effective_notes = notes.strip()
    if confirm_overwrite and overwrite_rationale.strip():
        effective_notes = f"{effective_notes} [Overwrite rationale: {overwrite_rationale.strip()}]"

    paths = get_review_paths(queue_dir_override)
    if tab == "concept":
        return rcq.record_review(
            entry_id=item_id,
            decision=decision,
            reviewer=reviewer_username,
            notes=effective_notes,
            overwrite=confirm_overwrite,
            queue_path=paths["concept"],
            exit_on_error=False,
        )
    if tab == "policy":
        return rpq.record_review(
            criterion_code=item_id,
            decision=decision,
            reviewer=reviewer_username,
            notes=effective_notes,
            overwrite=confirm_overwrite,
            queue_path=paths["policy"],
            exit_on_error=False,
            policy_id=policy_id,
        )
    return False, f"Decisions must target 'concept' or 'policy' queue (got '{tab}')."


def batch_approve_low_risk(
    queue: str,
    ids: list[str],
    reviewer_username: str,
    notes: str,
    dry_run: bool = True,
    queue_dir_override: Path | str | None = None,
) -> dict[str, Any]:
    """
    Delegates LOW ACCEPT_CANDIDATE batch dry-run / atomic apply to scripts/agent_review_queue.py.
    """
    paths = get_review_paths(queue_dir_override)
    packets = _load_packets_data(paths["packets"])
    return arq.batch_approve(
        root=paths["root"],
        packets=packets,
        queue=queue,
        ids=ids,
        reviewer=reviewer_username,
        notes=notes,
        apply=not dry_run,
    )
