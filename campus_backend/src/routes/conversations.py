"""会话域路由（tag: conversations，b4be）：列表 / 创建复用 / 历史消息 / 已读上报。

只做：解析/校验请求 → 调 service → 组装 envelope；校验链、事务与 Redis
口径全部在 conversation_service（本层不写 db.session）。全部接口 verified
（学生；管理员触发由 service 统一 9003）。已读上报成功后向会话房间 emit
S→C ``conversation:read``（与 WS ``message:read`` 路径行为一致，§链.4）。
"""

from flask import Blueprint, g, request

from src.common import responses
from src.common.auth import verified_required
from src.common.errors import ApiError, ErrorCode
from src.common.pagination import parse_pagination
from src.common.socketio import socketio
from src.services import conversation_service

bp = Blueprint("conversations", __name__)


def _json_payload(optional: bool = False) -> dict:
    """解析 JSON 请求体；缺失/非对象统一 9001（``optional=True`` 允许缺省）。"""
    payload = request.get_json(silent=True)
    if payload is None and optional:
        return {}
    if not isinstance(payload, dict):
        raise ApiError(
            ErrorCode.VALIDATION_ERROR,
            data={"fields": {"body": "请求体必须为 JSON 对象"}},
        )
    return payload


@bp.get("")
@verified_required
def list_conversations():
    """GET /api/conversations —— 会话列表（最后消息倒序，空会话恒排最后）。"""
    pagination = parse_pagination()
    return responses.success(
        conversation_service.list_conversations(
            g.current_user, pagination.page, pagination.page_size
        )
    )


@bp.post("")
@verified_required
def create_conversation():
    """POST /api/conversations —— 创建或复用会话（幂等，FR-CHT-03）。"""
    return responses.success(
        conversation_service.get_or_create(g.current_user, _json_payload())
    )


@bp.get("/<int:conversation_id>/messages")
@verified_required
def list_messages(conversation_id: int):
    """GET /api/conversations/{id}/messages —— 历史消息分页（新→旧，仅双方）。"""
    pagination = parse_pagination()
    return responses.success(
        conversation_service.list_messages(
            g.current_user, conversation_id, pagination.page, pagination.page_size
        )
    )


@bp.post("/<int:conversation_id>/read")
@verified_required
def mark_read(conversation_id: int):
    """POST /api/conversations/{id}/read —— 上报已读（幂等；emit conversation:read）。

    REST 响应只输出契约 MarkReadData 三字段（``read_at`` 是 service 返回的
    emit 素材，不进 REST 响应体）。
    """
    data, conversation = conversation_service.mark_read(
        g.current_user, conversation_id, _json_payload(optional=True)
    )
    socketio.emit(
        "conversation:read",
        {
            "conversation_id": conversation.id,
            "reader_id": g.current_user.id,
            "last_read_message_id": data["last_read_message_id"],
            "read_at": data["read_at"],
        },
        to=f"conv:{conversation.id}",
    )
    return responses.success(
        {
            "conversation_id": data["conversation_id"],
            "unread_count": data["unread_count"],
            "last_read_message_id": data["last_read_message_id"],
        }
    )
