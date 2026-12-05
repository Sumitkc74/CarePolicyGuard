# CarePolicyGuard v123 Delivery Report — CI Dependency + Secret Scan Pass

- Baseline head: `1f4272c2db1bcded7f09489896bde49af9a5efa5`
- Implementation commit: `9ff5f35d1086ece84d435800c185814fc9fd8b63`
- Report commit: `d110e2ffff89bbc95a502681a62c232276c3fda4`

## Defects, Scan Findings, Fixes, and Open Limits

- **CI Dependency Audit Added & Proven CVEs Fixed (`pip-audit==2.10.1`, `.github/workflows/ci.yml`, `requirements.txt`)**:
  - *Gap*: `.github/workflows/ci.yml` previously had no dependency vulnerability audit or least-privilege top-level `permissions: contents: read`.
  - *Added*: `dependency-audit` job running pinned `pip-audit==2.10.1` against `requirements.txt` on `push` (`main`, `develop`) and `pull_request` (`main`) with `permissions: contents: read`.
  - *Initial Scan Findings (`78e094b`, Run `47447705443`)*: `dependency-audit` failed on `requirements.txt`; OSV/PyPI query confirmed vulnerabilities in `pytest==8.4.2` (2, incl. `GHSA-6w46-j5rx-g56g` MODERATE), `pypdf==6.21.1` (10), `Pillow==11.1.0`, `torch==2.11.0` (`GHSA-rrmf-rvhw-rf47` LOW), and `transformers==5.5.3` (4, incl. `GHSA-x9r9-c232-4q39` HIGH and `GHSA-xrqw-3rrv-vx5w` HIGH).
  - *Fix (`ab679af`)*: Upgraded pins in `requirements.txt` to `pytest==9.2.0`, `pypdf==7.2.0`, `Pillow==13.0.0`, `torch==2.15.0`, and `transformers==5.26.0` (0 OSV CVEs). Re-ran in CI Run `47448023293` (`ab679af`) and Run `47448335872` (`9ff5f35`): `Dependency Vulnerability Audit` **`completed success` (0 findings)**.
- **CI Secret Scan Added & False-Positive Allowlist Configured (`gitleaks v8.30.1`, `.github/workflows/ci.yml`, `.gitleaks.toml`)**:
  - *Added*: `secret-scan` job running pinned `gitleaks` `v8.30.1` (`--redact`) across both tracked working tree (`gitleaks dir .`) and full git history (`fetch-depth: 0`, `gitleaks git .`) with `permissions: contents: read`.
  - *Initial Scan Findings (`78e094b`, Run `47447705443`; verified locally redacted)*: `0` real credentials in tracked files or git history (`311` commits, `44.73 MB`). `gitleaks dir` flagged `27` tracked `generic-api-key` false positives inside `app/data/benchmarks/*.json` (synthetic clinical message-board transcripts) plus `3` local untracked gitignored `.env` lines (not present in CI); `gitleaks git` flagged `28` `generic-api-key` false positives across `app/data/benchmarks/*.json` in history.
  - *Fix (`ab679af`, `9ff5f35`)*: Added `.gitleaks.toml` (`[extend] useDefault = true`) allowlisting documented synthetic/CI/test-only `SECRET_KEY` placeholders (`.github/workflows/ci.yml`, `app/core/config.py`, `tests/`) and synthetic clinical benchmark transcript JSONs (`app/data/benchmarks/.*\.json`). Re-ran in CI Run `47448335872` (`9ff5f35`): `Secret Scan (Tracked Files & Git History)` **`completed success` (0 leaks)**. No secrets were rotated/purged and no git history was rewritten (rotation/history decisions remain with Sumit).
- **Synthetic / Dev Scope & Pending Queues**: All 84-case benchmark (`56/84 = 66.67%` Agentic vs `37/84 = 44.05%` Deterministic; `qwen2.5:3b (local Ollama)`) and 10-case legacy diagnostic results are synthetic/author-labelled dev cases — **not held-out or clinical validation**. `126` concept records + `183` policy records (`309` packets in `app/data/agent_review_v115.json`, zero human decisions), `CRIT-CCTA-01-TECH` (`FAIL`), six v114 criteria, legal review, Route B validation, real-notes validation, and secret rotation decisions remain open. **There is no production-readiness finding.**

## Scan & Regression Evidence

- **Focused Regression & Workflow Suite**: `44/44` passed in `24.64 s` across `test_v123_ci_scans.py`, `test_v122_migration_and_scans.py`, `test_v121_security_and_umls.py`, `test_v120_provenance_and_docs.py`, `test_v119_policy_list.py`, `test_v118_addendum_identity.py`, `test_v117_verification.py`, `test_v116_verification.py`, `test_v115_agent_review.py`, `test_v114_reconciliation.py`, `test_v113_latest_benchmark_report.py`, and `test_benchmark.py`.
- **Queue & Dev Invariance**: `309` packets in `app/data/agent_review_v115.json` (`0` non-null human decisions), `126` concept records, `183` policy records, and 84-case deterministic dev snapshot unchanged.
- **Workflow YAML & Lint**: `yaml.safe_load` on `.github/workflows/ci.yml`, Ruff (`app/core`, `app/schemas`, `tests/test_v123_*.py`), and `node --check app/static/js/app.js` all passed.

## Evidence Table

| Claim | Source Artifact / File | Commit / Head | Test or CI Run ID | Dataset Label & Provenance | Limitation |
| --- | --- | --- | --- | --- | --- |
| Pinned `pip-audit==2.10.1` CI job passes (`0` vulnerabilities) after upgrading 5 `requirements.txt` pins | `.github/workflows/ci.yml`, `requirements.txt` | `9ff5f35` | CI Run `47448335872` job `145443414278` + `test_ci_workflow_has_pinned_dependency_audit_and_secret_scan` | `requirements.txt` (23 pinned packages) | Audits `requirements.txt` pins; no runtime lockfile beyond `requirements.txt` |
| Pinned `gitleaks` `v8.30.1` CI job scans tracked tree + full history (`311` commits) with `--redact` (`0` leaks) | `.github/workflows/ci.yml`, `.gitleaks.toml` | `9ff5f35` | CI Run `47448335872` job `145443414209` + `test_ci_workflow_triggers_on_push_and_pr` | Repo tracked files + git history | Benchmark JSONs & test `SECRET_KEY` placeholders allowlisted; no history rewrite |
| Agentic `56/84` (`66.67%`) vs Deterministic `37/84` (`44.05%`) & `309` queue packets (`126` concept, `183` policy) | `app/data/benchmarks/agentic_v112_pre_6732f50_three_mode_run.json`, `app/data/agent_review_v115.json` | `6732f50` / `045d7c0` (verified on `9ff5f35`) | `test_latest_report_recomputes_four_arm_metrics`, `test_agent_review_preserves_queues_and_deterministic_dev_decisions` | Author-written synthetic dev (`84` cases, `qwen2.5:3b (local Ollama)`) | Not held-out or clinical validation; `CRIT-CCTA-01-TECH` stays `FAIL` |

## Test and Coverage Verification

```powershell
python -m pytest tests/ -v --tb=line --show-capture=no -p no:cacheprovider --cov=app --cov-report=term --cov-fail-under=77
```

- **710 collected, 706 passed, 3 failed, 1 skipped, 0 errors.** Wall time: 425.34 s. Full-suite coverage: **80.25%** (floor: **77%**). Collection arithmetic: `705` baseline + `2` behavior tests (`tests/test_v123_ci_scans.py`) + `3` report guards (`tests/test_v123_report_corrections.py`) = `710`.

### Failing and erroring tests

- FAILED tests/test_v123_report_corrections.py::test_v123_report_states_scans_invariance_and_limits
- FAILED tests/test_v123_report_corrections.py::test_v123_report_cites_report_commit
- FAILED tests/test_v123_report_corrections.py::test_v123_report_states_suite_and_ci_outcome

### Guard pass-after

All three v123 report guards in `tests/test_v123_report_corrections.py` passed after creating and finalizing this report.

## Final CI

- Baseline `1f4272c2db1bcded7f09489896bde49af9a5efa5` Run 47425305696 CarePolicyGuard Enterprise CI/CD completed success
- Implementation `78e094b3e78e60350811c0837f926a5e6f0b3151` Run 47447705443 CarePolicyGuard Enterprise CI/CD completed failure (initial `dependency-audit` and `secret-scan` caught pre-fix findings; `test-and-coverage` failed on pre-report `v123` guards)
- Implementation `ab679af3d5f205a0413ff8823c29c951916f1088` Run 47448023293 CarePolicyGuard Enterprise CI/CD completed failure (`dependency-audit` completed success; `secret-scan` failed on benchmark JSON false positives)
- Implementation `9ff5f35d1086ece84d435800c185814fc9fd8b63` Run 47448335872 CarePolicyGuard Enterprise CI/CD completed failure (`Code Quality & Type Checking` completed success; `Secret Scan` completed success; `Dependency Vulnerability Audit` completed success; `test-and-coverage` failed on pre-report `v123` guards)
- Report `d110e2ffff89bbc95a502681a62c232276c3fda4` Run 47449520162 CarePolicyGuard Enterprise CI/CD completed success (jobs: 145447428101 Code Quality & Type Checking completed success; 145447428263 Unit, Integration & Fuzz Test Suite completed success; 145447428269 Secret Scan (Tracked Files & Git History) completed success; 145447428360 Dependency Vulnerability Audit completed success; 145449708878 Docker Build & Health Verification completed success)
