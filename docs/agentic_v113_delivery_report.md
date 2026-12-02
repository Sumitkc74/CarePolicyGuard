# CarePolicyGuard v113 Delivery Report — Benchmark Lab

- Baseline head: `4d899840958f2a2e5256ae06e7ee2510b4abbecf`
- Implementation commit: `e77ba33ab8e366cd3eb12f7a82e72c62823498ee`
- Report commit: `fd926bb1450f7c60685617d7c9480020122d31ab`

## Anything That Did Not Hold

- The one full suite run failed two Node syntax tests in the sandboxed temporary checkout and three report guards before this report existed. Direct `node --check app/static/js/app.js` and all three focused frontend syntax tests passed with access to the temporary checkout.
- The browser logged the pre-existing `ReferenceError: async is not defined` at the clinician signing PIN section. Benchmark rendered and all four filters worked.
- The existing routes, legacy harness, and API tests have 190 Ruff findings in aggregate at both baseline and implementation. The findings were unchanged. The new service and tests and the changed schemas passed Ruff.

## Task 1 — Baseline

Git fetch completed, and local and remote main both resolved to the baseline head. The clean checkout collected **638 tests**. The clean checkout excluded the protected held-out v2 file. The existing workspace held uncommitted edits to the v110 onboarding implementation and test, the v111 pipeline, judge, report and tests, the clinician Step 2 HTML and JS, and the untracked browser output directory. A separate checkout isolated all of that work from v113.

## Tasks 2, 3 & 5 — Artifact, API, and Browser

The source is [the committed v112 artifact](../app/data/benchmarks/agentic_v112_pre_6732f50_three_mode_run.json) at artifact commit `02149d798c5bc7829246237596983d851eef315e`. It records the **84 author-written synthetic dev vignettes** measured at `6732f50eda6d190e91ab265c8a9ebc8eeb6e61f8`, executed at `2026-12-01T23:46:50.719343+00:00`, with local Ollama `qwen2.5:3b`, 8 judge calls / 60 s per agentic case, and baseline reuse disabled. These cases provide development evidence only.

Every table value matched the API and browser. Elapsed seconds are the validated stored totals. The service permits 0.10 s of rounding difference from the sum of case times. The observed agentic difference was 0.04 s.

| Arm | Concordant / 84 | False approvals | False denials | Deferrals | Elapsed (s) | Mean case wall (s) | Cases over 60 s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Deterministic, committed (12) | 37 | 0 | 2 | 45 | 6.25 | 0.074 | 0 |
| Declarative, committed (12) | 39 | 0 | 0 | 45 | 1,689.40 | 20.112 | 0 |
| Declarative, merged (131) | 48 | 0 | 0 | 36 | 615.38 | 7.326 | 0 |
| Agentic, merged (131) | 56 | 0 | 0 | 28 | 2,466.53 | 29.364 | 31 |

Agentic judge calls recomputed to **107**. Artifact-reported telemetry showed **16,744.24 ms** mean judge latency, **3** budget halts, retrieval top-1 **68/84** and top-3 **82/84**, and UMLS **2024AB** with **867** API calls, **1** equivalence confirmed by CUI, and **1** resolved by the judge.

Both endpoints require Admin or Auditor. Actual signed bearer checks on the latest-report endpoint returned **401** unauthenticated, **403** Clinician, and **200** for both Admin and Auditor. The legacy endpoint role tests checked 401, 403, and authorized Admin 200 with all four provenance disclosures.

In Edge, I opened the scratch app with an authenticated Admin fixture session and clicked **Benchmark**. All 84 rows appeared. The filters showed **84** all, **50** discordant, **48** with any deferral, and **2** with any false denial. The browser made one latest-report request. The legacy section stayed at **Not run**, and the browser made zero legacy-run requests.

The manual legacy diagnostic retains its 10 synthetic BENCH cases, cards, charts, narrative, and case table. It discloses Config A live or simulated counts, Config B fixed faithfulness **0.680**, Config C fixed faithfulness **0.875**, and Config D's **1.000/0.950** step value. Its simulated fallback was exercised by the API tests. The 84-case benchmark was read from disk throughout.

## Task 4 — Behavior Tests

| Exact test in `tests/test_v113_latest_benchmark_report.py` | Baseline | Implementation |
| --- | --- | --- |
| `test_latest_report_recomputes_four_arm_metrics` | Failed, service missing | Passed |
| `test_latest_report_provenance_and_safe_payload` | Failed, service missing | Passed |
| `test_latest_report_cases_align_all_four_arms` | Failed, service missing | Passed |
| `test_latest_report_mismatch_fails_closed` | Failed, service missing | Passed |
| `test_latest_report_endpoint_role_access` | Failed, 404 instead of 401 | Passed |
| `test_legacy_benchmark_endpoint_requires_admin_or_auditor` | Failed, Clinician received 200 instead of 403 after correcting the fixture import | Passed |
| `test_admin_benchmark_primary_report_is_latest_84_case` | Failed, latest report markup absent | Passed |
| `test_legacy_benchmark_retained_as_labelled_diagnostic` | Failed, diagnostic label absent | Passed |

These existing checks passed in the focused run and the full suite:

- `tests/test_benchmark.py::test_ece_calculation_perfect_calibration`
- `tests/test_benchmark.py::test_ece_calculation_severe_overconfidence`
- `tests/test_benchmark.py::test_benchmark_runner_empirical_comparisons`
- `tests/test_benchmark.py::test_benchmark_vignettes_cross_policy_coverage`
- `tests/test_benchmark.py::test_empirical_harness_standalone_execution`
- `tests/test_api.py::test_benchmark_endpoint`

## Tasks 6 & 8 — Guard Tests and Full Suite

The three report guards each failed first with “Missing v113 delivery report.” The suite used a fresh scratch SQLite database, a generated test secret, proxies unset, UMLS and remote model egress disabled, and offline model asset loading.

```powershell
python -m pytest tests/ -q -rA --tb=line --show-capture=no -p no:cacheprovider --basetemp $t
```

**649 collected, 643 passed, 5 failed, 1 skipped, 0 errors.** Wall time: 298.04 s. The suite ran once. All five BENCH and nine v1 regression tests passed. The live Ollama runtime test was skipped because the model endpoint was unavailable.

### Failing and erroring tests

- FAILED tests/test_frontend_js_syntax.py::test_app_js_syntax_validity
- FAILED tests/test_frontend_js_syntax.py::test_app_js_syntax_gate_catches_broken_syntax
- FAILED tests/test_v113_report_corrections.py::test_v113_report_states_suite_outcome
- FAILED tests/test_v113_report_corrections.py::test_v113_report_cites_report_commit
- FAILED tests/test_v113_report_corrections.py::test_v113_report_states_final_ci

### Guard pass-after

All three v113 report guards passed after the report citation and CI lookup were recorded.

## Final CI

- Baseline `4d899840958f2a2e5256ae06e7ee2510b4abbecf` Run 46780350043 CarePolicyGuard Enterprise CI/CD completed success
- Implementation `e77ba33ab8e366cd3eb12f7a82e72c62823498ee` No runs.
- Report `fd926bb1450f7c60685617d7c9480020122d31ab` No runs.
