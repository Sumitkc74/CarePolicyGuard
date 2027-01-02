# CarePolicyGuard

### Policy-Aware Multi-Agent Clinical Evidence & Coverage Verification Engine

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg)](https://fastapi.tiangolo.com)
[![Privacy/Security Safeguards](https://img.shields.io/badge/Privacy%2FSecurity-Safeguards-informational.svg)](docs/SECURITY_PRIVACY.md)
[![Audit Grounding](https://img.shields.io/badge/Evidence-Character--Anchored%20Spans-informational.svg)](docs/ARCHITECTURE.md)

**CarePolicyGuard** is an open-source research prototype that checks a
(synthetic) clinical note against curated Centers for Medicare & Medicaid
Services (CMS) National/Local Coverage Determinations (NCDs/LCDs), cites the
exact note text behind each criterion, and defers to a human when the
evidence is not strong enough. It is a coverage **pre-check**, not a payer
determination.

> **Current benchmarks are on synthetic/author-labelled dev sets only;
> not held-out, clinically validated, or production-ready.** The hosted demo is
> synthetic-only — do not enter real patient data.

**AI-assisted development.** AI tools helped run and analyze multi-agent
evaluations, iterate across project versions, and develop and execute tests.

## Problem

Prior-authorization review fails in two directions: false approvals (care
approved before CMS waiting periods or despite exclusions, with patient and
False Claims Act / RAC clawback risk) and ungrounded denials (a model
hallucinates a threshold or misreads an abbreviation). Conversational AI
summaries are also weak audit evidence: reviewers need exact quotes and
dates traceable to the source record. Detail:
[docs/RESEARCH_METHODOLOGY.md](docs/RESEARCH_METHODOLOGY.md).

## Solution

A bounded multi-agent pipeline instead of one monolithic LLM call:

1. **Retrieve** candidate CMS policies for the note (hybrid BM25 + SapBERT
   embeddings, reciprocal-rank fusion).
2. **Evaluate** each criterion deterministically first; a local LLM may only
   *propose* evidence, behind exact-span, semantic, and verifier gates. It
   cannot overwrite rule-based determinations.
3. **Verify** adversarially: cited quotes must exist verbatim at the cited
   character offset (exact-span grounding proves the quote exists, not that
   it semantically supports the criterion — that is checked separately and
   can still err).
4. **Abstain or decide**: below the operative threshold
   ($\tau = 0.858$, provisional, dev-derived, not a calibrated probability)
   the case is deferred to a human. Every output stays a draft until a
   licensed clinician signs off.
5. **Packet**: draft prior-auth-style packet / appeal letter for clinician
   review; no direct payer submission is claimed.

An append-only, tamper-evident SHA-256 audit ledger records each run.
Tamper-evident means later alteration is detectable when the hash is
re-checked; it does not prevent alteration or prove a decision was correct.

## Architecture summary

Modular monolith: FastAPI backend (`app/api`), domain services
(`app/services`), agents/pipeline (`app/agents`), plain HTML/CSS/JS frontend
(`app/static`, utility modules loaded before `app.js`), SQLAlchemy storage
(SQLite locally, PostgreSQL in Docker Compose), Alembic migrations.
Execution modes: `deterministic` (default), `declarative` (policy-as-data),
and `state_machine` (experimental, weaker — not equivalent). Hosted demo:
Render free Docker service (`Dockerfile.slim`), Gemini on synthetic data
only. Local evaluation used Qwen2.5-3B via Ollama; hosted and local results
are not interchangeable. Real notes belong on local Ollama only.
Detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Results (read the caveats)

| Set | Result | Caveat |
| :--- | :--- | :--- |
| Author-labelled synthetic dev, n=84 (v140, agentic) | 59/84 concordant, 0 false approvals observed, 25 deferrals | In-sample dev fit; deterministic/declarative arms scored 41/84, 37/84, 47/84 on the same set |
| Synthetic BENCH vignettes, n=10 | 10/10, 2 safe deferrals | Tiny regression baseline; saturated, measures no generalization |
| External frozen PriorAuthBench subset, n=78 | 33/78 concordant, 50/78 deferred, **3/14 false approvals** | The dev-set "no false approvals" observation does **not** hold externally |
| criteria-gym dev120 (frozen) | 2/120 concordant, 116/120 deferred, 2/60 false approvals | Extraction/mapping on structured-JSON facts is the bottleneck |

Full tables, ablations, tau derivation, and per-case breakdowns:
[BENCHMARKS.md](BENCHMARKS.md) and
[docs/BENCHMARK_SUMMARY.md](docs/BENCHMARK_SUMMARY.md).

## Limitations

- **Scope & Human Sign-Off Gate Notice**: evaluations check documented
  records against curated CMS criteria only — not plan-specific benefits,
  supplemental payer policies, or real-time eligibility. Recommendations
  are not official payer determinations; an authorized licensed clinician
  must review and sign off before any determination leaves the system.
- **Sufficiency Scores vs Probability**: numeric scores are documented
  criteria-sufficiency weights, not calibrated probabilities. Tau 0.858 is
  provisional and dev-derived.
- No independent held-out or clinical validation exists yet; synthetic
  results do not imply accuracy on real hospital EHRs (OCR noise,
  conflicting notes, unmodeled edge cases).
- Policy catalog dates/versions are not all source-verified against CMS;
  see [docs/POLICY_PROVENANCE.md](docs/POLICY_PROVENANCE.md) before relying
  on any effective date or version.
- Safeguards are not HIPAA compliance or certification; that depends on the
  operator, hosting, and agreements. See
  [docs/SECURITY_PRIVACY.md](docs/SECURITY_PRIVACY.md) and
  [SECURITY.md](SECURITY.md).

## Documentation map

| Doc | What is in it |
| :--- | :--- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Pipeline/agents, execution modes, features, design decisions, directory structure |
| [docs/RESEARCH_METHODOLOGY.md](docs/RESEARCH_METHODOLOGY.md) | Problem detail, dataset provenance, research questions, references |
| [BENCHMARKS.md](BENCHMARKS.md) · [docs/BENCHMARK_SUMMARY.md](docs/BENCHMARK_SUMMARY.md) | Benchmark tables, ablations, external/dev120 results in full |
| [docs/SECURITY_PRIVACY.md](docs/SECURITY_PRIVACY.md) · [SECURITY.md](SECURITY.md) | Roles/redaction, audit seal, demo-account and bootstrap rules |
| [docs/POLICY_PROVENANCE.md](docs/POLICY_PROVENANCE.md) · [docs/OFFICIAL_CMS_IDS.md](docs/OFFICIAL_CMS_IDS.md) | CMS source mapping, version/effective-date provenance, validation |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) · [docs/DOCKER_SMOKE_TEST.md](docs/DOCKER_SMOKE_TEST.md) | Full quickstart, env vars, Docker, migrations, backup/restore |

## Quickstart

```bash
git clone https://github.com/Sumitkc74/CarePolicyGuard.git
cd CarePolicyGuard
python -m venv venv
# Windows: .\venv\Scripts\activate   ·   Linux/macOS: source venv/bin/activate
pip install -r requirements.txt

# Required secret — no default fallback; startup aborts if missing/insecure.
# Generate one and set it in your shell or a local .env (never commit .env):
python -c "import secrets; print(secrets.token_urlsafe(48))"
# Linux/macOS: export SECRET_KEY=<generated value>
# Windows PowerShell: see docs/DEPLOYMENT.md for the exact syntax.

pytest tests/ -v
uvicorn main:app --host 127.0.0.1 --port 8000 --reload
# UI: http://127.0.0.1:8000  ·  API docs: http://127.0.0.1:8000/docs
```

Docker Compose, database migrations/backup, secret rotation, and
demo-account rules: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## License & third-party data attribution

- **License**: MIT (see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE)).
- **Terminology (UMLS / NLM)**: clinical terminology normalization and
  optional UMLS CUI lookups reference the Unified Medical Language System,
  maintained by the U.S. National Library of Medicine.
- **Policy text (CMS)**: NCD/LCD policy texts and identifiers are sourced
  from the CMS Medicare Coverage Database (MCD).
