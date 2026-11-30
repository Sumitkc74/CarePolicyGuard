# CarePolicyGuard v98 Delivery Report — UMLS Proof, v97 CI Correction & Guard-Test Fix

**Report Commit**: `f605396e46f4132c520bc9646216b4d702b8b3b7` (`f605396`, finalized in `24778eb` and updated with UMLS proof & Task 4 results)
**Implementation Commit (Measured Head)**: `24778eb45d66b4e6c01f76f7548289b755cc2a3a` (`24778eb`; adjudication code identical to `01d439f` / `d0e5a5b`)
**UMLS Benchmark Run JSON**: `app/data/benchmarks/agentic_v98_umls_three_mode_run.json`

---

## 1. What Did NOT Hold (Stated First)

1. **Latency / Wall-Time / Budget-Halt Bounds Missed in v98 UMLS Run**: While `total_judge_calls` met `<= 108` (`108`), the v98 UMLS run missed three v91 reference bounds: `mean_case_wall_time_seconds = 28.84 s` (`<= 27.55 s` **MISSED**), `cases_exceeding_60s_wall = 29` (`<= 27` **MISSED**), and `total_budget_halts = 3` (`<= 1` **MISSED**).
2. **One Live-Ollama Timing Failure in Full Pytest Suite (`581 passed, 1 failed`)**: At `24778eb`, `tests/test_v84_concession_defense.py::test_v84_target_cases_rescue_kypho_and_cataract` failed because live Ollama hit the 60 s budget (`Judge time budget exceeded (63755.9ms / 60000.0ms)` on `DEV-LCD-KYPHO-APP`). No adjudication code was changed.
3. **Report Commit `f605396` Failed CI (As Designed)**: `f605396` failed `Unit, Integration & Fuzz Test Suite` because it carried a pre-finalization placeholder prior to finalization in `24778eb` (where all 3 CI jobs completed `success`).
4. **Synthetic Dev Vignettes Caveat**: All 84 vignettes (`DEV-*`) are synthetic, author-written development cases — not held-out and not clinical validation. The settled `57/84` (`56–58/84`) range comes from v96, not this UMLS run.

---

## 2. Task 1 — UMLS Proof (`UMLS_API_KEY`: `SET`)

- **Host Key Check**: `UMLS_API_KEY: SET` (via `.env` / `app.core.config.settings.UMLS_API_KEY`; no key value, prefix, length, or hash logged or committed).
- **Verdict**: **UMLS is PROVEN** — the integration works end to end (`870` live API calls, `2187` lookups resolved) and live CUI-confirmed synonymy exists (`umls_equivalence_confirmed_by_cui = 1`).
- **UMLS Telemetry (`app/data/benchmarks/agentic_v98_umls_three_mode_run.json`, `git_head = 24778eb`)**:
  - `umls_version`: `"2024AB"`
  - `umls_lookups_attempted`: `7634`
  - `umls_lookups_resolved`: `2187`
  - `umls_cache_hits`: `6595`
  - `umls_api_calls`: `870`
  - `umls_equivalence_checks_evaluated`: `5879`
  - `umls_equivalence_confirmed_by_cui`: `1`
  - `umls_equivalence_resolved_by_judge`: `1`
- **Four Modes (`baselines_reused = False`)**:
  - `deterministic_run`: `37/84 (44.0%)`, FA=0, FD=2, Def=45, Syn=0 (0 diffs vs v96)
  - `declarative_run`: `39/84 (46.4%)`, FA=0, FD=0, Def=45, Syn=0 (0 diffs vs v96)
  - `declarative_131_run`: `48/84 (57.1%)`, FA=0, FD=0, Def=36, Syn=10 (0 diffs vs v96)
  - `agentic_run`: `55/84 (65.5%)`, FA=0, FD=0, Def=29, Syn=16
- **Per-Case Diff vs v96 (`agentic_v96_three_mode_run.json`, 1 diff)**:
  - `DEV-OPD-BLEPH-NEG`: `DENIED` (v96, `wall=50.75s`, `jc=2`) → **`DEFERRED_TO_HUMAN`** (v98, `wall=48.54s`, `jc=3`). Transcript confirms `CRIT-BLEPH-01` advocate span `'Visual field testing demonstrates zero superior field restriction (loss < 5%).'` received `verdict=EQUIVALENT` with `Authoritative semantic equivalence confirmed via UMLS CUI (C0042826) for 'Visual field'`.
- **Efficiency vs v91 Bounds (Agentic)**: `total_judge_calls = 108` (`<= 108` **MET**), `mean_case_wall_time_seconds = 28.84 s` (`<= 27.55 s` **MISSED**), `cases_exceeding_60s_wall = 29` (`<= 27` **MISSED**), `total_budget_halts = 3` (`<= 1` **MISSED**), `mean_judge_latency_ms = 16637.67 ms`, `max_case_wall_time_seconds = 75.98 s`.

---

## 3. Task 2 — v97 Report Correction (`docs/agentic_v97_delivery_report.md`)

Added the **v98 Correction Note (Final CI Status — Added in Place)** to `docs/agentic_v97_delivery_report.md` (verified via `git grep`, without modifying any v97 measurement/suite numbers or deleting existing disclosures), confirmed against the GitHub Actions check-runs API:
- `ae215b3` — workflow run `46326947700`, all 3 jobs `success` (`Docker Build & Health Verification` `141549108638`, `Unit, Integration & Fuzz Test Suite` `141547832467`, `Code Quality & Type Checking` `141547832220`).
- `4d9fbba` — workflow run `46326992541`, all 3 jobs `success` (`Docker Build & Health Verification` `141549526274`, `Code Quality & Type Checking` `141547975702`, `Unit, Integration & Fuzz Test Suite` `141547975430`).
- `01d439f` — workflow run `46327947038`, all 3 jobs `success` (`Docker Build & Health Verification` `141552106876`, `Unit, Integration & Fuzz Test Suite` `141550962359`, `Code Quality & Type Checking` `141550962072`).

---

## 4. Task 3 & Task 4 — Guard Tests, Suite, and FINAL CI

- **Task 3(a) Guard-Test Fix (`tests/test_v97_report_corrections.py`)**: Hardened `test_v97_report_cites_report_commit` to reject `"0" * 40` and assert `git cat-file -t <hash> == "commit"`; passed against `docs/agentic_v97_delivery_report.md` (**`3 passed in 1.67s`**, `ruff check`: `All checks passed!`).
- **Task 3(b) v98 Guard Tests (`tests/test_v98_report_corrections.py`, 3 tests)**:
  - Pre-report run: **`3 failed in 2.27s`**.
  - Post-report run (`24778eb`): **`3 passed in 1.54s`**.
- **Full Pytest Suite (`24778eb`, `582 tests collected in 19.95s`)**: **`581 passed, 1 failed, 2 warnings in 454.22s (0:07:34)`** (`test_v84_target_cases_rescue_kypho_and_cataract` timed out at `63755.9ms / 60000.0ms` on live Ollama for `DEV-LCD-KYPHO-APP`).
- **BENCH/v1 (`tests/test_benchmark.py` 5/5 + `tests/test_v1_heldout_regressions.py` 9/9)**: **`14 passed, 1 warning in 28.71s`**.
- **Ruff (`tests/test_v97_report_corrections.py`, `tests/test_v98_report_corrections.py`)**: `All checks passed!` (`0` errors).
- **JS Syntax (`node --check app/static/js/app.js`)**: Exit code `0`.
- **FINAL CI (GitHub Actions check-runs API)**:
  - `f605396` (workflow run `46330772477`): `Code Quality & Type Checking` = `success` (`141559817592`), `Unit, Integration & Fuzz Test Suite` = `failure` (`141559817260`, pre-finalization placeholder guard), `Docker Build & Health Verification` = `skipped` (`141561226517`).
  - `24778eb` (workflow run `46330823507`): `Code Quality & Type Checking` = `success` (`141559973993`), `Unit, Integration & Fuzz Test Suite` = `success` (`141559973790`), `Docker Build & Health Verification` = `success` (`141561445941`).

> **v99 Correction Note (Final CI Status & Measurement-Order Facts — Added in Place)**:
> - **Final CI Status for Last Two v98 Commits (API-verified)**:
>   - `ea59e02` — workflow run `46339978829`: `Code Quality & Type Checking` = `success` (`141589087203`), `Unit, Integration & Fuzz Test Suite` = `failure` (`141589086907`, guard test catching the literal pending-commit placeholder string in prose), `Docker Build & Health Verification` = `skipped` (`141590614095`).
>   - `eff1257` — workflow run `46340173428`: all 3 jobs `success` (`Code Quality & Type Checking` `141589716469`, `Unit, Integration & Fuzz Test Suite` `141589716273`, `Docker Build & Health Verification` `141591413610`). The final head is green.
> - **Measurement-Order Facts & Mitigation**: The Task 1 UMLS measurement ran at `24778eb` (`git_head = 24778eb`, run timestamp `2026-11-30T02:15:51.600369+00:00`), NOT at the starting implementation head `01d439fa0af9180d46f0114a23ca9d949b5d5f06` (`01d439f`), because the report (`f605396`) and finalization (`24778eb`) commits were made before the UMLS key was added and the measurement ran afterward. The numbers stand because the adjudication code at `24778eb` is byte-identical to `01d439f` (`git diff 01d439f..24778eb -- app/ scripts/` is empty) and no code changed after the measurement.
