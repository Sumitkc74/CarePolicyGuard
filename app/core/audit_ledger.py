"""Append-only audit event ledger writer (insert-only)."""
import logging
import uuid

logger = logging.getLogger(__name__)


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


def record_audit_event_safe(db, event_type, **kwargs):
    """Ledger write that never breaks the user action it records.

    On failure the session is rolled back and None returned; the event
    types wired through here are evaluation creation, addendum,
    override, assessment, exports, erasure and simulated submission.
    """
    if db is None:
        return None
    try:
        return record_audit_event(db, event_type, **kwargs)
    except Exception:  # ledger must never break the action
        logger.exception("audit ledger write failed for %s", event_type)
        try:
            db.rollback()
        except Exception:
            logger.exception("audit ledger rollback failed")
        return None
