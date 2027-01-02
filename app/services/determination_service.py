"""Domain service for determination retrieval and clinician case scoping.

Extracted from app/api/routes.py. Authorization here uses immutable user
identifiers only (owner ``user_id`` / ``signer_user_id``); partial username
or email text matches never authorize a record.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Iterable, Optional

from sqlalchemy import or_

from app.db.models import AdjudicationLog
from app.schemas.contracts import FinalAdjudication


def clinician_case_scope_filter(current_user):
    """SQL filter: cases this clinician owns or signed, by immutable ID."""
    base = or_(
        AdjudicationLog.user_id == current_user.id,
        AdjudicationLog.signer_user_id == current_user.id,
    )
    if getattr(current_user, "is_demo_user", False):
        from sqlalchemy import and_
        return and_(base, AdjudicationLog.workspace_id == getattr(current_user, "_session_id", None))
    return base


def clinician_handled_case(log, current_user) -> bool:
    """True only when the clinician owns or signed the case (immutable IDs)."""
    if not log:
        return False
    if getattr(current_user, "is_demo_user", False):
        ws = getattr(log, "workspace_id", None)
        if ws and ws != getattr(current_user, "_session_id", None):
            return False
    return (log.user_id == current_user.id
        or getattr(log, "signer_user_id", None) == current_user.id)


def filter_deferral_items_for_clinician(items: Iterable, user_case_ids, user_id):
    return [
        item for item in items
        if item.case_id in user_case_ids
        or getattr(item, "assigned_to_user_id", None) == user_id
    ]


def reconstitute_adjudication_from_log(log) -> Optional[FinalAdjudication]:
    """Rebuild a stored adjudication, overlaying lifecycle fields from the log.

    Returns None when there is no stored adjudication or it is unreadable.
    """
    if not log or not log.full_adjudication_json:
        return None
    try:
        adj = FinalAdjudication.model_validate_json(log.full_adjudication_json)
    except Exception:
        return None
    adj.determination_stage = log.determination_stage or adj.determination_stage
    adj.is_releasable = log.is_releasable if log.is_releasable is not None else False
    adj.human_sign_off_status = log.human_sign_off_status or adj.human_sign_off_status
    adj.signed_off_by = log.signed_by or adj.signed_off_by
    adj.signed_off_at = log.signed_at.isoformat() if log.signed_at else adj.signed_off_at
    return adj


def build_fallback_determination(case_id: str, log, packet, simulated_status: str) -> FinalAdjudication:
    """Determination summary from packet + log when no stored adjudication exists.

    A simulated demo sign-off never infers FINAL/releasable.
    """
    simulated_signoff = bool(log) and (
        log.human_sign_off_status == simulated_status
        or "simulated demo" in (log.signed_by or "").lower()
    )
    if simulated_signoff:
        stage, releasable, signoff_status = ("PROVISIONAL", False, simulated_status)
    else:
        stage = log.determination_stage if log and log.determination_stage else (
            "FINAL" if (log and log.signed_by) or (packet and packet.determination_stage == "FINAL") else "PROVISIONAL"
        )
        releasable = log.is_releasable if log and log.is_releasable is not None else (stage == "FINAL")
        signoff_status = log.human_sign_off_status if log and log.human_sign_off_status else (
            "SIGNED_OFF" if releasable else "PENDING_CLINICAL_SIGN_OFF"
        )
    return FinalAdjudication(
        case_id=case_id,
        patient_id_masked=packet.patient_id_masked,
        policy_id=packet.policy_id,
        policy_title=packet.policy_title,
        adjudication_decision=packet.adjudication_decision,
        abstention_status=packet.abstention_status,
        raw_aggregate_confidence=packet.sufficiency_score,
        calibrated_aggregate_confidence=packet.calibrated_confidence,
        score_type=packet.score_type,
        sufficiency_score=packet.sufficiency_score,
        sufficiency_formula=packet.sufficiency_formula,
        determination_stage=stage,
        is_releasable=releasable,
        human_sign_off_status=signoff_status,
        signed_off_by=log.signed_by if log and log.signed_by else packet.signed_by,
        signed_off_at=log.signed_at.isoformat() if log and log.signed_at else packet.signed_at,
        audit_hash=packet.audit_hash,
        sanitized_ehr_text="",
        timestamp=datetime.now(UTC),
    )


def build_extract_text_response(primary_filename: str, files_count: int,
                                extracted_text: str, shortlist_res: dict,
                                auth_check: Any) -> dict:
    """Response for /extract-text; a policy is suggested only when preselected."""
    status = shortlist_res.get("status", "NO_GOVERNING_POLICY")
    suggested_policy = None
    policy_title = None
    if status == "PRESELECTED":
        suggested_policy = shortlist_res.get("preselected_policy_id")
        policy_title = shortlist_res.get("preselected_policy_title")
    return {
        "filename": primary_filename,
        "files_count": files_count,
        "character_count": len(extracted_text),
        "extracted_text": extracted_text,
        "suggested_policy_id": suggested_policy,
        "suggested_policy_title": policy_title,
        "suggestion_status": status,
        "candidates": shortlist_res.get("shortlist", []),
        "authenticity": auth_check,
    }


def build_trace_response(case_id: str, run_id: Optional[str], adj_dict: dict, traces) -> dict:
    return {
        "case_id": case_id,
        "run_id": run_id or adj_dict.get("run_id") or "RUN-LATEST",
        "traces": [t if isinstance(t, dict) else t.model_dump() for t in traces],
    }
