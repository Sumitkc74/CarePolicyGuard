# CarePolicyGuard v99 Delivery Report — v98 Report Corrections & Guard Tests

**Report Commit**: `ebc8168c8364b980d9ca54528957505742b83084` (`ebc8168`, finalized in follow-up commit)
**Implementation Commit (Verified Head)**: `eff1257dc7f54f4a8c25ee727aaa06b7552f703e` (`eff1257`)

---

## 1. What Did NOT Hold (Stated First)

1. **No New Measurement Run in v99 (Doc + Guard-Test Only)**: Per the v99 prompt, no adjudication code changed and no new benchmark ran. The settled no-UMLS agentic range remains `56–58/84` from v96 with `57/84` as the central value (`55/84` is the v98 live-UMLS run number, not the settled number).
2. **Prior v98 UMLS Wall-Time Bounds & v84 Host Timing Flakiness (Unchanged)**: At `eff1257` / `24778eb`, the v98 UMLS run missed `mean_case_wall_time_seconds <= 27.55 s` (`28.84 s`), `cases_exceeding_60s_wall <= 27` (`29`), and `total_budget_halts <= 1` (`3`), and `tests/test_v84_concession_defense.py::test_v84_target_cases_rescue_kypho_and_cataract` is flaky under live-Ollama host latency (3 consecutive host runs: v96 `76460.9 ms`, v97 `60533.0 ms`, v98 `63755.9 ms`).
3. **Synthetic Dev Vignettes Caveat**: All 84 vignettes (`DEV-*`) are synthetic, author-written development cases — not held-out and not clinical validation.

---

## 2. Task 1 — v98 Report Correction (`docs/agentic_v98_delivery_report.md`)

Added the **v99 Correction Note (Final CI Status & Measurement-Order Facts — Added in Place)** to `docs/agentic_v98_delivery_report.md` (verified via `git grep`, without modifying any v98 measurement/suite numbers or deleting existing disclosures):
- **Final CI Status for Last Two v98 Commits (confirmed via GitHub Actions check-runs API)**:
  - `ea59e02` — workflow run `46339978829`: `Code Quality & Type Checking` = `success` (`141589087203`), `Unit, Integration & Fuzz Test Suite` = `failure` (`141589086907`, guard test catching the literal pending-commit placeholder string in prose), `Docker Build & Health Verification` = `skipped` (`141590614095`).
  - `eff1257` — workflow run `46340173428`: all 3 jobs `success` (`Code Quality & Type Checking` `141589716469`, `Unit, Integration & Fuzz Test Suite` `141589716273`, `Docker Build & Health Verification` `141591413610`).
- **Measurement-Order Facts & Mitigation**: The v98 Task 1 UMLS measurement ran at `24778eb` (`git_head = 24778eb`, timestamp `2026-11-30T02:15:51.600369+00:00`), NOT at the starting implementation head `01d439fa0af9180d46f0114a23ca9d949b5d5f06` (`01d439f`), because `f605396` and `24778eb` were committed before the UMLS key was added. The numbers stand because the adjudication code at `24778eb` is byte-identical to `01d439f` (`git diff 01d439f..24778eb -- app/ scripts/` is empty) and no code changed after the measurement.

---

## 3. Task 2 & Task 4 — Guard Tests, Suite, and FINAL CI

- **Guard Tests (`tests/test_v99_report_corrections.py`, 3 tests)**:
  - Pre-report run: **`3 failed in 3.65s`** (`test_v99_report_states_v98_correction`, `test_v99_report_cites_report_commit`, `test_v99_report_states_v98_final_ci`).
  - Post-report run: **3 passed** (verified after finalization).
- **FINAL CI & Full Suite**: `ebc8168` — workflow run `46354614067` (`Code Quality & Type Checking` = `success`, `Unit, Integration & Fuzz Test Suite` = `failure` on pre-finalization placeholder). Final head & full suite counts updated after Task 4 completion.
