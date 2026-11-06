"""Socket.IO 事件层（b4be + b5 第 10 步门控）：握手五步链 / 登记 join 串行
窗口 / 自动 join / 收发 / 已读 / 逐 SID 出站门控 / 在线推送。

事件处理器视同 routes 层（backend/00「分层与依赖方向」）：解析事件载荷 →
调 service（conversation_service / presence_service）→ 经门控模块逐 SID
投递；持久化与业务规则全部在 services。事件名 / 载荷 / 校验链逐字对齐
``docs/api/websocket-事件.md`` v0.3.0（含 §会话状态与下行门控）。

- **WS 不走 ``app.errorhandler``**：逐 handler try/except 转 ``message:error``
  （``code``/``message`` 与 REST 复用矩阵逐字一致；未预期异常兜底 9005，
  只断当前连接不崩进程）——含 connect 建立段（清半建立状态后 9005 回执
  并拒连）与 disconnect（连接已断无回执通道；受控 handler 只标记，结构化
  留痕由 reaper 收尾挂钩承担）；
- **握手五步链**（契约「连接与鉴权」，R9/裁定 4：status 先于 tv）：
  ① JWT 解码（1001/1002）→ jti 黑名单（1003）→ ② 用户行 ``FOR UPDATE``
  当前读复核 ``status=active``（2006）→ ③ 比较 JWT ``tv`` 与该行
  ``token_version``（1003）→ ④ ``role=student``（9003）→ ⑤
  ``auth_status=approved``（1004）；拒绝连接 ``ConnectionRefusedError``
  → 客户端 ``connect_error`` 载荷 ``{code, message}``；
- **sid→user 映射（唯一注册表）**：``common/socketio.SID_USER_REGISTRY``
  （＝ ``gate.sessions``，审查重点 9「无第二份注册表」）；connect 在
  **登记 join 串行窗口**内登记（持用户行锁：握手 ``FOR UPDATE`` 事务未
  提交期间完成 register + join 清单登记，ban/revoke 的关门 bump 只能排在
  窗口之后，commit 后扫描必能捕获窗口内登记的 SID——R5/B1 双向窗口闭合）；
  记录含 ``quarantined`` 标志（入站事件守卫单一查询点 ``is_quarantined``）
  与 ``conversation_ids``（收尾推送范围提示）；disconnect 后记录保留
  （世代记忆，ABA 不复活）；
- **全部出站逐 SID 门控**（R6/R7；契约 §会话状态与下行门控：禁止裸 room
  broadcast）：候选 = 权威双方用户 ID → 门控注册表活跃 SID（不以房间或
  join 集合为授权来源）；phase① 锁内快照 → 锁外独立 DB 权威 RC 当前读
  （``conversation_service.ws_conversation_authority`` / ``ws_self_authority``，
  D2 禁 FOR UPDATE；D3 失败/不确定一律拒绝、单次尝试无补发）→ phase③
  锁内逐 SID 重验 + 守卫 emit + post-emit fail-closed 检查。受众按事件
  契约：``message:new`` → 授权对端 SID；``message:ack``/``message:error``
  → 仅发起者本人 SID；``conversation:read`` → 授权对端 SID；
  ``presence:update`` → 会话双方全部活跃 SID（含本人，连接期房间语义）；
- **受控 disconnect handler（E1 G2/C1 纪律）**：仅 O(1) 无锁标记 + 入队；
  无 emit、无房间操作、无 DB/Redis IO——presence 下线推送与在线键清理由
  reaper 持锁转世代**之后**的收尾挂钩（``_on_sid_reaped``，锁外）完成；
- **房间模型（§失败、房间与时序）**：房间仅内部细节（``conv:{id}``），不
  作为投递或授权来源；connect 自动 join / ``conversation:join``（四态门控
  write 链）保留，``attach_room_to_online_sids`` 补挂同步登记注册表；
- **presence 推送定稿口径**：emit 点恰为 connect / 断开收尾各一次（逐会话
  逐 SID 门控），在线键过期不做服务端主动推送（加严即契约变更）。
"""

import logging

from flask import current_app, request
from flask_jwt_extended import decode_token
from jwt import ExpiredSignatureError, InvalidTokenError

from src.common import redis_client
from src.common.auth import scoped_key
from src.common.errors import ApiError, ErrorCode
from src.common.socketio import (
    SID_USER_REGISTRY,
    Delivery,
    gate,
    is_quarantined,
)
from src.model import User, db
from src.services import conversation_service, presence_service

logger = logging.getLogger(__name__)

# reaper 收尾线程无请求上下文所需的 app 引用：connect handler 内捕获
# （connect 自带 app 上下文）；测试多次 create_app 时随最新连接更新。
_APP_HOLDER: list = []


def _remember_app() -> None:
    """捕获当前 app（收尾线程投递用；幂等，重复 app 不覆盖）。"""
    app = current_app._get_current_object()
    if not _APP_HOLDER or _APP_HOLDER[0] is not app:
        _APP_HOLDER.clear()
        _APP_HOLDER.append(app)


def _app_of():
    return _APP_HOLDER[0] if _APP_HOLDER else None


# 房间名（§5.4）：conv:{conversation_id}——仅内部细节，不作投递/授权来源
def _room(conversation_id: int) -> str:
    return f"conv:{conversation_id}"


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
    """五步握手校验链（契约「连接与鉴权」①–⑤；status 先于 tv，R9/裁定 4）。

    ② 的用户行为 ``FOR UPDATE`` 当前读：与 ban/revoke（先锁同一行再关门）
    全序互斥——握手通过时其读必为最新提交态；ban 持行锁期间握手阻塞至
    commit 后读到 banned（2006），封死「读到 active → 关门 → 登记」窗口
    的事务半边（登记半边由串行窗口持锁至 register 完成闭合）。
    """
    token = auth_data.get("token") if isinstance(auth_data, dict) else None
    if not isinstance(token, str) or not token:
        _refuse(ErrorCode.TOKEN_INVALID)  # ① 1001
    try:
        decoded = decode_token(token)
    except ExpiredSignatureError:
        _refuse(ErrorCode.TOKEN_EXPIRED)  # ① 1002
    except InvalidTokenError:
        _refuse(ErrorCode.TOKEN_INVALID)  # ① 1001
    if _jti_revoked(decoded.get("jti")):
        _refuse(ErrorCode.TOKEN_REVOKED)  # ① 已注销/jti 黑名单 1003
    identity = decoded.get("sub")
    try:
        user_id = int(identity)
    except (TypeError, ValueError):
        _refuse(ErrorCode.TOKEN_INVALID)
    # ② 用户行 FOR UPDATE 当前读（SQLite 方言自动省略 FOR UPDATE，语义由
    # 锁后判定承担；真实 MySQL 行锁串行移交 int5）
    user = db.session.execute(
        db.select(User).where(User.id == user_id).with_for_update()
    ).scalar_one_or_none()
    if user is None:
        _refuse(ErrorCode.TOKEN_INVALID)
    if user.status != "active":
        _refuse(ErrorCode.ACCOUNT_BANNED)  # ② 2006（先 status——封禁 tv 必落后）
    if decoded.get("tv") != user.token_version:
        _refuse(ErrorCode.TOKEN_REVOKED)  # ③ 1003（后 tv）
    if user.role != "student":
        # ④ 管理员无聊天能力（与 REST conversations 接口 9003 同族口径）
        _refuse(ErrorCode.CONFLICT, "管理员无聊天能力，不能建立聊天连接")
    if user.auth_status != "approved":
        _refuse(ErrorCode.CAMPUS_VERIFICATION_REQUIRED)  # ⑤ 1004
    return user


def _user_of_sid() -> User:
    """事件期身份：注册表记录取 user_id 后查库；隔离/死亡记录一律拒绝
    （quarantine 事件守卫单一查询点 ``is_quarantined``，契约「已关闭或不
    具备接收条件的 SID 不因回执复活」）。"""
    rec = SID_USER_REGISTRY.get(request.sid)
    if (
        rec is None
        or not rec.alive
        or is_quarantined(request.sid)
        or rec.user_id is None
    ):
        raise ApiError(ErrorCode.TOKEN_INVALID, message="连接未认证")
    user = db.session.get(User, rec.user_id)
    if user is None:
        raise ApiError(ErrorCode.TOKEN_INVALID, message="连接未认证")
    return user


# ---- 逐 SID 门控投递助手（全部 sio.emit 只经门控模块发出，B1）----


def _emit_conversation_event(
    event: str,
    payload: dict,
    conversation_id: int,
    audience_user_ids,
    member_ids,
) -> int:
    """会话域事件门控批量投递（P2.4 三段流程，事件级原子权威裁定）。

    ``audience_user_ids``：事件契约受众（用户 id 集合，候选经注册表枚举）；
    ``member_ids``：会话双方用户 id（phase② 权威复核锚）。单次尝试、无
    补发；返回 ``DELIVERED`` 数（结构化日志/测试断言用）。
    """
    deliveries = gate.snapshot_candidates(audience_user_ids)
    if not deliveries:
        return 0
    for delivery in deliveries:
        delivery.event = event
        delivery.payload = payload
    gate.deliver_batch(
        deliveries,
        auth_fn=lambda: conversation_service.ws_conversation_authority(
            conversation_id, tuple(member_ids)
        ),
    )
    return sum(1 for d in deliveries if d.result == "DELIVERED")


def _emit_presence(user_id: int, online: bool, conversation_id: int) -> int:
    """``presence:update``（逐会话、逐目标 SID 授权投递）。

    受众 = 会话双方全部活跃 SID（含本人，连接期房间语义「含本人」）；
    权威复核在 ``ws_conversation_authority``——pending/suspended/invalidated
    会话的业务推送不可新授权提交（presence 裁定）。
    """
    members = conversation_service.ws_conversation_members_hint(conversation_id)
    if members is None:
        return 0
    return _emit_conversation_event(
        "presence:update",
        {"user_id": user_id, "online": online},
        conversation_id,
        members,
        members,
    )


def _emit_self(event: str, payload: dict, *, sid: str, user_id: int) -> bool:
    """自回执门控投递（仅发起者本人 SID；权威 = ``ws_self_authority``）。"""
    rec = gate.record_of(sid)
    if rec is None or not rec.alive:
        return False
    delivery = Delivery(
        sid=sid, generation=rec.generation, user_id=rec.user_id,
        payload=payload, event=event,
    )
    gate.deliver_batch(
        [delivery],
        auth_fn=lambda: conversation_service.ws_self_authority(user_id),
    )
    return delivery.result == "DELIVERED"


def _emit_error(err: ApiError, *, client_msg_id=None, conversation_id=None) -> None:
    """``message:error`` 回执（仅发触发者本人 SID；可选定位字段可定位时携带）。"""
    payload: dict = {"code": err.error.code, "message": err.message}
    if isinstance(client_msg_id, str):
        payload["client_msg_id"] = client_msg_id
    if isinstance(conversation_id, int):
        payload["conversation_id"] = conversation_id
    rec = SID_USER_REGISTRY.get(request.sid)
    if rec is None or rec.user_id is None:
        # 未登记（半建立早期）SID：无授权回执通道，仅留痕（fail-closed）
        logger.warning(
            "message:error 未投递（SID 未登记）sid=%s code=%s",
            request.sid, err.error.code)
        return
    _emit_self("message:error", payload, sid=request.sid, user_id=rec.user_id)


def ws_emit_conversation_read(user, conversation, data) -> int:
    """``conversation:read`` 门控投递（授权对端 SID；WS 与 REST read 两条
    上报路径共用，§链.4 行为一致）。返回 ``DELIVERED`` 数。"""
    peer_id = (
        conversation.user_b_id
        if user.id == conversation.user_a_id
        else conversation.user_a_id
    )
    return _emit_conversation_event(
        "conversation:read",
        {
            "conversation_id": conversation.id,
            "reader_id": user.id,
            "last_read_message_id": data["last_read_message_id"],
            "read_at": data["read_at"],
        },
        conversation.id,
        (peer_id,),
        (conversation.user_a_id, conversation.user_b_id),
    )


def _int_or_none(value: object) -> int | None:
    """载荷整数字段解析：非整数（含 bool）返回 None 由调用方报 9001。"""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def attach_room_to_online_sids(conversation_id: int, user_ids) -> int:
    """把 user_ids 的当前活跃连接服务端 join 进房间 ``conv:{id}``（F1）。

    门控后房间仅内部细节（投递按注册表候选枚举，不再依赖房间成员）；
    本函数保留其登记职责：房间 join（契约允许的内部房间参与）+ 新会话
    id 登记进注册表记录的 ``conversation_ids``（disconnect 收尾推送范围
    提示，与 conversation:join 同款）。幂等：集合去重，重复补挂 no-op；
    返回实际处理的连接数（测试断言用，对推送行为无影响）。
    """
    from flask_socketio import join_room

    room = _room(conversation_id)
    wanted = set(user_ids)
    joined = 0
    # list() 拷贝：遍历中只改记录内 list（防御性）
    for sid, rec in list(SID_USER_REGISTRY.items()):
        if rec.user_id not in wanted or not rec.alive:
            continue
        # 显式 sid + 默认命名空间（handler 均注册在 "/"）：不依赖请求上下文
        join_room(room, sid=sid, namespace="/")
        gate.append_conversation(sid, conversation_id)
        joined += 1
    return joined


def _on_sid_reaped(sid: str) -> None:
    """reaper 收尾挂钩（锁外）：在线键清理 + 逐会话门控 presence:false。

    清理失败 → 仅日志且跳过推送（「清理失败不推送」既有语义，保持断言
    面稳定）；推送自身异常逐会话隔离，不影响其他会话。app 上下文自持
    （reaper 线程无请求上下文，权威读需要 ``db.engine``）。
    """
    rec = gate.record_of(sid)
    if rec is None or rec.user_id is None:
        return
    app = _app_of()
    if app is None:
        logger.warning("reap 收尾跳过（无 app 引用）sid=%s", sid)
        return
    with app.app_context():
        try:
            presence_service.on_disconnect(rec.user_id)
        except Exception:  # noqa: BLE001 - 清理失败仅日志、不推送
            logger.exception(
                "disconnect presence 清理失败 user=%s sid=%s", rec.user_id, sid)
            return
        for cid in list(rec.conversation_ids):
            try:
                _emit_presence(rec.user_id, False, cid)
            except Exception:  # noqa: BLE001 - 单会话推送失败不影响其他会话
                logger.exception("presence 下线投递失败 cid=%s sid=%s", cid, sid)


def register_socketio_handlers(socketio) -> None:
    """注册聊天域全部 Socket.IO 事件 handler（router 接线一行调用）。

    幂等性依赖 python-socketio 同名事件覆盖语义（多次 ``create_app`` 的
    测试场景安全）；reap 收尾挂钩覆盖式注册。
    """
    from flask_socketio import join_room

    # F1：把房间补挂实现注册给 service 层（依赖倒置：routes → services
    # 合法方向）。此后 conversation_service.get_or_create 的创建/复用出口
    # 统一触发双方在线连接补挂，REST 与未来任何 WS 创建路径无差别生效。
    conversation_service.register_room_attacher(attach_room_to_online_sids)
    # 受控断连的收尾挂钩（presence 下线推送/在线键清理；覆盖式）
    gate.register_reap_hook(_on_sid_reaped)

    # ---- connect：五步握手 + 登记 join 串行窗口 + presence:true ----
    @socketio.on("connect")
    def on_connect(auth_data=None):
        _remember_app()
        try:
            user = _handshake_user(auth_data)
        except ApiError as err:
            # 校验链任一步失败（_refuse 统一出口）→ 拒连：connect_error
            # 载荷 {code, message}（err.message + err.data 同步携带）
            from flask_socketio import ConnectionRefusedError

            raise ConnectionRefusedError(
                err.message, {"code": err.error.code, "message": err.message}
            ) from None
        sid = request.sid
        try:
            # —— 登记 join 串行窗口（R6/R7 + R5/B1）——握手 FOR UPDATE
            # 事务未提交期间完成 register + join 清单登记 + join_room：
            # ban/revoke（先锁用户行→关门）只能排在窗口之后，commit 后
            # 扫描必能捕获窗口内登记的 SID；窗口关闭（commit）后才是
            # 锁外 presence 登记与逐会话门控推送。
            gate.register(sid, user.id, [])
            join_ids = conversation_service.conversation_ids_of(
                user.id, user.school_id
            )
            gate.set_conversations(sid, join_ids)
            for cid in join_ids:
                join_room(_room(cid))
            db.session.commit()  # 放行用户行锁（窗口关闭）
            presence_service.on_connect(user.id)
            # presence 推送定稿口径：emit 点恰为 connect/断开收尾各一次，
            # 逐会话逐 SID 门控（pending/suspended 会话零新授权推送）
            for cid in join_ids:
                _emit_presence(user.id, True, cid)
        except Exception:  # noqa: BLE001 - 未预期异常：清半建立状态 + 拒连不崩进程
            logger.exception("connect 建立段异常 sid=%s", sid)
            db.session.rollback()  # 窗口未提交变更回滚（放行用户行锁）
            presence_service.on_disconnect(user.id)  # 停续期 + DEL（幂等容忍）
            # python-socketio 拒连路径直接 manager.disconnect、不再触发
            # disconnect handler，半建立状态须在此自清（S-1）：
            # 9005 回执先行（SID 已登记 → 门控可达），再撤销登记（世代转换）
            fallback = ApiError(ErrorCode.INTERNAL_ERROR)
            _emit_error(fallback)
            gate.unregister_generation(sid)
            from flask_socketio import ConnectionRefusedError

            raise ConnectionRefusedError(
                fallback.message,
                {"code": fallback.error.code, "message": fallback.message},
            ) from None
        return True

    # ---- disconnect：受控 handler——仅 O(1) 无锁标记 + 入队（E1 G2/C1）----
    # presence 下线推送/在线键清理由 reaper 收尾挂钩在锁外完成；注册表
    # 记录保留（世代记忆，ABA 不复活）。
    @socketio.on("disconnect")
    def on_disconnect(reason=None):
        gate.on_disconnected(request.sid, reason or "server-close")

    # ---- conversation:join：四态门控（write 链）→ join_room；幂等 no-op ----
    @socketio.on("conversation:join")
    def on_conversation_join(payload):
        raw = payload if isinstance(payload, dict) else {}
        cid = _int_or_none(raw.get("conversation_id"))
        try:
            try:
                if cid is None:
                    raise _fields_error({"conversation_id": "会话 id 必须为整数"})
                # 契约：非成员/墓碑/对端视角 suspended → 9002；pending → 9003，
                # 均 no join（check_membership_gated write 链，REST 同口径）
                conversation_service.check_membership_gated(
                    _user_of_sid(), cid, write=True
                )
            except ApiError as err:
                _emit_error(err, conversation_id=cid)
                return
            join_room(_room(cid))
            # 新会话（连接后创建）登记进注册表记录，保证 disconnect 收尾
            # 推送覆盖（重复 join 幂等无害）
            gate.append_conversation(request.sid, cid)
        except Exception:  # noqa: BLE001 - 未预期异常只断当前事件，不崩进程
            logger.exception("conversation:join 处理异常 sid=%s", request.sid)
            _emit_error(
                ApiError(ErrorCode.INTERNAL_ERROR),
                conversation_id=cid,
            )

    # ---- message:send：校验链 → send_message（权威序）→ 门控 new/ack ----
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
                # 成双方校验/四态门控（9002/9003）亦在其内先于字段校验
                result = conversation_service.send_message(
                    _user_of_sid().id, cid, raw
                )
            except ApiError as err:
                _emit_error(
                    err, client_msg_id=client_msg_id, conversation_id=cid
                )
                return
            message = result["message"]
            # 权威序（§链.6）：先 message:new（授权对端 SID）后 message:ack
            # （发送者本人 sid）；逐 SID 门控、单次尝试无补发
            _emit_conversation_event(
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
                cid,
                (result["peer_id"],),
                (result["peer_id"], message["sender_id"]),
            )
            _emit_self(
                "message:ack",
                {
                    "client_msg_id": result["client_msg_id"],
                    "message_id": message["id"],
                    "conversation_id": message["conversation_id"],
                    "created_at": message["created_at"],
                },
                sid=request.sid,
                user_id=message["sender_id"],
            )
        except Exception:  # noqa: BLE001 - 未预期异常只断当前事件，不崩进程
            logger.exception("message:send 处理异常 sid=%s", request.sid)
            _emit_error(
                ApiError(ErrorCode.INTERNAL_ERROR),
                client_msg_id=client_msg_id,
                conversation_id=cid,
            )

    # ---- message:read：mark_read（事务 + Redis 清零）→ 门控 conversation:read ----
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
                _emit_error(err, conversation_id=cid)
                return
            ws_emit_conversation_read(user, conversation, data)
        except Exception:  # noqa: BLE001 - 未预期异常只断当前事件，不崩进程
            logger.exception("message:read 处理异常 sid=%s", request.sid)
            _emit_error(ApiError(ErrorCode.INTERNAL_ERROR), conversation_id=cid)
