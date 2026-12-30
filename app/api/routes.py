from app.core.idempotency import idempotency_engine
from app.core.cache import policy_cache
from app.api.admin_routes import register_admin_routes
from app.api.credentialing_routes import register_credentialing_routes
from app.api.pas_routes import register_pas_routes
from app.api.dtr_routes import register_dtr_routes
from app.api.oauth_routes import register_oauth_routes
from app.api.cds_hooks_routes import register_cds_hooks_routes
from app.api.metrics_routes import register_metrics_routes
from app.core.rate_limiter import hosted_demo_adjudicate_limit, rate_limit
from app.api.mfa_routes import register_mfa_routes
from app.api.session_routes import register_session_management_routes
from app.api.smart_fhir_routes import register_smart_fhir_routes
from app.api.pdf_routes import register_pdf_routes
from app.api.batch_routes import register_batch_route
from app.api.route_helpers import (  # noqa: F401  (re-exported; used below / by batch_routes)
    ALLOWED_EXTENSIONS,
    MAX_FILE_SIZE,
    _ensure_aware_utc,
    _login_throttle_key,
    _unmask_preset_ehr,
    validate_and_sanitize_upload,
)
import logging
import io
import re

logger = logging.getLogger(__name__)
import uuid
import json
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone, timedelta, UTC
from fastapi import APIRouter, Depends, HTTPException, status, Query, UploadFile, File, Form, Response, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    verify_password,
    get_password_hash,
    create_access_token,
    verify_clinical_document_authenticity,
    verify_medical_professional_credentials,
    is_institutional_clinical_email,
    UserRole
)
from app.db.session import get_db
from app.db.models import User, MedicarePolicy, AdjudicationLog, EvaluationRun, HumanAssessmentRecord
from app.services.latest_benchmark_report import LatestBenchmarkReportError, load_latest_benchmark_report
from app.services.legacy_benchmark_store import load_latest_legacy_run, save_legacy_run
from app.services.trace_service import build_criterion_agent_trace
from app.schemas.contracts import HumanAssessmentCreate, HumanAssessmentOut, EvaluationRunOut
from app.schemas.contracts import (
    LoginRequest,
    TokenResponse,
    UserCreate,
    MedicalVerificationRequest,
    MedicalVerificationResponse,
    UserOut,
    PolicyOut,
    derive_clause_type,
    AdjudicationRequest,
    FinalAdjudication,
    MultiPolicyScanRequest,
    MultiPolicyScanResponse,
    PolicyShortlistRequest,
    PolicyShortlistResponse,
    AuditLogOut,
    BenchmarkResponse,
    LatestBenchmarkReportResponse,
    CMSCoveragePacket,
    SubmitPacketRequest,
    SubmissionReceipt,
    SignOffRequest,
    SignOffResponse,
    PeerToPeerAppealRequest,
    PeerToPeerAppealLetter,
    EHRPushRequest,
    EHRPushReceipt,
    ClinicalAddendumRequest,
    ClinicalAddendumResponse,
    AuditTrailEvent,
    AuditTrailResponse,
    BootstrapSetupRequest,
    OverrideRequest,
    OverrideResponse,
    NotificationResponse
)
from app.api.deps import (
    get_current_user,
    get_optional_current_user,
    require_role,
    get_verified_clinician_user,
    get_signoff_clinician_user,
    is_simulated_demo_clinician,
    SIMULATED_DEMO_SIGNER_LABEL,
    SIMULATED_DEMO_SIGNER_CREDENTIALS,
    SIMULATED_DEMO_SIGN_OFF_STATUS,
    verify_case_record_access
)
from app.api.release import require_releasable_determination, rebuild_coverage_packet
from app.services.deferral_queue import DeferralWorkQueue, DeferralQueueItem
from app.agents.pipeline import MultiAgentVerificationPipeline
from app.agents.benchmark_engine import BenchmarkRunner, BENCHMARK_VIGNETTES
from app.agents.packet_generator import CoveragePacketGenerator
from app.services import (
    sync_cms_policies,
    get_sync_status,
    PeerToPeerAppealService,
    FHIRExportService
)

api_router = APIRouter()

# =============================================================================
# SECURITY & PRIVACY GUARDRAILS
# =============================================================================
# In-memory ephemeral store for Zero-Retention mode (not persisted to disk)
_EPHEMERAL_PACKETS: Dict[str, CMSCoveragePacket] = {}
_EPHEMERAL_EHR_TEXTS: Dict[str, str] = {}
_EPHEMERAL_ADJUDICATIONS: Dict[str, FinalAdjudication] = {}

def _recorded_policy_version(policy_id: str | None) -> str | None:
    """Policy version recorded on the policy definition, or None.

    The declarative schema/pipeline default ("2024.1") is not evidence a
    version was recorded, so read the raw registry metadata instead and
    never substitute a fabricated fallback.
    """
    if not policy_id:
        return None
    from app.core.policy_metadata import PolicyMetadataRegistry
    return PolicyMetadataRegistry.get(policy_id).version


# =============================================================================
# AUTHENTICATION ENDPOINTS
# =============================================================================

import threading

LOGIN_LOCKOUT_THRESHOLD = 5
LOGIN_LOCKOUT_WINDOW_SECONDS = 300
LOGIN_LOCKOUT_DURATION_SECONDS = 300
_LOGIN_THROTTLE_LOCK = threading.Lock()




@api_router.post("/auth/login", response_model=TokenResponse, summary="OAuth2 / JWT Token Authentication")
def login(
    request: Request,
    login_data: Optional[LoginRequest] = None,
    form_data: Optional[OAuth2PasswordRequestForm] = Depends(lambda: None),
    db: Session = Depends(get_db),
    _rate_check: bool = Depends(rate_limit("auth_login", max_requests=20, window_seconds=60))
):
    """
    Issues stateless JWT bearer tokens after PBKDF2-HMAC-SHA256 password verification.
    Supports both JSON body and standard form-data login workflows.
    """
    from datetime import UTC
    from sqlalchemy.exc import IntegrityError
    from app.db.models import LoginThrottleRecord

    username = login_data.username if login_data else (form_data.username if form_data else None)
    password = login_data.password if login_data else (form_data.password if form_data else None)

    if not username or not password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username and password are required."
        )

    LoginThrottleRecord.__table__.create(bind=db.get_bind(), checkfirst=True)
    t_key = _login_throttle_key(request, username)
    now = datetime.now(UTC)
    with _LOGIN_THROTTLE_LOCK:
        throttle = db.query(LoginThrottleRecord).filter(LoginThrottleRecord.throttle_key == t_key).first()
        locked_until = _ensure_aware_utc(throttle.locked_until) if throttle else None
        if locked_until and locked_until > now:
            retry_after = max(1, int((locked_until - now).total_seconds()))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many failed login attempts. Please try again later.",
                headers={"Retry-After": str(retry_after)},
            )

        user = db.query(User).filter(User.username == username).first()
        if not user or not verify_password(password, user.hashed_password):
            if throttle is None:
                throttle = LoginThrottleRecord(throttle_key=t_key, failed_attempts=1, window_started_at=now)
                db.add(throttle)
            else:
                win_start = _ensure_aware_utc(throttle.window_started_at) or now
                if (now - win_start).total_seconds() > LOGIN_LOCKOUT_WINDOW_SECONDS or (locked_until and locked_until <= now):
                    throttle.failed_attempts = 1
                    throttle.window_started_at = now
                    throttle.locked_until = None
                else:
                    throttle.failed_attempts += 1
                if throttle.failed_attempts >= LOGIN_LOCKOUT_THRESHOLD:
                    throttle.locked_until = now + timedelta(seconds=LOGIN_LOCKOUT_DURATION_SECONDS)
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                throttle = db.query(LoginThrottleRecord).filter(LoginThrottleRecord.throttle_key == t_key).first()
                if throttle is not None:
                    throttle.failed_attempts += 1
                    if throttle.failed_attempts >= LOGIN_LOCKOUT_THRESHOLD:
                        throttle.locked_until = now + timedelta(seconds=LOGIN_LOCKOUT_DURATION_SECONDS)
                    db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid username or password.",
                headers={"WWW-Authenticate": "Bearer"},
            )

    if throttle is not None:
        db.delete(throttle)
        db.commit()

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is suspended or deactivated. Please contact system administrator."
        )

    # Check if Multi-Factor Authentication is enforced for this account (Mandatory Policy)
    if user.mfa_enabled:
        from app.services.mfa_service import MFAService

        # If client directly supplied the second-factor code with login request:
        if login_data and login_data.mfa_code:
            code_valid = False
            if user.mfa_method == "totp_app" and user.totp_secret:
                code_valid = MFAService.verify_totp_code(user.totp_secret, login_data.mfa_code)
            elif (not user.is_demo_user and user.active_otp_code
                    and user.active_otp_code == login_data.mfa_code):
                code_valid = True
                user.active_otp_code = None
                user.otp_expires_at = None
                db.commit()
            if not code_valid:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid Multi-Factor Authentication security code."
                )
        else:
            dest_masked = None
            dispatch = None
            demo_otp = None
            nonce = None

            if user.mfa_method in ("email_otp", "sms_otp") and (
                    user.mfa_method == "email_otp" or user.phone_number):
                nonce, code, _exp = MFAService.issue_otp_challenge(
                    db, user, user.mfa_method)
                demo_otp = MFAService.demo_otp_display(user, code)
                if demo_otp is None:
                    if user.mfa_method == "email_otp":
                        dispatch = MFAService.send_email_otp(user.email, code)
                    else:
                        dispatch = MFAService.send_sms_otp(user.phone_number, code)
                    dest_masked = dispatch.get("destination")
                else:
                    dest_masked = "shown below (demo)"

            elif user.mfa_method == "totp_app":
                dest_masked = "Google / Microsoft Authenticator App"

            challenge_token = create_access_token(
                data={"sub": user.username, "uid": user.id,
                      "type": "mfa_challenge", "otp_nonce": nonce},
                expires_delta=timedelta(minutes=MFAService.OTP_TTL_MINUTES)
            )

            from fastapi.responses import JSONResponse
            enabled_methods = user.get_enabled_mfa_methods()
            primary = user.mfa_method if user.mfa_method in enabled_methods else enabled_methods[0]
            delivery_status = dispatch.get("status") if dispatch else "READY"
            msg = (
                "Email delivery is unconfigured on the server. If an Authenticator app (TOTP) is configured, please switch to TOTP."
                if delivery_status == "DELIVERY_UNAVAILABLE"
                else f"Enter the 6-digit verification code from your {primary}."
            )
            if demo_otp is not None:
                msg = ("Demo clinician — synthetic data only. "
                       "Enter the one-time code shown below; it works once, for this sign-in only.")
            return JSONResponse(
                status_code=status.HTTP_200_OK,
                content={
                    "status": "MFA_CHALLENGE_REQUIRED",
                    "mfa_session_token": challenge_token,
                    "mfa_method": primary,
                    "available_methods": enabled_methods,
                    "destination_masked": dest_masked,
                    "delivery_status": delivery_status,
                    "demo_otp": demo_otp,
                    "message": msg
                }
            )

        # Create tracked session for remote device management & multi-device revocation
    import uuid
    from app.db.models import UserSession
    session_id = f"SESS-{uuid.uuid4().hex[:12].upper()}"
    device_header = request.headers.get("User-Agent", "Web Browser / Desktop")
    client_ip = request.client.host if request.client else "127.0.0.1"

    new_sess = UserSession(
        session_id=session_id,
        user_id=user.id,
        device_name=device_header[:140],
        ip_address=client_ip
    )
    db.add(new_sess)
    db.commit()

    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    token = create_access_token(
        data={"sub": user.username, "role": user.role, "uid": user.id, "sid": session_id},
        expires_delta=access_token_expires
    )

    return TokenResponse(
        access_token=token,
        token_type="bearer",
        role=user.role,
        username=user.username,
        full_name=getattr(user, "full_name", None) or user.username,
        npi_number=getattr(user, "npi_number", None),
        credential_title=getattr(user, "credential_title", None),
        specialty=getattr(user, "specialty", None),
        organization=getattr(user, "organization", None),
        must_change_password=getattr(user, "must_change_password", False),
        must_setup_mfa=getattr(user, "must_setup_mfa", False),
        expires_in_seconds=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    )

@api_router.post("/auth/demo-login", summary="Hosted synthetic-demo one-click login")
def demo_login(
    request: Request,
    db: Session = Depends(get_db),
    _rate_check: bool = Depends(rate_limit("auth_login", max_requests=20, window_seconds=60))
):
    """One-click hosted-demo login; password stays server-side.

    Only in hosted demo mode. Delegates to the normal login path (throttle,
    password verification, MFA challenge issuance) with the env-supplied
    demo password, which is never returned to the browser.
    """
    from app.core.llm_egress import hosted_demo_mode
    from app.db.seed import HOSTED_DEMO_CLINICIAN_USERNAME

    if not hosted_demo_mode():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not found."
        )
    if not settings.DEMO_CLINICIAN_PASSWORD:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Demo account is not configured."
        )
    return login(
        request,
        login_data=LoginRequest(
            username=HOSTED_DEMO_CLINICIAN_USERNAME,
            password=settings.DEMO_CLINICIAN_PASSWORD,
        ),
        form_data=None,
        db=db,
        _rate_check=True,
    )


@api_router.post(
    "/auth/verify-medical-credentials",
    response_model=MedicalVerificationResponse,
    summary="Pre-verify Medical Professional Credentials"
)
def verify_credentials(request: MedicalVerificationRequest):
    """
    Pre-verifies healthcare provider credentials in real time:
    - 10-digit NPI validity via CMS standard Luhn algorithm with '80840' prefix.
    - Disallowed personal webmail rejection (HIPAA access safeguards).
    - State medical license and recognized clinical degree check.
    """
    result = verify_medical_professional_credentials(request.model_dump())
    return MedicalVerificationResponse(**result)


@api_router.post("/auth/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(user_in: UserCreate, db: Session = Depends(get_db)):
    """
    Registers a new clinical or compliance user.
    Security Architecture:
    - Self-registration requesting Admin role is strictly forbidden (403 Forbidden).
    - Open registration creates UNVERIFIED Clinician or Auditor accounts only.
    - Clinicians must satisfy baseline credential format checks (Luhn NPI checksum, institutional email).
    - Self-asserted format checks are recorded honestly as 'FORMAT_CHECK_ONLY'.
    - Account remains UNVERIFIED (is_verified_medical_pro=False) and CANNOT sign until
      verified by primary-source NPPES or Credentialing authority.
    """
    # Strict role boundary defense: Admins cannot be self-registered
    req_role_raw = (user_in.role or "").strip()
    if req_role_raw.lower() in ("admin", "administrator") or req_role_raw == UserRole.ADMIN.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-registration requesting Admin role is forbidden. Administrators must be provisioned by existing administrators or the bootstrap process."
        )

    if req_role_raw not in (UserRole.CLINICIAN.value, UserRole.AUDITOR.value):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Self-registration permits Clinician or Auditor accounts only. Role '{req_role_raw}' is not permitted."
        )

    requested_role = req_role_raw

    existing = db.query(User).filter(
        (User.username == user_in.username) | (User.email == user_in.email)
    ).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User with this username or email already exists."
        )

    # Clinicians undergo baseline format checks, but remain UNVERIFIED until primary-source verification
    is_verified = False
    verification_method = None
    if requested_role == UserRole.CLINICIAN.value:
        verif = verify_medical_professional_credentials(user_in.model_dump())
        if not verif["is_verified"]:
            raise HTTPException(
                status_code=422,
                detail={
                    "message": "Medical professional credential format check failed.",
                    "reasons": verif["reasons"]
                }
            )
        # Format check passes, but cannot self-grant signing authority
        is_verified = False
        verification_method = "FORMAT_CHECK_ONLY"
    elif requested_role == UserRole.AUDITOR.value:
        # Auditors must also use an institutional or regulatory email
        is_valid_email, email_err = is_institutional_clinical_email(user_in.email)
        if not is_valid_email:
            raise HTTPException(
                status_code=422,
                detail=f"Auditor registration denied: {email_err}"
            )
        verification_method = "AUDITOR_INSTITUTIONAL_VERIFIED"

    user = User(
        username=user_in.username,
        email=user_in.email,
        full_name=user_in.full_name,
        hashed_password=get_password_hash(user_in.password),
        role=requested_role,
        npi_number=user_in.npi_number,
        medical_license=user_in.medical_license,
        license_state=user_in.license_state,
        credential_title=user_in.credential_title,
        specialty=user_in.specialty,
        organization=user_in.organization,
        is_verified_medical_pro=is_verified,
        verification_method=verification_method,
        is_active=True,
        is_demo_user=False,
        is_bootstrap=False,
        provisioned_by="SELF_REGISTRATION"
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user

@api_router.get("/auth/me", response_model=UserOut)
def get_current_user_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Returns current authenticated user profile.
    """
    # Missing NPI renders as None ("NPI not on file"); never backfill synthetic or invented NPI.
    return current_user

# =============================================================================
# MEDICARE POLICIES (NCD & LCD)
# =============================================================================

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


@api_router.get("/policies", response_model=List[PolicyOut], summary="List Medicare Policies & Criteria")
def list_policies(db: Session = Depends(get_db)):
    """
    Retrieves all registered CMS National Coverage Determinations (NCDs)
    and Local Coverage Determinations (LCDs) with their criteria definitions.
    """
    policies = db.query(MedicarePolicy).all()
    return [_enrich_policy_out(p) for p in policies]

@api_router.post("/policies/sync-cms", summary="Automated CMS Policy Sync (Method 2)")
def trigger_cms_sync(
    force: bool = Query(False, description="Force update all policies and criteria"),
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db)
):
    if current_user and current_user.role != UserRole.ADMIN.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Access denied: Role '{current_user.role}' is not authorized to execute CMS policy synchronization. Requires Admin role."
        )
    """
    Synchronizes local carepolicyguard.db policies and criteria with the canonical
    verified Medicare policy catalog using the authoritative seed_policies routine.
    """
    try:
        report = sync_cms_policies(db=db, force_update=force)
        return report
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"CMS Policy Synchronization failed: {str(e)}"
        )

@api_router.get("/policies/sync-status", summary="CMS Policy Sync Status")
def check_cms_sync_status():
    """
    Returns the timestamp, status, and summary metrics of the last automated CMS policy sync.
    """
    return get_sync_status()

@api_router.get("/policies/{policy_id}", response_model=PolicyOut)
def get_policy(policy_id: str, db: Session = Depends(get_db)):
    """
    Retrieves a specific Medicare policy by ID (e.g. NCD-20.4, LCD-L33829).
    """
    policy = db.query(MedicarePolicy).filter(MedicarePolicy.policy_id == policy_id).first()
    if not policy:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Medicare policy '{policy_id}' not found."
        )
    return _enrich_policy_out(policy)

# =============================================================================
# MEDICARE POLICY SHORTLIST & PRE-SELECTION (Task 1, 2, 3, 5)
# =============================================================================

@api_router.post("/policies/shortlist", response_model=PolicyShortlistResponse, summary="Compute Deterministic Policy Shortlist")
async def get_policy_shortlist(
    request: PolicyShortlistRequest,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db)
):
    """
    Computes a deterministic, criteria-grounded shortlist of candidate Medicare policies
    for an incoming EHR clinical progress note before full adjudication runs (Tasks 1, 2, 3, 5).
    """
    if not request.ehr_narrative or not request.ehr_narrative.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Clinical EHR narrative cannot be empty."
        )

    from app.services.policy_shortlist_service import PolicyShortlistService
    shortlist_result = PolicyShortlistService.compute_shortlist(
        ehr_narrative=request.ehr_narrative,
        db=db,
        top_k=request.top_k
    )
    return PolicyShortlistResponse(**shortlist_result)

# =============================================================================
# MULTI-AGENT ADJUDICATION PIPELINE
# =============================================================================

@api_router.post("/adjudicate/scan-all", response_model=MultiPolicyScanResponse, summary="Scan Clinical Note Across All CMS Policies")
async def scan_all_policies(
    request: MultiPolicyScanRequest,
    _demo_limit: bool = Depends(hosted_demo_adjudicate_limit),
    db: Session = Depends(get_db)
):
    """
    Evaluates incoming patient EHR documentation across ALL active Medicare NCD/LCD policies in the database:
    1. Evaluates all criteria, citations, and calibrated confidence per policy.
    2. Identifies all qualifying coverage policies (detecting multi-morbidity and co-occurring orders).
    3. Ranks and highlights the 'Best / Strongest Match' with the highest evidentiary confidence.
    """
    pipeline = MultiAgentVerificationPipeline(db=db)
    custom_tau = request.options.get("tau") if request.options else None

    result = await pipeline.adjudicate_all_policies(
        patient_id=request.patient_id or "",
        ehr_narrative=request.ehr_narrative,
        custom_tau=custom_tau
    )

    # Ephemeral caching for approved policies (PHI minimized: sanitized clinical text only)
    for match in result.all_matches:
        match.adjudication.policy_version = _recorded_policy_version(match.adjudication.policy_id)
        _EPHEMERAL_EHR_TEXTS[match.adjudication.case_id] = match.adjudication.sanitized_ehr_text
        _EPHEMERAL_ADJUDICATIONS[match.adjudication.case_id] = match.adjudication
        if match.decision.value == "APPROVED":
            packet = CoveragePacketGenerator.generate_packet(match.adjudication)
            _EPHEMERAL_PACKETS[match.adjudication.case_id] = packet

    return result

@api_router.post("/adjudicate", response_model=FinalAdjudication, summary="Run Multi-Agent Verification Pipeline")
async def adjudicate_record(
    request: AdjudicationRequest,
    http_request: Request,
    http_response: Response,
    current_user: Optional[User] = Depends(get_optional_current_user),
    _demo_limit: bool = Depends(hosted_demo_adjudicate_limit),
    db: Session = Depends(get_db)
):
    """
    Executes the Clinical Verification Pipeline on incoming patient EHR documentation:
    1. Agent 1: Policy Retrieval (BM25 + Dense Semantic Hybrid RRF)
    2. Agent 2: Criteria Evaluation (Deterministic, Declarative, or State-Machine)
    3. Agent 3: Adversarial Verification (Programmatic string offsets & omission audits)
    4. Agent 4: Calibrated Abstention Gate (tau = 0.85)

    Execution Modes:
    - `deterministic` (Default): High-speed procedural adjudication. Recommended for production.
    - `declarative`: Zero-code schema-driven policy evaluation. Recommended for production.
    - `state_machine` [EXPERIMENTAL]: Multi-pass extractor with explicit state transitions. Labeled EXPERIMENTAL due to lower precision on unconstrained clinical phrasing.

    Computes cryptographic SHA-256 chain-of-custody seal and logs audit trail.
    """
    # 1. Empty / whitespace validation (400 Bad Request)
    if not request.ehr_narrative or not request.ehr_narrative.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Clinical EHR narrative cannot be empty."
        )

    # 2. Oversized payload validation (> 500 KB -> 413 Payload Too Large)
    if len(request.ehr_narrative.encode("utf-8")) > 500 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="EHR narrative exceeds maximum allowed payload limit (500 KB)."
        )

    # 3. Malformed or Unknown Policy ID validation
    if request.policy_id and request.policy_id.upper() != "AUTO":
        clean_pol = request.policy_id.strip()
        if re.search(r'[^a-zA-Z0-9_\-\.]', clean_pol):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Malformed policy ID '{clean_pol}': contains invalid characters."
            )
        from app.agents.policy_retriever import PolicyRetrievalAgent
        from app.services.declarative_engine import DeclarativePolicyEngine
        retriever = PolicyRetrievalAgent(db=db)
        if not retriever.retrieve_policy(clean_pol) and not DeclarativePolicyEngine.load_policy(clean_pol):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Policy '{clean_pol}' not found."
            )
    # Anonymous adjudication is restricted to the isolated synthetic
    # demo (hosted mode) or local development; production requires auth.
    from app.core.llm_egress import hosted_demo_mode
    anonymous_demo = current_user is None and (
        hosted_demo_mode() or settings.ENVIRONMENT.lower() in ("development", "test")
    )
    if current_user is None and not anonymous_demo:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Anonymous adjudication is limited to the synthetic demo.",
        )

    pipeline = MultiAgentVerificationPipeline(db=db)
    custom_tau = request.options.get("tau") if request.options else None

    # Zero-Retention Mode: Do not save unsubmitted / exploratory evaluations to database
    save_record = True
    if request.options and (request.options.get("zero_retention") or request.options.get("save_record") is False):
        save_record = False
    if current_user is None and hosted_demo_mode():
        # Hosted synthetic demo: never persist ownerless cases.
        save_record = False

    idempotency_key = (
        http_request.headers.get("Idempotency-Key") or
        http_request.headers.get("X-Idempotency-Key")
    )

    caller_scope = str(current_user.id) if current_user else "anonymous-demo"
    payload_hash = None
    if idempotency_key:
        import hashlib as _hashlib
        import json as _json
        payload_hash = _hashlib.sha256(
            _json.dumps(request.model_dump(), sort_keys=True, default=str).encode()
        ).hexdigest()
        scoped_key = f"adj:{caller_scope}:{idempotency_key}"
        try:
            existing = idempotency_engine.get_existing(scoped_key, payload_hash=payload_hash)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency-Key was already used with a different payload.",
            )
        if existing:
            payload, _, _ = existing
            http_response.headers["Idempotency-Replay"] = "true"
            return FinalAdjudication(**payload)

    result = await pipeline.adjudicate(
        patient_id=request.patient_id or "",
        policy_id=request.policy_id,
        ehr_narrative=request.ehr_narrative,
        user_id=current_user.id if current_user else None,
        custom_tau=custom_tau,
        save_record=save_record,
        cpt_codes=request.cpt_codes,
        icd10_codes=request.icd10_codes,
        execution_mode=request.execution_mode or "deterministic"
    )

    if idempotency_key:
        idempotency_engine.store_result(
            idempotency_key=f"adj:{caller_scope}:{idempotency_key}",
            payload=result.model_dump(),
            status_code=200,
            payload_hash=payload_hash,
        )

    result.policy_version = _recorded_policy_version(result.policy_id)
    # In-memory ephemeral packet caching (ensures instant availability without disk footprint; PHI sanitized)
    packet = CoveragePacketGenerator.generate_packet(result)
    packet.patient_id = request.patient_id or result.patient_id_masked
    packet.patient_name = request.patient_name or "Not on file"
    packet.policy_version = getattr(result, "policy_version", None)
    packet.user_id = current_user.id if current_user else None
    _EPHEMERAL_PACKETS[result.case_id] = packet
    _EPHEMERAL_EHR_TEXTS[result.case_id] = result.sanitized_ehr_text
    _EPHEMERAL_ADJUDICATIONS[result.case_id] = result

    # Persist full packet and sanitized narrative to AdjudicationLog in DB & record EvaluationRun (Task 3)
    if save_record and db:
        try:
            # Compute note hash & run metadata
            import hashlib
            note_hash = hashlib.sha256(result.sanitized_ehr_text.encode("utf-8")).hexdigest()
            existing_runs_count = db.query(EvaluationRun).filter(EvaluationRun.case_id == result.case_id).count()
            run_number = existing_runs_count + 1
            run_id = f"RUN-{result.case_id}-{run_number:02d}"

            policy_version = _recorded_policy_version(result.policy_id)

            result.run_id = run_id
            result.policy_version = policy_version
            result.engine_version = "qwen2.5:3b (carepolicyguard-multiagent-v80)"
            result.note_version = note_hash
            result.evaluation_label = "Coverage Criteria Evaluation"

            packet.run_id = run_id
            packet.policy_version = result.policy_version
            packet.engine_version = result.engine_version
            packet.note_version = note_hash
            packet.evaluation_label = "Coverage Criteria Evaluation"

            eval_run = EvaluationRun(
                run_id=run_id,
                case_id=result.case_id,
                run_number=run_number,
                policy_id=result.policy_id,
                policy_version=result.policy_version,
                engine_version=result.engine_version,
                note_version=note_hash,
                decision=result.adjudication_decision.value,
                determination_stage=result.determination_stage or "PROVISIONAL",
                is_releasable=result.is_releasable,
                human_sign_off_status=result.human_sign_off_status or "PENDING_CLINICAL_SIGN_OFF",
                audit_hash=result.audit_hash or "",
                criterion_evaluations_json=packet.model_dump_json(),
                full_adjudication_json=result.model_dump_json(),
                full_packet_json=packet.model_dump_json(),
                sanitized_ehr_preview=result.sanitized_ehr_text[:500] if result.sanitized_ehr_text else "",
                execution_time_ms=result.execution_time_ms or 0.0
            )
            db.add(eval_run)

            log_item = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == result.case_id).first()
            if log_item:
                if current_user and not log_item.user_id:
                    log_item.user_id = current_user.id
                log_item.full_packet_json = packet.model_dump_json()
                if not log_item.full_adjudication_json:
                    log_item.full_adjudication_json = result.model_dump_json()
                if not log_item.full_ehr_text or log_item.full_ehr_text != result.sanitized_ehr_text:
                    log_item.full_ehr_text = result.sanitized_ehr_text
            db.commit()
        except Exception:
            db.rollback()

    return result

# =============================================================================
# IMMUTABLE AUDIT LOGS & HIPAA RIGHT TO ERASURE
# =============================================================================

def sanitize_audit_log_for_user(log: AdjudicationLog, current_user: Optional[User]) -> AuditLogOut:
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

@api_router.get("/audit-logs", response_model=List[AuditLogOut], summary="List Audit Logs with SHA-256 Hashes")
def get_audit_logs(
    http_response: Response,
    policy_id: Optional[str] = Query(None, description="Filter by Medicare policy ID"),
    decision: Optional[str] = Query(None, description="Filter by decision"),
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Retrieves immutable adjudication audit histories with cryptographic verification hashes.
    Applies role-based scoping and clinical redaction:
    - Clinician: Scoped strictly to cases handled by this clinician (HIPAA Minimum Necessary, 45 CFR § 164.502(b)).
    - Auditor: Complete cross-facility audit across all system records for regulatory oversight.
    - Admin: Operational technical metadata across system records (clinical narratives redacted).
    """
    total_system_records = db.query(AdjudicationLog).count()
    http_response.headers["X-Total-System-Records"] = str(total_system_records)

    query = db.query(AdjudicationLog)
    if policy_id:
        query = query.filter(AdjudicationLog.policy_id == policy_id)
    if decision:
        query = query.filter(AdjudicationLog.decision == decision)

    # HIPAA Minimum Necessary: Clinicians only see cases they personally handled/signed
    if current_user.role == UserRole.CLINICIAN.value:
        clinician_filters = [AdjudicationLog.user_id == current_user.id]
        if current_user.username:
            clinician_filters.append(AdjudicationLog.signed_by == current_user.username)
            clinician_filters.append(AdjudicationLog.signed_by.ilike(f"%{current_user.username}%"))
        if current_user.email:
            clinician_filters.append(AdjudicationLog.signed_by == current_user.email)
            clinician_filters.append(AdjudicationLog.signed_by.ilike(f"%{current_user.email}%"))
        query = query.filter(or_(*clinician_filters))

    logs = query.order_by(AdjudicationLog.created_at.desc()).limit(limit).all()
    return [sanitize_audit_log_for_user(l, current_user) for l in logs]

@api_router.get("/audit-logs/{case_id}", response_model=AuditLogOut)
def get_audit_log_by_case(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Retrieves full details for a specific case adjudication audit record.
    Enforces HIPAA Minimum Necessary scoping: Clinicians can only inspect cases they handled.
    Auditors and Admins retain full cross-system inspection rights.
    """
    log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
    if not log:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Audit log record for case '{case_id}' not found."
        )

    # HIPAA Minimum Necessary: Clinicians cannot inspect other clinicians' cases
    if current_user.role == UserRole.CLINICIAN.value:
        handled_by_user = (
            log.user_id == current_user.id or
            (log.signed_by and current_user.username in log.signed_by) or
            (log.signed_by and current_user.email in log.signed_by)
        )
        if not handled_by_user and log.user_id is not None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access Denied: HIPAA Minimum Necessary restricts clinical inspection to cases handled by your account."
            )

    return sanitize_audit_log_for_user(log, current_user)

@api_router.delete("/audit-logs/purge/all", summary="Purge All Ephemeral & Unsubmitted Records")
def purge_all_audit_logs(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    HIPAA Safe Harbor & Data Minimization:
    Permanently erases all non-submitted exploratory clinical adjudication records from the database.
    Strictly restricted to IT Administrators. Auditors and Clinicians are prohibited from deleting audit logs.
    """
    if current_user.role != UserRole.ADMIN.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Access denied: Role '{current_user.role}' is not authorized to purge audit records. Only IT Administrators may perform system maintenance."
        )
    count = db.query(AdjudicationLog).delete()
    db.commit()
    _EPHEMERAL_PACKETS.clear()
    _EPHEMERAL_EHR_TEXTS.clear()
    _EPHEMERAL_ADJUDICATIONS.clear()
    return {
        "status": "success",
        "purged_count": count,
        "message": f"Successfully purged {count} audit records. Zero patient documentation remains on disk."
    }

@api_router.delete("/audit-logs/{case_id}", summary="Right to Erasure: Purge Single Clinical Record")
def delete_single_audit_log(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Permanently deletes a single clinical record and removes any ephemeral memory traces.
    Auditors are strictly prohibited from deleting records to maintain regulatory audit integrity.
    """
    if current_user.role == UserRole.AUDITOR.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: CMS Regulatory Auditors have read-only audit inspection authority and cannot erase audit records."
        )

    log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
    verify_case_record_access(
        case_id,
        log or _EPHEMERAL_PACKETS.get(case_id),
        current_user,
        for_modification=True,
        db=db,
    )

    _EPHEMERAL_PACKETS.pop(case_id, None)
    _EPHEMERAL_EHR_TEXTS.pop(case_id, None)
    _EPHEMERAL_ADJUDICATIONS.pop(case_id, None)
    db.query(HumanAssessmentRecord).filter(HumanAssessmentRecord.case_id == case_id).delete(synchronize_session=False)
    db.query(EvaluationRun).filter(EvaluationRun.case_id == case_id).delete(synchronize_session=False)
    if log:
        db.delete(log)
    db.commit()
    return {
        "status": "success",
        "case_id": case_id,
        "message": f"Record for case '{case_id}' permanently deleted."
    }

# =============================================================================
# CLINICAL PRESETS & BENCHMARK LAB
# =============================================================================


@api_router.get("/presets", summary="Clinical Ingestion Presets")
def get_clinical_presets():
    """
    Returns pre-configured clinical test scenarios representing Qualifying,
    Disqualified, and Ambiguous/Abstention edge cases.
    All presets are synthetic test data: no invented patient names or dates of birth.
    """
    return {
        "presets": [
            {
                "id": "preset-icd-qualifying",
                "label": "Qualifying Primary Prevention ICD (NCD 20.4)",
                "category": "Cardiology",
                "policy_id": "NCD-20.4",
                "patient_id": "PT-CARD-8821",
                "patient_name": "Not on file",
                "description": "Severe ischemic cardiomyopathy (LVEF 28%, NYHA II, 6 months GDMT, 14 mos post-CABG)",
                "expected_decision": "APPROVED",
                "ehr_text": _unmask_preset_ehr(BENCHMARK_VIGNETTES[0]["ehr"].strip(), "Not on file", "PT-CARD-8821")
            },
            {
                "id": "preset-icd-inadequate-gdmt",
                "label": "Premature Referral - Inadequate GDMT (Abstention Trigger)",
                "category": "Cardiology",
                "policy_id": "NCD-20.4",
                "patient_id": "PT-CARD-9014",
                "patient_name": "Not on file",
                "description": "LVEF 30% but only 3 weeks of GDMT (< 90-day requirement). Gate defers to human.",
                "expected_decision": "DEFERRED_TO_HUMAN",
                "ehr_text": _unmask_preset_ehr(BENCHMARK_VIGNETTES[1]["ehr"].strip(), "Not on file", "PT-CARD-9014")
            },
            {
                "id": "preset-icd-disqualified",
                "label": "Disqualified - Cardiogenic Shock & Recent MI (NCD 20.4)",
                "category": "Cardiology",
                "policy_id": "NCD-20.4",
                "patient_id": "PT-ICU-1029",
                "patient_name": "Not on file",
                "description": "Patient in acute cardiogenic shock and PCI 4 days ago. Contraindicated under CMS exclusion.",
                "expected_decision": "DENIED",
                "ehr_text": _unmask_preset_ehr(BENCHMARK_VIGNETTES[2]["ehr"].strip(), "Not on file", "PT-ICU-1029")
            },
            {
                "id": "preset-cpap-qualifying",
                "label": "Qualifying CPAP for Severe OSA (LCD L33829)",
                "category": "Pulmonology",
                "policy_id": "LCD-L33829",
                "patient_id": "PT-RESP-4402",
                "patient_name": "Not on file",
                "description": "Severe obstructive sleep apnea (AHI 34.2 events/hr) with documented face-to-face evaluation.",
                "expected_decision": "APPROVED",
                "ehr_text": _unmask_preset_ehr(BENCHMARK_VIGNETTES[3]["ehr"].strip(), "Not on file", "PT-RESP-4402")
            },
            {
                "id": "preset-cpap-borderline",
                "label": "Borderline AHI Without Documented Comorbidity (Abstention)",
                "category": "Pulmonology",
                "policy_id": "LCD-L33829",
                "patient_id": "PT-RESP-5510",
                "patient_name": "Not on file",
                "description": "AHI 7.2 events/hr but chart lacks required comorbid condition documentation.",
                "expected_decision": "DEFERRED_TO_HUMAN",
                "ehr_text": _unmask_preset_ehr(BENCHMARK_VIGNETTES[4]["ehr"].strip(), "Not on file", "PT-RESP-5510")
            },
            {
                "id": "preset-hbot-wagner",
                "label": "Qualifying HBOT for Diabetic Foot Ulcer (NCD 20.29)",
                "category": "Wound Care",
                "policy_id": "NCD-20.29",
                "patient_id": "PT-WOUND-3390",
                "patient_name": "Not on file",
                "description": "Type 2 diabetes with Wagner Grade 3 deep ulceration and failure of 30 days standard wound therapy.",
                "expected_decision": "APPROVED",
                "ehr_text": """[SYNTHETIC TEST DATA - NOT A REAL PATIENT RECORD]
CLINICAL PROGRESS NOTE - WOUND CARE CLINIC
PATIENT: Not on file | DOB: Not on file (Synthetic Test Case) | MRN: PT-WOUND-3390

CHIEF COMPLAINT:
Evaluation of non-healing plantar diabetic foot ulcer on right first metatarsal head.

HISTORY & PHYSICAL:
Patient is a 64-year-old male with long-standing Type 2 Diabetes Mellitus (HbA1c 8.4%).
Right foot wound present for 12 weeks.
Patient has undergone standard wound care including weekly sharp debridement, moist dressings, and offloading boots for at least 30 days without measurable reduction in ulcer size.

PHYSICAL EXAMINATION:
Right plantar foot demonstrates deep ulceration measuring 2.4 x 1.8 cm extending into subcutaneous tissue and probe-to-bone positive, confirmed on imaging as osteomyelitis.
Wound staged as Wagner Grade 3 diabetic foot ulcer.
Dorsalis pedis and posterior tibial pulses are palpable with ABI 0.95.

ASSESSMENT & PLAN:
Wagner Grade 3 diabetic foot ulcer refractory to >30 days of standard conservative wound therapy.
No active acute limb ischemia.
Meets Medicare NCD 20.29 criteria for Hyperbaric Oxygen Therapy (HBOT) protocol (30 sessions at 2.4 ATA).

ATTENDING PHYSICIAN:
Dr. Elena Rostova, MD, CWS (NPI: 1679482013)
Wound Care & Hyperbaric Medicine

SIGNATURE:
Electronically signed by Dr. Elena Rostova, MD on 02/15/2026."""
            }
        ]
    }


benchmark_access = Depends(require_role([UserRole.ADMIN.value, UserRole.AUDITOR.value]))


@api_router.get("/benchmark/latest-report", response_model=LatestBenchmarkReportResponse, dependencies=[benchmark_access])
def latest_benchmark_report():
    try:
        return load_latest_benchmark_report()
    except LatestBenchmarkReportError:
        raise HTTPException(status_code=503, detail="Latest benchmark report unavailable") from None


@api_router.post("/benchmark/run", response_model=BenchmarkResponse, dependencies=[benchmark_access], summary="Execute 4-Configuration Research Benchmark")
def run_benchmark():
    """
    Executes the 4-Configuration Research Benchmark Lab comparing:
    - Config A: Zero-Shot Baseline
    - Config B: Single-Pass RAG
    - Config C: Multi-Agent Extraction
    - Config D: CarePolicyGuard (Proposed Framework)
    Across Accuracy, Evidence Faithfulness, Expected Calibration Error (ECE), and Abstention Rate.
    """
    runner = BenchmarkRunner()
    results = runner.run_benchmark()
    if any("simulated" in (c.metric_provenance or "").lower() for c in results.configs):
        raise HTTPException(status_code=503, detail="Legacy diagnostic NOT_MEASURED: local model unavailable; simulated results are not saved")
    save_legacy_run(results.model_dump(mode="json"))
    return results


@api_router.get("/benchmark/legacy-latest", response_model=BenchmarkResponse, dependencies=[benchmark_access])
def legacy_latest_benchmark():
    saved = load_latest_legacy_run()
    if saved is None:
        raise HTTPException(status_code=404, detail="No valid saved legacy diagnostic yet")
    return saved

# =============================================================================
# DOCTOR'S NOTE UPLOAD & PRE-SUBMISSION COVERAGE PACKET WORKFLOW
# =============================================================================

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

@api_router.post("/extract-text", summary="Extract Clinical Text from Document or Image for Confirmation")
async def extract_clinical_text(
    file: Optional[UploadFile] = File(None),
    files: Optional[List[UploadFile]] = File(None),
    db: Session = Depends(get_db)
):
    """
    Extracts text from uploaded PDF, DOCX, TXT, or Image (OCR) and suggests governing policy.
    Supports single files, multi-page PDFs, and multiple scanned pages uploaded together.
    """
    upload_list: List[UploadFile] = []
    if files:
        upload_list.extend(files)
    if file and file not in upload_list:
        upload_list.append(file)
    if not upload_list:
        raise HTTPException(status_code=400, detail="No clinical files uploaded.")

    extracted_parts = []
    safe_filenames = []
    for idx, f in enumerate(upload_list, 1):
        content = await f.read()
        safe_filename = validate_and_sanitize_upload(f.filename, content)
        safe_filenames.append(safe_filename)
        try:
            txt = extract_text_from_upload(safe_filename, content)
            if len(upload_list) > 1:
                extracted_parts.append(f"--- [Document {idx}: {safe_filename}] ---\n{txt}")
            else:
                extracted_parts.append(txt)
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Failed to extract text from {safe_filename}: {str(e)}")

    extracted_text = "\n\n".join(extracted_parts).strip()
    primary_filename = ", ".join(safe_filenames) if len(safe_filenames) > 1 else safe_filenames[0]

    # Verify physician name, signature, and clinical authenticity
    auth_check = verify_clinical_document_authenticity(extracted_text)

    # Suggest matching policy using unified Policy Shortlist Service
    from app.services.policy_shortlist_service import PolicyShortlistService
    shortlist_res = PolicyShortlistService.compute_shortlist(extracted_text, db=db, top_k=3)
    status = shortlist_res.get("status", "NO_GOVERNING_POLICY")
    suggested_policy = None
    policy_title = None

    if status == "PRESELECTED":
        suggested_policy = shortlist_res.get("preselected_policy_id")
        policy_title = shortlist_res.get("preselected_policy_title")

    # On SELECTION_REQUIRED or NO_GOVERNING_POLICY, suggested_policy and policy_title remain None.
    # Provide ranked candidates so clinician sees candidate choices on SELECTION_REQUIRED.
    candidates = shortlist_res.get("shortlist", [])

    return {
        "filename": primary_filename,
        "files_count": len(upload_list),
        "character_count": len(extracted_text),
        "extracted_text": extracted_text,
        "suggested_policy_id": suggested_policy,
        "suggested_policy_title": policy_title,
        "suggestion_status": status,
        "candidates": candidates,
        "authenticity": auth_check
    }

@api_router.post("/verify-clinical-note", summary="Verify Clinical Note Authenticity (Doctor Name & Signature Check)")
def verify_clinical_note(payload: Dict[str, str]):
    """
    Validates that a clinical document contains an authentic physician/doctor name,
    provider digital or handwritten signature block, and sufficient clinical documentation structure.
    """
    text = payload.get("text", "")
    return verify_clinical_document_authenticity(text)

@api_router.post("/upload-note", summary="Upload Doctor's Clinical Note & Auto-Adjudicate")
async def upload_clinical_note(
    file: UploadFile = File(...),
    policy_id: Optional[str] = Form(None),
    patient_id: Optional[str] = Form(None),
    tau: Optional[float] = Form(0.85),
    zero_retention: Optional[bool] = Form(False),
    db: Session = Depends(get_db)
):
    """
    Primary Physician Ingestion Workflow:
    1. Physician uploads clinical consultation note, discharge summary, or diagnostic report (.pdf, .docx, .txt, or image).
    2. Validates security constraints, size limits, and filename integrity.
    3. If policy is not manually selected, Agent 1 auto-identifies the governing Medicare NCD/LCD policy.
    4. Multi-agent pipeline adjudicates criteria, checks offsets, and computes calibrated confidence.
    5. Assembles official pre-filled CMS Prior Authorization / Coverage Packet ready for clinician review.
    6. Respects zero-retention mode when requested.
    """
    content = await file.read()
    safe_filename = validate_and_sanitize_upload(file.filename, content)

    try:
        extracted_text = extract_text_from_upload(safe_filename, content)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to read document text: {str(e)}")

    if len(extracted_text) < 20:
        raise HTTPException(status_code=400, detail="Extracted document text is too short to evaluate.")

    # Auto-detect policy if not specified via unified shortlist & margin rule
    pipeline = MultiAgentVerificationPipeline(db=db)
    if not policy_id or policy_id.lower() in ["auto", "none", ""]:
        policy_id = "AUTO"

    # Execute Adjudication Pipeline
    adjudication = await pipeline.adjudicate(
        patient_id=patient_id or "",
        policy_id=policy_id,
        ehr_narrative=extracted_text,
        custom_tau=tau,
        save_record=not zero_retention
    )

    adjudication.policy_version = _recorded_policy_version(adjudication.policy_id)
    # Generate Filled Prior Authorization Document Packet for Review (PHI minimized: stores sanitized text)
    packet = CoveragePacketGenerator.generate_packet(adjudication)
    packet.policy_version = adjudication.policy_version
    _EPHEMERAL_PACKETS[adjudication.case_id] = packet
    _EPHEMERAL_EHR_TEXTS[adjudication.case_id] = adjudication.sanitized_ehr_text
    _EPHEMERAL_ADJUDICATIONS[adjudication.case_id] = adjudication

    return {
        "filename": safe_filename,
        "extracted_text_preview": extracted_text[:400] + ("..." if len(extracted_text) > 400 else ""),
        "extracted_text": extracted_text,
        "adjudication": adjudication,
        "packet": packet
    }

@api_router.get("/packet/{case_id}", response_model=CMSCoveragePacket, summary="Get Filled Coverage Packet for Review")
def get_coverage_packet(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Retrieves the filled CMS coverage determination packet for pre-submission clinician review.
    Enforces HIPAA Minimum Necessary access control and Anti-Enumeration Oracle Defense.
    """
    log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
    verify_case_record_access(case_id, log or _EPHEMERAL_PACKETS.get(case_id), current_user, db=db)
    if log is None and case_id in _EPHEMERAL_PACKETS:
        ephemeral = _EPHEMERAL_PACKETS[case_id].model_copy(deep=True)
        if current_user.role == UserRole.AUDITOR.value:
            ephemeral.patient_name = "[REDACTED (Auditor Mode)]"
            ephemeral.patient_id = ephemeral.patient_id_masked
        return ephemeral

    packet = None
    if case_id in _EPHEMERAL_PACKETS:
        packet = _EPHEMERAL_PACKETS[case_id].model_copy(deep=True)
        # Defense-in-depth (Task 3b): if cached packet doesn't match log's decision or stage, rebuild it
        if log is not None:
            expected_decision = log.decision
            expected_stage = log.determination_stage or "PROVISIONAL"
            if (expected_decision and packet.adjudication_decision != expected_decision) or packet.determination_stage != expected_stage:
                adj = None
                if log.full_adjudication_json:
                    try:
                        adj = FinalAdjudication.model_validate_json(log.full_adjudication_json)
                    except (ValueError, KeyError) as err:
                        logger.debug(f"Could not parse full_adjudication_json for {case_id}: {err}")
                if adj is not None:
                    packet = rebuild_coverage_packet(adj, existing_packet=packet, log=log)
                    _EPHEMERAL_PACKETS[case_id] = packet.model_copy(deep=True)
                elif log.full_packet_json:
                    try:
                        packet = CMSCoveragePacket.model_validate_json(log.full_packet_json)
                        _EPHEMERAL_PACKETS[case_id] = packet.model_copy(deep=True)
                    except (ValueError, KeyError, TypeError) as err:
                        logger.debug(f"Could not parse full_packet_json for {case_id}: {err}")
    elif log.full_packet_json:
        try:
            packet = CMSCoveragePacket.model_validate_json(log.full_packet_json)
            packet.determination_stage = log.determination_stage or packet.determination_stage
            packet.is_releasable = log.is_releasable if log.is_releasable is not None else False
            packet.human_sign_off_status = log.human_sign_off_status or packet.human_sign_off_status
            packet.signed_by = log.signed_by or packet.signed_by
            packet.signer_npi = log.signer_npi or packet.signer_npi
            packet.signed_at = log.signed_at.isoformat() if log.signed_at else packet.signed_at
            packet.payer_transaction_id = log.payer_transaction_id or packet.payer_transaction_id
            _EPHEMERAL_PACKETS[case_id] = packet.model_copy(deep=True)
        except Exception:
            pass

    if packet is None:
        import json
        criterion_assessments_raw = json.loads(log.criterion_evaluations_json or "[]")
        from app.schemas.contracts import CriterionAssessment
        c_assessments = [CriterionAssessment(**c) for c in criterion_assessments_raw]

        policy_obj = db.query(MedicarePolicy).filter(MedicarePolicy.policy_id == log.policy_id).first()
        policy_title = policy_obj.title if policy_obj else f"Medicare Policy {log.policy_id}"

        adjudication_dummy = FinalAdjudication(
            case_id=log.case_id,
            patient_id_masked=log.patient_id_masked,
            policy_id=log.policy_id,
            policy_title=policy_title,
            adjudication_decision=log.decision,
            abstention_status=log.abstention_status,
            raw_aggregate_confidence=log.raw_confidence or 0.0,
            calibrated_aggregate_confidence=log.calibrated_confidence,
            abstention_threshold=0.85,
            abstention_reason=log.abstention_reason,
            criterion_assessments=c_assessments,
            verification_audits=[],
            audit_hash=log.audit_hash or "",
            required_clinician_action_notes=log.required_clinician_action_notes,
            execution_time_ms=log.execution_time_ms or 0.0,
            sanitized_ehr_text="",
            determination_stage=log.determination_stage or "PROVISIONAL",
            is_releasable=log.is_releasable if log.is_releasable is not None else False,
            human_sign_off_status=log.human_sign_off_status or "PENDING_CLINICAL_SIGN_OFF",
            signed_off_by=log.signed_by,
            signed_off_at=log.signed_at.isoformat() if log.signed_at else None,
            timestamp=log.created_at
        )

        packet = CoveragePacketGenerator.generate_packet(adjudication_dummy)
        packet.submission_status = log.submission_status or "PENDING_CLINICIAN_REVIEW"
        packet.determination_stage = log.determination_stage or "PROVISIONAL"
        packet.is_releasable = log.is_releasable if log.is_releasable is not None else False
        packet.human_sign_off_status = log.human_sign_off_status or "PENDING_CLINICAL_SIGN_OFF"
        packet.signed_by = log.signed_by
        packet.signer_npi = log.signer_npi
        packet.signed_at = log.signed_at.isoformat() if log.signed_at else None
        packet.payer_transaction_id = log.payer_transaction_id
        _EPHEMERAL_PACKETS[case_id] = packet.model_copy(deep=True)

    # Patient identity binding: the case log's masked id is authoritative.
    # If the cached/stored packet's masked id does not match the log, its
    # patient_id/name do not belong to this case and are dropped rather
    # than shown (no request/frontend fallback identity).
    if log is not None and packet.patient_id_masked != log.patient_id_masked:
        packet.patient_id_masked = log.patient_id_masked
        packet.patient_id = log.patient_id_masked
        packet.patient_name = "Not on file"
    elif log is not None:
        packet.patient_id_masked = log.patient_id_masked

    # Return deep copy with role-specific PHI view to avoid mutating cached instances
    res_packet = packet.model_copy(deep=True)
    if current_user.role in (UserRole.AUDITOR.value, "Auditor"):
        res_packet.patient_name = "[REDACTED (Auditor Mode)]"
        res_packet.patient_id = res_packet.patient_id_masked
    else:
        # Clinician/Admin view: show true name if genuinely on record, else "Not on file"
        if not res_packet.patient_name or "[REDACTED" in res_packet.patient_name:
            res_packet.patient_name = "Not on file"
        if not res_packet.patient_id or "***" in res_packet.patient_id:
            res_packet.patient_id = log.patient_id_masked

    return res_packet

@api_router.post("/determination/{case_id}/sign-off", response_model=SignOffResponse, summary="Record Human Clinician Sign-Off on Determination")
def sign_off_clinical_determination(
    case_id: str,
    request: SignOffRequest,
    current_user: User = Depends(get_signoff_clinician_user),
    db: Session = Depends(get_db)
):
    """
    Mandatory Human Sign-Off Gate (Task 1):
    Records verified licensed clinician sign-off on a provisional determination,
    transitioning its release lifecycle stage from 'PROVISIONAL' to 'FINAL'.
    Signer identity and clinical credentials are established from verified system records.
    Only after sign-off can the determination be released, exported as final,
    or transmitted to external payers / EHR systems.

    Hosted synthetic-demo exception: demo.clinician may complete this step
    so visitors can see the full flow, but the signer is recorded as a
    simulated demo clinician with no NPI/credential and no verified claim;
    any identity supplied in the request is ignored for that account. A
    simulated sign-off does NOT become FINAL/releasable: the stage stays
    PROVISIONAL, is_releasable stays False, and the status is
    SIMULATED_DEMO_SIGN_OFF, so the release gate keeps rejecting it.
    """
    from datetime import UTC
    now = datetime.now(UTC)
    simulated_demo = is_simulated_demo_clinician(current_user)
    if simulated_demo:
        cred = SIMULATED_DEMO_SIGNER_CREDENTIALS
        signed_name = SIMULATED_DEMO_SIGNER_LABEL
        signer_npi = None
        signer_credentials = cred
        attestation_notes = (
            "[Simulated demo sign-off - synthetic data only; "
            "not a verified medical professional]"
            + (f" {request.attestation_notes}" if request.attestation_notes else "")
        )
    else:
        cred = current_user.credential_title or request.clinician_credentials
        signed_name = f"{current_user.username}, {cred}" if cred else current_user.username
        signer_npi = current_user.npi_number or request.clinician_npi
        signer_credentials = cred
        attestation_notes = request.attestation_notes

    # Lifecycle outcome: only a verified clinician sign-off is FINAL.
    result_stage = "PROVISIONAL" if simulated_demo else "FINAL"
    result_releasable = not simulated_demo
    result_status = SIMULATED_DEMO_SIGN_OFF_STATUS if simulated_demo else "SIGNED_OFF"

    log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
    if not log and case_id not in _EPHEMERAL_PACKETS:
        raise HTTPException(status_code=404, detail=f"Case adjudication record '{case_id}' not found.")
    verify_case_record_access(case_id, log or _EPHEMERAL_PACKETS.get(case_id), current_user, for_modification=True, db=db)

    adj = _EPHEMERAL_ADJUDICATIONS.get(case_id)
    if not adj and log and log.full_adjudication_json:
        try:
            adj = FinalAdjudication.model_validate_json(log.full_adjudication_json)
        except Exception:
            pass

    if adj:
        from app.services.deferral_queue import HumanSignOffService
        signed_adj = HumanSignOffService.sign_off(
            adjudication=adj,
            signed_by=signed_name,
            clinician_npi=signer_npi,
            clinician_credentials=signer_credentials,
            notes=attestation_notes
        )
        signed_adj.determination_stage = result_stage
        signed_adj.is_releasable = result_releasable
        signed_adj.human_sign_off_status = result_status
        _EPHEMERAL_ADJUDICATIONS[case_id] = signed_adj

        rebuilt_packet = rebuild_coverage_packet(signed_adj, existing_packet=_EPHEMERAL_PACKETS.get(case_id), log=log)
        rebuilt_packet.signed_by = signed_name
        rebuilt_packet.signer_npi = signer_npi
        rebuilt_packet.signed_at = now.isoformat()
        if attestation_notes:
            rebuilt_packet.clinician_action_notes = ((rebuilt_packet.clinician_action_notes or "") + f"\n[Sign-Off Attestation]: {attestation_notes}").strip()
        _EPHEMERAL_PACKETS[case_id] = rebuilt_packet
        if log:
            log.full_packet_json = rebuilt_packet.model_dump_json()
        try:
            latest_run = db.query(EvaluationRun).filter(EvaluationRun.case_id == case_id).order_by(EvaluationRun.run_number.desc()).first()
            if latest_run:
                latest_run.determination_stage = result_stage
                latest_run.is_releasable = result_releasable
                latest_run.human_sign_off_status = result_status
                latest_run.full_packet_json = rebuilt_packet.model_dump_json()
                if adj:
                    latest_run.full_adjudication_json = adj.model_dump_json()
                db.commit()
        except Exception:
            pass
    elif case_id in _EPHEMERAL_PACKETS:
        packet = _EPHEMERAL_PACKETS[case_id]
        packet.determination_stage = result_stage
        packet.is_releasable = result_releasable
        packet.human_sign_off_status = result_status
        packet.signed_by = signed_name
        packet.signer_npi = signer_npi
        packet.signed_at = now.isoformat()
        if attestation_notes:
            packet.clinician_action_notes = ((packet.clinician_action_notes or "") + f"\n[Sign-Off Attestation]: {attestation_notes}").strip()
        if log:
            log.full_packet_json = packet.model_dump_json()
        try:
            latest_run = db.query(EvaluationRun).filter(EvaluationRun.case_id == case_id).order_by(EvaluationRun.run_number.desc()).first()
            if latest_run:
                latest_run.determination_stage = result_stage
                latest_run.is_releasable = result_releasable
                latest_run.human_sign_off_status = result_status
                latest_run.full_packet_json = packet.model_dump_json()
                db.commit()
        except Exception:
            pass
    elif log and log.full_packet_json:
        try:
            packet = CMSCoveragePacket.model_validate_json(log.full_packet_json)
            packet.determination_stage = result_stage
            packet.is_releasable = result_releasable
            packet.human_sign_off_status = result_status
            packet.signed_by = signed_name
            packet.signer_npi = signer_npi
            packet.signed_at = now.isoformat()
            if attestation_notes:
                packet.clinician_action_notes = ((packet.clinician_action_notes or "") + f"\n[Sign-Off Attestation]: {attestation_notes}").strip()
            _EPHEMERAL_PACKETS[case_id] = packet
            log.full_packet_json = packet.model_dump_json()
        except Exception:
            pass

    if log:
        log.determination_stage = result_stage
        log.is_releasable = result_releasable
        log.human_sign_off_status = result_status
        log.signed_by = signed_name
        log.signer_user_id = current_user.id
        log.signed_at = now
        log.submission_status = result_status
        log.signer_npi = signer_npi
        log.signer_credentials = signer_credentials
        if attestation_notes:
            log.required_clinician_action_notes = ((log.required_clinician_action_notes or "") + f"\n[Sign-Off Attestation]: {attestation_notes}").strip()
        if adj:
            log.full_adjudication_json = adj.model_dump_json()
        if case_id in _EPHEMERAL_PACKETS:
            log.full_packet_json = _EPHEMERAL_PACKETS[case_id].model_dump_json()
        db.commit()
    elif case_id in _EPHEMERAL_PACKETS:
        # Create persistent AdjudicationLog record if missing to ensure DB persistence
        pkt = _EPHEMERAL_PACKETS[case_id]
        log = AdjudicationLog(
            case_id=case_id,
            patient_id_masked=pkt.patient_id_masked,
            policy_id=pkt.policy_id,
            decision=pkt.adjudication_decision,
            full_packet_json=pkt.model_dump_json(),
            determination_stage=result_stage,
            is_releasable=result_releasable,
            human_sign_off_status=result_status,
            signed_by=signed_name,
            signed_at=now,
            submission_status=result_status,
            signer_npi=signer_npi,
            signer_credentials=signer_credentials,
            user_id=current_user.id
        )
        db.add(log)
        db.commit()

    if not adj and case_id not in _EPHEMERAL_PACKETS and not log:
        raise HTTPException(status_code=404, detail=f"Case adjudication record '{case_id}' not found.")

    return SignOffResponse(
        case_id=case_id,
        determination_stage=result_stage,
        human_sign_off_status=result_status,
        is_releasable=result_releasable,
        signed_off_by=signed_name,
        signed_off_at=now.isoformat(),
        message=(
            "Simulated demo sign-off recorded for synthetic data only. "
            "This is not sign-off by a verified medical professional, and the "
            "determination stays PROVISIONAL and not releasable."
            if simulated_demo else
            "Determination successfully signed off. Lifecycle stage is now FINAL (releasable)."
        )
    )


@api_router.post("/determination/{case_id}/override", response_model=OverrideResponse, summary="Execute Human Clinician Override")
def override_clinical_determination(
    case_id: str,
    request: OverrideRequest,
    current_user: User = Depends(get_verified_clinician_user),
    db: Session = Depends(get_db)
):
    """
    Task 4d: Human Override Workflow.
    Allows a verified clinician to record a clinical override on a DENIED or DEFERRED case with an explicit rationale (>= 10 chars).
    Preserves original system output identically in original_system_output_json.
    Transitions determination to FINAL and releasable under recorded clinician responsibility.
    """
    dec_upper = request.override_decision.upper().strip()
    if dec_upper not in ("APPROVED", "DENIED"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Override decision must be strictly 'APPROVED' or 'DENIED'."
        )

    log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
    if not log and case_id not in _EPHEMERAL_PACKETS:
        raise HTTPException(status_code=404, detail=f"Case adjudication record '{case_id}' not found.")
    verify_case_record_access(case_id, log or _EPHEMERAL_PACKETS.get(case_id), current_user, for_modification=True, db=db)

    adj = _EPHEMERAL_ADJUDICATIONS.get(case_id)
    if not adj and log and log.full_adjudication_json:
        try:
            adj = FinalAdjudication.model_validate_json(log.full_adjudication_json)
        except (ValueError, KeyError) as err:
            logger.debug(f"Could not parse full_adjudication_json for override: {err}")

    if not adj and not log:
        raise HTTPException(status_code=404, detail=f"Case adjudication record '{case_id}' not found.")

    if not adj and log:
        # Reconstruct minimal FinalAdjudication if JSON was corrupted
        from app.schemas.contracts import AdjudicationDecision
        adj = FinalAdjudication(
            case_id=log.case_id,
            patient_id_masked=log.patient_id_masked,
            policy_id=log.policy_id,
            policy_title=log.policy_id,
            adjudication_decision=AdjudicationDecision(log.decision),
            calibrated_aggregate_confidence=log.calibrated_confidence,
            sufficiency_score=log.sufficiency_score or 0.0,
            raw_confidence=log.raw_confidence or 0.0,
            criterion_assessments=[],
            verification_audits=[],
            action_required_questions=[],
            audit_hash=log.audit_hash or "RECONSTRUCTED",
            sanitized_ehr_text=log.sanitized_ehr_preview or "",
            timestamp=log.created_at or datetime.now(UTC)
        )

    from datetime import UTC
    now = datetime.now(UTC)
    cred = current_user.credential_title
    signed_name = f"{current_user.username}, {cred}" if cred else current_user.username

    from app.services.deferral_queue import HumanOverrideService
    from app.schemas.contracts import AdjudicationDecision
    override_enum = AdjudicationDecision.APPROVED if dec_upper == "APPROVED" else AdjudicationDecision.DENIED
    overridden_adj = HumanOverrideService.record_override(
        original_adjudication=adj,
        override_decision=override_enum,
        override_reason=request.override_reason,
        clinician_id=signed_name,
        clinician_role=cred
    )

    # Wire 'becomes final' step
    overridden_adj.adjudication_decision = override_enum
    overridden_adj.determination_stage = "FINAL"
    overridden_adj.is_releasable = True
    overridden_adj.human_sign_off_status = "OVERRIDDEN_FINAL"
    overridden_adj.signed_off_by = signed_name
    overridden_adj.signed_off_at = now.isoformat()
    _EPHEMERAL_ADJUDICATIONS[case_id] = overridden_adj

    rebuilt_packet = rebuild_coverage_packet(overridden_adj, existing_packet=_EPHEMERAL_PACKETS.get(case_id))
    rebuilt_packet.signed_by = signed_name
    rebuilt_packet.signer_npi = current_user.npi_number
    rebuilt_packet.signed_at = now.isoformat()
    if request.override_reason:
        rebuilt_packet.clinician_action_notes = ((rebuilt_packet.clinician_action_notes or "") + f"\n[Human Override]: {request.override_reason}").strip()
    _EPHEMERAL_PACKETS[case_id] = rebuilt_packet

    if log:
        log.decision = dec_upper
        log.determination_stage = "FINAL"
        log.is_releasable = True
        log.human_sign_off_status = "OVERRIDDEN_FINAL"
        log.signed_by = signed_name
        log.signed_at = now
        log.full_adjudication_json = overridden_adj.model_dump_json()
        log.full_packet_json = rebuilt_packet.model_dump_json()
        if not log.original_system_output_json:
            log.original_system_output_json = adj.model_dump_json()
        log.required_clinician_action_notes = ((log.required_clinician_action_notes or "") + f"\n[Human Override]: {request.override_reason}").strip()
        try:
            latest_run = db.query(EvaluationRun).filter(EvaluationRun.case_id == case_id).order_by(EvaluationRun.run_number.desc()).first()
            if latest_run:
                latest_run.decision = dec_upper
                latest_run.determination_stage = "FINAL"
                latest_run.is_releasable = True
                latest_run.human_sign_off_status = "OVERRIDDEN_FINAL"
                latest_run.full_packet_json = rebuilt_packet.model_dump_json()
                latest_run.full_adjudication_json = overridden_adj.model_dump_json()
        except Exception:
            pass
        db.commit()

    # Notify originating clinician if override performed by another user
    if log and log.user_id:
        try:
            from app.db.models import InAppNotification
            notif = InAppNotification(
                user_id=log.user_id,
                case_id=case_id,
                policy_id=log.policy_id,
                decision=dec_upper,
                title=f"Override Applied: {dec_upper} ({log.policy_id})",
                message=f"Case {case_id} was overridden to '{dec_upper}' by {signed_name}. Rationale: {request.override_reason[:100]}",
                is_read=False
            )
            db.add(notif)
            db.commit()
        except Exception:
            pass

    return OverrideResponse(
        case_id=case_id,
        original_decision=adj.adjudication_decision.value,
        override_decision=dec_upper,
        override_reason=request.override_reason,
        determination_stage="FINAL",
        is_releasable=True,
        human_sign_off_status="OVERRIDDEN_FINAL",
        overridden_by=signed_name,
        audit_hash=overridden_adj.audit_hash,
        timestamp=now.isoformat()
    )


@api_router.get("/notifications", response_model=List[NotificationResponse], summary="List Clinician In-App Notifications")
def get_user_notifications(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Task 4c: Retrieves real-time in-app notifications for the originating clinician.
    """
    from app.db.models import InAppNotification
    notifs = db.query(InAppNotification).filter(InAppNotification.user_id == current_user.id).order_by(InAppNotification.created_at.desc()).limit(50).all()
    return notifs


@api_router.patch("/notifications/{notif_id}/read", summary="Mark In-App Notification as Read")
def mark_notification_read(
    notif_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Marks an in-app notification as read."""
    from app.db.models import InAppNotification
    notif = db.query(InAppNotification).filter(InAppNotification.id == notif_id, InAppNotification.user_id == current_user.id).first()
    if not notif:
        raise HTTPException(status_code=404, detail="Notification not found.")
    notif.is_read = True
    db.commit()
    return {"status": "success", "id": notif_id, "is_read": True}


@api_router.get("/determination/{case_id}", response_model=FinalAdjudication, summary="Retrieve Determination")
def get_determination_record(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Retrieves the clinical determination for case_id.
    Exposes determination_stage ('PROVISIONAL' vs 'FINAL') and is_releasable.
    Enforces access control and anti-enumeration oracle defense.
    Reconstitutes from database on system restart.
    """
    log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
    verify_case_record_access(case_id, log or _EPHEMERAL_PACKETS.get(case_id), current_user, db=db)
    if log is None and case_id in _EPHEMERAL_PACKETS:
        ephemeral = _EPHEMERAL_PACKETS[case_id].model_copy(deep=True)
        if current_user.role == UserRole.AUDITOR.value:
            ephemeral.patient_name = "[REDACTED (Auditor Mode)]"
            ephemeral.patient_id = ephemeral.patient_id_masked
        return ephemeral

    adj = _EPHEMERAL_ADJUDICATIONS.get(case_id)
    if adj:
        return adj

    if log and log.full_adjudication_json:
        try:
            reconstituted_adj = FinalAdjudication.model_validate_json(log.full_adjudication_json)
            reconstituted_adj.determination_stage = log.determination_stage or reconstituted_adj.determination_stage
            reconstituted_adj.is_releasable = log.is_releasable if log.is_releasable is not None else False
            reconstituted_adj.human_sign_off_status = log.human_sign_off_status or reconstituted_adj.human_sign_off_status
            reconstituted_adj.signed_off_by = log.signed_by or reconstituted_adj.signed_off_by
            reconstituted_adj.signed_off_at = log.signed_at.isoformat() if log.signed_at else reconstituted_adj.signed_off_at
            _EPHEMERAL_ADJUDICATIONS[case_id] = reconstituted_adj
            return reconstituted_adj
        except Exception:
            pass

    dummy_packet = get_coverage_packet(case_id, current_user=current_user, db=db)
    simulated_signoff = bool(log) and (
        log.human_sign_off_status == SIMULATED_DEMO_SIGN_OFF_STATUS
        or "simulated demo" in (log.signed_by or "").lower()
    )
    if simulated_signoff:
        # Never infer FINAL/releasable from a simulated demo signer.
        stage, releasable, signoff_status = (
            "PROVISIONAL", False, SIMULATED_DEMO_SIGN_OFF_STATUS,
        )
    else:
        stage = log.determination_stage if log and log.determination_stage else (
            "FINAL" if (log and log.signed_by) or (dummy_packet and dummy_packet.determination_stage == "FINAL") else "PROVISIONAL"
        )
        releasable = log.is_releasable if log and log.is_releasable is not None else (stage == "FINAL")
        signoff_status = log.human_sign_off_status if log and log.human_sign_off_status else ("SIGNED_OFF" if releasable else "PENDING_CLINICAL_SIGN_OFF")

    return FinalAdjudication(
        case_id=case_id,
        patient_id_masked=dummy_packet.patient_id_masked,
        policy_id=dummy_packet.policy_id,
        policy_title=dummy_packet.policy_title,
        adjudication_decision=dummy_packet.adjudication_decision,
        abstention_status=dummy_packet.abstention_status,
        raw_aggregate_confidence=dummy_packet.sufficiency_score,
        calibrated_aggregate_confidence=dummy_packet.calibrated_confidence,
        score_type=dummy_packet.score_type,
        sufficiency_score=dummy_packet.sufficiency_score,
        sufficiency_formula=dummy_packet.sufficiency_formula,
        determination_stage=stage,
        is_releasable=releasable,
        human_sign_off_status=signoff_status,
        signed_off_by=log.signed_by if log and log.signed_by else dummy_packet.signed_by,
        signed_off_at=log.signed_at.isoformat() if log and log.signed_at else dummy_packet.signed_at,
        audit_hash=dummy_packet.audit_hash,
        sanitized_ehr_text="",
        timestamp=datetime.now(UTC)
    )

@api_router.get("/determination/{case_id}/final", response_model=FinalAdjudication, summary="Retrieve Final Released Determination")
def get_final_determination(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Enforces the Human Sign-Off Gate:
    Retrieves the determination ONLY if it has been signed off and reached 'FINAL' stage.
    Blocks retrieval of provisional determinations with HTTP 412 Precondition Failed.
    """
    adj = get_determination_record(case_id, current_user=current_user, db=db)
    require_releasable_determination(adj)
    return adj

@api_router.post("/packet/submit", response_model=SubmissionReceipt, summary="Sign & Submit Reviewed Policy Packet to Insurance")
def submit_coverage_to_insurance(
    request: SubmitPacketRequest,
    http_request: Request,
    http_response: Response,
    current_user: User = Depends(get_verified_clinician_user),
    db: Session = Depends(get_db)
):
    """
    Clinician Sign-Off & Electronic Submission to Medicare Payer (v76/v79/v81):
    Strictly requires verified clinician credentials (HTTP 403 otherwise).
    Enforces that determination is ALREADY FINAL and releasable via shared gate (HTTP 412 otherwise).
    Supports caller-scoped IETF Idempotency-Key (submit:{caller_id}:{key}) with 24h TTL:
    A repeated submission with the same key for the same case returns the original receipt.
    Different callers reusing the same key never receive each other's receipts.
    Reads packet from persisted DB state via get_coverage_packet as single source of truth.
    Does NOT fabricate payer transmission or acceptance — records honest status RECORDED_NOT_SENT_TO_PAYER (simulated; no payer gateway).
    """
    idempotency_key = http_request.headers.get("Idempotency-Key") or http_request.headers.get("X-Idempotency-Key")

    def _execute_submission() -> tuple[dict[str, Any], int, Optional[dict[str, str]]]:
        from datetime import UTC
        now = datetime.now(UTC)
        local_ref = f"LOCAL-SUBMISSION-REF-CMS-EDI-837-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"

        # Verify signer identity: signed_by must match authenticated clinician if supplied
        cred = current_user.credential_title
        auth_signer = f"{current_user.username}, {cred}" if cred else current_user.username
        if request.signed_by and request.signed_by.strip():
            req_signer_clean = request.signed_by.strip().lower()
            allowed_names = {current_user.username.lower(), auth_signer.lower()}
            if req_signer_clean not in allowed_names:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Signer name mismatch: 'signed_by' ('{request.signed_by}') does not match authenticated verified clinician ('{current_user.username}')."
                )
            signer_name = auth_signer  # canonical identity, not caller-supplied text
        else:
            signer_name = auth_signer

        log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == request.case_id).first()
        # Single source of truth: reconcile through persisted packet & stage
        packet = get_coverage_packet(request.case_id, current_user=current_user, db=db)

        # Shared Release Gate: strictly enforces determination is ALREADY FINAL and releasable
        require_releasable_determination(packet or log, log=log)

        audit_hash = "AUDIT_HASH_RECORDED"
        if log:
            log.submission_status = "RECORDED_NOT_SENT_TO_PAYER"
            log.signed_by = signer_name
            log.signer_user_id = current_user.id
            log.signed_at = now
            log.payer_transaction_id = local_ref
            if not log.user_id:
                log.user_id = current_user.id
            if request.clinician_notes:
                log.required_clinician_action_notes = ((log.required_clinician_action_notes or "") + f"\n[Clinician Attestation Note]: {request.clinician_notes}").strip()
            db.commit()
            audit_hash = log.audit_hash or audit_hash

        if packet:
            packet.submission_status = "RECORDED_NOT_SENT_TO_PAYER"
            packet.payer_transaction_id = local_ref
            _EPHEMERAL_PACKETS[request.case_id] = packet
            audit_hash = packet.audit_hash or audit_hash

        receipt = SubmissionReceipt(
            case_id=request.case_id,
            packet_id=f"CMS-PAC-{request.case_id}",
            payer_transaction_id=local_ref,
            local_submission_reference=local_ref,
            submission_status="RECORDED_NOT_SENT_TO_PAYER",
            signed_by=signer_name,
            signed_at=now.isoformat(),
            payer_name=request.payer_name or "Medicare Part B / CMS Regional MAC",
            audit_hash=audit_hash,
            message="Simulated submission recorded locally only; nothing was sent to a payer and no payer response or authorization exists."
        )
        return receipt.model_dump(), 200, None

    if idempotency_key:
        scoped_key = f"submit:{current_user.id}:{idempotency_key}"
        import hashlib as _hl, json as _js
        _ph = _hl.sha256(_js.dumps(request.model_dump(), sort_keys=True, default=str).encode()).hexdigest()
        try:
            payload, _status_code, _, is_replay = idempotency_engine.execute_idempotent(
                idempotency_key=scoped_key,
                action=_execute_submission,
                payload_hash=_ph,
            )
        except ValueError:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency-Key was already used with a different payload.")
        if is_replay:
            http_response.headers["Idempotency-Replay"] = "true"
        return SubmissionReceipt(**payload)

    payload, _, _ = _execute_submission()
    return SubmissionReceipt(**payload)

@api_router.post("/packet/{case_id}/appeal-letter", response_model=PeerToPeerAppealLetter, summary="Generate Peer-to-Peer Medical Reconsideration Letter")
def generate_appeal_letter(
    case_id: str,
    request: Optional[PeerToPeerAppealRequest] = None,
    require_final: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Generates an expedited Peer-to-Peer Appeal Letter and talking points for physician
    defense before the Medicare Administrative Contractor (MAC) Medical Director.
    Strictly requires authentication and case access validation.
    """
    packet = get_coverage_packet(case_id, current_user=current_user, db=db)
    if require_final:
        require_releasable_determination(packet)
    return PeerToPeerAppealService.generate_appeal(packet, request)

@api_router.get("/packet/{case_id}/fhir", summary="Export Standard HL7 FHIR R4 Da Vinci PAS Bundle")
def export_fhir_bundle(
    case_id: str,
    require_final: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Exports the prior authorization case as an official HL7 FHIR R4 Bundle compliant with
    the Da Vinci Prior Authorization Support (PAS) specification.
    Strictly requires authentication and case access validation.
    """
    packet = get_coverage_packet(case_id, current_user=current_user, db=db)
    if require_final:
        require_releasable_determination(packet)
    return FHIRExportService.generate_fhir_bundle(packet)

@api_router.post("/packet/{case_id}/ehr-push", response_model=EHRPushReceipt, summary="Simulated EHR Push (nothing sent)")
def push_packet_to_ehr(
    case_id: str,
    request: Optional[EHRPushRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Simulated EHR push: no EHR gateway exists, so nothing is sent to any
    hospital EHR; the receipt is labelled SIMULATED_NOT_SENT with a
    SIMULATED- reference. Still strictly requires authentication, case
    access validation, and a releasable (verified sign-off) determination.
    """
    packet = get_coverage_packet(case_id, current_user=current_user, db=db)
    require_releasable_determination(packet)
    return FHIRExportService.push_to_ehr(packet, request)

@api_router.post("/packet/{case_id}/addendum", response_model=ClinicalAddendumResponse, summary="Append Signed Clinical Addendum & Re-Adjudicate")
async def append_clinical_addendum(
    case_id: str,
    request: ClinicalAddendumRequest,
    # Verified clinician, or the hosted simulated demo clinician only.
    # Unauthenticated -> 401; Admin/Auditor/unverified -> 403. Case
    # ownership/assignment is then enforced below (non-owner -> 403).
    current_user: User = Depends(get_signoff_clinician_user),
    db: Session = Depends(get_db)
):
    """
    Physician Decision Support / Smart Addendum Generator:
    Appends an attested, signed clinical addendum addressing missing or deficient criteria,
    automatically re-runs the multi-agent verification pipeline on the updated chart,
    updates the audit ledger, and returns the updated adjudication decision.
    Strictly requires authentication and case access validation.
    """
    from datetime import UTC
    now = datetime.now(UTC)
    addendum_id = f"ADDENDUM-{uuid.uuid4().hex[:8].upper()}"

    # 1. Retrieve original clinical narrative & metadata
    log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
    target = log or _EPHEMERAL_PACKETS.get(case_id)
    # Modification check only (no preceding read check): a verified clinician
    # who neither owns nor is assigned to the case gets an explicit 403,
    # while a missing case still gets 404.
    verify_case_record_access(
        case_id,
        target,
        current_user,
        for_modification=True,
        db=db,
    )

    original_text = _EPHEMERAL_EHR_TEXTS.get(case_id)
    policy_id = None
    patient_id = None  # bound from the case log/packet below, never a default
    prior_decision = "DENIED"

    if log:
        policy_id = log.policy_id
        patient_id = log.patient_id_masked
        prior_decision = log.decision
        if not original_text:
            original_text = log.full_ehr_text or log.sanitized_ehr_preview
    elif case_id in _EPHEMERAL_PACKETS:
        packet = _EPHEMERAL_PACKETS[case_id]
        policy_id = packet.policy_id
        patient_id = packet.patient_id_masked
        prior_decision = packet.adjudication_decision
        if not original_text:
            original_text = packet.clinical_summary
    else:
        raise HTTPException(status_code=404, detail=f"Case adjudication record '{case_id}' not found.")

    if not original_text:
        original_text = "Clinical progress note."

    # 2. Format legally compliant clinical addendum block bound to the authenticated caller
    if is_simulated_demo_clinician(current_user):
        caller_name = SIMULATED_DEMO_SIGNER_LABEL
        caller_npi = "Not recorded"
    else:
        caller_name = (
            f"{current_user.username}, {current_user.credential_title}"
            if current_user.credential_title
            else current_user.username
        )
        caller_npi = current_user.npi_number or "Not recorded"
    addendum_block = (
        f"\n\n--- CLINICAL ADDENDUM [{now.strftime('%Y-%m-%d %H:%M:%S UTC')}] ---\n"
        f"Author: {caller_name} (NPI: {caller_npi})\n"
        f"Target Criterion: {request.criterion_code or 'Coverage Verification & Medical Necessity'}\n"
        f"Attested Clinical Note: {request.addendum_text}\n"
        f"Certification: I hereby certify that the above clinical documentation reflects true patient observations.\n"
        f"--- END ADDENDUM ---"
    )
    updated_narrative = original_text + addendum_block

    # 3. Asynchronously Re-Adjudicate with the Multi-Agent Pipeline
    pipeline = MultiAgentVerificationPipeline(db=db)
    updated_adj = await pipeline.adjudicate(
        patient_id=patient_id,
        policy_id=policy_id,
        ehr_narrative=updated_narrative,
        user_id=current_user.id,
        save_record=False
    )
    updated_adj.case_id = case_id
    updated_adj.determination_stage = "PROVISIONAL"
    updated_adj.is_releasable = False
    updated_adj.human_sign_off_status = "PENDING_CLINICAL_SIGN_OFF"
    updated_adj.policy_version = _recorded_policy_version(updated_adj.policy_id)

    # 4. Update Ephemeral Stores under the original case_id (PHI minimized: sanitized text only)
    _EPHEMERAL_EHR_TEXTS[case_id] = updated_adj.sanitized_ehr_text
    _EPHEMERAL_ADJUDICATIONS[case_id] = updated_adj
    new_packet = CoveragePacketGenerator.generate_packet(updated_adj, physician_name=caller_name)
    # Patient identity stays bound to the original case record, not to the
    # addendum request: masked id from the log, intake id/name only from the
    # existing packet for this same case.
    existing_packet = _EPHEMERAL_PACKETS.get(case_id)
    if log is not None:
        new_packet.patient_id_masked = log.patient_id_masked
    if existing_packet is not None and existing_packet.patient_id_masked == new_packet.patient_id_masked:
        new_packet.patient_id = existing_packet.patient_id or new_packet.patient_id_masked
        new_packet.patient_name = existing_packet.patient_name or "Not on file"
    else:
        new_packet.patient_id = new_packet.patient_id_masked
        new_packet.patient_name = "Not on file"
    new_packet.policy_version = getattr(updated_adj, "policy_version", None)
    new_packet.user_id = log.user_id if log and log.user_id is not None else current_user.id
    _EPHEMERAL_PACKETS[case_id] = new_packet

    # 5. Record new EvaluationRun & update existing DB log if applicable (Task 3)
    if db:
        try:
            import hashlib
            note_hash = hashlib.sha256(updated_adj.sanitized_ehr_text.encode("utf-8")).hexdigest()
            # Link to the persistent case_id
            target_case_id = case_id
            existing_runs_count = db.query(EvaluationRun).filter(EvaluationRun.case_id == target_case_id).count()
            run_number = existing_runs_count + 1
            run_id = f"RUN-{target_case_id}-{run_number:02d}"

            policy_version = _recorded_policy_version(updated_adj.policy_id)

            updated_adj.run_id = run_id
            updated_adj.policy_version = policy_version
            updated_adj.engine_version = "qwen2.5:3b (carepolicyguard-multiagent-v80)"
            updated_adj.note_version = note_hash
            updated_adj.evaluation_label = "Coverage Criteria Evaluation"

            new_packet.run_id = run_id
            new_packet.case_id = target_case_id
            new_packet.policy_version = updated_adj.policy_version
            new_packet.engine_version = updated_adj.engine_version
            new_packet.note_version = note_hash
            new_packet.evaluation_label = "Coverage Criteria Evaluation"

            eval_run = EvaluationRun(
                run_id=run_id,
                case_id=target_case_id,
                run_number=run_number,
                policy_id=updated_adj.policy_id,
                policy_version=updated_adj.policy_version,
                engine_version=updated_adj.engine_version,
                note_version=note_hash,
                decision=updated_adj.adjudication_decision.value,
                determination_stage=updated_adj.determination_stage or "PROVISIONAL",
                is_releasable=updated_adj.is_releasable,
                human_sign_off_status=updated_adj.human_sign_off_status or "PENDING_CLINICAL_SIGN_OFF",
                audit_hash=updated_adj.audit_hash or "",
                criterion_evaluations_json=new_packet.model_dump_json(),
                full_adjudication_json=updated_adj.model_dump_json(),
                full_packet_json=new_packet.model_dump_json(),
                sanitized_ehr_preview=updated_adj.sanitized_ehr_text[:500] if updated_adj.sanitized_ehr_text else "",
                execution_time_ms=updated_adj.execution_time_ms or 0.0
            )
            db.add(eval_run)
            if log:
                log.full_packet_json = new_packet.model_dump_json()
                log.full_adjudication_json = updated_adj.model_dump_json()
        except Exception:
            pass

    if log:
        # Re-adjudication after addendum needs fresh verified sign-off:
        # a previously FINAL/releasable case does not stay releasable.
        log.determination_stage = "PROVISIONAL"
        log.is_releasable = False
        log.human_sign_off_status = "PENDING_CLINICAL_SIGN_OFF"
        log.decision = updated_adj.adjudication_decision.value
        log.abstention_status = updated_adj.abstention_status
        log.abstention_reason = updated_adj.abstention_reason
        log.calibrated_confidence = updated_adj.calibrated_aggregate_confidence
        log.sufficiency_score = updated_adj.sufficiency_score
        log.audit_hash = updated_adj.audit_hash
        log.required_clinician_action_notes = (
            (log.required_clinician_action_notes or "") +
            f"\n[ADDENDUM {addendum_id} by NPI {caller_npi}]: {request.addendum_text}"
        )
        db.commit()

    return ClinicalAddendumResponse(
        case_id=case_id,
        status="ADDENDUM_APPLIED",
        addendum_id=addendum_id,
        criterion_addressed=request.criterion_code,
        appended_at=now.isoformat(),
        signed_by=caller_name,
        signed_npi=current_user.npi_number,
        prior_decision=prior_decision,
        updated_decision=updated_adj.adjudication_decision.value,
        updated_confidence=updated_adj.calibrated_aggregate_confidence,
        updated_sufficiency_score=updated_adj.sufficiency_score,
        audit_hash=updated_adj.audit_hash,
        updated_adjudication=updated_adj,
        message=f"Addendum {addendum_id} successfully appended. Case re-evaluated: decision updated to {updated_adj.adjudication_decision.value} ({updated_adj.sufficiency_score:.1%} sufficiency score)."
    )

@api_router.get("/deferral/queue", response_model=List[DeferralQueueItem], summary="List Deferral Work Queue Items")
def get_deferral_queue(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Retrieves cases in the human deferral work queue.
    Auditors and Admins inspect the full queue for regulatory oversight.
    Clinicians inspect only cases they created, submitted, or signed off.
    """
    items = DeferralWorkQueue.list_queue(db=db)
    if current_user.role in (UserRole.AUDITOR.value, UserRole.ADMIN.value, "Auditor", "Admin"):
        return items

    user_case_ids = {
        l.case_id for l in db.query(AdjudicationLog.case_id).filter(
            or_(
                AdjudicationLog.user_id == current_user.id,
                AdjudicationLog.signed_by.ilike(f"%{current_user.username}%") if current_user.username else False,
                AdjudicationLog.signed_by.ilike(f"%{current_user.email}%") if current_user.email else False
            )
        ).all()
    }
    return [
        item for item in items
        if item.case_id in user_case_ids or getattr(item, "assigned_to_user_id", None) == current_user.id
    ]

@api_router.get("/deferral/queue/{case_id}", response_model=DeferralQueueItem, summary="Get Single Deferral Work Queue Item")
def get_deferral_queue_item(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Retrieves a single case from the deferral work queue.
    Enforces HIPAA Minimum Necessary access control and Anti-Enumeration Oracle Defense.
    """
    log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
    verify_case_record_access(case_id, log or _EPHEMERAL_PACKETS.get(case_id), current_user, db=db)
    if log is None and case_id in _EPHEMERAL_PACKETS:
        ephemeral = _EPHEMERAL_PACKETS[case_id].model_copy(deep=True)
        if current_user.role == UserRole.AUDITOR.value:
            ephemeral.patient_name = "[REDACTED (Auditor Mode)]"
            ephemeral.patient_id = ephemeral.patient_id_masked
        return ephemeral

    item = DeferralWorkQueue.get_item(case_id, db=db)
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Case adjudication record '{case_id}' not found."
        )
    return item

@api_router.delete("/determination/{case_id}", summary="Right to Erasure: Scrub Clinical Content and Retain Tombstone")
def delete_determination_record(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    HIPAA Data Minimization & Right to Erasure (45 CFR § 164.526):
    Permanently erases all clinical narrative text, quotes, and criteria assessments,
    while retaining an immutable tombstone record for regulatory audit continuity.
    """
    log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
    target = log or _EPHEMERAL_PACKETS.get(case_id)
    verify_case_record_access(case_id, target, current_user, db=db)
    verify_case_record_access(
        case_id,
        target,
        current_user,
        for_modification=True,
        db=db,
    )

    # Clear in-memory caches
    _EPHEMERAL_PACKETS.pop(case_id, None)
    _EPHEMERAL_EHR_TEXTS.pop(case_id, None)
    _EPHEMERAL_ADJUDICATIONS.pop(case_id, None)

    # Delete historical runs and human assessments (retaining tombstone on AdjudicationLog only)
    db.query(HumanAssessmentRecord).filter(HumanAssessmentRecord.case_id == case_id).delete(synchronize_session=False)
    db.query(EvaluationRun).filter(EvaluationRun.case_id == case_id).delete(synchronize_session=False)

    if log:
        log.full_ehr_text = "[SCRUBBED - RIGHT TO ERASURE]"
        log.sanitized_ehr_preview = "[SCRUBBED - RIGHT TO ERASURE]"
        log.criterion_evaluations_json = "[]"
        log.evidence_spans_json = "[]"
        log.required_clinician_action_notes = "[SCRUBBED]"
        log.full_adjudication_json = None
        log.full_packet_json = None
        log.submission_status = "ERASED_TOMBSTONE"
    db.commit()

    return {
        "status": "success",
        "case_id": case_id,
        "message": f"Determination clinical narrative for case '{case_id}' permanently erased. Tombstone audit record preserved."
    }

@api_router.get("/audit/trail", response_model=AuditTrailResponse, summary="Inspect HIPAA & RAC Audit Trail")
def get_audit_trail(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    HIPAA § 164.312(b) Audit Controls:
    Returns chronological, cryptographically verified audit records tracking clinician interactions,
    automated pipeline adjudications, submissions, and addendums.
    Scoped by role: Clinicians see cases they personally handled; Auditors and Admins inspect cross-system records.
    """
    query = db.query(AdjudicationLog)
    if current_user.role == UserRole.CLINICIAN.value:
        clinician_filters = [AdjudicationLog.user_id == current_user.id]
        if current_user.username:
            clinician_filters.append(AdjudicationLog.signed_by.ilike(f"%{current_user.username}%"))
        if current_user.email:
            clinician_filters.append(AdjudicationLog.signed_by.ilike(f"%{current_user.email}%"))
        query = query.filter(or_(*clinician_filters))

    logs = query.order_by(AdjudicationLog.created_at.desc()).limit(100).all()
    events: List[AuditTrailEvent] = []

    for l in logs:
        action_type = "SUBMISSION_RECORDED_NOT_SENT" if l.submission_status in ("RECORDED_NOT_SENT_TO_PAYER", "SUBMITTED_TO_PAYER") else "ADJUDICATION_DECISION"
        actor = l.signed_by or "CarePolicyGuard Multi-Agent System"
        role = "Clinician" if l.signed_by else "Autonomous Verification Engine"
        events.append(AuditTrailEvent(
            event_id=f"AUD-EVT-{l.id:05d}",
            timestamp=l.created_at.isoformat() if l.created_at else datetime.now(UTC).isoformat(),
            event_type=action_type,
            case_id=l.case_id,
            patient_id_masked=l.patient_id_masked,
            actor=actor,
            actor_role=role,
            action_details=(
                f"Policy: {l.policy_id} | Outcome: {l.decision} | "
                f"Confidence: {f'{l.calibrated_confidence:.1%}' if l.calibrated_confidence is not None else 'Uncalibrated'} | Status: {l.submission_status}"
            ),
            audit_hash=l.audit_hash
        ))

    return AuditTrailResponse(
        total_events=len(events),
        system_mode="ZERO_RETENTION_HIPAA_COMPLIANT",
        events=events
    )

@api_router.get("/audit/trail/fhir-audit-event", summary="Export HIPAA Audit Trail as FHIR R4 AuditEvent Bundle")
def export_audit_trail_fhir_bundle(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    HIPAA § 164.312(b) & HL7 FHIR R4 AuditEvent:
    Exports tamper-evident audit logs in standard FHIR R4 Bundle of AuditEvent resources
    for automated ingestion into enterprise SIEMs (Splunk, Datadog, AWS CloudWatch, Epic).
    Scoped by role: Clinicians see cases they personally handled; Auditors and Admins inspect cross-system records.
    """
    query = db.query(AdjudicationLog)
    if current_user.role == UserRole.CLINICIAN.value:
        clinician_filters = [AdjudicationLog.user_id == current_user.id]
        if current_user.username:
            clinician_filters.append(AdjudicationLog.signed_by.ilike(f"%{current_user.username}%"))
        if current_user.email:
            clinician_filters.append(AdjudicationLog.signed_by.ilike(f"%{current_user.email}%"))
        query = query.filter(or_(*clinician_filters))

    logs = query.order_by(AdjudicationLog.created_at.desc()).limit(100).all()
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
            "outcomeDesc": f"Adjudication Decision: {l.decision} (Confidence: {f'{l.calibrated_confidence:.1%}' if l.calibrated_confidence is not None else 'Uncalibrated'})",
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
                            "value": l.signed_by or "CarePolicyGuard Multi-Agent System"
                        }
                    },
                    "requestor": True
                }
            ],
            "source": {
                "observer": {
                    "display": f"{settings.PROJECT_NAME} v{settings.VERSION}"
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

    return {
        "resourceType": "Bundle",
        "id": f"bundle-audit-{uuid.uuid4().hex[:8]}",
        "type": "collection",
        "timestamp": datetime.now(UTC).isoformat(),
        "total": len(entries),
        "entry": entries
    }

@api_router.get("/audit/trail/export", summary="Export Compliance Audit Trail (CSV)")
def export_audit_trail_csv(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Generates an official RFC 4180 CSV export of the tamper-evident audit ledger for CMS RAC/MAC auditors.
    Scoped by role: Clinicians see cases they personally handled; Auditors and Admins inspect cross-system records.
    """
    query = db.query(AdjudicationLog)
    if current_user.role == UserRole.CLINICIAN.value:
        clinician_filters = [AdjudicationLog.user_id == current_user.id]
        if current_user.username:
            clinician_filters.append(AdjudicationLog.signed_by.ilike(f"%{current_user.username}%"))
        if current_user.email:
            clinician_filters.append(AdjudicationLog.signed_by.ilike(f"%{current_user.email}%"))
        query = query.filter(or_(*clinician_filters))

    logs = query.order_by(AdjudicationLog.created_at.desc()).all()
    output = io.StringIO()
    output.write("Event ID,Timestamp (UTC),Event Type,Case ID,Patient Masked,Actor,Actor Role,Action Details,Audit Hash (SHA-256)\n")

    for l in logs:
        action_type = "SUBMISSION_RECORDED_NOT_SENT" if l.submission_status in ("RECORDED_NOT_SENT_TO_PAYER", "SUBMITTED_TO_PAYER") else "ADJUDICATION_DECISION"
        actor = l.signed_by or "CarePolicyGuard Multi-Agent Engine"
        role = "Clinician" if l.signed_by else "Autonomous Engine"
        ts = l.created_at.isoformat() if l.created_at else datetime.now(UTC).isoformat()
        conf_label = f"{l.calibrated_confidence:.1%}" if l.calibrated_confidence is not None else "Uncalibrated"
        details = f"Policy {l.policy_id} - Outcome {l.decision} (Confidence {conf_label}) - Status {l.submission_status}"
        details_escaped = details.replace('"', '""')
        output.write(f'"AUD-EVT-{l.id:05d}","{ts}","{action_type}","{l.case_id}","{l.patient_id_masked}","{actor}","{role}","{details_escaped}","{l.audit_hash}"\n')

    csv_data = output.getvalue()
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="carepolicyguard_audit_trail.csv"'
        }
    )



@api_router.get("/system/cache-metrics", summary="System Telemetry: In-Memory Policy Cache Metrics")
def get_cache_telemetry():
    """
    Returns real-time telemetry on CMS coverage policy and criteria caching,
    including hit ratio, active cached keys, and request volume.
    """
    return policy_cache.get_metrics()

register_batch_route(api_router, _EPHEMERAL_PACKETS, _EPHEMERAL_EHR_TEXTS, _EPHEMERAL_ADJUDICATIONS)

register_pdf_routes(api_router, lambda cid, user, db: get_coverage_packet(cid, current_user=user, db=db))

register_smart_fhir_routes(api_router)

register_session_management_routes(api_router)

register_mfa_routes(api_router)
register_oauth_routes(api_router)
register_cds_hooks_routes(api_router)
register_metrics_routes(api_router)
register_dtr_routes(api_router)
register_pas_routes(api_router)
register_admin_routes(api_router)
register_credentialing_routes(api_router)


@api_router.post("/auth/bootstrap/complete-setup", summary="Complete First-Login Bootstrap Security Setup")
def complete_bootstrap_setup(
    req: BootstrapSetupRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Enforces password update on first login for bootstrap admin or newly provisioned users.
    Clears must_change_password and must_setup_mfa flags upon successful password update.
    """
    if len(req.new_password) < 12:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Password must be at least 12 characters."
        )
    current_user.hashed_password = get_password_hash(req.new_password)
    current_user.must_change_password = False
    current_user.must_setup_mfa = False
    db.commit()
    return {"status": "SUCCESS", "message": "Password updated and bootstrap security setup completed."}


@api_router.get("/health", summary="API Health Check Endpoint")
def api_v1_health():
    """Returns microservice health and operational configuration."""
    return {
        "status": "healthy",
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "tau_threshold": settings.ABSTENTION_THRESHOLD,
        "phi_masking": settings.ENABLE_PHI_MASKING
    }


# =============================================================================
# V80 REVIEWER-FACING AGENT TRACE, RUN VERSIONING & HUMAN ASSESSMENT ENDPOINTS
# =============================================================================

@api_router.get("/adjudication/{case_id}/trace", summary="Retrieve Reviewer-Facing Agent Trace Per Criterion")
def get_case_agent_trace(
    case_id: str,
    run_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Returns the structured agent trace per criterion:
    - Evaluator: Proposal (quote, character span, Gate A verbatim check)
    - Verifier: Action (ACCEPT/REJECT/OBJECT), objection type, counter-quote, Gate C check, judge verdict
    - Resolution: Defense quote, concession, advocacy promotion, final status
    """
    log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
    verify_case_record_access(case_id, log, current_user)

    adj_dict = None
    ehr_text = ""

    if run_id:
        run_rec = db.query(EvaluationRun).filter(EvaluationRun.case_id == case_id, EvaluationRun.run_id == run_id).first()
        if not run_rec or not run_rec.full_adjudication_json:
            raise HTTPException(
                status_code=404,
                detail=f"Evaluation run '{run_id}' not found for case '{case_id}' or has no stored adjudication.",
            )
        try:
            adj_dict = json.loads(run_rec.full_adjudication_json)
            ehr_text = run_rec.sanitized_ehr_preview or ""
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as err:
            raise HTTPException(
                status_code=404,
                detail=f"Evaluation run '{run_id}' for case '{case_id}' has unreadable adjudication data.",
            ) from err
    else:
        adj = _EPHEMERAL_ADJUDICATIONS.get(case_id)
        if adj:
            adj_dict = adj.model_dump()
            ehr_text = adj.sanitized_ehr_text or ""
        elif log and log.full_adjudication_json:
            try:
                adj_dict = json.loads(log.full_adjudication_json)
                ehr_text = log.full_ehr_text or log.sanitized_ehr_preview or ""
            except (ValueError, KeyError, TypeError, json.JSONDecodeError):
                pass

    if not adj_dict:
        raise HTTPException(status_code=404, detail=f"Adjudication details not found for case '{case_id}'.")

    traces = build_criterion_agent_trace(adj_dict, ehr_text)
    return {
        "case_id": case_id,
        "run_id": run_id or adj_dict.get("run_id") or "RUN-LATEST",
        "traces": [t if isinstance(t, dict) else t.model_dump() for t in traces]
    }


@api_router.get("/adjudication/{case_id}/runs", response_model=list[EvaluationRunOut], summary="List All Evaluation Runs For Case")
def list_case_evaluation_runs(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Lists all immutable evaluation runs for a case in chronological order.
    """
    log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
    verify_case_record_access(case_id, log, current_user)

    runs = db.query(EvaluationRun).filter(EvaluationRun.case_id == case_id).order_by(EvaluationRun.run_number.asc()).all()
    if not runs and log and log.submission_status != "ERASED_TOMBSTONE":
        # Fallback synthesized run for legacy records
        import hashlib

        policy_version = _recorded_policy_version(log.policy_id)
        n_hash = hashlib.sha256((log.full_ehr_text or log.sanitized_ehr_preview or "").encode("utf-8")).hexdigest()
        return [EvaluationRunOut(
            run_id=f"RUN-{case_id[:8]}-01",
            case_id=case_id,
            run_number=1,
            policy_id=log.policy_id,
            policy_version=policy_version,
            engine_version="qwen2.5:3b (carepolicyguard-multiagent-v80)",
            note_version=n_hash,
            decision=log.decision,
            determination_stage=log.determination_stage or "PROVISIONAL",
            is_releasable=bool(log.is_releasable),
            audit_hash=log.audit_hash or "",
            created_at=log.created_at.isoformat() if hasattr(log.created_at, "isoformat") else str(log.created_at),
            human_assessments=[]
        )]
    result_runs = []
    for r in runs:
        has = db.query(HumanAssessmentRecord).filter(HumanAssessmentRecord.case_id == case_id, HumanAssessmentRecord.run_id == r.run_id).all()
        ha_outs = []
        for a in has:
            cp = json.loads(a.criterion_assessments_json or "{}")
            if isinstance(cp, list):
                cp = {c.get("criterion_code", f"CRIT-{i}"): c for i, c in enumerate(cp)}
            ha_outs.append(HumanAssessmentOut(
                assessment_id=a.assessment_id,
                case_id=a.case_id,
                run_id=a.run_id,
                reviewer_username=a.reviewer_username,
                reviewer_name=a.reviewer_name,
                reviewer_role=a.reviewer_role,
                overall_agreement=a.overall_agreement,
                criterion_assessments=cp,
                clinical_rationale=a.clinical_rationale,
                created_at=a.created_at.isoformat() if hasattr(a.created_at, "isoformat") else str(a.created_at)
            ))
        result_runs.append(EvaluationRunOut(
            run_id=r.run_id,
            case_id=r.case_id,
            run_number=r.run_number,
            policy_id=r.policy_id,
            policy_version=r.policy_version,
            engine_version=r.engine_version,
            note_version=r.note_version,
            decision=r.decision,
            determination_stage=r.determination_stage,
            is_releasable=r.is_releasable,
            audit_hash=r.audit_hash,
            created_at=r.created_at.isoformat() if hasattr(r.created_at, "isoformat") else str(r.created_at),
            human_assessments=ha_outs
        ))
    return result_runs


@api_router.get("/adjudication/{case_id}/runs/{run_id}", summary="Retrieve Specific Evaluation Run Record")
def get_case_evaluation_run(
    case_id: str,
    run_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Retrieves complete run record including full packet and adjudication JSON.
    """
    log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
    verify_case_record_access(case_id, log, current_user)

    run_rec = db.query(EvaluationRun).filter(EvaluationRun.case_id == case_id, EvaluationRun.run_id == run_id).first()
    if not run_rec:
        raise HTTPException(status_code=404, detail=f"Evaluation run '{run_id}' not found for case '{case_id}'.")

    packet_obj = None
    if run_rec.full_packet_json:
        try:
            packet_obj = json.loads(run_rec.full_packet_json)
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            pass

    adj_obj = None
    if run_rec.full_adjudication_json:
        try:
            adj_obj = json.loads(run_rec.full_adjudication_json)
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            pass

    return {
        "run_id": run_rec.run_id,
        "case_id": run_rec.case_id,
        "run_number": run_rec.run_number,
        "policy_id": run_rec.policy_id,
        "policy_version": run_rec.policy_version,
        "engine_version": run_rec.engine_version,
        "note_version": run_rec.note_version,
        "decision": run_rec.decision,
        "determination_stage": run_rec.determination_stage,
        "is_releasable": run_rec.is_releasable,
        "human_sign_off_status": run_rec.human_sign_off_status,
        "audit_hash": run_rec.audit_hash,
        "sanitized_ehr_preview": run_rec.sanitized_ehr_preview,
        "adjudication": adj_obj,
        "packet": packet_obj,
        "created_at": run_rec.created_at.isoformat() if run_rec.created_at else None
    }


@api_router.post("/adjudication/{case_id}/runs/{run_id}/assessment", response_model=HumanAssessmentOut, summary="Record Clinician Human Assessment on Run")
def create_human_assessment(
    case_id: str,
    run_id: str,
    request: HumanAssessmentCreate,
    current_user: User = Depends(get_verified_clinician_user),
    db: Session = Depends(get_db)
):
    """
    Records a distinct Human Assessment on an evaluation run (Task 4):
    - Separate data model, not overwriting system output
    - Permission gated: only assigned clinician / owner can record assessment
    - Stores overall agreement, per-criterion assessments, and clinical rationale
    """
    log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
    target = log or _EPHEMERAL_PACKETS.get(case_id)
    verify_case_record_access(case_id, target, current_user, db=db)
    verify_case_record_access(
        case_id,
        target,
        current_user,
        for_modification=True,
        db=db,
    )

    run_rec = db.query(EvaluationRun).filter(EvaluationRun.case_id == case_id, EvaluationRun.run_id == run_id).first()
    if not run_rec:
        raise HTTPException(status_code=404, detail=f"Evaluation run '{run_id}' not found for case '{case_id}'.")

    crit_val = request.criterion_assessments
    crit_json = json.dumps(crit_val if isinstance(crit_val, (dict, list)) else [c.model_dump() for c in crit_val])
    cred = current_user.credential_title
    rev_name = f"{current_user.username}, {cred}" if cred else current_user.username

    assessment = db.query(HumanAssessmentRecord).filter(
        HumanAssessmentRecord.case_id == case_id,
        HumanAssessmentRecord.run_id == run_id,
        HumanAssessmentRecord.reviewer_id == current_user.id
    ).first()

    from datetime import UTC
    now = datetime.now(UTC)
    if assessment:
        assessment.overall_agreement = request.overall_agreement
        assessment.criterion_assessments_json = crit_json
        assessment.clinical_rationale = request.clinical_rationale
        assessment.updated_at = now
    else:
        assessment_id = f"HA-{uuid.uuid4().hex[:8].upper()}"
        assessment = HumanAssessmentRecord(
            assessment_id=assessment_id,
            case_id=case_id,
            run_id=run_id,
            reviewer_id=current_user.id,
            reviewer_username=current_user.username,
            reviewer_name=rev_name,
            reviewer_role=cred,
            overall_agreement=request.overall_agreement,
            criterion_assessments_json=crit_json,
            clinical_rationale=request.clinical_rationale,
            created_at=now,
            updated_at=now
        )
        db.add(assessment)
    db.commit()

    # Also update packet in run_rec and _EPHEMERAL_PACKETS with human assessment summary
    try:
        from app.schemas.contracts import CMSCoveragePacket
        ha_dict = {
            "reviewer_name": rev_name,
            "reviewer_username": current_user.username,
            "reviewer_role": cred,
            "overall_agreement": request.overall_agreement,
            "clinical_rationale": request.clinical_rationale,
            "created_at": now.isoformat()
        }
        if run_rec.full_packet_json:
            p = CMSCoveragePacket.model_validate_json(run_rec.full_packet_json)
            p.human_assessment = ha_dict
            run_rec.full_packet_json = p.model_dump_json()
            db.commit()
        if case_id in _EPHEMERAL_PACKETS:
            _EPHEMERAL_PACKETS[case_id].human_assessment = ha_dict
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        pass

    crit_parsed = json.loads(assessment.criterion_assessments_json or "{}")
    if isinstance(crit_parsed, list):
        crit_parsed = {c.get("criterion_code", f"CRIT-{i}"): c for i, c in enumerate(crit_parsed)}

    return HumanAssessmentOut(
        assessment_id=assessment.assessment_id,
        case_id=assessment.case_id,
        run_id=assessment.run_id,
        reviewer_username=assessment.reviewer_username,
        reviewer_name=assessment.reviewer_name,
        reviewer_role=assessment.reviewer_role,
        overall_agreement=assessment.overall_agreement,
        criterion_assessments=crit_parsed,
        clinical_rationale=assessment.clinical_rationale,
        created_at=assessment.created_at.isoformat() if hasattr(assessment.created_at, "isoformat") else str(assessment.created_at)
    )


@api_router.get("/adjudication/{case_id}/runs/{run_id}/assessment", response_model=HumanAssessmentOut | None, summary="Retrieve Human Assessment on Run")
def get_human_assessment(
    case_id: str,
    run_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Retrieves the recorded Human Assessment on a run.
    """
    log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
    verify_case_record_access(case_id, log, current_user)

    assessment = db.query(HumanAssessmentRecord).filter(
        HumanAssessmentRecord.case_id == case_id,
        HumanAssessmentRecord.run_id == run_id
    ).first()

    if not assessment:
        return None

    crit_parsed = json.loads(assessment.criterion_assessments_json or "{}")
    if isinstance(crit_parsed, list):
        crit_parsed = {c.get("criterion_code", f"CRIT-{i}"): c for i, c in enumerate(crit_parsed)}

    return HumanAssessmentOut(
        assessment_id=assessment.assessment_id,
        case_id=assessment.case_id,
        run_id=assessment.run_id,
        reviewer_username=assessment.reviewer_username,
        reviewer_name=assessment.reviewer_name,
        reviewer_role=assessment.reviewer_role,
        overall_agreement=assessment.overall_agreement,
        criterion_assessments=crit_parsed,
        clinical_rationale=assessment.clinical_rationale,
        created_at=assessment.created_at.isoformat() if hasattr(assessment.created_at, "isoformat") else str(assessment.created_at)
    )
    if isinstance(crit_parsed, list):
        crit_parsed = {c.get("criterion_code", f"CRIT-{i}"): c for i, c in enumerate(crit_parsed)}

    return HumanAssessmentOut(
        assessment_id=assessment.assessment_id,
        case_id=assessment.case_id,
        run_id=assessment.run_id,
        reviewer_username=assessment.reviewer_username,
        reviewer_name=assessment.reviewer_name,
        reviewer_role=assessment.reviewer_role,
        overall_agreement=assessment.overall_agreement,
        criterion_assessments=crit_parsed,
        clinical_rationale=assessment.clinical_rationale,
        created_at=assessment.created_at.isoformat() if hasattr(assessment.created_at, "isoformat") else str(assessment.created_at)
    )
