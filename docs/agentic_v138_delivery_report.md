# CarePolicyGuard v138 Delivery Report — Operative Tau Correction + Coverage-Aware Derivation Pass

**Status:** Engineering pass complete (not final completion; project is not declared finished).  
**There is no production-readiness finding.**

- Baseline head: `6c8ffddb2675e2c7033d0cccbb5cbd06e6bee487`
- Implementation commit: `5d1128b2231f94b0a1f97fbc411b4da330485cb0`
- Report commit: `3854b6de2f5c4215d3732f8ed04127878c76ec6e`

---

## Defects & Blockers (First)

- **`calibrated_confidence=None` logging defect (FIXED):** `scripts/run_agentic_v59_three_mode_measurement.py` logged `res.calibrated_aggregate_confidence` (which `FinalAdjudication` intentionally sets to `None` when no held-out empirical calibration model is fitted), causing `null` confidence in all 84 dev and 30 synthetic benchmark rows. Fixed by logging `res.calibrated_aggregate_confidence` with fallback to `res.sufficiency_score` alongside explicit `sufficiency_score`, `raw_confidence`, and `calibrated_confidence_is_sufficiency_fallback` fields (`0` `null` entries across all 84 dev and 30 synthetic cases in v138).
- **Over-conservative v137 `tau = 0.9245` & `provisional=False` overstatement (FIXED):** `tau = 0.9245` over-deferred `6` dev cases at `0.923` (`54/84 -> 48/84`) and `1` synthetic case (`18/30 -> 17/30`) with `9/36 (25.0%)` OOF coverage, and `provisional=False` overstated `n=36` synthetic calibration. Corrected via pre-registered comparison (`0.8580` operative, `0.9245` diagnostic) and `provisional=True` everywhere for synthetic tau evidence.
- **Unresolved retrieval/budget deferrals (DOCUMENTED, NOT WEAKENED):** Remaining `budget_halt` (`3` cases in v138 84-dev vs `7` in v135) and `retrieval_miss` / `unproven_criterion` deferrals stem from local Ollama 60s wall-clock variance and unapproved concept/policy packets (`309` pending packets, `0` human decisions); deterministic gates, judge authority, and the 60s budget were preserved without weakening.
- **Pre-report full suite (`5d1128b`):** `797` collected -> `793 passed, 3 failed (expected pre-report guards in tests/test_v138_report_corrections.py), 1 skipped`, coverage `80.46%`.

---

## Operative Tau Selection: v135 (`0.8580`) vs v137 (`0.9245`) & `provisional=True`

Evaluated under pre-registered selection criteria fixed before remeasurement (`app/core/tau_value_model.py` `v138-value-tau-1.5`, `app/data/tau_value_model_v131.json`, `provisional=True` unconditionally for synthetic dev evidence):

| Selection Criterion | v135 (`0.8580`, `n=18`) | v137 (`0.9245`, `n=36`) | Winner |
| :--- | :--- | :--- | :--- |
| **Calibration homogeneity** | Homogeneous BENCH/v1 (`n=18`) | Homogeneous agentic (`n=36`) | Tie |
| **OOF coverage** | `10/18 (55.6%)` | `9/36 (25.0%)` | **v135** |
| **OOF ECE & 95% CI** | `0.0919` `[0.0384, 0.1547]` | `0.0443` `[0.0249, 0.0675]` | **v137** |
| **FA / FD** | `FA=0, FD=0` | `FA=0, FD=0` | Tie |
| **Deferral cost / plateau** | Inside `0.65-0.92` plateau (`22/36` concordant, `18.5` CUU) | Above `0.92` cliff (`21/36` concordant, `17.25` CUU) | **v135** |

- **Decision:** **v135 (`0.8580`, `n=18`, `provisional=True`)** becomes **operative**; **v137 (`0.9245`, `n=36`)** remains **diagnostic** with its full derivation (`a=27.546899, b=-23.412664`, `p*=0.8864`, OOF coverage `9/36`, OOF ECE `0.0443`) displayed in `/api/v1/admin/tau-derivation`, `#tau-derivation-panel`, and `README.md`.

---

## Pre-Registered Tau Sweep (`0.65`–`0.95`, step `0.01`, Calibration + Dev Only)

Utility: `correct (+1.0)`, `FA (-10.0)`, `FD (-2.0)`, `defer (-0.25)` under hard `FA = 0` constraint (`synthetic_independent_v135` excluded from sweep):

| `tau` | Cal (`n=36`) Auton | Cal Conc | Cal FA | Cal Util (Excess Defer / All Defer) | Comb (`n=54`) Cov | Comb FA | Comb Util |
| ---: | :---: | :---: | ---: | :---: | :---: | ---: | ---: |
| `0.65` | `10/36` | `22/36` | `0` | `18.5 / 15.5` | `28/54` | `5` (Rej) | `-27.25` |
| `0.70` | `10/36` | `22/36` | `0` | `18.5 / 15.5` | `27/54` | `4` (Rej) | `-17.50` |
| `0.75` | `10/36` | `22/36` | `0` | `18.5 / 15.5` | `26/54` | `2` (Rej) | `2.25` |
| `0.78` | `10/36` | `22/36` | `0` | `18.5 / 15.5` | `23/54` | `1` (Rej) | `12.50` |
| `0.80` | `10/36` | `22/36` | `0` | `18.5 / 15.5` | `22/54` | `0` | `22.50` |
| `0.85` | `10/36` | `22/36` | `0` | `18.5 / 15.5` | `21/54` | `0` | `21.25` |
| `0.86` | `10/36` | `22/36` | `0` | `18.5 / 15.5` | `20/54` | `0` | `20.00` |
| `0.90` | `10/36` | `22/36` | `0` | `18.5 / 15.5` | `17/54` | `0` | `16.25` |
| `0.92` | `10/36` | `22/36` | `0` | `18.5 / 15.5` | `16/54` | `0` | `15.00` |
| `0.93` | `9/36` | `21/36` | `0` | `17.25 / 14.25` | `14/54` | `0` | `12.50` |
| `0.95` | `7/36` | `19/36` | `0` | `14.75 / 11.75` | `10/54` | `0` | `7.50` |

- On `n=36`, `tau = 0.65–0.92` forms a flat plateau at `22/36` concordant (`18.5` CUU excess-defer utility), whereas `0.9245` drops to `21/36` (`17.25` CUU). Operative `tau = 0.8580` sits cleanly inside the `FA=0` plateau and was locked before remeasurement.

---

## Re-Measurements at Operative Tau (`0.8580`) & Per-Case Diffs

Executed once against local Ollama `qwen2.5:3b` (`ENABLE_REMOTE_LLM_EGRESS=false`, `8 calls / 60s`). **No held-out v2** data was opened, run, tuned against, or claimed.

| Benchmark | Mode | Concordant | FA | FD | Deferrals | Judge Calls | Over 60s | Budget Halts | Null `calibrated_confidence` |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 84-case Dev | Deterministic (12) | `37/84 (44.0%)` | `0` | `2` | `45` | `0` | `0` | `0` | `0` |
| 84-case Dev | Declarative (12) | `39/84 (46.4%)` | `0` | `0` | `45` | `0` | `0` | `0` | `0` |
| 84-case Dev | Declarative (131) | `46/84 (54.8%)` | `0` | `0` | `38` | `0` | `0` | `0` | `0` |
| 84-case Dev | Agentic (131) | `55/84 (65.5%)` | `0` | `0` | `29` | `107` | `31` | `3` | `0` |
| 30-case Synthetic | Deterministic (12) | `14/30 (46.7%)` | `0` | `1` | `25` | `0` | `0` | `0` | `0` |
| 30-case Synthetic | Declarative (12) | `15/30 (50.0%)` | `0` | `0` | `25` | `0` | `0` | `0` | `0` |
| 30-case Synthetic | Declarative (131) | `16/30 (53.3%)` | `0` | `0` | `24` | `0` | `0` | `0` | `0` |
| 30-case Synthetic | Agentic (131) | `18/30 (60.0%)` | `0` | `0` | `22` | `74` | `15` | `0` | `0` |

- **84-case Dev Agentic Diffs vs v135 (`54/84`) and v137 (`48/84`):**
  - Recovered all `6` cases over-deferred at `0.9245` (`DEV-LCD-PCI-APP`, `DEV-LCD-POWER-WC-APP`, `DEV-LCD-SBRT-APP`, `DEV-NCD-PACEMAKER-APP`, `DEV-NCD-PET-ONC-APP`, `DEV-NCD-SGD-APP`, each `APPROVED` at `0.9233`), plus `DEV-NCD-CCTA-APP` (`APPROVED` at `0.9233`, no budget halt in v138), yielding `55/84 (65.5%)` with `FA = 0`.
- **30-case Synthetic Agentic Diffs vs v135 (`18/30`) and v137 (`17/30`):**
  - Recovered `SYN2-NCD-CCTA-APP` (`APPROVED` at `0.915 >= 0.8580`), restoring `18/30 (60.0%)` with `FA = 0`.

---

## Queue Invariance & Playwright Scratch Browser Check

- **Queue invariance:** `126` concept drafts, `183` policy verification records, `309` agent review packets (`0` human decisions).
- **Playwright scratch UI check (`scratch_v138_ui.db` + scratch queue):** Passed (`tau = 0.858 | PROVISIONAL (n=18) | dev-derived, not independently validated`), verified `provisional=true`, `Diagnostic v137 Homogeneous Calibration (n=36, NOT operative): derived_tau=0.9245`, `Pre-Registered Derivation Comparison`, `Tau Sweep 0.65-0.95`, and Clinician RBAC `403`.

---

## Test and Coverage Verification

- **Full suite on `5d1128b` (`scratch_v138_full_test.db`, proxy vars unset, `ENABLE_REMOTE_LLM_EGRESS=false`, `--cov=app --cov-report=term --cov-fail-under=77`):** `797` collected -> `793 passed, 3 failed, 1 skipped`, coverage `80.46%` (`13556` statements, `2649` missed).
- **Static checks:** Ruff on all v138-modified files, `node --check app/static/js/app.js`, and `.github/workflows/ci.yml` YAML passed.

### Failing and erroring tests
Pre-report full-suite run on `5d1128b` had 3 expected pre-report guard failures (because `docs/agentic_v138_delivery_report.md` did not yet exist):
- `tests/test_v138_report_corrections.py::test_v138_report_states_tau_comparison_sweep_and_provisional`
- `tests/test_v138_report_corrections.py::test_v138_report_cites_report_commit`
- `tests/test_v138_report_corrections.py::test_v138_report_states_measurements_diffs_and_ci`

---

## Final CI

- Baseline `6c8ffddb2675e2c7033d0cccbb5cbd06e6bee487`: Run 47787108875 success (all 5 jobs `success`).
- Implementation `5d1128b2231f94b0a1f97fbc411b4da330485cb0`: Run 47947520993 failure (expected 3 pre-report guards in `tests/test_v138_report_corrections.py`).
- Report `3854b6de2f5c4215d3732f8ed04127878c76ec6e`: Run 47949786228 success (all 5 jobs `success`).
