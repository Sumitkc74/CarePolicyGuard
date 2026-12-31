"""Append-only audit event ledger writer (insert-only)."""
import uuid


def record_audit_event(db, event_type, case_id=None, patient_id_masked=None,
                       actor=None, details=None, audit_hash=None, commit=True):
    from app.db.models import AuditEvent
    ev = AuditEvent(
        event_id=f"EVT-{uuid.uuid4().hex[:16]}",
        case_id=case_id, patient_id_masked=patient_id_masked,
        event_type=event_type,
        actor_user_id=getattr(actor, "id", None),
        actor_role=getattr(actor, "role", None),
        details=details, audit_hash=audit_hash)
    db.add(ev)
    if commit:
        db.commit()
    return ev
