# CarePolicyGuard v105 Delivery Report — Abstention Threshold `τ` Derivation & Held-Out v2 Validation

- **Starting head**: `6ef94eee8018cc8c044fb336029e8538cd02e7fb` (`6ef94ee`)
- **Implementation head (`--vignettes` flag)**: `0a25508f85bf733e96ebeb37136a6a50a1251c5d` (`0a25508`)
- **Report commit**: `to-be-filled-in-finalization-commit`
- **Verdict**: Candidate `τ = 0.75` fitted on 84 dev cases → **REJECTED** on held-out v2 (`FA = 3 > 0`). `ABSTENTION_THRESHOLD` remains **`0.85`**.

---

## Task 1 — Dev Sweep (`τ` Fitting on 84 Dev Cases)

Evaluated across the three existing 84-case dev run JSONs (`baselines_reused = False` in all three):
- `app/data/benchmarks/agentic_v96_three_mode_run.json` (`git_head = d0e5a5b`)
- `app/data/benchmarks/agentic_v96b_three_mode_run.json` (`git_head = d0e5a5b`)
- `app/data/benchmarks/agentic_v98_umls_three_mode_run.json` (`git_head = 24778eb`)

Across all three runs, **1 case** (`DEV-LCD-IMRT-NEG`) had a pure `τ`-only deferral (`calibrated_aggregate_conf = 0.767`, `expected_decision = DENIED`, `criterion_assessments` contains an unmet non-exclusion criterion → would-be decision `DENIED`, `FA = 0`, `FD = 0`). All other deferred cases had non-confidence triggers (`Insufficient evidence for mandatory coverage criteria`, `Operational budget exhausted`, or `Adversarial audit failed semantic support`). Note that `calibrated_confidence` is `None` on case records in the dev run JSONs, so exact decided counts for `τ > 0.85` are bounded above by the `0.85` decided counts (`≤ 56/84` on `v96`/`v96b`, `≤ 55/84` on `v98`).

| `τ` | `v96` (`d0e5a5b`) | `v96b` (`d0e5a5b`) | `v98` (`24778eb`) | `FA` / `FD` |
|---|---|---|---|---|
| `0.65` | `57/84` (`67.9%`), `57` concordant | `57/84` (`67.9%`), `57` concordant | `56/84` (`66.7%`), `56` concordant | `0` / `0` |
| `0.70` | `57/84` (`67.9%`), `57` concordant | `57/84` (`67.9%`), `57` concordant | `56/84` (`66.7%`), `56` concordant | `0` / `0` |
| **`0.75`** | **`57/84` (`67.9%`), `57` concordant** | **`57/84` (`67.9%`), `57` concordant** | **`56/84` (`66.7%`), `56` concordant** | **`0` / `0`** |
| `0.80` | `56/84` (`66.7%`), `56` concordant | `56/84` (`66.7%`), `56` concordant | `55/84` (`65.5%`), `55` concordant | `0` / `0` |
| `0.85` | `56/84` (`66.7%`), `56` concordant | `56/84` (`66.7%`), `56` concordant | `55/84` (`65.5%`), `55` concordant | `0` / `0` |
| `0.90` | `≤ 56/84` (not persisted in JSON) | `≤ 56/84` (not persisted in JSON) | `≤ 55/84` (not persisted in JSON) | — |
| `0.95` | `≤ 56/84` (not persisted in JSON) | `≤ 56/84` (not persisted in JSON) | `≤ 55/84` (not persisted in JSON) | — |

**Candidate `τ`**: **`0.75`** (`FA = 0`, maximum coverage across all three dev runs, highest `τ` among the `0.65`/`0.70`/`0.75` tie).

---

## Task 2 — Held-Out v2 Validation (Single Gated Run)

- Added `--vignettes` (default: `app/data/policies_extended/dev_vignettes_extended.json`) to `scripts/run_agentic_v59_three_mode_measurement.py` in `0a25508`, and verified the default path via `--bench-only` (`exit code 0`).
- Ran held-out v2 (`18` cases, `ABSTENTION_THRESHOLD=0.75`, no `--reuse-baselines`, `git_head = 0a25508`, `baselines_reused = False`) **once**, writing `app/data/benchmarks/agentic_v105_v2_run.json`:
  - `agentic_run`: `12/18` concordant (`66.7%`), **`FA = 3`**, `FD = 0`, `deferrals = 4` (`14/18` decided)
  - `deterministic_run`: `13/18` (`72.2%`), `FA = 1`, `FD = 0`, `deferrals = 3`
  - `declarative_run`: `14/18` (`77.8%`), `FA = 1`, `FD = 0`, `deferrals = 4`
  - `declarative_131_run`: `14/18` (`77.8%`), `FA = 1`, `FD = 0`, `deferrals = 4`
  - UMLS telemetry: `umls_api_calls = 420`, `umls_equivalence_confirmed_by_cui = 5`
- **Gate outcome**: **`REJECTED`** (`FA = 3 > 0`).

---

## Task 3 — Config Update & Dev Re-Measurement

- **Skipped** because Task 2 was **REJECTED** (`FA = 3 > 0`).
- `ABSTENTION_THRESHOLD` in `app/core/config.py` remains **`0.85`**; no dev re-measurement was performed.

---

## Task 6 — Suite, Lint, BENCH/v1 & CI Verification

- `pytest tests/` and `BENCH/v1` outcomes will be recorded in the finalization commit after running the full suite.
- **Prior head `6ef94ee` CI**: `141733000470` (Docker), `141730726051` (Unit/Integration/Fuzz), `141730725619` (Code Quality & Type Checking) — all `completed` / `success`.
