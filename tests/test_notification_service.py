"""Notification service: owner-scoped list/mark-read only."""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def _db():
    from app.db.models import Base, InAppNotification

    eng = create_engine("sqlite://")
    Base.metadata.create_all(eng)
    db = sessionmaker(bind=eng)()
    db.add_all([
        InAppNotification(user_id=1, case_id="C1", policy_id="P1", decision="APPROVED", title="mine", message="a"),
        InAppNotification(user_id=2, case_id="C2", policy_id="P1", decision="APPROVED", title="theirs", message="b"),
    ])
    db.commit()
    return db


def test_notifications_owner_scoped():
    from app.services.notification_service import list_user_notifications, mark_notification_read

    db = _db()
    mine = list_user_notifications(db, 1)
    assert [n.title for n in mine] == ["mine"]
    theirs_id = list_user_notifications(db, 2)[0].id
    assert mark_notification_read(db, 1, theirs_id) is None
    assert mark_notification_read(db, 1, mine[0].id).is_read is True
