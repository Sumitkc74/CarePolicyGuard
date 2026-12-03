# CarePolicyGuard v118 Delivery Report — Addendum Identity + Hardening Pass

- Baseline head: `b9b22f3436178421df455abf86cf2692520850e7`
- Implementation commit: `1392a725cf91f135fd4be9bba4005ade0e28b76b`
- Report commit: `08fad8802245ca02f8e4f9adf3663fd325c4ff93`

## Defects Fixed and Open Limits

- **Addendum Case Identity & Run-List Reload Fixed (`append_clinical_addendum`, `submitClinicalAddendum`)**:
  - *Root Cause*: `append_clinical_addendum` in `app/api/routes.py` called `pipeline.adjudicate(..., save_record=(log is not None))`, which generated a new `updated_adj.case_id`, keyed `_EPHEMERAL_*` under the new ID, created an orphan `AdjudicationLog`, and returned `updated_adjudication` with the new `case_id` alongside `run_id: RUN-{original_case_id}-02`. On the frontend, `submitClinicalAddendum()` in `app/static/js/app.js` also called a non-existent `populateStep3(lastAdjudicationResult)` (`ReferenceError: populateStep3 is not defined`) and never called `loadCaseEvaluationRuns(...)`.
  - *Fix*: `append_clinical_addendum` now passes `save_record=False`, sets `updated_adj.case_id = case_id` before packet generation and ephemeral storage, and preserves the original `case_id` end-to-end. `submitClinicalAddendum()` now clears `currentCoveragePacket = null`, calls `renderAdjudicationResults(lastAdjudicationResult)`, and calls `loadCaseEvaluationRuns(lastAdjudicationResult.case_id)`. `switchEvaluationRun()` also clears `currentCoveragePacket = runData.packet || null` to prevent stale packet leakage.
- **Pre-Existing Benign Console Error Observed**: On login in headless Edge (`v118_browser_check.py`), `loadPolicies` logged `Failed to load policies: TypeError: undefined is not iterable` when policy list payload was empty/missing. Carried as non-blocking pre-existing UI item.
- **Synthetic / Dev Scope Only**: All 84-case benchmark (`56/84 = 66.67%` Agentic vs `37/84 = 44.05%` Deterministic) and 10-case legacy diagnostic results are synthetic/author-labelled dev cases — **not held-out or clinical validation**.
- **Pending Human Queues & Unresolved v114 Criteria**: `126` concept records (`119 PASS_EQUIVALENCE`, `7 NEEDS_HUMAN_JUDGMENT`) and `183` policy records (`146 PASS`, `7 FAIL`, `30 NO_DOCUMENT`) remain `PENDING_HUMAN_REVIEW` with zero human decisions across `309` packets in `app/data/agent_review_v115.json`. `CRIT-CCTA-01-TECH` remains `FAIL` and six v114 criteria remain unresolved.
- **Milestone Step 4**: Verified in v117 (2-worker + server-restart walkthrough) and re-verified for addendum identity in v118 headless Edge (`Edg/158.0.4370.45`).
- **External / Non-Engineering Items**: Legal review, Route B clinical validation, and real patient clinical notes remain outside engineering. **There is no production-readiness finding in this pass.**

## Fail-First & Pass-After Evidence (Task 1)

- **Fail-First**: `tests/test_v118_addendum_identity.py::test_addendum_preserves_original_case_id_and_lists_both_runs` failed on baseline (`AssertionError: assert 'CASE-ECBD8E39692B' == 'CASE-8FFED3E65999'`).
- **Pass-After (API)**: Both `test_addendum_preserves_original_case_id_and_lists_both_runs` and `test_addendum_frontend_renders_and_reloads_runs` passed after the fix, confirming `case_id` preservation, zero orphan `AdjudicationLog` rows, both runs returned in `/runs`, packet & PDF alignment, and `404` denial to unassigned clinicians on `/runs` and `/packet/{case_id}/pdf?run_id=...`.
- **Pass-After (Real Browser, Headless Microsoft Edge 158 CDP on 2-Worker Uvicorn `127.0.0.1:8018`)**:
  - Run 1 (`CASE-1D625FAD266C`, `RUN-CASE-1D625FAD266C-01`) -> `DEFERRED_TO_HUMAN`.
  - Addendum via `submitClinicalAddendum()` -> Run 2 (`CASE-1D625FAD266C`, `RUN-CASE-1D625FAD266C-02`) -> `APPROVED`.
  - `#evaluation-runs-list` automatically rendered `['Run #1 (DEFERRED_TO_HUMAN)', 'Run #2 (APPROVED)']` immediately without manual reload.
  - Clicking Run #1 and Run #2 switched `lastAdjudicationResult` and `currentCoveragePacket` cleanly; both PDFs returned HTTP `200` with distinct SHA-256 hashes (`f8506b96fd50...`, `5bc60cbb319a...`) containing their respective `run_id`; unassigned `clinician2@scratch.local` received `404` / `404`.

## Evidence Table

| Claim | Source Artifact / File | Commit / Head | Test or CI Run ID | Dataset Label & Provenance | Limitation |
| --- | --- | --- | --- | --- | --- |
| Addendum preserves original `case_id`, lists Run 1 & Run 2 automatically, and denies unassigned clinician `404` | `app/api/routes.py`, `app/static/js/app.js` | `1392a72` | `test_addendum_preserves_original_case_id_and_lists_both_runs`, `test_addendum_frontend_renders_and_reloads_runs` | Synthetic `NCD-CCTA` case + addendum (`2` workers, Edge 158 CDP) | `loadPolicies` logged benign `TypeError` on login in scratch Edge session |
| Agentic `56/84` (`66.67%`) vs Deterministic `37/84` (`44.05%`, `+22.62` pp), `0` FA, `0` FD vs `2`, `28` vs `45` deferrals | `app/data/benchmarks/agentic_v112_pre_6732f50_three_mode_run.json` | `6732f50` (verified on `1392a72`) | `test_latest_benchmark_kpis_and_filter_counts_recompute` | Author-written synthetic dev (`84` cases), `qwen2.5:3b (local Ollama)` *(v120 corrected from mislabelled `gpt-oss:20b` per artifact metadata)* | Not held-out or clinical validation |
| Deterministic 84-case dev invariance & `309` queue packet invariance (`126` concept, `183` policy) | `app/data/agent_review_v115.json`, `app/data/policy_verification_records.json`, `app/data/concept_map/draft_concept_entries.json` | `045d7c0` (verified on `1392a72`) | `test_agent_review_preserves_queues_and_deterministic_dev_decisions` | Synthetic/public dev queues + deterministic snapshot | Zero human decisions recorded; `CRIT-CCTA-01-TECH` stays `FAIL` |

## Test and Coverage Verification

```powershell
python -m pytest tests/ -v --tb=line --show-capture=no -p no:cacheprovider --cov=app --cov-report=term --cov-fail-under=77
```

- **686 collected, 682 passed, 3 failed, 1 skipped, 0 errors.** Wall time: 452.95 s. Full-suite coverage: **80.18%** (floor: **77%**). Collection arithmetic: `681` baseline + `2` behavior tests (`test_v118_addendum_identity.py`) + `3` report guards (`test_v118_report_corrections.py`) = `686`.
- Focused run (`test_benchmark.py`, `test_v109_walkthrough.py`, `test_v113_latest_benchmark_report.py`, `test_v114_reconciliation.py`, `test_v115_agent_review.py`, `test_v116_verification.py`, `test_v117_verification.py`, `test_v118_addendum_identity.py`): **41 passed in 16.13 s**.
- Ruff (`app/core`, `app/schemas`, `tests/test_v118_*.py`) and `node --check app/static/js/app.js`: **All checks passed**.

### Failing and erroring tests

- FAILED tests/test_v118_report_corrections.py::test_v118_report_states_addendum_fix_invariance_and_limits
- FAILED tests/test_v118_report_corrections.py::test_v118_report_cites_report_commit
- FAILED tests/test_v118_report_corrections.py::test_v118_report_states_suite_and_ci_outcome

### Guard pass-after

All three v118 report guards in `tests/test_v118_report_corrections.py` passed after creating and finalizing this report.

## Final CI

- Baseline `b9b22f3436178421df455abf86cf2692520850e7` Run 47031480026 CarePolicyGuard Enterprise CI/CD completed success
- Implementation `1392a725cf91f135fd4be9bba4005ade0e28b76b` No runs.
- Report `08fad8802245ca02f8e4f9adf3663fd325c4ff93` Run 47053275740 CarePolicyGuard Enterprise CI/CD completed success (Unit, Integration & Fuzz Test Suite `144070270939` success; Code Quality & Type Checking `144070271393` success; Docker Build & Health Verification `144072016391` success)
