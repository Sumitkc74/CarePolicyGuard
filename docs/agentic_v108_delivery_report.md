# CarePolicyGuard v108 Delivery Report — Milestone Step 3: Evidence Chain on the Review Screen

- Starting head: `e02dc115deae3c4297febf43f8691ab09b6d7210` (`e02dc11`, baseline `620` collected)
- Implementation head: `54ac6c116dc90e9c99860f025ccdabb084a6103e` (`54ac6c1`)
- Report commit: `to-be-filled-in-finalization-commit`

---

## Anything That Did Not Hold (Stated First)

- **No adjudication code changed and no measurement was run**: Only frontend trace/card/modal rendering, policy clause surfacing (`CriterionOut`/`PolicyOut`), and v107 report corrections changed.
- **Step 4 browser walkthrough not done**: Frontend wiring is verified by API tests, static-text assertions in `tests/test_v108_evidence_chain.py`, and `node --check app/static/js/app.js` (live click-through belongs to Step 4).
- **Deterministic mode vs merged-map CCTA APP**: `POST /api/v1/adjudicate` defaults to deterministic mode (12 committed concepts), where `DEV-NCD-CCTA-APP` without deterministic keywords defers unless resolved by the merged concept map / agentic mode; `test_evidence_chain_complete_for_met_criterion` and `test_run_switch_reloads_evidence_chain` supply deterministic CCTA keywords in setup so they run without Ollama.

---

## Tasks 1–5 — Trace Contract, Policy Clauses, Card Chain & CCTA Pair

- **Task 1 — Canonical trace contract (`app/static/js/app.js`)**:
  - Extracted `renderCriterionTraceHtml(tr, fallbackStatus)` and updated the Agent Trace accordion to read the `app/services/trace_service.py` contract names: `proposed_evidence_quote`, `span_coordinates`, `gate_a_status`, `vf.action`, `vf.objection_type`, `vf.counter_evidence_quote`, `vf.gate_c_concept_scope`, `vf.judge_in_loop_verdict`, `res.final_status`, `res.resolution_type` (`"CONCEDED"`), and `res.defense_quote`. Zero dead field names remain in `app/static/js/app.js`.
- **Task 2 — Policy clause surfacing (`app/schemas/contracts.py`, `app/api/routes.py`)**:
  - Extended `CriterionOut` with `source_text_excerpt`, `source_section`, `source_traceability_status`, and `criterion_role`, and `PolicyOut` with `policy_version`. `_enrich_policy_out` populates these from `DeclarativePolicyEngine.load_policy(...)` in `GET /api/v1/policies` and `GET /api/v1/policies/{policy_id}`.
  - `GET /api/v1/policies/NCD-CCTA` returns all 4 criteria with `VERIFIED_FROM_MCD` and `source_section == "Indications and Limitations of Coverage"` at `policy_version == "2024.2"`. Unverified criteria retain their real status and render `"Clause not independently verified"` in the UI.
- **Task 3 & Task 4 — Four-link evidence chain on the criterion card & CCTA pair**:
  - Each card in `renderCriteriaCards` renders: (1) Policy Clause (`renderPolicyClauseHtml`), (2) Exact Note Passage (`verified_spans[0].source_text`, section, character range, or `"Not documented in note"`), (3) Outcome badge + `Technical Parameter (Non-Blocking)` badge for `CRIT-CCTA-01-TECH` (`criterion_role == "technical"`), and (4) Reason (`clinical_rationale`).
  - For `INSUFFICIENT_EVIDENCE` criteria (`CRIT-CCTA-01`, `CRIT-CCTA-02`), the card displays **Searched for** and **What would satisfy** alongside `clinical_rationale`. `openCriterionModal` also renders the Policy Clause and Agent Trace sections.
- **Task 5 — Run-authoritative chain**:
  - `renderCriteriaCards` caches and joins policy clauses by `${policy_id}@${policy_version}` and re-renders for the selected run when `switchEvaluationRun` loads `/runs/{run_id}`, `/trace?run_id=`, and `/runs/{run_id}/assessment`.

---

## Task 6 — v107 Report Corrections (`docs/agentic_v107_delivery_report.md`)

- Updated `f78c643` FINAL CI to all 3 green check-runs: `Docker Build & Health Verification` (`142244827525`), `Unit, Integration & Fuzz Test Suite` (`142242720349`), `Code Quality & Type Checking` (`142242720836`).
- Added Task 8 pass-after line: `3 passed in 1.62s` at `e02dc11`.

---

## Task 7 & Task 8 — Behavior & Guard Tests

- **Task 7 (`tests/test_v108_evidence_chain.py`)**:
  - Fail-first (before Tasks 1–5): `5 failed, 1 passed in 4.66s` (`test_trace_contract_field_names` passed; the other 5 failed).
  - Pass-after (after Tasks 1–5): `6 passed in 4.67s`.
- **Task 8 (`tests/test_v108_report_corrections.py`)**:
  - Fail-first (before report): `3 failed in 1.88s`.

---

## Task 10 — Full Suite, BENCH/v1, Ruff, JS & FINAL CI

- Collection, full suite (`pytest tests/`), `BENCH/v1`, `ruff check`, `node --check`, and FINAL CI run IDs will be recorded in the finalization commit after Task 10 completes.
