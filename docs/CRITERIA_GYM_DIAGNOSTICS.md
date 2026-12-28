# Criteria-Gym Controlled Diagnostics (Post-Hoc, Non-Frozen)

> **Label:** `diagnostic/post-hoc`, `non-frozen`, synthetic data only (`ENABLE_REMOTE_LLM_EGRESS=false`, `tau=0.858`). No threshold tuning, no concept-map additions from test failures, no code changes.

## 1. Summary Table (`dev120` + `PriorAuthBench exact-36`)

| Experiment | Subset (`n`) | Concordance | Coverage | Selective Accuracy | FA | FD | Deferrals (Breakdown) | Latency (`p50` / `p95`) |
|---|---|---|---|---|---|---|---|---|
| **Exp 1: Budget only** (`16 calls / 180s`, `qwen2.5:3b`, `verifier=on`)* | `dev120` (`120`) | `2/120` | `4/120` | `2/4 (50.0%)` | `2/60` | `0/60` | `116/120` (`insufficient_evidence`: `113`, `tau_gate`: `3`) | `31.72s` / `65.71s` |
| **Exp 2: Exact-policy only** (committed artifact, no re-run) | `PriorAuthBench exact-36` (`36`) | `16/36` | `18/36` | `16/18 (88.9%)` | `3/8` (`pend-app`: `3/8`) | `1/20` | `18/36` (`not_recorded`) | `67.98s` / `81.73s` |
| **Exp 3: Gate ablation** (`verifier=off`, research only, `qwen2.5:3b`, `8/60s`) | `dev120` (`120`) | `2/120` | `4/120` | `2/4 (50.0%)` | `2/60` | `0/60` | `116/120` (`insufficient_evidence`: `58`, `budget_exhausted`: `55`, `tau_gate`: `3`) | `63.73s` / `65.06s` |
| **Exp 4: Stronger local model** (`qwen2.5:14b`, `verifier=on`, `8/60s`) | `dev120` (`120`) | `2/120` | `4/120` | `2/4 (50.0%)` | `2/60` | `0/60` | `116/120` (`insufficient_evidence`: `60`, `budget_exhausted`: `56`) | `63.84s` / `65.37s` |

*\*Exp 1 caveat: local Ollama stopped partway through (`WinError 10061` connection refused on later cases).*

## 2. Failure Classification (Exp 5, No Fixes)

- **`criteria-gym dev120` (`116` deferrals, `2` FA):**
  - Deferrals: `extraction/mapping` = `58`, `budget` = `55`, `evaluator` = `3`.
  - False approvals (`2/60`): `pcd-444352-u`, `pcd-444352-au` (`LCD-OSTOMY`).
- **`PriorAuthBench` (`50` deferrals, `3` FA):**
  - Deferrals: `label (gold=DEFERRED_TO_HUMAN)` = `14`, `evaluator/budget/extraction (not_recorded)` = `36`.
  - False approvals (`3/14`): `PA-CARD-0076` (`NCD-20.33`), `PA-CARD-0091` (`NCD-220.13`), `PA-CARD-0093` (`NCD-20.4`).

## 3. Conclusion

Neither relaxing the budget (`16 calls / 180s`), disabling the verifier (`verifier=off`), nor upgrading to `qwen2.5:14b` changes `dev120` coverage (`4/120`) or concordance (`2/120`). The bottleneck is `extraction/mapping` on `partc_docs`'s structured JSON `doc_facts` notes versus CPG's narrative-EHR deterministic/concept-map layer.

## 4. Artifacts
- `app/data/benchmarks/criteria_gym_dev120_diag_budget16_180s.json`
- `app/data/benchmarks/criteria_gym_dev120_diag_verifier_off.json`
- `app/data/benchmarks/criteria_gym_dev120_diag_qwen14b.json`
