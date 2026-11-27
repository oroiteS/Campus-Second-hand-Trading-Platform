from flask import request
from flask_socketio import join_room
from extensions import socketio
from models import User, Notification

_notify_users = {}


def register(sio):
    def _current_user(auth):
        try:
            token = (auth or {}).get("token", "")
            token = token.replace("Bearer ", "")
            from flask_jwt_extended import decode_token
            decoded = decode_token(token)
            uid = decoded.get("sub")
            return User.query.get(int(uid)) if uid else None
        except Exception:
            return None

    @sio.on("connect", namespace="/ws/notify")
    def notify_connect(auth):
        user = _current_user(auth)
        if user is None:
            return False
        _notify_users[request.sid] = user.id
        join_room(f"user_{user.id}")
        unread = Notification.query.filter_by(user_id=user.id, is_read=False).count()
        sio.emit("unread:update", {"unread_count": unread}, to=request.sid, namespace="/ws/notify")
        return True

    @sio.on("disconnect", namespace="/ws/notify")
    def notify_disconnect():
        _notify_users.pop(request.sid, None)