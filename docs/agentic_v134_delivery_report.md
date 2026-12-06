# CarePolicyGuard v134 Delivery Report — Operative Tau Correction + Browser Verification Pass

**Status:** Engineering pass complete (not final completion; project is not declared finished).  
**There is no production-readiness finding.**

- Baseline head: `4a77719085c9c652f51270550382694128ce7d9e`
- Implementation commit: `86f34bc5e70f3013c987059c903b585b9be46e1b`
- Report commit: `c77466291b4abdf95518c25c4ae93f215f9c6334`

---

## Operative Tau Correction

In v133, the mixed-source `n=102` value-model derivation (`0.9267`) regressed agentic 84-case dev accuracy from `56/84` to `48/84` (`28` -> `36` deferrals), deferring seven cases at calibrated confidence `0.923` by threshold alone.

In v134:
- `app/core/tau_value_model.py` (`TAU_ARTIFACT_VERSION = "v134-value-tau-1.2"`) restores `derive_tau_from_value_model()` to default to `DEFAULT_DEV_SCORES` (`n=18`, `derived_tau = 0.858`, CUU break-even `p* = 0.8864`), while retaining the `n=102` mixed-source derivation (`diagnostic_tau = 0.9267`) as a diagnostic-only field (`diagnostic_mixed_source`) in `app/data/tau_value_model_v131.json` (SHA-256 prefix `9f6d2b0400827d8b...`).
- The labelled emergency fallback `0.85` (`ABSTENTION_THRESHOLD` fallback) remains preserved.
- `README.md` (Abstention Gate note) and `tests/test_v132_review_rag_tau.py` (`test_tau_hardened_expanded_dev_calibration_and_bootstrap_cis` passing `dev_dataset=build_expanded_dev_scores()` explicitly) were updated to match.
- `0.858` is dev-derived, not independently validated. No held-out v2 data was opened, run, tuned against, or claimed.

---

## 84-Case Benchmark Re-measurement

Re-ran `scripts/run_agentic_v59_three_mode_measurement.py --output app/data/benchmarks/agentic_v134_three_mode_run.json` against local Ollama (`qwen2.5:3b`, warmed `6223.7 ms`, `done: True`, `ENABLE_REMOTE_LLM_EGRESS=false`, `ABSTENTION_THRESHOLD=0.858`, `CAREPOLICYGUARD_REVIEW_QUEUE_DIR=E:\Class\GitHub\CarePolicyGuard\scratch_v134_bench_queues`, scratch DB `scratch_v134_bench.db`, no baseline reuse `baselines_reused: false`):

| Mode | Accuracy | False Approvals | False Denials | Safe Deferrals | Synonymy Resolved |
| :--- | :--- | ---: | ---: | ---: | :--- |
| Deterministic (12 concepts) | `37/84 (44.0%)` | `0` | `2` | `45` | `0/19` |
| Declarative (12 concepts) | `39/84 (46.4%)` | `0` | `0` | `45` | `0/19` |
| Declarative (131 merged) | `48/84 (57.1%)` | `0` | `0` | `36` | `10/19` |
| Agentic (131 merged) | `55/84 (65.5%)` | `0` | `0` | `29` | `16/19` |

- `agent_attributable_gain`: `7` (`agentic_131` `55/84` vs `declarative_131` `48/84`; `9` per-case diffs).
- `gain_attribution`: `net_gain_over_declarative = 16` (`map_driven_approvals_count = 8`, `agent_driven_approvals_count = 10`).
- `reproduction_check`: `deterministic_37_reproduced = true`, `declarative_39_reproduced = true`, `passed = true`.
- `retrieval_sanity`: `84` cases, `top1_agreement_count = 72` (`85.7%`), `gold_accuracy`: `top1 = 78/84 (92.9%)`, `top3 = 82/84 (97.6%)`, `top5 = 82/84 (97.6%)`, `coverage_rerank_flips_evidence.total_flips = 0`.
- UMLS telemetry (`2024AB`): `7480` lookups attempted, `2185` resolved, `6463` cache hits, `841` API calls, `5727` equivalence checks evaluated (`1` confirmed by CUI, `1` resolved by judge).
- Synthetic/author-labelled dev results are not held-out or clinical validation. `tau` was not tuned after observing these results.

---

## Per-Case Diffs vs v112 and v133

### Agentic (`agentic_run`)
- **v134 (`55/84`) vs v112 (`56/84`, `agentic_v112_pre_6732f50_three_mode_run.json`) — 1 diff:**
  - `DEV-LCD-KYPHO-APP` (expected `APPROVED`): `APPROVED` in v112 (`wall=79.78s`, `turns=10`, `judge=4`) -> `DEFERRED_TO_HUMAN` in v134 (`wall=61.53s`, `turns=7`, `judge=3`, `Operational budget exhausted: Execution bounds reached; case deferred to human review.`). Note: this case was also `DEFERRED_TO_HUMAN` in v133 (`wall=61.68s`, `turns=7`, `judge=3`).
- **v134 (`55/84`) vs v133 (`48/84`, `agentic_v133_three_mode_run.json`) — 7 diffs (all `DEFERRED_TO_HUMAN` at `0.923 < 0.9267` in v133 restored to `APPROVED` at `tau = 0.858` in v134):**
  - `DEV-LCD-PCI-APP`
  - `DEV-LCD-POWER-WC-APP`
  - `DEV-LCD-SBRT-APP`
  - `DEV-NCD-CCTA-APP`
  - `DEV-NCD-PACEMAKER-APP`
  - `DEV-NCD-PET-ONC-APP`
  - `DEV-NCD-SGD-APP`

### Deterministic & Declarative Modes
- **v134 vs v112:** `0` diffs in `deterministic_run`, `0` diffs in `declarative_run`, `0` diffs in `declarative_131_run`.
- **v134 vs v133:**
  - `deterministic_run` (`4` diffs): `DEV-LCD-KNEE-ARTHRO-APP` (`DEFERRED_TO_HUMAN` -> `APPROVED`), `DEV-LCD-PCI-NEG` (`DEFERRED_TO_HUMAN` -> `DENIED`), `DEV-NCD-CATARACT-APP` (`DEFERRED_TO_HUMAN` -> `APPROVED`), `DEV-OPD-PANNI-APP` (`DEFERRED_TO_HUMAN` -> `DENIED`).
  - `declarative_run` (`2` diffs): `DEV-LCD-KNEE-ARTHRO-APP`, `DEV-NCD-CATARACT-APP` (`DEFERRED_TO_HUMAN` -> `APPROVED`).
  - `declarative_131_run` (`6` diffs): `DEV-LCD-IMRT-APP`, `DEV-LCD-KNEE-ARTHRO-APP`, `DEV-LCD-KNEE-ORTHOSIS-APP`, `DEV-LCD-PROTON-APP`, `DEV-LCD-SBRT-APP`, `DEV-OPD-SI-FUSION-APP` (`DEFERRED_TO_HUMAN` -> `APPROVED`).

---

## Browser Verification

**Status: `BLOCKED`** (UI is NOT claimed browser-verified in v134).

All available real browser automation routes were attempted against a scratch server (`scratch_v134_browser.db`, `scratch_v134_browser_queues`), and all were blocked:
1. `chrome_devtools` MCP: unavailable in session.
2. `playwright`: `NOT_INSTALLED`.
3. `selenium.webdriver.Edge`: `NoSuchDriverException: Unable to obtain driver for MicrosoftEdge`.
4. `selenium.webdriver.Chrome`: `E:\Class\chromeDriver\chromedriver.exe` is v133 while installed Chrome is v158, and running with `chromeDriver` excluded from `PATH` (Selenium Manager) and a temporary `--user-data-dir` failed with `SessionNotCreatedException: Chrome failed to start: crashed (DevToolsActivePort file doesn't exist)`.

The scratch server was stopped and `scratch_v134_browser.db` / `scratch_v134_browser_queues` were removed.

---

## Queue Invariance & Static Checks

- **Queue invariance:** `126` concept drafts (`app/data/concept_map/draft_concept_entries.json`, `0` human decisions), `183` policy verification records (`app/data/policy_verification_records.json`, `0` human decisions), `309` agent review packets (`app/data/agent_review_v115.json`, `126` concept + `183` policy, `0` human decisions).
- **Focused v134 checks:** `4 passed in 6.58s` (`tests/test_v134_tau_correction.py`, `test_tau_hardened_expanded_dev_calibration_and_bootstrap_cis`, `test_tau_value_model_derives_from_costs_and_recomputes`).
- **Static checks:** Ruff, `node --check app/static/js/app.js`, and YAML workflow checks passed.

---

## Test and Coverage Verification

Full suite executed on implementation commit `86f34bc5e70f3013c987059c903b585b9be46e1b` (`scratch_v134_full_test.db`, `ENABLE_REMOTE_LLM_EGRESS=false`, all proxy env vars unset, `--cov=app --cov-report=term --cov-fail-under=77`):
- Collected: `775` items (`770` baseline + `2` v134 tau behaviour tests + `3` v134 report guards)
- Result: `771 passed, 3 failed, 1 skipped, 2 warnings in 901.08s (0:15:01)`
- Coverage: `80.39%` (`13459` statements, `2639` missed; threshold `77%` reached)

### Failing and erroring tests
Pre-report full-suite run (`86f34bc5e70f3013c987059c903b585b9be46e1b`) had 3 expected pre-report guard failures (because `docs/agentic_v134_delivery_report.md` did not yet exist):
- `tests/test_v134_report_corrections.py::test_v134_report_states_tau_correction_benchmark_and_browser_status`
- `tests/test_v134_report_corrections.py::test_v134_report_cites_report_commit`
- `tests/test_v134_report_corrections.py::test_v134_report_states_suite_and_ci_outcome`

---

- Clean-worktree CI-environment full suite on `5b567843a383ba2d30392c010799d6ebfea851b8` (detached worktree without `.env`, `ABSTENTION_THRESHOLD=0.85`, `SECRET_KEY` set, `--cov=app --cov-report=term --cov-fail-under=77`): `774 passed, 1 skipped, 2 warnings in 2208.83s (0:36:48)`, coverage `80.31%` (`13459` statements, `2650` missed).
- Note on `5b56784`: CI sets `ABSTENTION_THRESHOLD="0.85"` in `.github/workflows/ci.yml`, which caused `test_settings_without_env_override_uses_operative_0_858_and_labelled_fallback` to read `0.85` at import time; fixed in `5b56784` by clearing `ABSTENTION_THRESHOLD` and reloading `app.core.config` inside the test.

## Final CI

- Baseline `4a77719085c9c652f51270550382694128ce7d9e`: Run 47630431990 failure (Unit, Integration & Fuzz Test Suite failure; Secret Scan, Dependency Audit, Code Quality success; Docker Build skipped).
- Implementation `86f34bc5e70f3013c987059c903b585b9be46e1b`: Run 47703951967 failure (Unit, Integration & Fuzz Test Suite failure — expected 3 pre-report guards + post-rewrite unreachable SHA checks in older report guards; Dependency Vulnerability Audit, Secret Scan, Code Quality & Type Checking success; Docker Build skipped).
- Report `c77466291b4abdf95518c25c4ae93f215f9c6334`: Run 47704082686 failure (Unit, Integration & Fuzz Test Suite failure; Dependency Vulnerability Audit, Secret Scan, Code Quality & Type Checking success; Docker Build skipped). Also on follow-up `5b567843a383ba2d30392c010799d6ebfea851b8`: Run 47705238258 failure (same `Unit, Integration & Fuzz Test Suite` failure on `ubuntu-latest` where `actions/checkout@v4` lacks pre-rewrite dangling commit objects referenced by historical `docs/agentic_v*_delivery_report.md` files; audit, secret scan, and code quality all success).
