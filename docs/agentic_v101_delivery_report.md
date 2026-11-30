# CarePolicyGuard v101 Delivery Report — v84 Host-Latency Flake Investigation & v100 Report CI Correction

**Report Commit**: `045e77ced047daaa7cfd7b0bde86fe4d83760cf2` (`045e77c`, finalized in follow-up commit)
**Implementation Commit (Starting Head)**: `bbb216b5d822cafd6ba471dc10632ebecfe12e0b` (`bbb216b`)

---

## 1. What Did NOT Hold (Stated First)

1. **No Legitimate Fix Exists for the v84 Host-Latency Flake (No Code/Test Changed)**: `tests/test_v84_concession_defense.py::test_v84_target_cases_rescue_kypho_and_cataract` failed again on the host (`1 failed in 83.21s`, `Judge time budget exceeded (66001.3ms / 60000.0ms)` on `DEV-LCD-KYPHO-APP`). Even with `qwen2.5:3b` loaded `100% GPU` (`2.2 GB` on `GeForce GTX 1650 Ti`, `4096 MiB` VRAM), 4–5 full-narrative judge calls exceed the frozen `60.0 s` per-case budget (`app/core/llm_judge.py:201`). Per the v101 prompt, no assertion was weakened and no frozen threshold was changed (`git diff bbb216b..HEAD -- app/ scripts/` is empty).
2. **Synthetic Dev Vignettes Caveat**: All 84 vignettes (`DEV-*`) are synthetic, author-written development cases — not held-out and not clinical validation. The settled no-UMLS agentic range remains `56–58/84` from v96 with `57/84` central (`55/84` is the v98 live-UMLS run number).

---

## 2. Task 1 — v84 Host-Latency Flake Investigation

- **Host Test Run**: `python -m pytest tests/test_v84_concession_defense.py::test_v84_target_cases_rescue_kypho_and_cataract -q` → **`1 failed in 83.21s`** (`Judge time budget exceeded (66001.3ms / 60000.0ms)` on `DEV-LCD-KYPHO-APP`).
- **Host Ollama State & Measured Latency**:
  - `ollama --version`: `0.40.13`; `ollama ps` (loaded): `qwen2.5:3b` (`2.2 GB`, `100% GPU`, `4096` context, `llamacpp`) on `GeForce GTX 1650 Ti` (`2121 MiB / 4096 MiB` VRAM).
  - 4 short-prompt probes (`http://localhost:11434/v1/chat/completions`, `qwen2.5:3b`): `probe_1 = 3820.1 ms`, `probe_2 = 2789.2 ms`, `probe_3 = 2964.1 ms`, `probe_4 = 2938.6 ms` (`mean_probe_ms = 3128.0 ms`, `warm_2_to_4 = 2897.3 ms`).
- **Root Cause**: No code change added judge calls to KYPHO or CATARACT (`v95`: KYPHO `4` calls / `30.87 s`, CATARACT `4` calls / `32.56 s`; `v98`: KYPHO `5` calls / `62.46 s`, CATARACT `3` calls / `69.13 s`). On the host's `4 GB` `GTX 1650 Ti`, full-narrative judge prompts take `~12–16 s` per call (`v96`: `16550.80 ms` mean, `v98`: `16637.67 ms` mean), so 4–5 calls routinely exceed the frozen `60000.0 ms` per-case budget (`app/core/llm_judge.py:201`) even when the model is warm in VRAM.
- **Recommendation**: **No legitimate fix exists** that preserves the live-path assertion and frozen `60.0 s` budget without changing hardware/model. Keep `test_v84_target_cases_rescue_kypho_and_cataract` unchanged and continue allowing this single known host-latency flake in the suite's "effectively green" bar (CI / offline runs pass via the deterministic mocked path).

---

## 3. Task 2 — v100 Report Correction (`docs/agentic_v100_delivery_report.md`)

Added the **v101 Correction Note (Final CI Status for `bbb216b` — Added in Place)** to `docs/agentic_v100_delivery_report.md` (verified via `git grep`, without modifying any v100 numbers), confirmed against the GitHub Actions check-runs API:
- `bbb216b` — workflow run `46362325189`, all 3 jobs `success` (`Docker Build & Health Verification` `141661758308`, `Unit, Integration & Fuzz Test Suite` `141660036144`, `Code Quality & Type Checking` `141660035877`).

---

## 4. Task 3 & Task 5 — Guard Tests, Suite, and FINAL CI

- **Guard Tests (`tests/test_v101_report_corrections.py`, 3 tests)**:
  - Pre-report run: **`3 failed in 2.05s`** (`test_v101_report_states_v100_correction`, `test_v101_report_cites_report_commit`, `test_v101_report_states_v84_findings`).
  - Post-report run (`07cfc2d`): **`3 passed in 1.51s`**.
- **Full Pytest Suite (`07cfc2d`, `591 tests collected in 14.16s`)**: **`590 passed, 1 failed, 2 warnings in 521.01s (0:08:41)`** — single failure is the known live-Ollama host-latency flake `tests/test_v84_concession_defense.py::test_v84_target_cases_rescue_kypho_and_cataract` (`Judge time budget exceeded (68096.5ms / 60000.0ms)` on `DEV-NCD-CATARACT-APP`).
- **BENCH/v1 (`tests/test_benchmark.py` 5/5 + `tests/test_v1_heldout_regressions.py` 9/9)**: **`14 passed, 1 warning in 28.09s`**.
- **Ruff (`tests/test_v101_report_corrections.py`)**: `All checks passed!` (`0` errors).
- **JS Syntax (`node --check app/static/js/app.js`)**: Exit code `0`.
- **FINAL CI (GitHub Actions check-runs API)**:
  - `045e77c` — workflow run `46365654492`: `Code Quality & Type Checking` = `success` (`141670627051`), `Unit, Integration & Fuzz Test Suite` = `failure` (`141670626794`, pre-finalization placeholder guard), `Docker Build & Health Verification` = `skipped` (`141671978205`).
  - `07cfc2d` — workflow run `46365737245`: all 3 jobs `success` (`Docker Build & Health Verification` `141672599770`, `Code Quality & Type Checking` `141670889795`, `Unit, Integration & Fuzz Test Suite` `141670889523`).
