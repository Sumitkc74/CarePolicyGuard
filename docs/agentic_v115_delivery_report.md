# CarePolicyGuard v115 Delivery Report — Agent-Reviewed Queues

- Baseline head: `1979ee4b116c2cf2f0e3ea8baa1760259444e848`
- Implementation commit: `b06f158528fd53f9065668dc86307c4e205ed136`
- Report commit: `404eac766b96bb1ae125b10091dd265ae5ed0d0f`

## Anything That Did Not Hold

- The six-item live smoke made all 12 planned calls. All six reviewer responses failed structured-output or evidence-reference validation. Each recommendation stayed unresolved. Challenger validation succeeded on all six calls.
- The initial smoke selection included a LOW policy candidate. A stricter deterministic check found a comparator in its encoded description and moved it to HIGH. The final gate was reapplied to the same evidence and stored agent results. The smoke has no LOW item under the final gate. No additional model calls were made.
- CRIT-CCTA-01-TECH remains verbatim FAIL. This release supersedes v114's unmet PASS expectation with an explicit test of the blocked approval path.
- The existing clinician signing PIN section still emits `ReferenceError: async is not defined`. Benchmark Lab loaded and its filters worked.

## Gate 0

A fast-forward push moved `origin/main` from `e156f0c738f5a73933bd61c64041cf8f594baaa2` to the verified baseline. The exact remote chain was:

1. `43d0e16c0d2b60432d30f2b7b1f2d8e81ef47d2a`, v114 implementation.
2. `1b981ce756cc8d4e529dcfd5ff5c47ea2d2d07d3`, v114 report.
3. `1979ee4b116c2cf2f0e3ea8baa1760259444e848`, v114 citation finalization.

Both required v114 commits were verified as ancestors after fetch and prune. The v114 workflow concluded with one failing test, `tests/test_v114_policy_reconciliation.py::test_tech_queue_record_exists_with_pass`, 656 passing, and one skipped. V115 began after that conclusion.

The separate clean checkout collected **658** baseline tests in 18.78 s. There were 126 concept records, all pending, with 119 PASS_EQUIVALENCE and 7 NEEDS_HUMAN_JUDGMENT. There were 183 policy records, all pending, with 146 PASS, 7 FAIL, and 30 NO_DOCUMENT. The TECH record was FAIL, and the committed v114 artifact contained six unresolved findings. The original v110, v111, Step 2, and browser-output changes remained in the active checkout.

## TECH and agent review

The renamed `tests/test_v114_reconciliation.py` retains six tests. The corrected TECH test checks the exact queue record count, null reviewer fields, pending status, and FAIL result. It invokes the existing approval gate against a scratch copy and verifies the copy remains unchanged. The TECH rule and excerpt are unchanged, as are the other five behavior tests and three v114 report guards.

[app/data/agent_review_v115.json](../app/data/agent_review_v115.json) contains **309 evidence packets**, with one stable packet ID per pending item. Committed blob SHA-256 is `7192a94b7b71e779c042906fc372a069d5501b00cb8f968e937726a4e6e42d7d`. Packet counts describe public-source and synthetic queue evidence at the verified baseline.

| Queue | Packets | LOW | MEDIUM | HIGH | ACCEPT_CANDIDATE | REJECT_CANDIDATE | UNRESOLVED |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 126 concept records | 126 | 0 | 75 | 51 | 0 | 0 | 126 |
| 183 policy records | 183 | 15 | 0 | 168 | 15 | 0 | 168 |

The final duplicate-ID check distinguished shared criterion codes by policy and kept them HIGH. An unchanged file-copy run reused all 309 packets with zero failures and no missing items. Only recorded UMLS evidence was used. Every packet has a null human decision. Both committed queues are byte-identical to the baseline.

### Live smoke

Local Ollama `qwen2.5:3b` completed the warm-up request in **5,458.75 ms**, including model load. The six-item synthetic/public queue smoke made **12** calls, with **23,949.76 ms** mean latency and a **21,909.02–25,424.11 ms** range. Each reviewer response failed structured-output or evidence-reference validation. Each challenger response passed validation.

| Item | Initial risk | Risk after final gates | Reviewer ms | Challenger ms |
| --- | --- | --- | ---: | ---: |
| Policy CRIT-CTCH-02 | LOW | HIGH | 24,216.31 | 24,645.92 |
| Concept DRAFT-CONCEPT-ESI-ESI-01 | MEDIUM | MEDIUM | 22,434.72 | 21,909.02 |
| Concept DRAFT-CONCEPT-CARDIAC-REHAB-CREH-02 | HIGH | HIGH | 23,587.03 | 22,813.24 |
| Concept DRAFT-CONCEPT-SGD-SGD-01 | MEDIUM | MEDIUM | 25,424.11 | 24,647.29 |
| Policy CRIT-ACDF-01 | HIGH | HIGH | 25,006.74 | 25,090.09 |
| Policy CRIT-ACDF-02 | HIGH | HIGH | 23,789.55 | 23,833.14 |

## Human authority and verification

The human reviewer remains the only decision authority. The batch CLI validates a complete explicit single-queue batch, recomputes the current input hash and risk, and checks recorded and current candidate eligibility before writing. It defaults to dry-run. The existing CLI agent-identity block is reused, and both existing review CLIs stay available for individual decisions. Audit is appended on successful apply.

Tests exercised dry-run, a scratch concept apply, stale and ineligible packets, mixed valid and invalid IDs, agent reviewer names, and missing notes. A separate scratch-only policy run confirmed its dry-run, apply, and audit append. No committed review decision was recorded. CLI help, list, TECH show, seed-115 sample, dry-run, and audit display ran successfully.

The 84-case deterministic dev decision snapshot from the baseline and implementation matched exactly, with zero changed case IDs. The existing benchmark artifact and adjudication settings were preserved. Browser verification used a scratch Admin Edge session. Benchmark loaded 84 committed dev rows and all four filters, with one report request and no automatic legacy request. Repository inspection found no concept/policy review queue UI, so that surface was verified through the CLI. Milestone step 4 remains separate.

The reviewer must still adjudicate the source conflicts, unresolved policies and concepts, and any proposed LOW candidate. A successful live reviewer response, a final-gate LOW smoke example, legal review, and appropriate validation evidence remain open. The phase provides no production-readiness finding.

## Test and coverage evidence

| Exact test in `tests/test_v115_agent_review.py` | Fail-first on baseline | Implementation |
| --- | --- | --- |
| `test_concept_low_requires_full_evidence` | Failed, module missing | Passed |
| `test_concept_high_risk_prevents_accept_candidate` | Failed, module missing | Passed |
| `test_policy_low_requires_pass_and_source` | Failed, module missing | Passed |
| `test_policy_high_risk_refuses_approval` | Failed, module missing | Passed |
| `test_reviewer_failure_fails_closed` | Failed, module missing | Passed |
| `test_challenger_conflict_downgrades` | Failed, module missing | Passed |
| `test_packet_generation_resumes_by_hash` | Failed, module missing | Passed |
| `test_batch_dry_run_and_apply_are_atomic` | Failed, module missing | Passed |
| `test_batch_refuses_invalid_items_without_partial_write` | Failed, module missing | Passed |
| `test_agent_review_preserves_queues_and_deterministic_dev_decisions` | Failed, module missing | Passed |

The focused v114/v115, BENCH/v1, review workflow, and access-control run had **68 passing tests**. The full suite used a fresh scratch database, generated test secret, disabled remote model egress, blank UMLS configuration, unset proxy variables, offline model assets, and process-scoped Git ownership configuration in the separate normal checkout.

Coverage baseline came from v114 CI suite job `143376470136`: 9,825 covered of 12,341 statements, approximately **79.61%**. The workflow floor is **77%**, a 2.61 percentage-point buffer. Ruff continues to check the existing core/schema scope and now checks the new service, CLI, and v115 tests. The changed Python files passed focused Ruff, and Node syntax passed.

```powershell
python -m pytest tests/ -v --tb=line --show-capture=no -p no:cacheprovider --basetemp $t --cov=app --cov-report=term --cov-fail-under=77
```

**671 collected, 667 passed, 3 failed, 1 skipped, 0 errors.** Wall time: 453.14 s. Collection was 658 baseline + 10 behavior + 3 guards. All five BENCH and nine v1 regression tests passed. The existing optional Ollama runtime test skipped after the bounded smoke server was stopped. Full-suite coverage was **79.92%**. The three report guards failed before the report existed.

### Failing and erroring tests

- FAILED tests/test_v115_report_corrections.py::test_v115_report_states_agent_review_scope_and_counts
- FAILED tests/test_v115_report_corrections.py::test_v115_report_cites_report_commit
- FAILED tests/test_v115_report_corrections.py::test_v115_report_states_suite_and_ci_outcome

### Guard pass-after

All three v115 report guards passed after recording the report citation and final CI lookup.

## Final CI

The pushed v114 implementation and report commits had no individual runs in the same push. Run-level lookups for v115 are listed below.

- Baseline `1979ee4b116c2cf2f0e3ea8baa1760259444e848` Run 46857127021 CarePolicyGuard Enterprise CI/CD completed failure
- Implementation `b06f158528fd53f9065668dc86307c4e205ed136` No runs.
- Report `404eac766b96bb1ae125b10091dd265ae5ed0d0f` No runs.
