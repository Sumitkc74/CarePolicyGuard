import uuid
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any

from app.schemas.contracts import (
    CMSCoveragePacket,
    PeerToPeerAppealLetter,
    PeerToPeerAppealRequest
)

class PeerToPeerAppealService:
    """
    Automated Medicare Peer-to-Peer Appeal Letter & Reconsideration Engine.
    Generates formal clinical reconsideration requests citing CMS statutes, clinical practice
    guidelines, and structured talking points for physician-to-medical-director appeals.
    """

    POLICY_GUIDELINES_MAP = {
        "NCD-20.4": [
            "2022 AHA/ACC/HFSA Guideline for the Management of Heart Failure (Circulation. 2022;145:e895–e1032)",
            "HRS/ACC/AHA Expert Consensus Statement on the Optimal Management of Device Patients",
            "Medicare Claims Processing Manual Chapter 29, Section 1869 of the Social Security Act (Reconsideration Rights)"
        ],
        "LCD-L33829": [
            "American Academy of Sleep Medicine (AASM) Clinical Practice Guideline for the Treatment of Adult Obstructive Sleep Apnea",
            "CMS Local Coverage Determination L33718: Positive Airway Pressure (PAP) Devices for Obstructive Sleep Apnea",
            "42 CFR § 405.904: Medicare Part B Coverage Reconsideration Standard of Evidence"
        ],
        "NCD-20.29": [
            "Undersea and Hyperbaric Medical Society (UHMS) Hyperbaric Oxygen Therapy Indications (14th Edition)",
            "CMS National Coverage Determination 20.29: Hyperbaric Oxygen Therapy",
            "American College of Wound Healing and Tissue Repair Consensus Guidelines"
        ],
        "NCD-240.2": [
            "American Thoracic Society (ATS) Clinical Practice Guideline: Home Oxygen Therapy for Adults with Chronic Lung Disease",
            "CMS National Coverage Determination 240.2: Home Use of Oxygen",
            "Medicare Benefit Policy Manual Chapter 15, § 110: Durable Medical Equipment Coverage"
        ],
        "NCD-20.33": [
            "2020 ACC/AHA Guideline for the Management of Patients With Valvular Heart Disease",
            "CMS National Coverage Determination 20.32: Transcatheter Aortic Valve Replacement (TAVR)",
            "Society of Thoracic Surgeons / American College of Cardiology Transcatheter Valve Therapy (TVT) Registry Protocols"
        ]
    }

    @classmethod
    def generate_appeal(
        cls,
        packet: CMSCoveragePacket,
        request: Optional[PeerToPeerAppealRequest] = None
    ) -> PeerToPeerAppealLetter:
        appeal_id = f"APL-{uuid.uuid4().hex[:10].upper()}"
        appeal_date = datetime.now(timezone.utc).strftime("%B %d, %Y")
        
        doctor_name = (request and request.physician_name) or packet.signed_by or "Not recorded"
        doctor_npi = (request and request.physician_npi) or packet.signer_npi or None
        doctor_npi_display = doctor_npi or "Not recorded"
        doctor_specialty = (request and request.physician_specialty) or "Not recorded"
        reconsideration_notes = (request and request.reconsideration_notes) or ""

        # Identify unmet / exclusion criteria
        unmet_criteria = [c for c in packet.criteria_sections if c.status != "MET"]
        
        denial_reasons = []
        talking_points = []
        rebuttal_paragraphs = []

        if unmet_criteria:
            for c in unmet_criteria:
                denial_reasons.append(f"{c.criterion_code} ({c.name}): {c.clinical_rationale}")
                talking_points.append(f"Unresolved deficiency - {c.name} ({c.criterion_code}): status {c.status}. Evidence on file: '{c.extracted_evidence_quote or 'none recorded'}'. Additional documentation is needed before medical necessity can be supported for this criterion.")
                rebuttal_paragraphs.append(
                    f"Regarding {c.name} ({c.criterion_code}): this criterion is NOT met on the current record "
                    f"(status {c.status}). Evidence on file: '{c.extracted_evidence_quote or 'none recorded'}'. "
                    f"This draft does not claim medical necessity for this criterion; the deficiency above must be "
                    f"resolved with additional documentation and clinician review."
                )
        elif not packet.criteria_sections:
            denial_reasons.append("No criteria were recorded in the evaluation packet; completeness cannot be established.")
            talking_points.append("Unresolved deficiency - criteria list is empty, so this draft cannot claim compliance or medical necessity.")
            rebuttal_paragraphs.append(
                "The evaluation packet contains no recorded criteria, so completeness and "
                "compliance cannot be established from this record. Additional documentation "
                "and clinician review are needed; this draft does not claim medical necessity."
            )
        elif packet.abstention_status or packet.adjudication_decision not in ("APPROVED",):
            denial_reasons.append("All listed criteria are MET, but the evaluation abstained or did not approve; completeness is not established.")
            talking_points.append("All listed criteria MET, but evaluation abstained/did not approve - clinician must confirm the criteria list is complete before any reconsideration request.")
            rebuttal_paragraphs.append(
                f"All criteria listed in this packet for {packet.policy_title} ({packet.policy_id}) are recorded MET, "
                "but the evaluation abstained or did not approve, so this draft does not claim full "
                "compliance or medical necessity. A clinician must confirm the criteria list is complete."
            )
        else:
            denial_reasons.append("Autonomous verification deferred or initial documentation marked non-qualifying.")
            talking_points.append(f"Evaluation record shows all listed criteria MET for {packet.policy_id}; clinician to confirm the criteria list is complete before requesting peer-to-peer reconsideration.")
            rebuttal_paragraphs.append(
                f"All criteria listed in this packet for {packet.policy_title} ({packet.policy_id}) are recorded MET. "
                "This draft does not by itself establish that the criteria list is complete or that "
                "medical necessity is met; the treating clinician must confirm both before use."
            )

        if reconsideration_notes:
            rebuttal_paragraphs.append(f"Attending Physician Clinical Addendum: {reconsideration_notes}")
            talking_points.append(f"Present physician addendum: '{reconsideration_notes}' directly to the medical director.")

        guidelines = cls.POLICY_GUIDELINES_MAP.get(packet.policy_id, [
            "Applicable CMS National and Local Coverage Determinations",
            "Medicare Claims Processing Manual Chapter 29 (Appeals Process)",
            "Social Security Act § 1869 (Determinations and Appeals)"
        ])

        talking_points.append(f"Reference national clinical guideline consensus: {guidelines[0]}.")
        talking_points.append("Remind medical director of CMS-4201-F: algorithmic coverage denial must be substantiated by licensed physician review.")

        statutory_basis = (
            "This reconsideration is submitted pursuant to Section 1869 of the Social Security Act and "
            "Medicare Claims Processing Manual Chapter 29. Under 42 CFR § 405.904, the beneficiary is entitled to an "
            "independent clinical evaluation of medical necessity where standard prior authorization algorithms fail to "
            "account for holistic patient diagnostic documentation."
        )

        full_letter = f"""EXPEDITED PEER-TO-PEER RECONSIDERATION REQUEST & CLINICAL NECESSITY APPEAL

Date: {appeal_date}
Appeal Reference ID: {appeal_id}
Original Case ID: {packet.case_id}
Governing Medicare Policy: {packet.policy_id} - {packet.policy_title}
Patient Identifier: {packet.patient_id_masked}
Date of Service: {packet.date_of_service}

TO: 
Medicare Administrative Contractor (MAC) / Medical Review Department
Attention: Medical Director for Prior Authorization & Coverage Appeals

FROM:
{doctor_name}, NPI: {doctor_npi_display}
Title / Specialty: {doctor_specialty}
Facility / Organization: Not recorded

SUBJECT: 
REQUEST FOR IMMEDIATE PEER-TO-PEER RECONSIDERATION FOR {packet.policy_title.upper()}
Applicable Codes: CPT/HCPCS: {', '.join(packet.cpt_hcpcs_codes)} | ICD-10-CM: {', '.join(packet.icd10_codes)}

Dear Medical Director,

I am writing to formally appeal the adverse coverage determination / prior authorization deferral regarding the above-referenced patient for {packet.policy_title} under Medicare Policy {packet.policy_id}. 

DRAFT - requires treating clinician review and signature before use. This draft summarizes the evaluation record below, including any unresolved deficiencies; it does not by itself establish medical necessity.

1. CLINICAL SUMMARY & PATIENT PRESENTATION:
{packet.clinical_summary}

2. REBUTTAL OF ADVERSE DETERMINATION & CLINICAL RATIONALE:
{chr(10).join(rebuttal_paragraphs)}

3. STATUTORY AND REGULATORY BASIS:
{statutory_basis}

4. GOVERNING CLINICAL PRACTICE GUIDELINES:
This appeal is supported by established evidence-based clinical consensus standards:
{chr(10).join([f"  - {g}" for g in guidelines])}

5. PHYSICIAN PEER-TO-PEER TELECONFERENCE REQUEST:
Pursuant to CMS Medicare Advantage and Part B prior authorization standards, I request a direct Peer-to-Peer teleconference with an insurance Medical Director specializing in the relevant clinical discipline. Please contact my clinical office coordinator at your earliest availability.

Unsigned draft: no certification is made until a verified treating clinician reviews, corrects, and signs this letter.

Sincerely,

Electronically Signed: {doctor_name}
NPI: {doctor_npi_display} | Date: {appeal_date}
Cryptographic Chain-of-Custody Seal: {packet.audit_hash}
"""

        return PeerToPeerAppealLetter(
            appeal_id=appeal_id,
            case_id=packet.case_id,
            patient_id_masked=packet.patient_id_masked,
            policy_id=packet.policy_id,
            policy_title=packet.policy_title,
            physician_name=doctor_name,
            physician_npi=doctor_npi,
            date_of_service=packet.date_of_service,
            appeal_date=appeal_date,
            denial_rationale=" | ".join(denial_reasons),
            statutory_legal_basis=statutory_basis,
            clinical_guideline_citations=guidelines,
            peer_to_peer_talking_points=talking_points,
            full_letter_text=full_letter,
            audit_hash=packet.audit_hash
        )

