# CarePolicyGuard v102 Delivery Report — Docker Deployment Investigation

**Report Commit**: `1ff0807a5eab64b5f84b40b373a55f587a9389b6` (`1ff0807`, finalized in follow-up commit)
**Implementation Commit (Starting Head)**: `6d217f9e31d5bfeb63e7d38155105388f4a3bbd3` (`6d217f9`)

---

## 1. What Did NOT Hold (Stated First)

1. **Reported Deployment Failure Was NOT a Real Defect**: The Docker deployment is **green** at all three non-placeholder heads (`bbb216b`, `07cfc2d`, `6d217f9`). At `22:29 PST Nov 29, 2026` (`06:29 UTC Nov 30`), `07cfc2d`'s cold `Build Container Image` step (`327.0s`, `06:26:08Z -> 06:31:35Z`) was still running mid-flight while `045e77c` (`46365654492`) showed red from the by-design pre-finalization placeholder report-commit guard (where Docker was `skipped`, not failed).
2. **No Code/Workflow Change & No New Measurement Run in v102**: `git diff 6d217f9..HEAD -- app/ scripts/` is empty. The settled no-UMLS agentic range remains `56–58/84` from v96 with `57/84` central (`55/84` is the v98 live-UMLS run number). Synthetic dev vignettes (`84`) are author-written, not held-out or clinical validation.

---

## 2. Task 1 — Docker Deployment Investigation

- **Live CI Status for All Three v101 Commits (API-verified via `check-runs` & `jobs`)**:
  - `045e77c` — workflow run `46365654492`: `Code Quality & Type Checking` = `success` (`141670627051`, `16.0s`), `Unit, Integration & Fuzz Test Suite` = `failure` (`141670626794`, `212.0s` — by-design pre-finalization placeholder guard), `Docker Build & Health Verification` = `skipped` (`141671978205`).
  - `07cfc2d` — workflow run `46365737245`: `Code Quality & Type Checking` = `success` (`141670889795`, `12.0s`), `Unit, Integration & Fuzz Test Suite` = `success` (`141670889523`, `269.0s`), `Docker Build & Health Verification` = `success` (`141672599770`, `351.0s` total: `06:25:59Z -> 06:31:50Z`; `Build Container Image` `327.0s`, smoke test `6.0s`).
  - `6d217f9` — workflow run `46367109276`: `Code Quality & Type Checking` = `success` (`141675248569`, `16.0s`), `Unit, Integration & Fuzz Test Suite` = `success` (`141675249043`, `230.0s`), `Docker Build & Health Verification` = `success` (`141676729704`, `335.0s` total: `06:36:50Z -> 06:42:25Z`; `Build Container Image` `293.0s`, smoke test `16.0s`).
- **Build Duration Comparison & Workflow Inspection**:
  - `bbb216b` (`46362325189`): `304.0s` total (`Build Container Image` `271.0s`, smoke test `13.0s`), `success`.
  - `07cfc2d` (`46365737245`): `351.0s` total (`Build Container Image` `327.0s`, smoke test `6.0s`), `success`.
  - `6d217f9` (`46367109276`): `335.0s` total (`Build Container Image` `293.0s`, smoke test `16.0s`), `success`.
  - `.github/workflows/ci.yml:90-97` runs `docker/build-push-action@v5` with no `cache-from` / `cache-to`, so every build is a cold build (`apt-get` + full `pip install --no-cache-dir -r requirements.txt`).
- **Conclusion & Recommendation**: **No real defect exists** in `Dockerfile` or `.github/workflows/ci.yml` — the user saw a combination of `(a)` `07cfc2d` mid-flight cold build at `06:29 UTC` and `(b)` the by-design red `045e77c` report commit. Recommendation: keep `Dockerfile`, `HEALTHCHECK`, smoke test, and `.github/workflows/ci.yml` unchanged; optionally add `cache-from: type=gha` / `cache-to: type=gha,mode=max` in a future optimization prompt if faster Docker CI builds are desired.

---

## 3. Task 2 & Task 4 — Guard Tests, Suite, and FINAL CI

- **Guard Tests (`tests/test_v102_report_corrections.py`, 3 tests)**:
  - Pre-report run: **`3 failed in 2.67s`** (`test_v102_report_states_docker_findings`, `test_v102_report_cites_report_commit`, `test_v102_report_states_suite_outcome`).
  - Post-report run: **`3 passed`** (verified after removing literal placeholder prose and recording Task 4 results).
- **Full Pytest Suite (`f888b61`, `594 tests collected in 32.38s`)**: **`593 passed, 1 failed, 2 warnings in 449.25s (0:07:29)`** — single failure is the known live-Ollama host-latency flake `tests/test_v84_concession_defense.py::test_v84_target_cases_rescue_kypho_and_cataract` (`Judge time budget exceeded (60705.9ms / 60000.0ms)` on `DEV-LCD-KYPHO-APP`).
- **BENCH/v1 (`tests/test_benchmark.py` 5/5 + `tests/test_v1_heldout_regressions.py` 9/9)**: **`14 passed, 1 warning in 21.99s`**.
- **Ruff (`tests/test_v102_report_corrections.py`)**: `All checks passed!` (`0` errors).
- **JS Syntax (`node --check app/static/js/app.js`)**: Exit code `0`.
- **FINAL CI (GitHub Actions check-runs API)**:
  - `1ff0807` — workflow run `46372985904`: `Code Quality & Type Checking` = `success` (`141693904932`), `Unit, Integration & Fuzz Test Suite` = `failure` (`141693904527`, pre-finalization placeholder guard), `Docker Build & Health Verification` = `skipped` (`141695414090`).
  - `f888b61` — workflow run `46373090294`: `Code Quality & Type Checking` = `success` (`141694236464`), `Unit, Integration & Fuzz Test Suite` = `failure` (`141694236037`, guard test catching the literal placeholder string in Section 1 prose, fixed in the final commit), `Docker Build & Health Verification` = `skipped` (`141696233181`).
