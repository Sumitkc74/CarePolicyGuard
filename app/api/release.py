"""
Shared Authorization and Release Workflow Controls (v76).
Centralizes the determination release gate and coverage packet synchronization
to guarantee a single source of truth across all export and submission paths.
"""

from typing import Any

from fastapi import HTTPException, status

from app.schemas.contracts import CMSCoveragePacket, FinalAdjudication


def require_releasable_determination(
    target: Any,
    log: Any | None = None,
    adjudication: Any | None = None,
) -> None:
    """
    Enforces the single shared release gate across all release paths:
    determination_stage == 'FINAL' AND is_releasable is True AND human_sign_off_status in ('SIGNED_OFF', 'OVERRIDDEN_FINAL').
    Raises HTTP 412 Precondition Failed naming the missing condition(s) if not satisfied.
    """
    stage = getattr(target, "determination_stage", None)
    is_releasable = getattr(target, "is_releasable", None)
    sign_off_status = getattr(target, "human_sign_off_status", None)

    # Fallback to log or adjudication if attribute not present on target
    if stage is None and log is not None:
        stage = getattr(log, "determination_stage", None)
    if stage is None and adjudication is not None:
        stage = getattr(adjudication, "determination_stage", None)

    if is_releasable is None and log is not None:
        is_releasable = getattr(log, "is_releasable", None)
    if is_releasable is None and adjudication is not None:
        is_releasable = getattr(adjudication, "is_releasable", None)

    if sign_off_status is None and log is not None:
        sign_off_status = getattr(log, "human_sign_off_status", None)
    if sign_off_status is None and adjudication is not None:
        sign_off_status = getattr(adjudication, "human_sign_off_status", None)

    # Simulated demo sign-off is never releasable, even on legacy rows that
    # were recorded as FINAL/SIGNED_OFF before this gate existed.
    signer = (
        getattr(target, "signed_by", None)
        or getattr(target, "signed_off_by", None)
        or (getattr(log, "signed_by", None) if log is not None else None)
        or (getattr(adjudication, "signed_off_by", None) if adjudication is not None else None)
        or ""
    )
    simulated = (
        sign_off_status == "SIMULATED_DEMO_SIGN_OFF"
        or "simulated demo" in str(signer).lower()
    )

    # Check conditions
    missing: list[str] = []
    if simulated:
        missing.append(
            "simulated demo sign-off is not sign-off by a verified medical "
            "professional and cannot release a determination"
        )
    if stage != "FINAL":
        missing.append(f"determination_stage must be 'FINAL' (found '{stage or 'PROVISIONAL'}')")
    if not is_releasable:
        missing.append("is_releasable must be True")
    if sign_off_status not in ("SIGNED_OFF", "OVERRIDDEN_FINAL"):
        missing.append(f"human_sign_off_status must be 'SIGNED_OFF' or 'OVERRIDDEN_FINAL' (found '{sign_off_status or 'PENDING_SIGN_OFF'}')")

    if missing:
        missing_str = "; ".join(missing)
        raise HTTPException(
            status_code=status.HTTP_412_PRECONDITION_FAILED,
            detail=(
                "Tick 'Sign Off & Release' below the form/PDF before submitting or exporting. "
                f"Missing release conditions: {missing_str}."
            ),
        )


def rebuild_coverage_packet(
    adjudication: FinalAdjudication,
    existing_packet: CMSCoveragePacket | None = None,
    log: Any | None = None,
) -> CMSCoveragePacket:
    """
    Task 3: Rebuilds the CMSCoveragePacket from the authoritative FinalAdjudication record
    so that decision, lifecycle stage, releasable status, and human sign-off status
    are consistently reflected in the packet cache and persistence.
    """
    from app.agents.packet_generator import CoveragePacketGenerator

    packet = CoveragePacketGenerator.generate_packet(adjudication)

    # If adjudication has an active human override, ensure the decision reflects the override
    if getattr(adjudication, "human_override", None) and isinstance(adjudication.human_override, dict):
        ovr_dec = adjudication.human_override.get("override_decision")
        if ovr_dec:
            packet.adjudication_decision = ovr_dec
        else:
            packet.adjudication_decision = adjudication.adjudication_decision.value
    else:
        packet.adjudication_decision = adjudication.adjudication_decision.value

    packet.determination_stage = adjudication.determination_stage
    packet.is_releasable = adjudication.is_releasable
    packet.human_sign_off_status = adjudication.human_sign_off_status
    packet.signed_by = adjudication.signed_off_by
    packet.signed_at = adjudication.signed_off_at
    if adjudication.required_clinician_action_notes:
        packet.clinician_action_notes = adjudication.required_clinician_action_notes

    # Patient identity binding: the case log's masked id is authoritative.
    # Intake identity recorded on the existing case packet is preserved only
    # when it belongs to this same case (masked ids match); identity from a
    # later request/frontend fallback is never substituted. Without a
    # matching case record, name is "Not on file", not an invented fallback.
    masked = (
        getattr(log, "patient_id_masked", None)
        or adjudication.patient_id_masked
        or (existing_packet.patient_id_masked if existing_packet else None)
    )
    packet.patient_id_masked = masked
    same_case_packet = (
        existing_packet is not None
        and existing_packet.case_id == adjudication.case_id
        and existing_packet.patient_id_masked == masked
    )
    if same_case_packet and existing_packet.patient_id:
        packet.patient_id = existing_packet.patient_id
    elif getattr(adjudication, "patient_id", None):
        packet.patient_id = adjudication.patient_id
    else:
        packet.patient_id = masked
    if same_case_packet and existing_packet.patient_name and "[REDACTED" not in existing_packet.patient_name:
        packet.patient_name = existing_packet.patient_name
    elif getattr(adjudication, "patient_name", None):
        packet.patient_name = adjudication.patient_name
    else:
        packet.patient_name = "Not on file"

    # Policy version comes only from the adjudication/policy definition;
    # null when not recorded (never the packet generator's old "2024.1").
    packet.policy_version = getattr(adjudication, "policy_version", None)
    if hasattr(adjudication, "engine_version") and adjudication.engine_version:
        packet.engine_version = adjudication.engine_version
    if hasattr(adjudication, "note_version") and adjudication.note_version:
        packet.note_version = adjudication.note_version
    if hasattr(adjudication, "run_id") and adjudication.run_id:
        packet.run_id = adjudication.run_id
    if hasattr(adjudication, "evaluation_label") and adjudication.evaluation_label:
        packet.evaluation_label = adjudication.evaluation_label
    if hasattr(adjudication, "human_assessment") and adjudication.human_assessment:
        packet.human_assessment = adjudication.human_assessment

    if existing_packet:
        if getattr(existing_packet, "submission_status", None):
            packet.submission_status = existing_packet.submission_status
        if getattr(existing_packet, "payer_transaction_id", None):
            packet.payer_transaction_id = existing_packet.payer_transaction_id

    return packet
