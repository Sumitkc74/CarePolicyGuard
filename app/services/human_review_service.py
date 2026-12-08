"""
Authenticated Web Human-Review Service (v132).

Reuses the exact CLI queue loaders, atomic savers, and safety guards from:
- scripts/review_concept_queue.py
- scripts/review_policy_queue.py
- scripts/agent_review_queue.py
- app/core/concept_map.py (ConceptReviewQueue + ConceptMap persistence)
- app/db/models.py (DeferralQueueRecord, AdjudicationRecord, CredentialingAuditLog)

Supports 7 review surfaces:
  concept, runtime_concepts, policy, agent_packets,
  deferred_cases, override_requests, audit_history
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.core.concept_map import ConceptReviewQueue, ReviewQueueStatus, get_concept_map
from app.db.models import AdjudicationLog, CredentialingAuditLog, DeferralQueueRecord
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
    if status:
        wanted = status.strip().upper()
        reviewed = str(row.get("status", "")).upper() != "PENDING_HUMAN_REVIEW" or bool(row.get("reviewer_decision"))
        if wanted == "REVIEWED" and not reviewed:
            return False
        if wanted == "PENDING_HUMAN_REVIEW" and reviewed:
            return False
        if wanted not in ("REVIEWED", "PENDING_HUMAN_REVIEW") and str(row.get("status", "")).upper() != wanted:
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
            str(row.get("case_id", "")),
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
    db: Session | None = None,
) -> dict[str, Any]:
    paths = get_review_paths(queue_dir_override)
    concept_items = rcq.load_queue(paths["concept"]) if paths["concept"].is_file() else []
    policy_items = rpq.load_queue(paths["policy"]) if paths["policy"].is_file() else []
    packets = _load_packets_data(paths["packets"])
    pkt_map = _packet_lookup(packets)
    runtime_items = ConceptReviewQueue.all_items()
    batch_audit = _load_audit_history(paths["audit"])

    deferred_recs: list[DeferralQueueRecord] = []
    override_recs: list[AdjudicationLog] = []
    db_audits: list[CredentialingAuditLog] = []
    if db is not None:
        deferred_recs = db.query(DeferralQueueRecord).order_by(DeferralQueueRecord.created_at.desc()).all()
        override_recs = (
            db.query(AdjudicationLog)
            .filter(
                (AdjudicationLog.decision == "DEFERRED_TO_HUMAN")
                | (AdjudicationLog.human_sign_off_status.in_(["OVERRIDDEN", "PENDING_OVERRIDE", "SIGNED_OFF"]))
            )
            .order_by(AdjudicationLog.created_at.desc())
            .all()
        )
        db_audits = db.query(CredentialingAuditLog).order_by(CredentialingAuditLog.created_at.desc()).limit(200).all()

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
    elif tab == "runtime_concepts":
        for rt in runtime_items:
            rows.append({
                "tab": "runtime_concepts",
                "item_id": rt.review_id,
                "case_id": rt.case_id,
                "policy_id": rt.policy_id,
                "criterion_code": rt.criterion_code,
                "term": f"{rt.criterion_term} -> {rt.proposed_span}",
                "title": rt.claimed_equivalence,
                "status": rt.status.value,
                "risk": "MEDIUM",
                "recommendation": "NEEDS_HUMAN_JUDGMENT",
                "flag": "NEEDS_HUMAN_JUDGMENT" if rt.status == ReviewQueueStatus.PENDING_HUMAN_REVIEW else "RESOLVED",
                "reviewed_by": rt.reviewed_by,
                "reviewer_decision": rt.reviewer_decision,
                "reviewed_at": rt.resolved_at.isoformat() if rt.resolved_at else None,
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
        underlying = {}
        for item in concept_items:
            underlying[("concept", str(item.get("policy_id") or ""), str(item.get("entry_id") or ""))] = item
        for item in policy_items:
            underlying[("policy", str(item.get("policy_id") or ""), str(item.get("criterion_code") or ""))] = item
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
                "status": str((underlying.get((str(pkt.get("queue") or ""), pid, iid)) or {}).get("status") or pkt.get("status") or "PENDING_HUMAN_REVIEW"),
                "risk": str(pkt.get("risk") or ""),
                "recommendation": str(pkt.get("recommendation") or ""),
                "flag": str(pkt.get("flag") or pkt.get("verbatim_check") or ""),
                "reviewed_by": (underlying.get((str(pkt.get("queue") or ""), pid, iid)) or {}).get("reviewed_by") or pkt.get("reviewed_by"),
                "reviewer_decision": (underlying.get((str(pkt.get("queue") or ""), pid, iid)) or {}).get("reviewer_decision") or pkt.get("reviewer_decision"),
                "reviewed_at": (underlying.get((str(pkt.get("queue") or ""), pid, iid)) or {}).get("reviewed_at") or pkt.get("reviewed_at"),
                "review_reason": ", ".join(k.replace("_", " ") for k, v in (pkt.get("checks") or {}).items() if isinstance(v, dict) and v.get("result") == "fail") or "All checks passed",
                "batch_eligible": not any(isinstance((pkt.get("checks") or {}).get(k), dict) and (pkt.get("checks") or {})[k].get("result") == "fail" for k in ("approval_gate", "verbatim")),
            })
    elif tab == "deferred_cases":
        for rec in deferred_recs:
            rows.append({
                "tab": "deferred_cases",
                "item_id": rec.case_id,
                "case_id": rec.case_id,
                "policy_id": rec.policy_id,
                "criterion_code": rec.policy_id,
                "term": rec.patient_id_masked,
                "title": rec.policy_title,
                "status": rec.current_state,
                "risk": "HIGH",
                "recommendation": rec.provisional_decision,
                "flag": "NEEDS_HUMAN_JUDGMENT",
                "reviewed_by": None,
                "reviewer_decision": None,
                "reviewed_at": rec.updated_at.isoformat() if rec.updated_at else None,
            })
    elif tab == "override_requests":
        for rec in override_recs:
            rows.append({
                "tab": "override_requests",
                "item_id": rec.case_id,
                "case_id": rec.case_id,
                "policy_id": rec.policy_id,
                "criterion_code": rec.policy_id,
                "term": rec.patient_id_masked,
                "title": f"{rec.decision} ({rec.human_sign_off_status})",
                "status": rec.human_sign_off_status,
                "risk": "HIGH",
                "recommendation": rec.decision,
                "flag": "OVERRIDE" if rec.human_sign_off_status == "OVERRIDDEN" else "SIGN_OFF",
                "reviewed_by": rec.signer_npi,
                "reviewer_decision": rec.human_sign_off_status,
                "reviewed_at": rec.created_at.isoformat() if rec.created_at else None,
            })
    elif tab == "audit_history":
        for a in db_audits:
            rows.append({
                "tab": "audit_history",
                "item_id": a.event_id,
                "policy_id": a.evidence_reference or "",
                "criterion_code": a.action,
                "term": a.actor_username,
                "title": a.notes or a.action,
                "status": a.new_state,
                "risk": "AUDIT",
                "recommendation": a.verification_method,
                "flag": a.actor_role,
                "reviewed_by": a.actor_username,
                "reviewer_decision": a.new_state,
                "reviewed_at": a.created_at.isoformat() if a.created_at else None,
            })
        for idx, ba in enumerate(batch_audit):
            rows.append({
                "tab": "audit_history",
                "item_id": f"BATCH-{idx+1:03d}",
                "policy_id": str(ba.get("queue") or ""),
                "criterion_code": "BATCH_APPROVE",
                "term": str(ba.get("reviewer") or ""),
                "title": str(ba.get("notes") or ""),
                "status": "ACCEPTED",
                "risk": "LOW",
                "recommendation": "BATCH_APPROVE",
                "flag": f"{len(ba.get('item_ids', []))} items",
                "reviewed_by": ba.get("reviewer"),
                "reviewer_decision": "ACCEPT",
                "reviewed_at": ba.get("timestamp"),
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
            "runtime_concepts": len(runtime_items),
            "policy": len(policy_items),
            "agent_packets": len(packets),
            "deferred_cases": len(deferred_recs),
            "override_requests": len(override_recs),
            "audit_history": len(db_audits) + len(batch_audit),
        },
        "total_filtered": len(filtered),
        "items": filtered,
    }


def get_review_detail(
    tab: str,
    item_id: str,
    policy_id: str | None = None,
    queue_dir_override: Path | str | None = None,
    db: Session | None = None,
) -> dict[str, Any] | None:
    paths = get_review_paths(queue_dir_override)
    packets = _load_packets_data(paths["packets"])
    pkt_map = _packet_lookup(packets)
    audit_history = _load_audit_history(paths["audit"])

    pid_key = (policy_id or "").strip()
    if tab == "concept":
        items = rcq.load_queue(paths["concept"]) if paths["concept"].is_file() else []
        match = next(
            (i for i in items if i.get("entry_id") == item_id and (not pid_key or i.get("policy_id") == pid_key)),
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

    if tab == "runtime_concepts":
        rt = next((i for i in ConceptReviewQueue.all_items() if i.review_id == item_id), None)
        if not rt:
            return None
        return {
            "tab": "runtime_concepts",
            "item_id": rt.review_id,
            "case_id": rt.case_id,
            "policy_id": rt.policy_id,
            "raw_item": rt.model_dump(mode="json"),
            "packet": {"case_id": rt.case_id, "criterion_code": rt.criterion_code},
            "grounding_excerpt": rt.proposed_span + (f" | Context: {rt.ehr_snippet}" if rt.ehr_snippet else ""),
            "encoded_rule": f"{rt.criterion_term} == {rt.claimed_equivalence}",
            "umls_evidence": {"evidence": rt.evidence},
            "recommendation": "NEEDS_HUMAN_JUDGMENT",
            "risk": "MEDIUM",
            "risk_reasons": ["Runtime unmapped synonymy proposal"],
            "audit_history": [],
            "re_evaluate_available": rt.status == ReviewQueueStatus.ACCEPTED,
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

    if tab in ("deferred_cases", "override_requests") and db is not None:
        dq = db.query(DeferralQueueRecord).filter(DeferralQueueRecord.case_id == item_id).first()
        adj = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == item_id).first()
        if not dq and not adj:
            return None
        raw = {
            "case_id": item_id,
            "policy_id": (dq.policy_id if dq else adj.policy_id),
            "status": (dq.current_state if dq else adj.human_sign_off_status),
            "adjudication_decision": adj.decision if adj else (dq.provisional_decision if dq else ""),
            "abstention_reason": adj.abstention_reason if adj else "",
        }
        return {
            "tab": tab,
            "item_id": item_id,
            "case_id": item_id,
            "policy_id": raw["policy_id"],
            "raw_item": raw,
            "packet": raw,
            "grounding_excerpt": (adj.full_ehr_text or adj.sanitized_ehr_preview or "")[:400] if adj else "",
            "encoded_rule": adj.abstention_reason if adj else "",
            "umls_evidence": {},
            "recommendation": raw["adjudication_decision"],
            "risk": "HIGH",
            "risk_reasons": [raw["abstention_reason"]] if raw["abstention_reason"] else [],
            "audit_history": [],
        }

    if tab == "audit_history" and db is not None:
        log = db.query(CredentialingAuditLog).filter(CredentialingAuditLog.event_id == item_id).first()
        if not log:
            return None
        return {
            "tab": "audit_history",
            "item_id": log.event_id,
            "policy_id": log.evidence_reference or "",
            "raw_item": {
                "event_id": log.event_id,
                "actor": log.actor_username,
                "role": log.actor_role,
                "action": log.action,
                "status": log.new_state,
                "notes": log.notes,
            },
            "packet": {},
            "grounding_excerpt": log.notes or "",
            "encoded_rule": log.verification_method,
            "umls_evidence": {},
            "recommendation": log.action,
            "risk": "AUDIT",
            "risk_reasons": [],
            "audit_history": [],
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
    db: Session | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """
    Records a human review decision by delegating to the CLI/service queue guards.
    Requires non-empty notes; overwrite requires explicit confirm_overwrite + rationale.
    """
    if not notes or not notes.strip():
        return False, "Reviewer notes are required.", {}
    if rpq.is_agent_reviewer(reviewer_username):
        return False, f"Agent self-approval is strictly prohibited for '{reviewer_username}'.", {}
    if confirm_overwrite and not overwrite_rationale.strip():
        return False, "Overwrite rationale is required when overwriting an existing decision.", {}

    effective_notes = notes.strip()
    if confirm_overwrite and overwrite_rationale.strip():
        effective_notes = f"{effective_notes} [Overwrite rationale: {overwrite_rationale.strip()}]"

    paths = get_review_paths(queue_dir_override)
    dec_up = decision.strip().upper()

    if tab == "concept":
        ok, msg = rcq.record_review(
            entry_id=item_id,
            decision=decision,
            reviewer=reviewer_username,
            notes=effective_notes,
            overwrite=confirm_overwrite,
            queue_path=paths["concept"],
            exit_on_error=False,
        )
        if ok and dec_up in ("ACCEPT", "ACCEPTED", "APPROVE"):
            items = rcq.load_queue(paths["concept"])
            match = next((i for i in items if i.get("entry_id") == item_id), None)
            if match:
                get_concept_map().persist_accepted_term(
                    criterion_term=str(match.get("canonical_name") or ""),
                    proposed_span=str(match.get("proposed_term") or ""),
                    policy_id=str(match.get("policy_id") or ""),
                    source_reason=effective_notes,
                    reviewed_by=reviewer_username,
                )
        return ok, msg, {}

    if tab == "runtime_concepts":
        items = ConceptReviewQueue.all_items()
        rt = next((i for i in items if i.review_id == item_id), None)
        if not rt:
            return False, f"Runtime proposal '{item_id}' not found.", {}
        already = rt.status in (ReviewQueueStatus.ACCEPTED, ReviewQueueStatus.REJECTED)
        if already and not confirm_overwrite:
            return False, f"Runtime proposal '{item_id}' already has status '{rt.status.value}'. Overwrite confirmation required.", {}
        target_dec = "ACCEPTED" if dec_up in ("ACCEPT", "ACCEPTED", "APPROVE") else "REJECTED"
        resolved = ConceptReviewQueue.resolve_item(
            review_id=item_id,
            decision=target_dec,
            reviewer_notes=effective_notes,
            reviewer_username=reviewer_username,
        )
        extra = {
            "case_id": resolved.case_id if resolved else rt.case_id,
            "re_evaluate_available": target_dec == "ACCEPTED",
        }
        return True, f"Recorded {target_dec} for runtime proposal {item_id}.", extra

    if tab == "policy":
        ok, msg = rpq.record_review(
            criterion_code=item_id,
            decision=decision,
            reviewer=reviewer_username,
            notes=effective_notes,
            overwrite=confirm_overwrite,
            queue_path=paths["policy"],
            exit_on_error=False,
            policy_id=policy_id,
        )
        return ok, msg, {}

    if tab in ("deferred_cases", "override_requests") and db is not None:
        dq = db.query(DeferralQueueRecord).filter(DeferralQueueRecord.case_id == item_id).first()
        adj = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == item_id).first()
        if not dq and not adj:
            return False, f"Case '{item_id}' not found.", {}
        new_state = "SIGNED_OFF" if dec_up in ("ACCEPT", "ACCEPTED", "APPROVE") else "REJECTED"
        if dq:
            if dq.current_state in ("SIGNED_OFF", "REJECTED") and not confirm_overwrite:
                return False, f"Case '{item_id}' already has state '{dq.current_state}'. Overwrite confirmation required.", {}
            dq.current_state = new_state
        if adj:
            adj.human_sign_off_status = "OVERRIDDEN" if new_state == "SIGNED_OFF" else "PENDING_CLINICAL_SIGN_OFF"
        db.commit()
        return True, f"Recorded {new_state} for case {item_id}.", {"case_id": item_id, "re_evaluate_available": new_state == "SIGNED_OFF"}

    return False, f"Decisions must target a reviewable queue (got '{tab}').", {}


def re_evaluate_case_after_review(case_id: str, db: Session) -> dict[str, Any]:
    """
    Re-evaluates a deferred case after a linked runtime concept proposal is accepted,
    reloading persisted ConceptMap terms so library lookup resolves without UMLS/judge/human repeat.
    """
    from app.agents.pipeline import MultiAgentVerificationPipeline

    adj = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
    if not adj:
        raise ValueError(f"AdjudicationLog not found for case_id={case_id}")
    get_concept_map(reload=True)
    pipeline = MultiAgentVerificationPipeline(db=db)
    res = pipeline.adjudicate_sync(
        ehr_narrative=adj.full_ehr_text or adj.sanitized_ehr_preview,
        policy_id=adj.policy_id,
        patient_id=adj.patient_id_masked,
        execution_mode="agentic",
        save_record=True,
    )
    return {
        "original_case_id": case_id,
        "new_case_id": res.case_id,
        "policy_id": res.policy_id,
        "adjudication_decision": res.adjudication_decision.value,
        "calibrated_confidence": getattr(
            res, "calibrated_aggregate_confidence", getattr(res, "raw_aggregate_confidence", None)
        ),
    }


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
    if queue not in ("concept", "policy") or not ids or len(ids) != len(set(ids)) or not notes.strip():
        raise arq.BatchRefused("Select items from one queue and write why you are approving them")
    if rpq.is_agent_reviewer(reviewer_username):
        raise arq.BatchRefused("Agent self-approval is prohibited")
    paths = get_review_paths(queue_dir_override)
    packets = {(x.get("queue"), x.get("item_id")): x for x in _load_packets_data(paths["packets"])}
    rows = rcq.load_queue(paths["concept"]) if queue == "concept" else rpq.load_queue(paths["policy"])
    by_id = {}
    for row in rows:
        key = row.get("entry_id") if queue == "concept" else row.get("criterion_code")
        by_id.setdefault(key, []).append(row)
    targets = []
    skipped = []
    for item_id in ids:
        pkt = packets.get((queue, item_id))
        matches = by_id.get(item_id) or []
        if pkt is None or len(matches) != 1:
            raise arq.BatchRefused(f"Item {item_id} is missing or ambiguous")
        row = matches[0]
        checks = pkt.get("checks") or {}
        blocked = any(isinstance(checks.get(k), dict) and checks[k].get("result") == "fail" for k in ("approval_gate", "verbatim"))
        if blocked or str(row.get("verification_flag") or "").upper() in ("FAIL", "NO_DOCUMENT"):
            raise arq.BatchRefused(f"Item {item_id} is blocked: source check failed or document missing")
        if row.get("status") != "PENDING_HUMAN_REVIEW" or row.get("reviewer_decision"):
            skipped.append(item_id)
            continue
        targets.append((item_id, row.get("policy_id")))
    if not targets:
        raise arq.BatchRefused("Selected items already have decisions; list refreshed")
    if dry_run:
        return {"event": "batch_approve", "queue": queue, "dry_run": True, "validated": len(targets), "applied": 0, "refused": 0, "skipped": skipped}
    for item_id, policy_id in targets:
        ok, msg, _ = record_human_decision(tab=queue, item_id=item_id, policy_id=policy_id, decision="ACCEPT", reviewer_username=reviewer_username, notes=notes, queue_dir_override=queue_dir_override)
        if not ok:
            raise arq.BatchRefused(msg)
    return {"event": "batch_approve", "queue": queue, "dry_run": False, "validated": len(targets), "applied": len(targets), "refused": 0, "skipped": skipped}
