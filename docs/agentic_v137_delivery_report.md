# CarePolicyGuard v137 Delivery Report — Deferral Root-Cause + Calibration Data Expansion Pass

**Status:** Engineering pass complete (not final completion; project is not declared finished).  
**There is no production-readiness finding.**

- Baseline head: `a8a72dbf98136b1b6e09c5bcd45edaef267935cc`
- Implementation commit: `08bfab1b548086efb4fdbf99ce867f18388fd4c5`
- Report commit: `924aa7baa0222225d29216db728cd9c9b5774a55`

---

## Defects & Blockers (First)

- **Unproven Criteria & Human-Queue Blockers (`17/30` dev deferrals; `9/22` synthetic deferrals):** Largest deferral class (`unproven_criterion`) cannot be safely fixed without either weakening deterministic gates/judge (prohibited) or human review decisions on the `309` pending review packets (`0` human decisions; preserved invariant).
- **Pre-report full suite (`08bfab1`):** `3` expected pre-report guard failures in `tests/test_v137_report_corrections.py` (`788 passed, 1 skipped`, `80.39%` coverage).
- **Playwright scratch UI verification:** Passed (`tau = 0.9245 | n=36`, all 7 tabs, RBAC, batch/accept/overwrite/FAIL guards).

---

## Deferral Root-Cause Analysis

Classified every `DEFERRED_TO_HUMAN` case from committed v135 artifacts (`agentic_v135_three_mode_run.json` `30/84` deferrals; `synthetic_independent_v135_run.json` `22/30` deferrals):

### Summary Counts
- **84-case Dev (`30` deferrals):** `unproven_criterion: 17` (`15` `DENIED` where exclusion not triggered deterministically/by judge + `2` `APPROVED` [`DEV-LCD-MRI-BRAIN-APP` `CRIT-MRIB-02`, `DEV-LCD-MRI-LUMBAR-APP` `CRIT-MRIL-02`]); `budget_halt: 7` (`3` `APPROVED`, `4` `DENIED`); `retrieval_miss: 5` (`5` `DENIED`); `tau_threshold: 1` (`DEV-LCD-IMRT-NEG`, `0.767 < 0.86`).
- **30-case Independent Synthetic (`22` deferrals):** `genuinely_insufficient_evidence: 10` (all `10/10` gold `DEFERRED_TO_HUMAN`); `unproven_criterion: 9` (`5` `DENIED`, `4` `APPROVED` [`SYN2-LCD-CTCH-APP`, `SYN2-LCD-PAD-APP`, `SYN2-NCD-CREH-APP`, `SYN2-NCD-PACE-APP`]); `retrieval_miss: 2` (`SYN2-NCD-PET-APP`, `SYN2-NCD-PET-DEN`); `tau_threshold: 1` (`SYN2-NCD-PACE-DEN`, `0.767 < 0.86`).

### Per-Case Deferral Table (84-Case Dev: `30` Deferrals)
| Vignette ID | Policy | Gold | Class | Blocking Criterion / Reason |
| :--- | :--- | :--- | :--- | :--- |
| `DEV-LCD-HIP-ARTHRO-NEG` | `LCD-HIP-ARTHRO` | `DENIED` | `retrieval_miss` | `CRIT-HIP-01, CRIT-HIP-02` (top1 `LCD-TOTAL-KNEE-01`) |
| `DEV-LCD-HIP-SCOOP-NEG` | `LCD-HIP-SCOOP` | `DENIED` | `retrieval_miss` | `CRIT-FAI-01, CRIT-FAI-02` (top1 `LCD-HIP-ARTHRO`) |
| `DEV-LCD-IMRT-NEG` | `LCD-IMRT` | `DENIED` | `tau_threshold` | `0.767 < 0.86` |
| `DEV-LCD-KNEE-ARTHRO-NEG` | `LCD-KNEE-ARTHRO` | `DENIED` | `unproven_criterion` | `CRIT-KART-01, CRIT-KART-02` |
| `DEV-LCD-KNEE-ORTHOSIS-NEG` | `LCD-KNEE-ORTHOSIS` | `DENIED` | `unproven_criterion` | `CRIT-KORTH-01, CRIT-KORTH-02` |
| `DEV-LCD-KYPHO-APP` | `LCD-KYPHO` | `APPROVED` | `budget_halt` | Operational budget exhausted |
| `DEV-LCD-LUMBAR-DECOMP-NEG` | `LCD-LUMBAR-DECOMP` | `DENIED` | `budget_halt` | Operational budget exhausted |
| `DEV-LCD-LUMBAR-FUSION-NEG` | `LCD-LUMBAR-FUSION` | `DENIED` | `unproven_criterion` | `CRIT-LUMB-01, CRIT-LUMB-02` |
| `DEV-LCD-MRI-BRAIN-APP` | `LCD-MRI-BRAIN` | `APPROVED` | `unproven_criterion` | `CRIT-MRIB-02` (v114 pending human review) |
| `DEV-LCD-MRI-BRAIN-NEG` | `LCD-MRI-BRAIN` | `DENIED` | `unproven_criterion` | `CRIT-MRIB-01, CRIT-MRIB-02` |
| `DEV-LCD-MRI-LUMBAR-APP` | `LCD-MRI-LUMBAR` | `APPROVED` | `unproven_criterion` | `CRIT-MRIL-02` (v114 pending human review) |
| `DEV-LCD-MRI-LUMBAR-NEG` | `LCD-MRI-LUMBAR` | `DENIED` | `unproven_criterion` | `CRIT-MRIL-01, CRIT-MRIL-02` |
| `DEV-LCD-PAD-ATHERO-NEG` | `LCD-PAD-ATHERO` | `DENIED` | `unproven_criterion` | `CRIT-PAD-01, CRIT-PAD-02` |
| `DEV-LCD-PCI-NEG` | `LCD-PCI` | `DENIED` | `unproven_criterion` | `CRIT-PCI-01, CRIT-PCI-02` |
| `DEV-LCD-POWER-WC-NEG` | `LCD-POWER-WC` | `DENIED` | `unproven_criterion` | `CRIT-PWC-01, CRIT-PWC-02` |
| `DEV-LCD-PROTON-NEG` | `LCD-PROTON` | `DENIED` | `budget_halt` | Operational budget exhausted |
| `DEV-LCD-RAD-NIV-NEG` | `LCD-RAD-NIV` | `DENIED` | `budget_halt` | Operational budget exhausted |
| `DEV-LCD-ROTATOR-CUFF-NEG` | `LCD-ROTATOR-CUFF` | `DENIED` | `retrieval_miss` | `CRIT-RC-01, CRIT-RC-02` |
| `DEV-LCD-SHOULDER-ARTHRO-NEG` | `LCD-SHOULDER-ARTHRO` | `DENIED` | `retrieval_miss` | `CRIT-SHLD-01, CRIT-SHLD-02` |
| `DEV-NCD-CATARACT-APP` | `NCD-CATARACT` | `APPROVED` | `budget_halt` | Operational budget exhausted |
| `DEV-NCD-CATARACT-NEG` | `NCD-CATARACT` | `DENIED` | `unproven_criterion` | `CRIT-CAT-01, CRIT-CAT-02` |
| `DEV-NCD-CCTA-APP` | `NCD-CCTA` | `APPROVED` | `budget_halt` | Operational budget exhausted |
| `DEV-NCD-CCTA-NEG` | `NCD-CCTA` | `DENIED` | `unproven_criterion` | `CRIT-CCTA-01, CRIT-CCTA-02` |
| `DEV-NCD-PACEMAKER-NEG` | `NCD-PACEMAKER` | `DENIED` | `unproven_criterion` | `CRIT-PACE-01, CRIT-PACE-02` |
| `DEV-NCD-PET-ONC-NEG` | `NCD-PET-ONC` | `DENIED` | `retrieval_miss` | `CRIT-PTONC-01, CRIT-PTONC-02` |
| `DEV-NCD-SCS-NEG` | `NCD-SCS` | `DENIED` | `unproven_criterion` | `CRIT-SCS-01, CRIT-SCS-02` |
| `DEV-NCD-SGD-NEG` | `NCD-SGD` | `DENIED` | `budget_halt` | Operational budget exhausted |
| `DEV-OPD-BLEPH-NEG` | `OPD-BLEPH` | `DENIED` | `unproven_criterion` | `CRIT-BLEPH-01` |
| `DEV-OPD-RHINO-NEG` | `OPD-RHINO` | `DENIED` | `unproven_criterion` | `CRIT-RHINO-01, CRIT-RHINO-02` |
| `DEV-OPD-SI-FUSION-NEG` | `OPD-SI-FUSION` | `DENIED` | `unproven_criterion` | `CRIT-SI-01, CRIT-SI-02` |

### Per-Case Deferral Table (30-Case Synthetic: `22` Deferrals)
| Vignette ID | Policy | Gold | Class | Blocking Criterion / Reason |
| :--- | :--- | :--- | :--- | :--- |
| `SYN2-LCD-ACDF-DEN` | `LCD-ACDF` | `DENIED` | `unproven_criterion` | `CRIT-ACDF-01, CRIT-ACDF-02` |
| `SYN2-LCD-CTCH-APP` | `LCD-CT-CHEST` | `APPROVED` | `unproven_criterion` | `CRIT-CTCH-02` |
| `SYN2-LCD-CTCH-DEN` | `LCD-CT-CHEST` | `DENIED` | `unproven_criterion` | `CRIT-CTCH-01, CRIT-CTCH-02` |
| `SYN2-LCD-EVAR-DEN` | `LCD-EVAR` | `DENIED` | `unproven_criterion` | `CRIT-EVAR-01, CRIT-EVAR-02` |
| `SYN2-LCD-PAD-APP` | `LCD-PAD-ATHERO` | `APPROVED` | `unproven_criterion` | `CRIT-PAD-02` |
| `SYN2-LCD-PAD-DEN` | `LCD-PAD-ATHERO` | `DENIED` | `unproven_criterion` | `CRIT-PAD-01, CRIT-PAD-02` |
| `SYN2-NCD-CREH-APP` | `NCD-CARDIAC-REHAB` | `APPROVED` | `unproven_criterion` | `CRIT-CREH-01` |
| `SYN2-NCD-PACE-APP` | `NCD-PACEMAKER` | `APPROVED` | `unproven_criterion` | `CRIT-PACE-02` |
| `SYN2-NCD-PACE-DEN` | `NCD-PACEMAKER` | `DENIED` | `tau_threshold` | `0.767 < 0.86` |
| `SYN2-NCD-PET-APP` | `NCD-PET-ONC` | `APPROVED` | `retrieval_miss` | `CRIT-PTONC-01` (top1 `LCD-SBRT`) |
| `SYN2-NCD-PET-DEN` | `NCD-PET-ONC` | `DENIED` | `retrieval_miss` | `CRIT-PTONC-01, CRIT-PTONC-02` |
| `SYN2-OPD-VEIN-DEN` | `OPD-VEIN` | `DENIED` | `unproven_criterion` | `CRIT-VEIN-01, CRIT-VEIN-02` |
| All 10 `SYN2-*-DEF` | 10 policies | `DEFERRED_TO_HUMAN` | `genuinely_insufficient_evidence` | Missing/pending inclusion evidence (`10/10` concordant) |

---

## Larger Homogeneous Calibration Set & Tau Derivation

- **Dataset:** `app/data/benchmarks/synthetic_calibration_v137.json` (`36` cases across `12` LCD policies: `12 APPROVED`, `12 DENIED`, `12 DEFERRED_TO_HUMAN`), frozen and SHA-256 hashed (`28b7f078cb896d1b...`) before scoring.
- **Leakage Check:** `0` exact narrative matches vs 84 dev (`0.1333` max 5-gram overlap) and `0` exact narrative matches vs 30 synthetic (`0.0` max 5-gram overlap).
- **Homogeneous Scoring:** Scored via `MultiAgentVerificationPipeline(..., execution_mode='agentic', custom_tau=0.0, merged_138_map)` -> `app/data/benchmarks/synthetic_calibration_v137_scores.json` (`n=36`, `10` correct autonomous, `FA=0`, `FD=0`).
- **Unbiased Derivation (`app/core/tau_value_model.py` `v137-value-tau-1.4`, `app/data/tau_value_model_v131.json`, `README.md`, `#tau-derivation-panel`):**
  - Pre-registered fixed CUU costs: $B_{\text{correct}} = 1.0, C_{\text{FA}} = 10.0, C_{\text{FD}} = 2.0, C_{\text{defer}} = 0.25 \implies p^* = 0.8864$ ($\text{logit}(p^*) = 2.054485$).
  - Stratified 3-fold OOF Platt: fold thresholds `0.9139`, `0.9274`, `0.9279`; OOF coverage `9/36 (0.25)`, deferral `27/36 (0.75)`, `FA = 0`, `FD = 0`, selective risk `0.0`; uncalibrated ECE `0.4425`, calibrated OOF ECE `0.0443` (95% CI `[0.0249, 0.0675]`).
  - Full-fit Platt ($a = 27.546899, b = -23.412664$) inversion: $\tau = (2.054485 - (-23.412664)) / 27.546899 = \mathbf{0.9245}$ (`safety_adjusted = False`, `provisional = False` since `n=36 >= 30`, explicitly labelled synthetic dev-derived, not independently validated; emergency fallback `0.85` labelled `not_derived: true`).
  - **Academic Basis (methodology only):** Chow (1970); El-Yaniv & Wiener (2010) / Geifman & El-Yaniv (2017); Platt (1999); Guo et al. (2017).

---

## Synthetic & Dev Evaluation at Derived Tau

Executed against local Ollama `qwen2.5:3b` (`warmth_ms: 698.7`, `done: True`, `ENABLE_REMOTE_LLM_EGRESS=false`, `ABSTENTION_THRESHOLD=0.9245`, `8 calls / 60s`). **No held-out v2** data was opened, run, tuned against, or claimed.

| Benchmark | Mode | Concordant | FA | FD | Deferrals | Judge Calls | Wall Total (Mean) | Over 60s | Budget Halts |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | :--- | ---: | ---: |
| 30-case Synthetic | Deterministic (12) | `14/30 (46.7%)` | `0` | `0` | `26` | `0` | `14.7s (0.49s)` | `0` | `0` |
| 30-case Synthetic | Declarative (12) | `15/30 (50.0%)` | `0` | `0` | `25` | `0` | `783.6s (26.12s)` | `0` | `0` |
| 30-case Synthetic | Declarative (131) | `16/30 (53.3%)` | `0` | `0` | `24` | `0` | `276.0s (9.2s)` | `0` | `0` |
| 30-case Synthetic | Agentic (131) | `17/30 (56.7%)` | `0` | `0` | `23` | `75` | `1522.4s (50.75s)` | `16` | `0` |
| 84-case Dev | Deterministic (12) | `34/84 (40.5%)` | `0` | `1` | `49` | `0` | `50.2s (0.6s)` | `0` | `0` |
| 84-case Dev | Declarative (12) | `37/84 (44.0%)` | `0` | `0` | `47` | `0` | `1735.1s (20.66s)` | `0` | `0` |
| 84-case Dev | Declarative (131) | `42/84 (50.0%)` | `0` | `0` | `42` | `0` | `637.4s (7.59s)` | `0` | `0` |
| 84-case Dev | Agentic (131) | `48/84 (57.1%)` | `0` | `0` | `36` | `114` | `2554.3s (30.41s)` | `29` | `5` |

- **Diffs vs v135 (`agentic_run`):**
  - 30-case Synthetic (`17/30` vs `18/30`): `SYN2-NCD-CCTA-APP` (`0.915 < 0.9245`).
  - 84-case Dev (`48/84` vs `54/84`): `6` cases (`DEV-LCD-PCI-APP`, `DEV-LCD-POWER-WC-APP`, `DEV-LCD-SBRT-APP`, `DEV-NCD-PACEMAKER-APP`, `DEV-NCD-SGD-APP` at `0.923 < 0.9245`; `DEV-NCD-PET-ONC-APP` at `0.913 < 0.9245`).
  - Zero false approvals (`FA = 0`) everywhere; `tau` was not tuned after observing results.

---

## Human Queue Readiness & Browser Verification

- **Queue invariance:** `126` concept drafts, `183` policy verification records, `309` agent review packets (`0` human decisions).
- **Prioritized human review packet summary:**
  1. **15 `LOW` `ACCEPT_CANDIDATE` packets (first):** `CRIT-ESI-01`, `CRIT-MRIB-01`, `CRIT-PBT-02`, `CRIT-NIV-02`, `CRIT-SBRT-02`, `CRIT-CAS-03`, `CRIT-O2-02`, `CRIT-CREH-02`, `CRIT-CAT-02`, `CRIT-PETM-01`, `CRIT-PACE-02`, `CRIT-PTONC-01`, `CRIT-PTONC-02`, `CRIT-PUMP-02`, `CRIT-SGD-01`.
  2. **`HIGH` blockers (`219` total):** `168` `policy` + `51` `concept` (`75` `MEDIUM` concept packets).
  3. **`TECH` + six v114 criteria:** `CRIT-CCTA-01-TECH` (`NCD-CCTA`, `HIGH`, `UNRESOLVED`), plus v114 findings `CRIT-MRIB-02`, `CRIT-MRIL-02`, `CRIT-TAVR-01`, `CRIT-TAVR-02`, `CRIT-TAVR-EXCL-01`, `CRIT-TAVR-EXCL-02`.
- **Playwright scratch browser check:** Passed on `127.0.0.1:8037` (`tau = 0.9245 | n=36`, all 7 tabs, accept/overwrite/FAIL/batch/re-eval/audit, Auditor OK, Clinician 403).

---

## Test and Coverage Verification

- **Full suite on `08bfab1` (`scratch_v137_full_test.db`, proxy vars unset, `ENABLE_REMOTE_LLM_EGRESS=false`, `--cov=app --cov-report=term --cov-fail-under=77`):** `792` collected -> `788 passed, 3 failed, 1 skipped`, coverage `80.39%` (`13519` statements, `2651` missed).
- **Static checks:** Ruff, `node --check app/static/js/app.js`, and `.github/workflows/ci.yml` YAML passed.

### Failing and erroring tests
Pre-report full-suite run on `08bfab1` had 3 expected pre-report guard failures (because `docs/agentic_v137_delivery_report.md` did not yet exist):
- `tests/test_v137_report_corrections.py::test_v137_report_states_deferrals_calibration_synthetic_and_queue`
- `tests/test_v137_report_corrections.py::test_v137_report_cites_report_commit`
- `tests/test_v137_report_corrections.py::test_v137_report_states_suite_and_ci_outcome`

---

## Final CI

- Baseline `a8a72dbf98136b1b6e09c5bcd45edaef267935cc`: Run 47755823182 success (all 5 jobs `success`).
- Implementation `08bfab1b548086efb4fdbf99ce867f18388fd4c5`: Run 47781901286 failure (expected 3 pre-report guards in `tests/test_v137_report_corrections.py`).
- Report `924aa7baa0222225d29216db728cd9c9b5774a55`: Run 47784586208 success (all 5 jobs `success`).
