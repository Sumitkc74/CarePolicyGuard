from datetime import datetime, timezone
from sqlalchemy import (
    Column, Integer, String, Boolean, Float, Text, DateTime, ForeignKey
)
from sqlalchemy.orm import relationship
from app.db.session import Base

def utcnow():
    return datetime.now(timezone.utc)

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    username = Column(String(100), unique=True, index=True, nullable=False)
    email = Column(String(150), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    role = Column(String(50), nullable=False, default="Clinician")  # Auditor, Clinician, Admin, Credentialing
    full_name = Column(String(150), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)

    # Provisioning & Bootstrap Tracking
    is_demo_user = Column(Boolean, default=False, nullable=False)
    is_bootstrap = Column(Boolean, default=False, nullable=False)
    must_change_password = Column(Boolean, default=False, nullable=False)
    must_setup_mfa = Column(Boolean, default=False, nullable=False)
    provisioned_by = Column(String(150), nullable=True)

    # Medical Professional Credential & Licensure Verification
    npi_number = Column(String(20), nullable=True, index=True)
    medical_license = Column(String(50), nullable=True)
    license_state = Column(String(10), nullable=True)
    credential_title = Column(String(50), nullable=True)  # MD, DO, NP, PA-C, MBBS, CRNA, PharmD
    specialty = Column(String(100), nullable=True)
    organization = Column(String(150), nullable=True)
    is_verified_medical_pro = Column(Boolean, default=False, nullable=False)
    verification_method = Column(String(100), nullable=True)
    verified_at = Column(DateTime(timezone=True), nullable=True)
    verified_by = Column(String(150), nullable=True)
    verification_reference = Column(String(150), nullable=True)
    verification_expires_at = Column(DateTime(timezone=True), nullable=True)

    # Federated OAuth Single Sign-On (Google & Apple)
    oauth_provider = Column(String(50), nullable=True)  # "google", "apple"
    oauth_sub = Column(String(255), nullable=True, index=True)

    # Multi-Factor Authentication (MFA) Fields - Multi-Option Support (Mandatory At Least One)
    phone_number = Column(String(30), nullable=True)
    mfa_enabled = Column(Boolean, default=True, nullable=False)
    mfa_method = Column(String(20), default="email_otp", nullable=False)  # Primary active factor
    mfa_enabled_methods = Column(String(100), default="email_otp", nullable=False)  # Comma-separated enabled factors
    totp_secret = Column(String(64), nullable=True)
    active_otp_code = Column(String(10), nullable=True)
    otp_expires_at = Column(DateTime(timezone=True), nullable=True)

    def get_enabled_mfa_methods(self) -> list:
        raw = self.mfa_enabled_methods or ""
        items = [m.strip() for m in raw.split(",") if m.strip()]
        if not items and self.mfa_method:
            items = [self.mfa_method]
        elif not items:
            items = ["email_otp"]
        
        valid = []
        for m in items:
            if m == "totp_app" and not self.totp_secret:
                continue
            if m == "sms_otp" and not self.phone_number:
                continue
            valid.append(m)
        
        if not valid:
            valid = ["email_otp"]
        return valid

    def add_mfa_method(self, method: str):
        methods = set(self.get_enabled_mfa_methods())
        methods.add(method)
        self.mfa_enabled_methods = ",".join(sorted(list(methods)))
        self.mfa_enabled = True
        self.mfa_method = method

    def remove_mfa_method(self, method: str) -> bool:
        methods = set(self.get_enabled_mfa_methods())
        if method in methods:
            if len(methods) <= 1:
                return False
            methods.remove(method)
            self.mfa_enabled_methods = ",".join(sorted(list(methods)))
            if self.mfa_method == method:
                self.mfa_method = next(iter(methods))
            return True
        return True

    created_at = Column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    adjudication_logs = relationship("AdjudicationLog", back_populates="user")
    sessions = relationship("UserSession", back_populates="user", cascade="all, delete-orphan")


class MfaOtpChallenge(Base):
    """One login OTP challenge: hashed code bound to user + session nonce.

    Single-use: consumed_at is set on success, on attempt-limit, or when a
    newer login invalidates it. Plaintext code is never stored here.
    """
    __tablename__ = "mfa_otp_challenges"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    nonce = Column(String(64), unique=True, index=True, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    method = Column(String(20), nullable=False, default="email_otp")
    code_hash = Column(String(64), nullable=False)
    attempts = Column(Integer, default=0, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    consumed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class MedicarePolicy(Base):
    __tablename__ = "medicare_policies"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    policy_id = Column(String(50), unique=True, index=True, nullable=False)  # e.g., 'NCD-20.4', 'LCD-L33829'
    title = Column(String(255), nullable=False)
    jurisdiction = Column(String(100), nullable=False, default="National")
    # Null = not recorded on the policy definition; never invented.
    effective_date = Column(String(50), nullable=True)
    description = Column(Text, nullable=False)
    category = Column(String(100), nullable=False, default="Cardiology")
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)

    criteria = relationship("PolicyCriterion", back_populates="policy", cascade="all, delete-orphan", order_by="PolicyCriterion.id", lazy="selectin")


class PolicyCriterion(Base):
    __tablename__ = "policy_criteria"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    policy_id = Column(Integer, ForeignKey("medicare_policies.id", ondelete="CASCADE"), nullable=False, index=True)
    criterion_code = Column(String(50), nullable=False, index=True)  # e.g., 'CRIT-1', 'CRIT-EXCL-1'
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=False)
    clinical_intent = Column(Text, nullable=False)
    is_exclusion = Column(Boolean, default=False, nullable=False)
    required_temporal_window = Column(String(150), nullable=False, default="Not specified")
    keywords = Column(Text, nullable=False, default="")  # comma-separated clinical tokens
    min_score = Column(Float, default=0.75, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)

    policy = relationship("MedicarePolicy", back_populates="criteria")


class AdjudicationLog(Base):
    __tablename__ = "adjudication_logs"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    case_id = Column(String(100), unique=True, index=True, nullable=False)
    patient_id_masked = Column(String(100), index=True, nullable=False)
    policy_id = Column(String(50), index=True, nullable=False)
    decision = Column(String(50), index=True, nullable=False)  # APPROVED, DENIED, DEFERRED_TO_HUMAN
    idempotency_key = Column(String(128), index=True, unique=True, nullable=True)
    abstention_status = Column(Boolean, default=False, nullable=False)
    abstention_reason = Column(Text, nullable=True)
    calibrated_confidence = Column(Float, nullable=True)
    sufficiency_score = Column(Float, nullable=True)
    raw_confidence = Column(Float, nullable=False)
    criterion_evaluations_json = Column(Text, nullable=False)
    evidence_spans_json = Column(Text, nullable=False)
    adversarial_audits_json = Column(Text, nullable=False)
    required_clinician_action_notes = Column(Text, nullable=True)
    audit_hash = Column(String(64), index=True, nullable=False)  # SHA-256
    sanitized_ehr_preview = Column(Text, nullable=False)
    execution_time_ms = Column(Float, default=0.0, nullable=False)
    submission_status = Column(String(50), default="PENDING_REVIEW", nullable=False)
    signed_by = Column(String(100), nullable=True)
    signed_at = Column(DateTime(timezone=True), nullable=True)
    payer_transaction_id = Column(String(100), nullable=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    workspace_id = Column(String(64), nullable=True, index=True)  # demo session isolation
    determination_stage = Column(String(50), default="PROVISIONAL", nullable=False)
    is_releasable = Column(Boolean, default=False, nullable=False)
    human_sign_off_status = Column(String(50), default="PENDING_CLINICAL_SIGN_OFF", nullable=False)
    signer_npi = Column(String(20), nullable=True)
    signer_user_id = Column(Integer, nullable=True, index=True)  # immutable signer identity
    signer_credentials = Column(String(50), nullable=True)
    full_adjudication_json = Column(Text, nullable=True)
    full_packet_json = Column(Text, nullable=True)
    full_ehr_text = Column(Text, nullable=True)
    original_system_output_json = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)

    user = relationship("User", back_populates="adjudication_logs")




class AuditEvent(Base):
    """Append-only audit event ledger. Rows are only inserted, never updated."""
    __tablename__ = "audit_events"
    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    event_id = Column(String(64), unique=True, index=True, nullable=False)
    case_id = Column(String(100), index=True, nullable=True)
    patient_id_masked = Column(String(100), nullable=True)
    event_type = Column(String(64), index=True, nullable=False)
    actor_user_id = Column(Integer, nullable=True, index=True)  # immutable actor identity
    actor_role = Column(String(50), nullable=True)
    details = Column(Text, nullable=True)
    audit_hash = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)


class UserSession(Base):
    __tablename__ = "user_sessions"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    session_id = Column(String(64), unique=True, index=True, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    device_name = Column(String(150), nullable=False, default="Unknown Device / Web")
    ip_address = Column(String(50), nullable=True)
    is_revoked = Column(Boolean, default=False, nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)
    last_active_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user = relationship("User", back_populates="sessions")


class DeferralQueueRecord(Base):
    __tablename__ = "deferral_queue_records"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    case_id = Column(String(100), unique=True, index=True, nullable=False)
    patient_id_masked = Column(String(100), index=True, nullable=False)
    policy_id = Column(String(50), index=True, nullable=False)
    policy_title = Column(String(255), nullable=False)
    provisional_decision = Column(String(50), nullable=False)
    missing_criteria_json = Column(Text, nullable=False, default="[]")
    insufficient_criteria_json = Column(Text, nullable=False, default="[]")
    action_required_questions_json = Column(Text, nullable=False, default="[]")
    audit_hash = Column(String(64), index=True, nullable=False)
    current_state = Column(String(50), default="PENDING_EVIDENCE", nullable=False)
    assigned_to_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class CredentialingAuditLog(Base):
    __tablename__ = "credentialing_audit_logs"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    event_id = Column(String(100), unique=True, index=True, nullable=False)
    clinician_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    clinician_email = Column(String(150), nullable=False)
    actor_id = Column(Integer, nullable=True)
    actor_username = Column(String(150), nullable=False)
    actor_role = Column(String(50), nullable=False)
    action = Column(String(50), nullable=False)  # "VERIFIED", "REJECTED", "REVOKED", "DOWNGRADED", "PROVISIONED"
    verification_method = Column(String(100), nullable=False)
    evidence_reference = Column(String(150), nullable=True)
    previous_state = Column(String(50), nullable=True)
    new_state = Column(String(50), nullable=False)
    notes = Column(Text, nullable=True)
    audit_hash = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)


class InAppNotification(Base):
    __tablename__ = "in_app_notifications"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    case_id = Column(String(100), index=True, nullable=False)
    policy_id = Column(String(50), nullable=False)
    decision = Column(String(50), nullable=False)
    title = Column(String(255), nullable=False)
    message = Column(Text, nullable=False)
    is_read = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)


class EvaluationRun(Base):
    """
    Persisted evaluation run record (Task 3).
    Each evaluation (or re-evaluation / addendum) creates an immutable run entry,
    preserving historical evaluation outcomes, evidence citations, and versions.
    """
    __tablename__ = "evaluation_runs"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    run_id = Column(String(100), unique=True, index=True, nullable=False)
    case_id = Column(String(100), index=True, nullable=False)
    run_number = Column(Integer, default=1, nullable=False)
    policy_id = Column(String(50), index=True, nullable=False)
    # No default: null when no version was recorded on the policy definition.
    policy_version = Column(String(50), nullable=True)
    engine_version = Column(String(100), nullable=True)  # null = not recorded at evaluation time
    policy_snapshot_json = Column(Text, nullable=True)  # catalog metadata as recorded at evaluation
    note_version = Column(String(64), nullable=False)  # SHA-256 hash of sanitized EHR note text
    decision = Column(String(50), index=True, nullable=False)
    determination_stage = Column(String(50), default="PROVISIONAL", nullable=False)
    is_releasable = Column(Boolean, default=False, nullable=False)
    human_sign_off_status = Column(String(50), default="PENDING_CLINICAL_SIGN_OFF", nullable=False)
    audit_hash = Column(String(64), index=True, nullable=False)
    criterion_evaluations_json = Column(Text, nullable=False, default="[]")
    evidence_spans_json = Column(Text, nullable=False, default="[]")
    adversarial_audits_json = Column(Text, nullable=False, default="[]")
    full_adjudication_json = Column(Text, nullable=True)
    full_packet_json = Column(Text, nullable=True)
    sanitized_ehr_preview = Column(Text, nullable=False)
    execution_time_ms = Column(Float, default=0.0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)

    human_assessments = relationship("HumanAssessmentRecord", back_populates="run", cascade="all, delete-orphan")


class HumanAssessmentRecord(Base):
    """
    Separate clinician reviewer assessment record (Task 4).
    Distinct from the autonomous system output, recording reviewer agreement/disagreement
    per criterion or overall with clinical rationale, attached to an exact evaluation run.
    """
    __tablename__ = "human_assessment_records"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    assessment_id = Column(String(100), unique=True, index=True, nullable=False)
    case_id = Column(String(100), index=True, nullable=False)
    run_id = Column(String(100), ForeignKey("evaluation_runs.run_id", ondelete="CASCADE"), nullable=False, index=True)
    reviewer_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewer_username = Column(String(100), nullable=False)
    reviewer_name = Column(String(100), nullable=False)
    reviewer_role = Column(String(50), nullable=False)
    overall_agreement = Column(String(50), nullable=False)  # AGREE, DISAGREE, PARTIALLY_AGREE, NEEDS_CLARIFICATION
    criterion_assessments_json = Column(Text, nullable=False, default="{}")
    clinical_rationale = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    run = relationship("EvaluationRun", back_populates="human_assessments")
    reviewer = relationship("User")


class ConsentRecord(Base):
    """Persisted user consent record for registration, Terms modal, and case submissions."""
    __tablename__ = "consent_records"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    username = Column(String(150), nullable=True, index=True)
    consent_type = Column(String(50), nullable=False, index=True)
    terms_version = Column(String(50), nullable=False, default="2026-11-26")
    case_id = Column(String(100), nullable=True, index=True)
    consented_at = Column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)


class UserProfileAuditLog(Base):
    """Audit trail for user-initiated profile corrections."""
    __tablename__ = "user_profile_audit_logs"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    changed_fields_json = Column(Text, nullable=False)
    changed_at = Column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)


class LoginThrottleRecord(Base):
    """DB-persisted failed-login counter & temporary lockout (multi-worker safe)."""
    __tablename__ = "login_throttle_records"

    throttle_key = Column(String(255), primary_key=True)
    failed_attempts = Column(Integer, default=0, nullable=False)
    window_started_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    locked_until = Column(DateTime(timezone=True), nullable=True)
