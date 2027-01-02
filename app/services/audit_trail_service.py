"""Domain service: audit-trail scoping and trail/FHIR/CSV export builders.

Moved from app.api.route_helpers (Dec 31 review modularization);
route_helpers re-exports these names so existing imports keep working.
Exports merge derived adjudication records with append-only ledger
events; a later signer is never presented as the creation actor.
"""
from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime
from typing import List

from fastapi import HTTPException, status

from app.core.security import UserRole
from app.schemas.contracts import AuditTrailEvent, AuditTrailResponse


def scoped_ledger_events(db, current_user, logs, limit=100):
    """Append-only ledger events visible to this user (immutable scoping)."""
    from sqlalchemy import or_

    from app.db.models import AuditEvent

    if current_user.role not in AUDIT_ALLOWED_ROLES:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Audit trail access is not available for this role.")
    eq = db.query(AuditEvent)
    if current_user.role == UserRole.CLINICIAN.value:
        case_ids = [l.case_id for l in logs]
        if getattr(current_user, "is_demo_user", False):
            # Shared demo account: actor id is identical across sessions,
            # so ledger visibility must follow the workspace-scoped case
            # list only, never the actor clause.
            eq = eq.filter(AuditEvent.case_id.in_(case_ids or ["__none__"]))
        else:
            eq = eq.filter(or_(AuditEvent.actor_user_id == current_user.id,
                               AuditEvent.case_id.in_(case_ids or ["__none__"])))
    return eq.order_by(AuditEvent.created_at.desc()).limit(limit).all()


def _ledger_trail_event(ev):
    return AuditTrailEvent(
        event_id=ev.event_id,
        timestamp=ev.created_at.isoformat() if ev.created_at else "",
        event_type=ev.event_type, case_id=ev.case_id or "",
        patient_id_masked=ev.patient_id_masked or "",
        actor=f"user:{ev.actor_user_id}" if ev.actor_user_id else "system",
        actor_role=ev.actor_role or "", action_details=ev.details or "",
        audit_hash=ev.audit_hash or "")


def build_audit_trail_response(logs, events=None):
    """AuditTrailResponse from scoped logs (extracted verbatim from routes)."""
    trail_events: List[AuditTrailEvent] = []

    for l in logs:
        action_type = "SUBMISSION_RECORDED_NOT_SENT" if l.submission_status in ("RECORDED_NOT_SENT_TO_PAYER", "SUBMITTED_TO_PAYER") else "ADJUDICATION_DECISION"
        actor = "CarePolicyGuard evaluation engine (record created)"
        role = "Autonomous Verification Engine"
        trail_events.append(AuditTrailEvent(
            event_id=f"AUD-EVT-{l.id:05d}",
            timestamp=l.created_at.isoformat() if l.created_at else datetime.now(UTC).isoformat(),
            event_type=action_type,
            case_id=l.case_id,
            patient_id_masked=l.patient_id_masked,
            actor=actor,
            actor_role=role,
            action_details=(
                f"Policy: {l.policy_id} | Outcome: {l.decision} | "
                f"Confidence: {f'{l.calibrated_confidence:.1%}' if l.calibrated_confidence is not None else 'Uncalibrated'} | "
                f"Current status: {l.submission_status} | "
                f"Signer (later event, if any): {l.signed_by or 'none recorded'}"
                + (f" at {l.signed_at.isoformat()}" if getattr(l, "signed_at", None) else "")
            ),
            audit_hash=l.audit_hash
        ))

    for ev in events or []:
        trail_events.append(_ledger_trail_event(ev))
    trail_events.sort(key=lambda e: e.timestamp, reverse=True)
    return AuditTrailResponse(
        total_events=len(trail_events),
        system_mode="APPEND_ONLY_LEDGER_PLUS_DERIVED_RECORDS",
        events=trail_events
    )


def build_fhir_audit_bundle(logs, observer_display, events=None):
    """FHIR R4 AuditEvent Bundle from scoped logs (extracted verbatim from routes)."""
    entries = []
    for l in logs:
        audit_event = {
            "resourceType": "AuditEvent",
            "id": f"audit-evt-{l.case_id.lower()}",
            "type": {
                "system": "http://dicom.nema.org/resources/ontology/DCM",
                "code": "110112",
                "display": "Query"
            },
            "subtype": [
                {
                    "system": "http://hl7.org/fhir/restful-interaction",
                    "code": "adjudicate",
                    "display": "Prior Authorization Coverage Adjudication"
                }
            ],
            "action": "E",
            "recorded": l.created_at.isoformat() if l.created_at else datetime.now(UTC).isoformat(),
            "outcome": "0" if l.decision == "APPROVED" else "4",
            "outcomeDesc": f"Adjudication Decision: {l.decision} (Confidence: {f'{l.calibrated_confidence:.1%}' if l.calibrated_confidence is not None else 'Uncalibrated'}) | Signer (later event, if any): {l.signed_by or 'none recorded'}",
            "agent": [
                {
                    "type": {
                        "coding": [
                            {
                                "system": "http://terminology.hl7.org/CodeSystem/extra-security-role-type",
                                "code": "authservice",
                                "display": "Authorization Service"
                            }
                        ]
                    },
                    "who": {
                        "identifier": {
                            "value": "CarePolicyGuard evaluation engine (record created)"
                        }
                    },
                    "requestor": True
                }
            ],
            "source": {
                "observer": {
                    "display": observer_display
                },
                "type": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/security-source-type",
                        "code": "4",
                        "display": "Application Server"
                    }
                ]
            },
            "entity": [
                {
                    "what": {
                        "reference": f"Patient/{l.patient_id_masked}"
                    },
                    "type": {
                        "system": "http://terminology.hl7.org/CodeSystem/audit-entity-type",
                        "code": "1",
                        "display": "Person"
                    }
                },
                {
                    "what": {
                        "identifier": {
                            "system": "https://www.cms.gov/medicare-coverage-database",
                            "value": l.policy_id
                        }
                    },
                    "type": {
                        "system": "http://terminology.hl7.org/CodeSystem/audit-entity-type",
                        "code": "2",
                        "display": "System Object"
                    }
                },
                {
                    "type": {
                        "system": "http://terminology.hl7.org/CodeSystem/audit-entity-type",
                        "code": "4",
                        "display": "Other"
                    },
                    "description": "Deterministic SHA-256 Chain-of-Custody Cryptographic Seal",
                    "detail": [
                        {
                            "type": "sha256",
                            "valueString": l.audit_hash
                        }
                    ]
                }
            ]
        }
        entries.append({
            "fullUrl": f"urn:uuid:{uuid.uuid4()}",
            "resource": audit_event
        })

    for ev in events or []:
        entries.append({
            "fullUrl": f"urn:uuid:{uuid.uuid4()}",
            "resource": {
                "resourceType": "AuditEvent",
                "id": ev.event_id.lower(),
                "type": {"system": "http://dicom.nema.org/resources/ontology/DCM",
                         "code": "110112", "display": "Query"},
                "subtype": [{"system": "https://carepolicyguard.example/audit-event",
                             "code": ev.event_type, "display": ev.event_type}],
                "action": "E",
                "recorded": ev.created_at.isoformat() if ev.created_at else datetime.now(UTC).isoformat(),
                "outcome": "0",
                "outcomeDesc": ev.details or ev.event_type,
                "agent": [{"who": {"identifier": {
                    "value": f"user:{ev.actor_user_id}" if ev.actor_user_id else "system"}},
                    "requestor": True}],
                "source": {"observer": {"display": observer_display}},
                "entity": [{"what": {"reference": f"Patient/{ev.patient_id_masked or 'unknown'}"},
                            "type": {"system": "http://hl7.org/fhir/resource-types",
                                     "code": "Patient", "display": "Patient"}}],
            },
        })

    return {
        "resourceType": "Bundle",
        "id": f"bundle-audit-{uuid.uuid4().hex[:8]}",
        "type": "collection",
        "timestamp": datetime.now(UTC).isoformat(),
        "total": len(entries),
        "entry": entries
    }


def build_audit_trail_csv(logs, events=None):
    """RFC 4180 audit-trail CSV text from scoped logs (extracted verbatim from routes)."""
    output = io.StringIO()
    output.write("Event ID,Timestamp (UTC),Event Type,Case ID,Patient Masked,Actor,Actor Role,Action Details,Audit Hash (SHA-256)\n")

    for l in logs:
        action_type = "SUBMISSION_RECORDED_NOT_SENT" if l.submission_status in ("RECORDED_NOT_SENT_TO_PAYER", "SUBMITTED_TO_PAYER") else "ADJUDICATION_DECISION"
        actor = "CarePolicyGuard evaluation engine (record created)"
        role = "Autonomous Engine"
        ts = l.created_at.isoformat() if l.created_at else datetime.now(UTC).isoformat()
        conf_label = f"{l.calibrated_confidence:.1%}" if l.calibrated_confidence is not None else "Uncalibrated"
        details = f"Policy {l.policy_id} - Outcome {l.decision} (Confidence {conf_label}) - Status {l.submission_status} - Signer (later event, if any): {l.signed_by or 'none recorded'}"
        details_escaped = details.replace('"', '""')
        output.write(f'"AUD-EVT-{l.id:05d}","{ts}","{action_type}","{l.case_id}","{l.patient_id_masked}","{actor}","{role}","{details_escaped}","{l.audit_hash}"\n')

    for ev in events or []:
        ts = ev.created_at.isoformat() if ev.created_at else ""
        actor = f"user:{ev.actor_user_id}" if ev.actor_user_id else "system"
        details_escaped = (ev.details or "").replace('"', '""')
        output.write(f'"{ev.event_id}","{ts}","{ev.event_type}","{ev.case_id or ""}","{ev.patient_id_masked or ""}","{actor}","{ev.actor_role or ""}","{details_escaped}","{ev.audit_hash or ""}"\n')

    return output.getvalue()

AUDIT_ALLOWED_ROLES = {UserRole.ADMIN.value, UserRole.AUDITOR.value, UserRole.CLINICIAN.value}


def clinician_scoped_audit_query(db, current_user):
    """Audit query with explicit role allowlist and immutable identity scoping.

    Clinicians see only records they own (user_id) or signed
    (signer_user_id) -- never partial username/email text matches.
    Credentialing and unknown roles are denied. Admin/Auditor unscoped.
    The shared demo account is additionally scoped to its login
    session's workspace, matching clinician_case_scope_filter.
    """
    from sqlalchemy import or_

    from app.db.models import AdjudicationLog

    if current_user.role not in AUDIT_ALLOWED_ROLES:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Audit trail access is not available for this role.")
    query = db.query(AdjudicationLog)
    if current_user.role == UserRole.CLINICIAN.value:
        query = query.filter(or_(
            AdjudicationLog.user_id == current_user.id,
            AdjudicationLog.signer_user_id == current_user.id,
        ))
        if getattr(current_user, "is_demo_user", False):
            query = query.filter(
                AdjudicationLog.workspace_id
                == getattr(current_user, "_session_id", None))
    return query


