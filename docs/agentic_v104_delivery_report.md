# CarePolicyGuard v104 Delivery Report — UMLS-Assisted Review Queue for Draft Concepts

- Starting head: `02d82fb703bbaec93e334959a8119cf31e890d70` (`02d82fb`, baseline `608` collected)
- Implementation head: `85db80d352e3517452e705f948c6229bbb7974e2` (`85db80d`)
- Report commit: `to-be-filled-in-finalization-commit`

---

## Anything That Did Not Hold / Important Notices (Stated First)

- **Evidence-only enrichment (no decisions made)**: This enrichment is **EVIDENCE ONLY**. **No draft was attested, approved, rejected, or committed** by this prompt; human review has not happened yet, and `FORBIDDEN_AGENT_KEYWORDS` in `scripts/review_concept_queue.py` remains enforced.
- **119-vs-126 count reconciliation**: `app/data/concept_map/draft_concept_entries.json` contains **126** entries (all `PENDING_HUMAN_REVIEW`: `126` distinct `entry_id`s, `126` distinct `concept_id`s, `124` distinct `canonical_name`s, `42` with `is_exclusion: true`). Earlier reviews cited `119` drafts + `12` committed = `131` merged because `build_merged_in_memory_map()` in `scripts/run_agentic_v59_three_mode_measurement.py` merges only the **119** `PASS_EQUIVALENCE` drafts and excludes the **7** `NEEDS_HUMAN_JUDGMENT` drafts (`119 + 7 = 126`).
- **UMLS confirmation distribution**: `FIRST_QUICK_APPROVAL` = `0`, `SECOND_PARTIAL_CONFIRMATION` = `5`, `THIRD_CAREFUL_REVIEW` = `121`. Because `canonical_name` in `draft_concept_entries.json` is often a descriptive policy concept phrase and `accepted_terms` includes colloquial/narrative variants, exact UMLS Metathesaurus string matches against `canonical_name` produced partial confirmation on `5` entries and no exact CUI match on `121` entries (`0` term errors; unconfirmed = absence of evidence, never a contradiction).

---

## Task 1 — UMLS Draft Queue Enrichment (`scripts/review_concept_queue.py --enrich`)

- **Committed concepts count (from `app/core/concept_map.py`, `get_concept_map()._concepts`)**: `12`
- **True draft count**: `126` (`119` `PASS_EQUIVALENCE` + `7` `NEEDS_HUMAN_JUDGMENT`, all `PENDING_HUMAN_REVIEW`).
- **Deterministic ordering rule** (stable sort within each group preserving existing queue order):
  1. `FIRST_QUICK_APPROVAL`: ALL `accepted_terms` UMLS-confirmed AND `governing_rule_check == PASS_EQUIVALENCE` → **`0`** entries
  2. `SECOND_PARTIAL_CONFIRMATION`: partial UMLS confirmation (`0 < terms_confirmed < terms_checked`, not `NEEDS_HUMAN_JUDGMENT`) → **`5`** entries
  3. `THIRD_CAREFUL_REVIEW`: NO UMLS confirmation OR `governing_rule_check == NEEDS_HUMAN_JUDGMENT` → **`121`** entries
- **UMLS API usage (`UMLSClient.is_configured == True`, pinned `2024AB`, cache enabled)**:
  - Terms checked: `1031`
  - Distinct CUIs resolved: `6`
  - Cache hits: `910`
  - Live API calls made: `164`
  - Term errors recorded: `0`
- **Integrity & governance verification**:
  - Diff against pre-enrichment backup: `0` entries had any existing field (`status`, `reviewer_decision`, `reviewed_by`, `reviewed_at`, `reviewer_notes`, `accepted_terms`, `canonical_name`, grounding, governing fields) modified; `0` of `126` entries are missing `umls_evidence` or `review_priority`.
  - `python scripts/review_concept_queue.py --list --status PENDING_HUMAN_REVIEW` displays `Review Priority` and `UMLS Evidence`.
  - Agent-block check (`--review DRAFT-001 --decision ACCEPT --reviewer agent-tester`): exited `1` (`SECURITY & GOVERNANCE VIOLATION`), recording no decision.

---

## Task 4 — Suite, BENCH/v1, Ruff, JS & FINAL CI

- Collection, full suite, `BENCH/v1`, `ruff check`, `node --check`, and FINAL CI run IDs will be recorded in the finalization commit after Task 4 completes.
