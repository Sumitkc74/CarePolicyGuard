import secrets
from datetime import timedelta

from fastapi.testclient import TestClient

from app.core.security import create_access_token, get_password_hash
from app.db.models import AdjudicationLog, User
from app.db.session import SessionLocal
from main import app

client = TestClient(app)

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

CCTA_APP_ADDENDUM = (
    "Addendum: Confirmed intermediate pre-test probability of cad (35%) "
    "and inconclusive stress test on resting baseline electrocardiogram."
)


def _clinician_headers(tag: str) -> dict[str, str]:
    db = SessionLocal()
    uname = f"v118_{tag}_{secrets.token_hex(4)}"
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


def test_addendum_preserves_original_case_id_and_lists_both_runs():
    owner = _clinician_headers("owner")
    other = _clinician_headers("other")
    r1 = client.post(
        "/api/v1/adjudicate",
        json={
            "patient_id": f"PT-V118-{secrets.token_hex(3)}",
            "policy_id": "NCD-CCTA",
            "ehr_narrative": CCTA_NEG_NOTE,
        },
        headers=owner,
    )
    assert r1.status_code == 200
    d1 = r1.json()
    case_id = d1["case_id"]
    run1_id = d1["run_id"]
    assert d1["adjudication_decision"] == "DEFERRED_TO_HUMAN"

    db = SessionLocal()
    logs_before = db.query(AdjudicationLog).count()
    db.close()

    add_res = client.post(
        f"/api/v1/packet/{case_id}/addendum",
        json={
            "criterion_code": "CRIT-CCTA-01",
            "addendum_text": CCTA_APP_ADDENDUM,
            "clinician_name": "Dr. Test",
            "clinician_npi": "1234567890",
        },
        headers=owner,
    )
    assert add_res.status_code == 200, add_res.text
    add_data = add_res.json()
    assert add_data["case_id"] == case_id
    assert add_data["updated_adjudication"]["case_id"] == case_id
    assert add_data["updated_adjudication"]["run_id"] == f"RUN-{case_id}-02"
    run2_id = add_data["updated_adjudication"]["run_id"]

    db = SessionLocal()
    logs_after = db.query(AdjudicationLog).count()
    db.close()
    assert logs_after == logs_before

    runs_res = client.get(f"/api/v1/adjudication/{case_id}/runs", headers=owner)
    assert runs_res.status_code == 200
    assert [r["run_id"] for r in runs_res.json()] == [run1_id, run2_id]

    pkt_res = client.get(f"/api/v1/packet/{case_id}", headers=owner)
    assert pkt_res.status_code == 200
    assert pkt_res.json()["case_id"] == case_id
    assert pkt_res.json()["run_id"] == run2_id

    assert client.get(f"/api/v1/packet/{case_id}/pdf", params={"run_id": run1_id}, headers=owner).status_code == 200
    assert client.get(f"/api/v1/packet/{case_id}/pdf", params={"run_id": run2_id}, headers=owner).status_code == 200
    assert client.get(f"/api/v1/adjudication/{case_id}/runs", headers=other).status_code == 404
    assert client.get(f"/api/v1/packet/{case_id}/pdf", params={"run_id": run2_id}, headers=other).status_code == 404


def test_addendum_frontend_renders_and_reloads_runs():
    from pathlib import Path

    js = (Path(__file__).resolve().parents[1] / "app/static/js/app.js").read_text(encoding="utf-8")
    body = js.split("async function submitClinicalAddendum()", 1)[1].split("\nfunction ", 1)[0]
    assert "populateStep3(" not in body
    assert "renderAdjudicationResults(lastAdjudicationResult)" in body
    assert "loadCaseEvaluationRuns(lastAdjudicationResult.case_id)" in body
    switch_body = js.split("async function switchEvaluationRun(", 1)[1].split("\nfunction ", 1)[0]
    assert "currentCoveragePacket = runData.packet || null;" in switch_body
