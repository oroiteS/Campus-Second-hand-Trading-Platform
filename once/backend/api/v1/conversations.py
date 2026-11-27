from flask import Blueprint, request
from utils.times import utcnow
from extensions import db
from models import Conversation, Message, User, Product, WantBuy
from middlewares.auth import jwt_required, get_current_user
from services.sensitive_word_service import sensitive
from utils.errors import ERR_FORBIDDEN, ERR_NOT_FOUND, ERR_SENSITIVE_WORD, ERR_PEER_BANNED, ERR_VALIDATION
from utils.response import success
from schemas import MessageSendSchema

bp = Blueprint("conversations", __name__, url_prefix="/api/v1/conversations")


def _pair(a, b):
    return (a, b) if a < b else (b, a)


@bp.post("")
@jwt_required()
def create():
    user = get_current_user()
    data = request.get_json() or {}
    product_id = data.get("product_id")
    wantbuy_id = data.get("wantbuy_id")
    peer_user_id = data.get("peer_user_id")

    if not peer_user_id:
        if product_id:
            product = Product.query.get(product_id)
            if product is None:
                raise ERR_NOT_FOUND("商品不存在")
            peer_user_id = product.seller_id
        elif wantbuy_id:
            wb = WantBuy.query.get(wantbuy_id)
            if wb is None:
                raise ERR_NOT_FOUND("求购不存在")
            peer_user_id = wb.user_id
        else:
            raise ERR_VALIDATION({"peer_user_id": "必须指定会话对象"})

    if peer_user_id == user.id:
        raise ERR_FORBIDDEN("不能与自己聊天")
    a, b = _pair(user.id, peer_user_id)
    conv = None
    if product_id:
        conv = Conversation.query.filter_by(user_a_id=a, user_b_id=b, product_id=product_id).first()
    elif wantbuy_id:
        conv = Conversation.query.filter_by(user_a_id=a, user_b_id=b, wantbuy_id=wantbuy_id).first()
    if conv:
        return success({"conversation_id": conv.id, "reused": True})
    conv = Conversation(user_a_id=a, user_b_id=b, product_id=product_id, wantbuy_id=wantbuy_id)
    db.session.add(conv)
    db.session.commit()
    return success({"conversation_id": conv.id, "reused": False}, 201)


@bp.get("")
@jwt_required()
def list_conversations():
    user = get_current_user()
    convs = Conversation.query.filter(
        ((Conversation.user_a_id == user.id) | (Conversation.user_b_id == user.id))
    ).order_by(Conversation.last_message_at.desc().nullslast()).all()
    items = []
    for conv in convs:
        peer_id = conv.user_b_id if conv.user_a_id == user.id else conv.user_a_id
        peer = User.query.get(peer_id)
        unread = Message.query.filter_by(conversation_id=conv.id, is_read=False).filter(Message.sender_id != user.id).count()
        last_msg = Message.query.filter_by(conversation_id=conv.id).order_by(Message.id.desc()).first()
        related = None
        if conv.product_id:
            p = Product.query.get(conv.product_id)
            related = {"type": "product", "id": p.id, "title": p.title} if p else None
        elif conv.wantbuy_id:
            w = WantBuy.query.get(conv.wantbuy_id)
            related = {"type": "wantbuy", "id": w.id, "title": w.title} if w else None
        items.append({
            "id": conv.id,
            "peer": {"id": peer.id, "nickname": peer.nickname, "avatar": peer.avatar_url} if peer else None,
            "last_message": {
                "content_summary": (last_msg.content[:50] + "…") if last_msg and len(last_msg.content) > 50 else (last_msg.content if last_msg else None),
                "sent_at": last_msg.sent_at.isoformat() if last_msg and last_msg.sent_at else None,
                "sender_id": last_msg.sender_id if last_msg else None,
            },
            "unread_count": unread,
            "related": related,
            "created_at": conv.created_at.isoformat() if conv.created_at else None,
        })
    return success({"items": items, "total": len(items)})


def _check_member(user, conv):
    if user.id not in (conv.user_a_id, conv.user_b_id):
        raise ERR_FORBIDDEN("非会话成员无权访问")


@bp.get("/<int:conv_id>/messages")
@jwt_required()
def messages(conv_id):
    user = get_current_user()
    conv = Conversation.query.get(conv_id)
    if conv is None:
        raise ERR_NOT_FOUND("会话不存在")
    _check_member(user, conv)
    before_id = request.args.get("before_id", type=int)
    limit = min(request.args.get("limit", 50, type=int), 100)
    q = Message.query.filter_by(conversation_id=conv_id)
    if before_id:
        q = q.filter(Message.id < before_id)
    q = q.order_by(Message.id.desc()).limit(limit + 1)
    rows = q.all()
    has_more = len(rows) > limit
    rows = rows[:limit]
    rows.reverse()
    Message.query.filter_by(conversation_id=conv_id, is_read=False).filter(Message.sender_id != user.id).update({"is_read": True})
    db.session.commit()
    return success({
        "items": [{"id": m.id, "sender_id": m.sender_id, "content": m.content,
                   "sent_at": m.sent_at.isoformat() if m.sent_at else None, "is_read": m.is_read} for m in rows],
        "has_more": has_more,
    })


@bp.post("/<int:conv_id>/messages")
@jwt_required()
def send(conv_id):
    user = get_current_user()
    conv = Conversation.query.get(conv_id)
    if conv is None:
        raise ERR_NOT_FOUND("会话不存在")
    _check_member(user, conv)
    data = MessageSendSchema().load(request.get_json())
    content = data["content"]
    peer_id = conv.user_b_id if conv.user_a_id == user.id else conv.user_a_id
    peer = User.query.get(peer_id)
    if peer and peer.account_status == "禁用":
        raise ERR_PEER_BANNED()
    hit = sensitive.check(content, category="chat")
    if hit["blocked"]:
        raise ERR_SENSITIVE_WORD()
    warns = sensitive.warn(content)
    msg = Message(conversation_id=conv_id, sender_id=user.id, content=content)
    db.session.add(msg)
    conv.last_message_at = utcnow()
    db.session.commit()
    payload = {"message": {"id": msg.id, "sender_id": msg.sender_id, "content": msg.content,
                           "sent_at": msg.sent_at.isoformat() if msg.sent_at else None, "is_read": msg.is_read}}
    if warns:
        payload["risk"] = {"warning": True, "tips": "请勿脱离平台担保交易，谨防被骗"}
    try:
        from extensions import socketio
        socketio.emit("message:new", {"conversation_id": conv_id, "message": payload["message"]},
                      room=f"conv_{conv_id}", namespace="/ws/chat")
        socketio.emit("unread:update", {"conversation_id": conv_id}, room=f"user_{peer_id}", namespace="/ws/notify")
    except Exception:
        pass
    return success(payload, 201)


@bp.post("/<int:conv_id>/read")
@jwt_required()
def mark_read(conv_id):
    user = get_current_user()
    conv = Conversation.query.get(conv_id)
    if conv is None:
        raise ERR_NOT_FOUND("会话不存在")
    _check_member(user, conv)
    Message.query.filter_by(conversation_id=conv_id, is_read=False).filter(Message.sender_id != user.id).update({"is_read": True})
    db.session.commit()
    return success({"result": "ok"})