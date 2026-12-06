# CarePolicyGuard v132 Delivery Report — Complete Human Review UI + Retrieval/Tau Hardening Pass

- Baseline head: `3232583759ea11cdabaa30afb1c869af1628c1fd`
- Implementation commit: `086d78f7554b5c1b3c0e94b985cac60596079761`
- Report commit: `bbdb826f66dc79cb9959b140aa60f88fe696915d`

## Defects, Fixes, and Open Limits

- **Runtime Concept Proposal In-Memory Loss & Missing UI Surfaces Fixed (`086d78f`)**:
  - *Defect*: `ConceptReviewQueue` in `app/core/concept_map.py` stored runtime unmapped synonymy proposals in memory only (`_QUEUE`), web-accepted terms did not persist across restarts, and the v131 web UI covered only 3 of the 7 review surfaces.
  - *Fix*: Added atomic disk persistence (`runtime_concept_proposals.json`, `accepted_concept_terms.json`) with deduplication and `ConceptMap.reload_accepted_terms()` across restarts; extended `app/services/human_review_service.py`, `app/api/admin_routes.py`, `app/static/index.html`, and `app/static/js/app.js` to all 7 tabs with live counts and linked-case re-evaluation (`POST /api/v1/admin/review/re-evaluate/{case_id}`).
- **Retrieval Rerank Regression Fixed (`086d78f`)**:
  - *Defect*: `PolicyShortlistService.compute_shortlist()` sorted by `reranked_score` (`0.85 + 0.30 * coverage_ratio`) and weighted hand-tuned PRA heuristics heavily, dropping `-NEG` cases from `78/84` (`bm25_sapbert_rrf`) to `68/84`.
  - *Fix*: Anchored `unified_score` primarily to `HybridPolicyRetriever` (`0.75 * s1 + 0.15 * rrf_norm + 0.10 * min(1.0, s2)`) and sorted primarily by `unified_score`, preserving `reranked_score` and `coverage_ratio` as diagnostic fields. `rrf_plus_rerank` improved from `68/84 (81.0%)` to `78/84 (92.9%)` top-1, matching `bm25_sapbert_rrf`.
- **Browser Verification & Local Docker Limits (`BLOCKED` Locally)**:
  - Live Chrome DevTools browser click-through on the 7-tab UI was **BLOCKED** locally because `chrome_devtools` MCP tools are unavailable in this session; **the UI is NOT claimed browser-verified**. API-level RBAC, 7-tab listing, runtime persistence/reload, linked-case re-evaluation, disambiguation, FAIL/NO_DOCUMENT blocking, batch dry-run/apply, and overwrite refusal were verified via `TestClient` on isolated scratch queues (`tests/test_v132_review_rag_tau.py`, `tests/test_v131_rag_tau_umls_review.py`). Local Docker daemon is **BLOCKED** locally (CI `Docker Build & Health Verification` verified).
- **Synthetic / Dev Scope & Pending Queues**:
  - **No held-out v2** was opened, run, or tuned. All calibration, retrieval ablation, and benchmark results (`56/84 = 66.67%` Agentic vs `37/84 = 44.05%` Deterministic; `qwen2.5:3b (local Ollama)`) are **dev-derived, not independently validated** and not clinical validation. `126` concept drafts + `183` policy records (`309` packets in `app/data/agent_review_v115.json`, `0` human decisions), `CRIT-CCTA-01-TECH` (`FAIL`), six v114 criteria, legal review, Route B validation, real-notes validation, and secret rotation decisions remain open. **There is no production-readiness finding.**

## Web Human-Review UI (7 Tabs)

All 7 authenticated Admin/Auditor review tabs are wired in `app/services/human_review_service.py`, `app/api/admin_routes.py`, `app/static/index.html`, and `app/static/js/app.js`:

1. `concept` — Concept drafts (`126`)
2. `runtime_concepts` — Runtime concept proposals (`runtime_concept_proposals.json`, deduplicated)
3. `policy` — Policy criteria (`183`, duplicate CPAP disambiguated by `policy_id + criterion_code`)
4. `agent_packets` — Agent packets (`309`)
5. `deferred_cases` — Deferred cases / human sign-off (`DeferralQueueRecord`)
6. `override_requests` — Override requests / sign-offs (`AdjudicationLog`)
7. `audit_history` — Audit history (`CredentialingAuditLog` + `agent_review_batch_audit.json`)

## Runtime Concept Persistence & Restart Proof

- `ConceptReviewQueue.submit_unmapped_proposal()` deduplicates on `(case_id, criterion_code, criterion_term, proposed_span)` and writes atomically to `runtime_concept_proposals.json`.
- `ConceptReviewQueue.resolve_item()` on `ACCEPT` persists the accepted equivalence to `accepted_concept_terms.json` via `ConceptMap.persist_accepted_term()`.
- `get_concept_map(reload=True)` reloads `accepted_concept_terms.json` into the deciding map (`EQUIVALENCE_CONFIRMED`), verified in `test_runtime_concept_persistence_reload_and_all_seven_review_tabs`; `POST /api/v1/admin/review/re-evaluate/{case_id}` re-runs adjudication after acceptance, while `REJECT` leaves the case deferred.

## Retrieval Rerank Decision & Ablation

Measured on `dev_vignettes_extended.json` (84 synthetic dev vignettes, policy not given; 25 per-case rank deltas):

| Mode | Top-1 | Top-3 | Top-5 | Mean Latency (ms) |
| --- | --- | --- | --- | --- |
| `bm25_only` | `77/84` (`91.7%`) | `84/84` (`100.0%`) | `84/84` (`100.0%`) | `332.2` |
| `sapbert_only` | `64/84` (`76.2%`) | `80/84` (`95.2%`) | `82/84` (`97.6%`) | `521.6` |
| `bm25_sapbert_rrf` | `78/84` (`92.9%`) | `84/84` (`100.0%`) | `84/84` (`100.0%`) | `605.1` |
| `rrf_plus_rerank` (`PolicyShortlistService`, v132) | `78/84` (`92.9%`) | `82/84` (`97.6%`) | `82/84` (`97.6%`) | `644.4` |

## Tau Calibration Hardening

- **Expanded Dev Dataset (`n = 102`)**: Combined `18` BENCH/v1 dev scores + `84` deterministic `DeclarativePolicyEngine` evaluations on `dev_vignettes_extended.json` (`app/core/tau_value_model.py`, `app/data/tau_value_model_v131.json`, version `v132-value-tau-1.1`, hash `95ce4f2019d9b38a...`).
- **Results (`dev-derived, not independently validated`, No held-out v2)**:
  - Default CUU parameters (`B_correct=1.0`, `C_FA=10.0`, `C_FD=2.0`, `C_defer=0.25`): `p* = 0.8864`, `derived_tau = 0.9267`.
  - 3-fold OOF Platt ECE: `0.1392` (95% CI `[0.1015, 0.2122]`) vs uncalibrated sufficiency score ECE `0.3237`.
  - Dev evaluation: `0` false approvals (`FA=0`), `0` false denials (`FD=0`); bootstrap 95% CI coverage `[0.1569, 0.3333]`. Any candidate with dev `FA > 0` is rejected by the hard safety constraint.

## Queue Invariance

- `app/data/agent_review_v115.json`: `309` packets (`126` concept, `183` policy, `0` human decisions). Real queues were never mutated.

## Evidence Table

| Claim | Source Artifact / File | Commit / Head | Test or CI Run ID | Dataset Label & Provenance | Limitation |
| --- | --- | --- | --- | --- | --- |
| 7-tab UI & runtime concept persistence/reload | `app/core/concept_map.py`, `app/services/human_review_service.py`, `app/api/admin_routes.py` | `086d78f` | `test_runtime_concept_persistence_reload_and_all_seven_review_tabs` | Scratch copy of real queues | Live browser click-through `BLOCKED` locally |
| Retrieval rerank regression fixed (`78/84` top-1) | `app/services/policy_shortlist_service.py`, `app/data/benchmarks/rag_v131_ablation.json` | `086d78f` | `scripts/run_v131_rag_ablation.py`, `test_shortlist_rrf_authority_does_not_regress_on_neg_vignettes` | 84 synthetic dev vignettes | Synthetic dev only |
| Tau calibration hardened (`n=102`, `0.9267`, `FA=0`) | `app/core/tau_value_model.py`, `app/data/tau_value_model_v131.json` | `086d78f` | `test_tau_hardened_expanded_dev_calibration_and_bootstrap_cis` | `18` BENCH/v1 + `84` synthetic dev vignettes | Dev-derived, not independently validated |

## Test and Coverage Verification

```powershell
python -m pytest tests/ -v --tb=line --show-capture=no -p no:cacheprovider --cov=app --cov-report=term --cov-fail-under=77
```

- **767 collected, 763 passed, 3 failed, 1 skipped, 0 errors.** Wall time: `832.78 s` (`0:13:52`). Full-suite coverage: **80.34%** (floor: **77%**). Collection arithmetic: `761` baseline + `3` behaviour tests (`tests/test_v132_review_rag_tau.py`) + `3` report guards (`tests/test_v132_report_corrections.py`) = `767`.
- Ruff (`app/core`, `app/schemas`, `app/services/human_review_service.py`, `app/services/policy_shortlist_service.py`, `tests/test_v132_*.py`), `node --check app/static/js/app.js`, and `yaml.safe_load` (`docker-compose.yml`, `.github/workflows/ci.yml`): **All checks passed**.

### Failing and erroring tests

- FAILED tests/test_v132_report_corrections.py::test_v132_report_states_ui_rerank_tau_and_limits
- FAILED tests/test_v132_report_corrections.py::test_v132_report_cites_report_commit
- FAILED tests/test_v132_report_corrections.py::test_v132_report_states_suite_and_ci_outcome

### Guard pass-after

All three v132 report guards in `tests/test_v132_report_corrections.py` passed after creating and finalizing this report.

## Final CI

- Baseline `3232583759ea11cdabaa30afb1c869af1628c1fd` Run 47592373827 CarePolicyGuard Enterprise CI/CD completed success (jobs: `145901461575`, `145901461896`, `145901461917`, `145901461947`, `145903894543` all completed success)
- Implementation `086d78f7554b5c1b3c0e94b985cac60596079761` No runs.
- Report `bbdb826f66dc79cb9959b140aa60f88fe696915d` Run 47603135041 CarePolicyGuard Enterprise CI/CD completed success (jobs: `145935687837`, `145935688054`, `145935688071`, `145935688097`, `145937841638` all completed success)
