# CarePolicyGuard v115 Delivery Report — Agent-Reviewed Queues

- Baseline head: `1979ee4b116c2cf2f0e3ea8baa1760259444e848`
- Implementation commit: `4d84cc11cbb3f5a2619150fe321c9c02a383842c` (superseding `b06f158528fd53f9065668dc86307c4e205ed136` with the live reviewer prompt fix)
- Report commit: `b427c52bcaf9be192163f933ac3ea0ba3d7440d8`

## Anything That Did Not Hold

- In the updated six-item live smoke (12 calls total), all **6/6 reviewer responses passed structured-output and evidence-reference validation** after tightening the reviewer prompt schema in `scripts/agent_review_queue.py`. **4/6 challenger responses passed validation**, while **2/6 challenger responses failed** (`concept:DRAFT-CONCEPT-ESI-ESI-01` and `concept:DRAFT-CONCEPT-CARDIAC-REHAB-CREH-02`) and failed closed to `UNRESOLVED`.
- The updated smoke includes a final-gate `LOW` deterministic policy candidate (`policy:CRIT-ESI-01`, all deterministic checks passing). Live reviewer/challenger evaluation flagged `REJECT_CANDIDATE` and `material_conflict: true`, so the fail-closed gate downgraded `CRIT-ESI-01` from deterministic `LOW` (`ACCEPT_CANDIDATE`) to `MEDIUM` (`UNRESOLVED`).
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

Local Ollama `qwen2.5:3b` completed the warm-up request in **972.90 ms** (model already loaded). The updated six-item synthetic/public queue smoke made **12** calls, with **26,187.63 ms** mean latency and a **23,228.69–28,709.24 ms** range. **All 6/6 reviewer responses passed structured-output and evidence-reference validation.** **4/6 challenger responses passed validation**, and 2/6 challenger responses failed validation and failed closed.

| Item | Deterministic risk | Risk after live smoke | Reviewer | Challenger | Reviewer ms | Challenger ms |
| --- | --- | --- | --- | --- | ---: | ---: |
| Policy CRIT-ESI-01 | LOW | MEDIUM | completed (`REJECT_CANDIDATE`) | completed (`material_conflict: true`) | 27,419.31 | 27,880.69 |
| Concept DRAFT-CONCEPT-ESI-ESI-01 | MEDIUM | MEDIUM | completed | failed | 23,228.69 | 23,535.45 |
| Concept DRAFT-CONCEPT-CARDIAC-REHAB-CREH-02 | HIGH | HIGH | completed | failed | 27,021.18 | 28,709.24 |
| Concept DRAFT-CONCEPT-SGD-SGD-01 | MEDIUM | MEDIUM | completed | completed | 25,413.00 | 26,806.23 |
| Policy CRIT-ACDF-01 | HIGH | HIGH | completed | completed | 25,941.77 | 27,011.92 |
| Policy CRIT-ACDF-02 | HIGH | HIGH | completed | completed | 24,335.04 | 26,949.10 |

## Human authority and verification

The human reviewer remains the only decision authority. The batch CLI validates a complete explicit single-queue batch, recomputes the current input hash and risk, and checks recorded and current candidate eligibility before writing. It defaults to dry-run. The existing CLI agent-identity block is reused, and both existing review CLIs stay available for individual decisions. Audit is appended on successful apply.

Tests exercised dry-run, a scratch concept apply, stale and ineligible packets, mixed valid and invalid IDs, agent reviewer names, and missing notes. A separate scratch-only policy run confirmed its dry-run, apply, and audit append. No committed review decision was recorded. CLI help, list, TECH show, seed-115 sample, dry-run, and audit display ran successfully.

The 84-case deterministic dev decision snapshot from the baseline and implementation matched exactly, with zero changed case IDs. The existing benchmark artifact and adjudication settings were preserved. Browser verification used a scratch Admin Edge session. Benchmark loaded 84 committed dev rows and all four filters, with one report request and no automatic legacy request. Repository inspection found no concept/policy review queue UI, so that surface was verified through the CLI. Milestone step 4 remains separate.

The reviewer must still adjudicate the source conflicts, unresolved policies and concepts, and any proposed LOW candidate. Legal review, external clinical validation, and resolving the 2/6 challenger validation failures remain open. The phase provides no production-readiness finding.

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
python -m pytest tests/ -v --tb=line --show-capture=no -p no:cacheprovider --cov=app --cov-report=term --cov-fail-under=77
```

**671 collected, 670 passed, 0 failed, 1 skipped, 0 errors.** Wall time: 442.84 s. Collection was 658 baseline + 10 behavior + 3 guards. The existing optional Ollama runtime test skipped after the bounded smoke server was stopped. Full-suite coverage was **80.14%**.

### Failing and erroring tests

None.

### Guard pass-after

All three v115 report guards in `tests/test_v115_report_corrections.py` passed after updating the report, and focused Ruff checks passed on all changed files.

## Final CI

Run-level lookups for v115 on `origin/main` are listed below (initial local commits `b06f158528fd53f9065668dc86307c4e205ed136`, `404eac766b96bb1ae125b10091dd265ae5ed0d0f`, `9db9a18`, and `4d84cc11cbb3f5a2619150fe321c9c02a383842c` were pushed together in the `b427c52bcaf9be192163f933ac3ea0ba3d7440d8` push):

- Baseline `1979ee4b116c2cf2f0e3ea8baa1760259444e848` Run 46857127021 CarePolicyGuard Enterprise CI/CD completed failure
- Implementation `4d84cc11cbb3f5a2619150fe321c9c02a383842c` No runs.
- Report `b427c52bcaf9be192163f933ac3ea0ba3d7440d8` Run 46995463139 CarePolicyGuard Enterprise CI/CD completed success (Unit, Integration & Fuzz Test Suite `143873514638` success; Code Quality & Type Checking `143873515397` success; Docker Build & Health Verification `143876333663` success)
