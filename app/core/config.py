import logging
import os
from pathlib import Path
from typing import Any

from dotenv import dotenv_values
from pydantic import field_validator
from pydantic_settings import BaseSettings

from app.core.tau_value_model import TAU_EMERGENCY_FALLBACK, resolve_operative_tau

_config_logger = logging.getLogger(__name__)


def resolve_umls_api_key(env_path: Path | str = ".env") -> tuple[str, str]:
    """
    Resolve UMLS_API_KEY without exposing secret values.
    Precedence:
    1. Explicit test override when PYTEST_CURRENT_TEST is active and UMLS_API_KEY is in os.environ.
    2. Non-empty UMLS_API_KEY in .env (warns if a differing inherited os.environ key is also present).
    3. Inherited os.environ UMLS_API_KEY.
    4. Empty string ("none") -> fail closed.
    """
    env_val = os.environ.get("UMLS_API_KEY")
    if os.environ.get("PYTEST_CURRENT_TEST") and env_val is not None:
        cleaned = env_val.strip()
        return cleaned, ("environment" if cleaned else "none")

    dotenv_val = ""
    path = Path(env_path)
    if path.is_file():
        dotenv_val = (dotenv_values(path).get("UMLS_API_KEY") or "").strip()

    if dotenv_val:
        if env_val is not None and env_val.strip() != dotenv_val:
            _config_logger.warning(
                "UMLS_API_KEY is set in both .env and inherited environment; preferring .env configuration."
            )
        return dotenv_val, ".env"

    if env_val and env_val.strip():
        return env_val.strip(), "environment"
    return "", "none"

INSECURE_SECRET_PLACEHOLDERS: set[str] = {
    "",
    "carepolicyguard-deterministic-clinical-secret-key-3849104812",
    "change_me",
    "changeme",
    "secret",
    "password",
    "insecure",
}


class Settings(BaseSettings):
    PROJECT_NAME: str = "CarePolicyGuard"
    VERSION: str = "1.0.0"
    DESCRIPTION: str = "Policy-Aware Multi-Agent Clinical Evidence & Coverage Verification Engine"
    API_V1_PREFIX: str = "/api/v1"

    # Security & Tokens: Mandatory cryptographic secret without default fallback
    SECRET_KEY: str = ""
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # 24 hours

    # Persistence: Local non-credential file-based SQLite default for zero-config local development and testing.
    # Structural audit: Scheme is file-based (sqlite), contains zero credentials (no username or password),
    # points to a local relative path, and executes strictly on local disk with no remote network reachability.
    # Enterprise or containerized deployments must override this with an authenticated PostgreSQL connection string.
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./carepolicyguard.db")

    # Clinical Multi-Agent & Value-Oriented Abstention Calibration (v131)
    # Explicit Clinical Utility Unit (CUU) value-model parameters with safety-first defaults:
    # - TAU_BENEFIT_CORRECT (+1.0 CUU): timely autonomous coverage adjudication
    # - TAU_COST_FALSE_APPROVAL (-10.0 CUU): improper authorization of invasive/costly care (10:1 safety asymmetry)
    # - TAU_COST_FALSE_DENIAL (-2.0 CUU): delayed care requiring appeal
    # - TAU_COST_DEFERRAL (-0.25 CUU): human auditor review cost
    # Operative ABSTENTION_THRESHOLD is derived dynamically from these parameters + dev Platt calibration.
    # TAU_EMERGENCY_FALLBACK (0.85) is used ONLY if value-model derivation fails.
    TAU_BENEFIT_CORRECT: float = float(os.getenv("TAU_BENEFIT_CORRECT", "1.0"))
    TAU_COST_FALSE_APPROVAL: float = float(os.getenv("TAU_COST_FALSE_APPROVAL", "10.0"))
    TAU_COST_FALSE_DENIAL: float = float(os.getenv("TAU_COST_FALSE_DENIAL", "2.0"))
    TAU_COST_DEFERRAL: float = float(os.getenv("TAU_COST_DEFERRAL", "0.25"))
    TAU_EMERGENCY_FALLBACK: float = TAU_EMERGENCY_FALLBACK
    ABSTENTION_THRESHOLD: float = (
        float(os.environ["ABSTENTION_THRESHOLD"])
        if "ABSTENTION_THRESHOLD" in os.environ
        else resolve_operative_tau(
            benefit_correct=float(os.getenv("TAU_BENEFIT_CORRECT", "1.0")),
            cost_false_approval=float(os.getenv("TAU_COST_FALSE_APPROVAL", "10.0")),
            cost_false_denial=float(os.getenv("TAU_COST_FALSE_DENIAL", "2.0")),
            cost_deferral=float(os.getenv("TAU_COST_DEFERRAL", "0.25")),
        )[0]
    )
    TAU_VALUE_MODEL_METADATA: dict[str, Any] = resolve_operative_tau(
        benefit_correct=float(os.getenv("TAU_BENEFIT_CORRECT", "1.0")),
        cost_false_approval=float(os.getenv("TAU_COST_FALSE_APPROVAL", "10.0")),
        cost_false_denial=float(os.getenv("TAU_COST_FALSE_DENIAL", "2.0")),
        cost_deferral=float(os.getenv("TAU_COST_DEFERRAL", "0.25")),
    )[1]
    ENABLE_PHI_MASKING: bool = True

    # LLM Inference Gateway (OpenAI-compatible, Ollama, vLLM, or Gemini)
    # HIPAA & Privacy Guardrail: Hard default-off for network egress of clinical text
    ENABLE_REMOTE_LLM_EGRESS: bool = os.getenv("ENABLE_REMOTE_LLM_EGRESS", "false").lower() in ("true", "1", "yes")
    LLM_API_KEY: str = os.getenv("LLM_API_KEY", "")
    UMLS_API_KEY: str = ""
    UMLS_KEY_SOURCE: str = "none"
    UMLS_VERSION: str = os.getenv("UMLS_VERSION", "2024AB")
    LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/")
    LLM_MODEL: str = os.getenv("LLM_MODEL", "gemini-1.5-flash")
    LLM_TEMPERATURE: float = float(os.getenv("LLM_TEMPERATURE", "0.7"))
    LLM_SAMPLE_PASSES: int = int(os.getenv("LLM_SAMPLE_PASSES", "3"))

    # Local Ollama LLM Proposal Agent (Task 1: AI inside the system behind deterministic gates)
    # Default-off; when enabled, connects to local Ollama runtime only (no remote egress)
    ENABLE_LLM_PROPOSAL_STEP: bool = os.getenv("ENABLE_LLM_PROPOSAL_STEP", "false").lower() in ("true", "1", "yes")
    LOCAL_LLM_URL: str = os.getenv("LOCAL_LLM_URL", "http://localhost:11434/v1/chat/completions")
    LOCAL_LLM_MODEL: str = os.getenv("LOCAL_LLM_MODEL", "qwen2.5:3b")
    LOCAL_LLM_JUDGE_MODEL: str = os.getenv("LOCAL_LLM_JUDGE_MODEL", os.getenv("LOCAL_LLM_MODEL", "qwen2.5:3b"))
    LOCAL_LLM_TIMEOUT_SECONDS: float = float(os.getenv("LOCAL_LLM_TIMEOUT_SECONDS", "5.0"))

    # Agent 3 verifier (adversarial audit/debate + semantic-support
    # disqualification). Default ON = current behaviour exactly.
    # ENABLE_VERIFIER=false is a RESEARCH ABLATION ONLY (paired verifier
    # on/off comparison, docs/VERIFIER_ABLATION.md): Gate A exact-span
    # grounding still runs in both arms. Forced back ON in production and
    # in hosted-demo mode (ENABLE_REMOTE_LLM_EGRESS=true) by the validator
    # below, so a deployed/demo system can never run unverified.
    ENABLE_VERIFIER: bool = os.getenv("ENABLE_VERIFIER", "true").lower() in ("true", "1", "yes")

    # SapBERT embedding backend: "torch" (default, local/benchmark) or
    # "onnx" (slim hosted image; artifacts in SAPBERT_ONNX_DIR)
    EMBEDDING_BACKEND: str = os.getenv("EMBEDDING_BACKEND", "torch")
    SAPBERT_ONNX_DIR: str = os.getenv("SAPBERT_ONNX_DIR", "/opt/sapbert-onnx")

    # Hosted synthetic-demo guardrails (enforced only when
    # ENABLE_REMOTE_LLM_EGRESS=true; protect the free hosted-API quota)
    DEMO_ADJUDICATE_RATE_PER_HOUR: int = int(os.getenv("DEMO_ADJUDICATE_RATE_PER_HOUR", "30"))
    DEMO_DAILY_ADJUDICATE_CAP: int = int(os.getenv("DEMO_DAILY_ADJUDICATE_CAP", "200"))
    # Batch webhooks: only these exact operator-configured destinations
    # may receive outbound calls (comma-separated). Empty = webhooks off.
    APPROVED_WEBHOOK_URLS: list[str] = [
        u.strip() for u in os.getenv("APPROVED_WEBHOOK_URLS", "").split(",") if u.strip()
    ]

    # CORS & Networking
    HOST: str = os.getenv("HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PORT", "8000"))
    BACKEND_CORS_ORIGINS: list[str] = [
        o.strip() for o in os.getenv(
            "BACKEND_CORS_ORIGINS",
            "https://carepolicyguard.sumitkc74.com.np"
            if os.getenv("ENVIRONMENT", "development").lower() == "production"
            else "*",
        ).split(",") if o.strip()
    ]

    # Live Email Delivery (SMTP)
    SMTP_ENABLED: bool = os.getenv("SMTP_ENABLED", "false").lower() in ("true", "1", "yes")
    SMTP_HOST: str = os.getenv("SMTP_HOST", "smtp.gmail.com")
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER: str = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD: str = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM_EMAIL: str = os.getenv("SMTP_FROM_EMAIL", "auth@carepolicyguard.med")

    # OAuth Single Sign-On (Google)
    GOOGLE_CLIENT_ID: str = os.getenv("GOOGLE_CLIENT_ID", "")
    GOOGLE_CLIENT_SECRET: str = os.getenv("GOOGLE_CLIENT_SECRET", "")

    # Demo User Seeding (Strictly dev-only; passwords must come from environment with no default fallbacks)
    SEED_DEMO_USERS: bool = os.getenv("SEED_DEMO_USERS", "false").lower() in ("true", "1", "yes")
    DEMO_ADMIN_PASSWORD: str = os.getenv("DEMO_ADMIN_PASSWORD", "")
    DEMO_AUDITOR_PASSWORD: str = os.getenv("DEMO_AUDITOR_PASSWORD", "")
    DEMO_CLINICIAN_PASSWORD: str = os.getenv("DEMO_CLINICIAN_PASSWORD", "")
    DEMO_DOCTOR_PASSWORD: str = os.getenv("DEMO_DOCTOR_PASSWORD", "")

    # Environment & Deployment Mode
    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development")
    DEBUG: bool = os.getenv(
        "DEBUG",
        "false" if os.getenv("ENVIRONMENT", "development").lower() == "production" else "true",
    ).lower() in ("true", "1", "yes")

    @field_validator("DEBUG", mode="before")
    @classmethod
    def validate_debug(cls, v: Any) -> bool:
        if isinstance(v, bool):
            return v
        return str(v).lower() in ("true", "1", "yes", "dev", "development")

    # Retention & Minimization Policies (HIPAA 45 CFR § 164.502(b), § 164.526)
    RETENTION_DAYS_ADJUDICATION: int = int(os.getenv("RETENTION_DAYS_ADJUDICATION", "30"))
    RETENTION_DAYS_QUEUE: int = int(os.getenv("RETENTION_DAYS_QUEUE", "14"))

    # Development-only MFA delivery channel (Forbidden in production)
    DEV_OTP_DELIVERY_ENABLED: bool = os.getenv("DEV_OTP_DELIVERY_ENABLED", "false").lower() in ("true", "1", "yes")

    # Development-only Mock OAuth Acceptance (Strictly prohibited in production)
    DEV_MOCK_OAUTH_ENABLED: bool = os.getenv("DEV_MOCK_OAUTH_ENABLED", "false").lower() in ("true", "1", "yes")

    # Production First-Admin Bootstrap (One-time, closes permanently once first admin exists)
    BOOTSTRAP_ADMIN_EMAIL: str = os.getenv("BOOTSTRAP_ADMIN_EMAIL", "")
    BOOTSTRAP_ADMIN_PASSWORD: str = os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "")

    # Credentialing & Licensure Verification Validity Period (Days until re-verification required)
    CREDENTIAL_VERIFICATION_VALIDITY_DAYS: int = int(os.getenv("CREDENTIAL_VERIFICATION_VALIDITY_DAYS", "365"))

    @field_validator("ENABLE_VERIFIER", mode="after")
    @classmethod
    def validate_enable_verifier(cls, v: bool) -> bool:
        # Verifier-off is a local research ablation only. Production and
        # the hosted synthetic demo (remote egress on) always run verified.
        env = os.getenv("ENVIRONMENT", "development").lower()
        hosted = os.getenv("ENABLE_REMOTE_LLM_EGRESS", "false").lower() in ("true", "1", "yes")
        if env == "production" or hosted:
            if not v:
                _config_logger.warning(
                    "[SECURITY ALERT]: ENABLE_VERIFIER=false is prohibited in production "
                    "and hosted-demo mode. Forcing verifier ON."
                )
            return True
        return v

    @field_validator("DEV_MOCK_OAUTH_ENABLED", mode="after")
    @classmethod
    def validate_dev_mock_oauth(cls, v: bool) -> bool:
        env = os.getenv("ENVIRONMENT", "development").lower()
        debug_val = os.getenv("DEBUG", "true").lower() in ("true", "1", "yes")
        if env == "production" or not debug_val:
            if v:
                import logging
                logging.getLogger("app.core.config").warning(
                    "[SECURITY ALERT]: DEV_MOCK_OAUTH_ENABLED is strictly prohibited when ENVIRONMENT=production or DEBUG=False. Forcing to False."
                )
            return False
        return v

    @field_validator("DEV_OTP_DELIVERY_ENABLED", mode="after")
    @classmethod
    def validate_dev_otp(cls, v: bool) -> bool:
        env = os.getenv("ENVIRONMENT", "development").lower()
        debug_val = os.getenv("DEBUG", "true").lower() in ("true", "1", "yes")
        if env == "production" or not debug_val:
            if v:
                import logging
                logging.getLogger("app.core.config").warning(
                    "[SECURITY ALERT]: DEV_OTP_DELIVERY_ENABLED is strictly prohibited when ENVIRONMENT=production or DEBUG=False. Forcing to False."
                )
            return False
        return v


    @field_validator("SECRET_KEY", mode="before")
    @classmethod
    def validate_secret_key(cls, v: Any) -> str:
        key = str(v or "").strip()
        if not key or key in INSECURE_SECRET_PLACEHOLDERS:
            raise ValueError(
                "SECRET_KEY environment variable is required and cannot be empty or an insecure default placeholder. "
                "Set the SECRET_KEY environment variable (e.g. generate via: python -c 'import secrets; print(secrets.token_urlsafe(48))')."
            )
        return key

    def model_post_init(self, __context: Any, /) -> None:
        env_file = self.model_config.get("env_file", ".env")
        key, source = resolve_umls_api_key(env_file)
        self.UMLS_API_KEY = key
        self.UMLS_KEY_SOURCE = source

    model_config = {
        "env_file": ".env",
        "case_sensitive": True,
        "extra": "ignore"
    }


settings = Settings()
