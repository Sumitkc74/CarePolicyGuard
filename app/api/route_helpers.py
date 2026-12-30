"""Self-contained helpers extracted from app.api.routes (no behavior change).

routes.py re-imports these names, so existing imports from app.api.routes
(e.g. batch_routes importing validate_and_sanitize_upload) keep working.
"""
from __future__ import annotations

import io
import logging
from datetime import datetime
from typing import TYPE_CHECKING

from fastapi import HTTPException, Request, status

from app.core.security import UserRole
from app.core.legacy_provenance import effective_date_provenance, policy_version_provenance
from app.schemas.contracts import AuditLogOut, EvaluationRunOut, PolicyOut, derive_clause_type

if TYPE_CHECKING:
    from app.db.models import AdjudicationLog, MedicarePolicy, User

logger = logging.getLogger(__name__)

MAX_FILE_SIZE = 15 * 1024 * 1024  # 15 MB maximum upload limit
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".webp", ".csv", ".xlsx", ".xls", ".json"}


def validate_and_sanitize_upload(filename: str, content: bytes) -> str:
    """
    Validates uploaded document size, sanitizes filename against path traversal,
    and enforces strict extension whitelisting for medical document safety.
    """
    if not content or len(content) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty."
        )

    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Uploaded document exceeds the maximum 15 MB limit ({len(content) / (1024 * 1024):.1f} MB provided)."
        )

    import os
    import re
    # Strip directory traversal sequences, slashes, and null bytes
    safe_name = os.path.basename(filename or "upload.txt")
    safe_name = re.sub(r'[\x00/\\:*?"<>|]', '_', safe_name)
    ext = os.path.splitext(safe_name)[1].lower()

    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File extension '{ext}' is not permitted. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}."
        )

    return safe_name


def _login_throttle_key(request: Request, username: str) -> str:
    client_ip = request.client.host if request.client else "unknown"
    return f"{client_ip}:{username.strip().lower()}"


def _ensure_aware_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        from datetime import UTC
        return dt.replace(tzinfo=UTC)
    return dt


def _unmask_preset_ehr(ehr: str, patient_name: str, patient_id: str) -> str:
    display_name = patient_name if (patient_name and patient_name != "Not on file") else "Not on file"
    header = "[SYNTHETIC TEST DATA - NOT A REAL PATIENT RECORD]\n"
    res = (
        ehr.replace("PATIENT: [REDACTED]", f"PATIENT: {display_name}")
           .replace("[REDACTED-NAME]", display_name)
           .replace("DOB: [REDACTED]", "DOB: Not on file (Synthetic Test Case)")
           .replace("[REDACTED-MRN]", patient_id)
           .replace("MRN: [REDACTED]", f"MRN: {patient_id}")
    )
    if not res.startswith("[SYNTHETIC TEST DATA"):
        res = header + res
    return res


def _recorded_policy_version(policy_id: str | None) -> str | None:
    """Policy version recorded on the policy definition, or None.

    Read the raw registry metadata and never substitute a fabricated
    fallback when no version was recorded.
    """
    if not policy_id:
        return None
    from app.core.policy_metadata import PolicyMetadataRegistry
    return PolicyMetadataRegistry.get(policy_id).version


def sanitize_audit_log_for_user(log: AdjudicationLog, current_user: User | None) -> AuditLogOut:
    """
    Enforces HIPAA Safe Harbor & Role-Based Access Control (RBAC) Minimum Necessary (45 CFR § 164.502(b)):
    1. Auditor: Authorized for regulatory inspection. Receives full character-grounded quotes,
       offsets, calibrated confidence, and SHA-256 seals. Direct patient PHI is masked (PT-***).
    2. Clinician: Authorized for patient care delivery. Receives full clinical adjudication.
    3. Admin / Unauthenticated: IT System role. Strictly restricted to operational metadata
       (Case ID, Policy ID, Decision, Confidence score, SHA-256 seal, Execution latency).
       All patient clinical narrative text, diagnostic quotes, and medical rationales are redacted.
    """
    import json
    log_dict = {
        "id": log.id,
        "case_id": log.case_id,
        "patient_id_masked": log.patient_id_masked,
        "policy_id": log.policy_id,
        "decision": log.decision,
        "abstention_status": log.abstention_status,
        "abstention_reason": log.abstention_reason,
        "calibrated_confidence": log.calibrated_confidence,
        "sufficiency_score": getattr(log, "sufficiency_score", None),
        "raw_confidence": log.raw_confidence,
        "criterion_evaluations_json": log.criterion_evaluations_json,
        "evidence_spans_json": log.evidence_spans_json,
        "adversarial_audits_json": log.adversarial_audits_json,
        "required_clinician_action_notes": log.required_clinician_action_notes,
        "audit_hash": log.audit_hash,
        "sanitized_ehr_preview": log.sanitized_ehr_preview,
        "execution_time_ms": log.execution_time_ms,
        "submission_status": log.submission_status,
        "signed_by": log.signed_by,
        "signed_at": log.signed_at,
        "payer_transaction_id": log.payer_transaction_id,
        "created_at": log.created_at,
    }

    user_role = current_user.role if current_user else None

    # Restrict clinical narrative & diagnostic quotes for Admin or unauthenticated requests
    if user_role == UserRole.ADMIN.value or user_role is None:
        log_dict["sanitized_ehr_preview"] = (
            "[REDACTED - HIPAA MINIMUM NECESSARY: Clinical narrative is restricted to "
            "licensed Clinicians and certified CMS Auditors. IT Administrators only have access to operational metadata.]"
        )
        log_dict["evidence_spans_json"] = "[]"
        log_dict["required_clinician_action_notes"] = "[REDACTED - CLINICAL ACTION NOTES HIDDEN FROM IT ADMIN]"

        try:
            crits = json.loads(log.criterion_evaluations_json) if log.criterion_evaluations_json else []
            for c in crits:
                c["clinical_rationale"] = "[REDACTED - CLINICAL TEXT MASKED FOR IT ADMIN (HIPAA MINIMUM NECESSARY)]"
                c["verified_spans"] = []
            log_dict["criterion_evaluations_json"] = json.dumps(crits)
        except Exception:
            log_dict["criterion_evaluations_json"] = "[]"

        try:
            audits = json.loads(log.adversarial_audits_json) if log.adversarial_audits_json else []
            for a in audits:
                a["audit_notes"] = "[REDACTED - CLINICAL AUDIT NOTES HIDDEN]"
            log_dict["adversarial_audits_json"] = json.dumps(audits)
        except Exception:
            log_dict["adversarial_audits_json"] = "[]"

    return AuditLogOut(**log_dict)


def extract_text_from_upload(filename: str, content: bytes) -> str:
    """Extracts raw clinical text from uploaded .txt, .pdf, .docx, or image files (.png, .jpg, .jpeg, .tiff, .bmp, .webp), with multi-page and OCR support for scanned documents."""
    fn = filename.lower()
    if fn.endswith(".pdf"):
        import pypdf
        reader = pypdf.PdfReader(io.BytesIO(content))
        pages_text = []
        for i, page in enumerate(reader.pages):
            page_str = (page.extract_text() or "").strip()
            # If page text is missing or minimal (scanned image in PDF), run RapidOCR on page images
            if len(page_str) < 20 and getattr(page, "images", None):
                ocr_lines = []
                try:
                    from rapidocr_onnxruntime import RapidOCR
                    ocr_engine = RapidOCR()
                    for img in page.images:
                        res, _ = ocr_engine(img.data)
                        if res:
                            ocr_lines.extend([item[1] for item in res if item and len(item) > 1])
                except Exception as ocr_e:
                    logger.warning(f"RapidOCR failed for scanned PDF page {i+1}: {ocr_e}")
                if ocr_lines:
                    page_str = "\n".join(ocr_lines).strip()

            if page_str:
                pages_text.append(f"--- [Page {i + 1}] ---\n{page_str}" if len(reader.pages) > 1 else page_str)
        return "\n\n".join(pages_text).strip()
    elif fn.endswith(".docx"):
        import docx
        doc = docx.Document(io.BytesIO(content))
        paragraphs = [p.text for p in doc.paragraphs if p.text]
        return "\n".join(paragraphs).strip()
    elif any(fn.endswith(ext) for ext in [".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".webp"]):
        # Perform Optical Character Recognition (OCR) on clinical image
        try:
            from rapidocr_onnxruntime import RapidOCR
            ocr_engine = RapidOCR()
            result, _ = ocr_engine(content)
            if result:
                lines = [line_item[1] for line_item in result if line_item and len(line_item) > 1]
                extracted_text = "\n".join(lines).strip()
                if extracted_text:
                    return extracted_text
        except Exception as ocr_err:
            logger.warning(f"RapidOCR extraction failed for {filename}: {ocr_err}")

        # Fallback to pytesseract if installed and available
        try:
            import pytesseract
            from PIL import Image
            image = Image.open(io.BytesIO(content))
            return pytesseract.image_to_string(image).strip()
        except Exception as tesseract_err:
            logger.warning(f"Pytesseract fallback failed for {filename}: {tesseract_err}")
            raise HTTPException(status_code=400, detail="Could not extract readable clinical text from the provided image. Please ensure the image is clear and contains text.")
    else:
        # Default text/markdown decoding with fallback
        try:
            return content.decode("utf-8").strip()
        except UnicodeDecodeError:
            return content.decode("latin-1", errors="replace").strip()


def _enrich_policy_out(policy: MedicarePolicy) -> PolicyOut:
    """Attaches centralized policy metadata and per-criterion clause/traceability metadata without upgrading unverified statuses.

    Identity fields (internal/official id, official type/title, jurisdiction
    authority, version, effective date, official source URL) come from
    app.core.policy_metadata, the single registry merging
    official_cms_ids.json with the declarative policy JSON.  Fields with no
    source data stay null.  Title/jurisdiction/effective_date/category fall
    back to the DB row only when the registry has no value.
    """
    from app.core.policy_metadata import PolicyMetadataRegistry
    from app.services.declarative_engine import DeclarativePolicyEngine

    out = PolicyOut.model_validate(policy)
    meta = PolicyMetadataRegistry.get(policy.policy_id)
    out.internal_id = meta.internal_id
    out.official_id = meta.official_id
    out.official_cms_id = meta.official_id
    out.policy_type = meta.policy_type
    out.official_document_number = meta.official_document_number
    out.mcd_id = meta.mcd_id
    out.mcd_id_kind = meta.mcd_id_kind
    out.official_title = meta.official_title
    out.jurisdiction_authority = meta.jurisdiction_authority
    out.official_source_url = meta.official_source_url
    out.source_url_basis = meta.source_url_basis
    out.provenance_status = meta.provenance_status
    out.provenance_checked_date = meta.provenance_checked_date
    if meta.title:
        out.title = meta.title
    if meta.jurisdiction:
        out.jurisdiction = meta.jurisdiction
    out.effective_date_provenance = effective_date_provenance(policy.effective_date, meta.effective_date)
    if meta.effective_date:
        out.effective_date = meta.effective_date
    if meta.category:
        out.category = meta.category
    out.version = meta.version
    out.policy_version = meta.version
    decl = DeclarativePolicyEngine.load_policy(policy.policy_id)
    if decl is not None:
        decl_by_code = {c.criterion_code: c for c in (decl.criteria or [])}
        for c_out in out.criteria:
            dc = decl_by_code.get(c_out.criterion_code)
            if dc is not None:
                c_out.source_text_excerpt = dc.source_text_excerpt
                c_out.source_section = dc.source_section
                c_out.source_traceability_status = dc.source_traceability_status
                c_out.criterion_role = getattr(dc, "criterion_role", None) or "medical_necessity"
                # Server-derived clause kind, using the declarative
                # threshold/type the DB row does not carry.
                c_out.clause_type = derive_clause_type(
                    source_section=c_out.source_section,
                    source_text_excerpt=c_out.source_text_excerpt,
                    description=c_out.description,
                    clinical_intent=c_out.clinical_intent,
                    threshold=getattr(dc, "threshold", None),
                    criterion_type=getattr(getattr(dc, "criterion_type", None), "value", getattr(dc, "criterion_type", None)),
                )
    return out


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
