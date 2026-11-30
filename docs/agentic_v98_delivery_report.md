# CarePolicyGuard v98 Delivery Report — UMLS Proof Re-run, v97 CI Correction & Guard-Test Fix

**Report Commit**: `f605396e46f4132c520bc9646216b4d702b8b3b7` (`f605396`, finalized in follow-up commit)
**Implementation Commit (Verified Head)**: `01d439fa0af9180d46f0114a23ca9d949b5d5f06` (`01d439f`)

---

## 1. What Did NOT Hold (Stated First)

1. **UMLS Proof Is Still `BLOCKED` on `UMLS_API_KEY` (`NOT SET`)**: In this fresh session's process at `01d439f`, `UMLS_API_KEY` is still **`NOT SET`** in both `os.getenv("UMLS_API_KEY")` and `app.core.config.settings.UMLS_API_KEY`. The restart did **not** fix the pickup, so the key is still not reaching the session's process; the user must restart the agent app (or the laptop) and run the proof in a later prompt. Per Task 1, no extra measurement was run.
2. **Prior Judge-Call & Latency Bounds (Carried from v95/v96, Unchanged)**: No new benchmark ran in v98 (`UMLS_API_KEY` not set). The v95 run missed `total_judge_calls <= 108` (`121`), and the v96/v96b runs missed `mean_case_wall_time_seconds <= 27.55 s` (`28.57 s` / `27.97 s`), `cases_exceeding_60s_wall <= 27` (`30` / `29`), and `total_budget_halts <= 1` (`3` / `3`).
3. **Synthetic Dev Vignettes Caveat**: All 84 vignettes (`DEV-*`) are synthetic, author-written development cases — not held-out and not clinical validation.

---

## 2. Task 1 — UMLS Result (`UMLS_API_KEY`: `NOT SET`)

- **Host Key Check**: `UMLS_API_KEY: NOT SET` (checked in this fresh session's process via `os.getenv("UMLS_API_KEY")` and `app.core.config.settings.UMLS_API_KEY`; no key value, prefix, length, or hash logged).
- **Verdict**: UMLS is **BLOCKED** on the key (`UMLS_API_KEY` is `NOT SET` in this session's process — the restart did not fix the pickup), so no extra measurement was run.
- **Most Recent v96 Telemetry (`app/data/benchmarks/agentic_v96_three_mode_run.json`, `d0e5a5b`)**:
  - `umls_version`: `"2024AB"`
  - `umls_lookups_attempted`: `1022`
  - `umls_lookups_resolved`: `0`
  - `umls_cache_hits`: `0`
  - `umls_api_calls`: `0`
  - `umls_equivalence_checks_evaluated`: `1022`
  - `umls_equivalence_confirmed_by_cui`: `0`
  - `umls_equivalence_resolved_by_judge`: `0`

---

## 3. Task 2 — v97 Report Correction (`docs/agentic_v97_delivery_report.md`)

Added the **v98 Correction Note (Final CI Status — Added in Place)** to `docs/agentic_v97_delivery_report.md` (verified via `git grep`, without modifying any v97 measurement/suite numbers or deleting existing disclosures), confirmed against the GitHub Actions check-runs API:
- `ae215b3` — workflow run `46326947700`, all 3 jobs `success` (`Docker Build & Health Verification` `141549108638`, `Unit, Integration & Fuzz Test Suite` `141547832467`, `Code Quality & Type Checking` `141547832220`).
- `4d9fbba` — workflow run `46326992541`, all 3 jobs `success` (`Docker Build & Health Verification` `141549526274`, `Code Quality & Type Checking` `141547975702`, `Unit, Integration & Fuzz Test Suite` `141547975430`).
- `01d439f` — workflow run `46327947038`, all 3 jobs `success` (`Docker Build & Health Verification` `141552106876`, `Unit, Integration & Fuzz Test Suite` `141550962359`, `Code Quality & Type Checking` `141550962072`).

---

## 4. Task 3 & Task 4 — Guard Tests, Suite, and CI

- **Task 3(a) Guard-Test Fix (`tests/test_v97_report_corrections.py`)**: Hardened `test_v97_report_cites_report_commit` to reject `"0" * 40` and assert `git cat-file -t <hash> == "commit"`; ran against `docs/agentic_v97_delivery_report.md` and passed (**`3 passed in 1.67s`**, `ruff check`: `All checks passed!`).
- **Task 3(b) v98 Guard Tests (`tests/test_v98_report_corrections.py`, 3 tests)**:
  - Pre-report run: **`3 failed in 2.27s`**.
  - Post-report run: recorded after finalization.
- **Task 4 Suite / BENCH / v1 / Ruff / Node / CI**: recorded after finalization and CI completion.
