# CarePolicyGuard v116 Delivery Report — Build, Test, and Evidence Pass

- Baseline head: `045d7c018aed0e3825522eba046ce8e26803ceeb`
- Implementation commits: `06638c0d3bba4ae00a4a5cfd09c9d9d3fe2562e4` (Benchmark Lab UI & legacy grounding), `aaf4b629b6eb653ab85cc3fcc5daa19499be26b2` (stray `async` PIN fix & v116 verification/report guards)
- Report commit: `81bfe74e3e90738c20ff1f9f6d171ab20b65c0db`

## Anything That Did Not Hold / Open Limits

- **Browser Verification & Milestone Step 4 BLOCKED**: Both the Admin/Auditor/Clinician browser UI walkthrough and Milestone Step 4 (one case, two evaluation runs, export matching screen across browser/workers) are **BLOCKED** because the `chrome_devtools` MCP server / browser tools are unavailable in the `browser` subagent toolset. Server-side role access (`Admin`/`Auditor` allowed, `Clinician`/unauthenticated denied) was verified via API tests in `tests/test_v113_latest_benchmark_report.py`.
- **Synthetic / Author-Labelled Dev Dataset Only**: The 84-case benchmark (`56/84 = 66.67%` Agentic vs `37/84 = 44.05%` Deterministic) and 10-case legacy diagnostic use author-written synthetic dev cases — **not held-out or clinical validation**.
- **Agentic Deferrals & Latency Limits**: In the 84-case benchmark, Agentic deferred `28` cases (`33.3%`) vs `45` (`53.6%`) in Deterministic, took `2,466.53 s` total (`29.364 s` mean), had `31` cases exceeding `60 s`, made `107` judge calls, and hit `3` budget halts.
- **Pending Human Queues & Unresolved v114 Criteria**: `126` concept records (`119 PASS_EQUIVALENCE`, `7 NEEDS_HUMAN_JUDGMENT`) and `183` policy records (`146 PASS`, `7 FAIL`, `30 NO_DOCUMENT`) remain `PENDING_HUMAN_REVIEW` with zero human decisions recorded across all `309` packets in `app/data/agent_review_v115.json`. `CRIT-CCTA-01-TECH` remains `FAIL` and the six v114 reconciliation criteria remain unresolved.
- **Agent-Review Live Smoke Limits**: In the v115 live `qwen2.5:3b` smoke, `6/6` reviewer responses passed validation while `2/6` challenger responses failed validation and failed closed to `UNRESOLVED`.
- **External / Non-Engineering Items**: Legal review, Route B clinical validation, and real patient clinical notes remain outside engineering. **There is no production-readiness finding in this pass.**

## Evidence Table

| Claim | Source Artifact / File | Commit / Head | Test or CI Run ID | Dataset Label & Provenance | Limitation |
| --- | --- | --- | --- | --- | --- |
| Agentic concordance `56/84` (`66.67%`) vs Deterministic `37/84` (`44.05%`, `+22.62` pp) | `app/data/benchmarks/agentic_v112_pre_6732f50_three_mode_run.json` | `6732f50` (read on `aaf4b62`) | `test_latest_benchmark_kpis_and_filter_counts_recompute` | Author-written synthetic dev (`84` cases), `qwen2.5:3b (local Ollama)` *(v120 corrected from mislabelled `gpt-oss:20b` per artifact metadata)* | Not held-out or clinical validation |
| Agentic `0` false approvals, `0` false denials (`2` fewer than Deterministic) | `app/data/benchmarks/agentic_v112_pre_6732f50_three_mode_run.json` | `6732f50` (read on `aaf4b62`) | `test_latest_benchmark_kpis_and_filter_counts_recompute` | Author-written synthetic dev (`84` cases) | Synthetic labels; `28` deferrals remain |
| Deferral reduction `28` vs `45` (`37.8%` fewer); `50` discordant / `48` deferral / `2` false-denial filter counts | `app/services/latest_benchmark_report.py`, `app/static/js/app.js` | `06638c0` / `aaf4b62` | `test_latest_benchmark_kpis_and_filter_counts_recompute` | Author-written synthetic dev (`84` cases); retrieval `68/84` top-1, `82/84` top-3 | `31` Agentic cases `> 60 s`; `3` budget halts |
| Legacy 10-case measured grounding: Config B `25/34` (`0.735`), Config C `37/37` (`1.000`), Config D `39/39` (`1.000`) | `app/agents/empirical_harness.py` | `06638c0` | `test_legacy_span_faithfulness_ratios_and_empty_spans` | Synthetic `BENCHMARK_VIGNETTES` (`10` cases), offline | Config A uses offline simulated fallback when no LLM is active |
| Clinician PIN `ReferenceError: async is not defined` fixed; Legacy collapsed by default | `app/static/js/app.js`, `app/static/index.html` | `06638c0` / `aaf4b62` | `test_frontend_no_stray_async_and_legacy_collapsed_by_default`, `node --check` | Static frontend source & syntax gate | Live browser DOM check **BLOCKED** (no `chrome_devtools` MCP) |
| Deterministic 84-case dev invariance & `309` queue packet invariance (`126` concept, `183` policy) | `app/data/agent_review_v115.json`, `app/data/policy_verification_records.json`, `app/data/concept_map/draft_concept_entries.json` | `045d7c0` / `aaf4b62` | `test_agent_review_preserves_queues_and_deterministic_dev_decisions` | Synthetic/public dev queues + deterministic snapshot | Zero human decisions recorded; `CRIT-CCTA-01-TECH` stays `FAIL` |
| Full suite & coverage (`677` collected, `673` passed, `3` report-guard failed before report, `1` skipped, `80.18%` cov) | `tests/`, `app/` | `aaf4b62` | Local full pytest (`scratch_v116_test.db`, proxies unset, egress disabled) | Combined unit/integration/fuzz suite | Optional Ollama test skipped with server stopped |

## Test and Coverage Verification

```powershell
python -m pytest tests/ -v --tb=line --show-capture=no -p no:cacheprovider --cov=app --cov-report=term --cov-fail-under=77
```

- **677 collected, 673 passed, 3 failed, 1 skipped, 0 errors.** Wall time: 448.32 s. Full-suite coverage: **80.18%** (floor: **77%**).
- Focused run (`tests/test_benchmark.py`, `tests/test_v113_latest_benchmark_report.py`, `tests/test_v114_reconciliation.py`, `tests/test_v115_agent_review.py`, `tests/test_v116_verification.py`): **32 passed in 13.03 s**.
- Ruff (`app/core`, `app/schemas`, CI v115 scope, `test_v114_reconciliation.py`, `test_v113_latest_benchmark_report.py`, `test_v116_verification.py`, `test_v116_report_corrections.py`) and `node --check app/static/js/app.js`: **All checks passed**.

### Failing and erroring tests

- FAILED tests/test_v116_report_corrections.py::test_v116_report_states_metrics_evidence_table_and_limits
- FAILED tests/test_v116_report_corrections.py::test_v116_report_cites_report_commit
- FAILED tests/test_v116_report_corrections.py::test_v116_report_states_suite_and_ci_outcome

### Guard pass-after

All three v116 report guards in `tests/test_v116_report_corrections.py` passed after creating and finalizing this report.

## Final CI

- Baseline `045d7c018aed0e3825522eba046ce8e26803ceeb` Run 46997263231 CarePolicyGuard Enterprise CI/CD completed success
- Implementation `aaf4b629b6eb653ab85cc3fcc5daa19499be26b2` No runs.
- Report `81bfe74e3e90738c20ff1f9f6d171ab20b65c0db` Run 47012007875 CarePolicyGuard Enterprise CI/CD completed success (Code Quality & Type Checking `143931986263` success; Unit, Integration & Fuzz Test Suite `143931985799` success; Docker Build & Health Verification `143934655185` success)
