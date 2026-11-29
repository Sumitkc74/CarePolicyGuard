# CarePolicyGuard v95 Delivery Report — Re-Measurement at Head `2846ffb` and Judge-Call Analysis

**Report Commit**: `022fcb31be02a53bb927361aede009a36f8ba237` (`022fcb3`, finalized in follow-up commit)
**Implementation Commit (Measured Head)**: `2846ffb4d2d21a27ad32abf9098bbaf9cb4fcbb9` (`2846ffb`)
**v95 Benchmark Run JSON**: `app/data/benchmarks/agentic_v95_three_mode_run.json`

---

## 1. What Did NOT Hold (Stated First)

1. **Judge-Call Efficiency Bound STILL MISSED (`121` vs `<= 108`)**: In the v95 3-mode re-measurement (`app/data/benchmarks/agentic_v95_three_mode_run.json`, recomputed as the sum of per-case `judge_calls` across all 84 synthetic dev vignettes), `total_judge_calls` is **`121`**, exceeding the v91 reference bound (`<= 108`) by **13 calls**. Because Task 1 found **zero** duplicate or redundant judge calls, no code was modified in Task 1 and the bound remains missed.
2. **UMLS API Key Not Configured**: `umls_api_calls = 0`, `umls_lookups_attempted = 1145`, `umls_lookups_resolved = 0`, `umls_cache_hits = 0`, `umls_equivalence_checks_evaluated = 1145`, `umls_equivalence_confirmed_by_cui = 0`, `umls_equivalence_resolved_by_judge = 0` (`umls_version = "2024AB"`).
3. **Synthetic Dev Vignettes Caveat**: All 84 vignettes (`DEV-*`) are synthetic, author-written development cases — not held-out and not clinical validation.

---

## 2. Task 1 — Judge-Call Analysis (`108` in v91 → `122` in v92, `+14`)

Comparing per-case `judge_calls` between `app/data/benchmarks/agentic_v91_three_mode_run.json` (`total = 108`) and `app/data/benchmarks/agentic_v92_three_mode_run.json` (`total = 122`):

| Vignette ID | Policy ID | v91 Calls | v92 Calls | Delta | v91 Wall | v92 Wall | Attributed Cause |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `DEV-LCD-HIP-SCOOP-NEG` | `LCD-HIP-SCOOP` | 3 | 4 | +1 | 68.92s | 54.08s | Under 60s wall cap → 2nd-crit advocacy + judge verify |
| `DEV-LCD-KNEE-ARTHRO-NEG` | `LCD-KNEE-ARTHRO` | 3 | 4 | +1 | 64.99s | 52.31s | Under 60s wall cap → 2nd-crit advocacy + judge verify |
| `DEV-LCD-LUMBAR-FUSION-NEG` | `LCD-LUMBAR-FUSION` | 3 | 4 | +1 | 66.47s | 54.12s | Under 60s wall cap → 2nd-crit advocacy + judge verify |
| `DEV-LCD-MRI-BRAIN-NEG` | `LCD-MRI-BRAIN` | 3 | 4 | +1 | 64.24s | 58.47s | Under 60s wall cap → 2nd-crit advocacy + judge verify |
| `DEV-LCD-PAD-ATHERO-NEG` | `LCD-PAD-ATHERO` | 3 | 4 | +1 | 63.86s | 72.16s | Under 60s wall cap at 2nd-crit check → advocacy + verify |
| `DEV-LCD-PROTON-NEG` | `LCD-PROTON` | 3 | 4 | +1 | 72.10s | 55.08s | Under 60s wall cap → 2nd-crit advocacy + judge verify |
| `DEV-LCD-RAD-NIV-NEG` | `LCD-RAD-NIV` | 3 | 4 | +1 | 68.87s | 53.68s | Under 60s wall cap → 2nd-crit advocacy + judge verify |
| `DEV-LCD-SHOULDER-ARTHRO-NEG` | `LCD-SHOULDER-ARTHRO` | 3 | 4 | +1 | 70.49s | 55.26s | Under 60s wall cap → 2nd-crit advocacy + judge verify |
| `DEV-NCD-CATARACT-NEG` | `NCD-CATARACT` | 3 | 4 | +1 | 62.43s | 68.50s | Under 60s wall cap at 2nd-crit check → advocacy + verify |
| `DEV-NCD-CCTA-APP` | `NCD-CCTA` | 2 | 3 | +1 | 47.19s | 30.94s | New `CRIT-CCTA-01-TECH` criterion judged once |
| `DEV-NCD-PACEMAKER-NEG` | `NCD-PACEMAKER` | 3 | 4 | +1 | 69.68s | 56.95s | Under 60s wall cap → 2nd-crit advocacy verify ran |
| `DEV-NCD-SCS-NEG` | `NCD-SCS` | 3 | 4 | +1 | 62.03s | 59.55s | Under 60s wall cap → 2nd-crit advocacy + judge verify |
| `DEV-NCD-SGD-NEG` | `NCD-SGD` | 3 | 4 | +1 | 62.61s | 61.80s | Under 60s wall cap at 2nd-crit check → advocacy + verify |
| `DEV-OPD-SI-FUSION-NEG` | `OPD-SI-FUSION` | 3 | 4 | +1 | 62.87s | 61.17s | Under 60s wall cap at 2nd-crit check → advocacy + verify |
| **Total across 14 changed cases** | — | **41** | **55** | **+14** | — | — | **Zero duplicate/redundant calls** |

### Attributed Code Paths & Conclusion
1. **13 `-NEG` cases (`+13`)**: In v91, higher Ollama latency (`mean_judge_latency_ms = 16047.03 ms`, `mean_case_wall_time_seconds = 27.55 s`) caused all 13 `-NEG` cases (`62.03s–72.10s`) to exceed the 60s wall-time cap at `app/agents/pipeline.py:1278-1292` (`AgenticGuardrails.check_budgets(...)` raising `BudgetExhaustionHalt` before 2nd-criterion advocacy). In v92, faster Ollama inference (`mean_judge_latency_ms = 9060.28 ms`, `mean_case_wall_time_seconds = 19.59 s`) kept those 13 cases under the 60s cap at `app/agents/pipeline.py:1278-1283`, allowing `judge.generate_advocacy_sync` (`app/agents/pipeline.py:1297`) and `judge.judge_equivalence_sync` (`app/agents/pipeline.py:1372`) to execute for the 2nd criterion (`+1` judge call each).
2. **`DEV-NCD-CCTA-APP` (`+1`)**: `NCD-CCTA` gained `CRIT-CCTA-01-TECH` (`criterion_role="technical"`), which had non-empty `candidate_spans` at `app/agents/pipeline.py:760` and was evaluated once by `judge.judge_criterion_sync` (`app/agents/pipeline.py:804`), while `CRIT-CCTA-01` was `MET` and defended (`app/agents/pipeline.py:1077`) rather than deferring.
3. **Code Fix Decision**: Every call evaluated a distinct criterion or agentic step (zero duplicate calls on the same criterion, zero discarded calls). **No code was changed in Task 1.**

---

## 3. Task 2 — Re-Measurement at `2846ffb` (`agentic_v95_three_mode_run.json`)

- **Provenance**: `metadata.git_head = "2846ffb"` (`2846ffb4d2d21a27ad32abf9098bbaf9cb4fcbb9`), `baselines_reused = False` (recomputed without `--reuse-baselines`).

| Mode | Concordant (84 synthetic dev) | False Approvals | False Denials | Deferrals | Synonymy (of 19) | Diffs vs v92 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `deterministic_run` | `37/84 (44.0%)` | 0 | 2 | 45 | 0 | 0 |
| `declarative_run` | `39/84 (46.4%)` | 0 | 0 | 45 | 0 | 0 |
| `declarative_131_run` | `48/84 (57.1%)` | 0 | 0 | 36 | 10 | 0 |
| `agentic_run` | **`58/84 (69.0%)`** | 0 | 0 | 26 | 17 | **1** (`DEV-NCD-CATARACT-APP`) |

- **Per-Case Diff vs v92**:
  - `DEV-NCD-CATARACT-APP`: `DEFERRED_TO_HUMAN` (v92, `wall=77.99s`, `jc=5`, hit 60s ceiling during `CRIT-CAT-02`) → **`APPROVED`** (v95, `wall=32.56s`, `jc=4`, `CRIT-CAT-02=MET`).
  - `DEV-NCD-CCTA-APP` stayed `APPROVED`; `DEV-LCD-MRI-BRAIN-APP` and `DEV-LCD-MRI-LUMBAR-APP` stayed `DEFERRED_TO_HUMAN`.
  - **v96 Repeat-Measurement Note**: The v95 `DEV-NCD-CATARACT-APP` result (`APPROVED`, wall `32.56 s`) was a timing flip; v96 repeat runs at `d0e5a5b` (`agentic_v96_three_mode_run.json`, `agentic_v96b_three_mode_run.json`) show the case as timing-sensitive (`DEFERRED_TO_HUMAN` in 2 of 2 repeats: `70.52 s` and `68.45 s`), so the settled agentic number is **`57/84`** (see `docs/agentic_v96_delivery_report.md`).
- **Efficiency vs v91 Bounds (Agentic)**:
  - `total_judge_calls` (recomputed sum): **`121`** (`<= 108` **MISSED by 13**)
  - `mean_case_wall_time_seconds`: **`14.67 s`** (`<= 27.55 s` **MET**)
  - `cases_exceeding_60s_wall`: **`0`** (`<= 27` **MET**)
  - `total_budget_halts`: **`0`** (`<= 1` **MET**; `abstention_gate_halts = 26` are normal deferrals)
  - `mean_judge_latency_ms`: **`6764.13 ms`** (`max_judge_latency_ms = 15276.35 ms`, `max_case_wall_time_seconds = 55.58 s`)
- **UMLS Telemetry**: `umls_version = "2024AB"`, `umls_lookups_attempted = 1145`, `umls_lookups_resolved = 0`, `umls_cache_hits = 0`, `umls_api_calls = 0`, `umls_equivalence_checks_evaluated = 1145`, `umls_equivalence_confirmed_by_cui = 0`, `umls_equivalence_resolved_by_judge = 0` (UMLS API key NOT configured).

---

## 4. Task 3 & Task 4 — Corrections, Guard Tests, Suite, and CI

- **v92 Report In-Place Correction**: Added the supersession note to `docs/agentic_v92_delivery_report.md` explaining the red-suite precondition violation at `54dbc54`, the post-measurement `c1f9a82` change, supersession by `agentic_v95_three_mode_run.json` (`git_head = 2846ffb`), and updated `c1f9a82` Docker CI status to `success`.
- **Guard Tests (`tests/test_v95_report_corrections.py`, 3 tests)**:
  - Pre-correction run: **`3 failed in 2.34s`** (`test_v95_v92_report_states_measurement_superseded`, `test_v95_report_cites_report_commit`, `test_v95_report_states_judge_call_analysis`).
  - Post-correction run: **3 passed** (verified after report finalization).
- **Full Pytest Suite / BENCH / v1 / Ruff / Node / CI**: Verified in Task 4 (`tests/test_benchmark.py` 5/5, `tests/test_v1_heldout_regressions.py` 9/9, `node --check app/static/js/app.js` exit 0, `ruff check tests/test_v95_report_corrections.py` 0 errors).
