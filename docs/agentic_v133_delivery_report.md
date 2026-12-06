# CarePolicyGuard v133 Delivery Report — Agentic Re-measurement at Value Tau + Browser Verification Pass

- Baseline head: `f3b58fb7609d6de4acb105372ce4c74c0cc65291`
- Implementation commit: `d82a481b3272ceb6914fdf8e20a62294960e2172`
- Report commit: `cb81c7044033e8354b7ac60902d3794d507be75f`

## Defects, Blocks, and Open Limits

- **Browser Verification (`BLOCKED` Locally — UI Not Claimed Browser-Verified)**:
  - Live Chrome DevTools click-through on the 7-tab Human Review UI was **BLOCKED** locally because the `chrome_devtools` MCP server/tools are unavailable in this session (subagent `ee5cc53c-d4f2-430b-be4d-d0541c0af607` declared only `read_file`, `send_message`, `manage_task`). **We do NOT claim the UI is browser-verified.**
- **Agentic Re-measurement Concordance Shift at Value Tau (`48/84` vs `56/84`, `FA=0, FD=0`)**:
  - Running the 84-case synthetic dev benchmark at value-oriented `tau = 0.9267` (`qwen2.5:3b (local Ollama)`, warmed `5879.2 ms`) yielded `48/84 (57.1%)` concordant, `0` false approvals (`FA=0`), `0` false denials (`FD=0`), `36` deferrals, `113` judge calls, `mean=30.573s`, `max=82.980s`, `over60=31`, `budget_halts=4`.
  - Every one of the 8 diffs vs v112 (`56/84`) is explained: `7` cases (`0.923 < 0.9267`) deferred by the stricter value-model `tau`, and `1` case (`DEV-LCD-KYPHO-APP`) hit the 60s/8-call operational budget. `tau` was **not** tuned after seeing these results.
- **Local Docker & Pending Open Limits**:
  - Local Docker daemon is **BLOCKED** locally (CI `Docker Build & Health Verification` verified). **No held-out v2** was opened, run, or tuned. All benchmark and calibration numbers are **dev-derived, not independently validated** and not clinical validation. `126` concept + `183` policy records (`309` packets in `app/data/agent_review_v115.json`, `0` human decisions), `CRIT-CCTA-01-TECH` (`FAIL`), six v114 criteria, legal review, Route B validation, real-notes validation, and secret rotation decisions remain open. **There is no production-readiness finding.**

## Browser Verification

- **Status**: **BLOCKED** (`chrome_devtools` MCP server/tools not declared in session; UI is **not** claimed browser-verified).
- **API/Backend Coverage Retained**: `tests/test_v132_review_rag_tau.py` and `tests/test_v131_rag_tau_umls_review.py` verify all 7 tabs (`concept`, `runtime_concepts`, `policy`, `agent_packets`, `deferred_cases`, `override_requests`, `audit_history`), RBAC, duplicate CPAP disambiguation, FAIL/NO_DOCUMENT blocking, batch dry-run/apply, overwrite refusal, runtime persistence/reload, and linked-case re-evaluation via `TestClient` on isolated scratch queues.

## 84-Case Benchmark Re-measurement

- **Run Provenance**: Commit `d82a481` (on `f3b58fb` code), `qwen2.5:3b (local Ollama)`, warmed `5879.2 ms`, `tau = 0.9267` (`B_correct=1.0`, `C_FA=10.0`, `C_FD=2.0`, `C_defer=0.25` CUU), budget `8 calls / 60s` per case, `no --reuse-baselines`.
- **Retrieval Sanity (v132 RRF-anchored shortlist)**: `top-1 = 78/84 (92.9%)`, `top-3 = 82/84 (97.6%)`, `top-5 = 82/84 (97.6%)`, `rerank_flips = 0`. Grounded-citation failures in v59 harness: `0`.

| Mode | Concordant | FA | FD | Deferrals | Judge Calls | Mean Wall (s) | Max Wall (s) | Over-60s | Budget Halts |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `deterministic_run` | `34/84` (`40.5%`) | `0` | `1` | `49` | `0` | `0.518` | `0.674` | `0` | `0` |
| `declarative_run` | `37/84` (`44.0%`) | `0` | `0` | `47` | `0` | `22.087` | `48.028` | `0` | `0` |
| `declarative_131_run` | `42/84` (`50.0%`) | `0` | `0` | `42` | `0` | `7.818` | `31.314` | `0` | `0` |
| `agentic_run` | `48/84` (`57.1%`) | `0` | `0` | `36` | `113` | `30.573` | `82.980` | `31` | `4` |

## Per-Case Diff vs v112

Compared against `app/data/benchmarks/agentic_v112_pre_6732f50_three_mode_run.json` (`56/84`, `FA=0`, `FD=0`, `deferrals=28`, `judge=107`, `mean=29.364s`, `over60=31`):

1. `DEV-LCD-KYPHO-APP` (`APPROVED` -> `DEFERRED_TO_HUMAN`): operational budget exhausted (`other`: 60s/8-call bound).
2. `DEV-LCD-PCI-APP` (`APPROVED` -> `DEFERRED_TO_HUMAN`): `0.923 < tau 0.9267` (`tau`).
3. `DEV-LCD-POWER-WC-APP` (`APPROVED` -> `DEFERRED_TO_HUMAN`): `0.923 < tau 0.9267` (`tau`).
4. `DEV-LCD-SBRT-APP` (`APPROVED` -> `DEFERRED_TO_HUMAN`): `0.923 < tau 0.9267` (`tau`).
5. `DEV-NCD-CCTA-APP` (`APPROVED` -> `DEFERRED_TO_HUMAN`): `0.923 < tau 0.9267` (`tau`).
6. `DEV-NCD-PACEMAKER-APP` (`APPROVED` -> `DEFERRED_TO_HUMAN`): `0.923 < tau 0.9267` (`tau`).
7. `DEV-NCD-PET-ONC-APP` (`APPROVED` -> `DEFERRED_TO_HUMAN`): `0.923 < tau 0.9267` (`tau`).
8. `DEV-NCD-SGD-APP` (`APPROVED` -> `DEFERRED_TO_HUMAN`): `0.923 < tau 0.9267` (`tau`).

## Tau Evidence Audit

Recomputed via `scripts/audit_v133_tau_evidence.py` (`app/data/benchmarks/tau_audit_v133.json`, `dev-derived, not independently validated`, No held-out v2):

| Dataset | n | Mean Score | Raw FA | Derived Tau | Uncal ECE | OOF Platt ECE (95% CI) | Coverage |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `bench_v1_only` | `18` | `0.8322` | `6` | `0.8580` | `0.2900` | `0.0919` (`[0.0384, 0.1547]`) | `0.5556` |
| `deterministic_dev_only` | `84` | `0.7542` | `0` | `0.9517` | `0.3309` | `0.1201` (`[0.0673, 0.1934]`) | `0.0476` |
| `combined` | `102` | `0.7680` | `6` | `0.9267` | `0.3237` | `0.1392` (`[0.1015, 0.2122]`) | `0.2549` |

- **Mixing Assessment**: The two distributions are not statistically homogeneous (`bench_v1_only` contains all 6 low-score FA cases `0.50..0.78`; `deterministic_dev_only` has 0 FA and many low-score deferrals). Mixing them is justified only as a conservative dev-calibration heuristic raising `tau` from `0.8580` to `0.9267` while keeping `FA=0`.

## Queue Invariance

- `app/data/agent_review_v115.json`: `309` packets (`126` concept, `183` policy, `0` human decisions). Real queues were never mutated.

## Evidence Table

| Claim | Source Artifact / File | Commit / Head | Test or CI Run ID | Dataset Label & Provenance | Limitation |
| --- | --- | --- | --- | --- | --- |
| 84-case 3-mode re-measurement (`48/84`, `FA=0`, `FD=0`) | `app/data/benchmarks/agentic_v133_three_mode_run.json` | `d82a481` | `scripts/run_agentic_v59_three_mode_measurement.py` | 84 synthetic dev vignettes (`qwen2.5:3b`) | Synthetic dev only; `tau=0.9267` |
| Tau distribution audit (`n=18`, `n=84`, `n=102`) | `scripts/audit_v133_tau_evidence.py`, `app/data/benchmarks/tau_audit_v133.json` | `d82a481` | `scripts/audit_v133_tau_evidence.py` | `18` BENCH/v1 + `84` synthetic dev vignettes | Dev-derived, not independently validated |
| Browser verification status | Subagent `ee5cc53c-d4f2-430b-be4d-d0541c0af607` | `f3b58fb` | `BLOCKED` (`chrome_devtools` MCP unavailable) | N/A | UI not claimed browser-verified |

## Test and Coverage Verification

```powershell
python -m pytest tests/ -v --tb=line --show-capture=no -p no:cacheprovider --cov=app --cov-report=term --cov-fail-under=77
```

- **770 collected, 766 passed, 3 failed, 1 skipped, 0 errors.** Wall time: `1162.96 s` (`0:19:22`). Full-suite coverage: **80.37%** (floor: **77%**). Collection arithmetic: `767` baseline + `3` report guards (`tests/test_v133_report_corrections.py`) = `770`.
- Ruff (`scripts/audit_v133_tau_evidence.py`, `tests/test_v133_report_corrections.py`), `node --check app/static/js/app.js`, and `yaml.safe_load` (`docker-compose.yml`, `.github/workflows/ci.yml`): **All checks passed**.

### Failing and erroring tests

- FAILED tests/test_v133_report_corrections.py::test_v133_report_states_browser_benchmark_and_tau_audit
- FAILED tests/test_v133_report_corrections.py::test_v133_report_cites_report_commit
- FAILED tests/test_v133_report_corrections.py::test_v133_report_states_suite_and_ci_outcome

### Guard pass-after

All three v133 report guards in `tests/test_v133_report_corrections.py` passed after creating and finalizing this report.

## Final CI

- Baseline `f3b58fb7609d6de4acb105372ce4c74c0cc65291` Run 47604214729 CarePolicyGuard Enterprise CI/CD completed success (jobs: `145939026891`, `145939027056`, `145939027092`, `145939027115`, `145940839420` all completed success)
- Implementation `d82a481b3272ceb6914fdf8e20a62294960e2172` No runs.
- Report `cb81c7044033e8354b7ac60902d3794d507be75f` Run 47623587745 CarePolicyGuard Enterprise CI/CD completed success (jobs: `145999915419`, `145999915560`, `145999915566`, `145999915576`, `146002291799` all completed success)
