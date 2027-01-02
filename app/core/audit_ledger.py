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

    On failure the session is rolled back and None returned. Only for
    non-critical events (evaluation creation, exports, appeal drafts):
    critical events (CRITICAL_EVENT_TYPES) must go through
    record_audit_event_transactional so the state change and its audit
    event commit or roll back together.
    """
    if db is None:
        return None
    if event_type in CRITICAL_EVENT_TYPES:
        logger.warning(
            "critical audit event %s written via safe (non-atomic) path",
            event_type)
    try:
        return record_audit_event(db, event_type, **kwargs)
    except Exception:  # ledger must never break the action
        logger.exception("audit ledger write failed for %s", event_type)
        try:
            db.rollback()
        except Exception:
            logger.exception("audit ledger rollback failed")
        return None

CRITICAL_EVENT_TYPES = frozenset({
    "CLINICIAN_SIGN_OFF", "SIMULATED_SIGN_OFF", "CLINICIAN_OVERRIDE",
    "SUBMISSION_RECORDED_NOT_SENT", "RECORD_DELETED",
    "RECORD_ERASED_TOMBSTONE", "AUDIT_LOGS_PURGED",
    "CLINICAL_ADDENDUM_APPLIED", "HUMAN_ASSESSMENT_RECORDED",
})

def record_audit_event_transactional(db, event_type, **kwargs):
    """Add a critical event to the caller's transaction (no commit).

    The event is flushed (inserted within the open transaction) so an
    insert failure surfaces here, before commit; the caller then commits
    state change + event together, or rolls both back on any failure, so
    a critical action never succeeds without its audit event and an
    audit event never survives a rolled-back state change. Raises on
    failure (never safe-swallowed).
    """
    kwargs["commit"] = False
    ev = record_audit_event(db, event_type, **kwargs)
    db.flush()
    return ev
