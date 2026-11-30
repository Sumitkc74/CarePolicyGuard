"""
Behavior tests for v106 (Milestone Step 1: Make the Selected Run Authoritative).

Written fail-first before Tasks 1-3 fixes:
(i)   test_pdf_with_run_id_exports_selected_run
(ii)  test_pdf_with_unknown_run_id_returns_404
(iii) test_trace_with_unknown_run_id_returns_404
(iv)  test_packet_read_does_not_write_stale_cache_to_db
(v)   test_run_switch_state_targets_selected_run (static-text assertions on app/static/js/app.js)
"""

import re
import secrets
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.api.routes import _EPHEMERAL_ADJUDICATIONS, _EPHEMERAL_PACKETS
from app.core.security import create_access_token, get_password_hash
from app.db.models import AdjudicationLog, User
from app.db.session import SessionLocal
from app.schemas.contracts import (
    AdjudicationDecision,
    CMSCoveragePacket,
    FinalAdjudication,
)
from main import app

client = TestClient(app)
APP_JS_PATH = Path(__file__).resolve().parent.parent / "app" / "static" / "js" / "app.js"

# Synthetic dev-style case (NCD-20.4): Run 1 lacks GDMT duration -> DEFERRED_TO_HUMAN;
# Run 2 via addendum supplies GDMT duration -> APPROVED.
NOTE_RUN_1 = (
    "68-year-old male with ischemic cardiomyopathy and prior MI in 2021. "
    "Transthoracic echocardiogram demonstrates LVEF 25%. "
    "Patient reports NYHA Class III dyspnea. "
    "No cardiogenic shock."
)
ADDENDUM_RUN_2 = (
    "Addendum: Pharmacy records confirm >120 days compliance on guideline-directed medical therapy "
    "(GDMT) including Metoprolol succinate 100mg and Sacubitril/Valsartan 49/51mg."
)


def _create_clinician_headers() -> dict[str, str]:
    db = SessionLocal()
    uname = f"v106_clin_{secrets.token_hex(4)}"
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


def _create_two_run_case(headers: dict[str, str]) -> tuple[str, str, str, str, str]:
    r1 = client.post(
        "/api/v1/adjudicate",
        json={
            "patient_id": f"PT-V106-{secrets.token_hex(3)}",
            "policy_id": "NCD-20.4",
            "ehr_narrative": NOTE_RUN_1,
            "cpt_codes": ["33249"],
        },
        headers=headers,
    )
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    case_id = d1["case_id"]
    run_1_id = d1["run_id"]
    dec_1 = d1["adjudication_decision"]

    r2 = client.post(
        f"/api/v1/packet/{case_id}/addendum",
        json={"addendum_text": ADDENDUM_RUN_2},
        headers=headers,
    )
    assert r2.status_code == 200, r2.text
    d2 = r2.json()["updated_adjudication"]
    run_2_id = d2["run_id"]
    dec_2 = d2["adjudication_decision"]
    assert run_1_id != run_2_id
    assert dec_1 != dec_2, f"Expected two runs with differing decisions, got {dec_1} vs {dec_2}"
    return case_id, run_1_id, dec_1, run_2_id, dec_2


def test_pdf_with_run_id_exports_selected_run() -> None:
    headers = _create_clinician_headers()
    case_id, run_1_id, dec_1, run_2_id, dec_2 = _create_two_run_case(headers)

    pdf2 = client.get(f"/api/v1/packet/{case_id}/pdf?run_id={run_2_id}", headers=headers)
    assert pdf2.status_code == 200
    assert f"Evaluation Run ID:     {run_2_id}".encode("latin1") in pdf2.content
    assert f"Final Determination:   {dec_2}".encode("latin1") in pdf2.content
    assert f"Final Determination:   {dec_1}".encode("latin1") not in pdf2.content

    pdf1 = client.get(f"/api/v1/packet/{case_id}/pdf?run_id={run_1_id}", headers=headers)
    assert pdf1.status_code == 200
    assert f"Evaluation Run ID:     {run_1_id}".encode("latin1") in pdf1.content
    assert f"Final Determination:   {dec_1}".encode("latin1") in pdf1.content
    assert f"Final Determination:   {dec_2}".encode("latin1") not in pdf1.content


def test_pdf_with_unknown_run_id_returns_404() -> None:
    headers = _create_clinician_headers()
    case_id, _, _, _, _ = _create_two_run_case(headers)

    unknown = "RUN-DOES-NOT-EXIST"
    res = client.get(f"/api/v1/packet/{case_id}/pdf?run_id={unknown}", headers=headers)
    assert res.status_code == 404, f"Expected 404 for unknown run_id, got {res.status_code}"
    assert unknown in res.json().get("detail", "")


def test_trace_with_unknown_run_id_returns_404() -> None:
    headers = _create_clinician_headers()
    case_id, _, _, _, _ = _create_two_run_case(headers)

    unknown = "RUN-DOES-NOT-EXIST"
    res = client.get(f"/api/v1/adjudication/{case_id}/trace?run_id={unknown}", headers=headers)
    assert res.status_code == 404, f"Expected 404 for unknown run_id, got {res.status_code}"
    assert unknown in res.json().get("detail", "")


def test_packet_read_does_not_write_stale_cache_to_db() -> None:
    headers = _create_clinician_headers()
    case_id, _, _, _, dec_2 = _create_two_run_case(headers)

    db = SessionLocal()
    try:
        log = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
        assert log is not None
        orig_packet_json = log.full_packet_json
        orig_decision = log.decision
        orig_stage = log.determination_stage

        # Seed a stale/divergent entry in process-local ephemeral caches
        stale_decision = (
            AdjudicationDecision.DENIED
            if dec_2 != AdjudicationDecision.DENIED.value
            else AdjudicationDecision.APPROVED
        )
        stale_packet = CMSCoveragePacket.model_validate_json(orig_packet_json)
        stale_packet.adjudication_decision = stale_decision
        _EPHEMERAL_PACKETS[case_id] = stale_packet

        stale_adj = FinalAdjudication.model_validate_json(log.full_adjudication_json)
        stale_adj.adjudication_decision = stale_decision
        _EPHEMERAL_ADJUDICATIONS[case_id] = stale_adj
    finally:
        db.close()

    # 1. GET /packet/{case_id} must not write stale cache back to DB and must reflect DB row
    pkt_res = client.get(f"/api/v1/packet/{case_id}", headers=headers)
    assert pkt_res.status_code == 200
    assert pkt_res.json()["adjudication_decision"] == orig_decision

    db = SessionLocal()
    try:
        log_after_get = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
        assert log_after_get.full_packet_json == orig_packet_json
        assert log_after_get.decision == orig_decision
        assert log_after_get.determination_stage == orig_stage

        # Re-seed stale cache and repeat via GET /packet/{case_id}/pdf (no run_id)
        _EPHEMERAL_PACKETS[case_id] = stale_packet
        _EPHEMERAL_ADJUDICATIONS[case_id] = stale_adj
    finally:
        db.close()

    pdf_res = client.get(f"/api/v1/packet/{case_id}/pdf", headers=headers)
    assert pdf_res.status_code == 200
    assert f"Final Determination:   {orig_decision}".encode("latin1") in pdf_res.content

    db = SessionLocal()
    try:
        log_after_pdf = db.query(AdjudicationLog).filter(AdjudicationLog.case_id == case_id).first()
        assert log_after_pdf.full_packet_json == orig_packet_json
        assert log_after_pdf.decision == orig_decision
        assert log_after_pdf.determination_stage == orig_stage
    finally:
        db.close()


def test_run_switch_state_targets_selected_run() -> None:
    """Static-text assertions on app/static/js/app.js (no headless JS DOM harness in repo)."""
    js = APP_JS_PATH.read_text(encoding="utf-8")

    sw_match = re.search(
        r"async function switchEvaluationRun\(caseId,\s*runId\)\s*\{(.*?)\n\}",
        js,
        re.DOTALL,
    )
    assert sw_match is not None, "switchEvaluationRun not found in app.js"
    sw_body = sw_match.group(1)

    assert "/trace?run_id=" in sw_body or "trace?run_id=" in sw_body, (
        "switchEvaluationRun must fetch the trace endpoint with the selected run_id"
    )
    assert "lastAdjudicationResult" in sw_body, (
        "switchEvaluationRun must update lastAdjudicationResult to the selected run"
    )

    pdf_match = re.search(
        r"function downloadPacketPdf\(customCaseId\)\s*\{(.*?)\n\}",
        js,
        re.DOTALL,
    )
    assert pdf_match is not None, "downloadPacketPdf not found in app.js"
    pdf_body = pdf_match.group(1)
    assert "run_id=" in pdf_body, "downloadPacketPdf must append run_id query parameter to PDF URL"
