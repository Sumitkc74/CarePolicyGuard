import os
from contextlib import asynccontextmanager, contextmanager
from fastapi import FastAPI, Depends, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.core.config import INSECURE_SECRET_PLACEHOLDERS, settings
from app.core.logging_config import configure_structured_logging
from app.db.session import engine, SessionLocal, Base, get_db
from app.db.seed import seed_database
from app.api.routes import api_router

@contextmanager
def startup_db_lock():
    lock_file = None
    try:
        if os.name != "nt":
            import fcntl
            lock_path = "/tmp/carepolicyguard_db_init.lock"
            lock_file = open(lock_path, "w")
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        yield
    except Exception as lock_err:
        print(f"[-] Startup DB lock warning: {lock_err}")
        yield
    finally:
        if lock_file:
            try:
                import fcntl
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
                lock_file.close()
            except Exception:
                pass

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Configure HIPAA-compliant structured JSON logging
    configure_structured_logging()

    # Fail-fast startup validation for required cryptographic secret
    if not settings.SECRET_KEY or settings.SECRET_KEY in INSECURE_SECRET_PLACEHOLDERS:
        raise RuntimeError(
            "FATAL: SECRET_KEY environment variable is missing, empty, or using an insecure default. "
            "A cryptographic secret is required to start CarePolicyGuard. "
            "Generate one using: python -c 'import secrets; print(secrets.token_urlsafe(48))'"
        )

    # 1. Startup: Create DB schema & seed CMS policies and demo credentials with cross-process serialization
    with startup_db_lock():
        print(f"[*] Initializing {settings.PROJECT_NAME} v{settings.VERSION}...")
        try:
            Base.metadata.create_all(bind=engine)
        except Exception as ddl_err:
            if "already exists" in str(ddl_err).lower():
                pass
            else:
                raise ddl_err
        
        # Ensure SQLite columns for User model are present in existing DB files
        try:
            from sqlalchemy import text
            with engine.connect() as conn:
                res = conn.execute(text("PRAGMA table_info(users)"))
                cols = [r[1] for r in res.fetchall()]
                new_cols = [
                    ("full_name", "VARCHAR(150)"),
                    ("npi_number", "VARCHAR(20)"),
                    ("medical_license", "VARCHAR(50)"),
                    ("license_state", "VARCHAR(10)"),
                    ("credential_title", "VARCHAR(50)"),
                    ("specialty", "VARCHAR(100)"),
                    ("organization", "VARCHAR(150)"),
                    ("is_verified_medical_pro", "BOOLEAN DEFAULT 0"),
                    ("verification_method", "VARCHAR(100)"),
                    ("mfa_enabled_methods", "VARCHAR(100) DEFAULT 'email_otp'"),
                    ("oauth_provider", "VARCHAR(50)"),
                    ("oauth_sub", "VARCHAR(255)"),
                    ("is_demo_user", "BOOLEAN DEFAULT 0"),
                    ("is_bootstrap", "BOOLEAN DEFAULT 0"),
                    ("must_change_password", "BOOLEAN DEFAULT 0"),
                    ("must_setup_mfa", "BOOLEAN DEFAULT 0"),
                    ("provisioned_by", "VARCHAR(150)"),
                    ("verified_at", "TIMESTAMP"),
                    ("verified_by", "VARCHAR(150)"),
                    ("verification_reference", "VARCHAR(150)"),
                    ("verification_expires_at", "TIMESTAMP")
                ]
                for col_name, col_type in new_cols:
                    if cols and col_name not in cols:
                        try:
                            conn.execute(text(f"ALTER TABLE users ADD COLUMN {col_name} {col_type}"))
                        except Exception:
                            pass

                res_adj = conn.execute(text("PRAGMA table_info(adjudication_logs)"))
                adj_cols = [r[1] for r in res_adj.fetchall()]
                new_adj_cols = [
                    ("determination_stage", "VARCHAR(50) DEFAULT 'PROVISIONAL'"),
                    ("is_releasable", "BOOLEAN DEFAULT 0"),
                    ("human_sign_off_status", "VARCHAR(50) DEFAULT 'PENDING_CLINICAL_SIGN_OFF'"),
                    ("signer_npi", "VARCHAR(20)"),
                    ("signer_user_id", "INTEGER"),
                    ("signer_credentials", "VARCHAR(50)"),
                    ("full_adjudication_json", "TEXT"),
                    ("full_packet_json", "TEXT"),
                    ("full_ehr_text", "TEXT"),
                    ("original_system_output_json", "TEXT")
                ]
                for col_name, col_type in new_adj_cols:
                    if adj_cols and col_name not in adj_cols:
                        try:
                            conn.execute(text(f"ALTER TABLE adjudication_logs ADD COLUMN {col_name} {col_type}"))
                        except Exception:
                            pass
                conn.commit()
        except Exception as mig_err:
            print(f"[-] SQLite migration notice: {mig_err}")

        db = SessionLocal()
        try:
            seed_database(db)
            print("[+] Database schema verified and Medicare policies pre-seeded successfully.")

            # Task 1 & Task 4 Security Hardening & Downgrade Migrations
            from app.core.bootstrap import (
                audit_self_registered_admins,
                bootstrap_production_admin,
                is_production_admin_seeded,
                migrate_legacy_unverified_clinicians,
            )

            # 1. Audit and suspend any legacy self-registered admin accounts
            flagged_admins = audit_self_registered_admins(db)
            if flagged_admins:
                print(f"[!] Security Notice: Flagged and suspended {len(flagged_admins)} legacy self-registered Admin accounts.")

            # 2. Downgrade legacy format-only and OAuth-verified clinicians to pending (unverified)
            downgraded = migrate_legacy_unverified_clinicians(db)
            if downgraded:
                print(f"[*] Security Migration: Downgraded {len(downgraded)} legacy self-asserted/OAuth clinicians to unverified pending primary-source review.")

            # 3. Environment-driven First-Admin Bootstrap (if configured and not already seeded)
            if settings.BOOTSTRAP_ADMIN_EMAIL and settings.BOOTSTRAP_ADMIN_PASSWORD:
                if not is_production_admin_seeded(db):
                    bootstrap_production_admin(
                        db=db,
                        email=settings.BOOTSTRAP_ADMIN_EMAIL,
                        password=settings.BOOTSTRAP_ADMIN_PASSWORD
                    )
                    print(f"[+] Production bootstrap admin created for '{settings.BOOTSTRAP_ADMIN_EMAIL}'.")
                else:
                    print("[*] Production admin already exists; environment bootstrap is closed.")
        except Exception as e:
            print(f"[-] Database seeding warning: {e}")
            if settings.SEED_DEMO_USERS or settings.ENABLE_REMOTE_LLM_EGRESS:
                raise e
        finally:
            db.close()

    yield

    # 2. Shutdown
    print(f"[*] Shutting down {settings.PROJECT_NAME}...")

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description=settings.DESCRIPTION,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc"
)

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# GZip Compression Middleware (Compresses responses >= 1KB by 70-85%)
app.add_middleware(GZipMiddleware, minimum_size=1000)

# OWASP & HIPAA Security Headers Middleware
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=()"
    if request.url.path.startswith("/static") or request.url.path == "/":
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response

# API Routes
from app.api.legal_routes import legal_router
app.include_router(api_router, prefix=settings.API_V1_PREFIX)
app.include_router(legal_router, prefix=settings.API_V1_PREFIX, tags=["Legal & Compliance"])

# Static Files & UI Dashboard
static_dir = os.path.join(os.path.dirname(__file__), "app", "static")
if os.path.exists(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

@app.get("/", include_in_schema=False)
def serve_dashboard():
    """Serves the interactive single-page dashboard."""
    index_file = os.path.join(static_dir, "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file)
    return {"message": f"Welcome to {settings.PROJECT_NAME}. UI index.html not found."}


def _legal_page_shell(title: str, body_html: str) -> HTMLResponse:
    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{title} — CarePolicyGuard</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; max-width: 820px; margin: 40px auto; padding: 0 20px; line-height: 1.6; color: #e2e8f0; background: #0f172a; }}
    h1, h2 {{ color: #38bdf8; }}
    a {{ color: #7dd3fc; }}
    .card {{ background: #1e293b; border: 1px solid #334155; border-radius: 8px; padding: 24px; margin-top: 20px; }}
    nav {{ margin-bottom: 20px; font-size: 0.9rem; }}
  </style>
</head>
<body>
  <nav><a href="/">Dashboard</a> &bull; <a href="/privacy">Privacy Policy</a> &bull; <a href="/terms">Terms of Service</a> &bull; <a href="/cookies">Cookie Policy</a></nav>
  <div class="card">
    {body_html}
  </div>
</body>
</html>"""
    return HTMLResponse(content=html_doc, status_code=200)


@app.get("/privacy", response_class=HTMLResponse, include_in_schema=False)
def serve_privacy_policy():
    """Standalone Privacy Policy page."""
    return _legal_page_shell(
        "Privacy Policy",
        """
        <h1>Privacy Policy</h1>
        <p><strong>Research Prototype Notice:</strong> CarePolicyGuard is a research prototype for Medicare prior-authorization coverage decision support and is not for real patient use.</p>
        <h2>What Data We Collect</h2>
        <ul>
          <li><strong>Registration Data:</strong> Email address, 10-digit NPI number, medical license number and state, primary specialty, and hospital/healthcare organization.</li>
          <li><strong>Clinical Case Parameters:</strong> Clinical parameters and progress-note text pasted or submitted per case evaluation.</li>
          <li><strong>Consent &amp; Audit Records:</strong> User ID, timestamp, and terms version when consent is recorded.</li>
        </ul>
        <h2>Why We Collect Each Piece of Data</h2>
        <ul>
          <li><strong>Email &amp; Credentials (NPI, Specialty, Organization):</strong> To authenticate clinical users, enforce role-based access, and support primary-source credentialing verification before sign-off authority is granted.</li>
          <li><strong>Clinical Case Parameters:</strong> To evaluate alignment with published CMS NCD/LCD coverage criteria after HIPAA Safe Harbor de-identification removes direct identifiers.</li>
        </ul>
        <h2>Third-Party Services</h2>
        <ul>
          <li><strong>Google Fonts &amp; Google Sign-In:</strong> Google Fonts and the Google Sign-In client library load on every page. If you choose Google Sign-In, Google receives authentication telemetry and may set Google cookies.</li>
          <li><strong>MFA QR Code Generation (api.qrserver.com):</strong> When setting up TOTP MFA, QR codes are generated via <code>api.qrserver.com</code>, which receives the TOTP provisioning URI (including your account identifier).</li>
          <li><strong>Remote LLM Egress (Off by Default):</strong> Local Ollama inference is used by default. If an administrator enables <code>ENABLE_REMOTE_LLM_EGRESS=True</code> and supplies a remote API key, clinical text would be sent to Gemini or OpenAI.</li>
        </ul>
        """,
    )


@app.get("/terms", response_class=HTMLResponse, include_in_schema=False)
def serve_terms_of_service():
    """Standalone Terms of Service page."""
    return _legal_page_shell(
        "Terms of Service",
        """
        <h1>Terms of Service</h1>
        <p><strong>Research Prototype — Not for Real Patient Use.</strong> CarePolicyGuard provides advisory clinical decision support only and does not provide medical diagnosis or treatment.</p>
        <h2>Acceptable Use</h2>
        <p>You may use CarePolicyGuard solely for authorized research, educational evaluation, and synthetic or properly de-identified prior-authorization workflow testing. Submitting unauthorized real Protected Health Information (PHI) is prohibited.</p>
        <h2>Limitation of Liability</h2>
        <p>THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND. IN NO EVENT SHALL THE AUTHORS OR CONTRIBUTORS BE LIABLE FOR ANY CLAIM, DAMAGES, OR CLINICAL/COVERAGE OUTCOMES ARISING FROM USE OF THIS SOFTWARE.</p>
        <h2>Termination</h2>
        <p>Access may be suspended or terminated at any time by system administrators for misuse, unverified credential claims, or violation of these terms.</p>
        <h2>Governing Law</h2>
        <p>These Terms are governed by and construed in accordance with the laws of the United States and the State of California, without regard to conflict-of-law principles.</p>
        """,
    )


@app.get("/cookies", response_class=HTMLResponse, include_in_schema=False)
def serve_cookie_policy():
    """Standalone Cookie Policy page."""
    return _legal_page_shell(
        "Cookie Policy",
        """
        <h1>Cookie Policy</h1>
        <h2>First-Party Cookies</h2>
        <p><strong>CarePolicyGuard sets no cookies of its own.</strong> Session state and UI preferences are stored exclusively in browser <code>sessionStorage</code> (and bearer tokens transmitted via HTTP Authorization headers).</p>
        <h2>Third-Party Cookies</h2>
        <p>When you interact with Google Sign-In, Google may set its own authentication cookies in your browser subject to Google's Privacy Policy.</p>
        """,
    )

@app.get("/diagrams", include_in_schema=False)
def serve_diagrams():
    """Serves the interactive architecture diagrams viewer."""
    diagrams_file = os.path.join(os.path.dirname(__file__), "docs", "diagrams_viewer.html")
    if os.path.exists(diagrams_file):
        return FileResponse(diagrams_file)
    return {"message": "Diagrams viewer not found."}

@app.get("/health", tags=["System"])
def health_check():
    """Microservice liveness and readiness probe."""
    from app.core.llm_egress import hosted_demo_mode, hosted_model_name
    return {
        "status": "healthy",
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "tau_threshold": settings.ABSTENTION_THRESHOLD,
        "phi_masking": settings.ENABLE_PHI_MASKING,
        "hosted_demo": hosted_demo_mode(),
        "hosted_model": hosted_model_name() if hosted_demo_mode() else None,
        # Public synthetic-demo login, shown on the login screen only in
        # hosted-demo mode. Password is env-supplied, never hardcoded.
        "demo_clinician_username": (
            "demo.clinician" if hosted_demo_mode() else None
        ),
        "demo_clinician_password": (
            settings.DEMO_CLINICIAN_PASSWORD if hosted_demo_mode() else None
        ),
    }

@app.get("/metrics", tags=["System"], include_in_schema=False)
def root_metrics(db=Depends(get_db)):
    """Root Prometheus scraper alias."""
    from app.api.metrics_routes import get_prometheus_metrics
    return get_prometheus_metrics(db)

@app.get("/metrics/json", tags=["System"], include_in_schema=False)
def root_metrics_json(db=Depends(get_db)):
    """Root operational metrics JSON alias."""
    from app.api.metrics_routes import get_metrics_json
    return get_metrics_json(db)

@app.get("/cds-services", tags=["HL7 Da Vinci CRD"], include_in_schema=False)
def root_cds_discovery():
    """Root HL7 Da Vinci CRD discovery alias."""
    from app.api.cds_hooks_routes import cds_services_discovery
    return cds_services_discovery()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)

