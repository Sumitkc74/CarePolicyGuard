"""Full backend workflow, end to end through the real FastAPI app.

One synthetic case travels the whole supported path via TestClient
(in-process; no uvicorn, no browser):

  health -> demo-login (hosted mode only) + MFA OTP -> policy list ->
  synthetic adjudication -> case history / runs / trace -> audit trail ->
  role isolation (stranger clinician, second demo session, Credentialing,
  Auditor positive control) -> simulated demo sign-off -> packet / FHIR /
  PDF / CSV export -> release gate still closed.

Egress discipline: demo-login and the simulated sign-off exist only in
hosted-demo mode (ENABLE_REMOTE_LLM_EGRESS=true), so the flag is flipped
on ONLY for those identity steps. The adjudication itself runs with
ENABLE_REMOTE_LLM_EGRESS=false, the LLM proposal step disabled and no
LLM API key, and a socket guard proves no network connection is even
attempted during the whole workflow. No real patient data: the note is
a synthetic vignette in the style of tests/test_api.py.
"""
import secrets
import socket

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import get_password_hash
from app.db.models import AdjudicationLog, MfaOtpChallenge, User
from app.db.seed import seed_hosted_demo_clinician
from app.db.session import SessionLocal
from main import app

client = TestClient(app)

DEMO_PW = "test-e2e-demo-password-not-real"
FABRICATED_NPI = "1043256787"

SYNTHETIC_NOTE = """
PROGRESS NOTE - CARDIOLOGY (synthetic test vignette, not a real patient)
Patient with history of anterior STEMI 18 months ago.
Echocardiogram: LVEF is 28%. NYHA Class II symptoms.
On carvedilol and lisinopril for 6 months.
No cardiogenic shock. Life expectancy > 1 year.
"""


@pytest.fixture
def no_network(monkeypatch):
    """Fail (and record) any outbound socket connection attempt."""
    attempts = []

    def _blocked_create_connection(address, *args, **kwargs):
        attempts.append(("create_connection", address))
        raise ConnectionError(f"network disabled in E2E test: {address!r}")

    def _blocked_connect(self, address):
        attempts.append(("connect", address))
        raise ConnectionError(f"network disabled in E2E test: {address!r}")

    monkeypatch.setattr(socket, "create_connection", _blocked_create_connection)
    monkeypatch.setattr(socket.socket, "connect", _blocked_connect)
    return attempts


@pytest.fixture
def offline_settings(monkeypatch):
    """Local-only safe harbor: no remote egress, no LLM proposal step."""
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", False)
    monkeypatch.setattr(settings, "ENABLE_LLM_PROPOSAL_STEP", False)
    monkeypatch.setattr(settings, "LLM_API_KEY", "")
    monkeypatch.setattr(
        settings, "LOCAL_LLM_URL", "http://localhost:11434/v1/chat/completions")
    monkeypatch.setattr(settings, "DEMO_CLINICIAN_PASSWORD", DEMO_PW)
    yield monkeypatch
    # Leave no live demo OTP challenges behind for later tests.
    db = SessionLocal()
    try:
        demo = db.query(User).filter(User.username == "demo.clinician").first()
        if demo:
            db.query(MfaOtpChallenge).filter(
                MfaOtpChallenge.user_id == demo.id).delete()
            db.commit()
    finally:
        db.close()


def _demo_login() -> dict:
    """Hosted demo one-click login + single-use OTP -> bearer headers."""
    res = client.post("/api/v1/auth/demo-login")
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["status"] == "MFA_CHALLENGE_REQUIRED"
    assert "access_token" not in data
    assert DEMO_PW not in res.text  # password stays server-side
    otp = data["demo_otp"]
    assert otp and len(otp) == 6 and otp.isdigit()

    # Wrong code is rejected; the real code then works exactly once.
    wrong = "000000" if otp != "000000" else "111111"
    bad = client.post("/api/v1/auth/mfa/verify-login", json={
        "mfa_session_token": data["mfa_session_token"],
        "verification_code": wrong, "mfa_method": "email_otp"})
    assert bad.status_code == 401

    ok = client.post("/api/v1/auth/mfa/verify-login", json={
        "mfa_session_token": data["mfa_session_token"],
        "verification_code": otp, "mfa_method": "email_otp"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["role"] == "Clinician"
    token = ok.json()["access_token"]

    reuse = client.post("/api/v1/auth/mfa/verify-login", json={
        "mfa_session_token": data["mfa_session_token"],
        "verification_code": otp, "mfa_method": "email_otp"})
    assert reuse.status_code == 401
    return {"Authorization": f"Bearer {token}"}


def _provision_and_login(role: str, *, verified: bool = False) -> dict:
    """Create a provisioned test user and log in through the real
    password endpoint (MFA off for these users: the demo flow above is
    the MFA exercise; these exist to test role isolation)."""
    username = f"e2e_{role.lower()}_{secrets.token_hex(4)}"
    password = secrets.token_urlsafe(16)
    db = SessionLocal()
    try:
        db.add(User(
            username=username,
            email=f"{username}@hospital.med",
            hashed_password=get_password_hash(password),
            role=role,
            is_active=True,
            is_verified_medical_pro=verified,
            npi_number="1234567890" if verified else None,
            credential_title="MD" if verified else None,
            mfa_enabled=False,
        ))
        db.commit()
    finally:
        db.close()

    bad = client.post("/api/v1/auth/login", json={
        "username": username, "password": password + "-wrong"})
    assert bad.status_code == 401

    res = client.post("/api/v1/auth/login", json={
        "username": username, "password": password})
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["role"] == role
    assert data["token_type"] == "bearer"
    return {"Authorization": f"Bearer {data['access_token']}"}


def test_full_backend_workflow(no_network, offline_settings):
    monkeypatch = offline_settings

    # -- 1. Health + demo-login unavailable outside hosted mode --------
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"
    assert health.json()["service"] == settings.PROJECT_NAME
    assert health.json()["hosted_demo"] is False
    assert health.json()["demo_clinician_username"] is None
    assert client.get("/api/v1/health").status_code == 200

    demo_off = client.post("/api/v1/auth/demo-login")
    assert demo_off.status_code == 404
    assert DEMO_PW not in demo_off.text
    assert client.get("/api/v1/auth/me").status_code == 401

    # -- 2. Policy list -------------------------------------------------
    policies = client.get("/api/v1/policies")
    assert policies.status_code == 200
    policy_ids = [p["policy_id"] for p in policies.json()]
    assert "NCD-20.4" in policy_ids
    assert "LCD-L33829" in policy_ids
    one = client.get("/api/v1/policies/NCD-20.4")
    assert one.status_code == 200
    assert one.json()["policy_id"] == "NCD-20.4"

    # -- 3. Hosted-demo auth: demo-login + MFA OTP ----------------------
    # Flag on ONLY to enable the demo identity; no adjudication here.
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", True)
    db = SessionLocal()
    try:
        seed_hosted_demo_clinician(db)
    finally:
        db.close()
    health = client.get("/health")
    assert health.json()["hosted_demo"] is True
    assert health.json()["demo_clinician_username"] == "demo.clinician"
    assert DEMO_PW not in health.text

    demo = _demo_login()
    me = client.get("/api/v1/auth/me", headers=demo)
    assert me.status_code == 200
    assert me.json()["username"] == "demo.clinician"
    assert me.json()["role"] == "Clinician"
    # Simulated demo clinician is NOT a verified medical professional.
    assert me.json()["is_verified_medical_pro"] is False
    assert me.json()["npi_number"] is None
    assert me.json()["credential_title"] is None

    # -- 4. Synthetic adjudication with egress OFF, no network ----------
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", False)
    assert client.get("/health").json()["hosted_demo"] is False

    patient_id = f"PT-E2E-{secrets.token_hex(4).upper()}"
    adj = client.post("/api/v1/adjudicate", headers=demo, json={
        "patient_id": patient_id,
        "policy_id": "NCD-20.4",
        "ehr_narrative": SYNTHETIC_NOTE,
        "execution_mode": "deterministic",
    })
    assert adj.status_code == 200, adj.text
    result = adj.json()
    case_id = result["case_id"]
    assert result["policy_id"] == "NCD-20.4"
    assert result["adjudication_decision"] == "APPROVED"
    assert result["abstention_status"] is False
    assert len(result["audit_hash"]) == 64
    assert len(result["criterion_assessments"]) >= 4
    assert len(result["verification_audits"]) >= 4
    # System output alone is never releasable.
    assert result["determination_stage"] == "PROVISIONAL"
    assert result["is_releasable"] is False
    assert result["human_sign_off_status"] == "PENDING_CLINICAL_SIGN_OFF"
    assert no_network == [], f"adjudication attempted network: {no_network}"

    # -- 5. Case history retrieval as the owner -------------------------
    det = client.get(f"/api/v1/determination/{case_id}", headers=demo)
    assert det.status_code == 200
    assert det.json()["case_id"] == case_id
    assert det.json()["adjudication_decision"] == "APPROVED"
    assert det.json()["determination_stage"] == "PROVISIONAL"
    # Release gate: provisional case has no final determination.
    assert client.get(
        f"/api/v1/determination/{case_id}/final", headers=demo
    ).status_code == 412

    history = client.get("/api/v1/audit-logs", headers=demo)
    assert history.status_code == 200
    assert case_id in [row["case_id"] for row in history.json()]
    single = client.get(f"/api/v1/audit-logs/{case_id}", headers=demo)
    assert single.status_code == 200
    assert single.json()["audit_hash"] == result["audit_hash"]

    runs = client.get(f"/api/v1/adjudication/{case_id}/runs", headers=demo)
    assert runs.status_code == 200
    assert len(runs.json()) >= 1
    run_id = runs.json()[0]["run_id"]
    run = client.get(
        f"/api/v1/adjudication/{case_id}/runs/{run_id}", headers=demo)
    assert run.status_code == 200
    trace = client.get(f"/api/v1/adjudication/{case_id}/trace", headers=demo)
    assert trace.status_code == 200
    assert trace.json()["traces"]

    # -- 6. Audit trail as the owner ------------------------------------
    trail = client.get("/api/v1/audit/trail", headers=demo)
    assert trail.status_code == 200
    assert trail.json()["total_events"] >= 1
    assert case_id in [e["case_id"] for e in trail.json()["events"]]

    # -- 7. Role isolation ----------------------------------------------
    # 7a. A second, unrelated verified clinician cannot see the case.
    stranger = _provision_and_login("Clinician", verified=True)
    hidden = client.get(f"/api/v1/determination/{case_id}", headers=stranger)
    assert hidden.status_code == 404  # anti-enumeration, not 403
    fake = client.get(
        "/api/v1/determination/CASE-DOES-NOT-EXIST-E2E", headers=stranger)
    assert fake.status_code == 404
    assert hidden.json()["detail"].replace(case_id, "X") == \
        fake.json()["detail"].replace("CASE-DOES-NOT-EXIST-E2E", "X")
    assert client.get(
        f"/api/v1/packet/{case_id}", headers=stranger).status_code == 404
    assert client.get(
        f"/api/v1/packet/{case_id}/fhir", headers=stranger).status_code == 404
    assert client.get(
        f"/api/v1/packet/{case_id}/pdf", headers=stranger).status_code == 404
    assert client.get(
        f"/api/v1/adjudication/{case_id}/runs", headers=stranger
    ).status_code == 404
    stranger_history = client.get("/api/v1/audit-logs", headers=stranger)
    assert stranger_history.status_code == 200
    assert case_id not in [r["case_id"] for r in stranger_history.json()]
    assert client.get(
        f"/api/v1/audit-logs/{case_id}", headers=stranger).status_code == 403
    stranger_trail = client.get("/api/v1/audit/trail", headers=stranger)
    assert stranger_trail.status_code == 200
    assert case_id not in [e["case_id"] for e in stranger_trail.json()["events"]]

    # 7b. Credentialing is denied the clinical audit surfaces entirely.
    credentialing = _provision_and_login("Credentialing")
    for path in ("/api/v1/audit/trail",
                 "/api/v1/audit/trail/export",
                 "/api/v1/audit/trail/fhir-audit-event",
                 "/api/v1/audit-logs",
                 f"/api/v1/audit-logs/{case_id}"):
        res = client.get(path, headers=credentialing)
        assert res.status_code == 403, f"{path} -> {res.status_code}"
        assert case_id not in res.text
    assert client.get(
        f"/api/v1/determination/{case_id}", headers=credentialing
    ).status_code == 404
    assert client.get(
        f"/api/v1/packet/{case_id}", headers=credentialing).status_code == 404

    # 7c. Auditor positive control: read access, identity redacted.
    auditor = _provision_and_login("Auditor")
    assert client.get(
        f"/api/v1/determination/{case_id}", headers=auditor).status_code == 200
    auditor_packet = client.get(f"/api/v1/packet/{case_id}", headers=auditor)
    assert auditor_packet.status_code == 200
    assert auditor_packet.json()["patient_name"] == "[REDACTED (Auditor Mode)]"
    auditor_trail = client.get("/api/v1/audit/trail", headers=auditor)
    assert case_id in [e["case_id"] for e in auditor_trail.json()["events"]]

    # 7d. A second demo session is a separate workspace: same shared
    # account, but it must not see the first session's case anywhere.
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", True)
    demo_second = _demo_login()
    assert client.get(
        f"/api/v1/determination/{case_id}", headers=demo_second
    ).status_code == 404
    assert client.get(
        f"/api/v1/packet/{case_id}", headers=demo_second).status_code == 404
    second_history = client.get("/api/v1/audit-logs", headers=demo_second)
    assert case_id not in [r["case_id"] for r in second_history.json()]
    second_trail = client.get("/api/v1/audit/trail", headers=demo_second)
    assert second_trail.status_code == 200
    assert case_id not in [e["case_id"] for e in second_trail.json()["events"]]
    # ... and it cannot sign off the first session's case.
    assert client.post(
        f"/api/v1/determination/{case_id}/sign-off", headers=demo_second,
        json={"attestation_notes": "Wrong workspace."}).status_code == 404

    # -- 8. Simulated demo sign-off stays provisional -------------------
    sign = client.post(
        f"/api/v1/determination/{case_id}/sign-off", headers=demo, json={
            # Fabricated identity in the body must be ignored.
            "signed_by": "Dr. Attending Physician, MD",
            "clinician_credentials": "MD, Board Certified",
            "clinician_npi": FABRICATED_NPI,
            "attestation_notes": "Synthetic demo review completed.",
        })
    assert sign.status_code == 200, sign.text
    signed = sign.json()
    assert signed["determination_stage"] == "PROVISIONAL"
    assert signed["is_releasable"] is False
    assert signed["human_sign_off_status"] == "SIMULATED_DEMO_SIGN_OFF"
    assert signed["signed_off_by"] == "Simulated demo clinician (demo.clinician)"
    assert FABRICATED_NPI not in sign.text
    assert "Board Certified" not in sign.text

    db = SessionLocal()
    try:
        log = db.query(AdjudicationLog).filter(
            AdjudicationLog.case_id == case_id).one()
        assert log.determination_stage == "PROVISIONAL"
        assert log.is_releasable is False
        assert log.human_sign_off_status == "SIMULATED_DEMO_SIGN_OFF"
        assert log.signer_npi is None
    finally:
        db.close()

    # Release gate still closed after simulated sign-off.
    det = client.get(f"/api/v1/determination/{case_id}", headers=demo)
    assert det.json()["determination_stage"] == "PROVISIONAL"
    assert det.json()["is_releasable"] is False
    assert det.json()["human_sign_off_status"] == "SIMULATED_DEMO_SIGN_OFF"
    assert client.get(
        f"/api/v1/determination/{case_id}/final", headers=demo
    ).status_code == 412
    assert client.post(
        f"/api/v1/packet/{case_id}/ehr-push", headers=demo,
        json={"case_id": case_id, "ehr_system": "Epic"}).status_code == 412
    # Demo clinician still cannot override or submit as a verified pro.
    assert client.post(
        f"/api/v1/determination/{case_id}/override", headers=demo,
        json={"override_decision": "APPROVED",
              "override_reason": "Demo override attempt."}).status_code == 403
    assert client.post(
        "/api/v1/packet/submit", headers=demo,
        json={"case_id": case_id, "signed_by": "demo.clinician",
              "clinician_notes": "Demo submit attempt."}).status_code == 403

    # -- 9. Packet / export endpoints (draft-labelled, not final) -------
    packet = client.get(f"/api/v1/packet/{case_id}", headers=demo)
    assert packet.status_code == 200
    assert packet.json()["case_id"] == case_id
    assert packet.json()["policy_id"] == "NCD-20.4"
    assert len(packet.json()["criteria_sections"]) >= 2
    assert packet.json()["determination_stage"] == "PROVISIONAL"
    assert packet.json()["is_releasable"] is False
    assert packet.json()["human_sign_off_status"] == "SIMULATED_DEMO_SIGN_OFF"

    fhir = client.get(f"/api/v1/packet/{case_id}/fhir", headers=demo)
    assert fhir.status_code == 200
    bundle = fhir.json()
    assert bundle["resourceType"] == "Bundle"
    resource_types = [e["resource"]["resourceType"] for e in bundle["entry"]]
    assert {"Patient", "Practitioner", "Claim", "DocumentReference"} <= \
        set(resource_types)
    doc_ref = next(e["resource"] for e in bundle["entry"]
                   if e["resource"]["resourceType"] == "DocumentReference")
    assert doc_ref["docStatus"] == "preliminary"  # never final pre-release
    # Asking for a final-only export is refused while provisional.
    assert client.get(
        f"/api/v1/packet/{case_id}/fhir?require_final=true", headers=demo
    ).status_code == 412

    pdf = client.get(f"/api/v1/packet/{case_id}/pdf", headers=demo)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF-")
    assert len(pdf.content) > 500

    csv_export = client.get("/api/v1/audit/trail/export", headers=demo)
    assert csv_export.status_code == 200
    assert "text/csv" in csv_export.headers["content-type"]
    assert case_id in csv_export.text

    fhir_audit = client.get(
        "/api/v1/audit/trail/fhir-audit-event", headers=demo)
    assert fhir_audit.status_code == 200
    assert case_id in fhir_audit.text

    # -- 10. Back to local-only: demo identity switches off -------------
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", False)
    assert client.post("/api/v1/auth/demo-login").status_code == 404
    # Outside hosted mode the demo account is just an unverified
    # clinician and cannot sign off at all.
    assert client.post(
        f"/api/v1/determination/{case_id}/sign-off", headers=demo,
        json={"attestation_notes": "Outside hosted mode."}).status_code == 403

    assert no_network == [], f"workflow attempted network: {no_network}"
