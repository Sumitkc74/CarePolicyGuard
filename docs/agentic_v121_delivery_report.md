# CarePolicyGuard v121 Delivery Report — Login Throttling + UMLS Config Precedence Pass

- Baseline head: `590ee8d4fa2cf433ac399555753261e925e3a3af`
- Implementation commit: `b1e2e88644c320b30c27d466edd83ddfa2ad7005`
- Report commit: `dcccd22528e1dd92f6a6dd6d5233912df6fc8438`

## Defects Fixed and Open Limits

- **Bad-Login Throttling / Lockout Fixed (`LoginThrottleRecord`, `app/api/routes.py`)**:
  - *Root Cause*: `/api/v1/auth/login` previously only had an IP-wide 20-req/60s in-memory rate limit (`rate_limit("auth_login", max_requests=20, window_seconds=60)`), so 8 consecutive failed logins returned `401` with no per-account/source lockout and no cross-worker state.
  - *Fix*: Added DB-persisted `LoginThrottleRecord` (`login_throttle_records` table) in `app/db/models.py` and per-`(client_ip, username.lower())` lockout enforcement in `/api/v1/auth/login`: `5` failed attempts within `300 s` lock the key for `300 s` (`HTTP 429` with `Retry-After` header), identical for existing and non-existent usernames (anti-enumeration), expiring automatically after `300 s` and resetting to `0` on valid password login. Updated `tests/test_enterprise_readiness.py::test_rate_limiter_throttling_and_bypass` to use distinct usernames so the 20-request IP rate limiter test remains isolated.
- **UMLS Config Precedence Fixed (`resolve_umls_api_key`, `app/core/config.py`)**:
  - *Root Cause*: `Settings.UMLS_API_KEY` had `os.getenv("UMLS_API_KEY", "")` as a class default and `pydantic-settings` prioritized stale inherited `os.environ["UMLS_API_KEY"]` over `.env`.
  - *Fix*: Added `resolve_umls_api_key()` in `app/core/config.py` and wired `Settings.model_post_init`: at runtime, non-empty `.env` `UMLS_API_KEY` takes precedence over stale inherited `os.environ["UMLS_API_KEY"]` (logging a clear warning without exposing any key value); when `.env` is absent/empty, falls back to `os.environ` or `""` (`UMLSClient.is_configured == False`, failing closed). Under `PYTEST_CURRENT_TEST` with explicit `os.environ["UMLS_API_KEY"]`, test overrides remain honored.
- **Synthetic / Dev Scope & Pending Queues**: All 84-case benchmark (`56/84 = 66.67%` Agentic vs `37/84 = 44.05%` Deterministic; `qwen2.5:3b (local Ollama)`) and 10-case legacy diagnostic results are synthetic/author-labelled dev cases — **not held-out or clinical validation**. `126` concept records + `183` policy records (`309` packets in `agent_review_v115.json`, zero human decisions), `CRIT-CCTA-01-TECH` (`FAIL`), six v114 criteria, legal review, Route B validation, and real-notes validation remain open. **There is no production-readiness finding.**

## Fail-First & Pass-After Evidence (Tasks 1 & 2)

- **Fail-First**: `tests/test_v121_security_and_umls.py` failed on baseline: `test_bad_login_throttling_lockout_and_reset` (`assert 401 == 429`) and `test_umls_env_file_precedence_over_stale_inherited_env` (`ImportError: cannot import name 'resolve_umls_api_key'`).
- **Pass-After (API & Multi-Worker)**:
  - `tests/test_v121_security_and_umls.py`: `2/2` passed (`3.20 s`).
  - Live 2-worker Uvicorn server (`127.0.0.1:8021`, `scratch_v121.db`): 8 consecutive bad logins returned `[401, 401, 401, 401, 401, 429, 429, 429]`, proving cross-worker DB-persisted lockout.
  - Live UMLS check with stale inherited `UMLS_API_KEY` set in shell env: logged `"UMLS_API_KEY is set in both .env and inherited environment; preferring .env configuration."`, resolved `source: .env`, `configured: True`, and returned `C0011849` for `"diabetes mellitus"` without exposing any key.

## Evidence Table

| Claim | Source Artifact / File | Commit / Head | Test or CI Run ID | Dataset Label & Provenance | Limitation |
| --- | --- | --- | --- | --- | --- |
| DB-backed 5-attempt / 300s bad-login lockout returns `429` (`Retry-After`), resets on login, anti-enumeration, 2-worker safe | `app/db/models.py`, `app/api/routes.py` | `b1e2e88` | `test_bad_login_throttling_lockout_and_reset` + 2-worker `127.0.0.1:8021` check | Synthetic scratch accounts | Threshold/window are fixed constants (`5` / `300 s`) |
| `.env` `UMLS_API_KEY` overrides stale inherited env with warning; empty config fails closed | `app/core/config.py`, `app/services/umls_client.py` | `b1e2e88` | `test_umls_env_file_precedence_over_stale_inherited_env` + live `UMLSClient` check (`C0011849`) | Live UTS lookup on single term `"diabetes mellitus"` | Live lookup requires outbound HTTPS to `uts-ws.nlm.nih.gov` |
| Agentic `56/84` (`66.67%`) vs Deterministic `37/84` (`44.05%`), `0` FA, `0` FD vs `2`, `28` vs `45` deferrals | `app/data/benchmarks/agentic_v112_pre_6732f50_three_mode_run.json` | `6732f50` (verified on `b1e2e88`) | `test_latest_benchmark_kpis_and_filter_counts_recompute` | Author-written synthetic dev (`84` cases), `qwen2.5:3b (local Ollama)` | Not held-out or clinical validation |
| Deterministic 84-case dev invariance & `309` queue packet invariance (`126` concept, `183` policy) | `app/data/agent_review_v115.json`, `app/data/policy_verification_records.json`, `app/data/concept_map/draft_concept_entries.json` | `045d7c0` (verified on `b1e2e88`) | `test_agent_review_preserves_queues_and_deterministic_dev_decisions` | Synthetic/public dev queues + deterministic snapshot | Zero human decisions recorded; `CRIT-CCTA-01-TECH` stays `FAIL` |

## Test and Coverage Verification

```powershell
python -m pytest tests/ -v --tb=line --show-capture=no -p no:cacheprovider --cov=app --cov-report=term --cov-fail-under=77
```

- **700 collected, 696 passed, 3 failed, 1 skipped, 0 errors.** Wall time: 438.89 s. Full-suite coverage: **80.25%** (floor: **77%**). Collection arithmetic: `695` baseline + `2` behavior tests (`test_v121_security_and_umls.py`) + `3` report guards (`test_v121_report_corrections.py`) = `700`.
- Ruff (`app/core`, `app/schemas`, `tests/test_v121_*.py`) and `node --check app/static/js/app.js`: **All checks passed**.

### Failing and erroring tests

- FAILED tests/test_v121_report_corrections.py::test_v121_report_states_throttling_umls_invariance_and_limits
- FAILED tests/test_v121_report_corrections.py::test_v121_report_cites_report_commit
- FAILED tests/test_v121_report_corrections.py::test_v121_report_states_suite_and_ci_outcome

### Guard pass-after

All three v121 report guards in `tests/test_v121_report_corrections.py` passed after creating and finalizing this report.

## Final CI

- Baseline `590ee8d4fa2cf433ac399555753261e925e3a3af` Run 47207328197 CarePolicyGuard Enterprise CI/CD completed success
- Implementation `b1e2e88644c320b30c27d466edd83ddfa2ad7005` No runs.
- Report `dcccd22528e1dd92f6a6dd6d5233912df6fc8438` Run 47406768206 CarePolicyGuard Enterprise CI/CD completed success (jobs: 145299304482 Unit, Integration & Fuzz Test Suite completed success; 145299304968 Code Quality & Type Checking completed success; 145301938905 Docker Build & Health Verification completed success)
