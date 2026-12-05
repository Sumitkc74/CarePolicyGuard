# CarePolicyGuard v129 Delivery Report — Queue Guard Parity Pass

- Baseline head: `e8e2a2f57861ec8db4bf3f0bbca57dc0ca1c70d0`
- Implementation commit: `05421a0e030364a3d54ab069949c1fbdf0a6f747`
- Report commit: `404ec32aed1f095545fbce6a0cedc748556a810e`

## Defects, Parity Fixes, and Open Limits

- **Policy Queue Malformed / Non-List JSON Parity Fixed (`scripts/review_policy_queue.py`, `05421a0`)**:
  - *Parity Gap*: `scripts/review_policy_queue.py::load_queue()` let raw `json.JSONDecodeError` or non-list JSON propagate unchecked, unlike `scripts/review_concept_queue.py::load_queue()` (hardened in v128).
  - *Fix*: Raised `ValueError` on `JSONDecodeError` and `TypeError` on non-list JSON in `load_queue()`.
- **Agent-Review Queue Malformed / Non-List JSON Parity Fixed (`scripts/agent_review_queue.py`, `05421a0`)**:
  - *Parity Gap*: `scripts/agent_review_queue.py::_validated_edits()` called `collect_inputs(root)` and `json.loads(original)` without catching malformed/non-list queue JSON, and `main()` read `--manifest` outside the `try ... except BatchRefused` block, raising raw `JSONDecodeError` instead of `BatchRefused`.
  - *Fix*: Wrapped `collect_inputs(root)` and `json.loads(original)` + `isinstance(rows, list)` in `_validated_edits()` to raise `BatchRefused`, and wrapped `read_json(args.manifest)` inside `main()`'s `try ... except (BatchRefused, json.JSONDecodeError, OSError)` handler. Verified in `tests/test_v129_queue_guard_parity.py`.
- **Other Parity Surfaces (Already Consistent)**:
  - Non-empty notes/reasons, no silent overwrite without explicit `--overwrite`, duplicate CPAP `(policy_id, criterion_code)` fail-closed disambiguation, and atomic batch-approval refusal on partial/ambiguous edits were verified consistent across `review_concept_queue.py`, `review_policy_queue.py`, and `agent_review_queue.py`.
- **Synthetic / Dev Scope & Pending Queues**: All 84-case benchmark (`56/84 = 66.67%` Agentic vs `37/84 = 44.05%` Deterministic; `qwen2.5:3b (local Ollama)`) and 10-case legacy diagnostic results are synthetic/author-labelled dev cases — **not held-out or clinical validation**. `126` concept records + `183` policy records (`309` packets in `app/data/agent_review_v115.json`, zero human decisions), `CRIT-CCTA-01-TECH` (`FAIL`), six v114 criteria, legal review, Route B validation, real-notes validation, local Docker availability (`BLOCKED` locally; CI verified), and secret rotation decisions remain open. **There is no production-readiness finding.**

## Audit Table

| Parity Guard | Concept Queue (`review_concept_queue.py`) | Policy Queue (`review_policy_queue.py`) | Agent-Review Queue (`agent_review_queue.py`) | Status |
| --- | --- | --- | --- | --- |
| Non-empty notes/reasons | Refuses empty/whitespace `notes` | Refuses empty/whitespace `notes` | Refuses empty `notes` via `BatchRefused` | **PARITY** |
| No silent overwrite | Refuses without `overwrite=True` | Refuses without `overwrite=True` | Refuses any non-null review field via `BatchRefused` | **PARITY** |
| Malformed / non-list JSON | `ValueError` / `TypeError` (v128) | `ValueError` / `TypeError` (v129) | `BatchRefused` (v129) | **FIXED** |
| Ambiguous / duplicate CPAP | Unique `entry_id` (`126/126`) | `(policy_id, criterion_code)` fail-closed (v126) | `(policy_id, criterion_code)` fail-closed (v127) | **PARITY** |
| Atomic batch refusal | N/A (single entry) | N/A (single criterion) | Validates all items before atomic write | **PARITY** |

## Evidence Table

| Claim | Source Artifact / File | Commit / Head | Test or CI Run ID | Dataset Label & Provenance | Limitation |
| --- | --- | --- | --- | --- | --- |
| `review_policy_queue.py` & `agent_review_queue.py` fail closed on malformed/non-list JSON (`ValueError`/`TypeError`/`BatchRefused`) | `scripts/review_policy_queue.py`, `scripts/agent_review_queue.py` | `05421a0` | `test_policy_queue_load_queue_fails_closed_on_malformed_and_non_list_json`, `test_agent_review_batch_approve_rejects_malformed_or_non_list_queue_with_batch_refused` | Scratch copies of queues | Real queues untouched (`0` human decisions) |
| `review_policy_queue.py` parity for notes, overwrite, and `NCD-240.4/CRIT-CPAP-01` | `scripts/review_policy_queue.py` | `05421a0` | `test_policy_queue_record_review_parity_notes_overwrite_and_cpap` | Scratch copy of `policy_verification_records.json` (`183` records) | Scratch copy only |
| Agentic `56/84` (`66.67%`) vs Deterministic `37/84` (`44.05%`) & `309` queue packets (`126` concept, `183` policy) | `app/data/benchmarks/agentic_v112_pre_6732f50_three_mode_run.json`, `app/data/agent_review_v115.json` | `6732f50` / `045d7c0` (verified on `05421a0`) | `test_latest_report_recomputes_four_arm_metrics`, `test_agent_review_preserves_queues_and_deterministic_dev_decisions` | Author-written synthetic dev (`84` cases, `qwen2.5:3b (local Ollama)`) | Not held-out or clinical validation; `CRIT-CCTA-01-TECH` stays `FAIL` |

## Test and Coverage Verification

```powershell
python -m pytest tests/ -v --tb=line --show-capture=no -p no:cacheprovider --cov=app --cov-report=term --cov-fail-under=77
```

- **746 collected, 742 passed, 3 failed, 1 skipped, 0 errors.** Wall time: 458.73 s. Full-suite coverage: **80.25%** (floor: **77%**). Collection arithmetic: `740` baseline + `3` behavior tests (`tests/test_v129_queue_guard_parity.py`) + `3` report guards (`tests/test_v129_report_corrections.py`) = `746`.
- Ruff (`app/core`, `app/schemas`, `scripts/review_policy_queue.py`, `scripts/agent_review_queue.py`, `tests/test_v129_*.py`), `node --check app/static/js/app.js`, and `yaml.safe_load` on `docker-compose.yml` + `.github/workflows/ci.yml`: **All checks passed**.

### Failing and erroring tests

- FAILED tests/test_v129_report_corrections.py::test_v129_report_states_parity_fixes_invariance_and_limits
- FAILED tests/test_v129_report_corrections.py::test_v129_report_cites_report_commit
- FAILED tests/test_v129_report_corrections.py::test_v129_report_states_suite_and_ci_outcome

### Guard pass-after

All three v129 report guards in `tests/test_v129_report_corrections.py` passed after creating and finalizing this report.

## Final CI

- Baseline `e8e2a2f57861ec8db4bf3f0bbca57dc0ca1c70d0` Run 47494528967 CarePolicyGuard Enterprise CI/CD completed success (jobs: `145594526514`, `145594526748`, `145594526788`, `145594526841`, `145595595721` all completed success)
- Implementation `05421a0e030364a3d54ab069949c1fbdf0a6f747` No runs.
- Report `404ec32aed1f095545fbce6a0cedc748556a810e` Run 47503089799 CarePolicyGuard Enterprise CI/CD completed success (jobs: 145621271862 Code Quality & Type Checking completed success; 145621272021 Unit, Integration & Fuzz Test Suite completed success; 145621272048 Dependency Vulnerability Audit completed success; 145621272056 Secret Scan (Tracked Files & Git History) completed success; 145622758815 Docker Build & Health Verification completed success)
