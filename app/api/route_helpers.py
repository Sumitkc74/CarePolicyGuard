"""Self-contained helpers extracted from app.api.routes (no behavior change).

routes.py re-imports these names, so existing imports from app.api.routes
(e.g. batch_routes importing validate_and_sanitize_upload) keep working.
"""
from datetime import datetime

from fastapi import HTTPException, Request, status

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
