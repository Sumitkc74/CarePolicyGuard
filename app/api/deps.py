from typing import List, Optional, Any
from datetime import datetime, timezone
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.llm_egress import hosted_demo_mode
from app.core.security import decode_access_token, UserRole
from app.db.session import get_db
from app.db.models import User, UserSession

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_PREFIX}/auth/login"
)

def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db)
) -> User:
    """
    Decodes JWT bearer token, checks session revocation status,
    and returns authenticated User entity from database.
    """
    payload = decode_access_token(token)
    username: Optional[str] = payload.get("sub")
    session_id: Optional[str] = payload.get("sid")

    if username is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials: sub claim missing.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    # Check if session was revoked remotely from another device
    if session_id:
        sess = db.query(UserSession).filter(UserSession.session_id == session_id).first()
        if sess and sess.is_revoked:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session has been terminated from another device. Please sign in again.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        elif sess:
            sess.last_active_at = datetime.now(timezone.utc)
            db.commit()

    user = db.query(User).filter((User.username == username) | (User.email == username)).first()

    if user is not None:
        user._session_id = session_id  # transient, for demo workspace isolation
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found in system.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user account.",
        )
    return user

def require_role(allowed_roles: List[str]):
    """
    Role-Based Access Control (RBAC) dependency factory.
    Example: Depends(require_role(["Admin", "Auditor"]))
    """
    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied: Requires one of roles {allowed_roles}, but user has role '{current_user.role}'.",
            )
        return current_user
    return role_checker


oauth2_scheme_optional = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_PREFIX}/auth/login",
    auto_error=False
)

def get_optional_current_user(
    token: Optional[str] = Depends(oauth2_scheme_optional),
    db: Session = Depends(get_db)
) -> Optional[User]:
    """
    Returns authenticated user entity if a valid bearer token is provided and not revoked,
    or None if the request is unauthenticated.
    """
    if not token:
        return None
    try:
        payload = decode_access_token(token)
        username: Optional[str] = payload.get("sub")
        session_id: Optional[str] = payload.get("sid")
        if not username:
            return None
        if session_id:
            sess = db.query(UserSession).filter(UserSession.session_id == session_id).first()
            if sess and sess.is_revoked:
                return None
        user = db.query(User).filter((User.username == username) | (User.email == username)).first()
        if user is not None:
            # Mirror get_current_user: demo workspace isolation stamps
            # new cases with this session id (adjudicate uses optional
            # auth, so without it demo cases got workspace_id=NULL and
            # vanished from the owner's own case history).
            user._session_id = session_id
        return user
    except Exception:
        return None


SIMULATED_DEMO_CLINICIAN_USERNAME = "demo.clinician"
SIMULATED_DEMO_SIGNER_LABEL = "Simulated demo clinician (demo.clinician)"
SIMULATED_DEMO_SIGNER_CREDENTIALS = (
    "Simulated demo clinician (not verified)"
)
# A simulated demo sign-off is never a real sign-off: it must not move a
# determination to FINAL/releasable (see routes + release gate).
SIMULATED_DEMO_SIGN_OFF_STATUS = "SIMULATED_DEMO_SIGN_OFF"


def is_simulated_demo_clinician(current_user: User) -> bool:
    """True only for the hosted synthetic-demo clinician account.

    This is not credential verification: the account remains unverified
    and carries no NPI/licence. It exists so the synthetic demo can show
    the sign-off step, with the signer labelled as simulated.
    """
    return bool(
        hosted_demo_mode()
        and current_user.role == UserRole.CLINICIAN.value
        and getattr(current_user, "is_demo_user", False)
        and current_user.username == SIMULATED_DEMO_CLINICIAN_USERNAME
    )


def _require_clinician_role(current_user: User) -> None:
    if current_user.role != UserRole.CLINICIAN.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Access denied: Clinical sign-off requires role '{UserRole.CLINICIAN.value}', but user has role '{current_user.role}'."
        )


def get_verified_clinician_user(
    current_user: User = Depends(get_current_user)
) -> User:
    """
    Enforces that the current authenticated user has the Clinician role,
    is explicitly verified as a medical professional in the system records,
    and credential verification has not expired.
    """
    _require_clinician_role(current_user)
    if not getattr(current_user, "is_verified_medical_pro", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: Clinician account verification is pending (not verified as a medical professional). Primary-source or Credentialing verification is required before signing determinations."
        )
    # Check verification expiry
    expires_at = getattr(current_user, "verification_expires_at", None)
    if expires_at:
        from datetime import UTC, datetime
        now = datetime.now(UTC)
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at < now:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied: Clinician credential verification expired on {expires_at.strftime('%Y-%m-%d')}. Annual re-verification required before signing determinations."
            )
    return current_user


def get_signoff_clinician_user(
    current_user: User = Depends(get_current_user)
) -> User:
    """Sign-off gate: verified clinician, or the hosted demo clinician.

    Real (non-demo) accounts still require primary-source verification.
    The demo exception is narrow: hosted synthetic-demo mode only, the
    seeded demo.clinician account only, and the recorded signer is
    labelled simulated (see routes.sign_off_clinical_determination).
    Override/submit/assessment keep using get_verified_clinician_user.
    """
    _require_clinician_role(current_user)
    if is_simulated_demo_clinician(current_user):
        return current_user
    return get_verified_clinician_user(current_user=current_user)


def verify_case_record_access(
    case_id: str,
    log: Any | None,
    current_user: User,
    *,
    for_modification: bool = False,
    db: Any | None = None
) -> Any:
    """
    Enforces HIPAA Minimum Necessary and Anti-Enumeration Defense on case records:
    1. Auditors and Admins retain organization-wide compliance and system inspection rights.
    2. Clinicians and users can inspect cases they submitted/own, are assigned to, or personally signed off.
    3. For write operations (for_modification=True: sign-off & override):
       Strictly requires that the verified clinician is the case owner (log.user_id == current_user.id),
       assigned in the deferral queue (assigned_to_user_id == current_user.id), or an Admin.
       Unassigned / unowned cases cannot be modified by arbitrary clinicians and return HTTP 403.
    4. Anti-Enumeration Oracle Defense on read operations: If the case does not exist OR exists
       but the caller is not authorized to view it, returns an IDENTICAL HTTP 404 response.
    """
    not_found_detail = f"Case adjudication record '{case_id}' not found."
    if log is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=not_found_detail,
        )

    # Auditor and Admin have full organizational compliance/audit inspection rights.
    # (Clinical write routes additionally gate on verified/demo clinician role,
    # so this bypass cannot be used to addendum/sign-off/override as Admin.)
    if current_user.role in (UserRole.AUDITOR.value, UserRole.ADMIN.value, "Auditor", "Admin"):
        return log
    # Shared demo account: each login session is an isolated workspace.
    if getattr(current_user, "is_demo_user", False):
        ws = getattr(log, "workspace_id", None)
        if ws and ws != getattr(current_user, "_session_id", None):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=not_found_detail)

    # Case owner check (the user who submitted or created the case)
    if getattr(log, "user_id", None) is not None and log.user_id == current_user.id:
        return log

    # Deferral queue assignment check on log itself
    assigned_user_id = getattr(log, "assigned_to_user_id", None)
    if assigned_user_id is not None and assigned_user_id == current_user.id:
        return log

    # Deferral queue assignment check via DB
    if db is not None:
        from app.db.models import DeferralQueueRecord
        q_rec = db.query(DeferralQueueRecord).filter(DeferralQueueRecord.case_id == case_id).first()
        if q_rec is not None and q_rec.assigned_to_user_id == current_user.id:
            return log

    # Deferral queue assignment check via in-memory queue
    from app.services.deferral_queue import DeferralWorkQueue
    q_item = DeferralWorkQueue._QUEUE.get(case_id)
    if q_item is not None and q_item.assigned_to_user_id == current_user.id:
        return log

    if for_modification:
        # Rejection for write actions (sign-off, override): explicit 403 Forbidden
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Access denied: Clinician is neither the owner nor assigned to case '{case_id}'. Cases must be assigned before sign-off or override."
        )

    # Signer check: immutable user id first; legacy rows require exact
    # username/email equality (never substring matching).
    if getattr(log, "signer_user_id", None) is not None and log.signer_user_id == current_user.id:
        return log
    signed_by = getattr(log, "signed_by", None)
    if signed_by:
        signed_by_clean = signed_by.strip().lower()
        exact_ids = {
            v.strip().lower()
            for v in (current_user.username, current_user.email)
            if v
        }
        # Legacy display form "username, CREDENTIAL" - strip credential suffix.
        base = signed_by_clean.rsplit(",", 1)[0].strip()
        if signed_by_clean in exact_ids or base in exact_ids:
            return log

    signer_npi = getattr(log, "signer_npi", None)
    if signer_npi and getattr(current_user, "npi_number", None) and signer_npi == current_user.npi_number:
        return log

    # Ownerless cases are NOT readable by arbitrary authenticated users;
    # they require explicit ownership/assignment (or Admin/Auditor above).

    # Anti-enumeration oracle defense for read operations: do NOT return 403; return 404 with identical message
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=not_found_detail,
    )


from app.api.release import require_releasable_determination

__all__ = [
    "SIMULATED_DEMO_SIGNER_CREDENTIALS",
    "SIMULATED_DEMO_SIGNER_LABEL",
    "SIMULATED_DEMO_SIGN_OFF_STATUS",
    "get_current_user",
    "get_optional_current_user",
    "get_signoff_clinician_user",
    "get_verified_clinician_user",
    "is_simulated_demo_clinician",
    "oauth2_scheme",
    "require_releasable_determination",
    "require_role",
    "verify_case_record_access",
]


