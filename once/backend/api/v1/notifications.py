from flask import Blueprint, request
from extensions import db
from models import Notification
from middlewares.auth import jwt_required, get_current_user
from utils.response import success

bp = Blueprint("notifications", __name__, url_prefix="/api/v1/notifications")


@bp.get("")
@jwt_required()
def list_notifications():
    user = get_current_user()
    unread_only = request.args.get("unread_only", "false").lower() == "true"
    page = request.args.get("page", 1, type=int)
    size = request.args.get("size", 20, type=int)
    q = Notification.query.filter_by(user_id=user.id)
    if unread_only:
        q = q.filter_by(is_read=False)
    q = q.order_by(Notification.id.desc())
    total = q.count()
    items = q.offset((page - 1) * size).limit(size).all()
    unread_count = Notification.query.filter_by(user_id=user.id, is_read=False).count()
    return success({
        "items": [{"id": n.id, "type": n.type, "title": n.title, "content": n.content,
                   "is_read": n.is_read, "created_at": n.created_at.isoformat() if n.created_at else None} for n in items],
        "unread_count": unread_count, "total": total, "page": page, "size": size,
    })


@bp.post("/read")
@jwt_required()
def mark_read():
    user = get_current_user()
    body = request.get_json() or {}
    ids = body.get("ids")
    if ids:
        Notification.query.filter(Notification.user_id == user.id, Notification.id.in_(ids), Notification.is_read == False).update({"is_read": True})
    else:
        Notification.query.filter_by(user_id=user.id, is_read=False).update({"is_read": True})
    db.session.commit()
    unread_count = Notification.query.filter_by(user_id=user.id, is_read=False).count()
    return success({"unread_count": unread_count})