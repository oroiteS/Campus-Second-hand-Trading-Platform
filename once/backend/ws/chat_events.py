from flask import request
from flask_socketio import join_room
from extensions import socketio, db
from models import User, Conversation, Message
from services.sensitive_word_service import sensitive
from utils.times import utcnow

_sid_users = {}


def register(sio):
    sio = socketio

    def _current_user(auth_header):
        try:
            token = (auth_header or "").replace("Bearer ", "")
            from flask_jwt_extended import decode_token
            decoded = decode_token(token)
            uid = decoded.get("sub")
            return User.query.get(int(uid)) if uid else None
        except Exception:
            return None

    @sio.on("connect", namespace="/ws/chat")
    def chat_connect(auth):
        user = _current_user(auth.get("token") if isinstance(auth, dict) else None)
        if user is None or user.account_status == "禁用":
            return False
        _sid_users[request.sid] = user.id
        sio.emit("connected", {"user_id": user.id}, to=request.sid, namespace="/ws/chat")
        return True

    @sio.on("disconnect", namespace="/ws/chat")
    def chat_disconnect():
        _sid_users.pop(request.sid, None)

    @sio.on("join", namespace="/ws/chat")
    def chat_join(data):
        conv_id = (data or {}).get("conversation_id")
        user_id = _sid_users.get(request.sid)
        if user_id is None or conv_id is None:
            return
        conv = Conversation.query.get(conv_id)
        if conv and user_id in (conv.user_a_id, conv.user_b_id):
            join_room(f"conv_{conv_id}")

    @sio.on("message:send", namespace="/ws/chat")
    def chat_send(data):
        user_id = _sid_users.get(request.sid)
        user = User.query.get(user_id) if user_id is not None else None
        if user is None:
            return {"ok": False, "reason": "unauthorized"}
        conv_id = data.get("conversation_id")
        content = data.get("content", "")
        conv = Conversation.query.get(conv_id)
        if conv is None or user.id not in (conv.user_a_id, conv.user_b_id):
            return {"ok": False, "reason": "forbidden"}
        if not content or len(content) > 500:
            return {"ok": False, "reason": "invalid_length"}
        hit = sensitive.check(content, category="chat")
        if hit["blocked"]:
            return {"ok": False, "reason": "sensitive_word"}
        peer_id = conv.user_b_id if conv.user_a_id == user.id else conv.user_a_id
        peer = User.query.get(peer_id)
        if peer and peer.account_status == "禁用":
            return {"ok": False, "reason": "peer_banned"}
        msg = Message(conversation_id=conv_id, sender_id=user.id, content=content)
        db.session.add(msg)
        conv.last_message_at = utcnow()
        db.session.commit()
        payload = {"conversation_id": conv_id, "message": {
            "id": msg.id, "sender_id": msg.sender_id, "content": msg.content,
            "sent_at": msg.sent_at.isoformat() if msg.sent_at else None, "is_read": msg.is_read}}
        warns = sensitive.warn(content)
        if warns:
            payload["risk"] = {"warning": True, "tips": "请勿脱离平台担保交易，谨防被骗"}
        sio.emit("message:new", payload, room=f"conv_{conv_id}", namespace="/ws/chat")
        sio.emit("unread:update", {"conversation_id": conv_id}, room=f"user_{peer_id}", namespace="/ws/notify")
        return {"ok": True, "message": payload["message"]}