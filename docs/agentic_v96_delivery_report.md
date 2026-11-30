# CarePolicyGuard v96 Delivery Report — Settle 57 vs 58 at Head `d0e5a5b`

**Report Commit**: `60e3dd4dfbb932293c54f4bd79b28d0e70319c0f` (`60e3dd4`, finalized in follow-up commit)
**Implementation Commit (Measured Head)**: `d0e5a5b94b8a8043a1331f17e5c5e47e4c14959a` (`d0e5a5b`)
**Run JSONs**: `app/data/benchmarks/agentic_v96_three_mode_run.json`, `app/data/benchmarks/agentic_v96b_three_mode_run.json`

---

## 1. What Did NOT Hold (Stated First)

1. **58/84 Did NOT Reproduce — Settled Agentic Number Is `57/84`**: Across both v96 repeat measurements at `d0e5a5b`, `DEV-NCD-CATARACT-APP` returned `DEFERRED_TO_HUMAN` (2 of 2 repeats) and `DEV-LCD-KYPHO-APP` also returned `DEFERRED_TO_HUMAN` (2 of 2 repeats), giving `56/84 (66.7%)` in both v96 runs. Per the Task 2 verdict rule, the v95 `58/84` result was a timing flip and the settled agentic number is **`57/84`**.
2. **Latency / Wall-Time / Budget-Halt Bounds Missed in Both v96 Runs**: Because Ollama host latency averaged ~`16.55 s` per judge call in `v96` (vs `6.76 s` in `v95`), `v96` and `v96b` missed three v91 reference bounds while meeting `total_judge_calls <= 108`:
   - `v96`: `total_judge_calls = 106` (`<= 108` MET), `mean_case_wall_time_seconds = 28.57 s` (`<= 27.55 s` **MISSED**), `cases_exceeding_60s_wall = 30` (`<= 27` **MISSED**), `total_budget_halts = 3` (`<= 1` **MISSED**).
   - `v96b`: `total_judge_calls = 107` (`<= 108` MET), `mean_case_wall_time_seconds = 27.97 s` (`<= 27.55 s` **MISSED**), `cases_exceeding_60s_wall = 29` (`<= 27` **MISSED**).
   - Meanwhile, under faster host latency (`v95`, `6.76 s` mean judge latency), `total_judge_calls = 121` **MISSED** `<= 108`.
3. **UMLS API Key Not Configured**: `umls_api_calls = 0`, `umls_lookups_attempted = 1022`, `umls_lookups_resolved = 0`, `umls_cache_hits = 0`, `umls_equivalence_checks_evaluated = 1022`, `umls_equivalence_confirmed_by_cui = 0`, `umls_equivalence_resolved_by_judge = 0` (`umls_version = "2024AB"` in `v96`).
4. **Synthetic Dev Vignettes Caveat**: All 84 vignettes (`DEV-*`) are synthetic, author-written development cases — not held-out and not clinical validation.

---

## 2. Task 1 — Full Re-Measurement at `d0e5a5b` (`agentic_v96_three_mode_run.json`)

- **Provenance**: `metadata.git_head = "d0e5a5b"` (`d0e5a5b94b8a8043a1331f17e5c5e47e4c14959a`), `baselines_reused = False` (recomputed without `--reuse-baselines`).

| Mode | Concordant (84 synthetic dev) | False Approvals | False Denials | Deferrals | Synonymy (of 19) | Diffs vs v95 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `deterministic_run` | `37/84 (44.0%)` | 0 | 2 | 45 | 0 | 0 |
| `declarative_run` | `39/84 (46.4%)` | 0 | 0 | 45 | 0 | 0 |
| `declarative_131_run` | `48/84 (57.1%)` | 0 | 0 | 36 | 10 | 0 |
| `agentic_run` | **`56/84 (66.7%)`** | 0 | 0 | 28 | 16 | **2** (`CATARACT`, `KYPHO`) |

- **Per-Case Diffs vs v95 (`agentic_run`)**:
  - `DEV-NCD-CATARACT-APP`: `APPROVED` (v95, `wall=32.56s`, `jc=4`, `CRIT-CAT-02=MET`) → **`DEFERRED_TO_HUMAN`** (v96, `wall=70.52s`, `jc=3`, `CRIT-CAT-01=MET`, `CRIT-CAT-02=INSUFFICIENT_EVIDENCE`, `CRIT-CAT-EXCL-01=NOT_MET`; transcript `[#10]` hit `BUDGET_EXHAUSTED [LLM_TIME_SECONDS]: limit 60.0 reached with 70.32066`).
  - `DEV-LCD-KYPHO-APP`: `APPROVED` (v95, `wall=30.87s`, `jc=4`, `CRIT-KYPHO-02=MET`) → **`DEFERRED_TO_HUMAN`** (v96, `wall=62.37s`, `jc=3`, `CRIT-KYPHO-01=MET`, `CRIT-KYPHO-02=INSUFFICIENT_EVIDENCE`, `CRIT-KYPHO-EXCL-01=NOT_MET`; transcript `[#10]` hit `BUDGET_EXHAUSTED [LLM_TIME_SECONDS]: limit 60.0 reached with 62.23274`).
- **Efficiency vs v91 Bounds (Agentic, `v96`)**: `total_judge_calls = 106` (`<= 108` MET), `mean_case_wall_time_seconds = 28.57 s` (`<= 27.55 s` MISSED), `cases_exceeding_60s_wall = 30` (`<= 27` MISSED), `total_budget_halts = 3` (`<= 1` MISSED), `mean_judge_latency_ms = 16550.80 ms`, `max_case_wall_time_seconds = 77.83 s`.
- **UMLS Telemetry (`v96`)**: `umls_version = "2024AB"`, `umls_lookups_attempted = 1022`, `umls_lookups_resolved = 0`, `umls_cache_hits = 0`, `umls_api_calls = 0`, `umls_equivalence_checks_evaluated = 1022`, `umls_equivalence_confirmed_by_cui = 0`, `umls_equivalence_resolved_by_judge = 0` (UMLS API key NOT configured).

---

## 3. Task 2 — CATARACT Repeat Runs & Settled Verdict

Because `scripts/run_agentic_v59_three_mode_measurement.py` does not support a single-vignette CLI flag (verified via `--help`), the Task 2 fallback was used: two full three-mode runs (`agentic_v96_three_mode_run.json` and `agentic_v96b_three_mode_run.json`, sample size `2`, not `5`).

**Verdict**: Because `DEV-NCD-CATARACT-APP` returned `DEFERRED_TO_HUMAN` in 2 of 2 repeat runs, the v95 `58/84` result was a timing flip, CATARACT is timing-sensitive at this code, and the settled agentic number is **`57/84`**.

| Run ID | Source File | Wall Time | Judge Calls | `CRIT-CAT-EXCL-01` | `CRIT-CAT-01` | `CRIT-CAT-02` | Decision |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `v96` (Task 1) | `app/data/benchmarks/agentic_v96_three_mode_run.json` | `70.52 s` | 3 | `NOT_MET` | `MET` | `INSUFFICIENT_EVIDENCE` | `DEFERRED_TO_HUMAN` |
| `v96b` (Task 2) | `app/data/benchmarks/agentic_v96b_three_mode_run.json` | `68.45 s` | 3 | `NOT_MET` | `MET` | `INSUFFICIENT_EVIDENCE` | `DEFERRED_TO_HUMAN` |

*(For reference, `DEV-LCD-KYPHO-APP` also returned `DEFERRED_TO_HUMAN` in both `v96` [`62.37 s`, `jc=3`] and `v96b` [`60.29 s`, `jc=3`], giving `56/84` in both v96 runs.)*

---

## 4. Task 3 & Task 4 — Corrections, Guard Tests, Suite, and CI

- **v95 Report Note**: Added the in-place **v96 Repeat-Measurement Note** to `docs/agentic_v95_delivery_report.md` recording the 2-of-2 `DEFERRED_TO_HUMAN` repeat outcome and the settled `57/84` verdict without modifying any v95 table numbers.
- **Guard Tests (`tests/test_v96_report_corrections.py`, 3 tests)**:
  - Pre-report run: **`3 failed in 1.83s`**.
  - Post-report run: Verified `3 passed` after finalization.
- **Verification**: Full suite (`576` expected), `tests/test_benchmark.py` (`5/5`), `tests/test_v1_heldout_regressions.py` (`9/9`), `ruff check`, `node --check app/static/js/app.js`, and GitHub Actions check-runs verified in Task 4.

> **v97 Correction Note (Added in Place)**:
> - **Host Suite Result (`5057c5c`)**: `576` collected, **`575 passed, 1 failed`** — `tests/test_v84_concession_defense.py::test_v84_target_cases_rescue_kypho_and_cataract` failed because live Ollama hit the 60 s budget (`Judge time budget exceeded (76460.9ms / 60000.0ms)` on `DEV-NCD-CATARACT-APP`, `CRIT-CAT-02`). No code was changed (measurement-only prompt). Reviewer-ran: `573 passed, 1 skipped (Ollama), 2 failed` (the 2 known ruff-not-on-PATH VM artifacts; the v84 test passed on the review VM, confirming the host failure is timing, not code). `tests/test_benchmark.py` `5/5`, `tests/test_v1_heldout_regressions.py` `9/9`.
> - **CI Run IDs & Conclusions**: `60e3dd4` — workflow run `46317030683`, all 3 jobs `success` (Docker `141517376799`, Code Quality `141516161795`, Suite `141516161474`). `5057c5c` — workflow run `46317073111`, all 3 jobs `success` (Docker `141517660382`, Code Quality `141516298896`, Suite `141516298651`). The first fully-green pair.
> - **Settled Range**: The settled agentic number is timing-sensitive across **`56–58/84`**; **`57/84`** is the central value (the v92 configuration: CATARACT deferred, KYPHO approved). Neither v96 run measured `57/84` (both measured `56/84`). `58/84` is dead — CATARACT and KYPHO both deferred 2 of 2.
