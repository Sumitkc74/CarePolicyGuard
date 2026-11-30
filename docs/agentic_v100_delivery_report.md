# CarePolicyGuard v100 Delivery Report — Fix UMLS-Key-Dependent Test Failures (Test-Only) & Guard Tests

**Report Commit**: `11b347facfb37404d31f451468622d86ac9bde9e` (`11b347f`, finalized in follow-up commit)
**Implementation Commit (Starting Head)**: `d734a49e7aa4255460e6f9cafd1eb89c864909fc` (`d734a49`)

---

## 1. What Did NOT Hold (Stated First)

1. **No Adjudication Code Changed & No New Measurement Run in v100**: Per the v100 prompt, `git diff d734a49..HEAD -- app/ scripts/` is empty. The settled no-UMLS agentic range remains `56–58/84` from v96 with `57/84` as the central value (`55/84` is the v98 live-UMLS run number).
2. **Known `test_v84_target_cases_rescue_kypho_and_cataract` Host-Latency Flake**: Remained untouched (out of scope; timing-sensitive under live Ollama 60 s budget on host).
3. **Synthetic Dev Vignettes Caveat**: All 84 vignettes (`DEV-*`) are synthetic, author-written development cases — not held-out and not clinical validation.

---

## 2. Task 1 — Fix Three UMLS-Key-Dependent Tests (Test-Only)

- **Root Cause Mechanism**: In `app/core/llm_judge.py:181` (`judge_equivalence_sync`), lines `229-231` call `get_umls_client()` from `app.services.umls_client` before falling through to `httpx.Client.post` (the LLM judge). When `UMLS_API_KEY` is configured via `.env`, `umls.is_configured` is `True`, so `"physical therapy"` in `CRIT-LUMB-01` resolves to a live UMLS CUI and returns `EQUIVALENT` before the mocked LLM response (`NOT_EQUIVALENT`) is ever reached.
- **Test-Only Fix (`tests/test_v87_umls_integration.py`)**: Inside `test_v87_judge_still_rejects_advocacy_in_gold_denied_case`, patched `app.services.umls_client.get_umls_client` to return `UMLSClient(api_key="", cache_path=None)` (`is_configured == False`) for the duration of that test. Assertion (`EquivalenceVerdict.NOT_EQUIVALENT` and `"failing the mandatory 6-week duration"`), criterion, span, and mocked LLM response are **unchanged**; no file under `app/` or `scripts/` changed (`git diff -- app/ scripts/` is empty).
- **Key-Configured Verification (`UMLS_API_KEY` configured in `.env`)**:
  - `test_v87_judge_still_rejects_advocacy_in_gold_denied_case`, `test_v89_invariance_and_safety_checks_pass`, `test_v90_prior_tests_and_invariants_pass`: **`3 passed in 6.00s`**.
  - Condition (viii) `test_v87_pre_judge_umls_resolves_equivalence_without_llm_call`: **`1 passed in 2.00s`**.
  - `ruff check tests/test_v87_umls_integration.py`: `All checks passed!`.

---

## 3. Task 2 & Task 4 — Guard Tests, Suite, and FINAL CI

- **Guard Tests (`tests/test_v100_report_corrections.py`, 3 tests)**:
  - Pre-report run: **`3 failed in 1.86s`** (`test_v100_report_states_v87_fix`, `test_v100_report_cites_report_commit`, `test_v100_report_states_suite_outcome`).
  - Post-report run (`f801879`): **`3 passed in 1.61s`**.
- **Full Pytest Suite (`f801879`, `588 tests collected in 20.78s`)**: **`587 passed, 1 failed, 2 warnings in 482.35s (0:08:02)`** — all three UMLS-key-dependent tests (`v87`, `v89`, `v90`) **passed** with `UMLS_API_KEY` configured; the single failure is the known live-Ollama host-latency flake `tests/test_v84_concession_defense.py::test_v84_target_cases_rescue_kypho_and_cataract` (`Judge time budget exceeded (62687.6ms / 60000.0ms)` on `DEV-LCD-KYPHO-APP`).
- **BENCH/v1 (`tests/test_benchmark.py` 5/5 + `tests/test_v1_heldout_regressions.py` 9/9)**: **`14 passed, 1 warning in 35.24s`**.
- **Ruff (`tests/test_v87_umls_integration.py`, `tests/test_v100_report_corrections.py`)**: `All checks passed!` (`0` errors).
- **JS Syntax (`node --check app/static/js/app.js`)**: Exit code `0`.
- **FINAL CI (GitHub Actions check-runs API)**:
  - `11b347f` — workflow run `46361003455`: `Code Quality & Type Checking` = `success` (`141655910940`), `Unit, Integration & Fuzz Test Suite` = `failure` (`141655910612`, pre-finalization placeholder guard), `Docker Build & Health Verification` = `skipped` (`141657189516`).
  - `f801879` — workflow run `46361108397`: all 3 jobs `success` (`Docker Build & Health Verification` `141657988032`, `Code Quality & Type Checking` `141656239500`, `Unit, Integration & Fuzz Test Suite` `141656239116`).

> **v101 Correction Note (Final CI Status for `bbb216b` — Added in Place)**:
> - `bbb216b` — workflow run `46362325189`, all 3 jobs `success` (`Docker Build & Health Verification` `141661758308`, `Unit, Integration & Fuzz Test Suite` `141660036144`, `Code Quality & Type Checking` `141660035877`).
> - Why this note exists: the CI subsection above recorded FINAL CI for `11b347f` and `f801879` but had no entry for `bbb216b` because its CI was still in progress when the delivery was written (the Suite job completed after delivery, and Docker had no check run until then). The final status above supersedes that; nothing else in this report changes.
