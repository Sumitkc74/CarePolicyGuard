"""
Legal, Consent, Profile Correction, and Determination Amendment Endpoints (v92 Task 2A).
Non-adjudication routes supporting privacy/terms/cookie compliance and user data correction.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_optional_current_user
from app.db.models import AdjudicationLog, ConsentRecord, User, UserProfileAuditLog
from app.db.session import get_db

legal_router = APIRouter()


class ConsentCreateRequest(BaseModel):
    consent_type: str = Field(..., description="registration, terms_modal, or case_submission")
    terms_version: str = Field(default="2026-11-26")
    case_id: str | None = Field(default=None)


class ProfileUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, max_length=150)
    npi_number: str | None = Field(default=None, max_length=20)
    specialty: str | None = Field(default=None, max_length=100)
    organization: str | None = Field(default=None, max_length=150)


class AmendmentRequest(BaseModel):
    amendment_reason: str = Field(..., min_length=10, description="Clinical justification for superseding determination")
    amended_decision: str = Field(..., description="APPROVED, DENIED, or DEFERRED_TO_HUMAN")


@legal_router.post("/legal/consent", status_code=status.HTTP_201_CREATED)
def record_consent(
    body: ConsentCreateRequest,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User | None, Depends(get_optional_current_user)],
):
    allowed = {"registration", "terms_modal", "case_submission"}
    if body.consent_type not in allowed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"consent_type must be one of {sorted(allowed)}",
        )
    rec = ConsentRecord(
        user_id=current_user.id if current_user else None,
        username=current_user.username if current_user else None,
        consent_type=body.consent_type,
        terms_version=body.terms_version,
        case_id=body.case_id,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return {
        "id": rec.id,
        "consent_type": rec.consent_type,
        "terms_version": rec.terms_version,
        "user_id": rec.user_id,
        "case_id": rec.case_id,
        "consented_at": rec.consented_at.isoformat(),
    }


@legal_router.patch("/auth/profile")
def update_own_profile(
    body: ProfileUpdateRequest,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """Allows an authenticated user to correct their own profile fields, recorded in UserProfileAuditLog."""
    changes: dict[str, dict[str, str | None]] = {}
    for field_name in ("full_name", "npi_number", "specialty", "organization"):
        new_val = getattr(body, field_name)
        if new_val is not None:
            old_val = getattr(current_user, field_name)
            if old_val != new_val:
                changes[field_name] = {"before": old_val, "after": new_val}
                setattr(current_user, field_name, new_val)

    if changes:
        audit = UserProfileAuditLog(
            user_id=current_user.id,
            changed_fields_json=json.dumps(changes),
        )
        db.add(audit)
        db.commit()
        db.refresh(current_user)

    return {
        "status": "updated",
        "changes": changes,
        "profile": {
            "full_name": current_user.full_name,
            "npi_number": current_user.npi_number,
            "specialty": current_user.specialty,
            "organization": current_user.organization,
        },
    }


@legal_router.post("/adjudications/{case_id}/amend", status_code=status.HTTP_201_CREATED)
def amend_signed_determination(
    case_id: str,
    body: AmendmentRequest,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """
    Creates a superseding determination record for a signed-off FINAL adjudication,
    preserving the original AdjudicationLog intact in the audit ledger.
    """
    orig = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
    if not orig:
        raise HTTPException(status_code=404, detail=f"Case '{case_id}' not found.")
    if orig.determination_stage != "FINAL":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only signed-off FINAL determinations can be amended via superseding record.",
        )

    new_case_id = f"{case_id}-AMEND-{uuid.uuid4().hex[:6].upper()}"
    superseding = AdjudicationLog(
        case_id=new_case_id,
        user_id=current_user.id,
        patient_id_masked=orig.patient_id_masked,
        policy_id=orig.policy_id,
        adjudication_decision=body.amended_decision,
        abstention_status=False,
        raw_aggregate_confidence=orig.raw_aggregate_confidence,
        calibrated_aggregate_confidence=orig.calibrated_aggregate_confidence,
        abstention_reason=f"Superseding amendment of {case_id}: {body.amendment_reason}",
        audit_hash=f"AMEND-{uuid.uuid4().hex[:16]}",
        execution_time_ms=0.0,
        sanitized_ehr_text=orig.sanitized_ehr_text,
        determination_stage="FINAL",
        is_releasable=orig.is_releasable,
        human_sign_off_status="SIGNED_OFF",
        signer_npi=current_user.npi_number,
        signer_credentials=current_user.credential_title,
        created_at=datetime.now(UTC),
    )
    db.add(superseding)
    db.commit()
    return {
        "status": "amended",
        "original_case_id": case_id,
        "superseding_case_id": new_case_id,
        "amended_decision": body.amended_decision,
        "amendment_reason": body.amendment_reason,
    }
