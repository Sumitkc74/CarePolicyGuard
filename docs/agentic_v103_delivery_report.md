# CarePolicyGuard v103 Delivery Report — Docker Layer Caching in CI

**Report Commit**: `2a03186ea9cbaf5396e0f10b7f9d9547e8f2dbd1` (`2a03186`, finalized in follow-up commit)
**Implementation Commit (Starting Head)**: `ed45c13e2d54c60abb2a3fac9fe1d0b70785af05` (`ed45c13`)
**CI Caching Commit**: `b5826386064fc094718ff0be731ac46b7cf1b6dd` (`b582638`)

---

## 1. What Did NOT Hold (Stated First)

1. **First Cached Run (`b582638`) Was Materially Slower Than Uncached Baselines (`1446.0s` vs `304.0s–351.0s`)**: Because the GitHub Actions cache was empty, `b582638` performed a **cold build** plus `cache-to: type=gha,mode=max` export of `~5,953.69 MB` (`6.24 GB`) of multi-stage layers, taking `1446.0s` (`Build Container Image` `1421.0s`, smoke test `3.0s`). **No speedup is claimed from this first run** — the speedup is expected on the **next** push when `cache-from: type=gha` hits the populated cache.
2. **No Adjudication Code or Dockerfile Changed & No New Measurement Run**: `git diff ed45c13..b582638 -- app/ scripts/ Dockerfile` is empty. The settled no-UMLS agentic range remains `56–58/84` from v96 with `57/84` central (`55/84` is the v98 live-UMLS run number). Synthetic dev vignettes (`84`) are author-written, not held-out or clinical validation.

---

## 2. Task 1 — Docker Layer Caching (`.github/workflows/ci.yml`)

- **Change**: Added two lines to the `Build Container Image` step's `with:` block in `.github/workflows/ci.yml`:
  - `cache-from: type=gha`
  - `cache-to: type=gha,mode=max`
- **Validation**: `yaml.safe_load` succeeded; `git diff` confirmed only those two lines were added in `.github/workflows/ci.yml` (no other workflow, `Dockerfile`, health-check, smoke-test, or adjudication file changed).
- **CI Verification (`b582638`, workflow run `46378462586`)**:
  - `Code Quality & Type Checking` (`141711542986`): `completed/success` (`14.0s`).
  - `Unit, Integration & Fuzz Test Suite` (`141711542591`): `completed/success` (`263.0s`).
  - `Docker Build & Health Verification` (`141713465937`): `completed/success` (`1446.0s` total; `Build Container Image` `1421.0s`, Step 5 health/smoke test `3.0s`).
- **Actions Cache Written (`GET /repos/Sumitkc74/CarePolicyGuard/actions/caches` & `actions/cache/usage`)**:
  - `14` new BuildKit cache entries written (`index-buildkit-1-f921bd05#1` `6,754` B plus `13` `buildkit-blob-1-sha256:*` entries, largest `buildkit-blob-1-sha256:215de560...` at `3,057,532,383` B / `2915.89 MB` and `buildkit-blob-1-sha256:3a6a2541...` at `3,057,506,981` B / `2915.87 MB`; BuildKit entries total `6,242,893,174` B / `5953.69 MB`).
  - Total active repo cache usage: `6,690,823,774` bytes (`6.23 GiB` / `6.69 GB` across `16` entries, fitting within GitHub's `10 GB` per-repo limit).

---

## 3. Task 2 & Task 4 — Guard Tests, Suite, and FINAL CI

- **Guard Tests (`tests/test_v103_report_corrections.py`, 3 tests)**:
  - Pre-report run: **`3 failed in 2.05s`** (`test_v103_report_states_caching_change`, `test_v103_report_cites_report_commit`, `test_v103_report_states_suite_outcome`).
  - Post-report run (`84e767f`): **`3 passed in 1.67s`**.
- **Full Pytest Suite (`84e767f`, `597 tests collected in 19.75s`)**: **`596 passed, 1 failed, 2 warnings in 438.82s (0:07:18)`** — single failure is the known live-Ollama host-latency flake `tests/test_v84_concession_defense.py::test_v84_target_cases_rescue_kypho_and_cataract` (`Judge time budget exceeded (60866.9ms / 60000.0ms)` on `DEV-LCD-KYPHO-APP`).
- **BENCH/v1 (`tests/test_benchmark.py` 5/5 + `tests/test_v1_heldout_regressions.py` 9/9)**: **`14 passed, 1 warning in 23.41s`**.
- **Ruff (`tests/test_v103_report_corrections.py`)**: `All checks passed!` (`0` errors).
- **JS Syntax (`node --check app/static/js/app.js`)**: Exit code `0`.
- **FINAL CI (GitHub Actions check-runs & jobs API)**:
  - `b582638` — workflow run `46378462586`: all 3 jobs `success` (`Code Quality & Type Checking` `141711542986` `14.0s`, `Unit, Integration & Fuzz Test Suite` `141711542591` `263.0s`, `Docker Build & Health Verification` `141713465937` `1446.0s` cold build + cache export).
  - `2a03186` — workflow run `46382689516`: `Code Quality & Type Checking` = `success` (`141725323682`, `14.0s`), `Unit, Integration & Fuzz Test Suite` = `failure` (`141725323863`, `247.0s` — pre-finalization placeholder guard), `Docker Build & Health Verification` = `skipped` (`141727277697`).
  - `84e767f` — workflow run `46382800622`: all 3 jobs `success` (`Code Quality & Type Checking` `141725699249` `23.0s`, `Unit, Integration & Fuzz Test Suite` `141725699771` `260.0s`, `Docker Build & Health Verification` `141727775049` `309.0s`).
