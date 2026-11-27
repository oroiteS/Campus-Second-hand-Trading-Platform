from flask import request
from extensions import socketio
from models import User, Notification, Conversation, Message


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
        request.notify_user = user.id
        sio.enter_room(request.sid, f"user_{user.id}", namespace="/ws/notify")
        unread = Notification.query.filter_by(user_id=user.id, is_read=False).count()
        sio.emit("unread:update", {"unread_count": unread}, to=request.sid, namespace="/ws/notify")
        return True