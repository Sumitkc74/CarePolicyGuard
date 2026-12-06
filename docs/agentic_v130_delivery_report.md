# CarePolicyGuard v130 Delivery Report — Concurrency / Atomicity Audit Pass

- Baseline head: `c5c09bd78c1a0b0988aee66d0377acf19d2881bb`
- Implementation commit: `5da5b2024137a8833b4b5f0d62dc2d85e2602058`
- Report commit: `089c5e30c658d18fbe366fb92e647ec33df40585`

## Defects, Concurrency/Atomicity Fixes, and Open Limits

- **Non-Atomic Queue Writes Fixed (`scripts/review_concept_queue.py`, `scripts/review_policy_queue.py`, `5da5b20`)**:
  - *Atomicity Defect*: `save_queue()` in both `scripts/review_concept_queue.py` and `scripts/review_policy_queue.py` used direct `open(path, "w")` + `json.dump()`, truncating the queue file in-place before serialization finished (risking partial/0-byte corruption on error or interruption).
  - *Fix*: Serialized JSON first, wrote to a same-directory temp file (`tempfile.NamedTemporaryFile`), flushed + `os.fsync()`, and atomically swapped via `os.replace(tmp_path, path)` (cleaning up `tmp_path` on exception).
- **Concurrent Login-Throttle Lost-Update & Race Fixed (`app/api/routes.py`, `5da5b20`)**:
  - *Concurrency Defect*: Under 8 concurrent failed logins (`ThreadPoolExecutor(max_workers=4)`), `/api/v1/auth/login` suffered read-modify-write lost updates on `LoginThrottleRecord.failed_attempts` (returning `8 x 401` and `0 x 429`), plus first-insert primary-key `IntegrityError` risk.
  - *Fix*: Added `_LOGIN_THROTTLE_LOCK` (`threading.Lock`) serializing the `LoginThrottleRecord` check/increment/commit in `login()` plus an `IntegrityError` rollback-and-retry handler for multi-worker safety. Verified `5 x 401` + `3 x 429` (`0 x 500`) under 8 concurrent requests.
- **Other Audited Concurrency/Atomicity Surfaces**:
  - `scripts/agent_review_queue.py::batch_approve()` validates all items before atomic `_atomic_json` replace (refuses partial batches atomically); `app/static/js/app.js::submitClinicalAddendum()` disables `#btn-submit-addendum` before `fetch`; backup/restore & Alembic `5f695efff56e` remain consistent.
- **Synthetic / Dev Scope & Pending Queues**: All 84-case benchmark (`56/84 = 66.67%` Agentic vs `37/84 = 44.05%` Deterministic; `qwen2.5:3b (local Ollama)`) and 10-case legacy diagnostic results are synthetic/author-labelled dev cases — **not held-out or clinical validation**. `126` concept records + `183` policy records (`309` packets in `app/data/agent_review_v115.json`, zero human decisions), `CRIT-CCTA-01-TECH` (`FAIL`), six v114 criteria, legal review, Route B validation, real-notes validation, local Docker availability (`BLOCKED` locally; CI verified), and secret rotation decisions remain open. **There is no production-readiness finding.**

## Audit Table

| Concurrency / Atomicity Surface | Scope Checked | Result | Fix / Carryover |
| --- | --- | --- | --- |
| Queue `save_queue` & `batch_approve` | `review_concept_queue.py`, `review_policy_queue.py`, `agent_review_queue.py` | **FIXED** | Replaced in-place `open(..., "w")` with `os.fsync` + `os.replace` temp-file swap; `batch_approve` atomic refusal verified |
| Concurrent login throttling | `app/api/routes.py::login` (`LoginThrottleRecord`) | **FIXED** | Added `_LOGIN_THROTTLE_LOCK` + `IntegrityError` retry (`5 x 401`, `3 x 429` under 8 concurrent attempts) |
| Case / run / addendum & UI guard | `submitClinicalAddendum` (`#btn-submit-addendum`), `idempotency.py` | **CONSISTENT** | Button disabled during in-flight `fetch` |
| Backup / restore & migration head | `alembic` (`5f695efff56e`), SQLite snapshot copy | **CONSISTENT** | Preserves `alembic_version` & `login_throttle_records` |

## Evidence Table

| Claim | Source Artifact / File | Commit / Head | Test or CI Run ID | Dataset Label & Provenance | Limitation |
| --- | --- | --- | --- | --- | --- |
| `save_queue` preserves original queue on serialization error via `os.replace`; `batch_approve` refuses partial batch atomically | `scripts/review_concept_queue.py`, `scripts/review_policy_queue.py`, `scripts/agent_review_queue.py` | `5da5b20` | `test_save_queue_atomic_preserves_original_on_serialization_failure`, `test_batch_approve_refuses_partial_update_atomically` | Scratch queue files | Real queues untouched (`0` human decisions) |
| 8 concurrent failed logins return `5 x 401` + `3 x 429` with zero `500`s | `app/api/routes.py` | `5da5b20` | `test_concurrent_failed_logins_lockout_and_no_500` | Scratch username (`ThreadPoolExecutor(max_workers=4)`) | In-process lock + `IntegrityError` retry; multi-process DB lock relies on `IntegrityError` retry |
| Agentic `56/84` (`66.67%`) vs Deterministic `37/84` (`44.05%`) & `309` queue packets (`126` concept, `183` policy) | `app/data/benchmarks/agentic_v112_pre_6732f50_three_mode_run.json`, `app/data/agent_review_v115.json` | `6732f50` / `045d7c0` (verified on `5da5b20`) | `test_latest_report_recomputes_four_arm_metrics`, `test_agent_review_preserves_queues_and_deterministic_dev_decisions` | Author-written synthetic dev (`84` cases, `qwen2.5:3b (local Ollama)`) | Not held-out or clinical validation; `CRIT-CCTA-01-TECH` stays `FAIL` |

## Test and Coverage Verification

```powershell
python -m pytest tests/ -v --tb=line --show-capture=no -p no:cacheprovider --cov=app --cov-report=term --cov-fail-under=77
```

- **752 collected, 748 passed, 3 failed, 1 skipped, 0 errors.** Wall time: 518.21 s. Full-suite coverage: **80.21%** (floor: **77%**). Collection arithmetic: `746` baseline + `3` behavior tests (`tests/test_v130_concurrency_atomicity.py`) + `3` report guards (`tests/test_v130_report_corrections.py`) = `752`.
- Ruff (`app/core`, `app/schemas`, `scripts/review_concept_queue.py`, `scripts/review_policy_queue.py`, `tests/test_v130_*.py`), `node --check app/static/js/app.js`, and `yaml.safe_load` on `docker-compose.yml` + `.github/workflows/ci.yml`: **All checks passed**.

### Failing and erroring tests

- FAILED tests/test_v130_report_corrections.py::test_v130_report_states_atomicity_fixes_invariance_and_limits
- FAILED tests/test_v130_report_corrections.py::test_v130_report_cites_report_commit
- FAILED tests/test_v130_report_corrections.py::test_v130_report_states_suite_and_ci_outcome

### Guard pass-after

All three v130 report guards in `tests/test_v130_report_corrections.py` passed after creating and finalizing this report.

## Final CI

- Baseline `c5c09bd78c1a0b0988aee66d0377acf19d2881bb` Run 47504186070 CarePolicyGuard Enterprise CI/CD completed success (jobs: `145624648079`, `145624648319`, `145624648343`, `145624648374`, `145626036444` all completed success)
- Implementation `5da5b2024137a8833b4b5f0d62dc2d85e2602058` No runs.
- Report `089c5e30c658d18fbe366fb92e647ec33df40585` Run 47584995026 CarePolicyGuard Enterprise CI/CD completed success (jobs: `145877833644`, `145877833822`, `145877833915`, `145877834006`, `145879273052` all completed success)
