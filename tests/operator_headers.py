"""Shared authorized-operator headers for batch route tests."""
import secrets
from datetime import timedelta

from app.core.security import create_access_token, get_password_hash
from app.db.models import User
from app.db.session import SessionLocal


def operator_headers(role="Clinician", is_demo_user=False):
    db = SessionLocal()
    username = f"operator_{secrets.token_hex(4)}@carepolicyguard.med"
    user = User(
        username=username,
        email=username,
        hashed_password=get_password_hash(secrets.token_urlsafe(16)),
        role=role,
        is_active=True,
        is_demo_user=is_demo_user,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token(
        {"sub": username, "role": role, "uid": user.id},
        expires_delta=timedelta(minutes=30),
    )
    db.close()
    return {"Authorization": f"Bearer {token}"}
