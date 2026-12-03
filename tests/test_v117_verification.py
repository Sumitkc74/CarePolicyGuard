import secrets
from datetime import timedelta

from fastapi.testclient import TestClient

from app.core.security import create_access_token, get_password_hash
from app.db.models import User
from app.db.session import SessionLocal
from main import app

client = TestClient(app)


def _clinician_headers(tag: str) -> dict[str, str]:
    db = SessionLocal()
    uname = f"v117_{tag}_{secrets.token_hex(4)}"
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


def test_pdf_run_id_export_denies_unassigned_clinician():
    owner = _clinician_headers("owner")
    other = _clinician_headers("other")
    res = client.post(
        "/api/v1/adjudicate",
        json={
            "patient_id": f"PT-V117-{secrets.token_hex(3)}",
            "policy_id": "NCD-CCTA",
            "ehr_narrative": "65-year-old male with chest pain and acute STEMI.",
        },
        headers=owner,
    )
    assert res.status_code == 200
    data = res.json()
    case_id, run_id = data["case_id"], data["run_id"]

    assert client.get(f"/api/v1/packet/{case_id}/pdf", params={"run_id": run_id}, headers=owner).status_code == 200
    assert client.get(f"/api/v1/packet/{case_id}/pdf", params={"run_id": run_id}, headers=other).status_code == 404
    assert client.get(
        f"/api/v1/packet/{case_id}/appeal-letter/pdf", params={"run_id": run_id}, headers=other
    ).status_code == 404
