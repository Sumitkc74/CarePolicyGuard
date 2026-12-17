# CarePolicyGuard v141 Delivery Report — Re-benchmark All-CMS Catalog

**Status:** Engineering pass complete (not final completion; project is not declared finished).  
**There is no production-readiness finding.**

- Base head (`origin/main`): `3e809eb` (benchmark `agentic_v140_three_mode_run.json` executed at `cd0b86024b3b532fbdbd05c9f8413e8ed605343c`)

---

## Defects & Blockers (First)

- **No new defects found in v141 benchmark execution.** All `84` cases across all 4 modes completed with `0` null `calibrated_confidence` entries, `FA = 0` in Declarative and Agentic modes, and `FD = 0` in Declarative and Agentic modes (`FD = 1` in Deterministic mode).
- **Local-only delivery:** Per standing rule, changes are not pushed to `origin/main` without Sumit's explicit say-so.

---

## All-CMS Catalog Three-Mode Benchmark (`agentic_v140_three_mode_run.json`)

Executed against local Ollama `qwen2.5:3b` (`8 calls / 60s` budget, `ENABLE_REMOTE_LLM_EGRESS=false`, operative `tau = 0.858` provisional).  
**Dataset:** `84` project-authored synthetic development vignettes (not held-out, not clinical validation).  
**Caveat:** Do not compare headline numbers to v139 (`55/84`) as a same-set improvement: `12 dev cases are new policies` and `8 criteria changed semantics` in the all-CMS catalog (`60/60` CMS policies, `183` accepted / `0` blocked).

| Mode | Concordant | FA | FD | Deferrals | Null `calibrated_confidence` |
| :--- | :--- | ---: | ---: | ---: | ---: |
| Deterministic (12 concepts) | `41/84 (48.8%)` | `0` | `1` | `42` | `0` |
| Declarative (12 concepts) | `37/84 (44.0%)` | `0` | `0` | `47` | `0` |
| Declarative (131 concepts) | `47/84 (56.0%)` | `0` | `0` | `37` | `0` |
| Agentic (131 concepts) | `59/84 (70.2%)` | `0` | `0` | `25` | `0` |

---

## Tau Sweep (`0.65`–`0.95`, step `0.01`, Stored Agentic Scores)

- Across `tau = 0.65` to `0.95` on the `84` stored agentic scores, performance is flat at `59/84` concordant, `FA = 0`, `FD = 0`, `25` deferrals, utility `52.75` CUU (`correct +1.0, FA -10.0, FD -2.0, defer -0.25`).
- Operative `tau = 0.858` remains **provisional** (synthetic dev-derived, not independently validated).

---

## Verification Summary

- **v141 tests (`tests/test_v141_all_cms_benchmark.py`, `tests/test_v141_report_corrections.py`):** `5 passed`.
- **Full suite (`cd0b860`):** Scratch DB, all proxy vars unset including `NO_PROXY`, `ENABLE_REMOTE_LLM_EGRESS=false`, `--cov-fail-under=77` (77% coverage floor) -> **`804` collected: `801 passed, 2 failed, 1 skipped`, `80.51%` coverage** (`13696` statements, `2669` missed). Those `2` failures (`test_v125_release_readiness.py::test_health_endpoints_return_healthy_and_frozen_tau` and `test_v138_tau_and_logging.py::test_v138_benchmark_logging_and_queue_invariance`) are now fixed in `3e809eb`.
