from sqlalchemy.orm import Session
from app.core.config import settings, INSECURE_SECRET_PLACEHOLDERS
from app.core.security import get_password_hash, UserRole
from app.db.models import User, MedicarePolicy, PolicyCriterion


def seed_demo_users(db: Session):
    """
    Seeds initial demo evaluation users.
    STRICT SECURITY REQUIREMENT:
    This function ONLY executes when SEED_DEMO_USERS is explicitly enabled in environment.
    All demo account passwords must come from environment variables with no default fallback.
    """
    if not settings.SEED_DEMO_USERS:
        return

    demo_passwords = {
        "admin": settings.DEMO_ADMIN_PASSWORD,
        "auditor": settings.DEMO_AUDITOR_PASSWORD,
        "clinician": settings.DEMO_CLINICIAN_PASSWORD,
        "doctor": settings.DEMO_DOCTOR_PASSWORD,
    }

    missing_roles = [
        role for role, pwd in demo_passwords.items()
        if not pwd or pwd.strip() in INSECURE_SECRET_PLACEHOLDERS
    ]

    if missing_roles:
        raise ValueError(
            f"SEED_DEMO_USERS is enabled, but passwords for roles {missing_roles} "
            f"are missing or set to insecure defaults. Demo passwords must be supplied via "
            f"environment variables (DEMO_ADMIN_PASSWORD, DEMO_AUDITOR_PASSWORD, DEMO_CLINICIAN_PASSWORD, "
            f"DEMO_DOCTOR_PASSWORD) with no default fallbacks."
        )

    demo_users = [
        {
            "username": "admin@carepolicyguard.med",
            "email": "admin@carepolicyguard.med",
            "password": settings.DEMO_ADMIN_PASSWORD,
            "role": UserRole.ADMIN.value,
            "mfa_enabled": True,
            "mfa_method": "email_otp"
        },
        {
            "username": "auditor@medicare.cms.gov",
            "email": "auditor@medicare.cms.gov",
            "password": settings.DEMO_AUDITOR_PASSWORD,
            "role": UserRole.AUDITOR.value,
            "mfa_enabled": True,
            "mfa_method": "email_otp"
        },
        {
            "username": "clinician@hospital.org",
            "email": "clinician@hospital.org",
            "password": settings.DEMO_CLINICIAN_PASSWORD,
            "role": UserRole.CLINICIAN.value,
            # Demo account only: no invented NPI, licence, credential,
            # specialty, organization, or verification claim.
            "mfa_enabled": True,
            "mfa_method": "email_otp"
        },
        {
            "username": "doctor@hospital.org",
            "email": "doctor@hospital.org",
            "password": settings.DEMO_DOCTOR_PASSWORD,
            "role": UserRole.CLINICIAN.value,
            "mfa_enabled": True,
            "mfa_method": "email_otp",
            "mfa_enabled_methods": "email_otp,totp_app"
        }
    ]

    from app.services.mfa_service import MFAService

    for u_data in demo_users:
        totp_sec = MFAService.generate_totp_secret() if "totp_app" in u_data.get("mfa_enabled_methods", "") else None
        existing = db.query(User).filter(User.username == u_data["username"]).first()
        if not existing:
            user = User(
                username=u_data["username"],
                email=u_data["email"],
                hashed_password=get_password_hash(u_data["password"]),
                role=u_data["role"],
                npi_number=u_data.get("npi_number"),
                medical_license=u_data.get("medical_license"),
                license_state=u_data.get("license_state"),
                credential_title=u_data.get("credential_title"),
                specialty=u_data.get("specialty"),
                organization=u_data.get("organization"),
                is_verified_medical_pro=u_data.get("is_verified_medical_pro", False),
                verification_method=u_data.get("verification_method"),
                mfa_enabled=u_data.get("mfa_enabled", False),
                mfa_method=u_data.get("mfa_method"),
                mfa_enabled_methods=u_data.get("mfa_enabled_methods"),
                totp_secret=totp_sec,
                is_active=True,
                is_demo_user=True,
                is_bootstrap=False
            )
            db.add(user)
        else:
            existing.hashed_password = get_password_hash(u_data["password"])
            existing.is_demo_user = True
            # Clear any identity/verification fabricated by older seeds.
            existing.npi_number = None
            existing.medical_license = None
            existing.license_state = None
            existing.credential_title = None
            existing.specialty = None
            existing.organization = None
            existing.is_verified_medical_pro = False
            existing.verification_method = None
            existing.verified_at = None
            existing.verified_by = None
            existing.verification_reference = None
            existing.verification_expires_at = None
            if totp_sec:
                existing.totp_secret = totp_sec
                existing.mfa_enabled_methods = u_data.get("mfa_enabled_methods")
    db.commit()


HOSTED_DEMO_CLINICIAN_USERNAME = "demo.clinician"


def seed_hosted_demo_clinician(db: Session):
    """Seed ONLY the public hosted-demo clinician (synthetic data only).

    Password comes from DEMO_CLINICIAN_PASSWORD env, never hardcoded.
    Idempotent: re-running updates password/role. MFA stays ON (email_otp);
    in hosted mode the login screen shows the single-use OTP so visitors
    can complete the second factor.
    No admin/auditor account is created in hosted-demo mode.
    """
    password = settings.DEMO_CLINICIAN_PASSWORD
    if not password or password.strip() in INSECURE_SECRET_PLACEHOLDERS:
        raise ValueError(
            "Hosted demo mode requires DEMO_CLINICIAN_PASSWORD env var "
            "(no default fallback)."
        )
    existing = db.query(User).filter(
        User.username == HOSTED_DEMO_CLINICIAN_USERNAME
    ).first()
    if existing is None:
        db.add(User(
            username=HOSTED_DEMO_CLINICIAN_USERNAME,
            email="demo.clinician@carepolicyguard.demo",
            hashed_password=get_password_hash(password),
            role=UserRole.CLINICIAN.value,
            credential_title=None,
            specialty="Demo Clinician",
            organization="CarePolicyGuard Synthetic Demo",
            # Synthetic demo account: not a verified medical professional.
            # It may complete the demo sign-off step only as a labelled
            # simulated demo clinician (no NPI/credential/verified claim).
            is_verified_medical_pro=False,
            verification_method=None,
            mfa_enabled=True,
            mfa_method="email_otp",
            mfa_enabled_methods="email_otp",
            must_setup_mfa=False,
            is_active=True,
            is_demo_user=True,
            is_bootstrap=False,
        ))
    else:
        existing.hashed_password = get_password_hash(password)
        existing.role = UserRole.CLINICIAN.value
        existing.mfa_enabled = True
        existing.mfa_method = "email_otp"
        existing.mfa_enabled_methods = "email_otp"
        existing.must_setup_mfa = False
        existing.is_active = True
        existing.is_demo_user = True
        # Clear identity/verification fabricated by older seeds.
        existing.npi_number = None
        existing.medical_license = None
        existing.license_state = None
        existing.credential_title = None
        existing.is_verified_medical_pro = False
        existing.verification_method = None
        existing.verified_at = None
        existing.verified_by = None
        existing.verification_reference = None
        existing.verification_expires_at = None
    db.commit()


def seed_policies(db: Session):
    """
    Seeds CMS Medicare National and Local Coverage Determinations (NCDs and LCDs).
    """
    from app.services.declarative_engine import DeclarativePolicyEngine
    declarative_policies = DeclarativePolicyEngine.get_all_policies()

    for p in declarative_policies:
        pol = db.query(MedicarePolicy).filter(MedicarePolicy.policy_id == p.policy_id).first()
        if not pol:
            pol = MedicarePolicy(
                policy_id=p.policy_id,
                title=p.title,
                jurisdiction=p.jurisdiction,
                effective_date=p.effective_date,
                category=p.category,
                description=p.description
            )
            db.add(pol)
            db.commit()
            db.refresh(pol)
        else:
            pol.title = p.title
            pol.jurisdiction = p.jurisdiction
            pol.effective_date = p.effective_date
            pol.category = p.category
            pol.description = p.description
            db.commit()

        # Synchronize criteria from canonical declarative JSON schemas
        existing_criteria_map = {c.criterion_code: c for c in pol.criteria}
        active_codes = set()
        for c in p.criteria:
            active_codes.add(c.criterion_code)
            kw_str = ", ".join(c.entity_names)
            if c.criterion_code in existing_criteria_map:
                crit = existing_criteria_map[c.criterion_code]
                crit.name = c.name
                crit.description = c.description
                crit.clinical_intent = c.clinical_intent
                crit.is_exclusion = c.is_exclusion
                crit.required_temporal_window = c.required_temporal_window
                crit.keywords = kw_str
                crit.min_score = c.min_score
            else:
                crit = PolicyCriterion(
                    policy_id=pol.id,
                    criterion_code=c.criterion_code,
                    name=c.name,
                    description=c.description,
                    clinical_intent=c.clinical_intent,
                    is_exclusion=c.is_exclusion,
                    required_temporal_window=c.required_temporal_window,
                    keywords=kw_str,
                    min_score=c.min_score
                )
                db.add(crit)

        # Remove deprecated criteria no longer present in canonical schema
        for code, crit in list(existing_criteria_map.items()):
            if code not in active_codes:
                db.delete(crit)

        db.commit()


def seed_database(db: Session):
    """
    Seeds CMS Medicare National and Local Coverage Determinations (NCDs and LCDs).
    Only seeds demo evaluation users if SEED_DEMO_USERS is explicitly enabled in environment.
    """
    seed_policies(db)
    from app.core.llm_egress import hosted_demo_mode
    if hosted_demo_mode():
        # Public synthetic demo: clinician-only account, never the
        # admin/auditor demo set, even if SEED_DEMO_USERS is set.
        seed_hosted_demo_clinician(db)
    elif settings.SEED_DEMO_USERS:
        seed_demo_users(db)
