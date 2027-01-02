# Architecture

Modular monolith: FastAPI backend (`app/api`), domain services
(`app/services`), agents/pipeline (`app/agents`), plain HTML/CSS/JS frontend
(`app/static`, split into utility modules loaded before `app.js`).
Hybrid BM25 + SapBERT (ONNX hosted / torch local) policy retrieval,
deterministic extraction, model-assisted interpretation, adversarial
verification, abstention (tau 0.858, provisional, not a calibrated
probability), append-only audit ledger. Detail moved from the README follows; see also
system_architecture_and_diagrams.md.

---

## Detailed material moved from README

Wording below was moved verbatim from README.md (only relative links were
adjusted for this file's location), so the README can stay a 2-minute
summary without losing detail or honesty caveats.

## 3-Tier Research-Oriented Clinical Architecture & Multi-Agent Pipeline

![CarePolicyGuard System Architecture Flow](../assets/system_architecture_diagram.png)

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

### Execution Engines & Operational Modes

CarePolicyGuard supports three execution modes via `execution_mode`:
* **`deterministic` (Default)**: Procedural clinical rules pipeline executing deterministic regex patterns, unit-anchored cutoffs, and longitudinal timeline analysis for synthetic/dev evaluation.
* **`declarative` (Policy-as-Data)**: Zero-code schema-driven policy execution engine ([app/services/declarative_engine.py](../app/services/declarative_engine.py)). Ingests typed criterion definitions (`NUMERIC_THRESHOLD`, `TEMPORAL_DURATION`, `EXCLUSION_SYMPTOM`, `FINDING_PRESENCE`) directly from versioned JSON files without requiring Python code changes.
* **`state_machine` [EXPERIMENTAL]**: Multi-pass candidate extractor with explicit state transitions ([app/agents/state_machine.py](../app/agents/state_machine.py)).
  > [!WARNING]
  > **Experimental Mode Notice**: State-machine mode is explicitly labeled **EXPERIMENTAL**. Evaluation on unconstrained clinical phrasing demonstrated lower precision and safety vulnerabilities compared to the declarative and deterministic engines. It should not be presented as equivalent to the primary deterministic and declarative engines.

---

## Research-Oriented Clinical Automation Features

1. **Automated Longitudinal Timeline Analyzer**:
   Parses event dates across the patient history and calculates exact calendar day intervals against statutory CMS waiting periods (e.g. 40 days post-MI, 90 days post-revascularization, 90 days on GDMT, 30 days conservative wound care).
2. **Billing Code Validator (CPT/HCPCS, ICD-10-CM, CARC/RARC)**:
   Cross-references diagnostic ICD-10 codes against procedure CPT/HCPCS codes to flag possible coding inconsistencies, mapping claim adjustment reason codes (e.g. CARC CO-50, CARC CO-197) to help reviewers spot issues that can contribute to technical billing rejections.
3. **Statutory CMS Shared Decision-Making (SDM) Mandate**:
   Captures and formats face-to-face SDM attestation fields (CMS NCD 20.4 Section B.3, NCD 20.32, NCD 20.34) in Section D-2 of the draft packet, intended to reduce missing-attestation issues; it does not guarantee claim acceptance or prevent recoupment.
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
│   ├── test_teer_policy.py        # TAVR (NCD 20.32) tests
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
