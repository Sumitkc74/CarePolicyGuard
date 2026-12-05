# CarePolicyGuard v127 Delivery Report — Identity Ambiguity Audit Pass

- Baseline head: `c79484a5a24c3d53eb27536c12beaa4588973dc3`
- Implementation commit: `6b2979d8cb9dcd3e95c338c8dcfb57f94d294b4d`
- Report commit: `67b4b80010a80b9d0ea4572765bb69c4fcf48582`

## Defects, Identity Fixes, and Open Limits

- **Batch-Approve Policy Target Identity Ambiguity Fixed (`scripts/agent_review_queue.py`, `6b2979d`)**:
  - *Identity Defect*: `_validated_edits` in `scripts/agent_review_queue.py` built `targets = {row[target_key]: row for row in rows}` using `criterion_code` when `queue == "policy"`. Because `policy_verification_records.json` has duplicate `criterion_code` across policies (`CRIT-CPAP-01` and `CRIT-CPAP-02` in `LCD-L33829` and `NCD-240.4`), `targets` collapsed duplicate codes and lacked the disambiguated `POLICY_ID/CRIT_CODE` keys (`NCD-240.4/CRIT-CPAP-01`), raising an unhandled `KeyError` instead of resolving by `(policy_id, criterion_code)` and failing closed with `BatchRefused`.
  - *Fix*: Keyed `targets` by `(row.get("policy_id"), row.get("criterion_code"))` for `policy` (`entry_id` for `concept`) with duplicate detection (`None` sentinel) and explicit `BatchRefused("Missing or ambiguous target item")`. Verified in `tests/test_v127_identity_audit.py`.
- **Other Audited Identity Surfaces (Consistent)**:
  - Concept queue `entry_id` (`126/126` unique) and `concept_id` (`126/126` unique; 2 shared `canonical_name` strings belong to distinct policies/criteria); Policy `(policy_id, criterion_code)` (`183/183` unique), Packet `(queue, item_id)` (`309/309` unique), and `LOW` candidates (`15/15` unique); Benchmark `vignette_id` (`84/84` unique across all 4 arms); Case/run/addendum/PDF `(case_id, run_id)` scoping; and User/role/clinician access checks (`verify_case_record_access`) were audited and found consistent.
- **Synthetic / Dev Scope & Pending Queues**: All 84-case benchmark (`56/84 = 66.67%` Agentic vs `37/84 = 44.05%` Deterministic; `qwen2.5:3b (local Ollama)`) and 10-case legacy diagnostic results are synthetic/author-labelled dev cases — **not held-out or clinical validation**. `126` concept records + `183` policy records (`309` packets in `app/data/agent_review_v115.json`, zero human decisions), `CRIT-CCTA-01-TECH` (`FAIL`), six v114 criteria, legal review, Route B validation, real-notes validation, local Docker availability (`BLOCKED` locally; CI verified), and secret rotation decisions remain open. **There is no production-readiness finding.**

## Audit Table

| Identity Surface | Scope Checked | Result | Fix / Carryover |
| --- | --- | --- | --- |
| Concept queue & terms | `entry_id` (`126/126`), `concept_id` (`126/126`), `canonical_name` (`124/126` across distinct policies) | **CONSISTENT** | Unique `entry_id` & `concept_id` |
| Policy, packets & `LOW` | `(policy_id, criterion_code)` (`183/183`), `(queue, item_id)` (`309/309`), `LOW` (`15/15`), `scripts/agent_review_queue.py` | **FIXED** | Keyed `_validated_edits` policy targets by `(policy_id, criterion_code)` fail-closed |
| Case / run / addendum / PDF | `(case_id, run_id)` scoping in `pdf_routes.py`, `routes.py` | **CONSISTENT** | Scoped & access-checked |
| Benchmark & legacy IDs | `84/84` unique `vignette_id` across all 4 arms, `qwen2.5:3b (local Ollama)` | **CONSISTENT** | Provenance matches artifacts |
| User / role / assignment | `verify_case_record_access` (`user_id`, `assigned_to_user_id`, `signer_npi`, role guards) | **CONSISTENT** | No defect found |

## Evidence Table

| Claim | Source Artifact / File | Commit / Head | Test or CI Run ID | Dataset Label & Provenance | Limitation |
| --- | --- | --- | --- | --- | --- |
| `scripts/agent_review_queue.py` resolves `policy` targets by `(policy_id, criterion_code)` & fails closed with `BatchRefused` on `NCD-240.4/CRIT-CPAP-01` | `scripts/agent_review_queue.py` | `6b2979d` | `test_batch_approve_disambiguated_policy_id_raises_batch_refused_not_keyerror` | Scratch copy of queues + `agent_review_v115.json` | Scratch dry-run only; zero human decisions recorded |
| `126` concept, `183` policy, `309` packet, `15` `LOW`, and `84` benchmark IDs are unique | `draft_concept_entries.json`, `policy_verification_records.json`, `agent_review_v115.json`, `agentic_v112_pre_6732f50_three_mode_run.json` | `6b2979d` | `test_identity_uniqueness_across_queues_packets_and_benchmark` | Synthetic dev + pending human queues | Not held-out or clinical validation; `CRIT-CCTA-01-TECH` stays `FAIL` |

## Test and Coverage Verification

```powershell
python -m pytest tests/ -v --tb=line --show-capture=no -p no:cacheprovider --cov=app --cov-report=term --cov-fail-under=77
```

- **734 collected, 730 passed, 3 failed, 1 skipped, 0 errors.** Wall time: 455.16 s. Full-suite coverage: **80.25%** (floor: **77%**). Collection arithmetic: `729` baseline + `2` behavior tests (`tests/test_v127_identity_audit.py`) + `3` report guards (`tests/test_v127_report_corrections.py`) = `734`.
- Ruff (`app/core`, `app/schemas`, `scripts/agent_review_queue.py`, `tests/test_v127_*.py`), `node --check app/static/js/app.js`, and `yaml.safe_load` on `docker-compose.yml` + `.github/workflows/ci.yml`: **All checks passed**.

### Failing and erroring tests

- FAILED tests/test_v127_report_corrections.py::test_v127_report_states_identity_fixes_invariance_and_limits
- FAILED tests/test_v127_report_corrections.py::test_v127_report_cites_report_commit
- FAILED tests/test_v127_report_corrections.py::test_v127_report_states_suite_and_ci_outcome

### Guard pass-after

All three v127 report guards in `tests/test_v127_report_corrections.py` passed after creating and finalizing this report.

## Final CI

- Baseline `c79484a5a24c3d53eb27536c12beaa4588973dc3` Run 47485511223 CarePolicyGuard Enterprise CI/CD completed success (jobs: `145566112212`, `145566112407`, `145566112431`, `145566112489`, `145567588380` all completed success)
- Implementation `6b2979d8cb9dcd3e95c338c8dcfb57f94d294b4d` No runs.
- Report `67b4b80010a80b9d0ea4572765bb69c4fcf48582` Run 47489955290 CarePolicyGuard Enterprise CI/CD completed success (jobs: 145580179378 Unit, Integration & Fuzz Test Suite completed success; 145580179577 Code Quality & Type Checking completed success; 145580179605 Dependency Vulnerability Audit completed success; 145580179653 Secret Scan (Tracked Files & Git History) completed success; 145581280412 Docker Build & Health Verification completed success)
