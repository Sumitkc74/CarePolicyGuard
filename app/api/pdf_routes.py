import logging

from fastapi import Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, verify_case_record_access
from app.api.release import require_releasable_determination
from app.db.models import User
from app.db.session import get_db
from app.services.appeal_generator import PeerToPeerAppealService
from app.services.pdf_generator import PDFPacketGeneratorService

logger = logging.getLogger(__name__)


def _load_run_packet(db: Session, case_id: str, run_id: str, current_user: User):
    """Verify case access and load a persisted CMSCoveragePacket for an EvaluationRun, or raise 403/404."""
    from app.db.models import AdjudicationLog, EvaluationRun
    from app.schemas.contracts import CMSCoveragePacket

    log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).order_by(AdjudicationLog.created_at.desc()).first()
    verify_case_record_access(case_id, log, current_user, db=db)

    run_rec = db.query(EvaluationRun).filter(
        EvaluationRun.case_id == case_id,
        EvaluationRun.run_id == run_id,
    ).first()
    if not run_rec or not run_rec.full_packet_json:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Evaluation run '{run_id}' not found for case '{case_id}' or has no stored packet.",
        )
    try:
        packet = CMSCoveragePacket.model_validate_json(run_rec.full_packet_json)
        # Historical packets get the same identity binding/masking as the
        # normal packet path: log masked id is authoritative, mismatch
        # drops identity, auditors never see name/raw id.
        if log is not None and packet.patient_id_masked != log.patient_id_masked:
            packet.patient_id_masked = log.patient_id_masked
            packet.patient_id = log.patient_id_masked
            packet.patient_name = "Not on file"
        if getattr(current_user, "role", None) == "Auditor":
            packet.patient_name = "[REDACTED (Auditor Mode)]"
            packet.patient_id = packet.patient_id_masked
        return packet
    except (ValueError, KeyError, TypeError) as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Evaluation run '{run_id}' for case '{case_id}' has invalid stored packet.",
        ) from err


from app.core.audit_ledger import record_audit_event_safe as _ledger


def register_pdf_routes(api_router, get_coverage_packet_fn):
    @api_router.get("/packet/{case_id}/pdf", response_class=Response, summary="Download Signed CMS Coverage Packet as PDF")
    def download_coverage_packet_pdf(
        case_id: str,
        require_final: bool = False,
        run_id: str | None = None,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db)
    ):
        """
        Synthesizes an official, print-ready CMS Prior Authorization Packet in standard PDF format.
        Compliant with CMS-0057-F statutory documentation standards.
        Strictly requires authentication and case record access authorization.
        """
        try:
            if run_id:
                packet = _load_run_packet(db, case_id, run_id, current_user)
            else:
                packet = get_coverage_packet_fn(case_id, current_user, db)

            # If packet does not have human_assessment, look up HumanAssessmentRecord
            if not getattr(packet, "human_assessment", None):
                from app.db.models import HumanAssessmentRecord
                query = db.query(HumanAssessmentRecord).filter(HumanAssessmentRecord.case_id == case_id)
                if run_id:
                    query = query.filter(HumanAssessmentRecord.run_id == run_id)
                ha_rec = query.order_by(HumanAssessmentRecord.created_at.desc()).first()
                if ha_rec:
                    packet.human_assessment = {
                        "reviewer_name": ha_rec.reviewer_name or ha_rec.reviewer_username,
                        "reviewer_username": ha_rec.reviewer_username,
                        "reviewer_role": ha_rec.reviewer_role,
                        "overall_agreement": ha_rec.overall_agreement,
                        "clinical_rationale": ha_rec.clinical_rationale,
                        "created_at": ha_rec.created_at.isoformat() if hasattr(ha_rec.created_at, "isoformat") else str(ha_rec.created_at)
                    }
            if require_final:
                require_releasable_determination(packet)
            pdf_bytes = PDFPacketGeneratorService.generate_coverage_packet_pdf(packet)
            _ledger(db, "PACKET_PDF_EXPORTED", case_id=case_id,
                    patient_id_masked=packet.patient_id_masked, actor=current_user,
                    details=f"Coverage packet PDF exported{(' run ' + run_id) if run_id else ''}",
                    audit_hash=packet.audit_hash or None)

            filename = f"CMS_Coverage_Packet_{case_id}_{run_id}.pdf" if run_id else f"CMS_Coverage_Packet_{case_id}.pdf"
            headers = {
                "Content-Disposition": f'attachment; filename="{filename}"'
            }
            return Response(content=pdf_bytes, media_type="application/pdf", headers=headers)
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Failed to generate coverage packet PDF: {e}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to generate coverage packet PDF: {e!s}"
            ) from e

    @api_router.get("/packet/{case_id}/appeal-letter/pdf", response_class=Response, summary="Download Peer-to-Peer Appeal Letter as PDF")
    def download_appeal_letter_pdf(
        case_id: str,
        require_final: bool = False,
        run_id: str | None = None,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db)
    ):
        """
        Synthesizes an expedited Peer-to-Peer Appeal Letter and talking points brief in standard PDF format.
        Strictly requires authentication and case record access authorization.
        """
        try:
            if run_id:
                packet = _load_run_packet(db, case_id, run_id, current_user)
            else:
                packet = get_coverage_packet_fn(case_id, current_user, db)
            if require_final:
                require_releasable_determination(packet)
            appeal = PeerToPeerAppealService.generate_appeal(packet)
            pdf_bytes = PDFPacketGeneratorService.generate_appeal_letter_pdf(appeal)
            _ledger(db, "APPEAL_PDF_EXPORTED", case_id=case_id,
                    patient_id_masked=packet.patient_id_masked, actor=current_user,
                    details="Appeal letter PDF exported",
                    audit_hash=packet.audit_hash or None)

            filename = f"Appeal_Letter_{case_id}_{run_id}.pdf" if run_id else f"Appeal_Letter_{case_id}.pdf"
            headers = {
                "Content-Disposition": f'attachment; filename="{filename}"'
            }
            return Response(content=pdf_bytes, media_type="application/pdf", headers=headers)
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Failed to generate appeal letter PDF: {e}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to generate appeal letter PDF: {e!s}"
            ) from e
