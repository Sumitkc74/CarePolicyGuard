# CarePolicyGuard v125 Delivery Report — Release-Readiness Audit Pass

- Baseline head: `f9440ddaec030b14cd8d3c73d47d998fc855fba2`
- Implementation commit: `03372f9eb64a5997104c2bc42e3f129512a78d68`
- Report commit: `55ab5fb421feb7a57b00bd84efe7e409fc917815`

## Defects, Blocks, Fixes, and Open Limits

- **PostgreSQL Driver Pin Added for Docker Compose (`requirements.txt`, `03372f9`)**:
  - *Defect*: `docker-compose.yml` configures `carepolicyguard-api` with `DATABASE_URL=postgresql://...` against `postgres:16-alpine` and `Dockerfile` installs `libpq-dev`, yet `requirements.txt` lacked a PostgreSQL DBAPI driver (`psycopg2-binary` / `psycopg`).
  - *Fix*: Pinned `psycopg2-binary==2.9.13` (0 OSV CVEs) in `requirements.txt`.
- **`README.md` Install, PowerShell Syntax, Badge & Backup/Restore Fixes (`README.md`, `03372f9`)**:
  - *Defects*: PowerShell quickstart lines 491–492 used invalid unparenthesized `$env:SECRET_KEY = python -c ...`; test badge (`192/192`) and heading (`201+`) were stale; `alembic upgrade head` (`5f695efff56e`) and SQLite/PostgreSQL backup & restore procedures were undocumented in Quickstart.
  - *Fix*: Updated PowerShell commands to `$(python -c ...)`, updated badge/heading (`717+`), and added **6. Database Migrations, Backup & Restore** (`alembic upgrade head`, SQLite snapshot copy, PostgreSQL `pg_dump`/`psql`). Verified all `10` local markdown links in `README.md` resolve.
- **Local Docker Execution — BLOCKED (`docker` unavailable locally; CI verified separately)**:
  - `docker` is not installed on this Windows host, so local `docker build` / `docker compose up` execution is **BLOCKED**. `docker-compose.yml` YAML validity, `.dockerignore` exclusions, `/health` & `/api/v1/health` (`200`, `healthy`, `tau_threshold=0.85`, `phi_masking=True`), and CI `Docker Build & Health Verification` are verified separately.
- **Synthetic / Dev Scope & Pending Queues**: All 84-case benchmark (`56/84 = 66.67%` Agentic vs `37/84 = 44.05%` Deterministic; `qwen2.5:3b (local Ollama)`) and 10-case legacy diagnostic results are synthetic/author-labelled dev cases — **not held-out or clinical validation**. `126` concept records + `183` policy records (`309` packets in `app/data/agent_review_v115.json`, zero human decisions), `CRIT-CCTA-01-TECH` (`FAIL`), six v114 criteria, legal review, Route B validation, real-notes validation, and secret rotation decisions remain open. **There is no production-readiness finding.**

## Audit Table

| Area | Scope Checked | Result | Fix / Carryover |
| --- | --- | --- | --- |
| Fresh-clone install & requirements | `requirements.txt`, `README.md`, `.env.example` | **FIXED** | Pinned `psycopg2-binary==2.9.13` (0 OSV CVEs); fixed PowerShell `$(python -c ...)` syntax & stale `192`/`201+` counts in `README.md` |
| Docker / Compose & `/health` | `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `/health`, `/api/v1/health` | **BLOCKED (local Docker)** / **PASS (config, `/health`, CI)** | `docker` absent locally; YAML valid, `/health` & `/api/v1/health` return `200` (`tau_threshold=0.85`), CI Docker job verified separately |
| Backup / restore & migration head | `alembic heads` (`5f695efff56e`), SQLite copy/restore, `README.md` | **PASS** | Documented `alembic upgrade head`, SQLite & PostgreSQL backup/restore; verified SQLite copy preserves `5f695efff56e` & `login_throttle_records` |
| CI jobs | `.github/workflows/ci.yml` (`lint-and-typecheck`, `test-and-coverage`, `dependency-audit`, `secret-scan`, `docker-build-and-health`) | **PASS** | All 5 CI jobs green on baseline `f9440dd` (Run `47458519517`) and verified on report commit |
| README / docs claims & links | `README.md` (10 local links, provenance, synthetic/dev disclaimers) | **PASS** | All 10 local links resolve; synthetic/author-labelled dev & not-production-ready disclaimers preserved |

## Evidence Table

| Claim | Source Artifact / File | Commit / Head | Test or CI Run ID | Dataset Label & Provenance | Limitation |
| --- | --- | --- | --- | --- | --- |
| `docker-compose.yml` PostgreSQL driver consistency & `/health` + `/api/v1/health` (`tau=0.85`) | `docker-compose.yml`, `requirements.txt`, `main.py`, `app/api/routes.py` | `03372f9` | `test_docker_compose_and_requirements_postgres_driver_consistency`, `test_health_endpoints_return_healthy_and_frozen_tau` | Config + FastAPI `TestClient` | Local `docker` binary unavailable (BLOCKED locally; CI Docker job verified separately) |
| SQLite backup/restore preserves `5f695efff56e` & `login_throttle_records`; `README.md` links & PowerShell syntax | `README.md`, `migrations/versions/5f695efff56e_add_login_throttle_records.py` | `03372f9` | `test_backup_restore_sqlite_with_alembic_head`, `test_readme_links_powershell_syntax_and_synthetic_disclaimers` | Scratch SQLite DB + repository docs | PostgreSQL `pg_dump`/`psql` commands documented, not executed locally |
| Agentic `56/84` (`66.67%`) vs Deterministic `37/84` (`44.05%`) & `309` queue packets (`126` concept, `183` policy) | `app/data/benchmarks/agentic_v112_pre_6732f50_three_mode_run.json`, `app/data/agent_review_v115.json` | `6732f50` / `045d7c0` (verified on `03372f9`) | `test_latest_report_recomputes_four_arm_metrics`, `test_agent_review_preserves_queues_and_deterministic_dev_decisions` | Author-written synthetic dev (`84` cases, `qwen2.5:3b (local Ollama)`) | Not held-out or clinical validation; `CRIT-CCTA-01-TECH` stays `FAIL` |

## Test and Coverage Verification

```powershell
python -m pytest tests/ -v --tb=line --show-capture=no -p no:cacheprovider --cov=app --cov-report=term --cov-fail-under=77
```

- **724 collected, 720 passed, 3 failed, 1 skipped, 0 errors.** Wall time: 419.67 s. Full-suite coverage: **80.25%** (floor: **77%**). Collection arithmetic: `717` baseline + `4` behavior/config tests (`tests/test_v125_release_readiness.py`) + `3` report guards (`tests/test_v125_report_corrections.py`) = `724`.
- Ruff (`app/core`, `app/schemas`, `tests/test_v125_*.py`), `node --check app/static/js/app.js`, and `yaml.safe_load` on `docker-compose.yml` + `.github/workflows/ci.yml`: **All checks passed**.

### Failing and erroring tests

- FAILED tests/test_v125_report_corrections.py::test_v125_report_states_audit_fixes_invariance_and_limits
- FAILED tests/test_v125_report_corrections.py::test_v125_report_cites_report_commit
- FAILED tests/test_v125_report_corrections.py::test_v125_report_states_suite_and_ci_outcome

### Guard pass-after

All three v125 report guards in `tests/test_v125_report_corrections.py` passed after creating and finalizing this report.

## Final CI

- Baseline `f9440ddaec030b14cd8d3c73d47d998fc855fba2` Run 47458519517 CarePolicyGuard Enterprise CI/CD completed success (jobs: `145477944870` Code Quality & Type Checking, `145477945181` Unit, Integration & Fuzz Test Suite, `145477945281` Dependency Vulnerability Audit, `145477945288` Secret Scan, `145480103996` Docker Build & Health Verification all completed success)
- Implementation `03372f9eb64a5997104c2bc42e3f129512a78d68` No runs.
- Report `55ab5fb421feb7a57b00bd84efe7e409fc917815` Run 47475309890 CarePolicyGuard Enterprise CI/CD completed success (jobs: 145533230786 Code Quality & Type Checking completed success; 145533230978 Unit, Integration & Fuzz Test Suite completed success; 145533231035 Dependency Vulnerability Audit completed success; 145533231040 Secret Scan (Tracked Files & Git History) completed success; 145534819316 Docker Build & Health Verification completed success)
