# Pre-Registration: Paired Verifier Ablation (Task 2)

- **Date:** 2026-12-24
- **Repo / Head:** `E:\Class\GitHub\CarePolicyGuard-frozen` (`663254125a159e1d12830ab55f3b8824d7ef16f3` + Task 1 instrumentation)
- **Dataset:** `84`-case project-authored synthetic dev vignettes (`app/data/policies_extended/dev_vignettes_extended.json`), keeping the frozen 78-case external set as a one-shot primary endpoint.
- **Arms:**
  - **Arm A (`--verifier on`):** Current pipeline with `AdversarialVerificationAgent` + `SemanticSupportChecker` enabled.
  - **Arm B (`--verifier off`):** Bypasses `SemanticSupportChecker.audit_assessment_semantics` + span disqualification, omission/discordance audits, and debate loop (`docs/VERIFIER_ABLATION.md`). Gate A exact-span grounding remains ON in both arms.
- **Fixed Parameters:** `qwen2.5:3b` (`357c53fb659c`), `tau = 0.858`, merged concept map (`12 committed + 119 drafts`), budget `8 calls / 60s`, `ENABLE_REMOTE_LLM_EGRESS=false`, warmed before timed runs.
- **Stopping Rule:** One run per arm to separate output files (`verifier_on_dev84_run.json`, `verifier_off_dev84_run.json`).
