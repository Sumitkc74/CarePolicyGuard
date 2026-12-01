# CarePolicyGuard v112 Delivery Report — Combined Objection and Defense

- Starting head: `6732f50eda6d190e91ab265c8a9ebc8eeb6e61f8`
- Pre-change benchmark commit: `02149d798c5bc7829246237596983d851eef315e`
- Report commit: `1a0335ce90332a680ede61d4bec8b5dc1cb781f9`
- Gate decision: **STOP at Task 1**

---

## Anything That Did Not Hold / BLOCKED (Stated First)

- **Timing gate failed.** The proposed combined request projects to **73,084.04 ms** for both KYPHO criterion rounds under favorable assumptions. The unchanged v84 test failed live with **61,869.07 ms** already charged after three calls.
- **Fresh prompt processing dominated on this host.** Ollama spent **33,163.11 ms** processing the two prompts and **5,955.65 ms** generating their outputs. Cached diagnostic replays explain why the model can generate quickly even when a fresh request takes much longer.
- The trial stopped at Task 1. There was no implementation, no new test code, no post-change measurement, and no full suite. The clean baseline target test and collection check were the only pytest runs used as evidence.

## Task 1 — Clean Baseline and Live Setup

Git fetch completed using the Windows certificate store. A separate clean checkout at `6732f50eda6d190e91ab265c8a9ebc8eeb6e61f8` collected **638 tests** in 19.76 s. It excluded the held-out v2 file. The original workspace retained the uncommitted v110 onboarding edit and test and the v111 judge, pipeline, tests, and report.

Both Ollama model listings confirmed local `qwen2.5:3b`. The inherited UMLS configuration returned HTTP 401 and was removed from each live process. The user-level Windows variable was absent. The repository `.env` credential returned HTTP 200 against the pinned UMLS release and was used for every reported live run. Each run used a scratch database.

All adjudication data below comes from the **84 synthetic development vignettes** at the starting head. The two-case probe warmed the model immediately before each case. Warm-up took **8,559.42 ms** for KYPHO, including model load, and **127.37 ms** for CATARACT. The cached diagnostic replay group warmed in **130.68 ms**.

| Dev case | Criterion | Judge method | Charged ms | Input tokens | Output tokens |
| --- | --- | --- | ---: | ---: | ---: |
| DEV-LCD-KYPHO-APP | CRIT-KYPHO-01 | `judge_criterion_sync` | 17,674.09 | 673 | 64 |
| | CRIT-KYPHO-01 | `generate_adversarial_counter_reading_sync` | 20,974.29 | 792 | 118 |
| | CRIT-KYPHO-01 | `generate_defense_sync` | 23,630.54 | 875 | 163 |
| | Case | `review_case_deferral_sync` | 0.00 | | |
| | **DEFERRED_TO_HUMAN** | **Total, 3 transport calls** | **62,278.92** | | |
| DEV-NCD-CATARACT-APP | CRIT-CAT-01 | `judge_criterion_sync` | 17,757.39 | 686 | 72 |
| | CRIT-CAT-01 | `generate_adversarial_counter_reading_sync` | 22,508.59 | 816 | 156 |
| | CRIT-CAT-01 | `generate_defense_sync` | 27,041.17 | 922 | 268 |
| | Case | `review_case_deferral_sync` | 0.00 | | |
| | **DEFERRED_TO_HUMAN** | **Total, 3 transport calls** | **67,307.15** | | |

The zero-ms rows are budget refusals before transport. Neither case called advocacy or equivalence. The pipeline calls the adversarial and defense methods directly on this path.

### Standalone v84 Fail-First

`tests/test_v84_concession_defense.py::test_v84_target_cases_rescue_kypho_and_cataract` failed in **84.52 s** at `tests/test_v84_concession_defense.py:425`. Ollama reported a **4.07 s** warm-up request. KYPHO reached **61,869.07 ms** in three judge requests. The assertion stopped the test before CATARACT.

> AssertionError: DEV-LCD-KYPHO-APP must adjudicate to APPROVED, got: AdjudicationDecision.DEFERRED_TO_HUMAN (Operational budget exhausted: Execution bounds reached; case deferred to human review.)

### Prefill and Generation Gate

The standalone KYPHO run used the unchanged OpenAI-compatible Ollama route. The server recorded these phases on the same synthetic dev case at the starting head.

| CRIT-KYPHO-01 request | Fresh prompt tokens | Prefill ms | Output tokens | Generation ms | Server wall time |
| --- | ---: | ---: | ---: | ---: | ---: |
| Criterion judgment | 649 | 13,570.19 | 64 | 1,336.55 | 14.95 s |
| Objection | 766 | 15,679.63 | 118 | 2,486.70 | 18.23 s |
| Defense | 849 | 17,483.48 | 163 | 3,468.95 | 21.02 s |

Prefill accounted for **84.8%** of the measured prefill-plus-generation time across the objection and defense. The full prompts contained roughly 800–900 tokens in the two-case probe. The narrative was only one part of each prompt. Separate native-API diagnostic replays reused cached prefixes and completed in 2.58–3.93 s with 20.51–24.98 ms of prefill. Two replay output lengths differed from the original calls, so these replays serve as timing diagnostics.

For the gate, assume the combined prompt costs just the shorter measured prefill, and generating both halves costs the sum already measured. The estimate also excludes client and other overhead.

- One combined round: `15,679.63 + 2,486.70 + 3,468.95 = 21,635.28 ms`.
- One criterion judgment: `13,570.19 + 1,336.55 = 14,906.74 ms`.
- Two judgments and two combined rounds: `2 × (14,906.74 + 21,635.28) = 73,084.04 ms`.
- Substituting the v111 reference's faster **21,165.00 ms** for both criterion judgments still gives **64,435.56 ms**.

The proposed transport change cannot reliably fit the measured KYPHO workload within the frozen 60 s budget on this host. The estimate also exceeds the 40 s target. The design stopped at Task 1 with the installed model and thresholds preserved.

### Pre-Change Dev Benchmark

The unchanged runner used `scripts/run_agentic_v59_three_mode_measurement.py --vignettes app/data/policies_extended/dev_vignettes_extended.json` with an isolated scratch SQLite database. The initial warm-up took **337.26 ms**. The JSON labels its database with the runner's hardcoded default name.

Baseline artifact: [agentic_v112_pre_6732f50_three_mode_run.json](../app/data/benchmarks/agentic_v112_pre_6732f50_three_mode_run.json). All four arms ran on the **84 synthetic dev vignettes** at `6732f50eda6d190e91ab265c8a9ebc8eeb6e61f8` with live UMLS and no baseline reuse.

| Mode | Concordant / 84 | False approvals | False denials | Deferrals | Arm wall time (s) | Cases over 60 s wall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Deterministic | 37 | 0 | 2 | 45 | 6.25 | 0 |
| Declarative, committed map | 39 | 0 | 0 | 45 | 1,689.40 | 0 |
| Declarative, merged map | 48 | 0 | 0 | 36 | 615.38 | 0 |
| Agentic, merged map | 56 | 0 | 0 | 28 | 2,466.53 | 31 |

The agentic arm recorded **107 runner-reported judge calls** against the planned bound of 108, **16,744.24 ms mean recorded judge latency**, and **3 operational budget halts**. The over-60-second wall count was calculated from the per-case times in the artifact.

---

## Final CI

The stop-gate delivery contains local artifact and documentation commits. Task 8 did not run.
