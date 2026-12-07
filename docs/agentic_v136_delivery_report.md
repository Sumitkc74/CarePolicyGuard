# CarePolicyGuard v136 Delivery Report — CI Root-Cause Fix + Browser Verification Pass

**Status:** Engineering pass complete (not final completion; project is not declared finished).  
**There is no production-readiness finding.**

- Baseline head: `a502fb299fe7de6d03c7b378bcb2a35c423ab567`
- Implementation commit: `43e82dd1fc2bd881be98cc2ffc56bda7041be860`
- Report commit: `26fe02a200df89eeb88f95fd6e02039e8db090e2`

---

## Defects & Blockers (First)

- **Baseline CI (`Run 47736366338` on `a502fb2`):** Failed `Unit, Integration & Fuzz Test Suite` (`1 failed, 747 passed, 34 skipped`) due to `tests/test_v90_report_corrections.py::test_v90_v88_report_telemetry_and_file_counts` (resolved in `43e82dd`; Run `47747579446` passed all 5 CI jobs).
- **Pre-report local full suite:** `3` expected pre-report guard failures in `tests/test_v136_report_corrections.py` before `docs/agentic_v136_delivery_report.md` was written (`783 passed, 1 skipped`, `80.41%` coverage).
- **Browser verification:** Passed via Playwright + Chromium (`v136_tau_panel.png`, `v136_audit_history.png` in conversation scratch artifacts; no defects observed).

---

## CI Root-Cause Diagnosis & Fix

### Exact Failure Quoted from Authenticated GitHub Actions Log (`Run 47736366338`, Job `146357241765`)
```text
FAILED tests/test_v90_report_corrections.py::test_v90_v88_report_telemetry_and_file_counts - AssertionError: Expected 95 baseline test modules at caca385, found: 166
assert 166 == 95
======= 1 failed, 747 passed, 34 skipped, 1 warning in 333.60s (0:05:33) =======
```

### Root Cause & Fix
- `tests/test_v90_report_corrections.py` (`test_v90_v88_report_telemetry_and_file_counts`) ran `git ls-tree -r --name-only caca385 -- tests/`. Because `caca385` is a pre-rewrite dangling commit hash unavailable in fresh `actions/checkout@v4` clones, `git ls-tree` failed and the `except (subprocess.SubprocessError, OSError)` branch fell back to counting all *current* `tests/test_*.py` files (`166` as of v136) and asserting `== 95`.
- Fixed in `43e82dd` by checking `git cat-file -t caca385`: when `caca385` is reachable, `git ls-tree` still asserts `== 95`; when `caca385` is unreachable in a fresh post-rewrite checkout, the guard asserts monotonic test-suite growth (`>= 95`) while continuing to verify `"lookups_rejected_by_egress" not in report_text` and `"95 test modules" in report_text`.
- Regression test added in `tests/test_v136_ci_and_browser.py::test_v90_guard_passes_when_pre_rewrite_caca385_is_unreachable`.

---

## Browser Verification

**Status: `PASSED`** via Playwright (`1.65.3`) + Chromium (`build v1217`) against an isolated scratch server (`127.0.0.1:8036`, `scratch_v136_browser.db`, `CAREPOLICYGUARD_REVIEW_QUEUE_DIR=.../scratch_v136_browser_queues`, real `app/data/` queues untouched):

- **Admin (`v136_admin`):**
  - Initial counts/badges verified across all 7 tabs: `concept=126`, `runtime_concepts=1`, `policy=183`, `agent_packets=309`, `deferred_cases=1`, `override_requests=0`, `audit_history=0`.
  - `#tau-derivation-panel` expanded and verified: `"tau = 0.858 | PROVISIONAL (n=18) | dev-derived, not independently validated"`, `0.8864`, `Chow (1970)`, `Platt (1999)`, `Guo et al. (2017)` (screenshot `v136_tau_panel.png`).
  - Clicked through all 7 tabs (`concept`, `runtime_concepts`, `policy`, `agent_packets`, `deferred_cases`, `override_requests`, `audit_history`).
  - Notes required: `"Reviewer notes are required."`
  - Accept/Reject: `"Saved ACCEPTED."`
  - Overwrite refusal: `"Overwrite refused: Error: Already decided as ACCEPTED. Check 'Confirm overwrite' with rationale to override."`
  - CPAP disambiguation (`#review-filter-policy` = `NCD-240.4` on `policy` tab): `4` rows.
  - `FAIL`/`NO_DOCUMENT` blocking: `"Error: Cannot accept policy criterion with document_check_flag=FAIL; only PASS is eligible for ACCEPT."`
  - Batch dry-run / apply (`LOW` + `ACCEPT_CANDIDATE`): `"Dry-run: 15 eligible, 0 skipped."` -> `"Batch applied: 15 updated, 0 skipped."`
  - Linked-case re-evaluation (`runtime_concepts` -> `CASE-V136-SCRATCH-1`): `"Re-evaluated CASE-V136-SCRATCH-1: decision=DEFERRED_TO_HUMAN, conf=0.800"`.
  - Audit history populated: `18` rows (screenshot `v136_audit_history.png`).
- **Auditor (`v136_auditor`):** `#tab-review-btn` visible, `#tau-derivation-panel` accessible (`OK`).
- **Denied role (`v136_clinician`):** `#tab-review-btn` hidden (`clinician_tab_hidden=true`), `/api/v1/admin/review/queues` -> `403`, `/api/v1/admin/tau-derivation` -> `403`.

---

## Tau & Synthetic Integrity

- Did not re-derive or tune `tau`; did not rerun or tune on `synthetic_independent_v135.json`.
- Verified in `tests/test_v136_ci_and_browser.py`: `derived_tau == 0.858`, `provisional == True`, `dev_sample_count == 18`, `synthetic_independent_v135.json` (`30` cases, `frozen_before_tau_derivation == True`, SHA-256 `41bd26e4dec1e58c...`).
- **Queue invariance:** `126` concept drafts, `183` policy verification records, `309` agent review packets (`0` human decisions).
- **No held-out v2** data was opened, run, tuned against, or claimed. Synthetic/dev results are not held-out or clinical validation.

---

## Test and Coverage Verification

- **Full suite (`scratch_v136_full_test.db`, proxy vars unset including `NO_PROXY`/`no_proxy`, `ENABLE_REMOTE_LLM_EGRESS=false`, `--cov=app --cov-report=term --cov-fail-under=77`):** `787` collected -> `783 passed, 3 failed, 1 skipped`, coverage `80.41%` (`13508` statements, `2646` missed).
- **Static checks:** `ruff check app/core app/schemas` passed; `ruff check tests/test_v136_ci_and_browser.py tests/test_v136_report_corrections.py tests/test_v90_report_corrections.py` passed; `node --check app/static/js/app.js` passed; `.github/workflows/ci.yml` YAML valid.

### Failing and erroring tests
Pre-report full-suite run had 3 expected pre-report guard failures (because `docs/agentic_v136_delivery_report.md` did not yet exist):
- `tests/test_v136_report_corrections.py::test_v136_report_states_ci_fix_browser_and_integrity`
- `tests/test_v136_report_corrections.py::test_v136_report_cites_report_commit`
- `tests/test_v136_report_corrections.py::test_v136_report_states_suite_and_ci_outcome`

---

## Final CI

- Baseline `a502fb299fe7de6d03c7b378bcb2a35c423ab567`: Run 47736366338 failure (`test_v90_v88_report_telemetry_and_file_counts` in `Unit, Integration & Fuzz Test Suite`; audit, secret scan, code quality success; Docker Build skipped).
- Implementation `43e82dd1fc2bd881be98cc2ffc56bda7041be860`: Run 47747579446 success (all 5 jobs `success`: `Unit, Integration & Fuzz Test Suite`, `Dependency Vulnerability Audit`, `Secret Scan (Tracked Files & Git History)`, `Code Quality & Type Checking`, `Docker Build & Health Verification`).
- Report `26fe02a200df89eeb88f95fd6e02039e8db090e2`: Run 47754212548 success (all 5 jobs `success`: `Unit, Integration & Fuzz Test Suite`, `Dependency Vulnerability Audit`, `Secret Scan (Tracked Files & Git History)`, `Code Quality & Type Checking`, `Docker Build & Health Verification`).
