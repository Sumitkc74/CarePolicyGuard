# CarePolicyGuard v122 Delivery Report — Migration + Dependency/Secret Scan Pass

- Baseline head: `dbe24c66966c4f40a19a3fffd9159a9e2a8539b6`
- Implementation commit: `dcba8212db8ac2f5a9947607062aba40b2399a71`
- Report commit: `2144d7d09474fb10eadb9c1b62a9fd1e6e8e44ec`
- Dependency-pin fix commit: `cd41bbb77c45b191408e40910ce862d444a08531` (`alembic==1.20.0` in `requirements.txt`)

## Defects, Blocks, and Open Limits

- **Alembic Migration Added for `login_throttle_records` (`5f695efff56e`, revises `716b2f0e0fa7`)**:
  - *Gap*: v121 added `LoginThrottleRecord` (`login_throttle_records` table) covered by startup `create_all`, leaving existing Alembic-managed DBs without an explicit migration path.
  - *Fix*: Added `migrations/versions/5f695efff56e_add_login_throttle_records.py` creating `login_throttle_records` (`throttle_key` `String(255)` PK, `failed_attempts` `Integer` NOT NULL, `window_started_at` `DateTime(timezone=True)` NOT NULL, `locked_until` `DateTime(timezone=True)` NULL) when absent, and `downgrade()` dropping only `login_throttle_records`.
- **Dependency Audit — BLOCKED (`pip-audit` / `safety` unavailable)**:
  - *Missing tools*: `pip-audit` and `safety` are not installed on this host.
  - *CI alternative checked*: `.github/workflows/ci.yml` defines `lint-and-typecheck`, `test-and-coverage`, and `docker-build-and-health` only — no `pip-audit` or dependency CVE scan job exists in CI.
  - *Local partial check*: `python -m pip check` ran and reported `No broken requirements found.` (checks dependency compatibility, not CVE advisories).
- **Secret Scan — BLOCKED (`gitleaks` / `ggshield` / `trivy` / `detect-secrets` unavailable)**:
  - *Missing tools*: `gitleaks`, `ggshield`, `trivy`, and `detect-secrets` are not installed on this host.
  - *CI alternative checked*: `.github/workflows/ci.yml` has no secret-scanning job.
  - *Local partial check*: Read-only `git ls-files .env* *.pem *.key *.p12 *.pfx` returned only `.env.example`, and a read-only high-signal prefix scan across `583` tracked files returned `0` hits (zero secret values printed or logged). No secrets were rotated/purged and no git history was rewritten.
- **Dependency Pin Fix (`requirements.txt`, `cd41bbb`)**:
  - *Gap*: CI Run `47419677745` on `2144d7d` failed in `Unit, Integration & Fuzz Test Suite` because `alembic` was missing from `requirements.txt`.
  - *Fix*: Pinned `alembic==1.20.0` in `requirements.txt`; verified with `python -m pip check` (`No broken requirements found.`), `5/5` v122 tests (`12.22 s`), and green CI Run `47421093922`.
- **Synthetic / Dev Scope & Pending Queues**: All 84-case benchmark (`56/84 = 66.67%` Agentic vs `37/84 = 44.05%` Deterministic; `qwen2.5:3b (local Ollama)`) and 10-case legacy diagnostic results are synthetic/author-labelled dev cases — **not held-out or clinical validation**. `126` concept records + `183` policy records (`309` packets in `app/data/agent_review_v115.json`, zero human decisions), `CRIT-CCTA-01-TECH` (`FAIL`), six v114 criteria, legal review, Route B validation, real-notes validation, and secret rotation decisions remain open. **There is no production-readiness finding.**

## Migration & Scan Evidence

- **Alembic Upgrade / Downgrade / Re-Upgrade & Live Throttling (`tests/test_v122_migration_and_scans.py`)**:
  - Upgraded scratch DB to previous head `716b2f0e0fa7`, verified `login_throttle_records` absent, upgraded to `5f695efff56e` (`head`), verified exact columns & PK, downgraded to `716b2f0e0fa7` (verifying `users` preserved and only `login_throttle_records` dropped), re-upgraded to `5f695efff56e`, and verified live `/api/v1/auth/login` throttling (`401` x5 -> `429` with `Retry-After`) against the migrated DB.
  - Fresh scratch DB `alembic upgrade head` succeeded and landed on `5f695efff56e`.
- **Focused Regression Sweep**: `42/42` passed in `28.20 s` across `test_v122_migration_and_scans.py`, `test_v121_security_and_umls.py`, `test_v120_provenance_and_docs.py`, `test_v119_policy_list.py`, `test_v118_addendum_identity.py`, `test_v117_verification.py`, `test_v116_verification.py`, `test_v115_agent_review.py`, `test_v114_reconciliation.py`, `test_v113_latest_benchmark_report.py`, and `test_benchmark.py`.
- **Queue & Dev Invariance**: `309` packets in `app/data/agent_review_v115.json` (`0` non-null human decisions), `126` concept records, `183` policy records, and 84-case deterministic dev snapshot unchanged.

## Evidence Table

| Claim | Source Artifact / File | Commit / Head | Test or CI Run ID | Dataset Label & Provenance | Limitation |
| --- | --- | --- | --- | --- | --- |
| Alembic `5f695efff56e` creates `login_throttle_records` from `716b2f0e0fa7` and fresh DB, downgrades cleanly | `migrations/versions/5f695efff56e_add_login_throttle_records.py` | `dcba821` | `test_alembic_upgrade_downgrade_reupgrade_and_login_throttle`, `test_alembic_fresh_upgrade_head` | Scratch SQLite DBs | Tested against SQLite (`StaticPool`/file); PostgreSQL DDL not run locally |
| Dependency audit (`pip-audit`/`safety`) and secret scan (`gitleaks`/`ggshield`) status | `.github/workflows/ci.yml` | `dcba821` | Local tool check (`pip check` clean; `583` tracked files `0` prefix hits) | Repository tracked files | **BLOCKED** for CVE & full entropy/history scans due to missing local & CI tools |
| Agentic `56/84` (`66.67%`) vs Deterministic `37/84` (`44.05%`) & `309` queue packets (`126` concept, `183` policy) | `app/data/benchmarks/agentic_v112_pre_6732f50_three_mode_run.json`, `app/data/agent_review_v115.json` | `6732f50` / `045d7c0` (verified on `dcba821`) | `test_latest_report_recomputes_four_arm_metrics`, `test_agent_review_preserves_queues_and_deterministic_dev_decisions` | Author-written synthetic dev (`84` cases, `qwen2.5:3b (local Ollama)`) | Not held-out or clinical validation; `CRIT-CCTA-01-TECH` stays `FAIL` |

## Test and Coverage Verification

```powershell
python -m pytest tests/ -v --tb=line --show-capture=no -p no:cacheprovider --cov=app --cov-report=term --cov-fail-under=77
```

- **705 collected, 701 passed, 3 failed, 1 skipped, 0 errors.** Wall time: 463.05 s. Full-suite coverage: **80.25%** (floor: **77%**). Collection arithmetic: `700` baseline + `2` behavior tests (`tests/test_v122_migration_and_scans.py`) + `3` report guards (`tests/test_v122_report_corrections.py`) = `705`.
- Ruff (`app/core`, `app/schemas`, `migrations/versions/5f695efff56e_add_login_throttle_records.py`, `tests/test_v122_*.py`) and `node --check app/static/js/app.js`: **All checks passed**.

### Failing and erroring tests

- FAILED tests/test_v122_report_corrections.py::test_v122_report_states_migration_scans_invariance_and_limits
- FAILED tests/test_v122_report_corrections.py::test_v122_report_cites_report_commit
- FAILED tests/test_v122_report_corrections.py::test_v122_report_states_suite_and_ci_outcome

### Guard pass-after

All three v122 report guards in `tests/test_v122_report_corrections.py` passed after creating and finalizing this report.

## Final CI

- Baseline `dbe24c66966c4f40a19a3fffd9159a9e2a8539b6` Run 47408276500 CarePolicyGuard Enterprise CI/CD completed success
- Implementation `dcba8212db8ac2f5a9947607062aba40b2399a71` No runs.
- Report `2144d7d09474fb10eadb9c1b62a9fd1e6e8e44ec` Run 47419677745 CarePolicyGuard Enterprise CI/CD completed failure (job 145344600284 failed: `alembic` missing from `requirements.txt`)
- Dependency-Pin Fix `cd41bbb77c45b191408e40910ce862d444a08531` Run 47421093922 CarePolicyGuard Enterprise CI/CD completed success (jobs: 145349505112 Code Quality & Type Checking completed success; 145349505475 Unit, Integration & Fuzz Test Suite completed success; 145351973090 Docker Build & Health Verification completed success)
