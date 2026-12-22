"""Seed the hosted synthetic-demo clinician only.

Usage (password via env, never hardcoded):
    DEMO_CLINICIAN_PASSWORD=... python scripts/seed_hosted_demo.py

Idempotent. Creates/updates only `demo.clinician` (Clinician role,
no MFA). Startup also seeds it automatically in hosted-demo mode.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.seed import seed_hosted_demo_clinician, seed_policies
from app.db.session import SessionLocal


def main() -> int:
    db = SessionLocal()
    try:
        seed_policies(db)
        seed_hosted_demo_clinician(db)
        print("Seeded demo.clinician (Clinician, synthetic demo only).")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
