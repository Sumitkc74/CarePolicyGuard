# CarePolicyGuard v126 Delivery Report — Logical Inconsistency Audit Pass

- Baseline head: `182c01de38fecbec897bb5ecd51e4418449c841c`
- Implementation commit: `414aa869e8d355eb331a6017eb2c86db77cbe16a`
- Report commit: `4be235071a34ff44bc2265e185e5a52e9ac41afb`

## Defects, Logical Fixes, and Open Limits

- **Duplicate Policy `criterion_code` Ambiguity Fixed (`scripts/review_policy_queue.py`, `414aa86`)**:
  - *Logical Inconsistency*: `app/data/policy_verification_records.json` has `183` records with `181` distinct `criterion_code` values (`CRIT-CPAP-01` and `CRIT-CPAP-02` appear in both `LCD-L33829` and `NCD-240.4`), and `app/data/agent_review_v115.json` disambiguates them as `LCD-L33829/CRIT-CPAP-01`, `NCD-240.4/CRIT-CPAP-01`, `LCD-L33829/CRIT-CPAP-02`, `NCD-240.4/CRIT-CPAP-02`. However, `scripts/review_policy_queue.py::show_criterion()` and `record_review()` matched solely on `criterion_code` and ignored `policy_id` / `--policy` and `POLICY_ID/CRIT_CODE`, making `NCD-240.4`'s `CRIT-CPAP-01` and `CRIT-CPAP-02` unreachable and silently targeting `LCD-L33829` instead of failing closed.
  - *Fix*: Added `_resolve_criterion_match()` in `scripts/review_policy_queue.py` supporting `policy_id=` (`--policy`) and `POLICY_ID/CRIT_CODE` disambiguation, and failing closed with an explicit error when an ambiguous `criterion_code` is passed without `policy_id`. Verified in `tests/test_v126_logical_audit.py`.
- **Other Audited Surfaces (No Proven Defect)**:
  - Auth/roles vs UI visibility & API enforcement, case/run/addendum/PDF identity (`app/api/pdf_routes.py::_load_run_packet`), Benchmark Lab numbers/provenance/legacy labelling, config/UMLS precedence/migration head (`5f695efff56e`)/health endpoints, and README/docs vs primary artifacts were audited and found consistent.
- **Synthetic / Dev Scope & Pending Queues**: All 84-case benchmark (`56/84 = 66.67%` Agentic vs `37/84 = 44.05%` Deterministic; `qwen2.5:3b (local Ollama)`) and 10-case legacy diagnostic results are synthetic/author-labelled dev cases — **not held-out or clinical validation**. `126` concept records + `183` policy records (`309` packets in `app/data/agent_review_v115.json`, zero human decisions), `CRIT-CCTA-01-TECH` (`FAIL`), six v114 criteria, legal review, Route B validation, real-notes validation, and secret rotation decisions remain open. **There is no production-readiness finding.**

## Audit Table

| Surface Audited | Scope Checked | Result | Fix / Carryover |
| --- | --- | --- | --- |
| Auth / roles vs UI & API | `app/static/js/app.js` role gating vs API `require_role` & `verify_case_record_access` | **CONSISTENT** | No defect found |
| Case / run / addendum / PDF | `app/api/pdf_routes.py::_load_run_packet`, `submitClinicalAddendum` | **CONSISTENT** | Scoped by `(case_id, run_id)` & access check |
| Benchmark Lab & legacy diagnostic | `app/services/latest_benchmark_report.py`, `app.js` | **CONSISTENT** | `56/84 (66.67%)` vs `37/84 (44.05%)`, `qwen2.5:3b (local Ollama)` |
| Queue / packet / decision paths | `scripts/review_policy_queue.py` vs `policy_verification_records.json` & `agent_review_v115.json` | **FIXED** | Added `_resolve_criterion_match()` for `(policy_id, criterion_code)` & fail-closed ambiguity check |
| Config / migration / health | `resolve_umls_api_key`, `alembic heads` (`5f695efff56e`), `/health` | **CONSISTENT** | Local Docker remains **BLOCKED** (absent on host; CI Docker job verified) |
| Docs / README vs artifacts | `README.md`, `docs/agentic_v78_delivery_report.md` | **CONSISTENT** | Claims match committed artifacts |

## Evidence Table

| Claim | Source Artifact / File | Commit / Head | Test or CI Run ID | Dataset Label & Provenance | Limitation |
| --- | --- | --- | --- | --- | --- |
| `scripts/review_policy_queue.py` disambiguates `LCD-L33829` vs `NCD-240.4` `CRIT-CPAP-01`/`02` & fails closed on ambiguity | `scripts/review_policy_queue.py` | `414aa86` | `test_policy_queue_disambiguates_duplicate_criterion_codes_and_fails_closed`, `test_show_criterion_respects_policy_id_and_fails_closed_on_ambiguity` | Scratch copy of `policy_verification_records.json` (`183` records) | CLI/service check only; real queue untouched (`0` human decisions) |
| Agentic `56/84` (`66.67%`) vs Deterministic `37/84` (`44.05%`) & `309` queue packets (`126` concept, `183` policy) | `app/data/benchmarks/agentic_v112_pre_6732f50_three_mode_run.json`, `app/data/agent_review_v115.json` | `6732f50` / `045d7c0` (verified on `414aa86`) | `test_latest_report_recomputes_four_arm_metrics`, `test_agent_review_preserves_queues_and_deterministic_dev_decisions` | Author-written synthetic dev (`84` cases, `qwen2.5:3b (local Ollama)`) | Not held-out or clinical validation; `CRIT-CCTA-01-TECH` stays `FAIL` |

## Test and Coverage Verification

```powershell
python -m pytest tests/ -v --tb=line --show-capture=no -p no:cacheprovider --cov=app --cov-report=term --cov-fail-under=77
```

- **729 collected, 725 passed, 3 failed, 1 skipped, 0 errors.** Wall time: 423.16 s. Full-suite coverage: **80.25%** (floor: **77%**). Collection arithmetic: `724` baseline + `2` behavior tests (`tests/test_v126_logical_audit.py`) + `3` report guards (`tests/test_v126_report_corrections.py`) = `729`.
- Ruff (`app/core`, `app/schemas`, `scripts/review_policy_queue.py`, `tests/test_v126_*.py`), `node --check app/static/js/app.js`, and `yaml.safe_load` on `docker-compose.yml` + `.github/workflows/ci.yml`: **All checks passed**.

### Failing and erroring tests

- FAILED tests/test_v126_report_corrections.py::test_v126_report_states_audit_fixes_invariance_and_limits
- FAILED tests/test_v126_report_corrections.py::test_v126_report_cites_report_commit
- FAILED tests/test_v126_report_corrections.py::test_v126_report_states_suite_and_ci_outcome

### Guard pass-after

All three v126 report guards in `tests/test_v126_report_corrections.py` passed after creating and finalizing this report.

## Final CI

- Baseline `182c01de38fecbec897bb5ecd51e4418449c841c` Run 47479501609 CarePolicyGuard Enterprise CI/CD completed success (jobs: `145546821056` Code Quality & Type Checking, `145546821343` Unit, Integration & Fuzz Test Suite, `145546821380` Secret Scan, `145546821442` Dependency Vulnerability Audit, `145548045721` Docker Build & Health Verification all completed success)
- Implementation `414aa869e8d355eb331a6017eb2c86db77cbe16a` No runs.
- Report `4be235071a34ff44bc2265e185e5a52e9ac41afb` Run 47484657233 CarePolicyGuard Enterprise CI/CD completed success (jobs: 145563387447 Code Quality & Type Checking completed success; 145563387556 Dependency Vulnerability Audit completed success; 145563387617 Secret Scan (Tracked Files & Git History) completed success; 145563387632 Unit, Integration & Fuzz Test Suite completed success; 145564717926 Docker Build & Health Verification completed success)
