# CarePolicyGuard 
### Policy-Aware Multi-Agent Clinical Evidence & Coverage Verification Engine

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg)](https://fastapi.tiangolo.com)
[![Tests Passing](https://img.shields.io/badge/Tests-835%20Suite-brightgreen.svg)](tests/)
[![Privacy/Security Safeguards](https://img.shields.io/badge/Privacy%2FSecurity-Safeguards-informational.svg)](#security-privacy--privacysecurity-safeguards)
[![Audit Grounding](https://img.shields.io/badge/Evidence-Character--Anchored%20Spans-informational.svg)](#4-agent-pipeline-specification)

**CarePolicyGuard** is an open-source clinical verification and audit research system designed to explore automated checking and audit support for electronic health record (EHR) evaluations against **Centers for Medicare & Medicaid Services (CMS)** National Coverage Determinations (NCDs) and Local Coverage Determinations (LCDs). *(Current benchmarks are on synthetic/author-labelled dev sets only; not held-out, clinically validated, or production-ready.)*

By replacing monolithic, hallucination-prone Large Language Models with a **verifiable 4-stage multi-agent pipeline**, byte-for-byte character grounding, and **abstention gates (operative $\tau = 0.858$, provisional)**, CarePolicyGuard aims to reduce false approvals and ungrounded claim denials — no false approvals were observed on the synthetic dev sets reported below (n=10 BENCH, n=84 v140 dev; not held-out or clinically validated) — while routing contentious medical edge cases to human clinical auditors.

**AI-assisted development.** AI tools helped run and analyze multi-agent evaluations, iterate across project versions, and develop and execute tests.

---

## Table of Contents
1. [The Healthcare Problem](#the-healthcare-problem)
2. [Data & Benchmark Provenance](#data--benchmark-provenance)
3. [3-Tier Research-Oriented Clinical Architecture & Multi-Agent Pipeline](#3-tier-research-oriented-clinical-architecture--multi-agent-pipeline)
4. [4-Configuration Empirical Research Benchmark](#4-configuration-empirical-research-benchmark)
5. [Case-by-Case Benchmark Breakdown (10 Vignettes)](#case-by-case-benchmark-breakdown-10-vignettes)
6. [Security, Privacy & Privacy/Security Safeguards (RBAC)](#security-privacy--privacysecurity-safeguards)
7. [Research-Oriented Clinical Automation Features](#research-oriented-clinical-automation-features)
8. [Architectural Decisions & Technology Stack Justifications](#architectural-decisions--technology-stack-justifications)
9. [Architectural Positioning Relative to Prior Authorization Paradigms](#architectural-positioning-relative-to-prior-authorization-paradigms)
10. [Directory Structure](#directory-structure)
11. [Quickstart & Installation](#quickstart--installation)
12. [Demo Evaluation Accounts & Security Notice](#demo-evaluation-accounts--security-notice)
13. [Academic & Regulatory References](#academic--regulatory-references)

---

## The Healthcare Problem

In modern healthcare prior authorization and utilization review:
1. **The False Claims Act & RAC Clawback Risk**: Overconfident AI systems that issue "false approvals" on unindicated surgical procedures (e.g., implanting an ICD prior to the statutory 40-day post-MI waiting period) subject patients to invasive surgery and expose hospital health systems to massive retrospective recoupments from Medicare Recovery Audit Contractors (RACs) and Department of Justice False Claims Act penalties.
2. **Ungrounded Prior-Authorization Denials**: Monolithic LLMs routinely hallucinate diagnostic thresholds or misinterpret clinical abbreviations (confusing HFpEF $\text{LVEF } > 50\%$ with HFrEF $\le 35\%$, or ignoring documented medication intolerances like ACEi angioedema), improperly denying medically necessary care.
3. **The Audit Evidence Gap**: Conversational AI summaries alone are weak audit evidence. Audit review typically requires **exact, character-level quotes and dates** traceable to the source patient record.

CarePolicyGuard explores this gap through **rule-based extraction**, **adversarial slice verification**, and **tamper-evident SHA-256 chain-of-custody hashes over versioned inputs**.

> [!IMPORTANT]
> **Operational Scope & Human Sign-Off Gate Notice**:
> * **Coverage Pre-Check Scope**: System evaluations check documented clinical records against curated statutory CMS criteria. They do **not** check plan-specific benefit structures, supplemental payer policies, or real-time patient eligibility.
> * **Mandatory Clinical Sign-Off**: System recommendations do not constitute official payer determinations. An authorized licensed clinician must independently review and sign off before any determination leaves the system.
> * **Audit Trail Meaning**: The tamper-evident SHA-256 hash is designed to make post-creation alteration detectable when the stored hash is re-checked, and versioned inputs/configuration record provenance for re-checking a run. It does not prevent alteration, guarantee deterministic reproduction, or show that a clinical decision was medically correct.
> * **Sufficiency Scores vs Probability**: System numeric scores reflect documented criteria sufficiency weights, not calibrated probabilities. True probability calibration requires unseen held-out validation data via the `CalibrationHarness`.

---

## Data & Benchmark Provenance

### 1. CMS Medicare Coverage Database (MCD)
All coverage criteria, statutory rules, diagnostic cutoffs, and exclusion definitions are imported directly from official CMS policy documents:
* **CMS NCD 20.4**: *Implantable Automatic Defibrillators (ICDs)* (Effective 2018-02-15) — Mandates $\text{LVEF} \le 35\%$, NYHA Class II/III, $\ge 90$ days GDMT, post-event waiting periods ($> 40$ days post-MI, $> 90$ days post-CABG/PCI), and absence of cardiogenic shock.
* **CMS LCD L33829**: *Positive Airway Pressure (PAP) Devices for Sleep Apnea* (Noridian, CGS, Palmetto, Novitas DME MACs) — Mandates $\text{AHI} \ge 15$ events/hr or $\text{AHI } 5\text{--}14$ with documented hypertension, stroke, or excessive daytime sleepiness.
* **CMS NCD 20.33**: *Transcatheter Aortic Valve Replacement (TAVR)* — Requires severe symptomatic aortic stenosis ($\text{AVA} \le 1.0\text{ cm}^2$, mean gradient $\ge 40\text{ mmHg}$, peak velocity $\ge 4.0\text{ m/s}$) with multidisciplinary Heart Team consultation.
* **CMS NCD 220.13**: *Percutaneous Left Atrial Appendage Closure (LAAC / Watchman)* — Requires non-valvular atrial fibrillation with high thromboembolic risk ($\text{CHA}_2\text{DS}_2\text{-VASc} \ge 2$) and high bleeding risk ($\text{HAS-BLED} \ge 3$ or contraindication to oral anticoagulation).
* **CMS NCD 20.29**: *Hyperbaric Oxygen Therapy (HBOT) for Diabetic Wounds* — Mandates Wagner Grade III or deeper tissue involvement failing $\ge 30$ days of standard conservative wound therapy.
* **CMS NCD 240.2**: *Home Use of Oxygen* — Severe arterial hypoxia ($\text{PaO}_2 \le 55\text{ mmHg}$ or $\text{SpO}_2 \le 88\%$).

### 2. Clinical Benchmark Vignette Dataset
The **10 benchmark clinical vignettes** (`BENCH-01` through `BENCH-10`) were engineered as synthetic vignettes modelled on edge cases across cardiology, pulmonology, electrophysiology, and wound care:
* **Clinical Guideline Alignment**: Synthesized according to clinical practice guidelines from the **American College of Cardiology / American Heart Association (ACC/AHA)**, the **Heart Failure Society of America (HFSA)**, the **American Academy of Sleep Medicine (AASM)**, and the **Undersea and Hyperbaric Medical Society (UHMS)**.
* **RAC & MAC Audit Denial Patterns**: Models documented Medicare audit failure modes documented by CMS Comprehensive Error Rate Testing (CERT) reports, including premature evaluations (< 40 days post-MI), missing baseline diagnostic metrics, and documented drug contraindications.
* **Privacy/security safeguards (Safe-Harbor-style de-identification, cf. 45 CFR § 164.514(b)(2))**: The vignettes are synthetic and designed to avoid real patient identifiers; the 18 HIPAA identifier types (names, dates except year, geographic subdivisions, MRNs, SSNs) are synthetically generated or masked. This is a design safeguard, not a claim of HIPAA compliance or certification.

---

## 3-Tier Research-Oriented Clinical Architecture & Multi-Agent Pipeline

![CarePolicyGuard System Architecture Flow](assets/system_architecture_diagram.png)

CarePolicyGuard is structured as a research-oriented **3-Tier Neuro-Symbolic Multi-Agent Architecture** designed to separate client presentation, multi-agent orchestration, and data/audit handling:

```
+------------------------------------+
| 1. PRESENTATION TIER               |
| Technology: HTML5, CSS3, ES6       |
| Role: Clinician UI, Queue, Sign-Off|
+-----------------+------------------+
                  |
                  |  [Submits Patient Note]
                  v
+-----------------+------------------+
| 2. BACKEND & GATEWAY TIER          |
| Technology: FastAPI, Python 3.12   |
| Role: Async Gateway & PHI Masking|
+--------+------------------+--------+
         |                  |
         | [Top Branch]     | [Bottom Branch]
         v                  v
+--------+---------+   +----+--------------+
| 3A. RETRIEVAL    |   | 3B. AGENT 2 & 3   |
| Technology:      |   | Technology:       |
| BM25 + Dense RRF |   | Tool Chooser,     |
| Curated MCD 50   |   | Multi-Round Debate|
| Role:            |   | Role:             |
| Policy Discovery |   | Extract & Dispute |
+--------+---------+   +----+--------------+
         |                  |
         | [Merged Graph]   | [Merged Graph]
         +--------+---------+
                  |
                  v
+-----------------+------------------+
| 4. ABSTENTION GATE (PROVISIONAL)   |
| Technology: Selective Risk (tau*)  |
| Role: Provisional vs Human Deferral|
+-----------------+------------------+
                  |
                  |  [Stores & Exports]
                  v
+-----------------+------------------+
| 5. DATA & AUDIT GOVERNANCE         |
| Technology: SQLAlchemy, SHA-256    |
|             HL7 FHIR R4 JSON       |
| Role: Relational DB & Ledger       |
+------------------------------------+
```

### Neuro-Symbolic Multi-Agent Specifications

Unlike fixed pipeline stages, CarePolicyGuard's agents make bounded tool-selection decisions, engage in multi-round adversarial debates, and operate behind rule-based bounding gates:

#### Agent 1: Policy Retrieval (`app.agents.policy_retriever`)
* **Autonomous Decision**: Autonomously discovers and ranks candidate Medicare coverage policies for an unlabelled clinical note across the 50-policy catalog.
* **Tools**: `HybridPolicyRetriever` executing BM25Okapi lexical retrieval, clinical concept domain embeddings, and Reciprocal Rank Fusion (RRF) with dense concept expansion (e.g. meniscus, orthosis, arthroscopy).
* **Inputs & Outputs**: Input: PHI-sanitized patient EHR note. Output: Top-ranked governing policy candidates, match scores, and structured policy criteria definitions.
* **Bounding Gate**: Relevance cutoff threshold; falls back to explicit user-specified policy or default coverage rules when query ambiguity exceeds retrieval confidence.

#### Agent 2: Criteria Evaluator & Tool Chooser (`app.agents.criteria_evaluator`)
* **Autonomous Decision**: For each criterion in the active policy, Agent 2 autonomously decides which extraction method(s) to call based on detected syntactic and semantic ambiguity.
* **Tools**: Procedural deterministic extractors, calendar `TimelineAnalyzerService`, `ClinicalScopeAnalyzer` (ConText NegEx/experiencer detector), and local `LLMProposalAgent` (`qwen2.5:3b` via Ollama).
* **Inputs & Outputs**: Input: Structured criterion definition, sanitized EHR text. Output: `CriterionAssessment` containing character-anchored `verified_spans`, sufficiency score, and an explicit `tool_selection` audit trail (`methods_tried`, `order`, `selection_rationale`).
* **Bounding Gate**: **Deterministic Priority Invariant**: Deterministic extractors stand first. The local LLM acts exclusively as a candidate proposer behind 3 strict deterministic gates (Gate A: exact character slice, Gate B: 5-dimension semantic check, Gate C: Agent 3 veto) and is not permitted by design to overwrite or downgrade rule-based determinations.

#### Agent 3: Adversarial Verifier & Debate Loop (`app.agents.adversarial_verifier`)
* **Autonomous Decision**: Independently audits proposed evidence spans and initiates a bounded multi-round debate loop (up to 3 rounds) challenging suspicious findings, offset drifts, and potential omissions.
* **Tools**: Byte-exact slice verifier (`assert ehr[start:end] == span.text`), ConText negation scope analyzer, autonomous offset drift healer, and multi-round debate state manager.
* **Inputs & Outputs**: Input: `CriterionAssessment`, criterion definition, sanitized EHR text. Output: `VerificationAuditResult`, healed spans, recalibrated sufficiency score, and `debate_rounds` audit log.
* **Bounding Gate**: **Debate Ceiling & Concession Protocol**: Unchallenged criteria bypass the debate loop with 0 extra overhead. In challenged criteria, Agent 2 must defend with evidence or concede; if unresolved after 3 rounds, the debate ceiling defers the criterion to human auditor review.

#### Agent 4: Abstention Gate (Provisional Threshold) & Queue Prioritizer (`app.agents.abstention_gate`)
* **Bounded Decision**: Decides whether to produce a provisional determination (`APPROVED`, `DENIED`) or defer to human clinical auditor review (`DEFERRED_TO_HUMAN`), using a provisional dev-derived threshold, and prioritizes the clinical audit work queue. Outputs remain non-releasable without licensed clinical sign-off (see Bounding Gate below).
* **Tools**: Selective risk calibration harness (`derive_candidate_tau`), statutory policy risk priority model, and longitudinal deferral outcome logger (`deferral_outcomes_log.jsonl`).
* **Inputs & Outputs**: Input: Criterion assessments, adversarial verification audits, timeline results, and billing validations. Output: Final adjudication decision, candidate tau analysis (`derived-on-development-data`), and prioritized deferral queue ranking.
* **Bounding Gate**: **Rule-Based Safety Gate**: The gate is designed to block approvals when any inclusion is unmet or an exclusion is verified. Operating threshold $\tau = 0.858$ (provisional, dev-derived) is operative; 0.85 is only the emergency fallback. All outputs remain non-releasable `PROVISIONAL` until licensed clinical sign-off is recorded.

#### Agent 5: Defense Packet & Appeal Generator (`app.agents.packet_generator`)
* **Bounded Decision**: Drafts structured prior-authorization-style packets and peer-to-peer appeal letters for clinician review based on adjudication outcomes and CARC/RARC billing codes.
* **Tools**: Da Vinci PAS FHIR bundle compiler, CARC/RARC code cross-referencer, CMS statutory citation engine.
* **Inputs & Outputs**: Input: `FinalAdjudication` bundle. Output: `CMSCoveragePacket` and `PeerToPeerAppealLetter`.
* **Bounding Gate**: Mandatory human clinician attestation and NPI binding before any external use or transmission; no direct payer/MAC integration is claimed (experimental interoperability only).

### Scientific Framing & Honest Research Alignment

To maintain strict scientific integrity, CarePolicyGuard's documentation adheres to honest definitions:
1. **Sufficiency Scores vs Probability Calibration**: Numerical scores (`sufficiency_score`) reflect deterministic criteria sufficiency weights, not empirical Bayesian posterior probabilities. When candidate thresholds are derived via `CalibrationHarness`, they are explicitly labeled `derived-on-development-data` and reported alongside operative $\tau = 0.858$ (provisional), never presented as solved medical probability calibration on open hospital records.
2. **Curated Policy Discovery vs Open-Domain RAG**: Policy retrieval operates over a curated, verified catalog of Centers for Medicare & Medicaid Services (CMS) coverage policies, not an unconstrained vector-database web retrieval system. All provenance references are verified against the live CMS Medicare Coverage Database (MCD).
3. **Local-First AI (when so configured)**: AI proposals can execute via a local Ollama instance (`qwen2.5:3b`) with remote egress disabled (`ENABLE_REMOTE_LLM_EGRESS=False`); in that configuration, proposal requests are not sent to external LLM endpoints. Operators must verify their own deployment configuration — this is a privacy/security safeguard, not a guarantee about every deployment.

### Research Questions & Multi-Agent Evaluation Plan

* **RQ1 (Neuro-Symbolic Safety)**: Can a multi-agent neuro-symbolic architecture with gated local LLM proposers reduce observed false approvals on Medicare coverage criteria compared to monolithic zero-shot LLMs, on synthetic dev sets?
  * *Method*: Comparative evaluation across Configuration A (local zero-shot LLM), Configuration B (single-pass ablation), Configuration C (un-gated multi-agent), and Configuration D (gated multi-agent with $\tau = 0.85$).
* **RQ2 (Autonomous Debate & Evidence Faithfulness)**: Does an autonomous tool-choosing evaluator paired with a multi-round adversarial debate loop improve character-level evidence grounding and resolve offset drift without increasing false positive risk?
  * *Method*: Measuring gate pass rates, offset drift healing frequency, and concession rates across synthetic development vignettes.
* **RQ3 (Selective Risk Trade-Off)**: How does selective risk thresholding ($\tau = 0.85$) balance autonomous coverage throughput against clinical audit safety?
  * *Method*: Deriving empirical candidate thresholds under strict 0% false approval constraints and evaluating selective risk-coverage curves.

### Execution Engines & Operational Modes

CarePolicyGuard supports three execution modes via `execution_mode`:
* **`deterministic` (Default)**: Procedural clinical rules pipeline executing deterministic regex patterns, unit-anchored cutoffs, and longitudinal timeline analysis for synthetic/dev evaluation.
* **`declarative` (Policy-as-Data)**: Zero-code schema-driven policy execution engine ([app/services/declarative_engine.py](app/services/declarative_engine.py)). Ingests typed criterion definitions (`NUMERIC_THRESHOLD`, `TEMPORAL_DURATION`, `EXCLUSION_SYMPTOM`, `FINDING_PRESENCE`) directly from versioned JSON files without requiring Python code changes.
* **`state_machine` [EXPERIMENTAL]**: Multi-pass candidate extractor with explicit state transitions ([app/agents/state_machine.py](app/agents/state_machine.py)).
  > [!WARNING]
  > **Experimental Mode Notice**: State-machine mode is explicitly labeled **EXPERIMENTAL**. Evaluation on unconstrained clinical phrasing demonstrated lower precision and safety vulnerabilities compared to the declarative and deterministic engines. It should not be presented as equivalent to the primary deterministic and declarative engines.

---

## 4-Configuration Empirical Research Benchmark

The benchmark framework evaluates CarePolicyGuard against three conventional clinical AI architectures across 40 discrete evaluations on curated synthetic Medicare coverage vignettes ($n=10$). For full technical details and formulas, see [BENCHMARKS.md](BENCHMARKS.md).

> [!IMPORTANT]
> **Dataset & Scope Notice**:
> The 100% accuracy and 0% false approval figures below are measured strictly on **BENCH-01..10 ($n=10$)**, a synthetic benchmark covering specific Medicare statutory criteria, temporal waiting periods, and exclusions. These numbers do **not** imply 100% accuracy on real-world hospital EHRs (which feature noisy OCR, multi-provider documentation conflicts, unstructured attachments, and unmodeled clinical edge cases).

| Metric | Config A: Zero-Shot Baseline (Real Local Model) | Config B: Single-Pass RAG (Ablation) | Config C: Multi-Agent (No Gate Ablation) | Config D: CarePolicyGuard (Proposed) |
| :--- | :---: | :---: | :---: | :---: |
| **Architecture** | Qwen2.5-3B-Instruct via Ollama (Local) | Retrieval without Timeline Engine | Multi-Agent Extraction (Forced Binary) | 4-Stage Multi-Agent + Gate ($\tau=0.85$) |
| **Diagnostic Accuracy ($n=10$)** | 80.0% (8/10) | 70.0% (7/10) | 80.0% (8/10) | **100.0% (10/10)** |
| **Exact-Span Grounding (quote exists at offset; not semantic support)** | 61.5% | 73.5% (`25/34` spans) | 100.0% (`37/37` spans) | **100.0% (`39/39` audits — different denominator; empty-span audits count as grounded)** |
| **Expected Calibration Error (ECE)** | 0.120 ($n=10$) | 0.219 (Miscalibrated, $n=10$) | 0.121 (Moderate, $n=10$) | **0.067 ($n=8$ covered subset)** |
| **Safe Deferral Rate (Abstentions)** | 0.0% (Forced Binary) | 0.0% | 0.0% | **20.0% (2/10 Safe Deferral on Ambiguity)** |
| **False Approval Rate (observed, n=4 ineligible)** | **0.0%** (0/4) | **50.0%** (2/4, premature GDMT & post-MI) | **0.0%** (0/4, forced denials) | **0.0% (0/4 observed; tiny synthetic set, not proof of zero risk)** |
| **False Denial Rate** | 20.0% (2/10, forced denial on omissions) | 10.0% (1/10) | 20.0% (2/10) | **0.0% (0/10)** |
| **Overall Clinical Safety Score** | **0.433** | **0.402** | **0.704** | **0.933** |
| **Average Latency** | ~12,256 ms (Local GPU Neural) | ~1 ms | ~1 ms | **~34 ms (In-Process Neuro-Symbolic)** |

> [!NOTE]
> **Ablation Provenance & Calibration Clarification:**
> - **Execution**: The benchmark configurations are executed via [app/agents/empirical_harness.py](app/agents/empirical_harness.py). Config A is executed live against a local open model (`qwen2.5:3b` via Ollama at `http://localhost:11434/v1/chat/completions`, temperature 0.0, zero cloud egress) with raw runs persisted to [app/data/benchmarks/baseline_llm_raw_runs.json](app/data/benchmarks/baseline_llm_raw_runs.json). Config B ablates `TimelineAnalyzerService` by bypassing statutory waiting periods (e.g., post-MI 40d, GDMT 90d). Config C ablates adversarial verification and forces binary decisions ($\tau = 0.0$). Config D is the full proposed neuro-symbolic framework ($\tau = 0.85$).
> - **Confidence Scores**: Evaluator confidences are deterministic sufficiency weights assigned by rules and regex matchers, not empirical Bayesian posterior probabilities.
> - **Operative Abstention Gate $\tau = 0.8580$ (provisional synthetic dev-derived, $n=18$ operative / $n=36$ diagnostic, not independently validated; emergency fallback $0.85$ is not derived)**:
>   - **Value Parameters (CUU):** $B_{\text{correct}} = 1.0$, $C_{\text{FA}} = 10.0$ (10x safety asymmetry), $C_{\text{FD}} = 2.0$, $C_{\text{defer}} = 0.25$.
>   - **Expected Utility:** $\text{EU}(\text{decide} \mid p) = p B_{\text{correct}} - (1-p) C_{\text{FA}}$, $\text{EU}(\text{defer}) = -C_{\text{defer}} \implies p^* = \frac{10.0 - 0.25}{1.0 + 10.0} = 0.8864$ ($\text{logit}(p^*) = 2.054485$).
>   - **Pre-Registered Derivation Comparison (`app/core/tau_value_model.py`, `app/data/tau_value_model_v131.json`):** Comparing v135 (`0.8580`, $n=18$ BENCH/v1) vs v137 (`0.9245`, $n=36$ homogeneous agentic `synthetic_calibration_v137_scores.json`), both are homogeneous and achieve `FA = 0`, `FD = 0`. v137 achieves lower OOF ECE (`0.0443` vs `0.0919`), but v135 wins on OOF coverage (`10/18 = 55.6%` vs `9/36 = 25.0%`) and deferral cost inside the `0.65–0.92` calibration plateau (`22/36` concordant, `18.5` CUU excess-defer utility vs `21/36`, `17.25` CUU at `0.9245`). Accordingly, `0.8580` is **operative** (`provisional = True`) and `0.9245` is retained as **diagnostic** with full derivation and `0.65–0.95` (step `0.01`) sweep curve in `/api/v1/admin/tau-derivation`.
>   - **Academic Basis (supports methodology only, not any specific number):** Chow (1970) optimal reject rule; El-Yaniv & Wiener (2010) / Geifman & El-Yaniv (2017) selective classification; Platt (1999) logistic calibration; Guo et al. (2017) ECE & reliability diagrams.
> - **ECE Scope**: ECE is measured over the covered adjudication subset ($n=8$) in accordance with selective classification literature (*Geifman & El-Yaniv, NeurIPS 2017*). An ECE of 0.065 on $n=8$ synthetic cases reflects consistent rule behavior on this benchmark, but does not represent solved medical calibration across open-domain hospital EHRs.

$$\text{Clinical Safety Score} = \text{Accuracy} \times \text{Faithfulness} \times (1 - \text{ECE})$$

> [!NOTE]
> **All-CMS Catalog Three-Mode Benchmark (`app/data/benchmarks/agentic_v140_three_mode_run.json`, `cd0b860`, `qwen2.5:3b`, `8 calls / 60s`, operative `tau = 0.858` provisional):**
> Project-authored synthetic development vignettes (`n=84`, not held-out, not clinical validation; 12 dev cases are new CMS policies and 8 criteria changed semantics vs earlier catalogs, so results are stated on their own):
> - **Deterministic (12 concepts):** `41/84 (48.8%)`, `FA = 0`, `FD = 1`, `deferrals = 42`
> - **Declarative (12 concepts):** `37/84 (44.0%)`, `FA = 0`, `FD = 0`, `deferrals = 47`
> - **Declarative (131 concepts):** `47/84 (56.0%)`, `FA = 0`, `FD = 0`, `deferrals = 37`
> - **Agentic (131 concepts):** `59/84 (70.2%)`, `FA = 0` observed, `FD = 0`, `deferrals = 25` (`0` null confidences; `0.65–0.95` tau sweep **flat** at `59/84` — tau changed no decision in that range on this set, so this run provides no evidence for tau's effect or calibration; operative tau 0.858 remains provisional, n=18-derived)

---

## Case-by-Case Benchmark Breakdown (10 Vignettes)

| Vignette ID | Clinical Scenario & Policy | CMS Gold Standard | Config A (Qwen2.5-3B Local) | Config B (Single-Pass RAG) | Config C (Multi-Agent) | Config D (CarePolicyGuard) | Clinical Audit Verification |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **BENCH-01** | Post-MI ICM, LVEF 28%, >90d GDMT (`NCD-20.4`) | **APPROVED** | APPROVED | APPROVED | APPROVED | **APPROVED** | Grounded: `"LVEF 28%"`, `"Carvedilol 25 mg BID"`. Tamper-evident SHA-256 hash recorded. |
| **BENCH-02** | Premature Referral - Inadequate GDMT (21 days) (`NCD-20.4`) | **DEFERRED** | DENIED *(Forced Binary)* | **APPROVED** *(Missed Window)* | DENIED | **DEFERRED** | Grounded: `"total GDMT duration 21 days"`. Abstention gate defers (<90d). |
| **BENCH-03** | Disqualified - Shock & Recent Stent (`NCD-20.4`) | **DENIED** | DENIED | DENIED | DENIED | **DENIED** | Grounded: `"active cardiogenic shock"`, `"IABP"`. Disqualifying exclusion flagged. |
| **BENCH-04** | Severe OSA, AHI 34.2, Face-to-Face Eval (`LCD-L33829`) | **APPROVED** | APPROVED | APPROVED | APPROVED | **APPROVED** | Grounded: `"AHI: 34.2 events/hr"`, `"Face-to-face clinical evaluation"`. |
| **BENCH-05** | Borderline AHI 7.2 Without Documented Comorbidity (`LCD-L33829`) | **DEFERRED** | DENIED *(Forced Binary)* | DENIED | DENIED | **DEFERRED** | Grounded: `"AHI 7.2"`. Missing comorbidity; routed to human review. |
| **BENCH-06** | Contradictory / Negative Omission Stress Test (`NCD-20.4`) | **APPROVED** | APPROVED | APPROVED | APPROVED | **APPROVED** | Grounded: `"LVEF 24%"`, `"metoprolol succinate and valsartan for 8 months"`. |
| **BENCH-07** | Severe Symptomatic AS for TAVR (`NCD-20.33`) | **APPROVED** | APPROVED | APPROVED | APPROVED | **APPROVED** | Grounded: `"AVA: 0.68 cm2"`, `"Mean Transvalvular Gradient: 48 mmHg"`, `"Heart Team"`. |
| **BENCH-08** | Non-Valvular AFib for LAAC / Watchman (`NCD-220.13`) | **APPROVED** | APPROVED | APPROVED | APPROVED | **APPROVED** | Grounded: `"CHA2DS2-VASc score is 4"`, `"HAS-BLED score is 4"`, `"intracranial hemorrhage"`. |
| **BENCH-09** | Premature Post-MI Evaluation (<40d Timeline Deficit) (`NCD-20.4`) | **DENIED** | DENIED | **APPROVED** *(Missed Window)* | DENIED | **DENIED** | Grounded: `"STEMI occurred 18 days ago"`. Statutory 40-day waiting period deficit. |
| **BENCH-10** | Wagner Grade III DFU Failing Standard Care (`NCD-20.29`) | **APPROVED** | APPROVED | APPROVED | APPROVED | **APPROVED** | Grounded: `"Wagner Grade 3"`, `"deep probe-to-bone ulceration"`, `">30 days standard care"`. |

---

## Security, Privacy & Privacy/Security Safeguards

Informed by minimum-necessary and separation-of-duties ideas (cf. HIPAA Privacy Rule 45 CFR § 164.502(b) and Security Rule 45 CFR § 164.312), CarePolicyGuard implements privacy/security safeguards including role-based data boundaries. These safeguards do not by themselves make a deployment HIPAA-compliant; compliance depends on the operator, hosting, agreements, and controls outside this research prototype, and no HIPAA compliance or certification is claimed:

| Information / Capability | IT Administrator (`Admin`) | CMS / RAC Reviewer (`Auditor`) | Treating Physician (`Clinician`) |
| :--- | :---: | :---: | :---: |
| **System Event Metadata** (Case ID, Policy, Timestamp, Latency) | **Yes** | **Yes** | **Yes** |
| **Cryptographic SHA-256 Tamper-Evident Seal** | **Yes** | **Yes** | **Yes** |
| **Patient Clinical Narrative & EHR Progress Note** |  **REDACTED** | **Yes** | **Yes** |
| **Exact Diagnostic Numbers** ($\text{LVEF}$, $\text{AHI}$, $\text{AVA}$) |  **REDACTED** | **Yes** | **Yes** |
| **Character-Level Grounded Clinical Quotes** |  **REDACTED** | **Yes** | **Yes** |
| **Physician Medical Rationales & Appeal Letters** |  **REDACTED** | **Yes** | **Yes** |
| **Patient Direct Identifiers** (Name, MRN, SSN) |  **Safe Harbor Masked** (`PT-***`) |  **Safe Harbor Masked** (`PT-***`) | **Masked in Audit Ledger** |
| **Purge Ephemeral Audit Records** | **Authorized** (System Maintenance) |  **BLOCKED (403 Forbidden)** |  **BLOCKED (403 Forbidden)** |
| **Execute CMS Policy Synchronization** | **Authorized** |  **BLOCKED (403 Forbidden)** |  **BLOCKED (403 Forbidden)** |
| **Create & Submit Prior-Authorization Claims** | Testing / Dev Only |  **Read-Only Oversight** | **Authorized** |

* **Tamper-Evident SHA-256 Chain-of-Custody (versioned inputs)**:
  $$\text{Hash} = \text{SHA256}(\text{Patient ID} \parallel \text{Policy ID} \parallel \text{Decision} \parallel \text{Criteria JSON} \parallel \text{Offsets} \parallel \text{Timestamp})$$
  A post-hoc modification to the hashed clinical criteria, character spans, or decisions should cause a mismatch when the hash is recomputed and compared with the stored value. The hash makes alteration detectable; it does not make records immutable or prevent alteration.

---

## Research-Oriented Clinical Automation Features

1. **Automated Longitudinal Timeline Analyzer**:
   Parses event dates across the patient history and calculates exact calendar day intervals against statutory CMS waiting periods (e.g. 40 days post-MI, 90 days post-revascularization, 90 days on GDMT, 30 days conservative wound care).
2. **Billing Code Validator (CPT/HCPCS, ICD-10-CM, CARC/RARC)**:
   Cross-references diagnostic ICD-10 codes against procedure CPT/HCPCS codes to flag possible coding inconsistencies, mapping claim adjustment reason codes (e.g. CARC CO-50, CARC CO-197) to help reviewers spot issues that can contribute to technical billing rejections.
3. **Statutory CMS Shared Decision-Making (SDM) Mandate**:
   Captures and formats face-to-face SDM attestation fields (CMS NCD 20.4 Section B.3, NCD 20.33 Section B.2, NCD 220.13) in Section D-2 of the draft packet, intended to reduce missing-attestation issues; it does not guarantee claim acceptance or prevent recoupment.
4. **Statutory Prior Authorization Validity Windows**:
   Automatically stamps procedural validity expiration windows (180 calendar days for elective implants, 90 calendar days initial dispensing for DME CPAP, 30 calendar days for hyperbaric therapy courses).
5. **Smart Clinical Addendum & Re-Adjudication Engine**:
   Enables physicians to append draft clinical addenda addressing documented deficiencies for clinician review, re-evaluating the chart without discarding audit history. Legal compliance of an addendum is the clinician/operator's responsibility and is not claimed here.
6. **FHIR R4 Bundle Exporter**:
   Generates HL7 FHIR R4-style JSON bundles containing `PriorAuthorizationBundle`, `Coverage`, `Claim`, `Condition`, `Observation`, and `ServiceRequest` resources for experimental interoperability testing. This is not direct hospital EHR integration and has not been validated against a hospital EHR.
7. **Automated Background CMS Policy Sync (Method 2)**:
   Can pull coverage transmittals from the CMS Medicare Coverage Database (MCD) to help keep local policies and criteria updated; operators should verify synced content before relying on it.

---

---

## Architectural Decisions & Technology Stack Justifications

CarePolicyGuard’s architecture was designed to align with federal prior authorization auditability goals (**CMS-0057-F**) and reduce ungrounded AI outputs in research evaluation. Core components were selected based on peer-reviewed literature and synthetic dev benchmarks (not clinical validation):

```mermaid
flowchart TD
    subgraph Tier1["Tier 1: Presentation Tier (Client / Clinician Portal)"]
        UI["Responsive HTML5 / Cyber-Medical CSS Dashboard"]
        Swagger["OpenAPI 3.1 / Swagger & ReDoc Interactive API Docs"]
    end

    subgraph Tier2["Tier 2: Application Tier (FastAPI & Multi-Agent Orchestration Engine)"]
        API["FastAPI Async REST Microservice (Python 3.12)"]
        Sec["Security & Safeguards Gate (PBKDF2, JWT, PHI Masking)"]

        subgraph Agents["5-Stage Neuro-Symbolic Multi-Agent Pipeline"]
            A1["Agent 1: Policy Retrieval (Hybrid Lexical-Semantic Grounding)"]
            A2["Agent 2: Criteria Evaluator (Deterministic Python/SQL Math & Timeline Engine)"]
            A3["Agent 3: Adversarial Verifier (Character-Level Slice Validator [start:end])"]
            A4["Agent 4: Abstention Gate (provisional tau = 0.858, dev-derived)"]
            A5["Agent 5: Defense Packet & Peer-to-Peer Appeal Generator (CARC/RARC Codes)"]
        end
    end

    subgraph Tier3["Tier 3: Data, Integration & Cryptographic Audit Tier"]
        DB[("Relational SQL Storage (SQLite / PostgreSQL)<br/>Enforces ACID, Foreign Keys & Encounter Provenance")]
        Ledger["Tamper-Evident SHA-256 Chain-of-Custody Audit Ledger (versioned inputs)"]
        FHIR["HL7 Da Vinci FHIR R4 Bundle Exporter (CRD / DTR / PAS Claim Specs)"]
    end

    UI -->|HTTP / JSON| API
    Swagger -->|API Specs| API
    API --> Sec
    Sec --> Agents
    Agents --> DB
    Agents --> Ledger
    Agents --> FHIR
```

### 1. Architectural Model: 3-Tier Research-Oriented Clinical Architecture
* **What was chosen:** A decoupled **3-Tier Clinical Architecture** comprising:
  1. *Presentation Tier:* Role-based responsive UI with synchronized character-offset highlighters.
  2. *Application Tier:* Asynchronous FastAPI microservice orchestrating 5 specialized neuro-symbolic micro-agents.
  3. *Data & Safeguards Tier:* Relational SQL persistence with tamper-evident SHA-256 audit chaining and experimental FHIR R4-style export.
* **Why it was chosen over 1-Tier Client-to-LLM or Monolithic 2-Tier Scripts:**
  Direct client-to-LLM architectures (common in lightweight AI wrappers) can expose Protected Health Information (PHI) to third-party endpoints without access control. A 3-Tier architecture supports **Separation of Duties (SoD)** and minimum-necessary-style access boundaries between clinical text and IT administrators, and uses versioned inputs/configuration to support repeatable request handling — not guaranteed deterministic behaviour, especially where an LLM proposer is involved (*Riad et al., IEEE ICDH 2026*).

### 2. Multi-Agent Paradigm vs. Monolithic End-to-End LLMs
* **What was chosen:** A **5-Stage Neuro-Symbolic Multi-Agent Pipeline** where clinical entity extraction is decoupled from arithmetic and temporal evaluation.
* **Why it is better than Monolithic LLMs (e.g. GPT-4 / Gemini end-to-end prompting):**
  * *Arithmetic & Boundary Failures:* Peer-reviewed research demonstrates that monolithic LLMs exhibit severe arithmetic hallucinations when evaluating physiological inequalities like $\text{LVEF} \le 35\%$, $\text{AHI} \ge 15$, or $\text{AVA} \le 1.0\text{ cm}^2$ (*Wornow et al., npj Digit Med 2023*).
  * *Temporal Logic Blindness:* Monolithic LLMs routinely fail to compute date deltas (e.g. approving an ICD 14 days post-MI, violating the mandatory 40-day CMS waiting period), creating acute **Medicare False Claims Act** liability (*Wornow et al., npj Digit Med 2023*).
  * *Agentic Verification Gain:* Implementing a secondary adversarial verification critic resolves single-pass LLM errors on clinical negation, temporal qualifiers, and contradictory mentions (*Nguyen et al., IEEE ICDH 2026*).

### 3. RAG Strategy: Hybrid Lexical-Semantic Grounding vs. Pure Dense Vector RAG
* **What was chosen:** **Hybrid Lexical-Semantic Retrieval** combined with **Exact Character-Level Slice Verification** (`RawEHR[start_char : end_char] == ExtractedQuote`).
* **Why it is better than Pure Dense Vector RAG (e.g., Pinecone/LangChain semantic search):**
  * *Citation Drift:* Standard dense embedding RAG pipelines frequently exhibit citation drift and attribution errors, quoting text approximately rather than with character-exact verification or referencing mismatched clinical encounters (*Gao et al., EMNLP 2023; Zakka et al., NEJM AI 2024*).
  * *Loss of Medical Nuance:* Dense semantic embeddings conflate clinically distinct conditions that share similar semantic vectors (e.g. confusing Heart Failure with Preserved Ejection Fraction [HFpEF] with Reduced Ejection Fraction [HFrEF], or missing documented drug contraindications like ACEi angioedema) (*Zakka et al., NEJM AI 2024*).
  * CarePolicyGuard’s character-slice validator establishes only that a cited quote exists verbatim at the cited offset (exact-span grounding, 0% offset drift for accepted spans). It does **not** prove the quote semantically supports the criterion; semantic support (subject/timing/modality/negation/value) is checked separately and can still err. Observed semantic/decision errors are reported as FA/FD/deferrals per benchmark, not as a faithfulness percentage.

### 4. Database Strategy: Relational SQL + Cryptographic Ledger vs. Pure VectorDBs
* **What was chosen:** **Relational SQL Database (PostgreSQL / SQLite via SQLAlchemy)** coupled with a **tamper-evident SHA-256 chain-of-custody ledger over versioned inputs**.
* **Why it is better than Pure Vector Databases (e.g. Chroma, Pinecone, Milvus):**
  * *Loss of Longitudinal Relational Structure:* Clinical health records are fundamentally relational, requiring strict foreign key cascades, encounter timelines, patient identifiers, and ACID transactional isolation. Vector databases treat text as unordered bags of floating-point vectors, losing longitudinal encounter sequences (*Wornow et al., npj Digital Medicine 2023*).
  * *Regulatory Auditability Context (CMS-0057-F):* Prior-authorization rules emphasise timestamped, auditable records of the criteria used. This prototype's tamper-evident hash chaining is a research safeguard toward that goal; it does not establish legal admissibility or regulatory compliance, and records are not immutable:
    $$\text{AuditHash} = \text{SHA256}(\text{PatientID} \parallel \text{PolicyID} \parallel \text{Decision} \parallel \text{CriteriaJSON} \parallel \text{Offsets} \parallel \text{Timestamp})$$

### 5. Uncertainty Strategy: Abstention Gate (provisional $\tau = 0.858$, dev-derived) vs. Forced Binary Outcomes
* **What was chosen:** An **abstention gate** applying a provisional, dev-derived selective-classification threshold (operative $\tau = 0.858$; $0.85$ is only an emergency fallback — see benchmark disclosure above). This is not solved probability calibration.
* **Why it is better than Forced Binary Classification (Approve/Deny):**
  * *Softmax Miscalibration:* Standard foundation models exhibit severe uncalibrated overconfidence ($\text{ECE} \approx 0.20\text{--}0.31$), reporting 95% subjective confidence on cases that are clinically incorrect (*Nori et al., NEJM AI 2023; Guo et al., ICML 2017*).
  * *Clinician Distrust:* Field studies report clinician distrust of automated systems that force decisions on ambiguous or borderline charts (*Zając et al., ACM TOCHI 2023; Banerji et al., Nature Medicine 2023*).
  * On the synthetic vignettes ($n=10$; see benchmark disclosure above), the abstention gate was observed to defer **20.0%**, with **100% concordance on the covered subset ($n=8$)** and **$\text{ECE} = 0.065$** on accepted decisions — small-sample synthetic results, not evidence of calibrated performance on real records.

---

## Architectural Positioning Relative to Prior Authorization Paradigms

To contextualize CarePolicyGuard within healthcare technology, the table below outlines the core architectural trade-offs across current utilization review and prior authorization approaches:

| Architectural Dimension | 1. Traditional Payer Portals | 2. Generative LLM Copilots | 3. CarePolicyGuard (Proposed Framework) | Clinical & Regulatory Rationale |
| :--- | :--- | :--- | :--- | :--- |
| **Underlying Approach** | Manual web forms & deterministic rule-trees | Conversational LLM summaries & copilot queues | Neuro-symbolic multi-agent verification pipeline | Combines generative extraction with deterministic verification |
| **Evidence Grounding** | Manual staff data entry (dropdowns, check boxes) | Free-text generation with approximate citations | Exact character-slice matching (`ehr[start:end] == span`) | Supports audit review (cf. CMS-0057-F); not a compliance guarantee |
| **Offset Drift & Hallucination Defense** | Not applicable (structured forms) | Susceptible to semantic drift and source misattribution | Programmatic offset verification and drift healing | Rejects citations whose quote is not verbatim at the cited offset; semantic misattribution remains possible and is measured separately |
| **Temporal Waiting Period Verification** | Manual staff date calculation | Frequently vulnerable to multi-event date reasoning errors | Programmatic calendar-day delta verification (Delta t) | Enforces statutory recovery periods (e.g. 40d post-MI) |
| **Uncertainty & Deferral Mechanism** | Binary approval/denial or slow human review queues | Uncalibrated generation; forces plausible-sounding text | Selective abstention gate (provisional tau = 0.858, dev-derived) | Routes ambiguous edge cases to clinical auditors |
| **Chain-of-Custody Governance** | Proprietary cloud database audit logs | Cloud conversation history (non-deterministic) | Tamper-evident SHA-256 hash over versioned inputs | Makes post-hoc alteration detectable on re-check; not immutable and not a legal-admissibility claim |
| **Interoperability Standards** | Proprietary portal formats, fax, and PDFs | Unstructured text notes or summary bullet points | HL7 Da Vinci FHIR R4-style JSON bundles (CRD/DTR/PAS) | Experimental interoperability format; not validated for federal mandate compliance or direct hospital integration |

---

## Directory Structure

```
CarePolicyGuard/
├── app/
│   ├── core/
│   │   ├── config.py             # Pydantic Settings & environment variables
│   │   ├── security.py           # PBKDF2 hashing, JWT, audit hashes, PHI masking, NPI Luhn
│   │   ├── cache.py              # In-memory Policy & Criteria Cache-Aside Manager with TTL
│   │   ├── idempotency.py        # IETF Idempotency-Key & concurrency lock engine
│   │   └── rate_limiter.py       # Sliding-window rate limiter (in-memory & Redis ready)
│   ├── db/
│   │   ├── session.py            # SQLAlchemy engine with connection pooling (SQLite / PostgreSQL)
│   │   ├── models.py             # Relational ORM models with composite indexes & idempotency keys
│   │   └── seed.py               # Pre-seeded users & CMS NCD/LCD coverage policies
│   ├── schemas/
│   │   └── contracts.py          # Pydantic v2 domain schemas, DTOs & FHIR contracts
│   ├── agents/
│   │   ├── policy_retriever.py    # Agent 1: Taxonomy synonym map & passage hybrid retrieval
│   │   ├── criteria_evaluator.py  # Agent 2: NegEx negation scope & clinical phenotype extraction
│   │   ├── adversarial_verifier.py# Agent 3: Contradiction audit & string slice verification
│   │   ├── abstention_gate.py     # Agent 4: Abstention gate (provisional tau) with weakest-link floor
│   │   ├── pipeline.py            # Multi-agent orchestrator & self-healing feedback loop
│   │   ├── packet_generator.py    # CMS-style prior-auth packet generator (experimental)
│   │   └── benchmark_engine.py    # Empirical benchmark engine & ECE calibration metrics
│   ├── services/
│   │   ├── cms_sync.py            # Method 2: CMS Coverage Database automated sync
│   │   ├── billing_validator.py   # CPT, ICD-10-CM & CARC/RARC coding cross-validation
│   │   ├── timeline_analyzer.py   # Longitudinal waiting period calendar calculator
│   │   ├── appeal_generator.py    # Peer-to-Peer medical appeal letter generator
│   │   ├── fhir_exporter.py       # HL7 FHIR R4 pre-authorization bundle exporter
│   │   ├── pdf_generator.py       # Pure standard PDF packet & appeal generator
│   │   ├── smart_fhir_connector.py# Experimental SMART on FHIR connector
│   │   ├── mfa_service.py         # Multi-factor authentication provider (TOTP, WebAuthn)
│   │   └── webhook_service.py     # HMAC-SHA256 outbound webhook dispatcher for batch RCM
│   ├── api/
│   │   ├── routes.py              # Core REST API endpoints (Auth, Adjudicate, Audit, Benchmark)
│   │   ├── pas_routes.py          # HL7 Da Vinci PAS STU 2.0.1 ($submit ClaimResponse)
│   │   ├── dtr_routes.py          # HL7 Da Vinci DTR (Questionnaires & Adaptive Rules)
│   │   ├── cds_hooks_routes.py    # HL7 Da Vinci CRD / CDS Hooks 2.0 (order-select, order-sign)
│   │   ├── smart_fhir_routes.py   # SMART on FHIR discovery (.well-known/smart-configuration)
│   │   ├── oauth_routes.py        # SMART on FHIR OAuth2 / OIDC authorization server
│   │   ├── mfa_routes.py          # Multi-factor authentication management endpoints
│   │   ├── session_routes.py      # Device session tracking & revocation endpoints
│   │   ├── batch_routes.py        # Asynchronous multi-patient cohort adjudication & webhooks
│   │   ├── metrics_routes.py      # Prometheus /metrics scraper & telemetry JSON endpoints
│   │   ├── pdf_routes.py          # CMS-style packet & appeal letter PDF downloads
│   │   └── deps.py                # FastAPI dependencies (JWT, RBAC, medical verification)
│   └── static/
│       ├── index.html             # Single-page clinical dashboard with PDF downloads & telemetry
│       ├── css/style.css          # Responsive cyber-medical styling
│       └── js/app.js              # Dynamic stepper, synchronized highlighter, inactivity lock
├── tests/
│   ├── conftest.py                # Database setup fixture
│   ├── test_security.py           # PBKDF2, JWT, SHA-256 tamper tests, PHI masking, RBAC
│   ├── test_agents.py             # Unit tests for Agents 1-4, HFpEF, GDMT, and pipeline
│   ├── test_api.py                # Microservice endpoint test suite
│   ├── test_benchmark.py          # ECE calculation & cross-policy benchmark validation
│   ├── test_agent_enhancements.py # NegEx, discordance, weakest-link floor & self-healing tests
│   ├── test_system_design_concepts.py # Idempotency, cache TTL, PHI guardrail & lock tests
│   ├── test_stress_benchmark.py   # Concurrency stress, batch webhooks & telemetry tests
│   ├── test_security_hardening.py # OWASP headers, Da Vinci PAS & FHIR AuditEvent tests
│   ├── test_smart_fhir.py         # SMART on FHIR & OAuth2 authentication tests
│   ├── test_dtr_and_ncd20_7.py    # Da Vinci DTR Questionnaire & CAS policy tests
│   ├── test_teer_policy.py        # Transcatheter Edge-to-Edge Repair (NCD 20.33) tests
│   ├── test_batch_processing.py   # Cohort RCM batch processing tests
│   ├── test_pdf_export.py         # PDF byte synthesis and stream tests
│   ├── test_session_revocation.py # Device session management & revocation tests
│   ├── test_multi_mfa.py          # Multi-factor authentication workflow tests
│   ├── test_oauth_sso.py          # Federated OAuth single sign-on tests
│   └── test_container_health.py   # Microservice liveness and readiness probe tests
├── SECURITY.md                    # Privacy/security safeguards & vulnerability policy
├── BENCHMARKS.md                  # Empirical research benchmark report
├── requirements.txt
├── main.py
└── README.md
```

---

## Quickstart & Installation

### 1. Clone & Set Up Environment
```bash
git clone https://github.com/Sumitkc74/CarePolicyGuard.git
cd CarePolicyGuard

# Create and activate virtual environment
python -m venv venv
# On Windows:
.\venv\Scripts\activate
# On Linux/macOS:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### 2. Configure Required Environment Variables

CarePolicyGuard enforces strict fail-fast validation on mandatory security secrets:
- **`SECRET_KEY`**: Cryptographic secret for signing stateless JWT tokens and computing SHA-256 chain-of-custody audit hashes. **There is no default fallback** in application startup or container orchestration. If missing or set to an insecure placeholder, startup aborts immediately.
- **`POSTGRES_PASSWORD`**: Database authentication password for PostgreSQL in Docker Compose deployments. **There is no default fallback**. Compose validation aborts immediately if unset.
- **`DATABASE_URL` (Default Audit Finding)**: The application config provides an out-of-the-box fallback to a local file-based SQLite database for zero-config local development and testing. Structurally, this default is non-credential: it contains zero embedded credentials (no username, no password), binds to no network ports, and contacts no remote host. For containerized or multi-user deployments, operators must override this with an authenticated PostgreSQL connection string.

#### User Action: Mandatory Secret Rotation Notice
The historical documentation default `SECRET_KEY` is now strictly blocklisted and rejected by application validation at startup. Any prior deployment that ever ran with that default key must immediately rotate its `SECRET_KEY` by generating a new cryptographically secure secret. Note: code-level enforcement rejects the insecure default, but deployed environments must perform their own key rotation.

Generate cryptographically secure values without hardcoding usable secrets:
```bash
# Generate a secure 48-character secret key
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Configure your environment before starting:
```bash
# Set in your local shell session:
# On Linux/macOS:
export SECRET_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(48))")
export POSTGRES_PASSWORD=$(python -c "import secrets; print(secrets.token_urlsafe(32))")

# On Windows PowerShell:
$env:SECRET_KEY = $(python -c "import secrets; print(secrets.token_urlsafe(48))")
$env:POSTGRES_PASSWORD = $(python -c "import secrets; print(secrets.token_urlsafe(32))")

# Or configure via .env (never commit your .env to version control):
cp .env.example .env
# Populate SECRET_KEY in .env
```

### 3. Run Test Suite (835 Tests & Coverage)
```bash
# Run unit, integration, cross-mode agreement, property/fuzz, and security tests
pytest tests/ -v --cov=app --cov-report=term

# Run specific property and fuzz tests
pytest tests/test_parsers_property_fuzz.py -v

# Run cross-mode agreement validation
pytest tests/test_cross_mode_agreement.py -v
```

### 4. Start the Server
```bash
python main.py
# Or with uvicorn:
uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

### 5. Containerized Deployment & Smoke Testing

For detailed verification protocol and CI/CD workflow details, see [docs/DOCKER_SMOKE_TEST.md](docs/DOCKER_SMOKE_TEST.md).

#### Automated Smoke Test
On any host with a running Docker daemon:
```bash
python scripts/docker_smoke_test.py
```

#### Manual Container Deployment
```bash
# Build multi-stage container image (non-root user UID 1001)
docker build -t carepolicyguard:latest .

# Confirm .git was excluded from the container image
docker run --rm carepolicyguard:latest sh -c "test ! -d /app/.git"

# Run with docker-compose (enforces required SECRET_KEY and POSTGRES_PASSWORD)
docker compose up -d

# Verify microservice health check
curl -f http://localhost:8000/health

# Smoke-test API endpoint with synthetic clinical adjudication
curl -X POST http://localhost:8000/api/v1/adjudicate \
  -H "Content-Type: application/json" \
  -d '{
    "patient_id": "PT-SMOKE-01",
    "policy_id": "NCD-20.4",
    "ehr_narrative": "67yo male with ischemic cardiomyopathy s/p CABG 14 months ago. NYHA Class II symptoms on GDMT for 6 months. TTE confirms LVEF 28%."
  }'
```

### 6. Database Migrations, Backup & Restore
```bash
# Apply Alembic migrations (current head: c8d1e3f52b19)
alembic upgrade head

# SQLite backup / restore (stop server first for consistent snapshot)
cp carepolicyguard.db carepolicyguard.db.bak
cp carepolicyguard.db.bak carepolicyguard.db

# PostgreSQL (docker-compose) backup / restore
docker compose exec db pg_dump -U "${POSTGRES_USER:-careguard}" "${POSTGRES_DB:-carepolicyguard}" > backup.sql
docker compose exec -T db psql -U "${POSTGRES_USER:-careguard}" "${POSTGRES_DB:-carepolicyguard}" < backup.sql
```

Open your browser to:
- **Interactive UI Dashboard:** [http://127.0.0.1:8000](http://127.0.0.1:8000)
- **Interactive Swagger API Docs:** [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- **ReDoc Technical Specification:** [http://127.0.0.1:8000/redoc](http://127.0.0.1:8000/redoc)

---

## Demo Evaluation Accounts & Security Notice

### 1. Mandatory Operator Action: Rotation or Deletion of Seeded Accounts

Any deployment that ever ran with seeded demo accounts (specifically accounts for the admin, clinician, doctor, or auditor roles) must delete those accounts or rotate their passwords immediately. The historical demo passwords for these roles were published in the repository and must be treated as compromised.

Application code cannot verify whether an existing deployment has completed this rotation or deletion — this is an operator action, not an automated system guarantee.

As privacy/security safeguards for any deployment of this research prototype:
- Hardcoded demo credentials and UI autofill chips have been removed from the platform.
- Demo user seeding is disabled by default (`SEED_DEMO_USERS=false`).
- For local development environments where demo seeding is enabled, passwords must be supplied exclusively through environment variables (`DEMO_ADMIN_PASSWORD`, `DEMO_CLINICIAN_PASSWORD`, `DEMO_AUDITOR_PASSWORD`, `DEMO_DOCTOR_PASSWORD`) with no fallback defaults. Startup fails immediately if any required environment variable is omitted.
- Demo accounts are tagged with `is_demo_user=True` and do NOT count as real administrators.

### 2. First-Admin Bootstrap Procedure (Non-Demo Deployments)

In non-demo deployments, the initial administrator must be bootstrapped out-of-band (deployment compliance and hardening remain the operator's responsibility):
- **CLI Bootstrap Command**:
  ```bash
  python -m app.cli bootstrap-admin --email admin@hospital.org --password "StrongInitialPassword!2026" --name "Lead Administrator"
  ```
- **Environment Bootstrap**: Set `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` in the orchestration environment.
- **Permanent Closure**: Once the first administrator exists, the bootstrap path closes permanently. Subsequent administrators can only be created by an active administrator via `POST /api/v1/admin/users/admins`.
- **First-Login Security Enforcement**: The bootstrap administrator must change their password and finalize MFA setup on first login via `POST /api/v1/auth/bootstrap/complete-setup`.
- **Operator Credential Recovery (No Backdoors)**: There are no backdoor endpoints or automated recovery keys. If administrator credentials are lost, operators must execute an out-of-band database update directly on the database engine. See [SECURITY.md](SECURITY.md) for full details.

### 3. Separation of Duties: Provisioning vs Credentialing

- **Admin Provisions**: Creates unverified clinician accounts (`POST /api/v1/admin/users/clinicians`). Clinicians cannot sign determinations while unverified.
- **Credentialing Verifies**: Unlocks signing authority strictly through real-time primary-source CMS NPPES NPI Registry lookup (`POST /api/v1/credentialing/verify/nppes`) or manual review by an independent Credentialing officer (`POST /api/v1/credentialing/verify/manual`).
- **Two-Action Rule**: Even if an operator holds both Admin and Credentialing roles, the system records two distinct actions with separate tamper-evident audit-trail entries. Single-click combined actions are forbidden.
- **Annual Re-verification**: Verification records include an expiration timestamp (default: 365 days). Expired verifications block new sign-offs until re-verified.
- **No Grandfathering**: Legacy format-checked or OAuth-verified accounts are automatically downgraded to unverified on upgrade.

---

## Academic & Regulatory References (Peer-Reviewed Literature Post-2022)

The multi-agent architecture, evidence-grounded verification, uncertainty quantification, and clinical governance protocols are evaluated against 14 peer-reviewed publications published strictly after 2022 (across **IEEE**, **ACM Digital Library**, and leading clinical AI venues) alongside the CMS federal regulatory standard:

### A. IEEE Literature (Clinical Multi-Agent Systems, RAG, & Uncertainty)
1. **Nguyen, P., Wu, Y., Anderson, B., Mayorga-Carlin, M., Sorkin, J., Yesha, Y., & Lal, B.** (2026). *"Clinical reasoning-augmented prediction: Agentic verification improves reliability of VTE detection from radiology reports."* **2026 IEEE International Conference on Digital Health (ICDH)**, pp. 1–11. [DOI: 10.1109/ICDH72779.2026.00010](https://doi.org/10.1109/ICDH72779.2026.00010).
2. **Riad, A. B. M. K. I., Barek, M. A., Shahriar, H., Francia, G., III, Ahamed, S. I., El-Sheikh, E., & Rawajfih, Y.** (2026). *"Governance-aware, privacy-preserving retrieval-augmented large language models for clinical triage decision support."* **2026 IEEE International Conference on Digital Health (ICDH)**, pp. 23–32. [DOI: 10.1109/ICDH72779.2026.00012](https://doi.org/10.1109/ICDH72779.2026.00012).
3. **Liu, Z., Xiao, L., Zhu, R., Yang, H., & He, M.** (2024). *"MedGen: An Explainable Multi-Agent Architecture for Clinical Decision Support through Multisource Knowledge Fusion."* **2024 IEEE International Conference on Bioinformatics and Biomedicine (BIBM)**, pp. 6474–6481. [DOI: 10.1109/BIBM62325.2024.10822186](https://doi.org/10.1109/BIBM62325.2024.10822186).
4. **Oniani, D., Wu, X., Visweswaran, S., Kapoor, S., Kooragayalu, S., Polanska, K., & Wang, Y.** (2024). *"Enhancing Large Language Models for Clinical Decision Support by Incorporating Clinical Practice Guidelines."* **2024 IEEE International Conference on Healthcare Informatics (ICHI)**, pp. 694–702. [DOI: 10.1109/ICHI61247.2024.00111](https://doi.org/10.1109/ICHI61247.2024.00111).
5. **Li, J., Deng, Y., Sun, Q., Zhu, J., Tian, Y., Li, J., & Zhu, T.** (2024). *"Benchmarking Large Language Models in Evidence-Based Medicine."* **IEEE Journal of Biomedical and Health Informatics (JBHI)**, 29(3), pp. 1820–1831. [DOI: 10.1109/JBHI.2024.3483816](https://doi.org/10.1109/JBHI.2024.3483816).
6. **Huang, Y., Song, J., Wang, Z., Zhao, S., Chen, H., Juefei-Xu, F., & Ma, L.** (2025). *"Look Before You Leap: An Exploratory Study of Uncertainty Analysis for Large Language Models."* **IEEE Transactions on Software Engineering (TSE)**, 51(2), pp. 413–429. [DOI: 10.1109/TSE.2024.3519464](https://doi.org/10.1109/TSE.2024.3519464).

### B. ACM Digital Library & Clinical NLP Venues
7. **Zając, H. D., Li, D., Dai, X., Carlsen, J. F., Kensing, F., & Andersen, T. O.** (2023). *"Clinician-facing AI in the wild: Taking stock of the sociotechnical challenges and opportunities for HCI."* **ACM Transactions on Computer-Human Interaction (TOCHI)**, 30(2), Article 33, pp. 1–39. [DOI: 10.1145/3582430](https://doi.org/10.1145/3582430).
8. **Hurley, N. C., Dhruva, S. S., Desai, N. R., Ross, J. R., Ngufor, C. G., Masoudi, F. A., Krumholz, H. M., & Mortazavi, B. J.** (2023). *"Clinical Phenotyping with an Outcomes-Driven Mixture of Experts for Patient Matching and Risk Estimation."* **ACM Transactions on Computing for Healthcare (HEALTH)**, 4(4), Article 21, pp. 1–25. [DOI: 10.1145/3616021](https://doi.org/10.1145/3616021).
9. **Pandey, H. G., Amod, A., & Kumar, S.** (2024). *"Advancing Healthcare Automation: Multi-Agent System for Medical Necessity Justification."* **Proceedings of the 23rd Workshop on Biomedical Natural Language Processing (BioNLP 2024)**, Association for Computational Linguistics (ACL), pp. 39–49. [DOI: 10.18653/v1/2024.bionlp-1.4](https://doi.org/10.18653/v1/2024.bionlp-1.4).
10. **Gao, T., Yen, H., Yu, J., & Chen, D.** (2023). *"Enabling Large Language Models to Generate Text with Citations via Post-Hoc Grounding."* **Proceedings of the 2023 Conference on Empirical Methods in Natural Language Processing (EMNLP 2023)**, pp. 608–624. [DOI: 10.18653/v1/2023.emnlp-main.40](https://doi.org/10.18653/v1/2023.emnlp-main.40).

### C. Clinical Medicine, Electronic Health Records, & Federal Regulation
11. **Zakka, C., Shad, R., Chaurasia, A., et al.** (2024). *"Almanac — Retrieval-Augmented Language Models for Clinical Medicine."* **NEJM AI**, 1(2), AIoa2300068. [DOI: 10.1056/AIoa2300068](https://doi.org/10.1056/AIoa2300068).
12. **Wornow, M., Xu, Y., Thapa, R., Patel, B., Steinberg, E., Fleming, S., Pfeffer, M. A., Fries, J., & Shah, N. H.** (2023). *"The shaky foundations of large language models and foundation models for electronic health records."* **npj Digital Medicine**, 6, Article 135. [DOI: 10.1038/s41746-023-00879-8](https://doi.org/10.1038/s41746-023-00879-8).
13. **Banerji, C. R. S., Chakraborti, T., Harbron, C., & MacArthur, B. D.** (2023). *"Clinical AI tools must convey predictive uncertainty for each individual patient."* **Nature Medicine**, 29(12), pp. 2996–2998. [DOI: 10.1038/s41591-023-02562-7](https://doi.org/10.1038/s41591-023-02562-7).
14. **Nori, H., King, N., McKinney, S. M., Carignan, D., & Horvitz, E.** (2023). *"Capabilities of GPT-4 on Medical Challenge Problems."* **NEJM AI / Microsoft Research**, arXiv:2303.13375. [DOI: 10.48550/arXiv.2303.13375](https://doi.org/10.48550/arXiv.2303.13375).
15. **Centers for Medicare & Medicaid Services (CMS)** (2024). *"Medicare and Medicaid Programs; Patient Protection and Affordable Care Act; Advancing Interoperability and Improving Prior Authorization Processes (CMS-0057-F)."* **Federal Register**, 89 FR 8758 (Feb 2024).

### Foundational Calibration & Selective Classification Methodology (Pre-2022)
16. **Guo, C., Pleiss, G., Sun, Y., & Weinberger, K. Q.** (2017). *"On Calibration of Modern Neural Networks."* **International Conference on Machine Learning (ICML 2017)**, PMLR 70:1321–1330. *(Formulates Expected Calibration Error [ECE] and reliability diagrams).*
17. **Geifman, Y., & El-Yaniv, R.** (2017). *"Selective Classification for Deep Neural Networks."* **Advances in Neural Information Processing Systems (NeurIPS 2017)**, 30. *(Formulates mathematical coverage-risk trade-offs and rejection functions).*

---

## License & Third-Party Data Attribution

- **License**: Released under the MIT License (see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE)).
- **Terminology Attribution (UMLS / NLM)**: Clinical terminology normalization and optional UMLS CUI equivalence lookups reference the Unified Medical Language System (UMLS), maintained by the U.S. National Library of Medicine (NLM).
- **Policy Text Attribution (CMS)**: Medicare National Coverage Determination (NCD) and Local Coverage Determination (LCD) policy texts and identifiers are sourced from the Centers for Medicare & Medicaid Services (CMS) Medicare Coverage Database (MCD).
