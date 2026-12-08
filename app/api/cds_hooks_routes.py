from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.models import MedicarePolicy
from app.agents.criteria_evaluator import evaluate_patient_against_policy
from app.api.deps import require_role
from app.core.security import UserRole

class CDSHookRequest(BaseModel):
    hook: str = Field(..., description="The hook that was triggered: 'order-sign' or 'order-select'")
    hookInstance: str = Field(..., description="UUID identifying this hook invocation")
    fhirServer: Optional[str] = Field(default=None, description="Base URL of the EHR FHIR server")
    context: Dict[str, Any] = Field(..., description="Hook-specific contextual data (patientId, userId, draftOrders)")
    prefetch: Optional[Dict[str, Any]] = Field(default={}, description="Pre-fetched FHIR resources")

class CDSSource(BaseModel):
    label: str
    url: Optional[str] = None
    icon: Optional[str] = None

class CDSLink(BaseModel):
    label: str
    url: str
    type: str = "smart"  # "smart" or "absolute"
    appContext: Optional[str] = None

class CDSSuggestion(BaseModel):
    label: str
    uuid: Optional[str] = None
    actions: Optional[List[Dict[str, Any]]] = None

class CDSCard(BaseModel):
    summary: str
    detail: Optional[str] = None
    indicator: str = "info"  # "info", "warning", "critical"
    source: CDSSource
    links: Optional[List[CDSLink]] = None
    suggestions: Optional[List[CDSSuggestion]] = None

class CDSHookResponse(BaseModel):
    cards: List[CDSCard]

def cds_services_discovery():
    """
    Official CDS Hooks 1.0 / HL7 Da Vinci CRD Discovery endpoint.
    Returns the registered clinical decision support services available to EHR order workflows.
    """
    return {
        "services": [
            {
                "hook": "order-sign",
                "name": "medicare-crd-coverage-check",
                "description": "Coverage Requirements Discovery simulation for Medicare NCDs/LCDs",
                "id": "medicare-crd-coverage-check",
                "prefetch": {
                    "patient": "Patient/{{context.patientId}}",
                    "coverage": "Coverage?patient={{context.patientId}}",
                    "draftOrders": "ServiceRequest?patient={{context.patientId}}"
                }
            },
            {
                "hook": "order-select",
                "name": "medicare-crd-order-select",
                "description": "Real-time coverage guidance when cardiology, neurology, or respiratory devices are selected in EHR",
                "id": "medicare-crd-order-select"
            }
        ]
    }

def evaluate_crd_hook(
    hook_req: CDSHookRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_admin=Depends(require_role([UserRole.ADMIN.value]))
):
    """
    Executes real-time prior-authorization coverage adjudication during EHR order signing.
    Extracts draft orders, diagnoses, and pre-fetched clinical notes from EHR context,
    evaluates against CMS Medicare NCD/LCD criteria, and returns standard CDS Cards.
    """
    ctx = hook_req.context
    patient_id = ctx.get("patientId", "UNKNOWN-PT")

    # 1. Synthesize clinical text from prefetch or context draft orders
    clinical_narrative = ""
    prefetch = hook_req.prefetch or {}

    if "draftOrders" in prefetch:
        orders = prefetch["draftOrders"]
        clinical_narrative += f"EHR Draft Orders: {orders}\n"
    if "clinicalNotes" in prefetch:
        clinical_narrative += f"EHR Clinical Notes: {prefetch['clinicalNotes']}\n"
    if "patient" in prefetch:
        clinical_narrative += f"Patient Context: {prefetch['patient']}\n"

    if not clinical_narrative.strip():
        drafts = ctx.get("draftOrders", {})
        clinical_narrative = str(drafts.get("description", "")) if isinstance(drafts, dict) else ""

    # 2. Use selected policy; keyword guess only for external hook callers without one.
    target_policy_id = str(ctx.get("policyId") or "")
    if not target_policy_id:
        lower_narrative = clinical_narrative.lower()
        if "carotid" in lower_narrative or "cas" in lower_narrative:
            target_policy_id = "NCD-20.7"
        elif "mitral" in lower_narrative or "regurgitation" in lower_narrative or "teer" in lower_narrative:
            target_policy_id = "NCD-20.33"
        elif "lvef" in lower_narrative or "nyha" in lower_narrative:
            target_policy_id = "NCD-20.4"
    policy = db.query(MedicarePolicy).filter(MedicarePolicy.policy_id == target_policy_id).first() if target_policy_id else None
    if not policy or not clinical_narrative.strip():
        return CDSHookResponse(cards=[CDSCard(summary="More information needed", detail="Choose a supported policy and add a clinical note.", indicator="warning", source=CDSSource(label="CarePolicyGuard"))])

    # 3. Adjudicate against criteria
    eval_result = evaluate_patient_against_policy(clinical_narrative, policy)

    # 4. Construct HL7 Da Vinci CRD Card
    status_label = eval_result["determination"]
    host = request.headers.get("host", "localhost:8000")
    scheme = "https" if request.url.is_secure else "http"
    base_url = f"{scheme}://{host}"
    policy_id_label = policy.policy_id if policy else target_policy_id
    policy_title_label = policy.title if policy else "Medicare Coverage Determination"

    if status_label == "APPROVED":
        card = CDSCard(
            summary=f"Medicare Prior-Auth Clearance: {policy_id_label} Approved ({eval_result['confidence_score'] * 100:.0f}% Confidence)",
            detail=f"Patient {patient_id} satisfies all mandatory clinical criteria under {policy_title_label}. {eval_result['clinical_rationale']}",
            indicator="info",
            source=CDSSource(
                label=f"CMS {policy_id_label} Clearance Engine",
                url="https://www.cms.gov/medicare-coverage-database"
            ),
            links=[
                CDSLink(
                    label="View demo coverage packet (PDF)",
                    url=f"{base_url}/api/v1/export/coverage-packet/demo?format=pdf",
                    type="absolute"
                )
            ]
        )
    else:
        missing_items = ", ".join(eval_result.get("missing_criteria", [])) or "Specific clinical timing documentation required."
        card = CDSCard(
            summary=f"Prior-Auth Documentation Alert: {policy_id_label} Requires Additional Clinical Evidence",
            detail=f"EHR order for Patient {patient_id} cannot be automatically cleared. Missing criteria: {missing_items}. Recommendation: {eval_result['clinical_rationale']}",
            indicator="warning",
            source=CDSSource(
                label="CarePolicyGuard CDS Rules Engine",
                url="https://www.cms.gov/medicare-coverage-database"
            ),
            links=[
                CDSLink(
                    label="Launch CarePolicyGuard Interactive Prior-Auth Assistant",
                    url=f"{base_url}/",
                    type="smart",
                    appContext=f'{{"patientId":"{patient_id}","policyId":"{policy_id_label}"}}'
                )
            ],
            suggestions=[
                CDSSuggestion(
                    label="Attach Clinical Addendum for Documentation Deficiency",
                    uuid=f"sugg-{patient_id[:8]}"
                )
            ]
        )

    return CDSHookResponse(cards=[card])

def register_cds_hooks_routes(api_router: APIRouter):
    api_router.add_api_route(
        "/cds-services",
        cds_services_discovery,
        methods=["GET"],
        summary="HL7 Da Vinci CRD Discovery Endpoint"
    )
    api_router.add_api_route(
        "/cds-services/medicare-crd-coverage-check",
        evaluate_crd_hook,
        methods=["POST"],
        response_model=CDSHookResponse,
        summary="Evaluate EHR Order via HL7 Da Vinci CRD CDS Hook"
    )

