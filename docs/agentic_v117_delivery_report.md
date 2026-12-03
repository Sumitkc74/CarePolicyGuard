# CarePolicyGuard v117 Delivery Report — Browser Walkthrough & Report Consistency Pass

- Baseline head: `eee9eddd51897d365d894fe61eec21e1cf560908`
- Implementation commit: `72cd490c9bd822aac9707687b13fa5a0bade2a16`
- Report commit: `9f5ea81307e46c770c840f63f9d90dc49b731b7c`

## Defects Found, Fixed, and Open Limits

- **Security/Access Defect Caught & Fixed (`app/api/pdf_routes.py`)**: During the live Milestone Step 4 walkthrough across 2 Uvicorn workers, `GET /api/v1/packet/{case_id}/pdf?run_id={run_id}` (and `appeal-letter/pdf?run_id=...`) skipped `verify_case_record_access()` whenever `run_id` was passed, returning HTTP `200` to an unassigned clinician (`clinician2@scratch.local`). Fixed `_load_run_packet()` to verify `AdjudicationLog` access via `verify_case_record_access(case_id, log, current_user, db=db)`; unassigned clinicians now receive HTTP `404` across `/runs`, `/packet/{case_id}/pdf?run_id=...`, and `/packet/{case_id}/appeal-letter/pdf?run_id=...` (covered by `tests/test_v117_verification.py::test_pdf_run_id_export_denies_unassigned_clinician`).
- **Observed Minor UI Note**: During `submitClinicalAddendum()` on `CASE-64E1B61245C5`, the backend returned `run_id: RUN-CASE-64E1B61245C5-02` (`APPROVED`) while `data.case_id` carried a newly generated `CASE-1C187B83DEAB`, so the run-history button list required `loadCaseEvaluationRuns('CASE-64E1B61245C5')` to list both runs together. Carried explicitly for follow-up polish.
- **Synthetic / Dev Scope Only**: All 84-case benchmark (`56/84 = 66.67%` Agentic vs `37/84 = 44.05%` Deterministic) and 10-case legacy diagnostic results are synthetic/author-labelled dev cases — **not held-out or clinical validation**.
- **Pending Human Queues & Unresolved v114 Criteria**: `126` concept records (`119 PASS_EQUIVALENCE`, `7 NEEDS_HUMAN_JUDGMENT`) and `183` policy records (`146 PASS`, `7 FAIL`, `30 NO_DOCUMENT`) remain `PENDING_HUMAN_REVIEW` with zero human decisions across `309` packets in `app/data/agent_review_v115.json`. `CRIT-CCTA-01-TECH` remains `FAIL` and six v114 criteria remain unresolved.
- **External / Non-Engineering Items**: Legal review, Route B clinical validation, and real patient clinical notes remain outside engineering. **There is no production-readiness finding in this pass.**

## Task 1 — Real Browser Walkthrough (Headless Microsoft Edge 158 CDP, 2-Worker Uvicorn)

Executed against a fresh scratch SQLite database (`scratch_v117_browser.db`, `SEED_DEMO_USERS=false`, `ENABLE_REMOTE_LLM_EGRESS=false`) served by 2 Uvicorn workers on `127.0.0.1:8017` using headless **Microsoft Edge 158** (`Edg/158.0.4370.45`) over Chrome DevTools Protocol (`websockets`):

1. **Unauthenticated & Role Access**:
   - Unauthenticated `GET /api/v1/benchmark/latest-report` and `POST /api/v1/benchmark/run` returned `401` / `401`.
   - **Admin** (`admin@scratch.local`) logged in via UI: `0` console errors, `0` JS exceptions (`ReferenceError: async is not defined` confirmed resolved).
   - **Auditor** (`auditor@scratch.local`) opened Benchmark Lab and loaded `Showing 84 of 84 cases`.
   - **Clinician** (`clinician@scratch.local`): `#tab-benchmark-btn` hidden (`display: none`), server-side `GET /api/v1/benchmark/latest-report` -> `403`, `POST /api/v1/benchmark/run` -> `403`.
2. **Admin Benchmark Lab & Legacy Diagnostic**:
   - Committed 84-case report loaded (`Showing 84 of 84 cases (50 with any discordant arm).`); `6` provenance chips, `4` KPI cards (`66.67%`, `0`, `0`, `28 vs 45`), `4` arm cards, `84` rows (`50` discordant highlighted), `0` legacy `/api/v1/benchmark/run` requests before expansion.
   - Outcome filter (`discordant=50`, `deferral=48`, `false-denial=2`, `all=84`), policy dropdown (`NCD-CCTA=2`), and search (`CCTA=2`) all matched.
   - Expanding `#legacy-benchmark-disclosure` triggered `POST /api/v1/benchmark/run` and displayed `Config B: 73.5%` (`25/34 spans`), `Config C: 100.0%` (`37/37 spans`), `Config D: 100.0%` (`39/39 audits`); `0` console errors/exceptions after expansion.
3. **Milestone Step 4 (2-Worker + Server Restart Persistence)**:
   - Submitted synthetic `NCD-CCTA` case in UI as `clinician@scratch.local`: Run 1 (`CASE-64E1B61245C5`, `RUN-CASE-64E1B61245C5-01`) -> `DEFERRED_TO_HUMAN`; exported Run 1 PDF (SHA-256 `3aedc549aa9c...`, contains `RUN-CASE-64E1B61245C5-01`).
   - Added `CCTA_APP_ADDENDUM` via UI Addendum modal -> Run 2 (`RUN-CASE-64E1B61245C5-02`) -> `APPROVED`; switched Run 1 <-> Run 2 in UI (`switchEvaluationRun`), verifying on-screen decisions matched; exported Run 2 PDF (SHA-256 `4dba296f4bb6...`, contains `RUN-CASE-64E1B61245C5-02`).
   - Killed and restarted the 2-worker Uvicorn server (new worker PIDs `19024`, `26916`), logged into a fresh Edge session, verified both runs and PDFs persisted across restart, and verified unassigned `clinician2@scratch.local` received `404` on `/runs` and `404` on `/packet/{case_id}/pdf?run_id=...`.

## Evidence Table (Task 2 — Report & Docs Consistency Audit)

| Claim | Source Artifact / File | Commit / Head | Test or CI Run ID | Dataset Label & Provenance | Limitation |
| --- | --- | --- | --- | --- | --- |
| `README.md` Benchmark table updated from stale `68.0%`/`87.5%` to `73.5%` (`25/34`), `100.0%` (`37/37`), `100.0%` (`39/39`) & removed `production-grade` overclaim | `README.md`, `app/agents/empirical_harness.py` | `72cd490` | `test_legacy_span_faithfulness_ratios_and_empty_spans` | Synthetic `BENCHMARK_VIGNETTES` (`10` cases), offline | Config A uses offline simulated fallback when no LLM is active |
| Agentic `56/84` (`66.67%`) vs Deterministic `37/84` (`44.05%`, `+22.62` pp), `0` FA, `0` FD vs `2`, `28` vs `45` deferrals (`37.8%` fewer) | `app/data/benchmarks/agentic_v112_pre_6732f50_three_mode_run.json` | `6732f50` (verified on `72cd490`) | `test_latest_benchmark_kpis_and_filter_counts_recompute` | Author-written synthetic dev (`84` cases), `qwen2.5:3b (local Ollama)` *(v120 corrected from mislabelled `gpt-oss:20b` per artifact metadata)* | Not held-out or clinical validation; `31` cases `> 60 s` |
| Unassigned clinician denied `404` on `run_id` PDF & appeal exports | `app/api/pdf_routes.py` | `72cd490` | `test_pdf_run_id_export_denies_unassigned_clinician` | Synthetic `NCD-CCTA` test case | Fixed in v117 after live Edge walkthrough caught `200` leak |
| Deterministic 84-case dev invariance & `309` queue packet invariance (`126` concept, `183` policy) | `app/data/agent_review_v115.json`, `app/data/policy_verification_records.json`, `app/data/concept_map/draft_concept_entries.json` | `045d7c0` / `72cd490` | `test_agent_review_preserves_queues_and_deterministic_dev_decisions` | Synthetic/public dev queues + deterministic snapshot | Zero human decisions recorded; `CRIT-CCTA-01-TECH` stays `FAIL` |

## Test and Coverage Verification

```powershell
python -m pytest tests/ -v --tb=line --show-capture=no -p no:cacheprovider --cov=app --cov-report=term --cov-fail-under=77
```

- **681 collected, 677 passed, 3 failed, 1 skipped, 0 errors.** Wall time: 469.89 s. Full-suite coverage: **80.18%** (floor: **77%**). Collection arithmetic: `677` baseline + `1` behavior test (`test_v117_verification.py`) + `3` report guards (`test_v117_report_corrections.py`) = `681`.
- Focused run (`test_benchmark.py`, `test_v109_walkthrough.py`, `test_v113_latest_benchmark_report.py`, `test_v114_reconciliation.py`, `test_v115_agent_review.py`, `test_v116_verification.py`, `test_v117_verification.py`): **39 passed in 16.92 s**.
- Ruff (`app/core`, `app/schemas`, `app/api/pdf_routes.py --ignore B008`, `test_v117_*.py`) and `node --check app/static/js/app.js`: **All checks passed**.

### Failing and erroring tests

- FAILED tests/test_v117_report_corrections.py::test_v117_report_states_browser_walkthrough_and_evidence_table
- FAILED tests/test_v117_report_corrections.py::test_v117_report_cites_report_commit
- FAILED tests/test_v117_report_corrections.py::test_v117_report_states_suite_and_ci_outcome

### Guard pass-after

All three v117 report guards in `tests/test_v117_report_corrections.py` passed after creating and finalizing this report.

## Final CI

- Baseline `eee9eddd51897d365d894fe61eec21e1cf560908` Run 47013932227 CarePolicyGuard Enterprise CI/CD completed success
- Implementation `72cd490c9bd822aac9707687b13fa5a0bade2a16` No runs.
- Report `9f5ea81307e46c770c840f63f9d90dc49b731b7c` Run 47029717409 CarePolicyGuard Enterprise CI/CD completed success (Code Quality & Type Checking `143991281837` success; Unit, Integration & Fuzz Test Suite `143991282238` success; Docker Build & Health Verification `143993321045` success)
