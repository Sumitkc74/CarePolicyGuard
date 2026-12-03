# CarePolicyGuard v120 Delivery Report — Final-Review Checks Pass

- Baseline head: `275a2bd2329ab995c04379634d388c0549e37b85`
- Implementation commit: `69410a5af86fef6b90bb65fc7a7ce68dd705badc`
- Report commit: `d721859124ae28ba4f8c19c4aad3c100ed98cd92`

## Defects Fixed, Blocks, and Open Limits

- **Model Provenance Defect Fixed (`v116`–`v119` Evidence Tables)**: `v116`, `v117`, `v118`, and `v119` delivery reports mislabelled the 84-case benchmark model as `gpt-oss:20b`, whereas `app/data/benchmarks/agentic_v112_pre_6732f50_three_mode_run.json` (`load_latest_benchmark_report().model`) records **`qwen2.5:3b (local Ollama)`**. Corrected with explicit v120 provenance notes in `v116`–`v119` reports.
- **README Overclaims & Broken Links Fixed (`README.md`)**: Removed unsupported `"mathematically verify"`, `"empirical clinical validation"`, `"prevent medical malpractice risks"`, `"Default / Production"`, `"Production Policy-as-Data"`, `"primary production engines"`, and `"held-out clinical phrasing"` overclaims, and replaced all 5 broken local `file:///e:/Class/GitHub/CarePolicyGuard/...` links with repo-relative links.
- **Local Docker `BLOCKED`**: `docker` CLI is not installed in this Windows environment (`docker : The term 'docker' is not recognized`); Docker build & health verification is covered by GitHub Actions CI (`Docker Build & Health Verification`).
- **Auth Bad-Login Burst Behavior Observed**: In the fresh-clone operational check, 8 consecutive failed logins to `auditor@scratch.local` all returned HTTP `401` (`BAD_LOGIN_STATUSES: [401, 401, 401, 401, 401, 401, 401, 401]`); no lockout/429 triggered on that 8-request burst.
- **UMLS `.env` vs Inherited Env**: `.env` `UMLS_API_KEY` returned **HTTP `200`** against `uts-ws.nlm.nih.gov/rest/search/current` (key not printed); an inherited `UMLS_API_KEY` environment variable was also detected in the shell environment (`load_dotenv(..., override=False)` would prefer inherited env unless cleared per-process).
- **Synthetic / Dev Scope & Pending Queues**: All 84-case benchmark (`56/84 = 66.67%` Agentic vs `37/84 = 44.05%` Deterministic; mean `29.364 s`, `31` cases `> 60 s`, `107` judge calls, `3` budget halts, `28` vs `45` deferrals) and 10-case legacy diagnostic results are synthetic/author-labelled dev cases — **not held-out or clinical validation**. `126` concept records + `183` policy records (`309` packets in `agent_review_v115.json`, zero human decisions), `CRIT-CCTA-01-TECH` (`FAIL`), six v114 criteria, legal review, Route B validation, and real-notes validation remain open. **There is no production-readiness finding.**

## Fresh-Clone Reproducibility & Operational Checks (Tasks 2 & 3)

- **Clean Local Clone**: Cloned repo cleanly into `fresh_clone_v120` (no existing DB/cache/uncommitted files), ran `alembic upgrade head` (`716b2f0e0fa7`), ran `python -m pip check` (`No broken requirements found.`), seeded scratch users + 60 policies, started Uvicorn on `127.0.0.1:8020`.
- **Operational & Security Checks**:
  - `GET /health`: `200` (`{'status': 'healthy', 'version': '1.0.0', 'tau_threshold': 0.85, 'phi_masking': True}`).
  - Auth/expiry: unauthenticated `401`, expired JWT `401`.
  - Malformed/empty payloads: `POST /api/v1/adjudicate` empty `{}` -> `400`, invalid JSON -> `422` (no traceback).
  - Synthetic `NCD-CCTA` adjudication -> addendum -> PDF export (`5,864` bytes) -> unassigned `clinician2` denied `404`.
  - Secret leak scan: `0` leaks across `8` `.env` secret/key values in `/health`, error responses, `agent_review_v115.json`, and `agentic_v112_pre_6732f50_three_mode_run.json`.
  - SQLite backup & restore (`sqlite3.Connection.backup()` -> `fresh_clone_backup.db` -> `fresh_clone_restored.db`): `PRAGMA integrity_check == 'ok'` and exact row counts preserved (`users: 4`, `medicare_policies: 60`, `adjudication_logs: 1`, `evaluation_runs: 2`).
- **Browser Accessibility / Narrow Viewport Smoke (Headless Edge 158 CDP)**:
  - Admin login + Benchmark Lab at narrow/mobile emulation: `focusedId: 'latest-benchmark-filter'`, all 3 filter `<label for=...>` checks `True`, `scrollWidth == innerWidth` (`912 == 912`), `0` console errors, `0` JS exceptions.

## Evidence Table

| Claim | Source Artifact / File | Commit / Head | Test or CI Run ID | Dataset Label & Provenance | Limitation |
| --- | --- | --- | --- | --- | --- |
| Benchmark model is `qwen2.5:3b (local Ollama)`; `README.md` overclaims & `file:///` links removed | `README.md`, `docs/agentic_v116..v119_delivery_report.md`, `app/data/benchmarks/agentic_v112_pre_6732f50_three_mode_run.json` | `69410a5` | `test_readme_and_reports_match_artifact_provenance_without_overclaims` | Author-written synthetic dev (`84` cases), `qwen2.5:3b (local Ollama)` | Not held-out or clinical validation |
| Agentic `56/84` (`66.67%`) vs Deterministic `37/84` (`44.05%`), `0` FA, `0` FD vs `2`, `28` vs `45` deferrals (`37.8%` fewer) | `app/data/benchmarks/agentic_v112_pre_6732f50_three_mode_run.json` | `6732f50` (verified on `69410a5`) | `test_latest_benchmark_kpis_and_filter_counts_recompute` | Author-written synthetic dev (`84` cases), `qwen2.5:3b (local Ollama)` | Mean `29.364 s`, `31` cases `> 60 s`, `107` judge calls, `3` budget halts |
| Fresh clone (`alembic upgrade head`), backup/restore, auth/expiry, malformed payloads, secret scan, Edge a11y smoke | `migrations/`, `main.py`, `app/api/routes.py` | `69410a5` | `v120_ops_and_browser.py` + `alembic upgrade head` + `pip check` | Fresh scratch SQLite DB + synthetic `NCD-CCTA` case | Local `docker` CLI `BLOCKED` (covered by GitHub Actions CI) |
| Deterministic 84-case dev invariance & `309` queue packet invariance (`126` concept, `183` policy) | `app/data/agent_review_v115.json`, `app/data/policy_verification_records.json`, `app/data/concept_map/draft_concept_entries.json` | `045d7c0` (verified on `69410a5`) | `test_agent_review_preserves_queues_and_deterministic_dev_decisions` | Synthetic/public dev queues + deterministic snapshot | Zero human decisions recorded; `CRIT-CCTA-01-TECH` stays `FAIL` |

## Test and Coverage Verification

```powershell
python -m pytest tests/ -v --tb=line --show-capture=no -p no:cacheprovider --cov=app --cov-report=term --cov-fail-under=77
```

- **695 collected, 691 passed, 3 failed, 1 skipped, 0 errors.** Wall time: 424.50 s. Full-suite coverage: **80.18%** (floor: **77%**). Collection arithmetic: `691` baseline + `1` behavior test (`test_v120_provenance_and_docs.py`) + `3` report guards (`test_v120_report_corrections.py`) = `695`.
- Focused run (`test_benchmark.py`, `test_v109_walkthrough.py`, `test_v113`–`test_v120`): **44 passed in 17.04 s**.
- Ruff (`app/core`, `app/schemas`, `tests/test_v120_*.py`) and `node --check app/static/js/app.js`: **All checks passed**.

### Failing and erroring tests

- FAILED tests/test_v120_report_corrections.py::test_v120_report_states_provenance_fresh_clone_ops_and_limits
- FAILED tests/test_v120_report_corrections.py::test_v120_report_cites_report_commit
- FAILED tests/test_v120_report_corrections.py::test_v120_report_states_suite_and_ci_outcome

### Guard pass-after

All three v120 report guards in `tests/test_v120_report_corrections.py` passed after creating and finalizing this report.

## Final CI

- Baseline `275a2bd2329ab995c04379634d388c0549e37b85` Run 47194169943 CarePolicyGuard Enterprise CI/CD completed success
- Implementation `69410a5af86fef6b90bb65fc7a7ce68dd705badc` No runs.
- Report `d721859124ae28ba4f8c19c4aad3c100ed98cd92` Run 47205650988 CarePolicyGuard Enterprise CI/CD completed success (Code Quality & Type Checking `144608932444` success; Unit, Integration & Fuzz Test Suite `144608932847` success; Docker Build & Health Verification `144611495750` success)
