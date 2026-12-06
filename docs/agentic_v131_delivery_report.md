# CarePolicyGuard v131 Delivery Report — Grounded RAG Completion + Value-Oriented Tau + Web Review Pass

- Baseline head: `68aef368ac76d9b6aca72c2001cf192d8988eeec`
- Implementation commit: `2b93c19af1761f72e1b021afe7c6ca9b3958d99d`
- Report commit: `978af6203c2c9de1986bd4d1c7887f96a51ac04d`

## Defects, Fixes, and Open Limits

- **Grounded RAG Prompting, Citation Fail-Closed, & Vector Store Integrity Fixed (`2b93c19`)**:
  - *Defect*: Normal `policy_id` path in `app/agents/pipeline.py` recorded metadata only without retrieving grounded policy chunks; `policy_chunks_sapbert_meta.json` lacked content/manifest SHA-256 hashes (and had 242 vs 243 current chunks); proposer/judge prompts did not enforce retrieved `chunk_id` citations.
  - *Fix*: Added `validate_vector_store()` and `retrieve_grounded_chunks()` in `app/services/hybrid_retriever.py`, deterministic `content_sha256` + `manifest_sha256` in `scripts/build_dense_vector_store.py` (rebuilt `243 x 768` store), `format_retrieved_chunks_for_prompt()` + `validate_grounded_citations()` in `app/services/grounded_rag.py` (uncited/unknown chunk IDs fail closed), and wired grounded chunks into `app/agents/llm_proposer.py`, `app/core/llm_judge.py`, and `app/agents/pipeline.py` (DB criteria remain authoritative).
- **Operative Tau Replaced with Explicit Value Model (`2b93c19`)**:
  - *Defect*: `ABSTENTION_THRESHOLD` was a bare `0.85` constant without explicit utility costs or dev calibration.
  - *Fix*: Implemented `app/core/tau_value_model.py` and wired into `app/core/config.py` (`TAU_BENEFIT_CORRECT=1.0`, `TAU_COST_FALSE_APPROVAL=10.0`, `TAU_COST_FALSE_DENIAL=2.0`, `TAU_COST_DEFERRAL=0.25` CUU; `TAU_EMERGENCY_FALLBACK=0.85` explicitly labelled for derivation failure only).
- **Web Human-Review UI Added (`2b93c19`)**:
  - *Gap*: Queue review was CLI-only.
  - *Fix*: Added `app/services/human_review_service.py`, `/api/v1/admin/review/{queues,detail,decide,batch-approve}` in `app/api/admin_routes.py`, and `#review-view` in `app/static/index.html` + `app/static/js/app.js` reusing CLI guards (`review_concept_queue.py`, `review_policy_queue.py`, `agent_review_queue.py`).
- **Browser Verification & Local Docker Limits (`BLOCKED` Locally)**:
  - Live Chrome DevTools browser click-through was **BLOCKED** locally because the `chrome_devtools` MCP server/tools are unavailable in this session; full API-level RBAC, disambiguation, FAIL/NO_DOCUMENT blocking, batch dry-run/apply, overwrite refusal, and audit-log checks were verified via `TestClient` on isolated scratch queues (`tests/test_v131_rag_tau_umls_review.py`). Local Docker daemon is **BLOCKED** locally (CI `Docker Build & Health Verification` job verified).
- **Synthetic / Dev Scope & Pending Queues**:
  - **No held-out v2** was opened, run, or tuned. All calibration, retrieval ablation, and benchmark results (`56/84 = 66.67%` Agentic vs `37/84 = 44.05%` Deterministic; `qwen2.5:3b (local Ollama)`) are **dev-derived, not independently validated** and not clinical validation. `126` concept + `183` policy records (`309` packets in `app/data/agent_review_v115.json`, `0` human decisions), `CRIT-CCTA-01-TECH` (`FAIL`), six v114 criteria, legal review, Route B validation, real-notes validation, and secret rotation decisions remain open. **There is no production-readiness finding.**

## RAG Steps 1-8

| Step | Requirement | Code / Artifact Evidence | Status |
| --- | --- | --- | --- |
| 1 | Query/note -> local offline SapBERT embedding (fail-closed) | `app/services/hybrid_retriever.py::_get_sapbert_model`, `DenseSemanticRetriever._embed_text`, `retrieve_grounded_chunks` | **VERIFIED** |
| 2 | Vector cosine + BM25 -> RRF -> criteria-coverage rerank -> top-N with provenance | `app/services/hybrid_retriever.py::retrieve_grounded_chunks` (`chunk_id`, `policy_id`, `section`, `bm25_score`, `dense_score`, `rrf_score`, `rerank_score`) | **VERIFIED** |
| 3 | Proposer/judge prompt with note + criteria + ID-labelled top-N chunks | `app/services/grounded_rag.py::format_retrieved_chunks_for_prompt`, `app/agents/llm_proposer.py::build_prompt`, `app/core/llm_judge.py::build_criterion_prompt` | **VERIFIED** |
| 4 | LLM cites chunk IDs + verbatim note spans; uncited/unknown fail closed | `app/services/grounded_rag.py::validate_grounded_citations`, `GATE_RAG_CITATION`, `FAIL_CLOSED_*` | **VERIFIED** |
| 5 | Normal policy-ID path uses retrieved context; AUTO keeps routing; DB criteria authoritative | `app/agents/pipeline.py` (`policy_id != "AUTO"` calls `retrieve_grounded_chunks`) | **VERIFIED** |
| 6 | Deterministic vector-store validation/rebuild (count, IDs, model, dim, hashes) | `scripts/build_dense_vector_store.py`, `app/services/hybrid_retriever.py::validate_vector_store` (`243 x 768`, `manifest_sha256`) | **VERIFIED** |
| 7 | Retrieval-only ablation on 84 dev vignettes (policy not given) | `scripts/run_v131_rag_ablation.py`, `app/data/benchmarks/rag_v131_ablation.json` | **VERIFIED** |
| 8 | BENCH/v1 & deterministic dev decisions do not regress; zero new FA/FD | Full pytest suite `757 passed` (excluding 3 pre-report guards) | **VERIFIED** |

## Retrieval Ablation

Measured on `dev_vignettes_extended.json` (84 synthetic dev vignettes, policy not given; baseline reference `68/84` top-1, `82/84` top-3; 32 per-case rank deltas):

| Mode | Top-1 | Top-3 | Top-5 | Mean Latency (ms) |
| --- | --- | --- | --- | --- |
| `bm25_only` | `77/84` (`91.7%`) | `84/84` (`100.0%`) | `84/84` (`100.0%`) | `273.9` |
| `sapbert_only` | `64/84` (`76.2%`) | `80/84` (`95.2%`) | `82/84` (`97.6%`) | `662.6` |
| `bm25_sapbert_rrf` | `78/84` (`92.9%`) | `84/84` (`100.0%`) | `84/84` (`100.0%`) | `964.7` |
| `rrf_plus_rerank` (`PolicyShortlistService`) | `68/84` (`81.0%`) | `82/84` (`97.6%`) | `82/84` (`97.6%`) | `1067.8` |

## Value-Oriented Tau

- **CUU Parameters & Provenance** (`app/core/config.py`, `app/core/tau_value_model.py`, `app/data/tau_value_model_v131.json`, hash `25d24137f1adb005...`, version `v131-value-tau-1.0`):
  - `TAU_BENEFIT_CORRECT = +1.0 CUU`, `TAU_COST_FALSE_APPROVAL = -10.0 CUU`, `TAU_COST_FALSE_DENIAL = -2.0 CUU`, `TAU_COST_DEFERRAL = -0.25 CUU`.
  - Formula: `p* = (C_FA - C_defer) / (B_correct + C_FA) = (10.0 - 0.25) / (1.0 + 10.0) = 0.8864`.
- **Dev Calibration & Sensitivity**:
  - 3-fold out-of-fold Platt calibration (`a=31.763879, b=-25.197948`) reduces ECE from `0.29` (uncalibrated sufficiency score, not a probability) to `0.0919` (OOF Platt probability).
  - Derived `tau = 0.858` (dev coverage `0.5556`, deferral `0.4444`, `0` dev false approvals, `0` dev false denials; bootstrap 95% CI coverage `[0.3333, 0.7778]`, FA `[0, 0]`). Any candidate with dev `FA > 0` is rejected by the hard safety constraint.
  - **Label**: `dev-derived, not independently validated`; No held-out v2 used.

## Concept Map vs UMLS

Measured via `scripts/measure_v131_concept_vs_umls.py` (`app/data/benchmarks/concept_vs_umls_v131.json`) on 24 dev/queue pairs (terms only, UMLS key from gitignored `.env`, never printed or logged):
- **Order preserved**: `exact` -> `committed_concept_map` -> `umls_cui` -> `judge` -> `unproven`.
- **Counts & Mean Latency**: `exact = 15` (`0.001 ms`), `committed_concept_map = 5` (`0.038 ms`), `umls_cui = 0` (`api_calls=5`, `lookups_resolved=2/5`, `equivalence_confirmed_by_cui=0/4`), `unproven = 4` (`883.902 ms`).
- **Role boundary**: UMLS synonyms are lexical/ontological evidence only, never auto-attested policy equivalence; new equivalences route to the human queue. The committed ConceptMap cannot shrink to UMLS cache alone without losing offline determinism, reproducibility, and policy-specific attestation.

## Web Human-Review UI

- Authenticated Admin/Auditor surface (`#review-view` in `app/static/index.html`, `app/static/js/app.js`, `app/api/admin_routes.py`, `app/services/human_review_service.py`) reusing CLI guards (`review_concept_queue.py`, `review_policy_queue.py`, `agent_review_queue.py`):
  - Tabs: Concept (`126`), Policy (`183`), Agent Packets (`309`), with status/risk/recommendation/policy/flag/search filters.
  - Detail view, mandatory notes, explicit confirm + rationale for overwrite, reviewer identity from authenticated user, duplicate CPAP disambiguation (`policy_id + criterion_code`), `FAIL`/`NO_DOCUMENT` approval blocked, LOW `ACCEPT_CANDIDATE` batch dry-run & atomic apply, and DB audit log entry per decision.

## Queue Invariance

- `app/data/agent_review_v115.json`: `309` packets (`126` concept, `183` policy, `0` human decisions). Real queues were never mutated.

## Evidence Table

| Claim | Source Artifact / File | Commit / Head | Test or CI Run ID | Dataset Label & Provenance | Limitation |
| --- | --- | --- | --- | --- | --- |
| Grounded RAG store & citation fail-closed | `app/services/hybrid_retriever.py`, `app/services/grounded_rag.py` | `2b93c19` | `test_vector_store_validates_and_fails_closed_on_stale_store`, `test_grounded_rag_prompt_and_citation_validation_fail_closed` | 243 policy chunks (`policy_chunks_sapbert.npz`) | Local SapBERT offline |
| Retrieval ablation (`78/84` RRF vs `68/84` shortlist) | `app/data/benchmarks/rag_v131_ablation.json` | `2b93c19` | `scripts/run_v131_rag_ablation.py` | 84 synthetic dev vignettes (policy not given) | Synthetic dev only |
| Value-oriented tau (`0.858`, OOF ECE `0.0919`) | `app/core/tau_value_model.py`, `app/data/tau_value_model_v131.json` | `2b93c19` | `test_tau_value_model_derives_from_costs_and_recomputes` | Synthetic/author-labelled dev scores (`n=18`) | Dev-derived, not independently validated |
| Concept map vs UMLS measurement | `app/data/benchmarks/concept_vs_umls_v131.json` | `2b93c19` | `scripts/measure_v131_concept_vs_umls.py` | 24 dev/queue term pairs | Terms-only; live UMLS latency ~884 ms |
| Web human-review API & guards | `app/services/human_review_service.py`, `app/api/admin_routes.py` | `2b93c19` | `test_web_review_api_rbac_disambiguation_decisions_and_batch` | Scratch copy of real queues | Browser click-through `BLOCKED` locally (`chrome_devtools` MCP unavailable) |

## Test and Coverage Verification

```powershell
python -m pytest tests/ -v --tb=line --show-capture=no -p no:cacheprovider --cov=app --cov-report=term --cov-fail-under=77
```

- **761 collected, 757 passed, 3 failed, 1 skipped, 0 errors.** Wall time: `1015.65 s` (`0:16:55`). Full-suite coverage: **80.27%** (floor: **77%**). Collection arithmetic: `752` baseline + `6` behaviour tests (`tests/test_v131_rag_tau_umls_review.py`) + `3` report guards (`tests/test_v131_report_corrections.py`) = `761`.
- Ruff (`app/core/tau_value_model.py`, `app/services/grounded_rag.py`, `app/services/human_review_service.py`, `tests/test_v131_*.py`, `tests/test_container_health.py`), `node --check app/static/js/app.js`, and `yaml.safe_load` (`docker-compose.yml`, `.github/workflows/ci.yml`): **All checks passed**.

### Failing and erroring tests

- FAILED tests/test_v131_report_corrections.py::test_v131_report_states_rag_tau_umls_and_review_ui
- FAILED tests/test_v131_report_corrections.py::test_v131_report_cites_report_commit
- FAILED tests/test_v131_report_corrections.py::test_v131_report_states_suite_and_ci_outcome

### Guard pass-after

All three v131 report guards in `tests/test_v131_report_corrections.py` passed after creating and finalizing this report.

## Final CI

- Baseline `68aef368ac76d9b6aca72c2001cf192d8988eeec` Run 47585855416 CarePolicyGuard Enterprise CI/CD completed success (jobs: `145880573429`, `145880573673`, `145880573699`, `145880573769`, `145881844367` all completed success)
- Implementation `2b93c19af1761f72e1b021afe7c6ca9b3958d99d` No runs.
- Report `978af6203c2c9de1986bd4d1c7887f96a51ac04d` Run 47591298114 CarePolicyGuard Enterprise CI/CD completed success (jobs: `145898052992`, `145898053189`, `145898053216`, `145898053298`, `145900110826` all completed success; intermediate `44302e6` Run 47589607903 failed Ruff `PYI063` and `d819d47` Run 47589933722 failed test alignment, both fixed before `978af62`)
