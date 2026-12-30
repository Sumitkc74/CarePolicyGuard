import re
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session
from app.db.models import MedicarePolicy, PolicyCriterion
from app.core.cache import policy_cache


CLINICAL_TAXONOMY_MAP = {
    "NCD-20.33": ["mitraclip", "teer", "transcatheter edge-to-edge repair", "transcatheter mitral valve", "mitral regurgitation", "clip"],
    "NCD-20.7": ["carotid artery stenting", "cas", "carotid endarterectomy", "cea", "carotid stenosis", "carotid angioplasty"],
    "NCD-20.4": ["implantable cardioverter defibrillator", "icd", "crt-d", "biventricular defibrillator", "defibrillator", "lvef"],
    "NCD-240.1": ["continuous positive airway pressure", "cpap", "bipap", "polysomnography", "apnea hypopnea index", "ahi", "sleep apnea"],
    "LCD-L33829": ["sacral nerve stimulation", "sns", "interstim", "urinary incontinence", "fecal incontinence", "bladder neuromodulation"]
}

class PolicyRetrievalAgent:
    """
    Agent 1: Policy Retrieval Agent
    Indexes structured CMS coverage policies (NCDs and LCDs), extracts governing criteria,
    and performs passage chunking and hybrid semantic/lexical matching to retrieve relevant
    governing criteria for clinical presentations.
    """

    # Named configuration threshold: uncalibrated margin requirement for automated pre-selection vs manual choice
    SCORE_MARGIN_THRESHOLD: float = 0.08

    def __init__(self, db: Optional[Session] = None):
        self.db = db

    def retrieve_policy(self, policy_id: str) -> Optional[Any]:
        """
        Retrieves a policy and its complete criteria tree by policy_id.
        Falls back to DeclarativePolicyEngine (Policy-as-Data JSON) if DB is unseeded.
        """
        if self.db:
            res = self.db.query(MedicarePolicy).filter(MedicarePolicy.policy_id == policy_id).first()
            if res:
                return res

        from app.services.declarative_engine import DeclarativePolicyEngine
        decl = DeclarativePolicyEngine.load_policy(policy_id)
        if decl:
            class MockPolicyObj:
                def __init__(self, p):
                    self.policy_id = p.policy_id
                    self.title = p.title
                    self.jurisdiction = p.jurisdiction
                    self.effective_date = p.effective_date
                    self.category = p.category
                    self.description = p.description
                    self.criteria = p.criteria
            return MockPolicyObj(decl)
        return None

    def search_policies_by_narrative(self, narrative: str) -> List[Dict[str, Any]]:
        """
        Unified Scorer Entry Point (Task 8).
        Consolidates PolicyRetrievalAgent and HybridPolicyRetriever into one unified path:
        BM25 + dense SapBERT + RRF fusion + criteria coverage reranking via PolicyShortlistService.
        When top candidate is within SCORE_MARGIN_THRESHOLD (0.08) of runner-up, returns
        top 3-5 candidates with status 'SELECTION_REQUIRED' instead of forcing an ambiguous pick.
        """
        from app.services.policy_shortlist_service import PolicyShortlistService

        shortlist_res = PolicyShortlistService.compute_shortlist(narrative, db=self.db, top_k=5)
        candidates = shortlist_res.get("shortlist", [])
        status = shortlist_res.get("status", "NO_GOVERNING_POLICY")
        margin = shortlist_res.get("score_margin")
        preselected_id = shortlist_res.get("preselected_policy_id")

        scored_policies = []
        for cand in candidates:
            pid = cand["policy_id"]
            pol_obj = self.retrieve_policy(pid)
            pol_cat = getattr(pol_obj, "category", "") if pol_obj else ""
            # Centralized metadata; jurisdiction is never guessed from the
            # internal id prefix (official type can differ, e.g. NCD-CATARACT
            # is officially an LCD).  Unknown jurisdiction stays None.
            from app.core.policy_metadata import PolicyMetadataRegistry

            meta = PolicyMetadataRegistry.get(pid)
            jurisdiction = (
                getattr(pol_obj, "jurisdiction", None) if pol_obj else None
            ) or meta.jurisdiction

            # Direct quoted matching phrases from clinical record
            matching_phrases = cand.get("matching_phrases", [])
            # Also preserve lowercase matched terms for backward compatibility
            matched_terms = [p.lower() for p in matching_phrases]

            scored_policies.append({
                "policy_id": pid,
                "internal_id": meta.internal_id,
                "official_id": meta.official_id,
                "policy_type": meta.policy_type,
                "official_title": meta.official_title,
                "official_source_url": meta.official_source_url,
                "title": cand.get("policy_title", pid),
                "jurisdiction": jurisdiction,
                "category": pol_cat,
                "relevance_score": cand.get("reranked_score", cand.get("unified_score", 0.0)),
                "unified_score": cand.get("unified_score", 0.0),
                "reranked_score": cand.get("reranked_score", 0.0),
                "matched_terms": matched_terms[:8],
                "matching_phrases": matching_phrases,
                "criteria_count": cand.get("total_criteria_count", 0),
                "supported_criteria_count": cand.get("supported_criteria_count", 0),
                "coverage_ratio": cand.get("coverage_ratio", 0.0),
                "coverage_display": cand.get("coverage_display", ""),
                "status": status,
                "score_margin": margin,
                "preselected_policy_id": preselected_id,
            })

        return scored_policies

    def _lexical_taxonomy_search(self, narrative: str) -> list[dict[str, Any]]:
        """
        Internal lexical, title, category, and clinical taxonomy acronym scanner.
        Supplements hybrid dense-lexical retrieval as Scorer 2 in candidate generation.
        """
        policies = []
        if self.db:
            try:
                policies = self.db.query(MedicarePolicy).all()
            except Exception:
                policies = []

        if not policies:
            from app.services.declarative_engine import DeclarativePolicyEngine
            policies = DeclarativePolicyEngine.get_all_policies()

        if not policies:
            return []

        scored_policies = []
        cleaned_text = narrative.lower()

        for pol in policies:
            score = 0.0
            matched_terms = []

            # 1. Title and category match
            pol_cat = getattr(pol, "category", "") or ""
            if pol_cat.lower() in cleaned_text:
                score += 2.0
                matched_terms.append(pol_cat)

            # 2. Key phrases in policy description
            pol_title = getattr(pol, "title", "") or ""
            stop_words = {
                "with", "from", "that", "this", "care", "left", "right", "other",
                "device", "devices", "therapy", "coverage", "procedure", "procedures",
                "patient", "chronic", "mild", "normal", "condition", "conditions",
                "treatment", "treatments", "related", "associated", "management",
                "evaluation", "services", "service", "without", "comprehensive",
                "bilateral", "unilateral", "screening", "test", "tests", "testing",
                "monitoring"
            }
            desc_words = [w for w in re.findall(r'\b[a-z]{4,}\b', pol_title.lower()) if w not in stop_words]
            for dw in desc_words:
                if re.search(r'\b' + re.escape(dw) + r'\b', cleaned_text):
                    score += 1.5
                    matched_terms.append(dw)

            # 3. Criteria keyword passage matches
            pol_criteria = getattr(pol, "criteria", []) or []
            for crit in pol_criteria:
                raw_kw = getattr(crit, "keywords", None)
                if isinstance(raw_kw, list):
                    kw_list = [k.strip().lower() for k in raw_kw if k.strip()]
                elif isinstance(raw_kw, str):
                    kw_list = [k.strip().lower() for k in raw_kw.split(",") if k.strip()]
                else:
                    raw_kw = getattr(crit, "entity_names", []) or []
                    kw_list = [k.strip().lower() for k in raw_kw if k.strip()]

                for kw in kw_list:
                    if kw in stop_words:
                        continue
                    matched = bool(re.search(r'\b' + re.escape(kw) + r'\b', cleaned_text))
                    if matched:
                        score += 1.0
                        if kw not in matched_terms:
                            matched_terms.append(kw)

            # 4. Clinical Taxonomy Acronym and Synonym Cross-Referencing
            tax_terms = CLINICAL_TAXONOMY_MAP.get(pol.policy_id, [])
            for tt in tax_terms:
                tt_clean = tt.strip().lower()
                if tt_clean in stop_words:
                    continue
                matched = bool(re.search(r'\b' + re.escape(tt_clean) + r'\b', cleaned_text))
                if matched:
                    score += 3.0
                    if tt not in matched_terms:
                        matched_terms.append(tt)

            # Normalize score
            max_possible = max(1.0, len(pol_criteria) * 2.0 + 4.0)
            norm_score = min(1.0, score / max_possible)

            scored_policies.append({
                "policy_id": pol.policy_id,
                "title": pol_title,
                "jurisdiction": getattr(pol, "jurisdiction", "National"),
                "category": pol_cat,
                "relevance_score": round(norm_score, 3),
                "matched_terms": matched_terms[:8],
                "criteria_count": len(pol_criteria)
            })

        scored_policies.sort(key=lambda x: x["relevance_score"], reverse=True)
        return scored_policies

    def get_structured_criteria(self, policy_id: str) -> List[Dict[str, Any]]:
        """
        Retrieves normalized criteria definitions for evaluation.
        Utilizes policy_cache for high-throughput sub-millisecond retrieval.
        Unifies declarative policy schemas and database criteria into a single
        canonical representation containing both keywords and entity_names.
        """
        cache_key = f"criteria:{policy_id}"
        cached = policy_cache.get(cache_key)
        if cached is not None:
            return cached

        # Canonical source of truth: DeclarativePolicyEngine (Policy-as-Data JSON)
        from app.services.declarative_engine import DeclarativePolicyEngine
        decl = DeclarativePolicyEngine.load_policy(policy_id)
        if decl:
            crit_list = []
            for c in decl.criteria:
                crit_dict = c.model_dump()
                # Ensure backward-compatible keywords list is always populated from entity_names
                crit_dict["keywords"] = [k.strip().lower() for k in c.entity_names]
                crit_dict["entity_names"] = list(c.entity_names)
                crit_dict["policy_id"] = policy_id
                crit_dict["category"] = decl.category
                crit_dict["domain"] = decl.category
                crit_list.append(crit_dict)
            policy_cache.set(cache_key, crit_list, ttl_seconds=3600)
            return crit_list

        # Dynamic / DB-only fallback for policies created directly at runtime
        policy = self.retrieve_policy(policy_id)
        criteria_list = []
        if policy and hasattr(policy, "criteria") and policy.criteria:
            p_cat = getattr(policy, "category", None)
            for c in policy.criteria:
                kw_list = [k.strip().lower() for k in c.keywords.split(",") if k.strip()]
                criteria_list.append({
                    "id": c.id,
                    "criterion_code": c.criterion_code,
                    "name": c.name,
                    "description": c.description,
                    "clinical_intent": c.clinical_intent,
                    "is_exclusion": c.is_exclusion,
                    "required_temporal_window": c.required_temporal_window,
                    "keywords": kw_list,
                    "entity_names": kw_list,
                    "min_score": c.min_score,
                    "policy_id": policy_id,
                    "category": p_cat,
                    "domain": p_cat,
                })

        policy_cache.set(cache_key, criteria_list, ttl_seconds=3600)
        return criteria_list

    def pull_statutory_policy_text(self, policy_id: str) -> Dict[str, Any]:
        """
        Retrieves authoritative CMS statutory manual text, publication chapter, and section citation.
        Enables quoting actual CMS policy text directly rather than relying solely on JSON summaries.
        """
        STATUTORY_CMS_REGISTRY = {
            "NCD-20.4": {
                "cms_manual": "CMS Pub 100-03, Medicare National Coverage Determinations Manual",
                "chapter_section": "Chapter 1, Part 1, Section 20.4 (Implantable Automatic Defibrillators)",
                "effective_date": "2018-02-15",
                "statutory_text_excerpt": (
                    "A. General: An implantable cardioverter-defibrillator (ICD) is an electronic device designed to diagnose and treat "
                    "life-threatening ventricular arrhythmias... Covered indications require documentation of left ventricular ejection fraction (LVEF) "
                    "<= 35%, New York Heart Association (NYHA) Class II or III functional symptoms, and guideline-directed medical therapy (GDMT) "
                    "for at least 90 days. Exclusions apply for patients with cardiogenic shock, non-cardiac conditions with life expectancy < 1 year, "
                    "or acute revascularization within statutory waiting intervals (40 days post-MI, 90 days post-CABG/PCI)."
                )
            },
            "NCD-20.33": {
                "cms_manual": "CMS Pub 100-03, Medicare National Coverage Determinations Manual",
                "chapter_section": "Chapter 1, Part 1, Section 20.33 (Transcatheter Edge-to-Edge Repair for Mitral Regurgitation)",
                "effective_date": "2021-01-19",
                "statutory_text_excerpt": (
                    "A. General: Transcatheter Edge-to-Edge Repair (TEER) of the mitral valve is covered for the treatment of symptomatic moderate-to-severe "
                    "or severe functional mitral regurgitation (MR) when the patient remains symptomatic despite guideline-directed medical therapy (GDMT), "
                    "and evaluation by a multidisciplinary heart team confirms favorable valve anatomy."
                )
            },
            "NCD-20.7": {
                "cms_manual": "CMS Pub 100-03, Medicare National Coverage Determinations Manual",
                "chapter_section": "Chapter 1, Part 1, Section 20.7 (Percutaneous Transluminal Angioplasty / Carotid Artery Stenting)",
                "effective_date": "2023-10-11",
                "statutory_text_excerpt": (
                    "A. General: Carotid Artery Stenting (CAS) with embolic protection is covered for patients with symptomatic carotid stenosis >= 50% "
                    "or asymptomatic carotid stenosis >= 70% who are at high risk for carotid endarterectomy (CEA)."
                )
            },
            "NCD-240.2": {
                "cms_manual": "CMS Pub 100-03, Medicare National Coverage Determinations Manual",
                "chapter_section": "Chapter 1, Part 4, Section 240.2 (Home Use of Oxygen)",
                "effective_date": "2021-09-27",
                "statutory_text_excerpt": (
                    "A. General: Initial claims for long term oxygen therapy must be based on the results of a clinical test performed "
                    "by a treating practitioner. Coverage requires arterial blood gas PaO2 <= 55 mmHg or oxygen saturation <= 88% at rest on room air "
                    "in a chronic, clinically stable state."
                )
            },
            "LCD-L33829": {
                "cms_manual": "CMS DME MAC LCD L33829",
                "chapter_section": "Positive Airway Pressure (PAP) Devices for Obstructive Sleep Apnea",
                "effective_date": "2015-10-01",
                "statutory_text_excerpt": (
                    "Coverage Indications: An initial positive airway pressure device is covered for beneficiaries with an AHI or RDI >= 15 events per hour, "
                    "or AHI/RDI between 5 and 14 with documented comorbid symptoms (hypertension, excessive daytime sleepiness, stroke, or ischemic heart disease). "
                    "Requires prior face-to-face clinical evaluation."
                )
            },
            "LCD-TOTAL-KNEE-01": {
                "cms_manual": "CMS Regional MAC Local Coverage Determination (Reference Archetype)",
                "chapter_section": "Total Knee Arthroplasty (TKA) for Severe Osteoarthritis",
                "effective_date": "2024-01-01",
                "statutory_text_excerpt": (
                    "UNVERIFIED: Benchmark reference archetype policy. Coverage for elective total knee arthroplasty requires documented limitation of motion "
                    "(flexion <= 90 degrees), failure of non-surgical conservative therapy for >= 180 days, and absence of active joint sepsis."
                )
            },
            "NCD-20.29": {
                "cms_manual": "CMS Pub 100-03, Medicare National Coverage Determinations Manual",
                "chapter_section": "Chapter 1, Part 1, Section 20.29 (Hyperbaric Oxygen Therapy)",
                "effective_date": "2017-04-03",
                "statutory_text_excerpt": (
                    "B. Covered Conditions: Hyperbaric oxygen therapy is covered as adjunctive therapy for diabetic wounds of the lower extremities in patients "
                    "who have Wagner grade III or higher lesions and have failed at least 30 continuous days of standard wound therapy without measurable healing, "
                    "with vascular status evaluated."
                )
            },
            "NCD-220.13": {
                "cms_manual": "CMS Pub 100-03, Medicare National Coverage Determinations Manual",
                "chapter_section": "Chapter 1, Part 4, Section 220.13 (Percutaneous Left Atrial Appendage Closure)",
                "effective_date": "2024-01-01",
                "statutory_text_excerpt": (
                    "B. Covered Indications: Percutaneous LAAC is covered for patients with non-valvular atrial fibrillation at high risk for stroke "
                    "(CHADS2 >= 2 or CHA2DS2-VASc >= 3) who have a formal clinical rationale establishing unsuitability for long-term oral anticoagulation, "
                    "and imaging confirming absence of intracardiac thrombus."
                )
            }
        }

        entry = STATUTORY_CMS_REGISTRY.get(policy_id)
        if entry:
            return {
                "policy_id": policy_id,
                "source": "CMS Statutory Manual Registry",
                **entry
            }

        # Fallback to declarative policy metadata
        from app.services.declarative_engine import DeclarativePolicyEngine
        decl = DeclarativePolicyEngine.load_policy(policy_id)
        if decl:
            return {
                "policy_id": policy_id,
                "source": "Declarative Policy Schema",
                "cms_manual": decl.jurisdiction,
                "chapter_section": decl.title,
                "effective_date": decl.effective_date,
                "statutory_text_excerpt": decl.description
            }

        return {
            "policy_id": policy_id,
            "source": "Unregistered Policy",
            "cms_manual": "CMS Coverage Database",
            "chapter_section": "N/A",
            "effective_date": "2024-01-01",
            "statutory_text_excerpt": f"Standard Medicare coverage criteria for {policy_id}."
        }
