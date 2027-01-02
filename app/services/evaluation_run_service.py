"""Domain service: evaluation-run / human-assessment presentation builders.

Moved from app.api.route_helpers (Dec 31 review modularization);
route_helpers re-exports these names so existing imports keep working.
"""
from __future__ import annotations

import hashlib
import json

from app.core.legacy_provenance import policy_version_provenance
from app.schemas.contracts import EvaluationRunOut, HumanAssessmentOut


def _recorded_policy_version(policy_id: str | None) -> str | None:
    """Policy version recorded on the policy definition, or None.

    Read the raw registry metadata and never substitute a fabricated
    fallback when no version was recorded.
    """
    if not policy_id:
        return None
    from app.core.policy_metadata import PolicyMetadataRegistry
    return PolicyMetadataRegistry.get(policy_id).version



def build_evaluation_run_out(run, human_assessments) -> EvaluationRunOut:
    """EvaluationRunOut with legacy-default provenance label (no rewrite)."""
    return EvaluationRunOut(
        run_id=run.run_id,
        case_id=run.case_id,
        run_number=run.run_number,
        policy_id=run.policy_id,
        policy_version=run.policy_version,
        policy_version_provenance=policy_version_provenance(
            run.policy_version, _recorded_policy_version(run.policy_id)
        ),
        engine_version=run.engine_version,
        note_version=run.note_version,
        decision=run.decision,
        determination_stage=run.determination_stage,
        is_releasable=run.is_releasable,
        audit_hash=run.audit_hash,
        created_at=run.created_at.isoformat() if hasattr(run.created_at, "isoformat") else str(run.created_at),
        human_assessments=human_assessments,
    )



def _parse_criterion_assessments(raw) -> dict:
    """Stored criterion assessments as a code-keyed dict (list or dict JSON)."""
    parsed = json.loads(raw or "{}")
    if isinstance(parsed, list):
        parsed = {c.get("criterion_code", f"CRIT-{i}"): c for i, c in enumerate(parsed)}
    return parsed


def build_human_assessment_out(assessment) -> HumanAssessmentOut:
    """HumanAssessmentOut from a stored assessment record (no rewrite)."""
    return HumanAssessmentOut(
        assessment_id=assessment.assessment_id,
        case_id=assessment.case_id,
        run_id=assessment.run_id,
        reviewer_username=assessment.reviewer_username,
        reviewer_name=assessment.reviewer_name,
        reviewer_role=assessment.reviewer_role,
        overall_agreement=assessment.overall_agreement,
        criterion_assessments=_parse_criterion_assessments(
            assessment.criterion_assessments_json
        ),
        clinical_rationale=assessment.clinical_rationale,
        created_at=assessment.created_at.isoformat() if hasattr(assessment.created_at, "isoformat") else str(assessment.created_at),
    )


def build_legacy_evaluation_run_out(log, case_id: str) -> EvaluationRunOut:
    """Reconstructed view of a legacy record with no stored EvaluationRun.

    Clearly labelled reconstructed; unverifiable historical metadata
    (policy version, engine/model) is left unavailable, never filled
    from the current catalog or a hardcoded model.
    """
    n_hash = hashlib.sha256(
        (log.full_ehr_text or log.sanitized_ehr_preview or "").encode("utf-8")
    ).hexdigest()
    return EvaluationRunOut(
        run_id=f"LEGACY-RECONSTRUCTED-{case_id[:8]}",
        case_id=case_id,
        run_number=0,
        policy_id=log.policy_id,
        policy_version=None,
        policy_version_provenance="not_recorded",
        engine_version=None,
        is_reconstructed=True,
        record_source="reconstructed_from_legacy_record",
        note_version=n_hash,
        decision=log.decision,
        determination_stage=log.determination_stage or "PROVISIONAL",
        is_releasable=bool(log.is_releasable),
        audit_hash=log.audit_hash or "",
        created_at=log.created_at.isoformat() if hasattr(log.created_at, "isoformat") else str(log.created_at),
        human_assessments=[],
    )


_REDACT_KEYS = {"sanitized_ehr_text","full_ehr_text","clinical_summary",
 "extracted_evidence_quote","clinical_rationale","evidence_quote","quote",
 "patient_name","patient_id","required_clinician_action_notes","clinician_action_notes"}

def redact_historical(obj, role):
    """Admin/unauthenticated: no clinical narrative. Auditor: no direct
    patient identifiers/full note. Clinician owner: unchanged."""
    if role == "Clinician":
        return obj
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if role in ("Admin", None) and k in _REDACT_KEYS:
                out[k] = "[REDACTED - minimum necessary]" if isinstance(v, str) else None
            elif role == "Auditor" and k in ("patient_name","patient_id","full_ehr_text","sanitized_ehr_text"):
                out[k] = "[REDACTED - minimum necessary]" if isinstance(v, str) else None
            else:
                out[k] = redact_historical(v, role)
        return out
    if isinstance(obj, list):
        return [redact_historical(v, role) for v in obj]
    return obj

def build_evaluation_run_detail(run_rec, current_user=None) -> dict:
    """Single-run detail dict; unreadable stored JSON reads as None."""
    def _loads(raw):
        if not raw:
            return None
        try:
            return json.loads(raw)
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            return None

    return {
        "run_id": run_rec.run_id,
        "case_id": run_rec.case_id,
        "run_number": run_rec.run_number,
        "policy_id": run_rec.policy_id,
        "policy_version": run_rec.policy_version,
        "policy_version_provenance": policy_version_provenance(
            run_rec.policy_version, _recorded_policy_version(run_rec.policy_id)
        ),
        "engine_version": run_rec.engine_version,
        "note_version": run_rec.note_version,
        "decision": run_rec.decision,
        "determination_stage": run_rec.determination_stage,
        "is_releasable": run_rec.is_releasable,
        "human_sign_off_status": run_rec.human_sign_off_status,
        "audit_hash": run_rec.audit_hash,
        "sanitized_ehr_preview": run_rec.sanitized_ehr_preview if getattr(current_user,"role",None) in ("Clinician","Auditor") else "[REDACTED - minimum necessary]",
        "adjudication": redact_historical(_loads(run_rec.full_adjudication_json), getattr(current_user,"role",None)),
        "packet": redact_historical(_loads(run_rec.full_packet_json), getattr(current_user,"role",None)),
        "policy_snapshot": _loads(getattr(run_rec, "policy_snapshot_json", None)),
        "created_at": run_rec.created_at.isoformat() if run_rec.created_at else None,
    }


def policy_snapshot_json(policy_id):
    """Catalog metadata snapshot recorded at evaluation time (JSON or None)."""
    try:
        from dataclasses import asdict
        from app.core.policy_metadata import PolicyMetadataRegistry
        meta = asdict(PolicyMetadataRegistry.get(policy_id))
    except Exception:
        meta = None
    return json.dumps(meta, sort_keys=True, default=str) if meta else None
