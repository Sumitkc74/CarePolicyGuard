# Deployment

Hosted synthetic demo: Render free Docker service (Dockerfile.slim),
auto-deploy on push to main, health `/health`. Local: uvicorn + Ollama.
Full quickstart/deployment detail moved from the README follows;
see also DOCKER_SMOKE_TEST.md.

---

## Detailed material moved from README

Wording below was moved verbatim from README.md (only relative links were
adjusted for this file's location), so the README can stay a 2-minute
summary without losing detail or honesty caveats.

## Quickstart & Installation

### 1. Clone & Set Up Environment
```bash
git clone https://github.com/Sumitkc74/CarePolicyGuard.git
cd CarePolicyGuard

# Create and activate virtual environment
python -m venv venv
# On Windows:
.\venv\Scripts\activate
# On Linux/macOS:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### 2. Configure Required Environment Variables

CarePolicyGuard enforces strict fail-fast validation on mandatory security secrets:
- **`SECRET_KEY`**: Cryptographic secret for signing stateless JWT tokens and computing SHA-256 chain-of-custody audit hashes. **There is no default fallback** in application startup or container orchestration. If missing or set to an insecure placeholder, startup aborts immediately.
- **`POSTGRES_PASSWORD`**: Database authentication password for PostgreSQL in Docker Compose deployments. **There is no default fallback**. Compose validation aborts immediately if unset.
- **`DATABASE_URL` (Default Audit Finding)**: The application config provides an out-of-the-box fallback to a local file-based SQLite database for zero-config local development and testing. Structurally, this default is non-credential: it contains zero embedded credentials (no username, no password), binds to no network ports, and contacts no remote host. For containerized or multi-user deployments, operators must override this with an authenticated PostgreSQL connection string.

#### User Action: Mandatory Secret Rotation Notice
The historical documentation default `SECRET_KEY` is now strictly blocklisted and rejected by application validation at startup. Any prior deployment that ever ran with that default key must immediately rotate its `SECRET_KEY` by generating a new cryptographically secure secret. Note: code-level enforcement rejects the insecure default, but deployed environments must perform their own key rotation.

Generate cryptographically secure values without hardcoding usable secrets:
```bash
# Generate a secure 48-character secret key
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Configure your environment before starting:
```bash
# Set in your local shell session:
# On Linux/macOS:
export SECRET_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(48))")
export POSTGRES_PASSWORD=$(python -c "import secrets; print(secrets.token_urlsafe(32))")

# On Windows PowerShell:
$env:SECRET_KEY = $(python -c "import secrets; print(secrets.token_urlsafe(48))")
$env:POSTGRES_PASSWORD = $(python -c "import secrets; print(secrets.token_urlsafe(32))")

# Or configure via .env (never commit your .env to version control):
cp .env.example .env
# Populate SECRET_KEY in .env
```

### 3. Run Test Suite (835 Tests & Coverage)
```bash
# Run unit, integration, cross-mode agreement, property/fuzz, and security tests
pytest tests/ -v --cov=app --cov-report=term

# Run specific property and fuzz tests
pytest tests/test_parsers_property_fuzz.py -v

# Run cross-mode agreement validation
pytest tests/test_cross_mode_agreement.py -v
```

### 4. Start the Server
```bash
python main.py
# Or with uvicorn:
uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

### 5. Containerized Deployment & Smoke Testing

For detailed verification protocol and CI/CD workflow details, see [docs/DOCKER_SMOKE_TEST.md](DOCKER_SMOKE_TEST.md).

#### Automated Smoke Test
On any host with a running Docker daemon:
```bash
python scripts/docker_smoke_test.py
```

#### Manual Container Deployment
```bash
# Build multi-stage container image (non-root user UID 1001)
docker build -t carepolicyguard:latest .

# Confirm .git was excluded from the container image
docker run --rm carepolicyguard:latest sh -c "test ! -d /app/.git"

# Run with docker-compose (enforces required SECRET_KEY and POSTGRES_PASSWORD)
docker compose up -d

# Verify microservice health check
curl -f http://localhost:8000/health

# Smoke-test API endpoint with synthetic clinical adjudication
curl -X POST http://localhost:8000/api/v1/adjudicate \
  -H "Content-Type: application/json" \
  -d '{
    "patient_id": "PT-SMOKE-01",
    "policy_id": "NCD-20.4",
    "ehr_narrative": "67yo male with ischemic cardiomyopathy s/p CABG 14 months ago. NYHA Class II symptoms on GDMT for 6 months. TTE confirms LVEF 28%."
  }'
```

### 6. Database Migrations, Backup & Restore
```bash
# Apply Alembic migrations (current head: e5f7a9b31c04)
alembic upgrade head

# SQLite backup / restore (stop server first for consistent snapshot)
cp carepolicyguard.db carepolicyguard.db.bak
cp carepolicyguard.db.bak carepolicyguard.db

# PostgreSQL (docker-compose) backup / restore
docker compose exec db pg_dump -U "${POSTGRES_USER:-careguard}" "${POSTGRES_DB:-carepolicyguard}" > backup.sql
docker compose exec -T db psql -U "${POSTGRES_USER:-careguard}" "${POSTGRES_DB:-carepolicyguard}" < backup.sql
```

Open your browser to:
- **Interactive UI Dashboard:** [http://127.0.0.1:8000](http://127.0.0.1:8000)
- **Interactive Swagger API Docs:** [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- **ReDoc Technical Specification:** [http://127.0.0.1:8000/redoc](http://127.0.0.1:8000/redoc)

---
