"""Socket.IO 事件层（b4be）：握手校验链 / 自动 join / 收发 / 已读 / 在线推送。

事件处理器视同 routes 层（backend/00「分层与依赖方向」）：解析事件载荷 →
调 service（conversation_service / presence_service）→ 组装推送；持久化与
业务规则全部在 services。事件名 / 载荷 / 校验链逐字对齐
``docs/api/websocket-事件.md`` v0.2.0 §5.1–5.4。

- **WS 不走 ``app.errorhandler``**：逐 handler try/except 转 ``message:error``
  （``code``/``message`` 与 REST 复用矩阵逐字一致；未预期异常兜底 9005，
  只断当前连接不崩进程）——含 connect 建立段（清半建立状态后 9005 回执
  并拒连）与 disconnect（连接已断无回执通道，仅结构化日志）；
- **握手校验链顺序**（§5.1）：JWT(1001/1002/1003) → banned(2006) →
  role=student(9003) → approved(1004)；拒绝连接 ``ConnectionRefusedError``
  → 客户端 ``connect_error`` 载荷 ``{code, message}``；
- **sid→user_id 映射**连接期缓存（连接对象登记，disconnect 清除），事件期
  信任 sid 绑定身份，每事件不重复解码 JWT（§链.5）；
- **房间模型**（§5.4）：connect 成功自动 join 该用户全部会话房间（一次
  查询）；``conversation:join`` 保留且幂等 no-op；``message:new`` 只达会话
  房间、``message:ack`` 只达发送者本人 sid；会话创建/复用成功后由 service
  挂钩补挂双方在线连接进新房间（F1：快照盲区收口，纯房间成员管理）；
- **presence 推送定稿口径**：emit 点恰为 connect / disconnect 各一次，
  在线键过期不做服务端主动推送（v0.2.0 定稿，加严即契约变更）。
"""

import logging

from flask import request
from flask_jwt_extended import decode_token
from jwt import ExpiredSignatureError, InvalidTokenError

from src.common import redis_client
from src.common.auth import scoped_key
from src.common.errors import ApiError, ErrorCode
from src.model import User, db
from src.services import conversation_service, presence_service

logger = logging.getLogger(__name__)


# 房间名（§5.4）：conv:{conversation_id}
def _room(conversation_id: int) -> str:
    return f"conv:{conversation_id}"


# sid → 连接上下文：{user_id, conversation_ids}；connect 登记 / disconnect
# 清除。事件期经 request.sid 取身份，不重复解码 JWT（§链.5）。
_SID_CTX: dict[str, dict] = {}


def _fields_error(fields: dict[str, str]) -> ApiError:
    return ApiError(ErrorCode.VALIDATION_ERROR, data={"fields": fields})


def _jti_revoked(jti: str | None) -> bool:
    """jti 黑名单检查；Redis 故障 fail-open 放行（与 REST 同款降级口径）。"""
    if not jti:
        return False
    try:
        # 经模块属性调用（便于测试替换 get_redis 桩，auth.py 同款）
        return bool(redis_client.get_redis().exists(scoped_key("auth:blacklist", jti)))
    except Exception:  # noqa: BLE001 - fail-open：可用性优先
        logger.warning("WS 握手黑名单查询失败，fail-open 放行 jti=%s", jti)
        return False


def _refuse(error: ErrorCode, message: str | None = None) -> None:
    """握手失败统一出口：on_connect 捕获后转 ``ConnectionRefusedError``。

    客户端收到 ``connect_error``，``err.data`` 形如 ``{code, message}``
    （websocket-事件.md §连接规范）；message 缺省取错误码表默认文案
    （与 REST 同码同文案口径）。
    """
    raise ApiError(error, message)


def _handshake_user(auth_data) -> User:
    """四步握手校验链（§5.1 顺序）；全过返回查库用户。"""
    token = auth_data.get("token") if isinstance(auth_data, dict) else None
    if not isinstance(token, str) or not token:
        _refuse(ErrorCode.TOKEN_INVALID)  # 1001
    try:
        decoded = decode_token(token)
    except ExpiredSignatureError:
        _refuse(ErrorCode.TOKEN_EXPIRED)  # 1002
    except InvalidTokenError:
        _refuse(ErrorCode.TOKEN_INVALID)  # 1001
    if _jti_revoked(decoded.get("jti")):
        _refuse(ErrorCode.TOKEN_REVOKED)  # 1003
    identity = decoded.get("sub")
    try:
        user_id = int(identity)
    except (TypeError, ValueError):
        _refuse(ErrorCode.TOKEN_INVALID)
    user = db.session.get(User, user_id)
    if user is None:
        _refuse(ErrorCode.TOKEN_INVALID)
    if user.status != "active":
        _refuse(ErrorCode.ACCOUNT_BANNED)  # 2006
    if user.role != "student":
        # 管理员无聊天能力（与 REST conversations 接口 9003 同族口径）
        _refuse(ErrorCode.CONFLICT, "管理员无聊天能力，不能建立聊天连接")
    if user.auth_status != "approved":
        _refuse(ErrorCode.CAMPUS_VERIFICATION_REQUIRED)  # 1004
    return user


def _user_of_sid() -> User:
    """事件期身份：sid→ctx 缓存取 user_id 后查库（会话对象随事件取）。"""
    ctx = _SID_CTX.get(request.sid)
    if ctx is None:
        raise ApiError(ErrorCode.TOKEN_INVALID, message="连接未认证")
    user = db.session.get(User, ctx["user_id"])
    if user is None:
        raise ApiError(ErrorCode.TOKEN_INVALID, message="连接未认证")
    return user


def _emit_error(socketio, err: ApiError, *, client_msg_id=None, conversation_id=None) -> None:
    """message:error 回执（仅发触发者本人；可选定位字段可定位时携带）。"""
    payload: dict = {"code": err.error.code, "message": err.message}
    if isinstance(client_msg_id, str):
        payload["client_msg_id"] = client_msg_id
    if isinstance(conversation_id, int):
        payload["conversation_id"] = conversation_id
    socketio.emit("message:error", payload, to=request.sid)


def _int_or_none(value: object) -> int | None:
    """载荷整数字段解析：非整数（含 bool）返回 None 由调用方报 9001。"""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def attach_room_to_online_sids(conversation_id: int, user_ids) -> int:
    """把 user_ids 的当前活跃连接服务端 join 进房间 ``conv:{id}``（F1）。

    connect 自动 join 是**时点快照**：之后新建的会话，在线对端的既有连接
    不在房间内，``message:new`` emit 到房间将无人收（b4 联调 F1，恰为
    「联系卖家 → 首条消息」主场景）。本函数在会话创建/复用成功后由
    service 层挂钩子调用（``conversation_service.register_room_attacher``，
    routes → services 方向合法），把双方当前在线连接补挂进新房间：

    - **幂等**：房间成员是集合，重复 join / 补挂既有会话房间均为 no-op；
    - **离线对端**：本函数只处理在线连接；离线场景由其下次 connect 的
      自动 join 覆盖（on_connect 每次重查 ``conversation_ids_of``，不回退）；
    - **取舍**：直接遍历 ``_SID_CTX``（O(n)，课程量级 <100 连接/进程，
      且补挂只发生在低频的会话创建路径），不另维护 user→sids 反向表——
      单一事实源，避免 connect/disconnect/建立段异常三处再同步一份状态；
    - 同步把新会话登记进 ctx 的 ``conversation_ids``（与 conversation:join
      同款）：disconnect 的 presence:false 按该清单逐房间推送，保证对端
      收到新会话的离线通知。

    返回实际补挂的连接数（测试断言用，对推送行为无影响）。
    """
    from flask_socketio import join_room

    room = _room(conversation_id)
    wanted = set(user_ids)
    joined = 0
    # list() 拷贝：遍历中只改 ctx 内 list，不改 _SID_CTX 本身（防御性）
    for sid, ctx in list(_SID_CTX.items()):
        if ctx["user_id"] not in wanted:
            continue
        # 显式 sid + 默认命名空间（handler 均注册在 "/"）：不依赖请求上下文
        join_room(room, sid=sid, namespace="/")
        if conversation_id not in ctx["conversation_ids"]:
            ctx["conversation_ids"].append(conversation_id)
        joined += 1
    return joined


def register_socketio_handlers(socketio) -> None:
    """注册聊天域全部 Socket.IO 事件 handler（router 接线一行调用）。

    幂等性依赖 python-socketio 同名事件覆盖语义（多次 ``create_app`` 的
    测试场景安全）。
    """
    from flask_socketio import join_room

    # F1：把房间补挂实现注册给 service 层（依赖倒置：routes → services
    # 合法方向）。此后 conversation_service.get_or_create 的创建/复用出口
    # 统一触发双方在线连接补挂，REST 与未来任何 WS 创建路径无差别生效。
    conversation_service.register_room_attacher(attach_room_to_online_sids)

    # ---- connect：握手校验链 + 自动 join + presence:true ----
    @socketio.on("connect")
    def on_connect(auth_data=None):
        try:
            user = _handshake_user(auth_data)
        except ApiError as err:
            # 校验链任一步失败（_refuse 统一出口）→ 拒连：connect_error
            # 载荷 {code, message}（err.message + err.data 同步携带）
            from flask_socketio import ConnectionRefusedError

            raise ConnectionRefusedError(
                err.message, {"code": err.error.code, "message": err.message}
            ) from None
        try:
            # 无请求上下文（无 g.school_id），school 口径由已验身 user 显式传入
            join_ids = conversation_service.conversation_ids_of(user.id, user.school_id)
            for cid in join_ids:
                join_room(_room(cid))
            _SID_CTX[request.sid] = {"user_id": user.id, "conversation_ids": join_ids}
            presence_service.on_connect(user.id)
            # presence 推送定稿口径：emit 点恰为 connect/disconnect 各一次
            for cid in join_ids:
                socketio.emit(
                    "presence:update",
                    {"user_id": user.id, "online": True},
                    to=_room(cid),
                )
        except Exception:  # noqa: BLE001 - 未预期异常：清半建立状态 + 拒连不崩进程
            # python-socketio 已在触发 connect handler 前登记 sid（回执可达
            # 本人）；拒连路径直接 manager.disconnect、不再触发 disconnect
            # handler，故半建立的 sid 映射须在此自清（S-1）
            logger.exception("connect 建立段异常 sid=%s", request.sid)
            _SID_CTX.pop(request.sid, None)
            fallback = ApiError(ErrorCode.INTERNAL_ERROR)
            _emit_error(socketio, fallback)
            from flask_socketio import ConnectionRefusedError

            raise ConnectionRefusedError(
                fallback.message,
                {"code": fallback.error.code, "message": fallback.message},
            ) from None
        return True

    # ---- disconnect：在线键 DEL + presence:false（各房间一次）----
    @socketio.on("disconnect")
    def on_disconnect():
        try:
            ctx = _SID_CTX.pop(request.sid, None)
            if ctx is None:
                return
            presence_service.on_disconnect(ctx["user_id"])
            for cid in ctx["conversation_ids"]:
                socketio.emit(
                    "presence:update",
                    {"user_id": ctx["user_id"], "online": False},
                    to=_room(cid),
                )
        except Exception:  # noqa: BLE001 - 连接已断无回执通道，仅结构化留痕
            logger.exception("disconnect 清理异常 sid=%s", request.sid)

    # ---- conversation:join：check_membership → join_room；幂等 no-op ----
    @socketio.on("conversation:join")
    def on_conversation_join(payload):
        raw = payload if isinstance(payload, dict) else {}
        cid = _int_or_none(raw.get("conversation_id"))
        try:
            try:
                if cid is None:
                    raise _fields_error({"conversation_id": "会话 id 必须为整数"})
                conversation_service.check_membership(_user_of_sid(), cid)
            except ApiError as err:
                _emit_error(socketio, err, conversation_id=cid)
                return
            join_room(_room(cid))
            # 新会话（连接后创建）进房登记，保证 disconnect 时 presence
            # 推送覆盖（重复 join 幂等无害，集合去重）
            ctx = _SID_CTX.get(request.sid)
            if ctx is not None and cid not in ctx["conversation_ids"]:
                ctx["conversation_ids"].append(cid)
        except Exception:  # noqa: BLE001 - 未预期异常只断当前事件，不崩进程
            logger.exception("conversation:join 处理异常 sid=%s", request.sid)
            _emit_error(
                socketio,
                ApiError(ErrorCode.INTERNAL_ERROR),
                conversation_id=cid,
            )

    # ---- message:send：校验链 → send_message（权威序）→ new/ack 路由 ----
    @socketio.on("message:send")
    def on_message_send(payload):
        raw = payload if isinstance(payload, dict) else {}
        client_msg_id = raw.get("client_msg_id")
        cid = _int_or_none(raw.get("conversation_id"))
        try:
            try:
                if cid is None:
                    raise _fields_error({"conversation_id": "会话 id 必须为整数"})
                # 字段四分支（9001）与 image 归属校验在 send_message 内；
                # 成双方校验（9002）亦在其内先于字段校验（§链.5 顺序）
                result = conversation_service.send_message(
                    _user_of_sid().id, cid, raw
                )
            except ApiError as err:
                _emit_error(
                    socketio, err, client_msg_id=client_msg_id, conversation_id=cid
                )
                return
            message = result["message"]
            # 先 message:new（会话房间 = 对端）后 message:ack（发送者本人 sid），
            # 对端不早于发送者收到（§链.6 权威序）
            socketio.emit(
                "message:new",
                {
                    "conversation_id": message["conversation_id"],
                    "message_id": message["id"],
                    "sender_id": message["sender_id"],
                    "content": message["content"],
                    "content_type": message["content_type"],
                    "image": message["image"],
                    "created_at": message["created_at"],
                },
                to=_room(cid),
            )
            socketio.emit(
                "message:ack",
                {
                    "client_msg_id": result["client_msg_id"],
                    "message_id": message["id"],
                    "conversation_id": message["conversation_id"],
                    "created_at": message["created_at"],
                },
                to=request.sid,
            )
        except Exception:  # noqa: BLE001 - 未预期异常只断当前事件，不崩进程
            logger.exception("message:send 处理异常 sid=%s", request.sid)
            _emit_error(
                socketio,
                ApiError(ErrorCode.INTERNAL_ERROR),
                client_msg_id=client_msg_id,
                conversation_id=cid,
            )

    # ---- message:read：mark_read（事务 + Redis 清零）→ conversation:read ----
    @socketio.on("message:read")
    def on_message_read(payload):
        raw = payload if isinstance(payload, dict) else {}
        cid = _int_or_none(raw.get("conversation_id"))
        try:
            try:
                if cid is None:
                    raise _fields_error({"conversation_id": "会话 id 必须为整数"})
                user = _user_of_sid()
                data, conversation = conversation_service.mark_read(user, cid, raw)
            except ApiError as err:
                _emit_error(socketio, err, conversation_id=cid)
                return
            socketio.emit(
                "conversation:read",
                {
                    "conversation_id": conversation.id,
                    "reader_id": user.id,
                    "last_read_message_id": data["last_read_message_id"],
                    "read_at": data["read_at"],
                },
                to=_room(conversation.id),
            )
        except Exception:  # noqa: BLE001 - 未预期异常只断当前事件，不崩进程
            logger.exception("message:read 处理异常 sid=%s", request.sid)
            _emit_error(socketio, ApiError(ErrorCode.INTERNAL_ERROR), conversation_id=cid)
