"""In-app notification queries, scoped to the owning user only."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.models import InAppNotification


def list_user_notifications(db: Session, user_id: int, limit: int = 50):
    """Newest notifications for one user; never another user's."""
    return (
        db.query(InAppNotification)
        .filter(InAppNotification.user_id == user_id)
        .order_by(InAppNotification.created_at.desc())
        .limit(limit)
        .all()
    )


def mark_notification_read(db: Session, user_id: int, notif_id: int):
    """Mark one of the user's notifications read; None if not theirs/missing."""
    notif = (
        db.query(InAppNotification)
        .filter(InAppNotification.id == notif_id, InAppNotification.user_id == user_id)
        .first()
    )
    if not notif:
        return None
    notif.is_read = True
    db.commit()
    return notif
