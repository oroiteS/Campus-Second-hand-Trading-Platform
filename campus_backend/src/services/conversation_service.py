"""聊天域服务（b4be）：会话创建复用 / 列表 / 历史消息 / 已读 / 发送 / 成员校验。

事务与缓存口径（任务卡「内部行为契约」，签名不得偏离）：

- **消息权威序**（FR-CHT-04）：MySQL 单事务（INSERT chat_messages +
  UPDATE conversations.last_message_id/at）→ **commit 成功后**才 Redis
  （recent LPUSH+LTRIM 0 49、meta 对端未读 HINCRBY 与 last_message 覆写，
  失败仅日志）→ emit（WS 层先 message:new 后 message:ack）；
- **会话规范化唯一**（FR-CHT-02）：读写两侧统一 ``user_a_id=min(我,对端)``、
  ``user_b_id=max``，``uk_user_pair`` 兜底并发双开（IntegrityError 回滚后
  转复用 200）；
- **mark_read**：单事务批量置 ``read_at`` + Redis meta 我的未读清零与
  recent 已读态同步（失败仅日志，MySQL 权威）；``conversation:read`` 的
  emit 由调用方（REST 路由 / WS handler）负责；
- **unread**：Redis meta 优先（按视角选 unread_a/unread_b 字段），读失败或
  字段缺失回源 MySQL COUNT（降级不影响正确性，决策点 11）；b4 联调 F2
  起 meta 写失败即 DEL 作废、读 miss 回填重建 + TTL 兜底（缓存自愈，
  「缓存降级不影响正确性」从降级窗口扩展到恢复后）；
- 防探测：非双方 / 不存在 / 跨校对端一律 404/9002；管理员 9003
  （无聊天能力，契约 0.5.0）。
"""

import json
import logging

from flask import current_app
from redis.exceptions import WatchError
from sqlalchemy import and_, func, or_, select
from sqlalchemy import update as sa_update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from src.common import redis_client
from src.common.auth import scoped_key
from src.common.errors import ApiError, ErrorCode
from src.common.redis_client import CHAT_DB_OFFSET
from src.common.scope import scoped_query
from src.model import (
    CHAT_CONTENT_TYPES,
    ChatMessage,
    Conversation,
    Image,
    User,
    cst_now,
    db,
    iso8,
)

logger = logging.getLogger(__name__)

# ---- WS 房间补挂钩子（b4 联调 F1；依赖倒置，见 register_room_attacher）----
# 实现由 routes/chat_ws 在事件 handler 接线时注册（routes → services 方向
# 合法）；services 层不反向 import routes，未注册（纯 REST 场景 / 早期
# 初始化）时恒为 None，调用点 no-op。
_room_attacher = None


def register_room_attacher(fn) -> None:
    """注册「会话房间补挂」实现（WS 层接线时调用一次，重复注册覆盖）。

    实现职责（见 chat_ws.attach_room_to_online_sids）：把指定用户的当前
    活跃连接服务端 join 进房间 ``conv:{conversation_id}``。经此倒置，
    ``get_or_create`` 的全部调用方（REST 路由 / 未来任何 WS 创建路径）
    无差别获得房间补挂，hook 本身保持对服务层零侵入。
    """
    global _room_attacher
    _room_attacher = fn


def _attach_room_to_online(conversation_id: int, user_ids: tuple[int, ...]) -> None:
    """会话创建/复用成功后把双方在线连接补挂进房间（F1，失败仅日志）。

    房间成员管理属连接层附属操作：任何失败不阻断会话创建主流程（消息
    本身 MySQL 权威 + REST 补偿兜底；对端离线场景由其下次 connect 的
    自动 join 覆盖，见 chat_ws.on_connect）。
    """
    fn = _room_attacher
    if fn is None:
        return
    try:
        fn(conversation_id, user_ids)
    except Exception as exc:  # noqa: BLE001 - 补挂失败不阻断创建
        logger.warning(
            "会话房间补挂失败（不影响创建）conversation_id=%s: %s", conversation_id, exc
        )


# ---- 契约常量（决策点 13 / §链.2）----
# 文本消息 content 上限（1–2000 字符）
CONTENT_MAX_CHARS = 2000
# client_msg_id 上限（UUID 字符串 ≤64）
CLIENT_MSG_ID_MAX = 64
# recent LIST 保留条数（LPUSH + LTRIM 0 49，需求键表字面）
RECENT_MAX_ITEMS = 50
# meta 键 TTL（b4 联调 F2 裁量强化）：正常流每次写顺续期、不感知；仅当
# 键长期无写、或降级窗口内 DEL 作废也失败（Redis 整体不可用）时过期兜底
# ——过期后 unread 读 miss → 回源 COUNT 重建，把缓存偏差的存在时长上界
# 压到 TTL 量级（自愈不依赖「DEL 恰好成功」单一前提）。
CHAT_META_TTL_SECONDS = 3600
CHAT_META_VERSION_TTL_SECONDS = 2 * CHAT_META_TTL_SECONDS
_UNREAD_FIELDS = {"unread_a", "unread_b"}

# 列表预载（peer 两侧头像 + last_message；peer 序列化走 User.to_summary_dict）
SUMMARY_LOADS = (
    selectinload(Conversation.user_a).selectinload(User.avatar),
    selectinload(Conversation.user_b).selectinload(User.avatar),
    selectinload(Conversation.last_message),
)


# ---- 错误助手 ----


def _fields_error(fields: dict[str, str]) -> ApiError:
    return ApiError(ErrorCode.VALIDATION_ERROR, data={"fields": fields})


def conversation_not_found() -> ApiError:
    """防探测统一口径：会话不存在 / 非双方一律 404/9002。"""
    return ApiError(ErrorCode.NOT_FOUND, message="会话不存在")


def peer_not_found() -> ApiError:
    """对端不可发起（不存在 / 跨校 / 管理员 / 未认证，不可区分防探测）。"""
    return ApiError(ErrorCode.NOT_FOUND, message="对方不存在或不可发起会话")


def admin_rejected(action: str) -> ApiError:
    """管理员无聊天能力（契约 conversations 各接口 9003 示例文案）。"""
    return ApiError(ErrorCode.CONFLICT, message=f"管理员无聊天能力，不能{action}")


# ---- Redis 键（聊天库；需求键表字面，无 school 段——会话 id 全局唯一）----


def recent_key(conversation_id: int) -> str:
    return scoped_key("chat:conv", conversation_id, "recent")


def meta_key(conversation_id: int) -> str:
    return scoped_key("chat:conv", conversation_id, "meta")


def meta_version_key(conversation_id: int) -> str:
    return scoped_key("chat:conv", conversation_id, "meta_ver")


def _unread_field(conversation: Conversation, viewer_id: int) -> str:
    """视角 → meta 未读字段名（unread_a = user_a 作为接收方的未读数）。"""
    return "unread_a" if viewer_id == conversation.user_a_id else "unread_b"


def _chat_redis():
    return redis_client.get_redis(CHAT_DB_OFFSET)


# ---- unread（meta 优先，回源 MySQL）----


def unread_count(conversation: Conversation, viewer_id: int) -> int:
    """「我」作为接收方在该会话的未读数（契约 ConversationSummary.unread_count）。

    Redis meta HASH 优先；读失败 / 键或字段缺失回源 MySQL COUNT（权威，
    降级不影响正确性）。值域防御负数（缓存脏值不透出）。

    b4 联调 F2：缓存读取本身可用、但键/字段缺失（miss，含写失败自愈
    DEL 作废后的首次读）时，回源 COUNT 后**回填重建** meta（_rebuild_
    unread_meta，失败下次 miss 重试）——与写失败即 DEL（_invalidate_meta）
    在读取路径闭环。读取本身故障（Redis 仍不可用）时只回源不回填（写必
    失败，避免无谓写放大）。

    b4 联调 R2 F5：命中侧加 last_message_id **便宜比对防脏键 HIT**——
    R1 时代遗留的无 TTL meta 键在恢复后被 HIT，其 unread 计数与 MySQL
    永久偏差（联调实测 31 vs 34 形态）。水印不一致（含 meta 存在但会话
    行 last_message_id 为 None 的边缘）即视同 miss → 回源 COUNT + 重建；
    行字段已在调用方加载，比对零额外查询。
    """
    field = _unread_field(conversation, viewer_id)
    key = meta_key(conversation.id)
    client = None
    try:
        client = _chat_redis()
        meta = client.hgetall(key)
        if _UNREAD_FIELDS.issubset(meta) and _meta_watermark_consistent(
            conversation.last_message_id, meta
        ):
            return max(int(meta[field]), 0)
        version = client.get(meta_version_key(conversation.id))
    except Exception as exc:  # noqa: BLE001 - 降级回源（决策点 11）
        client = None
        current_app.logger.warning(
            "未读数缓存读取失败（回源 MySQL）conversation_id=%s: %s", conversation.id, exc
        )
    counts, last_message_id = _query_unread_snapshot(conversation.id)
    if client is not None:
        _rebuild_unread_meta(client, conversation, counts, last_message_id, version, meta)
    return counts.get(viewer_id, 0)


def _query_unread_snapshot(conversation_id: int) -> tuple[dict[int, int], int | None]:
    """在读取 Redis 版本后获取同一 SQL 快照中的计数和水位。"""
    statement = (
        select(Conversation.last_message_id, ChatMessage.receiver_id, func.count(ChatMessage.id))
        .outerjoin(
            ChatMessage,
            and_(
                ChatMessage.conversation_id == Conversation.id,
                ChatMessage.read_at.is_(None),
            ),
        )
        .where(Conversation.id == conversation_id)
        .group_by(Conversation.last_message_id, ChatMessage.receiver_id)
    )
    # 列表请求已有 MySQL RR 快照。新连接让回填读取从版本采样之后开始。
    with db.engine.connect() as connection:
        rows = connection.execute(statement).all()
    counts = {receiver_id: count for _, receiver_id, count in rows if receiver_id is not None}
    return counts, rows[0][0] if rows else None


def _meta_watermark_consistent(row_id: int | None, meta: dict) -> bool:
    """meta 键与会话权威行的 last_message_id 便宜比对（R2 F5 防御）。

    last_message_id 是会话行与 meta 随每条消息同步推进的单调水位：不一致
    即说明该 meta 键未跟上权威行（R1 时代存量脏键 / 来源不明的 HIT），
    其 unread 字段不可信。新代码自身的写失败已 DEL 自愈 + TTL 兜底，本
    比对不针对新写入。行字段为已加载列属性（零额外查询）。
    """
    meta_raw = meta.get("last_message_id")
    if row_id is None:
        # 空会话：行无消息，meta 带任何水印均为脏（双 None 才视为一致）
        return meta_raw is None
    try:
        return int(meta_raw) == row_id
    except (TypeError, ValueError):
        return False  # 缺失 / 脏值一律不一致 → 走回源重建


def _rebuild_unread_meta(
    client,
    conversation: Conversation,
    counts: dict[int, int],
    last_message_id: int | None,
    version: str | None,
    observed_meta: dict,
) -> None:
    """从同一次 SQL 查询回填双方计数及会话水位。"""
    key = meta_key(conversation.id)
    key_version = meta_version_key(conversation.id)
    mapping = {
        "unread_a": counts.get(conversation.user_a_id, 0),
        "unread_b": counts.get(conversation.user_b_id, 0),
    }
    if last_message_id is not None:
        mapping["last_message_id"] = last_message_id
    try:
        with client.pipeline(transaction=True) as pipe:
            pipe.watch(key, key_version)
            if pipe.get(key_version) != version:
                return
            if pipe.exists(key):
                # 冷查只在键缺失时回填。存量脏键仍可修复，但须是读取时看到的脏键。
                if not observed_meta or pipe.hgetall(key) != observed_meta:
                    return
                if _UNREAD_FIELDS.issubset(observed_meta) and _meta_watermark_consistent(
                    last_message_id, observed_meta
                ):
                    return
            pipe.multi()
            pipe.hset(key, mapping=mapping)
            if last_message_id is None:
                pipe.hdel(key, "last_message_id", "last_message_at")
            pipe.expire(key, CHAT_META_TTL_SECONDS)
            pipe.execute()
    except WatchError:
        return
    except Exception as exc:  # noqa: BLE001 - 不影响本次读数（已回源）
        logger.warning("meta 未读重建失败（下次 miss 重试）key=%s: %s", key, exc)


def _advance_meta_version(pipe, key: str) -> None:
    pipe.incr(key)
    pipe.expire(key, CHAT_META_VERSION_TTL_SECONDS)


def _invalidate_meta(conversation_id: int, *other_keys: str) -> None:
    """原子推进版本并作废半写缓存，后续读取回源 MySQL。"""
    keys = (meta_key(conversation_id), *other_keys)
    try:
        with _chat_redis().pipeline(transaction=True) as pipe:
            _advance_meta_version(pipe, meta_version_key(conversation_id))
            pipe.delete(*keys)
            pipe.execute()
    except Exception as exc:  # noqa: BLE001 - 缓存作废失败仅日志
        logger.warning("聊天缓存作废失败 keys=%s: %s", keys, exc)


# ---- 成员校验（REST / WS 共用）----


def check_membership(user: User, conversation_id: int) -> Conversation:
    """取会话并校验双方身份；非双方 / 不存在一律 404/9002（防探测）。"""
    if isinstance(conversation_id, bool) or not isinstance(conversation_id, int):
        raise _fields_error({"conversation_id": "会话 id 必须为整数"})
    conversation = db.session.get(Conversation, conversation_id)
    if conversation is None or user.id not in (conversation.user_a_id, conversation.user_b_id):
        raise conversation_not_found()
    return conversation


# ---- 四态门控（R8/裁定 2 + R9/be-2 按角色分码；按序短路，禁止合并）----


# pending 会话写拒绝的通用无隐私文案（REST 409/9003 与 WS message:error
# 9003 同文；不得暴露对方学校、认证状态、审核进度）
PENDING_WRITE_MESSAGE = "会话当前不可操作，请稍后刷新重试"


def derive_conversation_state(
    conversation: Conversation, user_a: User, user_b: User
) -> str:
    """四态派生（唯一实现口径，按序短路）：① invalidated → ② suspended →
    ③ pending → ④ verified。

    ① ``invalidated_at`` 非空（单向永久墓碑）；② 任一方
    ``auth_status != approved``（撤销期暂停，无列、派生态）；③
    ``history_audit_state == "pending"``（只读待核）；④ 其余正常。
    """
    if conversation.invalidated_at is not None:
        return "invalidated"
    if user_a.auth_status != "approved" or user_b.auth_status != "approved":
        return "suspended"
    if conversation.history_audit_state == "pending":
        return "pending"
    return "verified"


def conversation_readable_for_viewer(conversation: Conversation, viewer: User) -> bool:
    """图片读取面的会话可读判定（复用 ``derive_conversation_state`` 四态）。

    viewer 须为会话双方之一；invalidated / suspended（任一方非 approved）
    不可读；pending（只读待核）**可读**；verified 可读。不抛错——供
    image_service 对多会话引用并集遍历使用（v2.3 A.5/A.6）。
    """
    if viewer.id not in (conversation.user_a_id, conversation.user_b_id):
        return False
    peer_id = (
        conversation.user_b_id
        if viewer.id == conversation.user_a_id
        else conversation.user_a_id
    )
    peer = db.session.get(User, peer_id)
    return derive_conversation_state(conversation, viewer, peer) in ("pending", "verified")


def check_membership_gated(
    user: User, conversation_id: int, *, write: bool = False
) -> tuple[Conversation, str]:
    """成员校验 + 四态门控（REST 三端点与 WS send 共用同一权威口径）。

    - invalidated / suspended：**对端（仍 approved 一方）** 读写一律
      ``404/9002``「会话不存在」；被撤销方本人由 ``@verified_required``
      （路由）/ 握手第⑤步先拦 ``1004``，到不了本判定（不得在此为其造 404）；
    - pending：读放行（列表/历史照常）；**写拒绝**（REST ``409/9003``，
      WS ``message:error 9003``——文案通用无隐私）；
    - verified：全能力。
    """
    conversation = check_membership(user, conversation_id)
    peer_id = (
        conversation.user_b_id
        if user.id == conversation.user_a_id
        else conversation.user_a_id
    )
    peer = db.session.get(User, peer_id)
    state = derive_conversation_state(conversation, user, peer)
    if state in ("invalidated", "suspended"):
        raise conversation_not_found()
    if write and state == "pending":
        raise ApiError(ErrorCode.CONFLICT, message=PENDING_WRITE_MESSAGE)
    return conversation, state


# ---- WS 出站门控权威读（第 10 步；对账方案 ③/D2/D3）----


def _ws_rc_session():
    """WS 权威读专用**独立短连接**会话（对账方案 D2）。

    每语句新快照的 READ COMMITTED 当前读（非 SQLite 方言显式设置隔离级别），
    **禁用 ``FOR UPDATE``**——当前读不锁行、不等行锁，锁外阶段耗时可控且
    不违反 R7「锁外不等 DB 行锁」；RR 旧快照歧义由关门 ``closed_users`` +
    epoch 双防线兜底（对账方案 ③.2）。模式与 ``product_service``
    ``_fresh_authoritative_detail`` 的独立会话先例一致；SQLite（测试库）
    无服务器端隔离级别（跳过 SET TRANSACTION），语义由「调用方已 commit +
    独立会话当前读」承担，真实 MySQL RC 移交 int5。
    """
    from sqlalchemy.orm import Session

    engine = db.engine
    session = Session(bind=engine, expire_on_commit=False)
    if engine.dialect.name != "sqlite":
        session.connection(
            execution_options={"isolation_level": "READ COMMITTED"}
        )
    return session


def ws_conversation_members_hint(conversation_id: int) -> tuple[int, int] | None:
    """候选提示（P2.4 ①）：RR 会话行标量读，仅取双方 user_id。

    只作候选枚举输入，不是授权——权威判定一律在 ``ws_conversation_authority``
    （独立 RC 当前读）+ 门控 phase③ 重验。会话不存在返回 ``None``（零候选）。
    """
    row = (
        db.session.query(Conversation.user_a_id, Conversation.user_b_id)
        .filter(Conversation.id == conversation_id)
        .first()
    )
    return (row[0], row[1]) if row else None


def ws_conversation_authority(
    conversation_id: int, member_ids: tuple[int, ...]
) -> str:
    """WS 出站门控 phase② 权威读（P2.4：核双方身份、会话成员及 ID、学校、
    状态、墓碑及 audit_state；D2 独立 RC 当前读、禁 FOR UPDATE）。

    返回 ``"active"`` 仅当：会话存在且未墓碑、成员与提示完全一致、双方
    用户存在且 ``status=active``、``auth_status=approved``、学校一致，且
    四态派生为 ``verified``（pending 只读会话的业务推送不可新授权提交）。
    其余返回具体受限态（≠ ``"active"`` → 门控 ``REJECTED_STATE``）；查询
    异常**上抛**（门控转 ``REJECTED_AUTH_FAILED``）——D3：失败/不确定一律
    拒绝、单次尝试、无补发。
    """
    with _ws_rc_session() as session:
        conversation = session.get(Conversation, conversation_id)
        if conversation is None:
            return "invalidated"
        conv_members = (conversation.user_a_id, conversation.user_b_id)
        if set(conv_members) != set(member_ids):
            return "invalidated"  # 成员与候选提示不一致：fail-closed 拒绝
        user_a = session.get(User, conversation.user_a_id)
        user_b = session.get(User, conversation.user_b_id)
        if user_a is None or user_b is None:
            return "invalidated"
        for user in (user_a, user_b):
            if user.status != "active":
                return "banned"
            if user.auth_status != "approved":
                return "suspended"
        if (
            user_a.school_id is not None
            and user_b.school_id is not None
            and user_a.school_id != user_b.school_id
        ):
            return "suspended"  # 学校一致性复核（迁校/审核窗口 fail-closed）
        state = derive_conversation_state(conversation, user_a, user_b)
        # 四态语义映射到门控权威裁定：仅 verified 可新授权推送；
        # pending（只读）/suspended/invalidated 均为拒绝态（≠ "active"）
        return "active" if state == "verified" else state


def ws_self_authority(user_id: int) -> str:
    """自回执（``message:ack``/``message:error``）phase② 权威读。

    独立 RC 连接用户行当前读：仅 ``status=active`` 且 ``role=student`` 且
    ``auth_status=approved`` 返回 ``"active"``（握手五步链同口径）；其余
    （含用户消失）返回 ``"inactive"`` → 门控拒绝——已关闭或不具备接收条件
    的 SID 不因回执复活（契约 message:error 行）。
    """
    with _ws_rc_session() as session:
        user = session.get(User, user_id)
        if (
            user is None
            or user.status != "active"
            or user.role != "student"
            or user.auth_status != "approved"
        ):
            return "inactive"
        return "active"


# ---- 创建 / 复用（幂等，FR-CHT-03）----


def _find_pair(user_a_id: int, user_b_id: int) -> Conversation | None:
    """按规范化用户对查会话（读写两侧同一 min/max 口径）。"""
    return (
        db.session.query(Conversation)
        .filter(Conversation.user_a_id == user_a_id, Conversation.user_b_id == user_b_id)
        .first()
    )


def get_or_create(user: User, payload: dict) -> dict:
    """创建或复用会话（幂等）：校验链 → 规范化查复用 → uk 撞库转复用。

    校验链（契约顺序对齐 b2/b3 先例）：管理员 9003 → 对端存在且本校
    ``approved`` 学生否则 404/9002（跨校 / 不存在 / 管理员 / 未认证对端
    统一不可区分）→ 与自己 9001（``data.fields.peer_id``）。创建时冗余
    ``school_id``（双方共同学校）；返回 ConversationSummary 组装。

    b4 联调 F1：创建/复用出口统一补挂双方当前在线连接进房间 ``conv:{id}``
    （connect 自动 join 是时点快照，之后新建的会话在线对端不在房间，
    首条 ``message:new`` 将无人收）。补挂幂等无害（房间成员为集合），
    覆盖创建与复用两条出口（复用同样触发，见 _attach_room_to_online）。
    """
    if user.role == "admin":
        raise admin_rejected("发起会话")
    if not isinstance(payload, dict):
        raise _fields_error({"body": "请求体必须为 JSON 对象"})
    peer_id = payload.get("peer_id")
    if isinstance(peer_id, bool) or not isinstance(peer_id, int):
        raise _fields_error({"peer_id": "对端用户 id 必须为整数"})
    peer = db.session.get(User, peer_id)
    if (
        peer is None
        or peer.role != "student"
        or peer.auth_status != "approved"
        or peer.school_id is None
        or peer.school_id != user.school_id
    ):
        raise peer_not_found()
    if peer.id == user.id:
        raise _fields_error({"peer_id": "不能与自己发起会话"})
    user_a_id, user_b_id = min(user.id, peer.id), max(user.id, peer.id)
    conversation = _find_pair(user_a_id, user_b_id)
    if conversation is not None and conversation.invalidated_at is not None:
        # §3.9-1 墓碑拒绝复用：不新建、不复用、不返回 200——与对端不存在/
        # 异校/未认证等可比较分支同一完整 404 体（防探测同族）
        raise peer_not_found()
    if conversation is None:
        conversation = Conversation(
            user_a_id=user_a_id,
            user_b_id=user_b_id,
            school_id=user.school_id,
        )
        db.session.add(conversation)
        try:
            db.session.commit()
        except IntegrityError:
            # uk_user_pair 并发双开撞库：整体回滚后按同一规范化口径转复用
            db.session.rollback()
            conversation = _find_pair(user_a_id, user_b_id)
            if conversation is not None and conversation.invalidated_at is not None:
                raise peer_not_found() from None  # 撞唯一重查路径同口径
            if conversation is None:
                raise
    _attach_room_to_online(conversation.id, (user.id, peer.id))
    return conversation.to_summary_dict(
        user, unread_count=unread_count(conversation, user.id)
    )


# ---- 会话列表（FR-CHT-07）----


def _own_conversation_filter(user_id: int, school_id: int) -> list:
    """「本人同校会话」过滤条件（列表与 WS 自动 join 的唯一共享口径）。

    - ``school_id`` 等值：与 scoped_query 同校起点同口径（S-3 统一；请求
      路径 ``g.school_id`` 恒等 ``user.school_id``，列表侧为幂等冗余条件，
      显式写出保证两处构造同构）；
    - 双侧成员 ``or_``：命中 idx_user_a / idx_user_b。
    """
    return [
        Conversation.school_id == school_id,
        or_(Conversation.user_a_id == user_id, Conversation.user_b_id == user_id),
    ]


def list_conversations(user: User, page: int, page_size: int) -> dict:
    """我参与的会话分页：``last_message_at DESC, id DESC``，空会话恒排最后。

    查询经 ``scoped_query``（会话冗余 school_id，隔离三件套同口径）叠加
    共享过滤 ``_own_conversation_filter``；unread 逐条 meta 优先回源
    （课程演示量级无压力，答辩按规模边界讲）。
    """
    if user.role == "admin":
        raise admin_rejected("查看会话列表")
    # 「当前可用会话」（§3.9-1/8）：排除 invalidated 墓碑与撤销期暂停
    # suspended——列表是过滤（不返 404）；pending 会话照常出现（读放行）
    user_a_alias = db.aliased(User)
    user_b_alias = db.aliased(User)
    query = (
        scoped_query(Conversation)
        .filter(*_own_conversation_filter(user.id, user.school_id))
        .join(user_a_alias, Conversation.user_a_id == user_a_alias.id)
        .join(user_b_alias, Conversation.user_b_id == user_b_alias.id)
        .filter(
            Conversation.invalidated_at.is_(None),
            user_a_alias.auth_status == "approved",
            user_b_alias.auth_status == "approved",
        )
        .order_by(
            Conversation.last_message_at.is_(None),  # ASC：NULL（空会话）恒排最后
            Conversation.last_message_at.desc(),
            Conversation.id.desc(),
        )
    )
    total = query.count()
    rows = (
        query.options(*SUMMARY_LOADS)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    items = [
        conv.to_summary_dict(user, unread_count=unread_count(conv, user.id)) for conv in rows
    ]
    return _page(items, page, page_size, total)


def _page(items: list[dict], page: int, page_size: int, total: int) -> dict:
    """契约 PaginatedData 容器。"""
    return {
        "items": items,
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": (total + page_size - 1) // page_size,
    }


def conversation_ids_of(user_id: int, school_id: int) -> list[int]:
    """该用户全部会话 id（WS connect 自动 join 的一次查询）。

    过滤与 ``list_conversations`` 共用 ``_own_conversation_filter``（S-3
    口径统一：同校 + 双侧成员）。WS connect 无请求上下文（无 ``g.school_id``
    可注入 scoped_query），``school_id`` 由调用方从已验身 user 显式传入；
    语义与原裸 ``or_`` 等价（uk_user_pair 双侧同校 + 会话 id 全局唯一）。
    """
    rows = (
        db.session.query(Conversation.id)
        .filter(*_own_conversation_filter(user_id, school_id))
        .all()
    )
    return [row[0] for row in rows]


# ---- 历史消息分页（FR-CHT-04）----


def _read_recent(conversation_id: int) -> list[dict] | None:
    """读 recent 缓存（新→旧全量）；故障 / 脏数据返回 None 回源 MySQL。"""
    try:
        raw = _chat_redis().lrange(recent_key(conversation_id), 0, -1)
    except Exception as exc:  # noqa: BLE001 - 缓存降级回源
        current_app.logger.warning(
            "recent 缓存读取失败（回源 MySQL）conversation_id=%s: %s", conversation_id, exc
        )
        return None
    try:
        return [json.loads(item) for item in raw]
    except (TypeError, ValueError):
        current_app.logger.warning(
            "recent 缓存脏数据（回源 MySQL）conversation_id=%s", conversation_id
        )
        return None


def _image_refs_for_image_ids(image_ids: set[int]) -> dict[int, dict]:
    """批量取图片 ImageRef（一次 in 查询，防逐条 N+1）。"""
    if not image_ids:
        return {}
    rows = db.session.query(Image).filter(Image.id.in_(image_ids)).all()
    return {img.id: img.ref_dict() for img in rows}


def _recent_to_item(
    entry: dict, conversation_id: int, image_refs: dict[int, dict]
) -> dict:
    """recent 缓存条目 → 契约 ChatMessage 形态（与 MySQL 路径逐字段一致）。"""
    is_image = entry.get("content_type") == "image"
    image_id = entry.get("image_id")
    return {
        "id": entry["message_id"],
        "conversation_id": conversation_id,
        "sender_id": entry["sender_id"],
        "content_type": entry["content_type"],
        "content": None if is_image else entry.get("content"),
        "image": image_refs.get(int(image_id)) if is_image and image_id is not None else None,
        "created_at": entry.get("created_at"),
        "read_at": entry.get("read_at"),
    }


def list_messages(user: User, conversation_id: int, page: int, page_size: int) -> dict:
    """历史消息分页（``created_at DESC, id DESC``，第一页为最新一页）。

    第一页尝试 recent 缓存直读（实现裁量）：缓存条数 ≥ page_size、或已
    覆盖会话全部消息（条数 ≥ total）时直读组装，否则回源 MySQL——recent
    条目含 ``read_at`` 且 mark_read 时同步改写，保证两路径口径一致（测试
    钉住）。图片 ImageRef 批量预载防 N+1。
    """
    if user.role == "admin":
        raise admin_rejected("查看聊天记录")
    # 四态门控（读）：invalidated/suspended → 404/9002；pending 只读放行。
    # can_write 是可过期 UI 提示（每次权威重算、fail-closed），不是授权。
    conversation, state = check_membership_gated(user, conversation_id)
    base = (
        db.session.query(ChatMessage)
        .filter(ChatMessage.conversation_id == conversation.id)
        .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
    )
    total = base.count()
    if page == 1 and total > 0:
        cached = _read_recent(conversation.id)
        if cached is not None and (len(cached) >= page_size or len(cached) >= total):
            page_entries = cached[:page_size]
            refs = _image_refs_for_image_ids(
                {
                    int(e["image_id"])
                    for e in page_entries
                    if e.get("content_type") == "image" and e.get("image_id") is not None
                }
            )
            items = [_recent_to_item(e, conversation.id, refs) for e in page_entries]
            return {**_page(items, page, page_size, total), "can_write": state == "verified"}
    rows = base.offset((page - 1) * page_size).limit(page_size).all()
    refs = _image_refs_for_image_ids(
        {int(m.content) for m in rows if m.content_type == "image" and m.content}
    )
    items = [
        m.to_dict(
            image_ref=refs.get(int(m.content)) if m.content_type == "image" else None
        )
        for m in rows
    ]
    # pending → can_write=false（通用能力信号，不返回原因或对端状态）
    return {**_page(items, page, page_size, total), "can_write": state == "verified"}


# ---- 已读上报（FR-CHT-05）----


def mark_read(user: User, conversation_id: int, payload: dict) -> tuple[dict, Conversation]:
    """上报已读：单事务批量置 read_at + Redis meta 清零（失败仅日志）。

    置已读范围：该会话中「对方发给我」（``receiver_id = me``）且
    ``id <= last_message_id`` 且 ``read_at IS NULL`` 的消息；``last_message_id``
    缺省 = 该会话最新消息 id（空会话无消息则生效 0，幂等无害）。非整数 /
    非本会话消息 id → 9001（``data.fields.last_message_id``）。

    返回 ``(MarkReadData 组装, conversation)``——data 额外携带 ``read_at``
    （置已读时间，供两条调用路径组装 ``conversation:read`` 载荷，REST 响应
    只输出契约三字段）；emit 由调用方负责（REST 路由 / WS handler）。
    """
    if user.role == "admin":
        raise admin_rejected("上报已读")
    # 四态门控（写）：pending → 409/9003 通用文案；invalidated/suspended → 404/9002
    conversation, _state = check_membership_gated(user, conversation_id, write=True)
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        raise _fields_error({"body": "请求体必须为 JSON 对象"})
    last_message_id = payload.get("last_message_id")
    if last_message_id is not None:
        if isinstance(last_message_id, bool) or not isinstance(last_message_id, int):
            raise _fields_error({"last_message_id": "已读截止消息 id 必须为整数"})
        exists = (
            db.session.query(ChatMessage.id)
            .filter(
                ChatMessage.conversation_id == conversation.id,
                ChatMessage.id == last_message_id,
            )
            .first()
            is not None
        )
        if not exists:
            raise _fields_error(
                {"last_message_id": "已读截止消息 id 须为该会话内已存在的消息"}
            )
    now = cst_now()
    if last_message_id is None:
        latest = (
            db.session.query(ChatMessage.id)
            .filter(ChatMessage.conversation_id == conversation.id)
            .order_by(ChatMessage.id.desc())
            .first()
        )
        effective = latest[0] if latest is not None else 0
    else:
        effective = last_message_id
    if effective > 0:
        db.session.execute(
            sa_update(ChatMessage)
            .where(
                ChatMessage.conversation_id == conversation.id,
                ChatMessage.receiver_id == user.id,
                ChatMessage.id <= effective,
                ChatMessage.read_at.is_(None),
            )
            .values(read_at=now)
        )
        db.session.commit()
    # Redis：meta 我的未读字段清零 + recent 已读态同步（失败仅日志，MySQL 权威）
    _clear_unread_cache(conversation, user.id, effective, now)
    data = {
        "conversation_id": conversation.id,
        "unread_count": 0,  # 契约：上报后恒为 0
        "last_read_message_id": effective,
        "read_at": iso8(now),
    }
    return data, conversation


def _clear_unread_cache(
    conversation: Conversation, viewer_id: int, effective: int, read_at
) -> None:
    """同步已读状态。与发送或其他已读事务冲突时，作废缓存并回源。"""
    key_recent = recent_key(conversation.id)
    key_meta = meta_key(conversation.id)
    key_version = meta_version_key(conversation.id)
    try:
        client = _chat_redis()
        with client.pipeline(transaction=True) as pipe:
            pipe.watch(key_recent, key_meta)
            entries = [json.loads(raw) for raw in pipe.lrange(key_recent, 0, -1)]
            meta = pipe.hgetall(key_meta)
            newer_message = int(meta.get("last_message_id", 0)) > effective or any(
                item["message_id"] > effective for item in entries
            )
            pipe.multi()
            _advance_meta_version(pipe, key_version)
            if newer_message:
                # 截止点之后已有消息，保留由 SQL 计算的剩余未读数。
                pipe.delete(key_recent, key_meta)
            else:
                changed = False
                for item in entries:
                    if item.get("sender_id") != viewer_id and item.get("read_at") is None:
                        item["read_at"] = iso8(read_at)
                        changed = True
                if changed:
                    pipe.delete(key_recent)
                    pipe.rpush(
                        key_recent, *(json.dumps(item, ensure_ascii=False) for item in entries)
                    )
                    pipe.expire(key_recent, CHAT_META_TTL_SECONDS)
                if _UNREAD_FIELDS.issubset(meta) and _meta_watermark_consistent(
                    conversation.last_message_id, meta
                ):
                    pipe.hset(key_meta, key=_unread_field(conversation, viewer_id), value=0)
                    pipe.expire(key_meta, CHAT_META_TTL_SECONDS)
                elif meta:
                    pipe.delete(key_meta)
            pipe.execute()
    except WatchError:
        _invalidate_meta(conversation.id, key_recent)
    except Exception as exc:  # noqa: BLE001 - MySQL 已持久化已读状态
        current_app.logger.warning(
            "已读缓存同步失败 conversation_id=%s: %s", conversation.id, exc
        )
        _invalidate_meta(conversation.id, key_recent)


# ---- 发送（WS 专用，FR-CHT-04 权威序）----


def send_message(user_id: int, conversation_id: int, payload: dict) -> dict:
    """发消息（WS 专用：``user_id`` 而非 User，handler 已验连接身份）。

    权威序：会话成员校验（9002）→ 消息体校验（9001，含 image_id 归属：
    须为本人 ``purpose=image_message`` 上传，防引用他人图片）→ MySQL 单
    事务（INSERT chat_messages + UPDATE conversations.last_message_*）→
    commit 成功后 Redis recent/meta（失败仅日志）→ 返回 ``{"message": 组装,
    "peer_id": 对端, "client_msg_id": 回带}``（emit 路由用；message:new 与
    message:ack 的组装和发射在 WS handler）。
    """
    if not isinstance(payload, dict):
        raise _fields_error({"body": "消息体必须为 JSON 对象"})
    if isinstance(conversation_id, bool) or not isinstance(conversation_id, int):
        raise _fields_error({"conversation_id": "会话 id 必须为整数"})
    conversation = db.session.get(Conversation, conversation_id)
    if conversation is None or user_id not in (conversation.user_a_id, conversation.user_b_id):
        raise conversation_not_found()
    # 四态门控（写）：pending → 9003（WS message:error 同文）；
    # invalidated/suspended → 9002，入口即拒，不落库、不推对端
    sender = db.session.get(User, user_id)
    peer_id = (
        conversation.user_b_id
        if user_id == conversation.user_a_id
        else conversation.user_a_id
    )
    state = derive_conversation_state(
        conversation, sender, db.session.get(User, peer_id)
    )
    if state in ("invalidated", "suspended"):
        raise conversation_not_found()
    if state == "pending":
        raise ApiError(ErrorCode.CONFLICT, message=PENDING_WRITE_MESSAGE)
    client_msg_id = payload.get("client_msg_id")
    content_type = payload.get("content_type")
    content = payload.get("content")
    image_id = payload.get("image_id")
    fields: dict[str, str] = {}
    if (
        not isinstance(client_msg_id, str)
        or not 1 <= len(client_msg_id) <= CLIENT_MSG_ID_MAX
    ):
        fields["client_msg_id"] = f"去重标识必须为 1-{CLIENT_MSG_ID_MAX} 字符的字符串"
    if content_type not in CHAT_CONTENT_TYPES:
        fields["content_type"] = "消息类型必须为 text 或 image"
    if content_type == "text":
        if not isinstance(content, str) or not 1 <= len(content) <= CONTENT_MAX_CHARS:
            fields["content"] = f"消息内容必须为 1-{CONTENT_MAX_CHARS} 字符"
        if image_id is not None:
            fields["image_id"] = "文本消息不得携带 image_id"
    elif content_type == "image":
        if content is not None:
            fields["content"] = "图片消息的 content 必须为 null"
        if isinstance(image_id, bool) or not isinstance(image_id, int):
            fields["image_id"] = "图片消息必须携带 image_id"
    if fields:
        raise _fields_error(fields)
    stored_content = content
    image = None
    if content_type == "image":
        image = db.session.get(Image, image_id)
        if image is None or image.owner_id != user_id or image.purpose != "image_message":
            raise _fields_error({"image_id": "图片引用无效或不属于本人"})
        # v2.3 A.6：合法绑定事务内置 consumed（unused/unknown → consumed；
        # 失败随事务回滚、解绑不回退）；只控制独立预览，不是绑定资格
        image.preview_state = "consumed"
        stored_content = str(image_id)
    receiver_id = (
        conversation.user_b_id if user_id == conversation.user_a_id else conversation.user_a_id
    )
    now = cst_now()
    message = ChatMessage(
        conversation_id=conversation.id,
        sender_id=user_id,
        receiver_id=receiver_id,
        content_type=content_type,
        content=stored_content,
        created_at=now,
    )
    db.session.add(message)
    db.session.flush()  # 取 message.id 供会话冗余列更新
    previous_message_id = conversation.last_message_id
    conversation.last_message_id = message.id
    conversation.last_message_at = now
    db.session.commit()
    # ---- commit 成功后才碰 Redis（权威序：失败仅日志，不回滚不重发）----
    _cache_message(
        conversation, message, image_id if content_type == "image" else None,
        receiver_id, previous_message_id=previous_message_id,
    )
    image_ref = image.ref_dict() if image is not None else None
    return {
        "message": message.to_dict(image_ref=image_ref),
        "peer_id": receiver_id,
        "client_msg_id": client_msg_id,
    }


def _cache_message(
    conversation: Conversation,
    message: ChatMessage,
    image_id: int | None,
    receiver_id: int,
    *,
    previous_message_id: int | None,
) -> None:
    """Redis recent（LPUSH + LTRIM 0 49）与 meta（对端未读 +1、last_message 覆写）。

    recent 条目字段：message_id / sender_id / content / content_type /
    image_id / created_at / read_at（发送时恒 null；read_at 供 mark_read
    同步改写，保证缓存直读与 MySQL 输出一致）。meta 未读字段按 receiver
    视角选（unread_a = user_a 作为接收方的未读数）。
    """
    entry = {
        "message_id": message.id,
        "sender_id": message.sender_id,
        "content_type": message.content_type,
        "content": message.content if message.content_type == "text" else None,
        "image_id": image_id,
        "created_at": iso8(message.created_at),
        "read_at": None,
    }
    unread_field = "unread_a" if receiver_id == conversation.user_a_id else "unread_b"
    key_recent = recent_key(conversation.id)
    key_meta = meta_key(conversation.id)
    key_version = meta_version_key(conversation.id)
    recent_pending = True
    try:
        client = _chat_redis()
        with client.pipeline(transaction=True) as pipe:
            pipe.lpush(key_recent, json.dumps(entry, ensure_ascii=False))
            pipe.ltrim(key_recent, 0, RECENT_MAX_ITEMS - 1)
            pipe.expire(key_recent, CHAT_META_TTL_SECONDS)
            pipe.execute()
        recent_pending = False
        with client.pipeline(transaction=True) as pipe:
            pipe.watch(key_meta)
            meta = pipe.hgetall(key_meta)
            watermark = meta.get("last_message_id")
            pipe.multi()
            _advance_meta_version(pipe, key_version)
            # 冷键交给 SQL 重建。若读取已按本条消息重建，避免再计一次。
            if meta and watermark != str(message.id):
                previous_watermark = (
                    None if previous_message_id is None else str(previous_message_id)
                )
                if watermark != previous_watermark or not _UNREAD_FIELDS.issubset(meta):
                    pipe.delete(key_meta)
                else:
                    pipe.hincrby(key_meta, unread_field, 1)
                    pipe.hset(key_meta, key="last_message_id", value=message.id)
                    pipe.hset(key_meta, key="last_message_at", value=iso8(message.created_at))
                    pipe.expire(key_meta, CHAT_META_TTL_SECONDS)
            pipe.execute()
    except WatchError:
        _invalidate_meta(conversation.id)
    except Exception as exc:  # noqa: BLE001 - 缓存降级（消息已持久化，决策点 11）
        current_app.logger.warning(
            "消息缓存写入失败（仅日志，MySQL 权威）message_id=%s: %s", message.id, exc
        )
        # Redis 的 EXEC 不回滚已执行的命令，recent 半写时也必须作废。
        _invalidate_meta(conversation.id, *((key_recent,) if recent_pending else ()))
