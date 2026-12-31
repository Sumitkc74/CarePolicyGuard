"""
Behavior tests for v108 (Milestone Step 3: Evidence Chain on the Review Screen).

Written fail-first before Tasks 1-5 fixes:
(i)   test_trace_contract_field_names
(ii)  test_accordion_reads_contract_names
(iii) test_policy_clause_exposed_with_verification_status
(iv)  test_evidence_chain_complete_for_met_criterion
(v)   test_insufficient_criterion_states_what_was_searched
(vi)  test_run_switch_reloads_evidence_chain
"""

import secrets
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.security import create_access_token, get_password_hash
from app.db.models import User
from app.db.session import SessionLocal
from main import app

client = TestClient(app)
JS_DIR = Path(__file__).resolve().parent.parent / "app" / "static" / "js"
APP_JS_PATH = JS_DIR / "app.js"


def _all_js() -> str:
    # Trace rendering lives in trace-utils.js since the JS module split;
    # canonical field names may be read in any frontend module.
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted(JS_DIR.glob("*.js")))

CCTA_APP_NOTE = (
    "[SYNTHETIC TEST DATA - NOT A REAL PATIENT RECORD]\n"
    "CLINICAL PROGRESS NOTE: Outpatient Cardiology Evaluation\n"
    "SUBJECTIVE: 51-year-old female with hyperlipidemia presenting with atypical exertional chest tightness "
    "lasting 10 minutes after stair climbing. Pre-test probability for obstructive coronary artery disease is intermediate (35%).\n"
    "OBJECTIVE: Resting baseline 12-lead electrocardiogram demonstrates non-specific ST-T wave abnormalities "
    "that render exercise ECG stress testing non-diagnostic. Serum troponin negative. No signs of confirmed acute coronary syndrome.\n"
    "ASSESSMENT & PLAN: Atypical chest discomfort in intermediate pre-test risk patient with equivocal baseline electrocardiogram. "
    "Plan: Coronary computed tomography angiography (CCTA) with prospective ECG gating."
)

CCTA_NEG_NOTE = (
    "[SYNTHETIC TEST DATA - NOT A REAL PATIENT RECORD]\n"
    "CLINICAL PROGRESS NOTE: Outpatient Cardiology Evaluation\n"
    "SUBJECTIVE: 65-year-old male presenting with 2 hours of crushing substernal chest pressure, diaphoresis, "
    "and radiation into the left jaw.\n"
    "OBJECTIVE: Immediate ECG demonstrates 4 mm ST-segment elevations across leads V1-V4 consistent with acute coronary syndrome "
    "and anterior STEMI.\n"
    "ASSESSMENT & PLAN: Confirmed acute myocardial infarction. Outpatient coronary CT angiography is contraindicated; "
    "emergency invasive catheterization activated immediately."
)


def _create_clinician_headers() -> dict[str, str]:
    db = SessionLocal()
    uname = f"v108_clin_{secrets.token_hex(4)}"
    user = User(
        username=uname,
        email=f"{uname}@carepolicyguard.med",
        hashed_password=get_password_hash(secrets.token_hex(16)),
        role="Clinician",
        is_active=True,
        is_verified_medical_pro=True,
        credential_title="MD",
        npi_number="1234567890",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token(
        {"sub": uname, "role": "Clinician", "uid": user.id},
        expires_delta=timedelta(minutes=30),
    )
    db.close()
    return {"Authorization": f"Bearer {token}"}


def test_trace_contract_field_names() -> None:
    headers = _create_clinician_headers()
    adj = client.post(
        "/api/v1/adjudicate",
        json={
            "patient_id": f"PT-CCTA-TR-{secrets.token_hex(3)}",
            "policy_id": "NCD-CCTA",
            "ehr_narrative": CCTA_APP_NOTE,
        },
        headers=headers,
    )
    assert adj.status_code == 200, adj.text
    d = adj.json()
    case_id = d["case_id"]
    run_id = d["run_id"]

    tr_res = client.get(f"/api/v1/adjudication/{case_id}/trace?run_id={run_id}", headers=headers)
    assert tr_res.status_code == 200, tr_res.text
    traces = tr_res.json()["traces"]
    assert len(traces) == 4

    dead_ep = {"candidate_quote", "gate_a_verbatim_status", "start_char", "end_char"}
    dead_vf = {"gate_c_concept_status", "judge_verdict"}
    dead_res = {"final_criterion_status", "concession_made", "concession_criterion_code"}

    for entry in traces:
        ep = entry["evaluator_proposal"]
        vf = entry["verifier_finding"]
        res = entry["resolution"]
        assert {"proposed_evidence_quote", "span_coordinates", "gate_a_status"}.issubset(ep.keys())
        assert {"gate_c_concept_scope", "judge_in_loop_verdict"}.issubset(vf.keys())
        assert {"final_status", "resolution_type"}.issubset(res.keys())
        assert dead_ep.isdisjoint(ep.keys())
        assert dead_vf.isdisjoint(vf.keys())
        assert dead_res.isdisjoint(res.keys())


def test_accordion_reads_contract_names() -> None:
    js = _all_js()
    for required in [
        "proposed_evidence_quote",
        "span_coordinates",
        "gate_a_status",
        "gate_c_concept_scope",
        "judge_in_loop_verdict",
        "final_status",
        "resolution_type",
    ]:
        assert required in js, f"app.js must read canonical trace field '{required}'"

    for dead in [
        "ep.candidate_quote",
        "ep.gate_a_verbatim_status",
        "ep.start_char",
        "ep.end_char",
        "vf.gate_c_concept_status",
        "vf.judge_verdict",
        "res.final_criterion_status",
        "res.concession_made",
        "res.concession_criterion_code",
    ]:
        assert dead not in js, f"app.js still reads dead trace field '{dead}'"


def test_policy_clause_exposed_with_verification_status() -> None:
    res = client.get("/api/v1/policies/NCD-CCTA")
    assert res.status_code == 200, res.text
    pol = res.json()
    assert pol.get("policy_version") == "2024.2"
    criteria = pol["criteria"]
    assert len(criteria) == 4
    for c in criteria:
        assert c.get("source_text_excerpt"), f"Missing source_text_excerpt on {c['criterion_code']}"
        assert c.get("source_section") == "Indications and Limitations of Coverage"
        assert c.get("source_traceability_status") == "VERIFIED_FROM_MCD"

    # Also verify a non-verified / null-excerpt policy is NOT upgraded to VERIFIED_FROM_MCD
    all_pols = client.get("/api/v1/policies")
    assert all_pols.status_code == 200
    non_verified = [
        c
        for p in all_pols.json()
        for c in p.get("criteria", [])
        if c.get("source_traceability_status") != "VERIFIED_FROM_MCD"
    ]
    assert len(non_verified) > 0, "Expected at least one non-VERIFIED_FROM_MCD criterion in catalog"
    for c in non_verified:
        assert c.get("source_traceability_status") != "VERIFIED_FROM_MCD"


def test_evidence_chain_complete_for_met_criterion() -> None:
    headers = _create_clinician_headers()
    ccta_det_app_note = (
        CCTA_APP_NOTE
        + " Confirmed intermediate pre-test probability of cad and inconclusive stress test."
    )
    adj = client.post(
        "/api/v1/adjudicate",
        json={
            "patient_id": f"PT-CCTA-APP-{secrets.token_hex(3)}",
            "policy_id": "NCD-CCTA",
            "ehr_narrative": ccta_det_app_note,
        },
        headers=headers,
    )
    assert adj.status_code == 200, adj.text
    d = adj.json()
    assert d["adjudication_decision"] == "APPROVED"

    pol = client.get("/api/v1/policies/NCD-CCTA").json()
    clause_by_code = {c["criterion_code"]: c for c in pol["criteria"]}

    met_mandatory = [
        c for c in d["criterion_assessments"]
        if not c["is_exclusion"] and c["status"] == "MET"
    ]
    assert len(met_mandatory) >= 2
    for c in met_mandatory:
        clause = clause_by_code[c["criterion_code"]]
        assert clause.get("source_text_excerpt")
        assert clause.get("source_section")
        assert clause.get("source_traceability_status") == "VERIFIED_FROM_MCD"
        assert c.get("verified_spans") and len(c["verified_spans"]) >= 1
        span = c["verified_spans"][0]
        assert span.get("source_text")
        assert span.get("start_char") is not None and span.get("end_char") is not None
        assert c.get("clinical_rationale")

    # TECH criterion must be present and visibly non-blocking
    tech = [c for c in d["criterion_assessments"] if c["criterion_code"] == "CRIT-CCTA-01-TECH"]
    assert len(tech) == 1
    assert tech[0].get("criterion_role") == "technical"
    js = _all_js()
    assert "Non-Blocking" in js and "source_text_excerpt" in js and "clinical_rationale" in js


def test_insufficient_criterion_states_what_was_searched() -> None:
    headers = _create_clinician_headers()
    adj = client.post(
        "/api/v1/adjudicate",
        json={
            "patient_id": f"PT-CCTA-NEG-{secrets.token_hex(3)}",
            "policy_id": "NCD-CCTA",
            "ehr_narrative": CCTA_NEG_NOTE,
        },
        headers=headers,
    )
    assert adj.status_code == 200, adj.text
    d = adj.json()
    assert d["adjudication_decision"] == "DEFERRED_TO_HUMAN"
    abst_reason = d.get("abstention_reason") or ""
    assert "CRIT-CCTA-01" in abst_reason and "CRIT-CCTA-02" in abst_reason

    insuff_mand = [
        c for c in d["criterion_assessments"]
        if c["criterion_code"] in ("CRIT-CCTA-01", "CRIT-CCTA-02")
    ]
    assert len(insuff_mand) == 2
    for c in insuff_mand:
        assert c["status"] == "INSUFFICIENT_EVIDENCE"
        assert c.get("description")
        assert c.get("clinical_rationale")

    js = _all_js()
    assert "Searched for" in js and "What would satisfy" in js, (
        "Criterion card must display 'Searched for' and 'What would satisfy' for INSUFFICIENT_EVIDENCE"
    )


def test_run_switch_reloads_evidence_chain() -> None:
    headers = _create_clinician_headers()
    r1 = client.post(
        "/api/v1/adjudicate",
        json={
            "patient_id": f"PT-CCTA-SW-{secrets.token_hex(3)}",
            "policy_id": "NCD-CCTA",
            "ehr_narrative": CCTA_NEG_NOTE,
        },
        headers=headers,
    )
    assert r1.status_code == 200, r1.text
    case_id = r1.json()["case_id"]
    run_1_id = r1.json()["run_id"]

    r2 = client.post(
        f"/api/v1/packet/{case_id}/addendum",
        json={
            "addendum_text": (
                "Addendum: Confirmed intermediate pre-test probability of cad (35%) "
                "and inconclusive stress test on resting baseline electrocardiogram."
            ),
        },
        headers=headers,
    )
    assert r2.status_code == 200, r2.text
    run_2_id = r2.json()["updated_adjudication"]["run_id"]

    tr1 = client.get(f"/api/v1/adjudication/{case_id}/trace?run_id={run_1_id}", headers=headers)
    tr2 = client.get(f"/api/v1/adjudication/{case_id}/trace?run_id={run_2_id}", headers=headers)
    assert tr1.status_code == 200 and tr2.status_code == 200
    assert tr1.json()["run_id"] != tr2.json()["run_id"]
    assert tr1.json()["traces"] != tr2.json()["traces"]

    js = _all_js()
    assert "trace?run_id=" in js
    assert "/api/v1/policies/" in js and "policy_version" in js
