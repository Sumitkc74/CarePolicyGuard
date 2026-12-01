"""
API-level walkthrough verification tests for v109 (Milestone Step 4).

Note: Live browser click-through (Tasks 1-6) was BLOCKED because chrome_devtools MCP /
browser automation tools are unavailable in this session's toolset. These 6 tests verify
the end-to-end API behavior at f32eb59:
(i)   test_addendum_changes_result_to_approved
(ii)  test_packet_pdf_matches_run_decision
(iii) test_appeal_pdf_per_run_matches
(iv)  test_runs_persist_after_ephemeral_cache_cleared
(v)   test_unassigned_reviewer_denied_everywhere
(vi)  test_run_switch_pdf_filename_carries_run_id
"""

import re
import secrets
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.api.routes import (
    _EPHEMERAL_ADJUDICATIONS,
    _EPHEMERAL_EHR_TEXTS,
    _EPHEMERAL_PACKETS,
)
from app.core.security import create_access_token, get_password_hash
from app.db.models import User
from app.db.session import SessionLocal
from main import app

client = TestClient(app)
APP_JS_PATH = Path(__file__).resolve().parent.parent / "app" / "static" / "js" / "app.js"

# Verbatim synthetic dev-vignette DEV-NCD-CCTA-NEG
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

# Deterministic CCTA APP evidence addendum (adds the missing intermediate CAD pre-test probability + inconclusive stress test)
CCTA_APP_ADDENDUM = (
    "Addendum: Confirmed intermediate pre-test probability of cad (35%) "
    "and inconclusive stress test on resting baseline electrocardiogram."
)


def _create_clinician_headers() -> dict[str, str]:
    db = SessionLocal()
    uname = f"v109_clin_{secrets.token_hex(4)}"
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


def _extract_pdf_text_lines(pdf_bytes: bytes) -> str:
    """Extracts readable literal text strings from uncompressed PDF-1.4 content streams."""
    raw = pdf_bytes.decode("latin1", errors="replace")
    parts = re.findall(r"\(([^()]*)\)\s*'", raw)
    return "\n".join(parts)


def _create_ccta_two_run_case(headers: dict[str, str]) -> tuple[str, str, str]:
    r1 = client.post(
        "/api/v1/adjudicate",
        json={
            "patient_id": f"PT-V109-{secrets.token_hex(3)}",
            "policy_id": "NCD-CCTA",
            "ehr_narrative": CCTA_NEG_NOTE,
        },
        headers=headers,
    )
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    case_id = d1["case_id"]
    run_1_id = d1["run_id"]
    assert d1["adjudication_decision"] == "DEFERRED_TO_HUMAN"
    abst = d1.get("abstention_reason") or ""
    assert "CRIT-CCTA-01" in abst and "CRIT-CCTA-02" in abst

    r2 = client.post(
        f"/api/v1/packet/{case_id}/addendum",
        json={"addendum_text": CCTA_APP_ADDENDUM},
        headers=headers,
    )
    assert r2.status_code == 200, r2.text
    d2 = r2.json()["updated_adjudication"]
    run_2_id = d2["run_id"]
    return case_id, run_1_id, run_2_id


def test_addendum_changes_result_to_approved() -> None:
    headers = _create_clinician_headers()
    case_id, run_1_id, run_2_id = _create_ccta_two_run_case(headers)

    run1 = client.get(f"/api/v1/adjudication/{case_id}/runs/{run_1_id}", headers=headers).json()
    run2 = client.get(f"/api/v1/adjudication/{case_id}/runs/{run_2_id}", headers=headers).json()

    assert run1["decision"] == "DEFERRED_TO_HUMAN"
    assert run2["decision"] == "APPROVED"

    crits2 = {c["criterion_code"]: c for c in run2["adjudication"]["criterion_assessments"]}
    assert crits2["CRIT-CCTA-01"]["status"] == "MET"
    assert crits2["CRIT-CCTA-02"]["status"] == "MET"
    assert crits2["CRIT-CCTA-01-TECH"]["status"] == "INSUFFICIENT_EVIDENCE"
    assert crits2["CRIT-CCTA-01-TECH"].get("criterion_role") == "technical"


def test_packet_pdf_matches_run_decision() -> None:
    headers = _create_clinician_headers()
    case_id, run_1_id, run_2_id = _create_ccta_two_run_case(headers)

    pdf1_res = client.get(f"/api/v1/packet/{case_id}/pdf?run_id={run_1_id}", headers=headers)
    pdf2_res = client.get(f"/api/v1/packet/{case_id}/pdf?run_id={run_2_id}", headers=headers)
    assert pdf1_res.status_code == 200 and pdf2_res.status_code == 200

    txt1 = _extract_pdf_text_lines(pdf1_res.content)
    txt2 = _extract_pdf_text_lines(pdf2_res.content)

    assert "DEFERRED_TO_HUMAN" in txt1
    assert "APPROVED" not in txt1
    assert "APPROVED" in txt2
    assert "DEFERRED_TO_HUMAN" not in txt2
    assert run_1_id in txt1 and run_2_id in txt2
    assert txt1 != txt2


def test_appeal_pdf_per_run_matches() -> None:
    headers = _create_clinician_headers()
    case_id, run_1_id, run_2_id = _create_ccta_two_run_case(headers)

    app1 = client.get(f"/api/v1/packet/{case_id}/appeal-letter/pdf?run_id={run_1_id}", headers=headers)
    app2 = client.get(f"/api/v1/packet/{case_id}/appeal-letter/pdf?run_id={run_2_id}", headers=headers)
    assert app1.status_code == 200 and app2.status_code == 200
    assert f"Appeal_Letter_{case_id}_{run_2_id}.pdf" in app2.headers.get("content-disposition", "")
    assert app1.content != app2.content

    unknown = "RUN-DOES-NOT-EXIST"
    app_unk = client.get(f"/api/v1/packet/{case_id}/appeal-letter/pdf?run_id={unknown}", headers=headers)
    assert app_unk.status_code == 404
    assert unknown in app_unk.json().get("detail", "") and case_id in app_unk.json().get("detail", "")


def test_runs_persist_after_ephemeral_cache_cleared() -> None:
    headers = _create_clinician_headers()
    case_id, run_1_id, run_2_id = _create_ccta_two_run_case(headers)

    # Simulate server restart loss of in-memory caches while DB rows remain intact
    _EPHEMERAL_PACKETS.pop(case_id, None)
    _EPHEMERAL_EHR_TEXTS.pop(case_id, None)
    _EPHEMERAL_ADJUDICATIONS.pop(case_id, None)

    runs_list = client.get(f"/api/v1/adjudication/{case_id}/runs", headers=headers)
    assert runs_list.status_code == 200
    ids = [r["run_id"] for r in runs_list.json()]
    assert run_1_id in ids and run_2_id in ids

    r1_after = client.get(f"/api/v1/adjudication/{case_id}/runs/{run_1_id}", headers=headers).json()
    r2_after = client.get(f"/api/v1/adjudication/{case_id}/runs/{run_2_id}", headers=headers).json()
    assert r1_after["decision"] == "DEFERRED_TO_HUMAN"
    assert r2_after["decision"] == "APPROVED"

    pdf1 = client.get(f"/api/v1/packet/{case_id}/pdf?run_id={run_1_id}", headers=headers)
    pdf2 = client.get(f"/api/v1/packet/{case_id}/pdf?run_id={run_2_id}", headers=headers)
    assert b"DEFERRED_TO_HUMAN" in pdf1.content
    assert b"APPROVED" in pdf2.content


def test_unassigned_reviewer_denied_everywhere() -> None:
    owner_headers = _create_clinician_headers()
    other_headers = _create_clinician_headers()
    case_id, run_1_id, run_2_id = _create_ccta_two_run_case(owner_headers)

    # Every read endpoint returns identical 404 for unassigned non-owner
    assert client.get(f"/api/v1/packet/{case_id}", headers=other_headers).status_code == 404
    assert client.get(f"/api/v1/adjudication/{case_id}/trace?run_id={run_1_id}", headers=other_headers).status_code == 404
    assert client.get(f"/api/v1/adjudication/{case_id}/runs", headers=other_headers).status_code == 404
    assert client.get(f"/api/v1/adjudication/{case_id}/runs/{run_1_id}/assessment", headers=other_headers).status_code == 404

    # Every write endpoint refuses an unrelated reviewer (404 anti-enumeration or 403 Forbidden)
    ha_res = client.post(
        f"/api/v1/adjudication/{case_id}/runs/{run_2_id}/assessment",
        json={"overall_agreement": "AGREE", "clinical_rationale": "x", "criterion_assessments": {}},
        headers=other_headers,
    )
    assert ha_res.status_code in (403, 404)
    assert client.post(
        f"/api/v1/packet/{case_id}/addendum",
        json={"addendum_text": "unauthorized"},
        headers=other_headers,
    ).status_code in (403, 404)
    assert client.delete(f"/api/v1/determination/{case_id}", headers=other_headers).status_code in (403, 404)


def test_run_switch_pdf_filename_carries_run_id() -> None:
    headers = _create_clinician_headers()
    case_id, run_1_id, run_2_id = _create_ccta_two_run_case(headers)

    p1 = client.get(f"/api/v1/packet/{case_id}/pdf?run_id={run_1_id}", headers=headers)
    p2 = client.get(f"/api/v1/packet/{case_id}/pdf?run_id={run_2_id}", headers=headers)
    assert f"CMS_Coverage_Packet_{case_id}_{run_1_id}.pdf" in p1.headers.get("content-disposition", "")
    assert f"CMS_Coverage_Packet_{case_id}_{run_2_id}.pdf" in p2.headers.get("content-disposition", "")

    js = APP_JS_PATH.read_text(encoding="utf-8")
    assert "?run_id=${encodeURIComponent(selectedRunId)}" in js
    assert "CMS_Coverage_Packet_${caseId}_${selectedRunId}.pdf" in js
