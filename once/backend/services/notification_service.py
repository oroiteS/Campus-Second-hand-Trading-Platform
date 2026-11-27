from extensions import db, socketio
from models import Notification


def notify(user_id, type_, title, content):
    record = Notification(user_id=user_id, type=type_, title=title, content=content)
    db.session.add(record)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    _push(user_id, record)
    return record


def _push(user_id, record):
    try:
        socketio.emit(
            "notification:new",
            {
                "id": record.id,
                "type": record.type,
                "title": record.title,
                "content": record.content,
                "is_read": record.is_read,
                "created_at": record.created_at.isoformat() if record.created_at else None,
            },
            room=f"user_{user_id}",
            namespace="/ws/notify",
        )
        socketio.emit(
            "unread:update",
            {"unread_count": Notification.query.filter_by(user_id=user_id, is_read=False).count()},
            room=f"user_{user_id}",
            namespace="/ws/notify",
        )
    except Exception:
        pass