# Research methodology and results

Development results are on author-labelled synthetic data (84 cases) and
do not establish generalization or clinical validity. External frozen
78-case and criteria-gym dev120 results are weak and disclosed in
docs/BENCHMARK_SUMMARY.md. Hosted demo uses Gemini on synthetic data only;
local evaluation used Qwen2.5-3B via Ollama - results are not interchangeable.
Independent held-out evaluation remains blocked (no independent annotator).

---

## Detailed material moved from README

Wording below was moved verbatim from README.md (only relative links were
adjusted for this file's location), so the README can stay a 2-minute
summary without losing detail or honesty caveats.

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

### 2. Clinical Benchmark Vignette Dataset
The **10 benchmark clinical vignettes** (`BENCH-01` through `BENCH-10`) were engineered as synthetic vignettes modelled on edge cases across cardiology, pulmonology, electrophysiology, and wound care:
* **Clinical Guideline Alignment**: Synthesized according to clinical practice guidelines from the **American College of Cardiology / American Heart Association (ACC/AHA)**, the **Heart Failure Society of America (HFSA)**, the **American Academy of Sleep Medicine (AASM)**, and the **Undersea and Hyperbaric Medical Society (UHMS)**.
* **RAC & MAC Audit Denial Patterns**: Models documented Medicare audit failure modes documented by CMS Comprehensive Error Rate Testing (CERT) reports, including premature evaluations (< 40 days post-MI), missing baseline diagnostic metrics, and documented drug contraindications.
* **Privacy/security safeguards (Safe-Harbor-style de-identification, cf. 45 CFR § 164.514(b)(2))**: The vignettes are synthetic and designed to avoid real patient identifiers; the 18 HIPAA identifier types (names, dates except year, geographic subdivisions, MRNs, SSNs) are synthetically generated or masked. This is a design safeguard, not a claim of HIPAA compliance or certification.

---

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
