import json
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.agents.abstention_gate import CalibratedAbstentionGate, evaluate_criteria_combination
from app.agents.adversarial_verifier import AdversarialVerificationAgent
from app.agents.criteria_evaluator import CriteriaEvaluationAgent
from app.agents.critic_agent import CriticAgent
from app.agents.llm_proposer import LLMProposalAgent
from app.agents.missing_evidence_agent import MissingEvidenceAgent
from app.agents.policy_retriever import PolicyRetrievalAgent
from app.agents.state_machine import ClinicalAdjudicationStateMachine
from app.core.config import settings
from app.core.security import compute_audit_hash, sanitize_phi
from app.core.structured_note import annotate_span_provenance, normalize_structured_note
from app.db.models import AdjudicationLog, MedicarePolicy
from app.schemas.contracts import (
    AdjudicationDecision,
    DeterminationStatus,
    FinalAdjudication,
    MultiPolicyScanResponse,
    PolicyMatchSummary,
)
from app.services.billing_validator import BillingValidatorService
from app.services.hybrid_retriever import HybridPolicyRetriever
from app.services.timeline_analyzer import TimelineAnalyzerService


def _is_valid_clinical_sub_requirement(
    val: str,
    ccode: str = "",
    crit_desc: str = "",
    crit_name: str = "",
) -> bool:
    """
    Task 1 (v77 & v78): A named_sub_requirement counts as specific ONLY if it names
    a clinical sub-requirement of the criterion (a phrase from the criterion's
    own text, e.g. named finding, test, duration, or threshold) and NEVER if it
    is a criterion code, requirement reference, or empty string.
    """
    if not val:
        return False
    v = val.strip()
    if len(v) < 3 or v.lower() in ("none", "n/a", "empty"):
        return False
    if ccode and v.lower() == ccode.strip().lower():
        return False
    if crit_desc and v.lower() == crit_desc.strip().lower():
        return False
    if crit_name and v.lower() == crit_name.strip().lower():
        return False
    # Explicitly disallow criterion codes (CRIT-...), requirement references (REQUIREMENT ...),
    # or numbered references like 2.1.1.1.1
    if re.match(r"^CRIT-[A-Z0-9_-]+$", v, re.IGNORECASE):
        return False
    if re.match(r"^REQUIREMENT(?:\s+[\d\.]+)?$", v, re.IGNORECASE):
        return False
    return not bool(re.match(r"^[\d]+(?:\.[\d]+)+$", v))


class MultiAgentVerificationPipeline:
    """
    CarePolicyGuard: Asynchronous Multi-Agent Clinical Evidence & Coverage Verification Engine
    Orchestrates:
    - Agent 1: Policy Retrieval
    - Agent 2: Criteria Evaluation
    - Agent 3: Adversarial Verification
    - Agent 4: Calibrated Abstention Gate
    Computes cryptographic chain-of-custody audit hashes and persists tamper-evident logs.
    """

    def __init__(self, db: Optional[Session] = None):
        self.db = db
        self.retrieval_agent = PolicyRetrievalAgent(db=db)
        self.hybrid_retriever = HybridPolicyRetriever(db=db)
        self.evaluator_agent = CriteriaEvaluationAgent()
        self.verifier_agent = AdversarialVerificationAgent()
        self.critic_agent = CriticAgent()
        self.missing_evidence_agent = MissingEvidenceAgent()
        self.llm_proposer = LLMProposalAgent()
        self.abstention_gate = CalibratedAbstentionGate(tau=settings.ABSTENTION_THRESHOLD)
        self.state_machine = ClinicalAdjudicationStateMachine(db=db, tau=settings.ABSTENTION_THRESHOLD)

    def run_deterministic_fallback(
        self,
        criteria_defs: list[dict[str, Any]],
        sanitized_ehr: str,
        gate_tau: float,
        case_id: str | None = None,
    ) -> tuple[
        AdjudicationDecision,
        bool,
        float,
        float,
        str | None,
        str | None,
        list[Any],
        list[Any],
    ]:
        """
        Deterministic fallback adjudication pipeline (Task 5).
        Direct policy-as-data evaluation using DeclarativePolicyEngine, followed by
        AdversarialVerificationAgent and CalibratedAbstentionGate.
        Invoked if autonomous agents abstain, time out, or produce no gate-passing judgment.
        """
        from app.services.declarative_engine import DeclarativePolicyEngine
        criteria_assessments = []
        for crit in criteria_defs:
            decl_crit = DeclarativePolicyEngine.compile_from_dict(crit)
            assessment = DeclarativePolicyEngine.evaluate(decl_crit, sanitized_ehr)
            criteria_assessments.append(assessment)

        verification_audits, _ = self.verifier_agent.debate_and_verify(
            assessments=criteria_assessments,
            criteria_defs=criteria_defs,
            ehr_narrative=sanitized_ehr,
            evaluator_agent=self.evaluator_agent,
            llm_proposer=self.llm_proposer,
            max_rounds=1
        )

        gate = CalibratedAbstentionGate(tau=gate_tau)
        (
            decision,
            abstention_status,
            raw_aggregate_conf,
            calibrated_aggregate_conf,
            abstention_reason,
            clinician_action_notes
        ) = gate.evaluate(criteria_assessments, verification_audits)

        return (
            decision,
            abstention_status,
            raw_aggregate_conf,
            calibrated_aggregate_conf,
            abstention_reason,
            clinician_action_notes,
            criteria_assessments,
            verification_audits,
        )

    async def adjudicate(
        self,
        patient_id: str,
        policy_id: Optional[str],
        ehr_narrative: str,
        user_id: Optional[int] = None,
        custom_tau: Optional[float] = None,
        save_record: bool = True,
        cpt_codes: Optional[List[str]] = None,
        icd10_codes: Optional[List[str]] = None,
        execution_mode: str = "deterministic",
    ) -> FinalAdjudication:
        """Asynchronous wrapper executing the end-to-end multi-agent clinical verification workflow."""
        return self.adjudicate_sync(
            patient_id=patient_id,
            policy_id=policy_id,
            ehr_narrative=ehr_narrative,
            user_id=user_id,
            custom_tau=custom_tau,
            save_record=save_record,
            cpt_codes=cpt_codes,
            icd10_codes=icd10_codes,
            execution_mode=execution_mode,
        )

    def adjudicate_sync(
        self,
        patient_id: str,
        policy_id: Optional[str],
        ehr_narrative: str,
        user_id: Optional[int] = None,
        custom_tau: Optional[float] = None,
        save_record: bool = True,
        cpt_codes: Optional[List[str]] = None,
        icd10_codes: Optional[List[str]] = None,
        execution_mode: str = "deterministic",
    ) -> FinalAdjudication:
        """
        Executes the end-to-end multi-agent clinical verification workflow.
        """
        start_time = time.perf_counter()
        timestamp = datetime.now(timezone.utc)
        case_id = f"CASE-{uuid.uuid4().hex[:12].upper()}"

        # Reset per-case LLM call and latency budget at case boundary
        if hasattr(self.llm_proposer, "reset_case_budget"):
            self.llm_proposer.reset_case_budget()

        # 1. Structured JSON/doc_facts notes -> flattened evidence lines (original kept as prefix)
        _raw_ehr_narrative = ehr_narrative
        ehr_narrative = normalize_structured_note(ehr_narrative)
        _structured_appended = ehr_narrative != _raw_ehr_narrative
        # 1b. Compliance Layer: PHI Sanitization
        sanitized_ehr = sanitize_phi(ehr_narrative) if settings.ENABLE_PHI_MASKING else ehr_narrative
        masked_patient_id = f"PT-***{patient_id[-4:]}" if len(patient_id) > 4 else f"PT-***"

        # Initialize Case Message Board for the full adjudication lifecycle (Task 1 & Task 5)
        from app.schemas.message_board import BoardMessageType, CaseMessageBoard
        board = CaseMessageBoard(case_id=case_id)

        # 1b. Policy Shortlist & Governing Directive Selection (Task 1, Task 2, Task 3, Task 4)
        is_auto_policy = (not policy_id) or str(policy_id).strip().upper() in ("AUTO", "AUTOMATIC", "DETECT", "HYBRID", "NONE")
        policy_choice_metadata: Dict[str, Any] = {}

        if is_auto_policy:
            from app.services.policy_shortlist_service import PolicyShortlistService
            shortlist_data = PolicyShortlistService.compute_shortlist(sanitized_ehr, db=self.db, top_k=5)

            # Post POLICY_SHORTLIST on board for auto flow (Task 5)
            board.post(
                agent="Policy Shortlist Evaluator",
                message_type=BoardMessageType.POLICY_SHORTLIST,
                content=(
                    f"Evaluated Medicare policy shortlist: {len(shortlist_data.get('shortlist', []))} candidate policies ranked "
                    f"by unified lexical-semantic score and criteria coverage (status: {shortlist_data['status']})."
                ),
                metadata={
                    "shortlist_status": shortlist_data["status"],
                    "candidates": [
                        {
                            "rank": c["rank"],
                            "policy_id": c["policy_id"],
                            "title": c["policy_title"],
                            "unified_score": c["unified_score"],
                            "reranked_score": c["reranked_score"],
                            "coverage": c["coverage_display"],
                            "matching_phrases": c["matching_phrases"]
                        }
                        for c in shortlist_data.get("shortlist", [])
                    ],
                    "margin_threshold": shortlist_data.get("margin_threshold", 0.08),
                    "coverage_floor": shortlist_data.get("coverage_floor", 0.33)
                }
            )

            if shortlist_data["status"] == "PRESELECTED":
                policy_id = shortlist_data["preselected_policy_id"]
                policy_choice_metadata = {
                    "chooser": "auto",
                    "reason": "Confident score margin and statutory criteria coverage threshold satisfied",
                    "margin": shortlist_data.get("preselection_margin"),
                    "coverage_ratio": shortlist_data.get("preselection_coverage_ratio"),
                    "status": "PRESELECTED",
                    "timestamp": timestamp.isoformat()
                }
                retrieval_insights = {
                    "auto_discovered": True,
                    "selected_policy_id": policy_id,
                    "selected_policy_title": shortlist_data.get("preselected_policy_title", ""),
                    "candidates": shortlist_data.get("shortlist", []),
                    "shortlist_status": shortlist_data["status"],
                    "margin": shortlist_data.get("preselection_margin")
                }
                board.post(
                    agent="Policy Shortlist Evaluator",
                    message_type=BoardMessageType.POLICY_CHOSEN,
                    content=f"Policy {policy_id} pre-selected automatically under margin rule ({shortlist_data['message']}).",
                    metadata={
                        "chosen_policy_id": policy_id,
                        "chooser": "auto",
                        "margin": shortlist_data.get("preselection_margin"),
                        "coverage_ratio": shortlist_data.get("preselection_coverage_ratio"),
                        "status": "PRESELECTED"
                    }
                )
            else:
                # TASK 4 BINDING RULE:
                # Delete fallback to NCD-20.4. When AUTO has no pre-selected policy or no governing policy found,
                # the system MUST NOT silently adjudicate under a guessed policy. It halts and returns DEFERRED_TO_HUMAN.
                policy_choice_metadata = {
                    "chooser": "none",
                    "reason": shortlist_data["message"],
                    "margin": shortlist_data.get("preselection_margin"),
                    "coverage_ratio": shortlist_data.get("preselection_coverage_ratio"),
                    "status": shortlist_data["status"],
                    "timestamp": timestamp.isoformat()
                }
                retrieval_insights = {
                    "auto_discovered": True,
                    "selected_policy_id": None,
                    "selected_policy_title": "No Governing Medicare Policy Selected",
                    "candidates": shortlist_data.get("shortlist", []),
                    "shortlist_status": shortlist_data["status"],
                    "margin": shortlist_data.get("preselection_margin")
                }
                board.post(
                    agent="Policy Shortlist Evaluator",
                    message_type=BoardMessageType.POLICY_CHOSEN,
                    content=f"No governing policy chosen (status: {shortlist_data['status']}). Reason: {shortlist_data['message']}. Adjudication halted with documentation alert.",
                    metadata={
                        "chosen_policy_id": None,
                        "chooser": "none",
                        "status": shortlist_data["status"],
                        "reason": shortlist_data["message"]
                    }
                )
                board.post(
                    agent="Agent 4: Calibrated Abstention Gate",
                    message_type=BoardMessageType.HALT,
                    content=f"Adjudication halted: {shortlist_data['message']}",
                    metadata={"decision": "DEFERRED_TO_HUMAN", "reason": shortlist_data["message"]}
                )
                return self._build_no_governing_policy_result(
                    case_id=case_id,
                    patient_id_masked=masked_patient_id,
                    sanitized_ehr=sanitized_ehr,
                    shortlist_data=shortlist_data,
                    policy_choice_metadata=policy_choice_metadata,
                    retrieval_insights=retrieval_insights,
                    board=board,
                    execution_mode=execution_mode,
                    user_id=user_id,
                    save_record=save_record
                )
        else:
            grounded_rag = self.hybrid_retriever.retrieve_grounded_chunks(
                sanitized_ehr,
                policy_id=policy_id,
                top_k=5,
                fail_closed=False,
            )
            grounded_chunks = grounded_rag.get("chunks", [])
            policy_choice_metadata = {
                "chooser": "clinician",
                "reason": "Direct manual policy selection by clinician",
                "selected_policy_id": policy_id,
                "status": "MANUAL_SELECT",
                "timestamp": timestamp.isoformat(),
                "grounded_rag_status": grounded_rag.get("status"),
            }
            retrieval_insights = {
                "auto_discovered": False,
                "selected_policy_id": policy_id,
                "candidates": [],
                "shortlist_status": "MANUAL_SELECT",
                "grounded_chunks": [
                    {
                        "chunk_id": ch["chunk_id"],
                        "policy_id": ch["policy_id"],
                        "section": ch["section"],
                        "bm25_score": ch["bm25_score"],
                        "dense_score": ch["dense_score"],
                        "rrf_score": ch["rrf_score"],
                        "rerank_score": ch["rerank_score"],
                    }
                    for ch in grounded_chunks
                ],
                "store_validation": grounded_rag.get("store_validation"),
                "grounded_rag_status": grounded_rag.get("status"),
            }
            board.post(
                agent="Policy Shortlist Evaluator",
                message_type=BoardMessageType.POLICY_CHOSEN,
                content=(
                    f"Governing policy {policy_id} selected manually by clinician; "
                    f"retrieved {len(grounded_chunks)} grounded policy chunk(s) as evidence support "
                    f"(DB criteria remain authoritative)."
                ),
                metadata={
                    "chosen_policy_id": policy_id,
                    "chooser": "clinician",
                    "status": "MANUAL_SELECT",
                    "grounded_chunk_ids": [ch["chunk_id"] for ch in grounded_chunks],
                    "grounded_rag_status": grounded_rag.get("status"),
                }
            )

        # 2. Agent 1: Policy Retrieval
        policy_obj = self.retrieval_agent.retrieve_policy(policy_id)
        if not policy_obj:
            # Fallback policy criteria if not in DB yet
            criteria_defs = self._get_fallback_criteria(policy_id)
            policy_title = f"Medicare Policy {policy_id}"
        else:
            policy_title = policy_obj.title
            criteria_defs = self.retrieval_agent.get_structured_criteria(policy_id)

        gate_tau = custom_tau or settings.ABSTENTION_THRESHOLD
        state_transitions = None

        if execution_mode == "state_machine":
            # State Machine Adjudication Mode:
            # Stages 0-6 with Structured Extractor, Critic Cross-Examination, Slice Check & Calibrated Gate
            sm_engine = ClinicalAdjudicationStateMachine(db=self.db, tau=gate_tau)
            sm_res = sm_engine.execute_state_machine(
                patient_id=masked_patient_id,
                policy_id=policy_id,
                policy_title=policy_title,
                criteria_list=criteria_defs,
                raw_ehr_text=sanitized_ehr
            )
            decision = AdjudicationDecision(sm_res["final_decision"])
            abstention_status = sm_res["abstention_status"]
            raw_aggregate_conf = sm_res["raw_confidence"]
            calibrated_aggregate_conf = sm_res["calibrated_confidence"]
            abstention_reason = sm_res.get("abstention_reason") or ("; ".join(sm_res.get("abstention_reasons", [])) if sm_res.get("abstention_reasons") else None)
            clinician_action_notes = sm_res.get("clinician_action_notes")
            state_transitions = [t.model_dump() for t in sm_engine.transitions]
            criteria_assessments = sm_res.get("criterion_assessments", [])
            verification_audits = sm_res.get("verification_audits", [])
            agent2_tool_decisions = []
            agent3_debate_rounds = []
        elif execution_mode == "declarative":
            # Declarative Adjudication Mode:
            # Direct policy-as-data evaluation using DeclarativePolicyEngine, followed by Agent 3 & Agent 4
            from app.services.declarative_engine import DeclarativePolicyEngine
            criteria_assessments = []
            agent2_tool_decisions = []
            for crit in criteria_defs:
                decl_crit = DeclarativePolicyEngine.compile_from_dict(crit)
                assessment = DeclarativePolicyEngine.evaluate(decl_crit, sanitized_ehr)
                # If deterministic match missed an inclusion criterion and LLM proposer is enabled, trigger runtime synonymy conversation
                if (
                    not decl_crit.is_exclusion
                    and assessment.status in [DeterminationStatus.INSUFFICIENT_EVIDENCE, DeterminationStatus.NOT_MET]
                    and getattr(self.llm_proposer, "enabled", False)
                    and hasattr(self.llm_proposer, "run_synonymy_conversation")
                ):
                    verified_span, conv_msgs = self.llm_proposer.run_synonymy_conversation(
                        criterion=crit,
                        ehr_narrative=sanitized_ehr,
                        failed_reason=assessment.clinical_rationale or "Deterministic match missed wording",
                        verifier_agent=self.verifier_agent,
                        case_id=case_id
                    )
                    if verified_span:
                        assessment.verified_spans.append(verified_span)
                        assessment.raw_confidence = verified_span.confidence or 0.95
                        if not decl_crit.is_exclusion:
                            assessment.status = DeterminationStatus.MET
                            assessment.clinical_rationale += f" [Conversationally Verified LLM Proposal Accepted: '{verified_span.source_text}']"
                        else:
                            assessment.status = DeterminationStatus.MET
                            assessment.clinical_rationale += f" [Conversationally Verified LLM Proposal Disqualifying: '{verified_span.source_text}']"
                criteria_assessments.append(assessment)

            # 4. Agent 3: Adversarial Verification (Multi-Round Debate Loop)
            verification_audits, agent3_debate_rounds = self.verifier_agent.debate_and_verify(
                assessments=criteria_assessments,
                criteria_defs=criteria_defs,
                ehr_narrative=sanitized_ehr,
                evaluator_agent=self.evaluator_agent,
                llm_proposer=self.llm_proposer,
                max_rounds=3
            )

            # 5. Agent 4: Calibrated Abstention Gate
            gate = CalibratedAbstentionGate(tau=gate_tau)
            (
                decision,
                abstention_status,
                raw_aggregate_conf,
                calibrated_aggregate_conf,
                abstention_reason,
                clinician_action_notes
            ) = gate.evaluate(criteria_assessments, verification_audits)
        elif execution_mode == "agentic":
            # Communicating Multi-Agent Adjudication Architecture (Tasks 1, 2, 3)
            from app.agents.toolbelt import AgentToolbelt
            from app.core.agentic_guardrails import (
                AgenticGuardrails,
                BudgetExhaustionHalt,
                GuardrailViolationError,
            )
            from app.core.candidate_span_extractor import CandidateSpanExtractor
            from app.core.llm_judge import ClinicalEquivalenceJudge, EquivalenceVerdict
            from app.schemas.contracts import ClinicalEvidenceSpan
            from app.schemas.message_board import BoardMessageType, CaseMessageBoard
            from app.services.declarative_engine import DeclarativePolicyEngine

            # board is already initialized at start of case and has recorded POLICY_SHORTLIST and POLICY_CHOSEN
            judge = ClinicalEquivalenceJudge(
                max_time_per_case_seconds=60.0,
                max_calls_per_case=AgenticGuardrails.MAX_LLM_CALLS_PER_CASE,
            )
            judge.timeout_seconds = 30.0
            judge.reset_case_budget()
            toolbelt = AgentToolbelt(db=self.db, concept_map=None)
            fallback_activated = False
            fallback_reason = None
            provisional_equivalences: list[dict[str, Any]] = []

            # Task 1 & 2: Agent 1 posts POLICY_SELECTED with score and margin
            # to runner-up.  Score/margin are None when unavailable (no
            # candidates, no runner-up, or no recorded score) -- never a
            # fabricated 1.0.
            def _candidate_score(cand):
                for key in ("reranked_score", "unified_score", "score"):
                    if cand.get(key) is not None:
                        return cand[key]
                return None

            top_score = None
            margin_to_runner_up = None
            if retrieval_insights and retrieval_insights.get("candidates"):
                cands = retrieval_insights["candidates"]
                top_score = _candidate_score(cands[0])
                if len(cands) > 1 and top_score is not None:
                    runner_up_score = _candidate_score(cands[1])
                    if runner_up_score is not None:
                        margin_to_runner_up = round(top_score - runner_up_score, 3)

            score_text = f"{top_score:.3f}" if top_score is not None else "unavailable"
            margin_text = (
                f"{margin_to_runner_up:.3f}"
                if margin_to_runner_up is not None
                else "unavailable (no runner-up)"
            )
            p_selected_content = (
                f"Selected policy {policy_id} ('{policy_title}') with retrieval score {score_text} "
                f"(margin to runner-up: {margin_text})."
            )
            if margin_to_runner_up is not None and margin_to_runner_up < 0.10:
                p_selected_content += f" WARNING: Margin to runner-up ({margin_to_runner_up:.3f}) < 0.10; policy retrieval uncertainty noted."

            board.post(
                agent="Agent 1: Policy Retrieval",
                message_type=BoardMessageType.POLICY_SELECTED,
                content=p_selected_content,
                metadata={
                    "policy_id": policy_id,
                    "retrieval_score": top_score,
                    "margin_to_runner_up": margin_to_runner_up,
                    "uncertainty_flag": (margin_to_runner_up is not None and margin_to_runner_up < 0.10)
                }
            )

            # Task 1: Agent 1 Case Coordinator posts initial plan
            candidate_list = (retrieval_insights.get("candidates", []) if retrieval_insights else [])[:5]
            cand_ids = [c.get("policy_id", "") for c in candidate_list]
            board.post(
                agent="Agent 1: Case Coordinator",
                message_type=BoardMessageType.PLAN,
                content=(
                    f"Coordinator Initial Plan: Governing policy {policy_id} ('{policy_title}') selected. "
                    f"Candidates considered: {', '.join(cand_ids) or policy_id}. "
                    f"Execution strategy: Autonomous agentic toolbelt with two-sided adversarial debate. "
                    f"Task assignment: Agent 2 to evaluate statutory criteria and argue for satisfaction."
                ),
                metadata={
                    "coordinator": "Agent 1",
                    "selected_policy_id": policy_id,
                    "candidates": candidate_list,
                    "execution_strategy": "two_sided_debate_with_toolbelt",
                    "task_assignment": "Agent 2: Clinical Evaluator"
                }
            )

            # Task 1 & Task 4: Agent 2 Planning & Dynamic Tool Selection
            # 1. Deterministic preliminary pass to categorize criteria
            settled_codes: list[str] = []
            needs_judge_codes: list[str] = []
            missing_evidence_codes: list[str] = []
            prelim_assessments: dict[str, Any] = {}
            candidate_spans_cache: dict[str, list[Any]] = {}
            omission_flags: dict[str, bool] = {}

            # Exclusions checked first
            ordered_criteria = sorted(criteria_defs, key=lambda c: 0 if c.get("is_exclusion", False) else 1)

            for crit in ordered_criteria:
                ccode = crit.get("criterion_code", "UNKNOWN")
                is_excl = crit.get("is_exclusion", False)
                decl_crit = DeclarativePolicyEngine.compile_from_dict(crit)
                ass = DeclarativePolicyEngine.evaluate(decl_crit, sanitized_ehr)
                prelim_assessments[ccode] = ass

                if ass.status != DeterminationStatus.MET:
                    has_omiss, _ = self.verifier_agent.audit_negative_omissions(ass, crit, sanitized_ehr)
                    omission_flags[ccode] = has_omiss
                else:
                    omission_flags[ccode] = False

                if not is_excl and ass.status not in (DeterminationStatus.MET, DeterminationStatus.NOT_MET):
                    cands = CandidateSpanExtractor.extract_candidates(
                        ehr_narrative=sanitized_ehr,
                        criterion=crit,
                        max_candidates=3
                    )
                    candidate_spans_cache[ccode] = cands

            # Statutory denial check: proven exclusion MET deterministically
            has_met_exclusion = any(
                crit.get("is_exclusion", False) and prelim_assessments[crit.get("criterion_code", "")].status == DeterminationStatus.MET
                for crit in ordered_criteria
            )

            # Task 3(a): Deterministic Fast Path (honoring OR-groups, exemptions, and technical roles via shared helper)
            ordered_assessments = [prelim_assessments[crit.get("criterion_code", "")] for crit in ordered_criteria]
            combo_prelim = evaluate_criteria_combination(ordered_assessments)
            all_mandatory_met_deterministic = combo_prelim.all_mandatory_satisfied

            fast_path_activated = False
            technical_flags_list: list[str] = list(combo_prelim.technical_flags)
            if all_mandatory_met_deterministic and not has_met_exclusion:
                fast_path_activated = True
                criteria_assessments = ordered_assessments
                decision = AdjudicationDecision.APPROVED
                abstention_status = False
                raw_aggregate_conf = 0.95
                calibrated_aggregate_conf = 0.95
                abstention_reason = None
                tech_note = (
                    f" [Technical flags (non-blocking): {', '.join(technical_flags_list)}]"
                    if technical_flags_list
                    else ""
                )
                clinician_action_notes = f"Fast-path: All mandatory statutory coverage criteria verified deterministically with exact character grounding.{tech_note}"
                board.post(
                    agent="Agent 2: Clinical Evaluator",
                    message_type=BoardMessageType.DECISION,
                    content="Fast-path Determination: APPROVED. All mandatory statutory criteria verified deterministically with zero LLM calls.",
                    metadata={"fast_path": True, "decision": "APPROVED", "llm_calls": 0, "technical_flags": technical_flags_list}
                )

            # Case is abstention-bound deterministically if:
            # 1. No exclusion is MET (not a statutory denial)
            # 2. AND (at least one unexempted/ungrouped medical-necessity inclusion is INSUFFICIENT_EVIDENCE or any criterion is omission-bound)
            is_abstention_bound = (not has_met_exclusion) and (
                bool(combo_prelim.insufficient_codes)
                or any(omission_flags.get(c.get("criterion_code", ""), False) for c in ordered_criteria)
            )

            settled_codes = []
            needs_judge_codes = []
            missing_evidence_codes = []

            for crit in ordered_criteria:
                ccode = crit.get("criterion_code", "UNKNOWN")
                is_excl = crit.get("is_exclusion", False)
                ass = prelim_assessments[ccode]
                has_omiss = omission_flags.get(ccode, False)

                if is_excl:
                    if ass.status == DeterminationStatus.MET:
                        settled_codes.append(ccode)
                    elif is_abstention_bound and has_omiss:
                        needs_judge_codes.append(ccode)
                    else:
                        settled_codes.append(ccode)
                else:
                    if ass.status == DeterminationStatus.MET or ccode in combo_prelim.satisfied_via_combination_codes:
                        settled_codes.append(ccode)
                    else:
                        # Task 1: Every unproven mandatory criterion must be routed to judging agents before deferral
                        needs_judge_codes.append(ccode)

            # Task 4 (v77): Allocate frozen per-case budget (60s / 8 calls) per criterion needing evaluation
            num_judge_targets = max(1, len(needs_judge_codes))
            crit_time_budget_sec = round(AgenticGuardrails.MAX_LLM_TIME_PER_CASE_SECONDS / num_judge_targets, 1)
            crit_call_budget = max(1, AgenticGuardrails.MAX_LLM_CALLS_PER_CASE // num_judge_targets)

            # Post Task 2 PLAN message to board (Agent 1 Case Coordinator ownership)
            plan_meta = {
                "settled_deterministic": settled_codes,
                "needs_judge": needs_judge_codes,
                "missing_evidence": missing_evidence_codes,
                "per_criterion_time_budget_seconds": crit_time_budget_sec,
                "per_criterion_call_budget": crit_call_budget,
                "routing": {
                    c.get("criterion_code", ""): (
                        "SETTLED_DETERMINISTIC" if c.get("criterion_code") in settled_codes
                        else ("NEEDS_JUDGE" if c.get("criterion_code") in needs_judge_codes else "MISSING_EVIDENCE")
                    )
                    for c in criteria_defs
                },
                "coordinator": "Agent 1",
                "execution_strategy": "two_sided_debate_with_toolbelt"
            }
            board.post(
                agent="Agent 2: Clinical Evaluator",
                message_type=BoardMessageType.PLAN,
                content=(
                    f"Adjudication Plan: {len(settled_codes)} settled deterministically "
                    f"({', '.join(settled_codes) or 'none'}), {len(needs_judge_codes)} need LLM judgment "
                    f"({', '.join(needs_judge_codes) or 'none'}), {len(missing_evidence_codes)} missing evidence "
                    f"({', '.join(missing_evidence_codes) or 'none'}). Execution strategy: Two-sided adversarial debate "
                    f"with Agent 2 arguing for satisfaction and Agent 3 verifying/advocating via toolbelt."
                ),
                metadata=plan_meta
            )

            # Routing metrics
            judge_calls_otherwise_deferring = 0
            judge_calls_already_settled = 0
            debated_criteria_outcomes: dict[str, str] = {}

            if not fast_path_activated:
                criteria_assessments = []
            agent2_tool_decisions = []
            short_circuit_denial = False
            budget_halt = False
            denial_reason = ""
            total_agent_turns = 2  # Agent 1 was turn 1, Agent 2 plan was turn 2
            verification_audits = []
            agent3_debate_rounds = []

            criteria_loop_target = [] if fast_path_activated else ordered_criteria
            for crit in criteria_loop_target:
                ccode = crit.get("criterion_code", "UNKNOWN")
                is_excl = crit.get("is_exclusion", False)
                total_agent_turns += 1
                assessment = prelim_assessments.get(ccode)

                if is_excl:
                    if assessment.status == DeterminationStatus.MET:
                        short_circuit_denial = True
                        denial_reason = f"Statutory exclusion {ccode} triggered: '{assessment.clinical_rationale}'"
                        toolbelt.tool_attribution[ccode] = "deterministic_check"
                        toolbelt._log_execution(
                            agent="Agent 1",
                            tool="deterministic_check",
                            criterion_code=ccode,
                            clinical_rationale="Evaluate exclusion criterion against note",
                            inputs={"criterion_code": ccode},
                            result={"status": "MET"},
                            what_changed=f"Statutory exclusion {ccode} MET",
                            duration_ms=0.0
                        )
                        board.post(
                            agent="Agent 2: Clinical Evaluator",
                            message_type=BoardMessageType.ASSESSMENT_PROPOSED,
                            content=f"Statutory exclusion {ccode} MET: Disqualifying condition proven in note: '{assessment.clinical_rationale}'. Short-circuiting to DENIAL.",
                            criterion_code=ccode,
                            evidence=(assessment.verified_spans[0] if assessment.verified_spans else None),
                            metadata={"is_exclusion": True, "status": "MET", "short_circuit": True}
                        )
                        criteria_assessments.append(assessment)
                        break
                    elif ccode not in needs_judge_codes:
                        toolbelt.tool_attribution[ccode] = "deterministic_check"
                        toolbelt._log_execution(
                            agent="Agent 1",
                            tool="deterministic_check",
                            criterion_code=ccode,
                            clinical_rationale="Evaluate exclusion criterion against note",
                            inputs={"criterion_code": ccode},
                            result={"status": "NOT_MET"},
                            what_changed=f"Statutory exclusion {ccode} ruled out",
                            duration_ms=0.0
                        )
                        board.post(
                            agent="Agent 2: Clinical Evaluator",
                            message_type=BoardMessageType.ASSESSMENT_PROPOSED,
                            content=f"Statutory exclusion {ccode} ruled out: no disqualifying condition documented in note.",
                            criterion_code=ccode,
                            metadata={"is_exclusion": True, "status": "NOT_MET"}
                        )
                        criteria_assessments.append(assessment)
                        continue

                # For inclusion criteria:
                if not is_excl and assessment.status == DeterminationStatus.MET:
                    sp = assessment.verified_spans[0] if assessment.verified_spans else None
                    sp_text = sp.source_text if sp else "Exact phrase"
                    toolbelt.tool_attribution[ccode] = "deterministic_check"
                    toolbelt._log_execution(
                        agent="Agent 2",
                        tool="deterministic_check",
                        criterion_code=ccode,
                        clinical_rationale="Deterministic check satisfied inclusion criterion",
                        inputs={"criterion_code": ccode},
                        result={"status": "MET"},
                        what_changed=f"Inclusion criterion {ccode} satisfied deterministically",
                        duration_ms=0.0
                    )
                    board.post(
                        agent="Agent 2: Clinical Evaluator",
                        message_type=BoardMessageType.ASSESSMENT_PROPOSED,
                        content=f"Inclusion criterion {ccode} satisfied deterministically: '{sp_text}' (Raw confidence: {assessment.raw_confidence:.2f}).",
                        criterion_code=ccode,
                        evidence=sp,
                        metadata={"deterministic": True, "raw_confidence": assessment.raw_confidence}
                    )
                    criteria_assessments.append(assessment)
                    continue

                if not is_excl and assessment.status == DeterminationStatus.NOT_MET and ccode not in needs_judge_codes:
                    # Reconciliation Invariant: Proven negative is never overturned by an LLM
                    toolbelt.tool_attribution[ccode] = "deterministic_check"
                    toolbelt._log_execution(
                        agent="Agent 2",
                        tool="deterministic_check",
                        criterion_code=ccode,
                        clinical_rationale="Deterministic check verified negative finding",
                        inputs={"criterion_code": ccode},
                        result={"status": "NOT_MET"},
                        what_changed=f"Inclusion criterion {ccode} evaluated NOT_MET deterministically",
                        duration_ms=0.0
                    )
                    board.post(
                        agent="Agent 2: Clinical Evaluator",
                        message_type=BoardMessageType.ASSESSMENT_PROPOSED,
                        content=f"Inclusion criterion {ccode} evaluated NOT_MET deterministically. Grounded negative reconciliation rule applies: LLM cannot overturn proven negative.",
                        criterion_code=ccode,
                        metadata={"deterministic": True, "reconciliation_locked": True}
                    )
                    criteria_assessments.append(assessment)
                    continue

                # If missing evidence (zero candidate spans extracted), do NOT burn LLM calls unless routed to judge
                candidate_spans = candidate_spans_cache.get(ccode, [])
                if not candidate_spans and ccode not in needs_judge_codes:
                    board.post(
                        agent="Agent 2: Clinical Evaluator",
                        message_type=BoardMessageType.ASSESSMENT_PROPOSED,
                        content=f"Zero candidate evidence spans found in narrative for {ccode}; status remains INSUFFICIENT_EVIDENCE.",
                        criterion_code=ccode,
                        metadata={"candidate_count": 0}
                    )
                    criteria_assessments.append(assessment)
                    continue

                # Task 2 & Task 4: Evaluate otherwise-deferring criterion with LLM Judge (criterion-level mode)
                promoted = False
                budget_halt = False

                if ccode in needs_judge_codes:
                    judge_calls_otherwise_deferring += 1
                else:
                    judge_calls_already_settled += 1

                try:
                    if judge.case_call_count >= AgenticGuardrails.MAX_LLM_CALLS_PER_CASE:
                        raise BudgetExhaustionHalt("LLM_CALLS", AgenticGuardrails.MAX_LLM_CALLS_PER_CASE, judge.case_call_count)
                    AgenticGuardrails.check_budgets(
                        llm_calls=judge.case_call_count,
                        elapsed_seconds=judge.case_elapsed_ms / 1000.0,
                        agent_turns=total_agent_turns,
                        criterion_debate_rounds=0
                    )
                except BudgetExhaustionHalt as bh:
                    board.post(
                        agent="Agent 4: Abstention Gate",
                        message_type=BoardMessageType.HALT,
                        content=f"HALT triggered: {bh}. Execution bounds reached; case defers to human clinician.",
                        criterion_code=ccode,
                        metadata={"resource": bh.resource, "limit": bh.limit}
                    )
                    budget_halt = True
                    criteria_assessments.append(assessment)
                    break

                total_agent_turns += 1

                # Task 2: Call judge_criterion_sync
                crit_judgment = judge.judge_criterion_sync(
                    criterion=crit,
                    note_text=sanitized_ehr,
                    deterministic_assessment=assessment
                )

                board.post(
                    agent="Agent 2: Clinical Evaluator",
                    message_type=BoardMessageType.JUDGMENT,
                    content=(
                        f"LLM Judge evaluated criterion {ccode}: status={crit_judgment.status} "
                        f"(Rationale: {crit_judgment.rationale}; quoted_evidence: '{crit_judgment.quoted_evidence[:80]}...')."
                    ),
                    criterion_code=ccode,
                    evidence={"quoted_evidence": crit_judgment.quoted_evidence},
                    metadata={
                        "status": crit_judgment.status,
                        "confidence": crit_judgment.confidence,
                        "elapsed_ms": crit_judgment.elapsed_ms,
                        "status_code": crit_judgment.status_code
                    }
                )
                toolbelt._log_execution(
                    agent="Agent 2",
                    tool="judge_criterion",
                    criterion_code=ccode,
                    clinical_rationale="Evaluate criterion clinical equivalence using local LLM judge",
                    inputs={"criterion_code": ccode},
                    result={"status": crit_judgment.status, "quoted_evidence": crit_judgment.quoted_evidence[:80]},
                    what_changed=f"Judge evaluated {ccode}: status={crit_judgment.status}",
                    duration_ms=crit_judgment.elapsed_ms
                )

                if crit_judgment.status == "MET" and crit_judgment.quoted_evidence:
                    # Gate A: Verbatim grounding check
                    s, e = LLMProposalAgent.locate_claimed_span(sanitized_ehr, crit_judgment.quoted_evidence, allow_repair=True)
                    if s == -1 or e == -1:
                        # Task 3(a) (v77): Span normalization before Gate A failure
                        # Propose the nearest verbatim span from the note for the same finding via semantic span search
                        norm_span = ClinicalEquivalenceJudge.select_most_relevant_span(
                            criterion=crit,
                            note_text=sanitized_ehr,
                            candidate_quote=crit_judgment.quoted_evidence,
                        )
                        if norm_span:
                            norm_s, norm_e = LLMProposalAgent.locate_claimed_span(sanitized_ehr, norm_span, allow_repair=True)
                            if norm_s != -1 and norm_e != -1:
                                s, e = norm_s, norm_e
                                crit_judgment.quoted_evidence = sanitized_ehr[s:e]
                    if s == -1 or e == -1:
                        board.post(
                            agent="Agent 3: Adversarial Verifier",
                            message_type=BoardMessageType.CHALLENGE,
                            content=f"Gate A Failure on {ccode}: Quoted evidence '{crit_judgment.quoted_evidence}' could not be located in narrative.",
                            criterion_code=ccode,
                            metadata={"gate": "Gate A", "failing_gate": "Gate A"}
                        )
                        board.post(
                            agent="Agent 2: Clinical Evaluator",
                            message_type=BoardMessageType.CONCEDE,
                            content=f"Conceding challenge on {ccode}: Gate A ungrounded quote; withdrawing judgment.",
                            criterion_code=ccode
                        )
                        toolbelt.record_mind_change(
                            agent="Agent 2",
                            criterion=ccode,
                            from_status="MET",
                            to_status="INSUFFICIENT_EVIDENCE",
                            reason=f"Gate A ungrounded quote: '{crit_judgment.quoted_evidence}' could not be located in narrative",
                            evidence_span=crit_judgment.quoted_evidence
                        )
                    else:
                        ev_span = ClinicalEvidenceSpan(
                            source_text=sanitized_ehr[s:e],
                            start_char=s,
                            end_char=e,
                            confidence=crit_judgment.confidence or 0.95
                        )
                        gate_res = AgenticGuardrails.evaluate_gate_chain(
                            candidate_span=ev_span,
                            criterion=crit,
                            ehr_narrative=sanitized_ehr,
                            concept_map=None,
                            verifier_agent=self.verifier_agent,
                            policy_domain=getattr(policy_obj, "category", None),
                            policy_id=policy_id,
                            judge_verified_met=(crit_judgment.status == "MET"),
                            conceded=(debated_criteria_outcomes.get(ccode) == "CONCEDED"),
                        )

                        if not gate_res["passed"]:
                            failing_gate = gate_res["failing_gate"]
                            reason = gate_res["reason"]
                            board.post(
                                agent="Agent 3: Adversarial Verifier",
                                message_type=BoardMessageType.CHALLENGE,
                                content=f"Challenge on {ccode} judgment span '{sanitized_ehr[s:e]}': Rejected by {failing_gate} ({reason}).",
                                criterion_code=ccode,
                                evidence=ev_span,
                                metadata={"failing_gate": failing_gate}
                            )
                            board.post(
                                agent="Agent 2: Clinical Evaluator",
                                message_type=BoardMessageType.CONCEDE,
                                content=f"Conceding challenge on {ccode} judgment span '{sanitized_ehr[s:e]}': {failing_gate} failure acknowledged.",
                                criterion_code=ccode
                            )
                            toolbelt.record_mind_change(
                                agent="Agent 2",
                                criterion=ccode,
                                from_status="MET",
                                to_status="INSUFFICIENT_EVIDENCE",
                                reason=f"{failing_gate} failure acknowledged: {reason}",
                                evidence_span=sanitized_ehr[s:e]
                            )
                        else:
                            if gate_res.get("is_provisional"):
                                # Task 1 (v72): Gate C provisional equivalence path
                                # When Gate A passes, judge verified MET, but concept is unmapped:
                                # Record judge-verified provisional equivalence, queue for human attestation, proceed on provisional verdict.
                                prov_entry = {
                                    "criterion_code": ccode,
                                    "concept_term": gate_res.get("concept_term"),
                                    "quote": sanitized_ehr[s:e],
                                    "judge_verdict": crit_judgment.status,
                                    "gate_c_rejected": gate_res.get("gate_c_rejected", True),
                                    "gate_c_rejection_reason": gate_res.get("gate_c_rejection_reason"),
                                    "status": "MET_PROVISIONAL",
                                    "needs_human_attestation": True,
                                }
                                provisional_equivalences.append(prov_entry)
                                board.post(
                                    agent="Agent 2: Clinical Evaluator",
                                    message_type=BoardMessageType.VERDICT,
                                    content=(
                                        f"Judge-verified provisional equivalence on {ccode}: "
                                        f"Judge verdict MET on verbatim quote '{sanitized_ehr[s:e]}'. "
                                        f"Gate C rejected ({gate_res.get('gate_c_rejection_reason')}); "
                                        f"concept '{gate_res.get('concept_term')}' queued for human attestation. "
                                        f"Case proceeds on provisional verdict."
                                    ),
                                    criterion_code=ccode,
                                    evidence=ev_span,
                                    metadata={
                                        "judge_verdict": crit_judgment.status,
                                        "verbatim_quote": sanitized_ehr[s:e],
                                        "gate_c_rejected": True,
                                        "gate_c_rejection_reason": gate_res.get("gate_c_rejection_reason"),
                                        "provisional_status": True,
                                        "needs_human_attestation": True,
                                    }
                                )
                                from app.core.concept_map import ConceptReviewQueue
                                ConceptReviewQueue.submit_unmapped_proposal(
                                    case_id=case_id,
                                    criterion_code=ccode,
                                    criterion_term=gate_res.get("concept_term") or ccode,
                                    proposed_span=sanitized_ehr[s:e],
                                    claimed_equivalence=crit_judgment.rationale or f"Judge-verified MET for {ccode}",
                                    ehr_snippet=sanitized_ehr[max(0, s - 50):min(len(sanitized_ehr), e + 50)]
                                )

                            # Task 3: Agent 3 Adversarial Counter-Reading Challenge via LLM
                            adv_challenge = judge.generate_adversarial_counter_reading_sync(
                                criterion=crit,
                                proposed_evidence=sanitized_ehr[s:e],
                                note_text=sanitized_ehr
                            )
                            total_agent_turns += 1

                            board.post(
                                agent="Agent 3: Adversarial Verifier",
                                message_type=BoardMessageType.CHALLENGE,
                                content=f"LLM Counter-Reading on {ccode}: {adv_challenge.get('rationale')}",
                                criterion_code=ccode,
                                metadata={
                                    **adv_challenge,
                                    "adversarial_counter_reading": True
                                }
                            )

                            # Task 1 (v75): Tighten the concession rule
                            # The judge concedes a MET verdict ONLY when the verifier cites a specific contradiction:
                            # (1) A verbatim span from the note that undercuts the MET verdict, OR
                            # (2) A named statutory sub-requirement of the criterion that the quoted evidence does not satisfy.
                            # If the verifier's challenge is general, the judge HOLDS its MET verdict.
                            has_obj = adv_challenge.get("has_objection", False)
                            obj_type = adv_challenge.get("objection_type", "NONE")
                            counter_quote = str(adv_challenge.get("counter_quote", "")).strip()
                            named_sub_req = str(adv_challenge.get("named_sub_requirement", "")).strip()
                            flagged_specific = bool(adv_challenge.get("specific_contradiction", False))

                            cq_grounded = False
                            cq_undercuts = False
                            cq_s, cq_e = -1, -1
                            if counter_quote and len(counter_quote) >= 5:
                                cq_s, cq_e = LLMProposalAgent.locate_claimed_span(sanitized_ehr, counter_quote, allow_repair=True)
                                if cq_s != -1 and cq_e != -1:
                                    cq_grounded = True
                                    # An undercutting span must be distinct from the proposed supporting evidence span [s:e]
                                    if not (cq_s >= s and cq_e <= e) and not (s >= cq_s and e <= cq_e):
                                        cq_undercuts = True

                            has_named_sub_req = bool(
                                flagged_specific
                                and _is_valid_clinical_sub_requirement(
                                    named_sub_req,
                                    ccode,
                                    crit_desc=crit.get("description", ""),
                                    crit_name=crit.get("name", ""),
                                )
                            )

                            has_specific_contradiction = bool(
                                has_obj and (
                                    (cq_grounded and cq_undercuts)
                                    or has_named_sub_req
                                    or (flagged_specific and cq_grounded and cq_undercuts)
                                )
                            )

                            is_fatal_challenge = bool(
                                has_specific_contradiction
                                and obj_type in ("NEGATION", "EXPERIENCER", "TEMPORAL", "HYPOTHETICAL", "ANATOMIC_MISMATCH")
                            )

                            total_agent_turns += 1
                            if is_fatal_challenge:
                                # Agent 2 gets exactly one defense attempt via LLM call
                                # Check operational budget before calling defense
                                defense_budget_exhausted = False
                                try:
                                    if judge.case_call_count >= AgenticGuardrails.MAX_LLM_CALLS_PER_CASE:
                                        raise BudgetExhaustionHalt("LLM_CALLS", AgenticGuardrails.MAX_LLM_CALLS_PER_CASE, judge.case_call_count)
                                    AgenticGuardrails.check_budgets(
                                        llm_calls=judge.case_call_count,
                                        elapsed_seconds=judge.case_elapsed_ms / 1000.0,
                                        agent_turns=total_agent_turns,
                                        criterion_debate_rounds=1
                                    )
                                except BudgetExhaustionHalt as bh:
                                    defense_budget_exhausted = True
                                    board.post(
                                        agent="Agent 4: Abstention Gate",
                                        message_type=BoardMessageType.HALT,
                                        content=f"HALT triggered before defense attempt: {bh}. Execution bounds reached.",
                                        criterion_code=ccode,
                                        metadata={"resource": bh.resource, "limit": bh.limit}
                                    )

                                if defense_budget_exhausted:
                                    debated_criteria_outcomes[ccode] = "UNRESOLVED_DISAGREEMENT"
                                    board.post(
                                        agent="Agent 2: Clinical Evaluator",
                                        message_type=BoardMessageType.CONCEDE,
                                        content=f"Conceding challenge on {ccode} due to operational budget exhaustion during {obj_type} defense.",
                                        criterion_code=ccode,
                                        metadata={
                                            "specific_contradiction_cited": True,
                                            "judge_action": "CONCEDE",
                                            "debated_criteria_outcome": "UNRESOLVED_DISAGREEMENT",
                                        }
                                    )
                                    toolbelt.record_mind_change(
                                        agent="Agent 2",
                                        criterion=ccode,
                                        from_status="MET",
                                        to_status="INSUFFICIENT_EVIDENCE",
                                        reason=f"Conceding challenge on {ccode} due to operational budget exhaustion during {obj_type} defense",
                                        evidence_span=sanitized_ehr[s:e]
                                    )
                                else:
                                    # Call generate_defense_sync
                                    defense_res = judge.generate_defense_sync(
                                        criterion=crit,
                                        objection=adv_challenge,
                                        proposed_evidence=sanitized_ehr[s:e],
                                        note_text=sanitized_ehr
                                    )
                                    total_agent_turns += 1

                                    def_quote = defense_res.defense_quote.strip()
                                    defense_grounded = False
                                    def_s, def_e = -1, -1

                                    if def_quote:
                                        # Must be a span different from the challenged evidence span
                                        def_s, def_e = LLMProposalAgent.locate_claimed_span(sanitized_ehr, def_quote, allow_repair=True)
                                        # Verify different span and verbatim grounding
                                        if def_s != -1 and def_e != -1 and not (def_s == s and def_e == e):
                                            defense_grounded = True

                                    if not defense_res.objection_valid:
                                        debated_criteria_outcomes[ccode] = "DEFENDED"
                                        toolbelt.tool_attribution[ccode] = "judge_criterion"
                                        invalid_reason = defense_res.objection_invalid_reason or defense_res.rationale
                                        obj_rationale = adv_challenge.get("rationale", "")
                                        crit_desc = crit.get("description", "")
                                        board.post(
                                            agent="Agent 2: Clinical Evaluator",
                                            message_type=BoardMessageType.DEFENSE,
                                            content=(
                                                f"Defense of {ccode}: Adversarial {obj_type} objection invalidated. "
                                                f"Objection rationale: '{obj_rationale}'. "
                                                f"Invalidation reason: {invalid_reason}"
                                            ),
                                            criterion_code=ccode,
                                            evidence=ev_span,
                                            metadata={
                                                "specific_contradiction_cited": True,
                                                "judge_action": "HOLD",
                                                "objection_type": obj_type,
                                                "objection_valid": False,
                                                "objection_invalid_reason": invalid_reason,
                                                "objection_rationale": obj_rationale,
                                                "criterion_text": crit_desc,
                                                "defense_quote": sanitized_ehr[s:e],
                                                "defense_rationale": invalid_reason,
                                                "gate_chain_passed": True,
                                                "verbatim_grounded": True,
                                                "debated_criteria_outcome": "DEFENDED",
                                            }
                                        )
                                        assessment.status = DeterminationStatus.MET
                                        assessment.verified_spans = [ev_span]
                                        assessment.raw_confidence = 1.0
                                        assessment.clinical_rationale = (
                                            f"Verified and defended against invalid {obj_type} objection: {invalid_reason}"
                                        )
                                        promoted = True
                                    elif defense_grounded:
                                        debated_criteria_outcomes[ccode] = "DEFENDED"
                                        toolbelt.tool_attribution[ccode] = "judge_criterion"
                                        def_ev_span = ClinicalEvidenceSpan(
                                            source_text=sanitized_ehr[def_s:def_e],
                                            start_char=def_s,
                                            end_char=def_e,
                                            confidence=1.0
                                        )
                                        board.post(
                                            agent="Agent 2: Clinical Evaluator",
                                            message_type=BoardMessageType.DEFENSE,
                                            content=(
                                                f"Defense of {ccode}: Grounded evidence '{sanitized_ehr[def_s:def_e]}' resolves {obj_type} objection. "
                                                f"Rationale: {defense_res.rationale}"
                                            ),
                                            criterion_code=ccode,
                                            evidence=def_ev_span,
                                            metadata={
                                                "specific_contradiction_cited": True,
                                                "judge_action": "DEFEND",
                                                "objection_type": obj_type,
                                                "defense_quote": sanitized_ehr[def_s:def_e],
                                                "defense_rationale": defense_res.rationale,
                                                "gate_chain_passed": True,
                                                "verbatim_grounded": True,
                                                "debated_criteria_outcome": "DEFENDED",
                                            }
                                        )
                                        assessment.status = DeterminationStatus.MET
                                        assessment.verified_spans = [ev_span, def_ev_span]
                                        assessment.raw_confidence = 1.0
                                        assessment.clinical_rationale = f"Semantic equivalence verified and defended against {obj_type} objection using '{sanitized_ehr[def_s:def_e]}'."
                                        promoted = True
                                    else:
                                        debated_criteria_outcomes[ccode] = "CONCEDED"
                                        board.post(
                                            agent="Agent 2: Clinical Evaluator",
                                            message_type=BoardMessageType.CONCEDE,
                                            content=f"Conceding challenge on {ccode}: Verifier cited specific contradiction; Agent 2 defense failed to provide a valid grounded quote resolving {obj_type} objection.",
                                            criterion_code=ccode,
                                            metadata={
                                                "specific_contradiction_cited": True,
                                                "judge_action": "CONCEDE",
                                                "objection_type": obj_type,
                                                "defense_quote": def_quote,
                                                "debated_criteria_outcome": "CONCEDED",
                                            }
                                        )
                                        toolbelt.record_mind_change(
                                            agent="Agent 2",
                                            criterion=ccode,
                                            from_status="MET",
                                            to_status="INSUFFICIENT_EVIDENCE",
                                            reason=f"Agent 2 defense failed to provide a valid grounded quote resolving {obj_type} objection",
                                            evidence_span=def_quote or sanitized_ehr[s:e]
                                        )
                                        assessment.status = DeterminationStatus.INSUFFICIENT_EVIDENCE
                                        assessment.verified_spans = []
                                        assessment.raw_confidence = 1.0
                                        assessment.clinical_rationale = (
                                            f"Conceded challenge on {ccode}: Verifier cited specific contradiction "
                                            f"({obj_type}); Agent 2 defense failed to provide resolving evidence."
                                        )
                            else:
                                # Non-fatal or general challenge (no specific contradicting span or named sub-requirement)
                                # Task 1 (v75): Judge HOLDS its MET verdict by default
                                debated_criteria_outcomes[ccode] = "DEFENDED"
                                toolbelt.tool_attribution[ccode] = "judge_criterion"
                                board.post(
                                    agent="Agent 2: Clinical Evaluator",
                                    message_type=BoardMessageType.DEFENSE,
                                    content=(
                                        f"Defense of {ccode}: Judge HOLDS MET verdict against {obj_type} challenge; verifier cited no specific contradiction "
                                        f"(grounded contradictory span or named sub-requirement). Verbatim grounding '{sanitized_ehr[s:e]}' at [{s}:{e}] reaffirmed."
                                    ),
                                    criterion_code=ccode,
                                    evidence=ev_span,
                                    metadata={
                                        "specific_contradiction_cited": False,
                                        "judge_action": "HOLD",
                                        "objection_type": obj_type,
                                        "defense_quote": sanitized_ehr[s:e],
                                        "gate_chain_passed": True,
                                        "verbatim_grounded": True,
                                        "debated_criteria_outcome": "DEFENDED",
                                    }
                                )
                                assessment.status = DeterminationStatus.MET
                                assessment.verified_spans = [ev_span]
                                assessment.raw_confidence = 1.0
                                if gate_res.get("is_provisional"):
                                    assessment.clinical_rationale = (
                                        f"Judge-verified provisional equivalence (queued for human attestation): "
                                        f"'{sanitized_ehr[s:e]}' ({gate_res.get('gate_c_rejection_reason', 'unmapped')})."
                                    )
                                else:
                                    assessment.clinical_rationale = f"Semantic equivalence verified via LLM judgment: '{sanitized_ehr[s:e]}'."
                                promoted = True

                if is_excl:
                    if assessment.status == DeterminationStatus.MET:
                        short_circuit_denial = True
                        denial_reason = f"Statutory exclusion {ccode} triggered following LLM judge verification: '{assessment.clinical_rationale}'"
                        criteria_assessments.append(assessment)
                        break
                    else:
                        assessment.status = DeterminationStatus.NOT_MET
                        toolbelt.tool_attribution[ccode] = "judge_criterion"
                        criteria_assessments.append(assessment)
                        continue

                # Task 1 & Task 2 (v70 & v72): Agent 3 Advocacy, Guard Cost Tracking & Judge Span-Verification
                # If criterion-level judgment was NOT MET or INSUFFICIENT_EVIDENCE, offer to advocate before deferral
                if not is_excl and not promoted and not budget_halt and ccode in needs_judge_codes:
                    if debated_criteria_outcomes.get(ccode) == "CONCEDED":
                        board.post(
                            agent="Agent 3: Adversarial Verifier",
                            message_type=BoardMessageType.CHALLENGE,
                            content=f"Advocacy on {ccode} blocked by guard (concession arm): Concession is final; advocacy prohibited after concession.",
                            criterion_code=ccode,
                            metadata={"guard_blocked": True, "guard_arm": "concession", "advocacy_rejected": True}
                        )
                    elif crit_judgment.status == "MET" and (
                        not crit_judgment.quoted_evidence
                        or LLMProposalAgent.locate_claimed_span(sanitized_ehr, crit_judgment.quoted_evidence, allow_repair=True)[0] == -1
                    ):
                        board.post(
                            agent="Agent 3: Adversarial Verifier",
                            message_type=BoardMessageType.CHALLENGE,
                            content=(
                                f"Advocacy on {ccode} blocked by guard (status-MET arm): "
                                f"Initial judgment quote '{crit_judgment.quoted_evidence}' is ungrounded in note (Gate A failure); "
                                "ungrounded quote cannot be advocated."
                            ),
                            criterion_code=ccode,
                            metadata={"guard_blocked": True, "guard_arm": "status-MET", "advocacy_rejected": True, "genuinely_ungrounded": True}
                        )
                    else:
                        advocacy_attempted = False
                        # Only attempt advocacy if budget remains
                        if judge.case_call_count < AgenticGuardrails.MAX_LLM_CALLS_PER_CASE:
                            advocacy_budget_exhausted = False
                            try:
                                AgenticGuardrails.check_budgets(
                                    llm_calls=judge.case_call_count,
                                    elapsed_seconds=judge.case_elapsed_ms / 1000.0,
                                    agent_turns=total_agent_turns,
                                    criterion_debate_rounds=0
                                )
                            except BudgetExhaustionHalt as bh:
                                advocacy_budget_exhausted = True
                                board.post(
                                    agent="Agent 4: Abstention Gate",
                                    message_type=BoardMessageType.HALT,
                                    content=f"HALT triggered before advocacy attempt: {bh}. Execution bounds reached.",
                                    criterion_code=ccode,
                                    metadata={"resource": bh.resource, "limit": bh.limit}
                                )

                            if not advocacy_budget_exhausted:
                                advocacy_attempted = True
                                total_agent_turns += 1
                                adv_res = judge.generate_advocacy_sync(
                                    criterion=crit,
                                    note_text=sanitized_ehr,
                                    deterministic_assessment=assessment
                                )
                                adv_quote = adv_res.advocacy_quote.strip()

                                toolbelt._log_execution(
                                    agent="Agent 3",
                                    tool="advocate_for",
                                    criterion_code=ccode,
                                    clinical_rationale="Advocate for criterion satisfaction when otherwise failing",
                                    inputs={"criterion_code": ccode},
                                    result={"advocacy_quote": adv_quote},
                                    what_changed=f"Advocacy generated quote: {bool(adv_quote)}",
                                    duration_ms=adv_res.elapsed_ms
                                )

                                board.post(
                                    agent="Agent 3: Adversarial Verifier",
                                    message_type=BoardMessageType.ADVOCACY,
                                    content=(
                                        f"Agent 3 advocacy for {ccode}: "
                                        f"{adv_res.rationale} (Quoted evidence: '{adv_quote}')."
                                    ),
                                    criterion_code=ccode,
                                    evidence={"advocacy_quote": adv_quote},
                                    metadata={
                                        "status_code": adv_res.status_code,
                                        "elapsed_ms": adv_res.elapsed_ms,
                                        "advocacy_quote": adv_quote,
                                        "advocacy_rationale": adv_res.rationale
                                    }
                                )

                                if adv_quote:
                                    # Gate A: Verbatim grounding check
                                    adv_s, adv_e = LLMProposalAgent.locate_claimed_span(sanitized_ehr, adv_quote, allow_repair=True)
                                    if adv_s == -1 or adv_e == -1:
                                        board.post(
                                            agent="Agent 3: Adversarial Verifier",
                                            message_type=BoardMessageType.CHALLENGE,
                                            content=f"Gate A Failure on advocacy for {ccode}: Quoted evidence '{adv_quote}' could not be located in narrative.",
                                            criterion_code=ccode,
                                            metadata={"gate": "Gate A", "failing_gate": "Gate A", "advocacy_rejected": True}
                                        )
                                    else:
                                        adv_span = ClinicalEvidenceSpan(
                                            source_text=sanitized_ehr[adv_s:adv_e],
                                            start_char=adv_s,
                                            end_char=adv_e,
                                            confidence=1.0
                                        )
                                        adv_gate_res = AgenticGuardrails.evaluate_gate_chain(
                                            candidate_span=adv_span,
                                            criterion=crit,
                                            ehr_narrative=sanitized_ehr,
                                            concept_map=None,
                                            verifier_agent=self.verifier_agent,
                                            policy_domain=getattr(policy_obj, "category", None),
                                            policy_id=policy_id,
                                            judge_verified_met=True,
                                            conceded=(debated_criteria_outcomes.get(ccode) == "CONCEDED"),
                                        )

                                        if adv_gate_res["passed"]:
                                            # Task 3 (v78): Eliminate redundant judge verifications
                                            # Do not re-verify if criterion is already settled/MET via defense
                                            is_settled_met = (
                                                assessment.status == DeterminationStatus.MET
                                                or promoted
                                                or debated_criteria_outcomes.get(ccode) == "DEFENDED"
                                            )
                                            if not is_settled_met:
                                                # Task 2(a): Judge in the loop — Advocate-span verification (with case-level span caching)
                                                judge_span_res = judge.judge_equivalence_sync(
                                                    criterion=crit,
                                                    candidate_span_text=sanitized_ehr[adv_s:adv_e]
                                                )
                                                board.post(
                                                    agent="Agent 2: Clinical Evaluator",
                                                    message_type=BoardMessageType.VERDICT,
                                                    content=(
                                                        f"LLM Judge verified advocate span '{sanitized_ehr[adv_s:adv_e]}' for {ccode}: "
                                                        f"verdict={judge_span_res.verdict.value} (Rationale: {judge_span_res.rationale})."
                                                    ),
                                                    criterion_code=ccode,
                                                    evidence={"source_text": sanitized_ehr[adv_s:adv_e], "start_char": adv_s, "end_char": adv_e},
                                                    metadata={
                                                        "advocate_span_verification": True,
                                                        "verdict": judge_span_res.verdict.value,
                                                        "rationale": judge_span_res.rationale,
                                                        "latency_ms": judge_span_res.elapsed_ms,
                                                        "status_code": judge_span_res.status_code
                                                    }
                                                )

                                                if judge_span_res.verdict == EquivalenceVerdict.EQUIVALENT:
                                                    assessment.status = DeterminationStatus.MET
                                                    assessment.verified_spans = [adv_span]
                                                    assessment.raw_confidence = 1.0
                                                    is_prov = adv_gate_res.get("is_provisional", False)
                                                    if is_prov:
                                                        assessment.clinical_rationale = (
                                                            f"Criterion satisfied via Agent 3 advocacy grounded quote with judge-verified provisional equivalence (queued for human attestation): "
                                                            f"'{sanitized_ehr[adv_s:adv_e]}' ({adv_gate_res.get('gate_c_rejection_reason', 'unmapped')})."
                                                        )
                                                        prov_entry = {
                                                            "criterion_code": ccode,
                                                            "concept_term": adv_gate_res.get("concept_term"),
                                                            "quote": sanitized_ehr[adv_s:adv_e],
                                                            "judge_verdict": "EQUIVALENT",
                                                            "gate_c_rejected": True,
                                                            "gate_c_rejection_reason": adv_gate_res.get("gate_c_rejection_reason"),
                                                            "status": "MET_PROVISIONAL",
                                                            "needs_human_attestation": True,
                                                        }
                                                        provisional_equivalences.append(prov_entry)
                                                        from app.core.concept_map import (
                                                            ConceptReviewQueue,
                                                        )
                                                        ConceptReviewQueue.submit_unmapped_proposal(
                                                            case_id=case_id,
                                                            criterion_code=ccode,
                                                            criterion_term=adv_gate_res.get("concept_term") or ccode,
                                                            proposed_span=sanitized_ehr[adv_s:adv_e],
                                                            claimed_equivalence=f"Advocate-span judge-verified equivalence for {ccode}",
                                                            ehr_snippet=sanitized_ehr[max(0, adv_s - 50):min(len(sanitized_ehr), adv_e + 50)]
                                                        )
                                                    else:
                                                        assessment.clinical_rationale = (
                                                            f"Criterion satisfied via Agent 3 advocacy grounded quote: "
                                                            f"'{sanitized_ehr[adv_s:adv_e]}' ({adv_gate_res['reason']}) verified by LLM Judge."
                                                        )
                                                    toolbelt.tool_attribution[ccode] = "advocate_for"
                                                    toolbelt.record_mind_change(
                                                        agent="Agent 3",
                                                        criterion=ccode,
                                                        from_status="NOT_MET",
                                                        to_status="MET",
                                                        reason=(
                                                            f"Advocacy grounded quote with judge-verified provisional equivalence: '{sanitized_ehr[adv_s:adv_e]}'"
                                                            if is_prov else
                                                            f"Advocacy grounded quote passed Gate A, Gate B, Gate C and verified by Judge: '{sanitized_ehr[adv_s:adv_e]}'"
                                                        ),
                                                        evidence_span=sanitized_ehr[adv_s:adv_e]
                                                    )
                                                    board.post(
                                                        agent="Agent 2: Clinical Evaluator",
                                                        message_type=BoardMessageType.DEFENSE,
                                                        content=(
                                                            f"Defense of {ccode}: Grounded advocacy quote '{sanitized_ehr[adv_s:adv_e]}' "
                                                            f"passed Gate A, Gate B, Gate C (provisional) and verified by Judge. Promoting {ccode} to MET (provisional)."
                                                            if is_prov else
                                                            f"Defense of {ccode}: Grounded advocacy quote '{sanitized_ehr[adv_s:adv_e]}' "
                                                            f"passed Gate A, Gate B, Gate C and verified by Judge. Promoting {ccode} to MET."
                                                        ),
                                                        criterion_code=ccode,
                                                        evidence=adv_span,
                                                        metadata={
                                                            "advocacy_promoted": True,
                                                            "gate_chain_passed": True,
                                                            "verbatim_grounded": True,
                                                            "judge_verified": True,
                                                            "quote": sanitized_ehr[adv_s:adv_e],
                                                            "is_provisional": is_prov,
                                                            "needs_human_attestation": is_prov,
                                                        }
                                                    )
                                                    promoted = True
                                                else:
                                                    board.post(
                                                        agent="Agent 2: Clinical Evaluator",
                                                        message_type=BoardMessageType.CHALLENGE,
                                                        content=f"Advocacy on {ccode} rejected by Judge semantic verification: {judge_span_res.rationale}.",
                                                        criterion_code=ccode,
                                                        evidence=adv_span,
                                                        metadata={"failing_gate": "JudgeEquivalence", "advocacy_rejected": True}
                                                    )
                                        else:
                                            failing_gate = adv_gate_res["failing_gate"]
                                            reason = adv_gate_res["reason"]
                                            board.post(
                                                agent="Agent 3: Adversarial Verifier",
                                                message_type=BoardMessageType.CHALLENGE,
                                                content=f"Advocacy on {ccode} rejected by {failing_gate} ({reason}).",
                                                criterion_code=ccode,
                                                evidence=adv_span,
                                                metadata={"failing_gate": failing_gate, "advocacy_rejected": True}
                                            )
                                else:
                                    board.post(
                                        agent="Agent 3: Adversarial Verifier",
                                        message_type=BoardMessageType.CHALLENGE,
                                        content=f"Advocacy on {ccode} produced no supporting evidence: '{adv_res.rationale}'.",
                                        criterion_code=ccode,
                                        metadata={"advocacy_rejected": True, "empty_quote": True}
                                    )

                # Task 2 (v53): Capped Fallback
                # Only run fallback for legitimate role: judge errors or timeouts (status_code != COMPLETED).
                # Skip fallback entirely on clean NOT_MET or INSUFFICIENT_EVIDENCE with completed status.
                # When run, capped at at most 1 fallback span call per criterion.
                should_run_fallback = (
                    not promoted
                    and not budget_halt
                    and getattr(crit_judgment, "status_code", "COMPLETED") != "COMPLETED"
                )

                if should_run_fallback:
                    cand_spans = candidate_spans_cache.get(ccode, [])
                    if cand_spans and judge.case_call_count < AgenticGuardrails.MAX_LLM_CALLS_PER_CASE:
                        cand = cand_spans[0]  # At most 1 fallback span call
                        total_agent_turns += 1
                        judge_res = judge.judge_equivalence_sync(
                            criterion=crit,
                            candidate_span_text=cand.source_text
                        )
                        toolbelt._log_execution(
                            agent="Agent 2",
                            tool="search_spans",
                            criterion_code=ccode,
                            clinical_rationale="Candidate span fallback verification",
                            inputs={"criterion_code": ccode, "candidate_span": cand.source_text},
                            result={"verdict": judge_res.verdict.value},
                            what_changed=f"Fallback span evaluated: verdict={judge_res.verdict.value}",
                            duration_ms=judge_res.elapsed_ms
                        )
                        board.post(
                            agent="Agent 2: Clinical Evaluator",
                            message_type=BoardMessageType.VERDICT,
                            content=f"LLM Judge evaluated candidate span '{cand.source_text}': verdict={judge_res.verdict.value} (Rationale: {judge_res.rationale}).",
                            criterion_code=ccode,
                            evidence={"source_text": cand.source_text, "start_char": cand.start_char, "end_char": cand.end_char},
                            metadata={"verdict": judge_res.verdict.value, "latency_ms": judge_res.elapsed_ms}
                        )

                        if judge_res.verdict == EquivalenceVerdict.EQUIVALENT:
                            ev_span = cand.to_evidence_span(confidence=1.0)
                            gate_res = AgenticGuardrails.evaluate_gate_chain(
                                candidate_span=ev_span,
                                criterion=crit,
                                ehr_narrative=sanitized_ehr,
                                concept_map=None,
                                verifier_agent=self.verifier_agent,
                                policy_domain=getattr(policy_obj, "category", None),
                                policy_id=policy_id,
                            )

                            if gate_res["passed"]:
                                assessment.status = DeterminationStatus.MET
                                assessment.verified_spans = [ev_span]
                                assessment.raw_confidence = 1.0
                                assessment.clinical_rationale = f"Semantic equivalence verified: '{cand.source_text}' ({gate_res['reason']})."
                                toolbelt.tool_attribution[ccode] = "search_spans"
                                toolbelt.record_mind_change(
                                    agent="Agent 2",
                                    criterion=ccode,
                                    from_status="INSUFFICIENT_EVIDENCE",
                                    to_status="MET",
                                    reason=f"Candidate span passed Gate B, Gate C, and Agent 3 verification: '{cand.source_text}'",
                                    evidence_span=cand.source_text
                                )
                                board.post(
                                    agent="Agent 2: Clinical Evaluator",
                                    message_type=BoardMessageType.DEFENSE,
                                    content=f"Candidate span passed Gate B, Gate C, and Agent 3 verification. Promoting {ccode} to MET with verified grounding [{cand.start_char}:{cand.end_char}].",
                                    criterion_code=ccode,
                                    evidence=ev_span,
                                    metadata={"gate_chain_passed": True, "verbatim_grounded": True}
                                )
                                promoted = True
                            else:
                                failing_gate = gate_res["failing_gate"]
                                reason = gate_res["reason"]
                                board.post(
                                    agent="Agent 3: Adversarial Verifier",
                                    message_type=BoardMessageType.CHALLENGE,
                                    content=f"Challenge on {ccode} candidate span '{cand.source_text}': Rejected by {failing_gate} ({reason}).",
                                    criterion_code=ccode,
                                    evidence=ev_span,
                                    metadata={"failing_gate": failing_gate}
                                )
                                board.post(
                                    agent="Agent 2: Clinical Evaluator",
                                    message_type=BoardMessageType.CONCEDE,
                                    content=f"Conceding challenge on {ccode} candidate span '{cand.source_text}': gate failure acknowledged; withdrawing candidate.",
                                    criterion_code=ccode
                                )
                                toolbelt.record_mind_change(
                                    agent="Agent 2",
                                    criterion=ccode,
                                    from_status="MET",
                                    to_status="INSUFFICIENT_EVIDENCE",
                                    reason=f"Candidate span gate failure: {reason}",
                                    evidence_span=cand.source_text
                                )

                # Agent 4 deferral ownership for unsatisfied criteria (Task 4)
                if not promoted and assessment.status != DeterminationStatus.MET and not short_circuit_denial:
                    toolbelt.defer(
                        agent="Agent 4",
                        criterion_code=ccode,
                        reason=f"Genuine clinical ambiguity or missing documentation: {assessment.clinical_rationale}"
                    )
                    toolbelt.tool_attribution[ccode] = "defer"

                criteria_assessments.append(assessment)
                if budget_halt:
                    break

            # Task 2: Agent 3 Independent Adversarial Audit & Multi-Round Debate on final assessments
            if not short_circuit_denial and not budget_halt:
                for ca in criteria_assessments:
                    crit_dict = next((c for c in criteria_defs if c.get("criterion_code") == ca.criterion_code), {})
                    audit = self.verifier_agent.audit_assessment(ca, crit_dict, sanitized_ehr)
                    if ca.criterion_code in needs_judge_codes and ca.is_exclusion and ca.status == DeterminationStatus.NOT_MET:
                        audit.unverified_omission_flag = False
                    verification_audits.append(audit)

                    if ca.status == DeterminationStatus.MET and not ca.is_exclusion:
                        if audit.hallucination_flag or not audit.grounding_status or getattr(audit, "contradiction_detected", False):
                            # Round 1 Challenge
                            board.post(
                                agent="Agent 3: Adversarial Verifier",
                                message_type=BoardMessageType.CHALLENGE,
                                content=f"Challenge on {ca.criterion_code}: {audit.audit_notes}",
                                criterion_code=ca.criterion_code
                            )
                            # Agent 2 Defense or Concede
                            can_defend = len(ca.verified_spans) > 0 and AgenticGuardrails.verify_verbatim_grounding(sanitized_ehr, ca)
                            if can_defend:
                                board.post(
                                    agent="Agent 2: Clinical Evaluator",
                                    message_type=BoardMessageType.DEFENSE,
                                    content=f"Defense of {ca.criterion_code}: Verbatim character grounding verified at [{ca.verified_spans[0].start_char}:{ca.verified_spans[0].end_char}].",
                                    criterion_code=ca.criterion_code
                                )
                                # Round 2 Challenge
                                if audit.hallucination_flag or not audit.grounding_status:
                                    board.post(
                                        agent="Agent 3: Adversarial Verifier",
                                        message_type=BoardMessageType.CHALLENGE,
                                        content=f"Reiterating challenge on {ca.criterion_code}: Verification flaw persists after round 1 defense.",
                                        criterion_code=ca.criterion_code
                                    )
                                    board.post(
                                        agent="Agent 2: Clinical Evaluator",
                                        message_type=BoardMessageType.CONCEDE,
                                        content=f"Conceding {ca.criterion_code} after 2 rounds of debate; reverting to INSUFFICIENT_EVIDENCE.",
                                        criterion_code=ca.criterion_code
                                    )
                                    toolbelt.record_mind_change(
                                        agent="Agent 2",
                                        criterion=ca.criterion_code,
                                        from_status="MET",
                                        to_status="INSUFFICIENT_EVIDENCE",
                                        reason="Conceding criterion after 2 rounds of debate; verification flaw persists",
                                        evidence_span=(ca.verified_spans[0].source_text if ca.verified_spans else None)
                                    )
                                    toolbelt.defer(
                                        agent="Agent 4",
                                        criterion_code=ca.criterion_code,
                                        reason=f"Deferred following 2 rounds of debate: {audit.audit_notes}"
                                    )
                                    toolbelt.tool_attribution[ca.criterion_code] = "defer"
                                    ca.status = DeterminationStatus.INSUFFICIENT_EVIDENCE
                                    ca.raw_confidence = 1.0
                            else:
                                board.post(
                                    agent="Agent 2: Clinical Evaluator",
                                    message_type=BoardMessageType.CONCEDE,
                                    content=f"Conceding challenge on {ca.criterion_code}: Grounding deficit acknowledged.",
                                    criterion_code=ca.criterion_code
                                )
                                toolbelt.record_mind_change(
                                    agent="Agent 2",
                                    criterion=ca.criterion_code,
                                    from_status="MET",
                                    to_status="INSUFFICIENT_EVIDENCE",
                                    reason="Conceding challenge on criterion: Grounding deficit acknowledged",
                                    evidence_span=None
                                )
                                toolbelt.defer(
                                    agent="Agent 4",
                                    criterion_code=ca.criterion_code,
                                    reason=f"Deferred following grounding deficit: {audit.audit_notes}"
                                )
                                toolbelt.tool_attribution[ca.criterion_code] = "defer"
                                ca.status = DeterminationStatus.INSUFFICIENT_EVIDENCE
                                ca.raw_confidence = 1.0

            # Task 2: Agent 4 Calibrated Abstention Gate & Decisions
            if not fast_path_activated:
                if short_circuit_denial:
                    decision = AdjudicationDecision.DENIED
                    abstention_status = False
                    raw_aggregate_conf = 0.95
                    calibrated_aggregate_conf = 0.95
                    abstention_reason = denial_reason
                    clinician_action_notes = "Statutory exclusion triggered; autonomous denial based on documented contraindication."
                    board.post(
                        agent="Agent 4: Abstention Gate",
                        message_type=BoardMessageType.DECISION,
                        content=f"Final Determination: DENIED. Statutory exclusion condition verified present in clinical record.",
                        metadata={"decision": "DENIED", "statutory_exclusion": True}
                    )
                elif budget_halt:
                    decision = AdjudicationDecision.DEFERRED_TO_HUMAN
                    abstention_status = True
                    raw_aggregate_conf = 0.50
                    calibrated_aggregate_conf = 0.50
                    abstention_reason = "Operational budget exhausted: Execution bounds reached; case deferred to human review."
                    clinician_action_notes = "Case halted due to operational budget exhaustion. Review remaining criteria."
                    board.post(
                        agent="Agent 4: Abstention Gate",
                        message_type=BoardMessageType.HALT,
                        content=f"HALT: Case deferred to human clinician. Trigger reason: {abstention_reason}",
                        metadata={"halt_type": "OPERATIONAL_BUDGET", "tau": gate_tau, "abstention_reason": abstention_reason, "sufficiency_score": calibrated_aggregate_conf}
                    )
                else:
                    gate = CalibratedAbstentionGate(tau=gate_tau)
                    (
                        decision,
                        abstention_status,
                        raw_aggregate_conf,
                        calibrated_aggregate_conf,
                        abstention_reason,
                        clinician_action_notes
                    ) = gate.evaluate(criteria_assessments, verification_audits)
                    technical_flags_list = list(gate.last_technical_flags)

                    if abstention_status:
                        board.post(
                            agent="Agent 4: Abstention Gate",
                            message_type=BoardMessageType.HALT,
                            content=f"HALT: Case deferred to human clinician. Trigger reason: {abstention_reason}",
                            metadata={"halt_type": "ABSTENTION_GATE", "tau": gate_tau, "abstention_reason": abstention_reason, "sufficiency_score": calibrated_aggregate_conf}
                        )
                    else:
                        board.post(
                            agent="Agent 4: Abstention Gate",
                            message_type=BoardMessageType.DECISION,
                            content=f"Final Determination: {decision.value}. All statutory coverage requirements satisfied with aggregate calibrated sufficiency {calibrated_aggregate_conf:.3f} >= tau ({gate_tau:.2f}).",
                            metadata={"decision": decision.value, "sufficiency_score": calibrated_aggregate_conf}
                        )
        else:
            # 3. Agent 2: Criteria Evaluation (Agentic Tool Selection)
            criteria_assessments = []
            agent2_tool_decisions = []
            for crit in criteria_defs:
                assessment = self.evaluator_agent.evaluate_criterion_agentic(
                    criterion_dict=crit,
                    ehr_narrative=sanitized_ehr,
                    llm_proposer=self.llm_proposer,
                    policy_id=policy_id
                )
                criteria_assessments.append(assessment)
                if assessment.tool_selection:
                    agent2_tool_decisions.append({
                        "criterion_code": assessment.criterion_code,
                        **assessment.tool_selection
                    })

            # 4. Agent 3: Adversarial Verification (Multi-Round Debate Loop)
            verification_audits, agent3_debate_rounds = self.verifier_agent.debate_and_verify(
                assessments=criteria_assessments,
                criteria_defs=criteria_defs,
                ehr_narrative=sanitized_ehr,
                evaluator_agent=self.evaluator_agent,
                llm_proposer=self.llm_proposer,
                max_rounds=3
            )

            # 5. Agent 4: Calibrated Abstention Gate
            gate = CalibratedAbstentionGate(tau=gate_tau)
            (
                decision,
                abstention_status,
                raw_aggregate_conf,
                calibrated_aggregate_conf,
                abstention_reason,
                clinician_action_notes
            ) = gate.evaluate(criteria_assessments, verification_audits)

        # 5b. Clinical Timeline & Longitudinal Waiting Period Engine
        timeline_res = TimelineAnalyzerService.evaluate_timeline(
            policy_id=policy_id,
            ehr_narrative=sanitized_ehr
        )
        if not timeline_res.all_waiting_periods_satisfied:
            violation_details = [m.advisory for m in timeline_res.milestones if m.status == "WAITING_PERIOD_UNMET"]
            joined_violations = " | ".join(violation_details)
            if clinician_action_notes:
                clinician_action_notes += f" [STATUTORY TIMELINE DEFICIT]: {joined_violations}"
            else:
                clinician_action_notes = f"[STATUTORY TIMELINE DEFICIT]: {joined_violations}"

            # If clinical criteria passed but statutory waiting period failed (e.g., < 40 days post-MI)
            if decision == AdjudicationDecision.APPROVED:
                decision = AdjudicationDecision.DENIED
                abstention_reason = f"Statutory waiting period unmet: {violation_details[0]}"

        # 5c. CMS Billing & CPT / ICD-10 Dual-Coding Verification
        billing_res = BillingValidatorService.validate_billing(
            policy_id=policy_id,
            ehr_narrative=sanitized_ehr,
            requested_cpt_codes=cpt_codes,
            requested_icd10_codes=icd10_codes
        )
        carc_codes = billing_res.carc_codes
        rarc_codes = billing_res.rarc_codes

        # 5d. Multi-Agent Critic Cross-Examination & Falsification (Task 2)
        critic_findings = self.critic_agent.critique(
            provisional_decision=decision,
            criteria_assessments=criteria_assessments,
            ehr_text=sanitized_ehr,
            policy_id=policy_id
        )
        agent_disagreements: List[Dict[str, Any]] = []
        if critic_findings.get("disagreement_recorded") or critic_findings.get("falsification_detected"):
            action = critic_findings.get("critic_action")
            if decision == AdjudicationDecision.APPROVED:
                if action == "VETO_TO_DENIED":
                    decision = AdjudicationDecision.DENIED
                    abstention_status = False
                    abstention_reason = " | ".join(critic_findings["objections"])
                    agent_disagreements.append({
                        "agent": "CriticAgent",
                        "provisional_proposal": "APPROVED",
                        "critic_verdict": "VETO_TO_DENIED",
                        "disagreement_rationale": "Critic detected disqualifying exclusion counter-evidence.",
                        "objections": critic_findings["objections"]
                    })
                else:
                    decision = AdjudicationDecision.DEFERRED_TO_HUMAN
                    abstention_status = True
                    critic_objs = " | ".join(critic_findings["objections"])
                    abstention_reason = f"{abstention_reason} | {critic_objs}" if abstention_reason else critic_objs
                    agent_disagreements.append({
                        "agent": "CriticAgent",
                        "provisional_proposal": "APPROVED",
                        "critic_verdict": "VETO_TO_DEFERRED",
                        "disagreement_rationale": "Critic detected contradiction or semantic support failure.",
                        "objections": critic_findings["objections"]
                    })
            elif decision == AdjudicationDecision.DENIED:
                if action == "CHALLENGE_TO_DEFERRED":
                    # Deterministic veto engine resolves challenged denial to DEFERRED_TO_HUMAN
                    decision = AdjudicationDecision.DEFERRED_TO_HUMAN
                    abstention_status = True
                    critic_objs = " | ".join(critic_findings["objections"])
                    abstention_reason = f"Challenged Denial: {critic_objs}"
                    agent_disagreements.append({
                        "agent": "CriticAgent",
                        "provisional_proposal": "DENIED",
                        "critic_verdict": "CHALLENGE_TO_DEFERRED",
                        "disagreement_rationale": "Critic identified authoritative affirmative evidence challenging false denial.",
                        "objections": critic_findings["objections"]
                    })
            elif decision == AdjudicationDecision.DEFERRED_TO_HUMAN:
                if action == "CHALLENGE_WRONG_DEFERRAL":
                    agent_disagreements.append({
                        "agent": "CriticAgent",
                        "provisional_proposal": "DEFERRED_TO_HUMAN",
                        "critic_verdict": "CHALLENGE_WRONG_DEFERRAL",
                        "disagreement_rationale": "Critic identified complete unambiguous evidence challenging unnecessary deferral.",
                        "objections": critic_findings["objections"]
                    })

        # 5e. Deterministic Veto Safety Invariant:
        # Agents propose; the deterministic engine disposes. No agent may approve on its own.
        combo_final = evaluate_criteria_combination(criteria_assessments)
        has_unmet_inclusion = not combo_final.all_mandatory_satisfied
        has_met_exclusion = any(a.is_exclusion and a.status == DeterminationStatus.MET for a in criteria_assessments)
        if decision == AdjudicationDecision.APPROVED and (has_unmet_inclusion or has_met_exclusion):
            decision = AdjudicationDecision.DENIED
            abstention_reason = "Deterministic Veto: Disallowed autonomous approval with unmet inclusion or verified exclusion."
            agent_disagreements.append({
                "agent": "DeterministicRuleVeto",
                "provisional_proposal": "APPROVED",
                "critic_verdict": "DETERMINISTIC_VETO_TO_DENIED",
                "disagreement_rationale": "Deterministic engine exercised statutory veto over proposed approval."
            })

        # 5f. Missing Evidence Agent (Task 4)
        action_required_questions: List[str] = []
        if decision == AdjudicationDecision.DEFERRED_TO_HUMAN:
            action_required_questions = self.missing_evidence_agent.formulate_questions(
                criteria_assessments=criteria_assessments,
                policy_title=policy_title
            )

        # 5g. Sufficiency Reporting (Task 2)
        criteria_total_count = len(criteria_assessments)
        criteria_met_count = sum(1 for c in criteria_assessments if c.status == DeterminationStatus.MET and not c.is_exclusion)
        missing_criteria = [c.criterion_code for c in criteria_assessments if c.status == DeterminationStatus.NOT_MET and not c.is_exclusion]
        insufficient_criteria = [c.criterion_code for c in criteria_assessments if c.status == DeterminationStatus.INSUFFICIENT_EVIDENCE and not c.is_exclusion]
        deferral_reason = abstention_reason if decision == AdjudicationDecision.DEFERRED_TO_HUMAN else None

        # Task 2 (v70 & v73): Pre-deferral case-level review by clinical judge
        # Narrowing rule (v73 Task 2): Run ONLY when the case has at least one mandatory (non-exclusion) criterion
        # with final status MET. Skip when criteria_met_count == 0 (straightforward deferral with no approval evidence to weigh against).
        pre_deferral_review_record = None
        pre_deferral_review_skipped_by_narrowing = False
        if execution_mode == "agentic" and not fast_path_activated and (decision == AdjudicationDecision.DEFERRED_TO_HUMAN or abstention_status):
            has_mandatory_met = bool(criteria_met_count > 0)
            if has_mandatory_met:
                unproven_criteria = [
                    {
                        "criterion_code": ca.criterion_code,
                        "name": getattr(ca, "name", ca.criterion_code),
                        "description": ca.clinical_rationale or ""
                    }
                    for ca in criteria_assessments
                    if not getattr(ca, "is_exclusion", False) and ca.status != DeterminationStatus.MET
                ]
                advocate_summary = "Advocate attempted span search for unproven criteria."
                pre_deferral_review_record = judge.review_case_deferral_sync(
                    policy_id=policy_id,
                    policy_title=policy_title,
                    unproven_criteria=unproven_criteria,
                    advocate_summary=advocate_summary,
                    note_text=sanitized_ehr
                )
                if 'board' in locals() and board:
                    board.post(
                        agent="Agent 2: Clinical Evaluator",
                        message_type=BoardMessageType.VERDICT,
                        content=(
                            f"Pre-deferral Case Review by Clinical Judge: "
                            f"confirmed_deferrable={pre_deferral_review_record.confirmed_deferrable}. "
                            f"Rationale: {pre_deferral_review_record.rationale}"
                        ),
                        metadata={
                            "pre_deferral_review": True,
                            "confirmed_deferrable": pre_deferral_review_record.confirmed_deferrable,
                            "rationale": pre_deferral_review_record.rationale,
                            "elapsed_ms": pre_deferral_review_record.elapsed_ms,
                            "status_code": pre_deferral_review_record.status_code,
                        }
                    )
            else:
                pre_deferral_review_skipped_by_narrowing = True
                if 'board' in locals() and board:
                    board.post(
                        agent="Agent 2: Clinical Evaluator",
                        message_type=BoardMessageType.INFORM,
                        content=(
                            "Pre-deferral Case Review skipped by narrowing rule (v73 Task 2): "
                            "No mandatory (non-exclusion) criterion reached final status MET (criteria_met_count=0); "
                            "straightforward deferral with no approval evidence requiring case-level confirmation."
                        ),
                        metadata={
                            "pre_deferral_review": True,
                            "pre_deferral_review_skipped": True,
                            "narrowing_rule_applied": True,
                            "skip_reason": "no_mandatory_met_criterion",
                            "reason": "No mandatory criteria met; pre-deferral review narrowed to cases with >= 1 criterion MET",
                            "criteria_met_count": 0,
                        }
                    )

        # 5h. Agent 4 Exploratory Calibration Sweep & Agentic Audit Trail (Task 1 & Task 2)
        candidate_tau_analysis = self.abstention_gate.run_exploratory_tau_sweep()
        agentic_audit_trail = {
            "agent_1_retrieval": {
                "selected_policy_id": policy_id,
                "policy_title": policy_title,
                "auto_discovered": is_auto_policy,
                "tool_used": "HybridPolicyRetriever (BM25 + Dense RRF)",
                "top_candidates": (retrieval_insights.get("candidates", []) if retrieval_insights else [])[:5],
                "pre_rerank_top1_policy_id": retrieval_insights.get("pre_rerank_top1_policy_id") if retrieval_insights else None,
                "pre_rerank_top2_policy_id": retrieval_insights.get("pre_rerank_top2_policy_id") if retrieval_insights else None,
                "pre_rerank_margin": retrieval_insights.get("pre_rerank_margin") if retrieval_insights else None,
                "pre_margin": retrieval_insights.get("pre_margin") if retrieval_insights else None,
                "post_rerank_top1_policy_id": retrieval_insights.get("post_rerank_top1_policy_id") if retrieval_insights else None,
                "post_rerank_top2_policy_id": retrieval_insights.get("post_rerank_top2_policy_id") if retrieval_insights else None,
                "post_rerank_margin": retrieval_insights.get("post_rerank_margin") if retrieval_insights else None,
                "post_margin": retrieval_insights.get("post_margin") if retrieval_insights else None,
                "rerank_flipped_top1": retrieval_insights.get("rerank_flipped_top1") if retrieval_insights else False,
            },
            "agent_2_tool_selection": agent2_tool_decisions,
            "agent_3_debate_rounds": agent3_debate_rounds,
            "agent_4_abstention_gate": {
                "operative_tau": gate_tau,
                "sweep_label": candidate_tau_analysis.get("label"),
                "is_derived_tau": False,
                "abstention_activated": abstention_status,
                "decision": decision.value,
                "sufficiency_score": calibrated_aggregate_conf
            }
        }
        if 'board' in locals() and board:
            agentic_audit_trail["message_board"] = board.to_records()
            agentic_audit_trail["message_board_transcript"] = board.render_transcript()

        llm_telemetry = self.llm_proposer.telemetry
        llm_proposal_metadata = {
            "enabled": settings.ENABLE_LLM_PROPOSAL_STEP,
            "model": settings.LOCAL_LLM_MODEL,
            "timeout_seconds": settings.LOCAL_LLM_TIMEOUT_SECONDS,
            "total_calls": llm_telemetry.get("total_calls", 0),
            "proposals_generated": llm_telemetry.get("proposals_generated", 0),
            "gate_a_rejections": llm_telemetry.get("gate_a_rejections", 0),
            "gate_b_rejections": llm_telemetry.get("gate_b_rejections", 0),
            "gate_c_vetoes": llm_telemetry.get("gate_c_vetoes", 0),
            "proposals_accepted": llm_telemetry.get("proposals_accepted", 0),
            "total_latency_ms": round(llm_telemetry.get("total_latency_ms", 0.0), 2)
        }

        # Task 3 (v51-fix) & Tasks 2, 7 (v56): Surface routing counters, debate outcomes, tool attribution, mind changes, tool logs, and fallback in audit trail and metadata
        if execution_mode == "agentic":
            agentic_audit_trail["judge_routing"] = {
                "judge_calls_otherwise_deferring": judge_calls_otherwise_deferring if 'judge_calls_otherwise_deferring' in locals() else 0,
                "judge_calls_already_settled": judge_calls_already_settled if 'judge_calls_already_settled' in locals() else 0,
                "judge_calls_total_case": judge.case_call_count if 'judge' in locals() else 0,
                "debated_criteria_outcomes": debated_criteria_outcomes if 'debated_criteria_outcomes' in locals() else {},
                "pre_deferral_review_completed": bool(pre_deferral_review_record is not None) if 'pre_deferral_review_record' in locals() else False,
                "pre_deferral_review_skipped_by_narrowing": bool(pre_deferral_review_skipped_by_narrowing) if 'pre_deferral_review_skipped_by_narrowing' in locals() else False,
            }
            agentic_audit_trail["tool_attribution"] = toolbelt.tool_attribution if 'toolbelt' in locals() else {}
            agentic_audit_trail["mind_changes"] = [mc.model_dump() for mc in toolbelt.mind_changes] if 'toolbelt' in locals() else []
            agentic_audit_trail["tool_logs"] = [rec.model_dump() for rec in toolbelt.execution_logs] if 'toolbelt' in locals() else []
            agentic_audit_trail["fallback_activated"] = fallback_activated if 'fallback_activated' in locals() else False
            agentic_audit_trail["fallback_reason"] = fallback_reason if 'fallback_reason' in locals() else None
            agentic_audit_trail["pre_deferral_review"] = (
                pre_deferral_review_record.model_dump() if pre_deferral_review_record else None
            )
            agentic_audit_trail["pre_deferral_review_skipped_by_narrowing"] = pre_deferral_review_skipped_by_narrowing
            agentic_audit_trail["fast_path_activated"] = fast_path_activated
            agentic_audit_trail["provisional_equivalences"] = provisional_equivalences if 'provisional_equivalences' in locals() else []

            llm_proposal_metadata["fast_path_activated"] = fast_path_activated
            llm_proposal_metadata["pre_deferral_review_skipped_by_narrowing"] = pre_deferral_review_skipped_by_narrowing
            llm_proposal_metadata["provisional_equivalences"] = provisional_equivalences if 'provisional_equivalences' in locals() else []
            llm_proposal_metadata["judge_calls_otherwise_deferring"] = judge_calls_otherwise_deferring if 'judge_calls_otherwise_deferring' in locals() else 0
            llm_proposal_metadata["judge_calls_already_settled"] = judge_calls_already_settled if 'judge_calls_already_settled' in locals() else 0
            llm_proposal_metadata["judge_calls_total_case"] = judge.case_call_count if 'judge' in locals() else 0
            llm_proposal_metadata["debated_criteria_outcomes"] = debated_criteria_outcomes if 'debated_criteria_outcomes' in locals() else {}
            llm_proposal_metadata["tool_attribution"] = toolbelt.tool_attribution if 'toolbelt' in locals() else {}
            llm_proposal_metadata["mind_changes"] = [mc.model_dump() for mc in toolbelt.mind_changes] if 'toolbelt' in locals() else []
            llm_proposal_metadata["fallback_activated"] = fallback_activated if 'fallback_activated' in locals() else False
            llm_proposal_metadata["fallback_reason"] = fallback_reason if 'fallback_reason' in locals() else None

        # Evidence provenance: spans from flattened structured-JSON lines
        # are not verbatim original quotations (offsets are into
        # sanitized_ehr, which keeps the marker section).
        if _structured_appended:
            for ca in criteria_assessments:
                annotate_span_provenance(ca.verified_spans, sanitized_ehr)

        # 6. Cryptographic Chain-of-Custody Seal (SHA-256)
        all_spans = []
        for ca in criteria_assessments:
            for sp in ca.verified_spans:
                all_spans.append(sp.model_dump())

        audit_hash = compute_audit_hash(
            patient_id_masked=masked_patient_id,
            policy_id=policy_id,
            decision=decision.value,
            calibrated_confidence=calibrated_aggregate_conf,
            criterion_assessments=[ca.model_dump() for ca in criteria_assessments],
            evidence_spans=all_spans,
            timestamp=timestamp
        )

        execution_time_ms = round((time.perf_counter() - start_time) * 1000.0, 2)

        final_result = FinalAdjudication(
            case_id=case_id,
            patient_id_masked=masked_patient_id,
            policy_id=policy_id,
            policy_title=policy_title,
            adjudication_decision=decision,
            abstention_status=abstention_status,
            raw_aggregate_confidence=raw_aggregate_conf,
            calibrated_aggregate_confidence=None,
            calibrated_confidence_explanation="No empirical calibration model fitted on held-out validation data; reporting heuristic sufficiency score",
            determination_stage="PROVISIONAL",
            is_releasable=False,
            human_sign_off_status="PENDING_CLINICAL_SIGN_OFF",
            abstention_threshold=gate_tau,
            abstention_reason=abstention_reason,
            criterion_assessments=criteria_assessments,
            verification_audits=verification_audits,
            audit_hash=audit_hash,
            required_clinician_action_notes=clinician_action_notes,
            execution_time_ms=execution_time_ms,
            sanitized_ehr_text=sanitized_ehr,
            timestamp=timestamp,
            billing_validation=billing_res,
            timeline_analysis=timeline_res,
            carc_codes=carc_codes,
            rarc_codes=rarc_codes,
            execution_mode=execution_mode,
            state_transitions=state_transitions,
            retrieval_insights=retrieval_insights,
            technical_flags=locals().get("technical_flags_list", []),
            score_type="sufficiency_score",
            sufficiency_score=calibrated_aggregate_conf,
            sufficiency_formula="criteria_sufficiency_weighted_sum / total_applicable_criteria",
            criteria_met_count=criteria_met_count,
            criteria_total_count=criteria_total_count,
            missing_criteria=missing_criteria,
            insufficient_criteria=insufficient_criteria,
            deferral_reason=deferral_reason,
            critic_findings=critic_findings,
            agent_disagreements=agent_disagreements,
            action_required_questions=action_required_questions,
            llm_proposal_metadata=llm_proposal_metadata,
            agentic_audit_trail=agentic_audit_trail,
            candidate_tau_analysis=candidate_tau_analysis,
            message_board=board.to_records() if 'board' in locals() and board else None,
            policy_shortlist=shortlist_data.get("shortlist", []) if 'shortlist_data' in locals() else None,
            policy_choice_metadata=policy_choice_metadata if 'policy_choice_metadata' in locals() else None
        )
        from app.core.explainability import build_case_explainability
        final_result.explainability = build_case_explainability(final_result)

        # 7. Persistence (Zero-Retention Medical Privacy Safe Harbor)
        if decision == AdjudicationDecision.DEFERRED_TO_HUMAN:
            try:
                from app.services.deferral_queue import DeferralWorkQueue
                DeferralWorkQueue.add_case(
                    final_result,
                    action_questions=action_required_questions,
                    db=self.db,
                    user_id=user_id
                )
            except Exception as queue_err:
                print(f"Deferral queue registration notice: {queue_err}")

        if self.db and save_record:
            try:
                log_entry = AdjudicationLog(
                    case_id=case_id,
                    patient_id_masked=masked_patient_id,
                    policy_id=policy_id,
                    decision=decision.value,
                    abstention_status=abstention_status,
                    abstention_reason=abstention_reason,
                    calibrated_confidence=None,
                    sufficiency_score=calibrated_aggregate_conf,
                    raw_confidence=raw_aggregate_conf,
                    criterion_evaluations_json=json.dumps([c.model_dump() for c in criteria_assessments]),
                    evidence_spans_json=json.dumps(all_spans),
                    adversarial_audits_json=json.dumps([v.model_dump() for v in verification_audits]),
                    required_clinician_action_notes=clinician_action_notes,
                    audit_hash=audit_hash,
                    sanitized_ehr_preview=sanitized_ehr[:300] + "...",
                    execution_time_ms=execution_time_ms,
                    user_id=user_id,
                    determination_stage="PROVISIONAL",
                    is_releasable=False,
                    human_sign_off_status="PENDING_CLINICAL_SIGN_OFF",
                    full_adjudication_json=final_result.model_dump_json(),
                    full_ehr_text=sanitized_ehr,
                    original_system_output_json=final_result.model_dump_json(),
                    created_at=timestamp
                )
                self.db.add(log_entry)
                self.db.commit()

                # Task 4c: Automatically notify originating clinician of case outcome (APPROVED, DENIED, DEFERRED)
                if user_id:
                    try:
                        from app.db.models import InAppNotification
                        notif_title = f"Adjudication Result: {decision.value} ({policy_id})"
                        notif_msg = f"Case {case_id} for policy {policy_id} resulted in determination '{decision.value}'."
                        notif = InAppNotification(
                            user_id=user_id,
                            case_id=case_id,
                            policy_id=policy_id,
                            decision=decision.value,
                            title=notif_title,
                            message=notif_msg,
                            is_read=False
                        )
                        self.db.add(notif)
                        self.db.commit()
                    except Exception as notif_err:
                        print(f"Failed to record in-app notification: {notif_err}")
            except Exception as e:
                self.db.rollback()
                print(f"Failed to persist adjudication log: {e}")

        return final_result

    def _build_no_governing_policy_result(
        self,
        case_id: str,
        patient_id_masked: str,
        sanitized_ehr: str,
        shortlist_data: Dict[str, Any],
        policy_choice_metadata: Dict[str, Any],
        retrieval_insights: Dict[str, Any],
        board: Any,
        execution_mode: str,
        user_id: Optional[int] = None,
        save_record: bool = True
    ) -> FinalAdjudication:
        """
        Builds a safe, non-clearing FinalAdjudication when no governing Medicare policy
        could be confidently determined or pre-selected under the margin rule (Task 4).
        """
        timestamp = datetime.now(timezone.utc)
        decision = AdjudicationDecision.DEFERRED_TO_HUMAN
        abstention_reason = shortlist_data.get("message", "No governing Medicare policy selected or unambiguous match found.")
        clinician_action_notes = "Documentation alert: Clinician selection required or additional clinical evidence needed."

        audit_hash = compute_audit_hash(
            patient_id_masked=patient_id_masked,
            policy_id="NONE",
            decision=decision.value,
            calibrated_confidence=1.0,
            criterion_assessments=[],
            evidence_spans=[],
            timestamp=timestamp
        )

        final_result = FinalAdjudication(
            case_id=case_id,
            patient_id_masked=patient_id_masked,
            policy_id="NONE",
            policy_title="No Governing Medicare Policy Selected",
            adjudication_decision=decision,
            abstention_status=True,
            raw_aggregate_confidence=1.0,
            calibrated_aggregate_confidence=None,
            calibrated_confidence_explanation="No governing policy selected; case halted with documentation alert",
            determination_stage="PROVISIONAL",
            is_releasable=False,
            human_sign_off_status="PENDING_CLINICAL_SIGN_OFF",
            abstention_threshold=0.85,
            abstention_reason=abstention_reason,
            criterion_assessments=[],
            verification_audits=[],
            audit_hash=audit_hash,
            required_clinician_action_notes=clinician_action_notes,
            execution_time_ms=shortlist_data.get("execution_time_ms", 0.0),
            sanitized_ehr_text=sanitized_ehr,
            timestamp=timestamp,
            execution_mode=execution_mode,
            retrieval_insights=retrieval_insights,
            score_type="sufficiency_score",
            sufficiency_score=0.0,
            sufficiency_formula="no_governing_policy_selected",
            criteria_met_count=0,
            criteria_total_count=0,
            missing_criteria=[],
            insufficient_criteria=[],
            deferral_reason=abstention_reason,
            action_required_questions=[
                "Which Medicare policy governs this clinical encounter?",
                "Are additional clinical progress notes, imaging reports, or operative summaries available?"
            ],
            policy_shortlist=shortlist_data.get("shortlist", []),
            policy_choice_metadata=policy_choice_metadata,
            message_board=board.to_records() if board else None
        )

        if self.db and save_record:
            try:
                log_entry = AdjudicationLog(
                    case_id=case_id,
                    patient_id_masked=patient_id_masked,
                    policy_id="NONE",
                    decision=decision.value,
                    abstention_status=True,
                    abstention_reason=abstention_reason,
                    calibrated_confidence=None,
                    sufficiency_score=0.0,
                    raw_confidence=1.0,
                    criterion_evaluations_json="[]",
                    evidence_spans_json="[]",
                    adversarial_audits_json="[]",
                    required_clinician_action_notes=clinician_action_notes,
                    audit_hash=audit_hash,
                    sanitized_ehr_preview=sanitized_ehr[:300] + "...",
                    execution_time_ms=shortlist_data.get("execution_time_ms", 0.0),
                    user_id=user_id,
                    determination_stage="PROVISIONAL",
                    is_releasable=False,
                    human_sign_off_status="PENDING_CLINICAL_SIGN_OFF",
                    full_adjudication_json=final_result.model_dump_json(),
                    full_ehr_text=sanitized_ehr,
                    original_system_output_json=final_result.model_dump_json(),
                    created_at=timestamp
                )
                self.db.add(log_entry)
                self.db.commit()
            except Exception as e:
                self.db.rollback()
                print(f"Failed to persist unselected policy adjudication log: {e}")

        return final_result

    async def adjudicate_all_policies(
        self,
        patient_id: str,
        ehr_narrative: str,
        user_id: Optional[int] = None,
        custom_tau: Optional[float] = None
    ) -> MultiPolicyScanResponse:
        """
        Scans an EHR clinical narrative across all active CMS policies in the database.
        Identifies all qualifying policies, detects multi-morbidity coverage, and ranks the best match.
        """
        start_time = time.perf_counter()
        timestamp = datetime.now(timezone.utc)
        masked_patient_id = f"PT-***{patient_id[-4:]}" if len(patient_id) > 4 else f"PT-***"

        # 1. Fetch active policies from DB or fallback
        policies = []
        if self.db:
            policies = self.db.query(MedicarePolicy).all()

        if not policies:
            class MockPolicy:
                def __init__(self, pid, title, cat):
                    self.policy_id = pid
                    self.title = title
                    self.category = cat
            policies = [
                MockPolicy("NCD-20.4", "Implantable Automatic Defibrillators", "Cardiology"),
                MockPolicy("LCD-L33829", "Continuous Positive Airway Pressure (CPAP)", "Durable Medical Equipment"),
                MockPolicy("NCD-20.29", "Hyperbaric Oxygen Therapy", "Wound Care / Hyperbaric Medicine"),
                MockPolicy("NCD-240.2", "Home Oxygen Therapy", "Pulmonology"),
                MockPolicy("NCD-20.33", "Transcatheter Edge-to-Edge Repair (TEER)", "Cardiology"),
            ]

        # 2. Compute narrative relevance scores
        relevance_map = {}
        if self.db:
            relevance_results = self.retrieval_agent.search_policies_by_narrative(ehr_narrative)
            for r in relevance_results:
                relevance_map[r["policy_id"]] = r.get("relevance_score", 0.0)

        # 3. Evaluate each policy through the multi-agent pipeline
        all_matches: List[PolicyMatchSummary] = []
        approved_matches: List[PolicyMatchSummary] = []

        for pol in policies:
            adjudication = await self.adjudicate(
                patient_id=patient_id,
                policy_id=pol.policy_id,
                ehr_narrative=ehr_narrative,
                user_id=user_id,
                custom_tau=custom_tau,
                save_record=False
            )

            total_crit = len(adjudication.criterion_assessments)
            met_crit = sum(
                1 for c in adjudication.criterion_assessments
                if (c.status == DeterminationStatus.MET and not getattr(c, "is_exclusion", False)) or
                   (c.status == DeterminationStatus.NOT_MET and getattr(c, "is_exclusion", False))
            )
            unmet_crit = total_crit - met_crit

            if adjudication.adjudication_decision == AdjudicationDecision.APPROVED:
                rationale = f"All {total_crit} clinical criteria verified with sufficiency score {adjudication.sufficiency_score:.1%}."
            elif adjudication.adjudication_decision == AdjudicationDecision.DEFERRED_TO_HUMAN:
                rationale = f"Sufficiency score ({adjudication.sufficiency_score:.1%}) below safety threshold or requires human auditor review."
            else:
                unmet_names = [
                    c.name or c.criterion_code for c in adjudication.criterion_assessments
                    if (c.status != DeterminationStatus.MET and not getattr(c, "is_exclusion", False)) or
                       (c.status == DeterminationStatus.MET and getattr(c, "is_exclusion", False))
                ]
                rationale = f"Missing mandatory criteria: {', '.join(unmet_names[:3])}."

            match_summary = PolicyMatchSummary(
                policy_id=pol.policy_id,
                policy_title=pol.title,
                category=getattr(pol, "category", "Medicare Coverage"),
                decision=adjudication.adjudication_decision,
                calibrated_confidence=adjudication.calibrated_aggregate_confidence,
                score_type=adjudication.score_type,
                sufficiency_score=adjudication.sufficiency_score,
                sufficiency_formula=adjudication.sufficiency_formula,
                relevance_score=relevance_map.get(pol.policy_id, 0.0),
                total_criteria=total_crit,
                met_criteria=met_crit,
                unmet_criteria=unmet_crit,
                is_best_match=False,
                clinical_rationale=rationale,
                adjudication=adjudication
            )
            all_matches.append(match_summary)
            if adjudication.adjudication_decision == AdjudicationDecision.APPROVED:
                approved_matches.append(match_summary)

        # 4. Rank and determine Best Match
        all_matches.sort(
            key=lambda m: (
                1 if m.decision == AdjudicationDecision.APPROVED else (0.5 if m.decision == AdjudicationDecision.DEFERRED_TO_HUMAN else 0),
                m.sufficiency_score,
                m.relevance_score
            ),
            reverse=True
        )

        best_match_policy_id = None
        best_match_title = None
        if all_matches:
            best_match = all_matches[0]
            if best_match.decision == AdjudicationDecision.APPROVED or best_match.relevance_score > 0.1:
                best_match.is_best_match = True
                best_match_policy_id = best_match.policy_id
                best_match_title = best_match.policy_title

        # 5. Multi-morbidity and co-occurrence insights
        multi_morbidity_insights = []
        approved_categories: Dict[str, List[str]] = {}
        for app in approved_matches:
            approved_categories.setdefault(app.category, []).append(app.policy_id)

        if len(approved_matches) > 1:
            cat_descriptions = [f"{cat} ({', '.join(pids)})" for cat, pids in approved_categories.items()]
            multi_morbidity_insights.append(
                f"Multi-Policy Coverage Detected: Patient satisfies criteria for {len(approved_matches)} distinct Medicare policies across {len(approved_categories)} domain(s): {'; '.join(cat_descriptions)}."
            )
            multi_morbidity_insights.append(
                "Billing Guidance: Submit separate prior authorization packets for each distinct billable procedure or device."
            )
        elif len(approved_matches) == 1:
            multi_morbidity_insights.append(
                f"Single Primary Coverage Match: Patient qualifies for {approved_matches[0].policy_id} - {approved_matches[0].policy_title}."
            )
        else:
            multi_morbidity_insights.append(
                "No policies fully approved autonomously. Clinical auditor review recommended to verify missing diagnostic evidence."
            )

        execution_time_ms = round((time.perf_counter() - start_time) * 1000.0, 2)

        return MultiPolicyScanResponse(
            patient_id_masked=masked_patient_id,
            total_policies_scanned=len(policies),
            approved_count=len(approved_matches),
            denied_count=sum(1 for m in all_matches if m.decision == AdjudicationDecision.DENIED),
            deferred_count=sum(1 for m in all_matches if m.decision == AdjudicationDecision.DEFERRED_TO_HUMAN),
            best_match_policy_id=best_match_policy_id,
            best_match_title=best_match_title,
            all_matches=all_matches,
            multi_morbidity_insights=multi_morbidity_insights,
            execution_time_ms=execution_time_ms,
            timestamp=timestamp
        )

    def _get_fallback_criteria(self, policy_id: str) -> list:
        """Fallback criteria definitions if DB query not initialized."""
        from app.services.declarative_engine import DeclarativePolicyEngine
        decl = DeclarativePolicyEngine.load_policy(policy_id)
        if decl:
            crit_list = []
            for c in decl.criteria:
                cd = c.model_dump()
                cd["keywords"] = [k.strip().lower() for k in c.entity_names]
                cd["entity_names"] = list(c.entity_names)
                crit_list.append(cd)
            return crit_list

        if policy_id == "NCD-20.4":
            return [
                {
                    "criterion_code": "CRIT-ICD-01",
                    "name": "Severe LV Systolic Dysfunction",
                    "description": "Documented Left Ventricular Ejection Fraction (LVEF) <= 35% on diagnostic echocardiography or cardiac MRI.",
                    "clinical_intent": "Mandatory primary prevention threshold",
                    "is_exclusion": False,
                    "required_temporal_window": "Within past 12 months",
                    "keywords": ["lvef", "ejection fraction", "systolic dysfunction"],
                    "min_score": 0.85
                },
                {
                    "criterion_code": "CRIT-ICD-02",
                    "name": "Heart Failure Functional Classification",
                    "description": "Patient classified as New York Heart Association (NYHA) Class II or Class III functional symptoms.",
                    "clinical_intent": "Confirm clinical symptom burden",
                    "is_exclusion": False,
                    "required_temporal_window": "At current clinical evaluation",
                    "keywords": ["nyha", "functional class", "class ii", "class iii"],
                    "min_score": 0.80
                },
                {
                    "criterion_code": "CRIT-ICD-03",
                    "name": "Guideline-Directed Medical Therapy Duration",
                    "description": "Patient has received optimal guideline-directed medical therapy (GDMT) including beta-blocker and ACEi/ARB/ARNI for >= 90 days.",
                    "clinical_intent": "Ensure medical therapy trial before invasive device",
                    "is_exclusion": False,
                    "required_temporal_window": ">= 90 days / 3 months duration",
                    "keywords": ["gdmt", "carvedilol", "lisinopril", "metoprolol", "entresto", "medical therapy"],
                    "min_score": 0.85
                },
                {
                    "criterion_code": "CRIT-ICD-04",
                    "name": "Post-Myocardial Infarction Waiting Period",
                    "description": "At least 40 days have elapsed following an acute myocardial infarction (MI) or >= 90 days post-coronary revascularization.",
                    "clinical_intent": "Prevent premature device placement during acute recovery",
                    "is_exclusion": False,
                    "required_temporal_window": ">= 40 days post-MI or >= 90 days post-CABG",
                    "keywords": ["mi", "myocardial infarction", "revascularization", "cabg", "pci"],
                    "min_score": 0.80
                },
                {
                    "criterion_code": "CRIT-ICD-EXCL-01",
                    "name": "Terminal Illness or Cardiogenic Shock Exclusion",
                    "description": "Exclusion: Non-cardiac disease with life expectancy < 1 year, or active cardiogenic shock.",
                    "clinical_intent": "Exclude non-beneficial device placement",
                    "is_exclusion": True,
                    "required_temporal_window": "At time of evaluation",
                    "keywords": ["shock", "cardiogenic shock", "terminal", "hospice", "life expectancy"],
                    "min_score": 0.90
                }
            ]
        elif policy_id == "LCD-L33829":
            return [
                {
                    "criterion_code": "CRIT-CPAP-01",
                    "name": "Diagnostic Polysomnography (AHI)",
                    "description": "Apnea-Hypopnea Index (AHI) or Respiratory Disturbance Index (RDI) >= 15 events/hr, or AHI 5-14 with documented comorbid symptoms (hypertension, excessive sleepiness, ischemic heart disease).",
                    "clinical_intent": "Confirm objective sleep-disordered breathing severity",
                    "is_exclusion": False,
                    "required_temporal_window": "Diagnostic sleep study",
                    "keywords": ["ahi", "apnea", "polysomnography", "rdi", "sleep study"],
                    "min_score": 0.85
                },
                {
                    "criterion_code": "CRIT-CPAP-02",
                    "name": "Face-to-Face Clinical Evaluation",
                    "description": "Face-to-face clinical evaluation by prescribing physician prior to sleep study to assess sleep disordered breathing symptoms.",
                    "clinical_intent": "In-person evaluation requirement",
                    "is_exclusion": False,
                    "required_temporal_window": "Prior to diagnostic test",
                    "keywords": ["face-to-face", "in-person", "clinical evaluation"],
                    "min_score": 0.75
                }
            ]
        elif policy_id == "NCD-20.7":
            return [
                {
                    "criterion_code": "CRIT-CAS-01",
                    "name": "Severe Carotid Stenosis (>= 70% Symptomatic or >= 80% Asymptomatic)",
                    "description": "Documented carotid artery stenosis >= 70% in symptomatic patients or >= 80% in asymptomatic patients verified by carotid duplex ultrasound, CTA, MRA, or angiography.",
                    "clinical_intent": "Establish severe anatomical carotid narrowing threshold",
                    "is_exclusion": False,
                    "required_temporal_window": "Within past 6 months",
                    "keywords": ["carotid stenosis", "70%", "80%", "carotid duplex", "cta", "mra", "angiography", "ica"],
                    "min_score": 0.85
                },
                {
                    "criterion_code": "CRIT-CAS-02",
                    "name": "Documented High Surgical Risk for Carotid Endarterectomy (CEA)",
                    "description": "Patient has documented clinical or anatomical features placing them at high risk for open CEA (e.g., hostile neck, prior radiation, tracheostomy, severe COPD, STS score >= 8%).",
                    "clinical_intent": "Justify percutaneous stenting over surgical endarterectomy",
                    "is_exclusion": False,
                    "required_temporal_window": "Current pre-procedure evaluation",
                    "keywords": ["high risk for cea", "hostile neck", "radiation", "tracheostomy", "severe copd", "high risk"],
                    "min_score": 0.80
                },
                {
                    "criterion_code": "CRIT-CAS-03",
                    "name": "Mandatory FDA-Approved Embolic Protection Device (EPD)",
                    "description": "Procedure plan includes deployment of an FDA-approved distal embolic protection device (filter or flow reversal system) during stent deployment.",
                    "clinical_intent": "Prevent distal embolic stroke during stenting",
                    "is_exclusion": False,
                    "required_temporal_window": "Procedure plan and equipment verification",
                    "keywords": ["embolic protection device", "epd", "distal filter", "embolic protection", "stent"],
                    "min_score": 0.85
                }
            ]
        elif policy_id == "NCD-220.13":
            return [
                {
                    "criterion_code": "CRIT-LAAC-01",
                    "name": "Non-Valvular Atrial Fibrillation with High Stroke Risk (CHA2DS2-VASc >= 3)",
                    "description": "Patient has documented non-valvular atrial fibrillation with high thromboembolic stroke risk (CHA2DS2-VASc score >= 2 for men, >= 3 for women).",
                    "clinical_intent": "Establish indication for non-pharmacologic stroke prevention",
                    "is_exclusion": False,
                    "required_temporal_window": "Documented in clinical record",
                    "keywords": ["atrial fibrillation", "afib", "cha2ds2-vasc", "stroke risk", "chads"],
                    "min_score": 0.85
                },
                {
                    "criterion_code": "CRIT-LAAC-02",
                    "name": "Contraindication to Long-Term Oral Anticoagulation (HAS-BLED >= 3)",
                    "description": "Documented formal contraindication or clinical rationale demonstrating patient is unsuitable for long-term oral anticoagulation (e.g. major recurrent bleed, HAS-BLED >= 3).",
                    "clinical_intent": "Establish necessity of device-based closure over medical anticoagulation",
                    "is_exclusion": False,
                    "required_temporal_window": "Documented medical history",
                    "keywords": ["has-bled", "bleeding risk", "hemorrhage", "contraindication", "anticoagulation", "eliquis", "bleed"],
                    "min_score": 0.85
                },
                {
                    "criterion_code": "CRIT-LAAC-03",
                    "name": "Pre-Procedural Imaging Verifying Absence of LA Thrombus",
                    "description": "TEE or CTA within 48 hours of procedure confirming absence of intracardiac or left atrial appendage thrombus and appropriate ostial anatomy.",
                    "clinical_intent": "Ensure safety of percutaneous transseptal puncture and closure deployment",
                    "is_exclusion": False,
                    "required_temporal_window": "Within pre-procedure timeframe",
                    "keywords": ["tee", "transesophageal", "thrombus", "left atrial", "watchman", "ostium", "anatomy"],
                    "min_score": 0.80
                }
            ]
        elif policy_id == "NCD-20.33":
            return [
                {
                    "criterion_code": "CRIT-TEER-01",
                    "name": "Severe Valvular Disease (Severe MR or Severe Symptomatic AS)",
                    "description": "Grade 3+ or Grade 4+ mitral regurgitation, or severe aortic stenosis (AVA <= 1.0 cm2, mean gradient >= 40 mmHg).",
                    "clinical_intent": "Establish hemodynamic severity for transcatheter valve intervention",
                    "is_exclusion": False,
                    "required_temporal_window": "Diagnostic echocardiography within 6 months",
                    "keywords": ["mitral regurgitation", "aortic stenosis", "ava", "mean gradient", "echocardiogram"],
                    "min_score": 0.85
                },
                {
                    "criterion_code": "CRIT-TEER-02",
                    "name": "Multidisciplinary Heart Team Consensus on High Surgical Risk",
                    "description": "Evaluation by multidisciplinary Heart Team (cardiac surgeon and interventional cardiologist) establishing high or prohibitive surgical risk (STS PROM >= 8%).",
                    "clinical_intent": "Validate surgical risk consensus for transcatheter approach",
                    "is_exclusion": False,
                    "required_temporal_window": "Pre-procedure consultation",
                    "keywords": ["heart team", "multidisciplinary", "sts score", "high surgical risk", "prohibitive risk"],
                    "min_score": 0.85
                }
            ]
        elif policy_id == "NCD-20.29":
            return [
                {
                    "criterion_code": "CRIT-HBOT-01",
                    "name": "Severe Diabetic Foot Ulcer (Wagner Grade III or Higher)",
                    "description": "Deep diabetic lower extremity wound with bone involvement, osteomyelitis, or gangrene classified as Wagner Grade III, IV, or V.",
                    "clinical_intent": "Confirm anatomical severity warranting systemic hyperbaric therapy",
                    "is_exclusion": False,
                    "required_temporal_window": "Documented at clinical examination",
                    "keywords": ["wagner", "wagner grade 3", "osteomyelitis", "deep ulcer", "diabetic foot ulcer", "gangrene"],
                    "min_score": 0.85
                },
                {
                    "criterion_code": "CRIT-HBOT-02",
                    "name": "Failure of Standard Conservative Wound Therapy (>= 30 Days)",
                    "description": "Documented lack of significant healing following at least 30 consecutive days of conventional wound therapy (debridement, offloading, moist dressing).",
                    "clinical_intent": "Ensure standard medical care exhausted prior to hyperbaric referral",
                    "is_exclusion": False,
                    "required_temporal_window": ">= 30 days conservative care",
                    "keywords": ["30 days", "conservative therapy", "offloading", "standard care", "debridement"],
                    "min_score": 0.80
                }
            ]
        else:
            return [
                {
                    "criterion_code": "CRIT-GEN-01",
                    "name": "Clinical Indication",
                    "description": "Evidence supporting coverage indication under CMS policy.",
                    "clinical_intent": "Coverage verification",
                    "is_exclusion": False,
                    "required_temporal_window": "Current",
                    "keywords": ["indication", "condition", "treatment"],
                    "min_score": 0.75
                }
            ]

