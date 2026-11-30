# CarePolicyGuard v107 Delivery Report — Milestone Step 2: Close Access / Erasure Gaps

- Starting head: `f78c6437130328172ae4ce4a83619ff4248ec5c9` (`f78c643`, baseline `611` collected after v104 landed; `02d82fb` was `608`)
- Implementation head: `6de583ead437f7b34725062705735530c59931f9` (`6de583e`)
- Report commit: `to-be-filled-in-finalization-commit`

---

## Anything That Did Not Hold (Stated First)

- **No adjudication code changed and no measurement was run**: Only access/erasure call sites, addendum caller binding, appeal-letter `run_id`, and the Task 6 corrections changed.
- **Step 3 and Step 4 not done**: The evidence-chain review screen (Step 3) and the browser / cross-worker walkthrough (Step 4) belong to future prompts.
- **Addendum NPI in sanitized preview**: `sanitized_ehr_preview` runs PHI masking, which redacts 10-digit NPIs as `[REDACTED-PHONE]`; caller binding is verified on `Author: <username>, <credential_title>` in `sanitized_ehr_preview` and `AdjudicationLog.user_id`.

---

## Tasks 1–5 — Access, Addendum Binding, Erasure & Appeal-Letter `run_id`

- **Task 1 — Five early-return branches authorized** (`app/schemas/contracts.py`, `app/api/routes.py`):
  - Added `user_id: int | None` to `CMSCoveragePacket` (`app/schemas/contracts.py:599`) and recorded `current_user.id` at packet creation in `adjudicate_record` and `append_clinical_addendum` (`adjudicate_auto` has no `current_user`, so unowned packets fail closed with 404).
  - Read sites (`get_coverage_packet`, `get_determination_record`, `get_deferral_queue_item`) now call `verify_case_record_access(case_id, log or _EPHEMERAL_PACKETS.get(case_id), current_user, db=db)` before returning any ephemeral packet (owner → 200, unrelated clinician → 404, auditor → 200 redacted).
  - Write sites (`append_clinical_addendum`, `delete_determination_record`) removed the early `return ephemeral` branch and call `verify_case_record_access(..., for_modification=True, db=db)`.
  - `verify_case_record_access` itself (`app/api/deps.py:191`) was NOT modified.
- **Task 2 — Write check enforced at the three write sites**:
  - `create_human_assessment`, `append_clinical_addendum`, and `delete_determination_record` all call `verify_case_record_access(case_id, log or _EPHEMERAL_PACKETS.get(case_id), current_user, for_modification=True, db=db)`. Read-only signers get `403`; owners and DB-assigned `DeferralQueueRecord` clinicians get `200`. Read sites were left on the read form.
- **Task 3 — Addendum re-adjudication bound to authenticated caller** (`append_clinical_addendum`):
  - Chose always-attest-as-caller binding: payload `clinician_name`/`clinician_npi` are ignored for attestation; `Author:` and `physician_name` use `current_user`'s `username`, `credential_title`, and `npi_number`, and `pipeline.adjudicate(..., user_id=current_user.id)` records the caller.
- **Task 4 — Erasure covers runs, assessments, and caches (Retention Rule)**:
  - **Retention rule**: `delete_determination_record` (`DELETE /api/v1/determination/{case_id}`) retains the scrubbed `AdjudicationLog` tombstone (`submission_status == "ERASED_TOMBSTONE"`) for audit continuity; `delete_single_audit_log` (`DELETE /api/v1/audit-logs/{case_id}`) deletes the `AdjudicationLog` row entirely (and enforces `verify_case_record_access(..., for_modification=True, db=db)`, keeping auditors `403`). **Both** endpoints delete all `EvaluationRun` and `HumanAssessmentRecord` rows for `case_id` and pop `_EPHEMERAL_PACKETS`, `_EPHEMERAL_EHR_TEXTS`, and `_EPHEMERAL_ADJUDICATIONS`. `list_case_evaluation_runs` skips legacy fallback synthesis when `submission_status == "ERASED_TOMBSTONE"`.
- **Task 5 — Appeal-letter PDF `run_id`** (`app/api/pdf_routes.py`):
  - `download_appeal_letter_pdf` accepts `run_id: str | None = None`, loads from `EvaluationRun` via shared `_load_run_packet`, raises `404` naming the run and case when missing/invalid (no fallback), and names the file `Appeal_Letter_{case_id}_{run_id}.pdf` when `run_id` is given.

---

## Task 6 — Small Corrections

- **Ruff fix (`app/api/routes.py`)**: Replaced `except Exception: pass` inside `get_coverage_packet`'s mismatch-rebuild `elif log.full_packet_json:` branch with `except (ValueError, KeyError, TypeError) as err:` + `logger.debug(...)`. `app/api/routes.py` ruff error count dropped from **`147`** to **`145`** (pre-v106 baseline).
- **v105 correction note (`docs/agentic_v105_delivery_report.md`)**: Appended `## Corrections (Added in v107)` documenting `88ce3f3` Suite failure (`141767559920`), `3516b10` green CI (`141770437278`, `141767921946`, `141767921943`), and `0a25508`'s `--vignettes` schema-normalization disclosure.

---

## Task 7 & Task 8 — Behavior & Guard Tests

- **Task 7 (`tests/test_v107_access_erasure.py`)**:
  - Fail-first (before Tasks 1–5): `6 failed in 4.72s` (`test_ephemeral_packet_read_requires_case_access`, `test_human_assessment_write_requires_owner_or_assigned`, `test_addendum_replay_binds_authenticated_caller`, `test_erasure_removes_runs_assessments_and_caches`, `test_appeal_letter_pdf_with_run_id_exports_selected_run`, `test_delete_audit_log_requires_case_access`).
  - Pass-after (after final `routes.py` fix): `6 passed in 5.42s`.
- **Task 8 (`tests/test_v107_report_corrections.py`)**:
  - Fail-first (before report): `3 failed in 2.49s`.

---

## Task 10 — Full Suite, BENCH/v1, Ruff, JS & FINAL CI

- Collection, full suite (`pytest tests/`), `BENCH/v1`, `ruff check`, `node --check`, and FINAL CI run IDs will be recorded in the finalization commit after Task 10 completes.
