# CarePolicyGuard v97 Delivery Report — UMLS Proof & v96 Report Correction

**Report Commit**: `ae215b37102dffc5dc040a56b17bf25e540993a5` (`ae215b3`, finalized in follow-up commit)
**Implementation Commit (Verified Head)**: `5057c5cca9a9652ede8acbc9f1665d16e14e66b9` (`5057c5c`)

---

## 1. What Did NOT Hold (Stated First)

1. **UMLS Proof Is `BLOCKED` on `UMLS_API_KEY` (`NOT SET`)**: On the Windows host at `5057c5c`, `UMLS_API_KEY` is **`NOT SET`** in the environment or `app.core.config.settings`. Per Task 1, no extra measurement was run, UMLS is marked **BLOCKED** on the key, and the proof can run in a later prompt once the user sets `UMLS_API_KEY` on the host (from UTS My Profile → API-KEY).
2. **Judge-Call / Latency Bounds (Carried from v95/v96, Unchanged)**: No new benchmark ran in v97 (`UMLS_API_KEY` not set). The prior v95 run missed `total_judge_calls <= 108` (`121` vs `<= 108`), and the v96/v96b runs missed `mean_case_wall_time_seconds <= 27.55 s` (`28.57 s` / `27.97 s`), `cases_exceeding_60s_wall <= 27` (`30` / `29`), and `total_budget_halts <= 1` (`3` / `3`).
3. **Synthetic Dev Vignettes Caveat**: All 84 vignettes (`DEV-*`) are synthetic, author-written development cases — not held-out and not clinical validation.

---

## 2. Task 1 — UMLS Proof (`UMLS_API_KEY`: `NOT SET`)

- **Host Key Check**: `UMLS_API_KEY: NOT SET` (checked via `os.getenv("UMLS_API_KEY")` and `app.core.config.settings.UMLS_API_KEY`; no key value, prefix, length, or hash logged).
- **Verdict**: UMLS is **BLOCKED** on the key (`UMLS_API_KEY` is `NOT SET` on the host), so no extra measurement was run.
- **Most Recent v96 Telemetry (`app/data/benchmarks/agentic_v96_three_mode_run.json`, `d0e5a5b`)**:
  - `umls_version`: `"2024AB"`
  - `umls_lookups_attempted`: `1022`
  - `umls_lookups_resolved`: `0`
  - `umls_cache_hits`: `0`
  - `umls_api_calls`: `0`
  - `umls_equivalence_checks_evaluated`: `1022`
  - `umls_equivalence_confirmed_by_cui`: `0`
  - `umls_equivalence_resolved_by_judge`: `0`
- **Action Required to Unblock**: User sets `UMLS_API_KEY` on the host (from UTS My Profile → API-KEY), then the UMLS proof measurement can run in a subsequent prompt.

---

## 3. Task 2 — v96 Report Correction (`docs/agentic_v96_delivery_report.md`)

Added the **v97 Correction Note (Added in Place)** to `docs/agentic_v96_delivery_report.md` (verified via `git grep`, without modifying any v96 table numbers or deleting existing disclosures):
- **Host Suite Result (`5057c5c`)**: `576` collected, **`575 passed, 1 failed`** — `tests/test_v84_concession_defense.py::test_v84_target_cases_rescue_kypho_and_cataract` hit the live Ollama 60 s budget (`Judge time budget exceeded (76460.9ms / 60000.0ms)` on `DEV-NCD-CATARACT-APP`, `CRIT-CAT-02`). Reviewer-ran: `573 passed, 1 skipped (Ollama), 2 failed` (the 2 ruff-not-on-PATH VM artifacts; the v84 test passed on the review VM, confirming timing rather than code). `tests/test_benchmark.py` `5/5`, `tests/test_v1_heldout_regressions.py` `9/9`.
- **CI Run IDs & Conclusions**: `60e3dd4` — workflow run `46317030683`, all 3 jobs `success` (Docker `141517376799`, Code Quality `141516161795`, Suite `141516161474`). `5057c5c` — workflow run `46317073111`, all 3 jobs `success` (Docker `141517660382`, Code Quality `141516298896`, Suite `141516298651`).
- **Settled Range**: The settled agentic number is timing-sensitive across **`56–58/84`**, with **`57/84`** as the central value (the v92 configuration: CATARACT deferred, KYPHO approved). Neither v96 run measured `57/84` (both measured `56/84`). `58/84` is dead — CATARACT and KYPHO both deferred 2 of 2.

---

## 4. Task 3 & Task 4 — Guard Tests, Suite, and CI

- **Guard Tests (`tests/test_v97_report_corrections.py`, 3 tests)**:
  - Pre-report run: **`3 failed in 1.74s`** (`test_v97_report_states_v96_correction`, `test_v97_report_cites_report_commit`, `test_v97_report_states_umls_verdict`).
  - Post-report run (`4d9fbba`): **`3 passed in 1.50s`**.
- **Full Pytest Suite (`4d9fbba`, `579 tests collected in 18.99s`)**: **`578 passed, 1 failed, 2 warnings in 443.61s (0:07:23)`** — single failure is `tests/test_v84_concession_defense.py::test_v84_target_cases_rescue_kypho_and_cataract` (`Judge time budget exceeded (60533.0ms / 60000.0ms)` on live Ollama for `DEV-LCD-KYPHO-APP`; no code changed).
- **BENCH/v1 (`tests/test_benchmark.py` 5/5 + `tests/test_v1_heldout_regressions.py` 9/9)**: **`14 passed, 1 warning in 22.56s`**.
- **Ruff (`tests/test_v97_report_corrections.py`)**: `All checks passed!` (`0` errors).
- **JS Syntax (`node --check app/static/js/app.js`)**: Exit code `0`.
- **CI (GitHub Actions check-runs API)**:
  - `ae215b3` (workflow run `46326947700`): `Code Quality & Type Checking` = `success` (`141547832220`), `Unit, Integration & Fuzz Test Suite` = `success` (`141547832467`), `Docker Build & Health Verification` = `in_progress` (`141549108638`).
  - `4d9fbba` (workflow run `46326992541`): `Code Quality & Type Checking` = `success` (`141547975702`), `Unit, Integration & Fuzz Test Suite` = `success` (`141547975430`), `Docker Build & Health Verification` = `in_progress` (`141549526274`).

> **v98 Correction Note (Final CI Status — Added in Place)**:
> - The CI subsection above recorded a mid-flight snapshot (`ae215b3` and `4d9fbba` Docker `in_progress`, and no entry for `01d439f`) because it was written before those CI runs completed. The final API-verified status (all three commits green, all 3 jobs `success` on each) supersedes that snapshot; nothing else in this report changes:
>   - `ae215b3` — workflow run `46326947700`, all 3 jobs `success` (`Docker Build & Health Verification` `141549108638`, `Unit, Integration & Fuzz Test Suite` `141547832467`, `Code Quality & Type Checking` `141547832220`).
>   - `4d9fbba` — workflow run `46326992541`, all 3 jobs `success` (`Docker Build & Health Verification` `141549526274`, `Code Quality & Type Checking` `141547975702`, `Unit, Integration & Fuzz Test Suite` `141547975430`).
>   - `01d439f` — workflow run `46327947038`, all 3 jobs `success` (`Docker Build & Health Verification` `141552106876`, `Unit, Integration & Fuzz Test Suite` `141550962359`, `Code Quality & Type Checking` `141550962072`).
