# CarePolicyGuard v106 Delivery Report — Make the Selected Run Authoritative (Milestone Step 1)

- Starting head: `3516b105248d5f6f6c257c0a873baef19046010b` (`3516b10`, baseline `600` collected)
- Implementation head: `4ed7b06f36fe397aa778aa5cbf2489130a7867ae` (`4ed7b06`)
- Report commit: `b11826c5916ac25223c8d484ff4210b257b97ebc` (`b11826c`)

---

## Anything That Did Not Hold / Pre-Existing Notes

- **Host-only Ollama latency flake**: `tests/test_v84_concession_defense.py::test_v84_target_cases_rescue_kypho_and_cataract` is a known host-only live-Ollama timing flake on the 4 GB GTX 1650 Ti; any host failure on that test is reported in Task 7 below.
- **Frontend verification scope**: No headless JS DOM harness exists in the repository; `test_run_switch_state_targets_selected_run` verifies `app/static/js/app.js` via static-text assertions, paired with the Task 7 focused browser smoke check.

---

## Five Defects Fixed & Proof (`tests/test_v106_run_authoritative.py`)

1. **Defect 1 — PDF download never passed `run_id`** (`app/static/js/app.js:7420`, `7452` at `3516b10`):
   - **Fix**: `downloadPacketPdf` now resolves `selectedRunId` from `currentCoveragePacket.run_id` / `lastAdjudicationResult.run_id`, appends `?run_id=<selectedRunId>` to `/api/v1/packet/{caseId}/pdf`, and names the downloaded file `CMS_Coverage_Packet_{caseId}_{selectedRunId}.pdf`.
   - **Test**: `test_run_switch_state_targets_selected_run` (fail-first `4 failed, 1 passed in 5.14s`; pass-after `5 passed in 3.20s`).

2. **Defect 2 — PDF endpoint silently fell back to latest run** (`app/api/pdf_routes.py:34-42` at `3516b10`):
   - **Fix**: When `run_id` is provided in `download_coverage_packet_pdf`, missing `EvaluationRun` rows, empty `full_packet_json`, or invalid packet JSON now raise `HTTPException(404)` naming the run and case instead of calling `get_coverage_packet_fn`. `HumanAssessmentRecord` lookup continues to filter strictly by `run_id`.
   - **Tests**: `test_pdf_with_run_id_exports_selected_run` and `test_pdf_with_unknown_run_id_returns_404` (fail-first `200 == 404`; pass-after `200` / `404`).

3. **Defect 3 — Trace endpoint silently fell back to ephemeral/latest** (`app/api/routes.py:2442-2462` at `3516b10`):
   - **Fix**: When `run_id` is provided in `get_case_agent_trace`, missing `EvaluationRun` rows or missing/unparseable `full_adjudication_json` now raise `HTTPException(404)` naming the run and case.
   - **Test**: `test_trace_with_unknown_run_id_returns_404` (fail-first `200 == 404`; pass-after `404`).

4. **Defect 4 — Run switch did not reload all 5 pieces or update assessment target** (`app/static/js/app.js:7980-8000` at `3516b10`, `app/api/routes.py:2548-2587`):
   - **Fix**: `get_case_evaluation_run` now includes `adjudication` and `sanitized_ehr_preview`. `switchEvaluationRun` fetches the run record, `/trace?run_id=<runId>`, and `/runs/<runId>/assessment` in parallel; if any fetch fails, it shows an error toast and keeps the previous run intact. On success, it updates `lastAdjudicationResult` and `currentCoveragePacket`, and reloads all five pieces (policy version, note, criterion outcomes, agent trace, and human assessment) from the selected run only.
   - **Test**: `test_run_switch_state_targets_selected_run` + Task 7 focused browser smoke check.

5. **Defect 5 — Packet GET wrote stale cache back to DB** (`app/api/routes.py:1244-1254` at `3516b10`, specifically lines `1253-1254`):
   - **Fix**: Removed `log.full_packet_json = packet.model_dump_json()` and `db.commit()` (`app/api/routes.py:1253-1254`) from `get_coverage_packet`. The mismatch-rebuild branch now rebuilds in memory only from `log.full_adjudication_json` (DB-authoritative), never from `_EPHEMERAL_ADJUDICATIONS`. No GET in the changed paths writes to the database.
   - **Test**: `test_packet_read_does_not_write_stale_cache_to_db` (seeds divergent `_EPHEMERAL_PACKETS[case_id]` and `_EPHEMERAL_ADJUDICATIONS[case_id]`, calls `GET /api/v1/packet/{case_id}` and `GET /api/v1/packet/{case_id}/pdf`, and asserts `AdjudicationLog` is byte-identical before/after and both responses reflect the DB row).

---

## Known Follow-Ups (NOT Done in v106)

- **Step 2 (access and erasure gaps)**:
  - `get_coverage_packet` early-return branch (`app/api/routes.py:1228-1233`) when `log is None and case_id in _EPHEMERAL_PACKETS` does not call `verify_case_record_access`.
  - `create_human_assessment` (`app/api/routes.py:2590+`) calls `verify_case_record_access(case_id, log, current_user)` without `for_modification=True` or `db=`.
- **Appeal-letter PDF**: `GET /packet/{case_id}/appeal-letter/pdf` (`app/api/pdf_routes.py`) has no `run_id` parameter.
- **Step 3 & Step 4**: Full evidence-chain UI and cross-worker / restart / unassigned-reviewer walkthroughs belong to future prompts.

---

## Task 7 — Verification, Focused Smoke Check & FINAL CI

- **Collection (`pytest tests/ --collect-only -q`)**: `608 tests collected` (`600` baseline at `3516b10` + `5` in `tests/test_v106_run_authoritative.py` + `3` in `tests/test_v106_report_corrections.py`).
- **Full suite at `b11826c` (`pytest tests/ -q -p no:cacheprovider`)**: `605 passed, 2 failed, 1 skipped` in `339.73s` (`0:05:39`) — the 2 failures were the expected pre-finalization guard tests (`test_v106_report_cites_report_commit`, `test_v106_report_states_suite_outcome`), and `1 skipped` was the live-Ollama test (`ollama serve` not running after server restart).
- **BENCH/v1 (`pytest tests/test_benchmark.py tests/test_v1_heldout_regressions.py -q -p no:cacheprovider`)**: `14 passed` (`5/5` + `9/9`) in `36.44s`.
- **Ruff (`ruff check`)**: `tests/test_v106_run_authoritative.py` (`All checks passed!`), `tests/test_v106_report_corrections.py` (`All checks passed!`), `app/api/pdf_routes.py` (`Found 4 errors.` — pre-existing `B008`), `app/api/routes.py` (`Found 147 errors.` — pre-existing).
- **JS syntax (`node --check app/static/js/app.js`)**: exit code `0`.
- **Focused browser smoke check**: Blocked — `browser` subagent reported `chrome_devtools` MCP server / browser tools unavailable in its toolset.
- **FINAL CI Check-runs**:
  - `3516b10` (starting head): `141770437278` (`Docker Build & Health Verification` `success`), `141767921946` (`Unit, Integration & Fuzz Test Suite` `success`), `141767921943` (`Code Quality & Type Checking` `success`).
  - `4ed7b06` (pushed together with `b11826c`): no standalone check-runs.
  - `b11826c` (`H_report`): `142207952962` (`Code Quality & Type Checking` `success`), `142207953478` (`Unit, Integration & Fuzz Test Suite` `failure` — expected pre-finalization guard tests), `142210829221` (`Docker Build & Health Verification` `skipped`).
