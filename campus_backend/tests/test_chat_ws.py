"""聊天域 WebSocket 事件层测试（b4be + b5 第 10 步门控）：socketio.test_client
全事件矩阵 + 出站门控并发/故障注入。

覆盖任务卡 §交付物 6 第三项（存量矩阵）与第 10 步新增面：

- 握手矩阵（无效/过期/已注销/banned/管理员/未认证负向 + 正向）+ **tv 版本
  复核与 status→tv 顺序证明**（R9/裁定 4）；
- join 权限与幂等（四态 write 链）、send 全校验链、``message:new``→授权
  对端 SID（契约 v0.3.0「仅向经会话门控授权的对端 SID 投递」）与
  ``message:ack``→发送者路由、``message:read``→``conversation:read`` 同步
  （WS/REST 双路径）、``message:error`` 载荷、presence 推送与不泄露、
  权威序 commit 失败注入；
- **出站门控**：候选枚举/权威读失败 fail-closed、pending/suspended 零新
  授权推送、quarantine 事件守卫、锁内重入注入、CS 内 disconnect 注入、
  锁外窗口 disconnect、双失败→quarantine 转换（S9 生产模式）、ABA 世代、
  watchdog 超预算丢弃、关门先赢（barrier）/提交先赢（t_put<t_bump）边界、
  admin 关门/开门/扫描接线、D4 统计暴露面。

测试隔离纪律（a699ebf9 + 3e744748 两次教训入卡）：**禁止
``monkeypatch.undo()``**——需要恢复注入时用「保存原引用 → 精确 setattr
还原」；异步收尾（reaper 挂钩）在 fake 桩存续期内等待排空
（``_wait_quiet``），杜绝桩拆除后触真实 Redis db4–7。全部用例走内存桩与
``socketio.test_client``，不起真实监听服务器、零外部网络调用。
"""


import contextlib
import logging
import threading
import time

import pytest
from flask_jwt_extended import create_access_token, decode_token

from src.common import security  # noqa: F401  (对齐既有测试 import 习惯)
from src.common.errors import ApiError
from src.common.socketio import (
    SID_USER_REGISTRY,
    T_CS,
    T_DB,
    T_LOCKWAIT,
    T_WAIT,
    Delivery,
    GateDiscarded,
    gate,
    is_quarantined,
)
from src.common.socketio import socketio as sio_singleton
from src.model import ChatMessage, Conversation, User, db
from src.routes import chat_ws
from src.services import conversation_service as cs
from src.services import presence_service as ps
from src.services import user_service


@pytest.fixture()
def pair(school_fixtures, user_factory):
    alice = user_factory(
        username="alice", student_no="2024030101", nickname="爱丽丝",
        school_id=school_fixtures.multi.id, campus_id=school_fixtures.east.id,
        auth_status="approved",
    )
    bob = user_factory(
        username="bob", student_no="2024030102", nickname="鲍勃",
        school_id=school_fixtures.multi.id, campus_id=school_fixtures.east.id,
        auth_status="approved",
    )
    return alice, bob


@pytest.fixture()
def outsider(school_fixtures, user_factory):
    return user_factory(
        username="carol", student_no="2024030103", nickname="卡罗尔",
        school_id=school_fixtures.multi.id, auth_status="approved",
    )


@pytest.fixture()
def admin_user(school_fixtures, user_factory):
    return user_factory(
        username="chatadmin", student_no="2024030199", nickname="管理员丙",
        school_id=school_fixtures.multi.id, auth_status="approved", role="admin",
    )


@pytest.fixture()
def conv_id(pair):
    alice, bob = pair
    summary = cs.get_or_create(db.session.get(User, bob["id"]), {"peer_id": alice["id"]})
    return summary["id"]


def _token(app, user_id: int, **kwargs) -> str:
    """签发**含 tv 声明**的 JWT（握手第③步比对 ``token_version``；与生产
    签发侧 ``security.create_access_token`` 的 additional_claims 同口径）。

    未知用户回退 tv=0（负例走到 1001 用户缺失分支，先于 tv 比对）。需要
    构造落后 tv 的负例时显式传 ``additional_claims={"tv": ...}`` 覆盖。
    """
    with app.app_context():
        user = db.session.get(User, user_id)
        tv = user.token_version if user is not None else 0
        kwargs.setdefault("additional_claims", {"tv": tv})
        return create_access_token(identity=str(user_id), **kwargs)


def _handshake_code(app, auth) -> tuple[int, str] | None:
    """直测握手校验链：返回 (code, message) 或 None（通过）。"""
    with app.app_context():
        try:
            chat_ws._handshake_user(auth)
        except ApiError as err:
            return err.error.code, err.message
        return None


def _alive_records_of(user_id: int) -> list:
    """注册表中该用户的活跃（alive 且未隔离）记录（第 10 步断言口径）。

    断开后的记录按设计保留（世代记忆，ABA 不复活）——「零残留」断言
    必须基于 alive，而非字典键存在性。
    """
    return [
        r for r in list(SID_USER_REGISTRY.values())
        if r.user_id == user_id and r.alive and not r.quarantined
    ]


def _wait_quiet(timeout: float | None = None) -> bool:
    """等待门控 reaper 队列排空且无在途收尾（异步收尾在 fake 桩存续期内
    完成——隔离纪律：不等待会让挂钩在 monkeypatch 拆除后触真实 Redis）。

    上界缺省取钉死阈值 ``T_WAIT``（对账方案 ④D4：阈值成为常量并被引用）。
    """
    deadline = time.time() + (timeout if timeout is not None else T_WAIT)
    while time.time() < deadline:
        if gate.quiet():
            return True
        time.sleep(0.02)
    return False


def _drain(client) -> list[dict]:
    """取走全部已收事件（未连接的拒连 client 不可调 get_received）。"""
    if not client.is_connected():
        return []
    return client.get_received()


def _of(events: list[dict], name: str) -> list[dict]:
    return [e["args"][0] for e in events if e["name"] == name]


def _drain_until(client, name: str, timeout: float | None = None) -> list[dict]:
    """轮询取事件直到出现指定事件或超时（reaper 收尾推送为异步到达）。"""
    deadline = time.time() + (timeout if timeout is not None else T_WAIT)
    events: list[dict] = []
    while time.time() < deadline:
        events = _of(_drain(client), name)
        if events:
            return events
        time.sleep(0.02)
    return []


def _sid_of(client) -> str:
    return sio_singleton.server.manager.sid_from_eio_sid(client.eio_sid, "/")


def _delivery_for(client, user_id: int, event: str, payload: dict) -> Delivery:
    """按客户端当前注册记录构造门控投递任务（并发/故障注入用）。"""
    sid = _sid_of(client)
    return Delivery(
        sid=sid, generation=gate.generation_of(sid), user_id=user_id,
        payload=payload, event=event,
    )


def _reap_finished_event(sid: str, monkeypatch) -> threading.Event:
    """在指定 SID 完成世代推进及业务收尾后发出信号。"""
    finished = threading.Event()
    original_hook = gate._reap_hook
    assert original_hook is not None

    def notify_after_reap(reaped_sid: str) -> None:
        try:
            original_hook(reaped_sid)
        finally:
            if reaped_sid == sid:
                finished.set()

    monkeypatch.setattr(gate, "_reap_hook", notify_after_reap)
    return finished


@contextlib.contextmanager
def _inject_send_packet(action):
    """包裹 ``server._send_eio_packet``（与 test client mock 同为实例属性）。

    隔离纪律：保存原引用 → 精确 setattr 还原（禁 monkeypatch.undo()）。
    ``action`` 在门控 emit 调用栈内（临界区）同步执行。
    """
    orig = sio_singleton.server._send_eio_packet

    def wrapper(eio_sid, pkt):
        action()
        return orig(eio_sid, pkt)

    sio_singleton.server._send_eio_packet = wrapper
    try:
        yield wrapper
    finally:
        sio_singleton.server._send_eio_packet = orig


@pytest.fixture()
def ws(app):
    """socketio.test_client 工厂；用例结束自动 disconnect（停续期线程、清映射）。"""
    created = []

    def _connect(user_dict: dict | None = None, token: str | None = None):
        if token is None:
            token = _token(app, user_dict["id"])
        client = sio_singleton.test_client(app, auth={"token": token})
        created.append(client)
        return client

    yield _connect
    for client in created:
        with contextlib.suppress(Exception):  # 拒连/已断开的 client 清场兜底
            client.disconnect()
    # 隔离卫生：断开触发的 reaper 收尾必须在 fake 桩存续期内排空
    # （不等待会让收尾挂钩在 monkeypatch 拆除后触真实 Redis db4–7）
    assert _wait_quiet(2.0), "reaper 收尾未在隔离窗口内排空"


class TestHandshakeMatrix:
    """五步校验链：JWT(1001/1002/1003) → status(2006) → tv(1003) →
    student(9003) → approved(1004)。"""

    def test_no_token_1001(self, app):
        assert _handshake_code(app, {}) == (1001, "未登录或令牌无效，请重新登录")

    def test_token_not_string_1001(self, app):
        assert _handshake_code(app, {"token": 123})[0] == 1001

    def test_invalid_token_1001(self, app):
        assert _handshake_code(app, {"token": "not-a-jwt"})[0] == 1001

    def test_expired_token_1002(self, app, pair):
        import datetime

        alice, _ = pair
        token = _token(app, alice["id"], expires_delta=datetime.timedelta(seconds=-10))
        code, message = _handshake_code(app, {"token": token})
        assert code == 1002
        assert message == "登录已过期，请重新登录"

    def test_revoked_token_1003(self, app, pair, fake_redis):
        alice, _ = pair
        token = _token(app, alice["id"])
        with app.app_context():
            jti = decode_token(token)["jti"]
        fake_redis.set(f"auth:blacklist:{jti}", "1")
        code, message = _handshake_code(app, {"token": token})
        assert code == 1003
        assert message == "登录已注销，请重新登录"

    def test_unknown_identity_1001(self, app, db_create_all):
        token = _token(app, 99999999)
        assert _handshake_code(app, {"token": token})[0] == 1001

    def test_banned_2006(self, app, pair, school_fixtures, user_factory):
        banned = user_factory(
            username="banned", student_no="2024030190", nickname="封禁者",
            school_id=school_fixtures.multi.id, auth_status="approved", status="banned",
        )
        code, message = _handshake_code(app, {"token": _token(app, banned["id"])})
        assert code == 2006
        assert message == "账号已被封禁"

    def test_admin_9003(self, app, admin_user):
        code, message = _handshake_code(app, {"token": _token(app, admin_user["id"])})
        assert code == 9003
        assert message == "管理员无聊天能力，不能建立聊天连接"

    @pytest.mark.parametrize("status", ["unverified", "pending", "rejected"])
    def test_unapproved_1004(self, app, school_fixtures, user_factory, status):
        user = user_factory(
            username=f"u-{status}", student_no=f"2024030{status[:2]}1",
            nickname=f"未认证{status}", school_id=school_fixtures.multi.id,
            auth_status=status,
        )
        code, message = _handshake_code(app, {"token": _token(app, user["id"])})
        assert code == 1004
        assert message == "请先完成校园认证"

    def test_approved_student_passes(self, app, pair):
        alice, _ = pair
        from src.model import User

        with app.app_context():
            user = chat_ws._handshake_user({"token": _token(app, alice["id"])})
        assert user.id == alice["id"]
        assert isinstance(user, User)


class TestHandshakeVersionCheck:
    """第 10 步：握手 tv 版本复核与 status→tv 顺序证明（R9/裁定 4）。"""

    def test_missing_tv_claim_1003(self, app, pair):
        """直签无 tv 声明（None ≠ token_version）→ 1003。"""
        alice, _ = pair
        with app.app_context():
            token = create_access_token(identity=str(alice["id"]))
        assert _handshake_code(app, {"token": token}) == (
            1003, "登录已注销，请重新登录",
        )

    def test_stale_tv_1003(self, app, pair):
        """tv 声明落后于库内 token_version → 1003。"""
        alice, _ = pair
        with app.app_context():
            db.session.get(User, alice["id"]).token_version = 7
            db.session.commit()
            token = create_access_token(
                identity=str(alice["id"]), additional_claims={"tv": 0})
        assert _handshake_code(app, {"token": token})[0] == 1003

    def test_matching_tv_passes(self, app, pair):
        """tv 一致 → 通过（正例锚定：与生产签发侧声明同口径）。"""
        alice, _ = pair
        assert _handshake_code(app, {"token": _token(app, alice["id"])}) is None

    def test_banned_with_lagging_tv_returns_2006_not_1003(self, app, pair):
        """顺序唯一判据（R8/裁定 3 + R9/be-1）：封禁账号 tv 必然落后——
        此时返回 2006（而非 1003）即证明 status 先于 tv。"""
        alice, _ = pair
        with app.app_context():
            user = db.session.get(User, alice["id"])
            user.status = "banned"
            user.token_version += 1  # ban 事务同款：封禁自增 tv
            db.session.commit()
            token = create_access_token(
                identity=str(alice["id"]), additional_claims={"tv": 0})
        code, message = _handshake_code(app, {"token": token})
        assert code == 2006
        assert message == "账号已被封禁"

    def test_active_with_lagging_tv_returns_1003(self, app, pair):
        """status=active 且 tv 落后（如解封后旧令牌）→ 1003。"""
        alice, _ = pair
        with app.app_context():
            db.session.get(User, alice["id"]).token_version = 3
            db.session.commit()
            token = create_access_token(
                identity=str(alice["id"]), additional_claims={"tv": 0})
        assert _handshake_code(app, {"token": token})[0] == 1003

    def test_same_token_same_code_rest_and_ws(self, app, client, pair, make_auth_header):
        """契约「同一令牌相同失效原因 REST/WS 同码」：ban 后同一令牌
        REST `403/2006` ↔ WS 握手 `2006`；tv 失效令牌 REST `401/1003` ↔
        WS 握手 `1003`。"""
        alice, _ = pair
        with app.app_context():
            user = db.session.get(User, alice["id"])
            user.status = "banned"
            user.token_version += 1
            db.session.commit()
            stale_token = create_access_token(
                identity=str(alice["id"]), additional_claims={"tv": 0})
        # WS 同码（tv 落后的封禁令牌 → status 先行 → 2006）
        assert _handshake_code(app, {"token": stale_token}) == (
            2006, "账号已被封禁")
        res = client.get("/api/users/me", headers={"Authorization": f"Bearer {stale_token}"})
        assert res.status_code == 403
        assert res.get_json()["code"] == 2006
        # tv 失效（active 但落后）→ 两端同 1003
        with app.app_context():
            db.session.get(User, alice["id"]).status = "active"
            db.session.commit()
        assert _handshake_code(app, {"token": stale_token}) == (
            1003, "登录已注销，请重新登录")
        res = client.get("/api/users/me", headers={"Authorization": f"Bearer {stale_token}"})
        assert res.status_code == 401
        assert res.get_json()["code"] == 1003


class TestHandshakeIntegration:
    """拒连事实与在线键副作用（test_client 级）。"""

    def test_valid_connect_sets_online_key(self, ws, pair, fake_redis):
        alice, _ = pair
        client = ws(alice)
        assert client.is_connected()
        assert fake_redis.get(f"chat:online:{alice['id']}") == "1"

    def test_invalid_token_rejected_no_online_key(self, ws, pair, fake_redis):
        alice, _ = pair
        client = ws(token="broken-token")
        assert not client.is_connected()
        assert fake_redis.get(f"chat:online:{alice['id']}") is None

    def test_sid_registered_in_single_registry_and_dead_after_disconnect(
        self, ws, pair, conv_id
    ):
        """注册表唯一（common/socketio.SID_USER_REGISTRY，无第二份）；登记
        时活跃、断开后记录保留但死亡（世代记忆，ABA 不复活）。"""
        alice, _ = pair
        client = ws(alice)
        sid = _sid_of(client)
        rec = SID_USER_REGISTRY.get(sid)
        assert rec is not None and rec.alive and rec.user_id == alice["id"]
        assert rec.quarantined is False
        assert rec.conversation_ids == [conv_id]  # 自动 join 清单已登记
        gen_before = rec.generation
        client.disconnect()
        assert _wait_quiet()
        rec_after = SID_USER_REGISTRY.get(sid)
        assert rec_after is not None and rec_after.alive is False
        assert rec_after.generation == gen_before + 1  # reaper 持锁转世代
        assert _alive_records_of(alice["id"]) == []


class TestAutoJoinAndPresence:
    def test_connect_auto_joins_and_pushes_presence(self, ws, pair, conv_id):
        """connect 自动 join 全部会话 + 对端收 presence:true（各一次）。"""
        alice, bob = pair
        alice_client = ws(alice)
        _drain(alice_client)  # 清掉 alice 连接时的自身事件
        ws(bob)
        presence = _of(_drain(alice_client), "presence:update")
        assert presence == [{"user_id": bob["id"], "online": True}]

    def test_disconnect_pushes_presence_false_and_deletes_key(
        self, ws, pair, conv_id, fake_redis
    ):
        """断开收尾（reaper 挂钩，异步）：presence:false 门控投递 + 在线键 DEL。"""
        alice, bob = pair
        alice_client = ws(alice)
        _drain(alice_client)
        bob_client = ws(bob)
        _drain(alice_client)
        assert fake_redis.get(f"chat:online:{bob['id']}") == "1"
        bob_client.disconnect()
        assert _wait_quiet()
        presence = _of(_drain(alice_client), "presence:update")
        assert presence == [{"user_id": bob["id"], "online": False}]
        assert fake_redis.get(f"chat:online:{bob['id']}") is None

    def test_presence_not_leaked_to_unrelated_user(
        self, ws, pair, outsider, school_fixtures, user_factory
    ):
        """与在线用户无会话的人收不到 presence:update（审查重点 4）。"""
        alice, _ = pair
        stranger = user_factory(
            username="stranger", student_no="2024040401", nickname="陌生同校生",
            school_id=school_fixtures.multi.id, auth_status="approved",
        )
        alice_client = ws(alice)
        _drain(alice_client)
        ws(stranger)  # 与 alice 无会话
        assert _of(_drain(alice_client), "presence:update") == []

    def test_new_conversation_join_extends_presence_scope(self, ws, pair, conv_id):
        """conversation:join 登记注册表后，断开收尾对该会话同样推送。"""
        alice, bob = pair
        alice_client = ws(alice)
        _drain(alice_client)
        bob_client = ws(bob)
        _drain(alice_client)
        _drain(bob_client)  # bob connect 时的房间推送（含本人）
        bob_client.emit("conversation:join", {"conversation_id": conv_id})
        assert _drain(bob_client) == []  # join 成功无回执
        rec = gate.record_of(_sid_of(bob_client))
        assert rec is not None and conv_id in rec.conversation_ids
        bob_client.disconnect()
        assert _wait_quiet()
        presence = _of(_drain(alice_client), "presence:update")
        assert presence == [{"user_id": bob["id"], "online": False}]


class TestConversationJoin:
    def test_member_join_ok_and_idempotent(self, ws, pair, conv_id):
        alice, _ = pair
        client = ws(alice)
        _drain(client)  # 本人 connect 时的自身 presence 推送（房间语义）
        client.emit("conversation:join", {"conversation_id": conv_id})
        client.emit("conversation:join", {"conversation_id": conv_id})  # 幂等
        assert _drain(client) == []  # 成功无回执、无 error

    def test_outsider_join_9002(self, ws, outsider, conv_id):
        client = ws(outsider)
        client.emit("conversation:join", {"conversation_id": conv_id})
        errors = _of(_drain(client), "message:error")
        assert len(errors) == 1
        assert errors[0]["code"] == 9002
        assert errors[0]["message"] == "会话不存在"

    def test_join_not_exists_9002(self, ws, pair):
        alice, _ = pair
        client = ws(alice)
        client.emit("conversation:join", {"conversation_id": 999999})
        errors = _of(_drain(client), "message:error")
        assert errors[0]["code"] == 9002

    def test_join_bad_id_9001(self, ws, pair, conv_id):
        alice, _ = pair
        client = ws(alice)
        client.emit("conversation:join", {"conversation_id": "abc"})
        errors = _of(_drain(client), "message:error")
        assert errors[0]["code"] == 9001


class TestMessageSend:
    def _send(self, client, conv_id, **overrides):
        payload = {
            "client_msg_id": "cmid-1",
            "conversation_id": conv_id,
            "content": "hello",
            "content_type": "text",
            "image_id": None,
        }
        payload.update(overrides)
        payload.setdefault("content", None if payload.get("content_type") == "image" else "hello")
        if payload.get("content_type") == "image":
            payload["content"] = None
        client.emit("message:send", payload)
        return payload

    def test_text_message_routes_new_and_ack(
        self, ws, pair, conv_id, fake_redis
    ):
        """message:new → 仅授权对端 SID（契约 v0.3.0「仅向经会话门控授权的
        对端 SID 投递」；发送者本人不再收自身 message:new——旧 v0.2.0 房间
        口径已废止，b5fe 前端对 sender_id==me 的 new 亦不渲染）；
        message:ack → 仅发送者本人 sid。"""
        alice, bob = pair
        alice_client, bob_client = ws(alice), ws(bob)
        _drain(alice_client)
        _drain(bob_client)
        self._send(alice_client, conv_id, content="hi", client_msg_id="cid-42")

        # threading 模式下 client.emit 同步执行 handler、事件在返回前已全部
        # 入队：负向断言必须基于首次 drain 的完整事件列表过滤（二次 drain
        # 恒空、无区分力——审查 B-1）
        sender_events = _drain(alice_client)
        peer_events = _drain(bob_client)

        ack = _of(sender_events, "message:ack")
        assert len(ack) == 1
        assert ack[0]["client_msg_id"] == "cid-42"
        assert ack[0]["conversation_id"] == conv_id
        assert ack[0]["message_id"] > 0 and ack[0]["created_at"]
        # 发送者本人零 message:new（逐 SID 门控按契约受众筛选）
        assert _of(sender_events, "message:new") == []

        new = _of(peer_events, "message:new")
        assert len(new) == 1
        assert new[0] == {
            "conversation_id": conv_id,
            "message_id": ack[0]["message_id"],
            "sender_id": alice["id"],
            "content": "hi",
            "content_type": "text",
            "image": None,
            "created_at": ack[0]["created_at"],
        }
        assert _of(peer_events, "message:ack") == []  # 对端不收 ack（首次 drain 实证）

        assert db.session.get(ChatMessage, ack[0]["message_id"]).content == "hi"
        assert fake_redis.llen(cs.recent_key(conv_id)) == 1

    def test_image_message_payload(self, ws, pair, conv_id, db_create_all):
        from src.model import Image

        alice, _ = pair
        image = Image(
            owner_id=alice["id"], path="image_message/2026-10/i.png",
            mime="image/png", size_bytes=9, sha256="b" * 64, purpose="image_message",
        )
        db.session.add(image)
        db.session.commit()
        alice_client, bob_client = ws(alice), ws(pair[1])
        _drain(alice_client)
        _drain(bob_client)
        self._send(
            alice_client, conv_id, content_type="image", image_id=image.id, content=None
        )
        new = _of(_drain(bob_client), "message:new")
        assert new[0]["content_type"] == "image"
        assert new[0]["content"] is None
        assert new[0]["image"] == {"id": image.id, "url": f"/api/images/{image.id}"}

    @pytest.mark.parametrize(
        "overrides,field",
        [
            ({"content": ""}, "content"),
            ({"content": "x" * 2001}, "content"),
            ({"content_type": "voice"}, "content_type"),
            ({"content_type": "image"}, "image_id"),
            ({"content_type": "image", "content": "x", "image_id": 5}, "content"),
            ({"content_type": "text", "image_id": 5}, "image_id"),
        ],
    )
    def test_field_validation_9001_no_side_effect(
        self, ws, pair, conv_id, fake_redis, overrides, field
    ):
        """校验失败：不落库、不推送对端（失败语义 §5.3）。"""
        alice, bob = pair
        alice_client, bob_client = ws(alice), ws(bob)
        _drain(alice_client)
        _drain(bob_client)
        self._send(alice_client, conv_id, **overrides)
        errors = _of(_drain(alice_client), "message:error")
        assert len(errors) == 1 and errors[0]["code"] == 9001
        assert errors[0]["client_msg_id"] == "cmid-1"
        assert errors[0]["conversation_id"] == conv_id
        assert _of(_drain(bob_client), "message:new") == []
        assert db.session.query(ChatMessage).count() == 0
        assert fake_redis.lists.get(cs.recent_key(conv_id)) in (None, [])

    def test_client_msg_id_too_long_9001(self, ws, pair, conv_id):
        alice, _ = pair
        client = ws(alice)
        client.emit("message:send", {
            "client_msg_id": "x" * 65, "conversation_id": conv_id,
            "content": "ok", "content_type": "text", "image_id": None,
        })
        assert _of(_drain(client), "message:error")[0]["code"] == 9001

    def test_image_referring_others_image_9001(self, ws, pair, conv_id, db_create_all):
        from src.model import Image

        alice, bob = pair
        others = Image(
            owner_id=bob["id"], path="image_message/2026-10/y.png",
            mime="image/png", size_bytes=9, sha256="c" * 64, purpose="image_message",
        )
        db.session.add(others)
        db.session.commit()
        client = ws(alice)
        client.emit("message:send", {
            "client_msg_id": "c", "conversation_id": conv_id, "content": None,
            "content_type": "image", "image_id": others.id,
        })
        errors = _of(_drain(client), "message:error")
        assert errors[0]["code"] == 9001

    def test_image_with_product_purpose_9001(self, ws, pair, conv_id, db_create_all):
        from src.model import Image

        alice, _ = pair
        product_img = Image(
            owner_id=alice["id"], path="product/2026-10/z.png",
            mime="image/png", size_bytes=9, sha256="d" * 64, purpose="product",
        )
        db.session.add(product_img)
        db.session.commit()
        client = ws(alice)
        client.emit("message:send", {
            "client_msg_id": "c", "conversation_id": conv_id, "content": None,
            "content_type": "image", "image_id": product_img.id,
        })
        assert _of(_drain(client), "message:error")[0]["code"] == 9001

    def test_outsider_send_9002(self, ws, outsider, conv_id):
        client = ws(outsider)
        client.emit("message:send", {
            "client_msg_id": "c", "conversation_id": conv_id,
            "content": "x", "content_type": "text", "image_id": None,
        })
        errors = _of(_drain(client), "message:error")
        assert errors[0]["code"] == 9002
        assert errors[0]["message"] == "会话不存在"

    def test_send_not_exists_conversation_9002(self, ws, pair):
        alice, _ = pair
        client = ws(alice)
        client.emit("message:send", {
            "client_msg_id": "c", "conversation_id": 999999,
            "content": "x", "content_type": "text", "image_id": None,
        })
        assert _of(_drain(client), "message:error")[0]["code"] == 9002

    def test_commit_failure_no_redis_no_emit(self, ws, pair, conv_id, fake_redis, monkeypatch):
        """权威序注入：commit 失败 → 无 Redis 写、无 new/ack、9005 回执。"""
        alice, bob = pair
        alice_client, bob_client = ws(alice), ws(bob)
        _drain(alice_client)
        _drain(bob_client)
        from src.model import db as _db

        def _boom():
            raise RuntimeError("模拟 MySQL commit 失败")

        monkeypatch.setattr(_db.session, "commit", _boom)
        self._send(alice_client, conv_id)
        errors = _of(_drain(alice_client), "message:error")
        assert errors[0]["code"] == 9005
        assert _of(_drain(alice_client), "message:ack") == []
        assert _of(_drain(bob_client), "message:new") == []
        assert fake_redis.lists.get(cs.recent_key(conv_id)) in (None, [])
        _db.session.rollback()


class TestMessageRead:
    def test_ws_read_emits_conversation_read(self, ws, pair, conv_id):
        """message:read → 门控投递 conversation:read（授权对端渲染已读勾选）。"""
        alice, bob = pair
        sent = cs.send_message(alice["id"], conv_id, {
            "client_msg_id": "c", "content": "hi", "content_type": "text", "image_id": None,
        })
        alice_client, bob_client = ws(alice), ws(bob)
        _drain(alice_client)
        _drain(bob_client)
        bob_client.emit("message:read", {"conversation_id": conv_id, "last_message_id": None})
        reads = _of(_drain(alice_client), "conversation:read")
        assert len(reads) == 1
        payload = reads[0]
        assert payload["conversation_id"] == conv_id
        assert payload["reader_id"] == bob["id"]
        assert payload["last_read_message_id"] == sent["message"]["id"]
        assert payload["read_at"]
        row = db.session.get(ChatMessage, sent["message"]["id"])
        assert row.read_at is not None

    def test_ws_read_with_explicit_last_id(self, ws, pair, conv_id):
        alice, bob = pair
        first = cs.send_message(alice["id"], conv_id, {
            "client_msg_id": "c1", "content": "1", "content_type": "text", "image_id": None,
        })
        cs.send_message(alice["id"], conv_id, {
            "client_msg_id": "c2", "content": "2", "content_type": "text", "image_id": None,
        })
        bob_client = ws(bob)
        _drain(bob_client)
        bob_client.emit("message:read", {
            "conversation_id": conv_id, "last_message_id": first["message"]["id"],
        })
        rows = {m.id: m.read_at for m in db.session.query(ChatMessage).all()}
        assert rows[first["message"]["id"]] is not None
        assert all(v is None for k, v in rows.items() if k != first["message"]["id"])

    def test_rest_read_also_emits_conversation_read(
        self, ws, client, pair, conv_id, make_auth_header
    ):
        """REST read 与 WS read 两条上报路径行为一致（§链.4）。"""
        alice, bob = pair
        cs.send_message(alice["id"], conv_id, {
            "client_msg_id": "c", "content": "hi", "content_type": "text", "image_id": None,
        })
        alice_client = ws(alice)
        _drain(alice_client)
        res = client.post(
            f"/api/conversations/{conv_id}/read", headers=make_auth_header(bob["id"])
        )
        assert res.status_code == 200
        reads = _of(_drain(alice_client), "conversation:read")
        assert len(reads) == 1
        assert reads[0]["reader_id"] == bob["id"]

    def test_ws_read_outsider_9002(self, ws, outsider, conv_id):
        client = ws(outsider)
        client.emit("message:read", {"conversation_id": conv_id, "last_message_id": None})
        errors = _of(_drain(client), "message:error")
        assert errors[0]["code"] == 9002

    def test_ws_read_bad_conversation_id_9001(self, ws, pair):
        alice, _ = pair
        client = ws(alice)
        client.emit("message:read", {"conversation_id": "x"})
        assert _of(_drain(client), "message:error")[0]["code"] == 9001


class TestConnectEstablishGuard:
    """审查 S-1：connect 建立段 / disconnect 的未预期异常兜底。

    注入点选 mock（不依赖真实故障）：建立段异常 → 9005 ``message:error``
    回执（门控自回执：SID 已在串行窗口登记 → 可达）+ 安全拒连 + 半建立
    状态零活跃残留，进程不崩；disconnect 为受控 handler（只标记），收尾
    清理异常仅结构化日志（连接已断无回执通道）。
    """

    def test_connect_establish_error_9005_refuse_and_recover(
        self, ws, pair, fake_redis, monkeypatch
    ):
        """自动 join 查询注入异常：9005 可达、拒连、零活跃残留、可恢复。"""
        alice, bob = pair

        def _boom(user_id):
            raise RuntimeError("注入异常：自动 join 查询失败")

        original_conversation_ids_of = cs.conversation_ids_of
        monkeypatch.setattr(cs, "conversation_ids_of", _boom)
        client = ws(alice)
        # 安全断开（拒连）：连接未建立，get_received 不可用，直读 queue
        # （args 形态与 _of 取值一致：payload 在 args[0]）
        assert not client.is_connected()
        errors = [e["args"][0] for e in client.queue if e["name"] == "message:error"]
        assert errors == [{"code": 9005, "message": "服务开小差了，请稍后重试"}]
        # 半建立状态零残留：登记已撤销（无活跃记录）、在线键未写
        assert _alive_records_of(alice["id"]) == []
        assert fake_redis.get(f"chat:online:{alice['id']}") is None
        # 进程不崩：异常仅断当前连接，服务与同用户重连均正常
        # b5be 隔离卫生修正（a699ebf9 同理残留）：改回**只恢复 conversation_ids_of**
        # ——monkeypatch.undo() 会连 autouse fake_redis 桩一并拆掉，其后重连的
        # presence 路径触真实 Redis db4/7；只精确还原本用例注入的目标。
        monkeypatch.setattr(cs, "conversation_ids_of", original_conversation_ids_of)
        assert ws(bob).is_connected()
        assert ws(alice).is_connected()

    def test_connect_establish_error_after_registration_cleans_ctx(
        self, ws, pair, conv_id, fake_redis, monkeypatch
    ):
        """登记后（presence 段）注入异常：拒连且登记撤销（无活跃记录）。

        拒连路径由 python-socketio 直接 manager.disconnect、不再触发
        disconnect handler，半建立登记必须由建立段兜底撤销（S-1）。
        """

        def _boom(user_id):
            raise RuntimeError("注入异常：presence 登记失败")

        monkeypatch.setattr(ps, "on_connect", _boom)
        client = ws(pair[0])
        assert not client.is_connected()
        assert _alive_records_of(pair[0]["id"]) == []

    def test_disconnect_error_logs_only_without_raise(
        self, ws, pair, conv_id, fake_redis, monkeypatch, caplog
    ):
        """断开收尾清理异常：仅结构化日志（带栈），不向调用方抛出；
        清理失败不推送（既有语义）。"""
        alice, bob = pair
        alice_client = ws(alice)
        _drain(alice_client)
        bob_client = ws(bob)
        _drain(alice_client)

        def _boom(user_id):
            raise RuntimeError("注入异常：在线键删除失败")

        monkeypatch.setattr(ps, "on_disconnect", _boom)
        with caplog.at_level(logging.ERROR, logger="src.routes.chat_ws"):
            bob_client.disconnect()  # 受控 handler 只标记；清理在收尾挂钩
            assert _wait_quiet()     # 收尾挂钩在桩存续期内执行完毕
        # 无回执通道：登记死亡、DEL 与 presence:false 均未发出（仅日志）
        assert _alive_records_of(bob["id"]) == []
        assert fake_redis.get(f"chat:online:{bob['id']}") == "1"
        assert _of(_drain(alice_client), "presence:update") == []
        records = [r for r in caplog.records if "disconnect" in r.getMessage()]
        assert records and records[0].exc_info is not None


class TestGateQuarantineGuard:
    """quarantine 入站事件守卫与出站终态（第 10 步 + E1 S9 纪律）。"""

    def test_quarantined_sid_events_rejected_without_receipt(self, ws, pair, conv_id):
        """``is_quarantined`` 单一查询点：隔离 SID 的入站事件拒绝且零回执
        （契约「已关闭或不具备接收条件的 SID 不因回执复活」）。"""
        alice, _ = pair
        client = ws(alice)
        _drain(client)
        sid = _sid_of(client)
        assert gate.mark_quarantined(sid) is True  # 受控转换 API（锁内 O(1)）
        assert is_quarantined(sid) is True
        client.emit("conversation:join", {"conversation_id": conv_id})
        assert _drain(client) == []  # 守卫拒绝：无回执、无 join
        assert gate_stats_epoch_keys()["rejected_quarantined"] >= 1

    def test_mark_quarantined_unknown_sid_false(self):
        assert gate.mark_quarantined("sid-not-registered") is False


class TestGateDeliveryAuthority:
    """phase② 权威读 fail-closed（D2/D3）与 pending/suspended 零新授权推送。"""

    def test_authority_failure_drops_downstream_with_rest_compensation(
        self, ws, client, pair, conv_id, make_auth_header, monkeypatch
    ):
        """权威查询异常 → 拒绝（零对端下行、消息已落库）→ REST 历史
        补偿闭环（对账方案 ②2.4：拒投不补发，数据经 REST 补偿）。"""
        alice, bob = pair
        alice_client, bob_client = ws(alice), ws(bob)
        _drain(alice_client)
        _drain(bob_client)

        def _boom(conversation_id, member_ids):
            raise RuntimeError("注入异常：权威读失败")

        original = cs.ws_conversation_authority
        monkeypatch.setattr(cs, "ws_conversation_authority", _boom)
        bob_client.emit("message:send", {
            "client_msg_id": "c-a", "conversation_id": conv_id,
            "content": "权威读失败的一条", "content_type": "text", "image_id": None,
        })
        monkeypatch.setattr(cs, "ws_conversation_authority", original)
        # 发送者 ack（自回执，独立权威路径）照常；对端零下行
        ack = _of(_drain(bob_client), "message:ack")
        assert len(ack) == 1
        assert _of(_drain(alice_client), "message:new") == []
        # 消息已落库（send commit 先于投递）且 REST 历史可补偿
        row = db.session.get(ChatMessage, ack[0]["message_id"])
        assert row is not None and row.content == "权威读失败的一条"
        res = client.get(
            f"/api/conversations/{conv_id}/messages",
            headers=make_auth_header(alice["id"]),
        )
        assert res.status_code == 200
        items = res.get_json()["data"]["items"]
        assert any(m["id"] == ack[0]["message_id"] for m in items)
        assert gate_stats_epoch_keys()["rejected_auth_failed"] >= 1

    def test_authority_timeout_is_deterministic_rejection(
        self, ws, pair, conv_id, monkeypatch
    ):
        """权威读超时 → REJECTED_DB_TIMEOUT（终态确定）；业务推送零投递，
        发送者 ack 走独立自回执权威路径照常到达。"""
        alice, bob = pair
        alice_client, bob_client = ws(alice), ws(bob)
        _drain(alice_client)
        _drain(bob_client)

        def _timeout(conversation_id, member_ids):
            raise TimeoutError(f"authoritative read exceeded {T_DB}s budget")

        monkeypatch.setattr(cs, "ws_conversation_authority", _timeout)
        alice_client.emit("message:send", {
            "client_msg_id": "c-t", "conversation_id": conv_id,
            "content": "超时的一条", "content_type": "text", "image_id": None,
        })
        ack = _of(_drain(alice_client), "message:ack")
        assert len(ack) == 1  # 自回执独立权威（ws_self_authority 未注入）
        assert _of(_drain(bob_client), "message:new") == []
        assert gate_stats_epoch_keys()["rejected_db_timeout"] >= 1

    def test_pending_conversation_zero_push_then_verified_recover(
        self, ws, pair, conv_id
    ):
        """pending 只读：双方全部 SID 不得新授权投递 presence:update；
        核验转 verified 后恢复（presence 裁定 + R8/裁定 2）。"""
        alice, bob = pair
        alice_client = ws(alice)
        _drain(alice_client)
        conv = db.session.get(Conversation, conv_id)
        prev_state = conv.history_audit_state
        conv.history_audit_state = "pending"
        db.session.commit()
        bob_client = ws(bob)
        _drain(bob_client)
        assert _of(_drain(alice_client), "presence:update") == []  # 零下行
        assert gate_stats_epoch_keys()["rejected_state"] >= 1
        db.session.get(Conversation, conv_id).history_audit_state = prev_state
        db.session.commit()
        # verified 恢复：清掉 bob 断开收尾的 presence:false 后重连
        bob_client.disconnect()
        assert _wait_quiet()
        _drain(alice_client)
        ws(bob)  # 重连重新完整握手 + 逐会话授权
        presence = _drain_until(alice_client, "presence:update")
        assert presence == [{"user_id": bob["id"], "online": True}]

    def test_suspended_after_revoke_blocks_entry_and_push(
        self, ws, pair, conv_id, admin_user
    ):
        """撤销认证 → 撤销方 SID 扫除断开；suspended 会话对端入口 9002、
        零下行（R9/be-2 分码：对端视角 9002）。"""
        alice, bob = pair
        alice_client, bob_client = ws(alice), ws(bob)
        _drain(alice_client)
        _drain(bob_client)
        bob_sid = _sid_of(bob_client)  # 扫描后 manager 映射被移除，先取
        admin = db.session.get(User, admin_user["id"])
        user_service.admin_revoke_certification(admin, bob["id"])
        assert _wait_quiet()
        # 扫描断开 + quarantine（清理失败可疑态不复活）
        assert _alive_records_of(bob["id"]) == []
        rec = SID_USER_REGISTRY.get(bob_sid)
        assert rec is not None and rec.quarantined is True and rec.alive is False
        # 对端入口 9002 + 零下行
        alice_client.emit("message:send", {
            "client_msg_id": "c-s", "conversation_id": conv_id,
            "content": "x", "content_type": "text", "image_id": None,
        })
        errors = _of(_drain(alice_client), "message:error")
        assert errors and errors[0]["code"] == 9002
        assert _of(_drain(bob_client), "message:new") == []


class TestGateConcurrency:
    """门控并发与故障注入（E1 场景的生产面等价验证；真实多设备/多进程
    与 flock 子进程互斥移交 int5——分账，不虚勾）。"""

    def test_epoch_bump_rejects_in_flight_delivery_barrier(self, ws, pair, conv_id):
        """场景⑥ 关门先赢（barrier）：T1 完成 phase① 后阻塞，T2 关门
        bump，T1 陈旧权威读 + 锁内重验 → REJECTED_EPOCH、零投递、无补发。"""
        alice, bob = pair
        alice_client, bob_client = ws(alice), ws(bob)
        _drain(alice_client)
        _drain(bob_client)
        deliveries = gate.snapshot_candidates([alice["id"], bob["id"]])
        assert len(deliveries) == 2
        for d in deliveries:
            d.event = "presence:update"
            d.payload = {"user_id": alice["id"], "online": True}
        barrier = threading.Barrier(2)
        outcomes: list[list[Delivery]] = []

        def t1_flow():
            # deliver_batch：phase① 快照 → 锁外权威读（在 barrier 处阻塞）
            # → phase③ 重验
            def stale_authority():
                barrier.wait(timeout=T_WAIT)
                barrier.wait(timeout=T_WAIT)
                return "active"  # 模拟 RR 旧快照（权威读未见过关门）

            outcomes.append(gate.deliver_batch(deliveries, auth_fn=stale_authority))

        t1 = threading.Thread(target=t1_flow, name="s6-t1")
        t1.start()
        barrier.wait(timeout=T_WAIT)       # T1 已进入 phase② 权威读
        epoch_before = gate.epoch
        gate.close_gate([])                # T2 关门 bump（纯 bump 归因唯一化）
        gate.open_gate([])
        barrier.wait(timeout=T_WAIT)       # 放行 T1
        t1.join(timeout=T_WAIT)
        assert not t1.is_alive()
        assert gate.epoch >= epoch_before + 2
        assert outcomes and outcomes[0] == []  # 零投递
        assert all(d.result == "REJECTED_EPOCH" for d in deliveries)
        assert _of(_drain(alice_client), "presence:update") == []
        assert _of(_drain(bob_client), "presence:update") == []
        assert gate_stats_epoch_keys()["rejected_epoch"] >= 1

    def test_commit_first_wins_boundary(self, ws, pair, conv_id):
        """场景⑥ 提交先赢变体（B2）：T1 持锁 emit（注入慢提交窗口）期间
        T2 启动关门——关门持同一把锁只能排在提交后：``t_put < t_bump``，
        恰一帧（历史信号，不撤回）。"""
        alice, bob = pair
        alice_client, bob_client = ws(alice), ws(bob)
        _drain(alice_client)
        _drain(bob_client)
        delivery = _delivery_for(
            bob_client, bob["id"], "message:error", {"code": 9005, "message": "x"})
        inj = {"on": False}

        def slow_emit():
            if inj["on"]:
                time.sleep(0.25)

        bump_time: list[float] = []

        def t2_close():
            bump_time.append(gate.close_gate([]))

        t2 = threading.Thread(target=t2_close, name="s6c-t2")
        with _inject_send_packet(slow_emit):
            inj["on"] = True
            gate.deliver_batch(
                [delivery], auth_fn=lambda: "active",
                on_lock_acquired=t2.start,
            )
            t2.join(timeout=T_WAIT)
            inj["on"] = False
        assert delivery.result == "DELIVERED"
        assert bump_time and delivery.t_commit < bump_time[0]  # t_put < t_bump
        frames = _drain_until(bob_client, "message:error")
        assert len(frames) == 1  # 恰一次，不重复
        assert gate_stats_epoch_keys()["gate_closes"] >= 1

    def test_reentrant_deliver_rejected_inside_critical_section(
        self, ws, pair, conv_id
    ):
        """场景① 锁内重入注入：临界区内再入 deliver → REJECTED_RECURSIVE
        （无死锁）；外层 DELIVERED 且恰一帧；被注入目标的 SID 零帧。"""
        alice, bob = pair
        alice_client, bob_client = ws(alice), ws(bob)
        _drain(alice_client)
        _drain(bob_client)
        outer = _delivery_for(
            alice_client, alice["id"], "message:error", {"code": 9005, "message": "o"})
        inner_holder: list[Delivery] = []
        inj = {"on": False}

        def inject_reentry():
            if inj["on"] and not inner_holder:
                inner = _delivery_for(
                    bob_client, bob["id"], "message:error", {"code": 1, "message": "i"})
                inner_holder.append(inner)
                gate.deliver_with_snapshot(inner, auth_fn=lambda: "active")

        started = time.time()
        with _inject_send_packet(inject_reentry):
            inj["on"] = True
            gate.deliver_with_snapshot(outer, auth_fn=lambda: "active")
            inj["on"] = False
        elapsed = time.time() - started
        assert elapsed < 5.0  # 无死锁（E1 场景① 判据）
        assert inner_holder[0].result == "REJECTED_RECURSIVE"
        assert outer.result == "DELIVERED"
        assert len(_drain_until(alice_client, "message:error")) == 1
        assert _drain(bob_client) == []  # 注入目标零误投递

    def test_disconnect_injected_inside_critical_section_is_controlled(
        self, ws, pair, conv_id
    ):
        """场景①/②：临界区内注入 ``Server.disconnect`` ——受控 handler
        O(1) 标记 + 入队，无死锁；外层投递 fail-closed 终态、不崩进程。"""
        alice, _ = pair
        alice_client = ws(alice)
        _drain(alice_client)
        alice_sid = _sid_of(alice_client)
        outer = _delivery_for(
            alice_client, alice["id"], "message:error", {"code": 9005, "message": "d"})
        inj = {"on": False}

        def inject_disconnect():
            if inj["on"]:
                sio_singleton.server.disconnect(alice_sid, namespace="/")

        started = time.time()
        with _inject_send_packet(inject_disconnect):
            inj["on"] = True
            gate.deliver_with_snapshot(outer, auth_fn=lambda: "active")
            inj["on"] = False
        assert time.time() - started < 5.0  # 无死锁
        assert outer.result in ("REJECTED_CLOSED_UNCERTAIN", "REJECTED_CLOSED")
        assert _wait_quiet()
        rec = gate.record_of(alice_sid)
        assert rec is not None and rec.alive is False  # 受控标记已转世代

    def test_disconnect_injected_out_of_lock_window(
        self, ws, pair, conv_id, monkeypatch
    ):
        """场景② 锁外断连：phase③ 先看到 dead mark，reaper 随后转世代。"""
        alice, bob = pair
        alice_client, bob_client = ws(alice), ws(bob)
        _drain(alice_client)
        _drain(bob_client)
        delivery = _delivery_for(
            bob_client, bob["id"], "message:error", {"code": 9005, "message": "w"})
        bob_sid, gen_before = delivery.sid, delivery.generation
        allow_generation_bump = threading.Event()
        reap_finished = _reap_finished_event(bob_sid, monkeypatch)
        original_unregister = gate.unregister_generation

        def unregister_after_recheck(sid: str):
            # reaper 此时尚未取得推进世代所需的门控锁。
            if sid == bob_sid:
                allow_generation_bump.wait()
            return original_unregister(sid)

        def authority_with_disconnect():
            sio_singleton.server.disconnect(bob_sid, namespace="/")
            return cs.ws_self_authority(bob["id"])

        monkeypatch.setattr(gate, "unregister_generation", unregister_after_recheck)
        try:
            gate.deliver_with_snapshot(delivery, auth_fn=authority_with_disconnect)
            assert delivery.result == "REJECTED_CLOSED"
            assert delivery.detail.startswith("dead mark: ")
            assert delivery.t_commit == 0.0
            assert _drain(bob_client) == []
        finally:
            allow_generation_bump.set()
            reaped = reap_finished.wait(timeout=T_WAIT)
        assert reaped, "reaper 未完成断连收尾"
        rec = gate.record_of(bob_sid)
        assert rec.alive is False
        assert rec.generation == gen_before + 1

    def test_disconnect_injected_out_of_lock_window_after_reaper_generation_bump(
        self, ws, pair, conv_id, monkeypatch
    ):
        """场景② 锁外断连：reaper 先转世代，phase③ 拒绝旧世代投递。"""
        alice, bob = pair
        alice_client, bob_client = ws(alice), ws(bob)
        _drain(alice_client)
        _drain(bob_client)
        delivery = _delivery_for(
            bob_client, bob["id"], "message:error", {"code": 9005, "message": "w"})
        bob_sid, gen_before = delivery.sid, delivery.generation
        reap_finished = _reap_finished_event(bob_sid, monkeypatch)

        def authority_with_disconnect():
            sio_singleton.server.disconnect(bob_sid, namespace="/")
            assert reap_finished.wait(timeout=T_WAIT), "reaper 未完成断连收尾"
            return cs.ws_self_authority(bob["id"])

        gate.deliver_with_snapshot(delivery, auth_fn=authority_with_disconnect)
        assert delivery.result == "REJECTED_GENERATION", delivery.detail
        assert delivery.t_commit == 0.0
        assert _drain(bob_client) == []
        rec = gate.record_of(bob_sid)
        assert rec.alive is False
        assert rec.generation == gen_before + 1

    def test_aba_old_generation_never_delivered_to_new_connection(
        self, ws, pair, conv_id
    ):
        """场景④ ABA：快照后真实断开重连（新 SID/新世代），旧投递
        REJECTED_GENERATION、新连接零帧；世代单调不回退。"""
        alice, _ = pair
        alice_client = ws(alice)
        _drain(alice_client)
        old_sid = _sid_of(alice_client)
        old_gen = gate.generation_of(old_sid)
        stale = Delivery(
            sid=old_sid, generation=old_gen, user_id=alice["id"],
            payload={"code": 1, "message": "stale"}, event="message:error",
        )
        assert gate.phase1_snapshot(stale)  # phase① 快照（E1 S4 同款时点）
        alice_client.disconnect()
        assert _wait_quiet()
        new_client = ws(alice)
        _drain(new_client)  # 清掉重连自身的 presence:true（含本人语义）
        new_sid = _sid_of(new_client)
        assert new_sid != old_sid
        # 旧记录世代被 reaper 推进（同 SID 维度单调；新 SID 世代从 1 起）
        assert SID_USER_REGISTRY[old_sid].generation == old_gen + 1
        gate.phase23_commit(stale, auth_fn=lambda: "active")
        assert stale.result == "REJECTED_GENERATION"
        assert _drain(new_client) == []  # 旧投递不落新连接
        # 同字面 SID 复用模拟（模块级）：世代绝不复用/回退
        dup = "dup-sid-literal"
        g1 = gate.register(dup, alice["id"])
        gate.unregister_generation(dup)
        g2 = gate.register(dup, alice["id"])
        assert g2 > g1
        stale_dup = Delivery(
            sid=dup, generation=g1, user_id=alice["id"],
            payload={"code": 2, "message": "dup"}, event="message:error")
        gate.deliver_with_snapshot(stale_dup, auth_fn=lambda: "active")
        assert stale_dup.result == "REJECTED_GENERATION"

    def test_double_failure_cleanup_keeps_quarantine_s9_mode(
        self, ws, pair, conv_id
    ):
        """R2 出账生产落地（S9 模式）：真实 ``Server.disconnect`` 清理路径
        内逐房间 ``basic_leave_room`` 失败 → 异常冒出至收尾线程
        （``disconnect_user_sockets``）→ 保持 quarantine（单向不撤销）→
        reaper 持锁转世代；该 SID 投递终态 ``REJECTED_QUARANTINED`` 且零
        下行；另一 SID 正常投递（失败隔离）。"""
        alice, bob = pair
        alice_client, bob_client = ws(alice), ws(bob)
        _drain(alice_client)
        _drain(bob_client)
        bob_sid = _sid_of(bob_client)
        orig_leave = sio_singleton.server.manager.basic_leave_room
        armed = {"on": False}
        failed_rooms: list[str] = []

        def failing_basic_leave_room(sid, namespace, room):
            if armed["on"] and sid == bob_sid:
                failed_rooms.append(room)
                raise RuntimeError("injected basic_leave_room failure")
            return orig_leave(sid, namespace, room)

        sio_singleton.server.manager.basic_leave_room = failing_basic_leave_room
        gen_before = gate.generation_of(bob_sid)
        try:
            armed["on"] = True
            # commit → 扫描顺序约定（§链.3）：扫描内部真实清理路径注入失败
            succeeded = ws_sweep_count(bob["id"])
        finally:
            armed["on"] = False
            sio_singleton.server.manager.basic_leave_room = orig_leave
        assert failed_rooms  # 注入在真实逐房间清理调用点命中
        assert succeeded == 0  # 清理失败不计成功（S9：异常冒出至收尾线程）
        assert _wait_quiet()
        rec = gate.record_of(bob_sid)
        assert rec is not None and rec.quarantined is True  # 单向保留
        assert rec.alive is False and rec.generation == gen_before + 1
        # 该 SID 投递终态 QUARANTINED（前移检查不被世代转换洗白）+ 零下行
        delivery = Delivery(
            sid=bob_sid, generation=rec.generation, user_id=bob["id"],
            payload={"code": 1, "message": "q"}, event="message:error")
        gate.deliver_with_snapshot(delivery, auth_fn=lambda: "active")
        assert delivery.result == "REJECTED_QUARANTINED"
        assert _drain(bob_client) == []
        # 失败隔离：另一 SID 照常投递
        ok = _delivery_for(
            alice_client, alice["id"], "message:error", {"code": 2, "message": "ok"})
        gate.deliver_with_snapshot(ok, auth_fn=lambda: "active")
        assert ok.result == "DELIVERED"
        assert len(_drain_until(alice_client, "message:error")) == 1

    def test_watchdog_discards_over_budget_commit_without_blocking_others(
        self, ws, pair, conv_id
    ):
        """场景⑤：临界区注入 600ms ≥ T_CS —— watchdog 丢弃（提交前），
        终态确定；另一 SID 有界锁等待不被阻塞。"""
        alice, bob = pair
        alice_client, bob_client = ws(alice), ws(bob)
        _drain(alice_client)
        _drain(bob_client)
        delivery = _delivery_for(
            alice_client, alice["id"], "message:error", {"code": 1, "message": "s"})
        other_holder: dict = {}
        inj = {"on": False}

        def slow_and_discard():
            if inj["on"]:
                time.sleep(0.6)  # ≥ T_CS=0.5
                if delivery.discarded:
                    raise GateDiscarded("watchdog discarded over-budget commit")

        def other_deliver():
            t0 = time.time()
            other = _delivery_for(
                bob_client, bob["id"], "message:error", {"code": 2, "message": "o"})
            gate.deliver_with_snapshot(other, auth_fn=lambda: "active")
            other_holder["result"] = other.result
            other_holder["elapsed"] = time.time() - t0

        with _inject_send_packet(slow_and_discard):
            inj["on"] = True
            gate.deliver_batch(
                [delivery], auth_fn=lambda: "active",
                on_lock_acquired=lambda: threading.Thread(
                    target=other_deliver, name="s5-other").start(),
            )
            inj["on"] = False
            time.sleep(0.5)  # 等 other 线程有界等待走完
        assert delivery.result == "REJECTED_TIMEOUT_DISCARDED"
        assert _drain(alice_client) == []  # 提交前丢弃，零帧
        assert other_holder["result"] == "REJECTED_LOCK_TIMEOUT"
        assert other_holder["elapsed"] < T_LOCKWAIT + 0.2  # 有界，不被阻塞

    def test_pinned_thresholds_are_constants(self):
        """G5 阈值钉死（对账 ④D4：常量并被断言引用；T_WAIT 引用即 N-5 修正）。"""
        assert T_CS == 0.5
        assert T_LOCKWAIT == 0.2
        assert T_DB == 1.0
        assert T_WAIT == 3.0


class TestAdminGateWiring:
    """R7 规则 3 管理事务接线：先锁用户行 → 关门 bump → 事务 → commit/
    rollback → 开门 bump → commit 后扫描（世代绝不回退）。"""

    def test_ban_closes_gate_before_commit_and_sweeps_after(
        self, ws, pair, conv_id, admin_user, monkeypatch
    ):
        alice, bob = pair
        bob_client = ws(bob)
        _drain(bob_client)
        bob_sid = _sid_of(bob_client)  # 扫描后 manager 映射被移除，先取
        admin = db.session.get(User, admin_user["id"])
        observed: dict = {}
        epoch_before = gate.epoch
        orig_commit = db.session.commit

        def observing_commit():
            observed["closed_users"] = set(gate.closed_users)
            observed["epoch_at_commit"] = gate.epoch
            return orig_commit()

        monkeypatch.setattr(db.session, "commit", observing_commit)
        user_service.admin_set_status(admin, bob["id"], {"action": "ban"})
        # 关门先于提交：事务提交时目标在关门集合内、epoch 已被 bump
        assert observed["closed_users"] == {bob["id"]}
        assert observed["epoch_at_commit"] > epoch_before
        assert _wait_quiet()
        # commit 后扫描：连接断开 + quarantine（清理失败可疑态不复活）
        assert _alive_records_of(bob["id"]) == []
        rec = SID_USER_REGISTRY.get(bob_sid)
        assert rec is not None and rec.quarantined is True
        assert gate.closed_users == set()  # 开门（集合清空）
        assert gate.epoch > observed["epoch_at_commit"]  # 开门再次 bump

    def test_ban_rollback_reopens_gate_and_keeps_connection(
        self, ws, pair, conv_id, admin_user, monkeypatch
    ):
        """提交失败 → 回滚 → 开门：连接保留、状态不变、关门集合清空。"""
        alice, bob = pair
        bob_client = ws(bob)
        _drain(bob_client)
        admin = db.session.get(User, admin_user["id"])
        epoch_before = gate.epoch

        def _boom():
            raise RuntimeError("注入异常：ban commit 失败")

        monkeypatch.setattr(db.session, "commit", _boom)
        with pytest.raises(RuntimeError):
            user_service.admin_set_status(admin, bob["id"], {"action": "ban"})
        db.session.rollback()
        assert _alive_records_of(bob["id"])  # 连接保留
        assert bob_client.is_connected()
        assert gate.closed_users == set()  # 回滚后开门
        assert gate.epoch >= epoch_before + 2  # 关门+开门各一次 bump
        assert db.session.get(User, bob["id"]).status == "active"

    def test_review_transaction_bumps_epoch_and_reopens(
        self, app, pair, school_fixtures, user_factory, admin_user, db_create_all
    ):
        """审核事务（关门→事务→开门）：epoch 净增 ≥2 且开门集合清空。"""
        from src.model import AuthApplication, Image
        from src.services import certification_service

        applicant = user_factory(
            username="reviewme", student_no="2024030301", nickname="待审者",
            school_id=school_fixtures.multi.id, auth_status="pending",
        )
        image = Image(
            owner_id=applicant["id"], path="student_card/2026-10/r.png",
            mime="image/png", size_bytes=9, sha256="e" * 64, purpose="student_card",
        )
        db.session.add(image)
        db.session.flush()
        application = AuthApplication(
            user_id=applicant["id"], school_id=school_fixtures.multi.id,
            campus_id=school_fixtures.east.id,
            student_no=applicant["student_no"], real_name="待审者",
            student_card_image_id=image.id, status="pending",
        )
        db.session.add(application)
        db.session.commit()
        admin = db.session.get(User, admin_user["id"])
        epoch_before = gate.epoch
        certification_service.review_application(
            admin, application.id, {"action": "reject", "reason": "材料不清晰"}
        )
        assert gate.epoch >= epoch_before + 2
        assert gate.closed_users == set()


def ws_sweep_count(user_id: int) -> int:
    """commit 后扫描入口（§链.3；与生产 services 同一调用点）。"""
    from src.common import socketio as ws_common

    return ws_common.disconnect_user_sockets(user_id)


def gate_stats_epoch_keys() -> dict[str, int]:
    """D4 统计暴露面（common/socketio.gate_stats）快照。"""
    from src.common.socketio import gate_stats

    return gate_stats()


def _rest_create_conversation(client, make_auth_header, initiator_id: int, peer_id: int) -> int:
    """经 REST 创建会话（b4 联调 F1 场景同款主入口），返回会话 id。"""
    res = client.post(
        "/api/conversations",
        json={"peer_id": peer_id},
        headers=make_auth_header(initiator_id),
    )
    assert res.status_code == 200
    return res.get_json()["data"]["id"]


def _emit_send(client, conv_id: int, client_msg_id: str = "cmid-1", content: str = "hello") -> None:
    """emit message:send（text 最小合法载荷，联调首条消息形态）。"""
    client.emit("message:send", {
        "client_msg_id": client_msg_id,
        "conversation_id": conv_id,
        "content": content,
        "content_type": "text",
        "image_id": None,
    })


class TestNewConversationDelivery:
    """b4 联调 F1 场景在第 10 步门控后的等价保障：REST 创建后首条消息实时
    到达在线对端。门控后投递候选来自**门控注册表**（契约 §会话状态与下行
    门控：「以权威双方用户 ID 及单进程共享连接注册表枚举双方全部活跃
    SID」「不能以旧房间、join 清单、缓存或 can_write 替代授权」），房间
    补挂保留其内部细节职责，不再是投递前提。"""

    def test_rest_created_first_message_reaches_online_peer(
        self, ws, client, pair, make_auth_header
    ):
        """联调场景 1:1 复现：双方在线 → REST 创建 → 首条 → 对端实时收。"""
        alice, bob = pair
        alice_client, bob_client = ws(alice), ws(bob)
        _drain(alice_client)
        _drain(bob_client)  # 双方此刻均未 join 任何房间（会话尚不存在）
        conv_id = _rest_create_conversation(client, make_auth_header, alice["id"], bob["id"])
        _emit_send(alice_client, conv_id, client_msg_id="cid-first", content="在吗")

        sender_events = _drain(alice_client)
        peer_events = _drain(bob_client)

        ack = _of(sender_events, "message:ack")
        assert len(ack) == 1 and ack[0]["client_msg_id"] == "cid-first"
        # 发送者本人零 message:new（契约受众=对端）
        assert _of(sender_events, "message:new") == []
        # 对端实时收到首条 message:new（注册表候选枚举，无需显式 join）
        new = _of(peer_events, "message:new")
        assert len(new) == 1
        assert new[0] == {
            "conversation_id": conv_id,
            "message_id": ack[0]["message_id"],
            "sender_id": alice["id"],
            "content": "在吗",
            "content_type": "text",
            "image": None,
            "created_at": ack[0]["created_at"],
        }
        assert _of(peer_events, "message:ack") == []  # ack 仍只达发送者

    def test_repeated_creation_no_duplicate_delivery(
        self, ws, client, pair, make_auth_header
    ):
        """复用路径再次补挂幂等：对端对每条消息只收一次 message:new。"""
        alice, bob = pair
        alice_client, bob_client = ws(alice), ws(bob)
        _drain(alice_client)
        _drain(bob_client)
        conv_id = _rest_create_conversation(client, make_auth_header, alice["id"], bob["id"])
        _rest_create_conversation(client, make_auth_header, alice["id"], bob["id"])  # 复用
        _emit_send(alice_client, conv_id, content="1")
        _emit_send(alice_client, conv_id, client_msg_id="cmid-2", content="2")
        news = _of(_drain(bob_client), "message:new")
        assert [n["content"] for n in news] == ["1", "2"]  # 各恰一次，无重复推送

    def test_offline_peer_covered_by_registration_on_reconnect(
        self, ws, client, pair, make_auth_header
    ):
        """对端离线创建 → 首条仅落库（对端无注册 SID，零候选零投递）；
        重连登记后实时收第二条（路径不回退）。"""
        alice, bob = pair
        alice_client = ws(alice)
        _drain(alice_client)
        conv_id = _rest_create_conversation(client, make_auth_header, alice["id"], bob["id"])
        _emit_send(alice_client, conv_id, content="首条（对端离线）")
        assert _of(_drain(alice_client), "message:new") == []  # 对端离线零投递

        bob_client = ws(bob)  # B 重连：connect 登记注册表（快照内已含新会话）
        _drain(bob_client)
        _emit_send(alice_client, conv_id, client_msg_id="cmid-2", content="第二条")
        news = _of(_drain(bob_client), "message:new")
        assert [n["content"] for n in news] == ["第二条"]  # 无需显式 join 即实时达

    def test_delivery_is_registry_sourced_not_room_sourced(
        self, ws, client, pair, make_auth_header, monkeypatch
    ):
        """投递不依赖房间补挂钩子（契约禁令：不能以旧房间/join 清单替代
        授权；P2.4：不以房间为唯一候选来源）。注入停用补挂钩子后，双方
        不在房间内，message:new 仍经注册表候选逐 SID 门控送达对端恰一次。"""
        alice, bob = pair
        alice_client, bob_client = ws(alice), ws(bob)
        _drain(alice_client)
        _drain(bob_client)
        # 注入停用补挂钩子：创建成功但双方未 join 房间（模拟房间盲区残留态）
        original_attacher = cs._room_attacher
        monkeypatch.setattr(cs, "_room_attacher", None)
        conv_id = _rest_create_conversation(client, make_auth_header, alice["id"], bob["id"])
        _emit_send(alice_client, conv_id, content="注册表投递的一条")
        # 发送者零 message:new；对端经注册表候选照常恰一次（房间缺失不影响）
        assert _of(_drain(alice_client), "message:new") == []
        news = _of(_drain(bob_client), "message:new")
        assert [n["content"] for n in news] == ["注册表投递的一条"]
        # b5be 隔离卫生修正：改回**只恢复补挂钩子**——原先的 monkeypatch.undo()
        # 会连 autouse fake_redis 桩一并拆掉，其后 WS send 的消息缓存落真实
        # Redis db4（隔离槽位残留键根因）；只精确还原本用例注入的目标。
        monkeypatch.setattr(cs, "_room_attacher", original_attacher)
        _rest_create_conversation(client, make_auth_header, alice["id"], bob["id"])  # 复用
        _emit_send(alice_client, conv_id, client_msg_id="cmid-2", content="恢复后一条")
        assert [n["content"] for n in _of(_drain(bob_client), "message:new")] == [
            "恢复后一条"
        ]

    def test_attach_registers_ctx_and_covers_disconnect_presence(
        self, ws, client, pair, make_auth_header
    ):
        """补挂同步登记注册表 ``conversation_ids``：新会话断开收尾照常推
        presence:false（提示范围职责保留）。"""
        alice, bob = pair
        alice_client, bob_client = ws(alice), ws(bob)
        _drain(alice_client)
        _drain(bob_client)
        conv_id = _rest_create_conversation(client, make_auth_header, alice["id"], bob["id"])
        rec = gate.record_of(_sid_of(bob_client))
        assert conv_id in rec.conversation_ids  # 补挂已登记（conversation:join 同款）
        bob_client.disconnect()
        assert _wait_quiet()
        presence = _of(_drain(alice_client), "presence:update")
        assert presence == [{"user_id": bob["id"], "online": False}]

    def test_attach_returns_joined_count_and_noop_without_connections(self, pair, app, conv_id):
        """直测补挂函数：按活跃连接计数；无连接时安全 no-op 返回 0。"""
        alice, bob = pair
        with app.test_request_context("/"):  # join_room 需要 app 上下文即可
            assert chat_ws.attach_room_to_online_sids(conv_id, (alice["id"], bob["id"])) == 0
            assert chat_ws.attach_room_to_online_sids(conv_id, ()) == 0


class TestGateStatsExposure:
    """D4 监控统计暴露面（本轮交付：记录/暴露；「立项改粒度」为未来决策）。"""

    def test_stats_snapshot_keys_and_alive_count(self, ws, pair, conv_id):
        alice, bob = pair
        ws(alice)
        ws(bob)
        stats = gate_stats_epoch_keys()
        assert stats["alive_sids"] == 2
        assert stats["registered_sids"] == 2
        assert stats["epoch"] >= 2  # 每次登记 bump
        # connect presence 门控投递（首连 1 帧 + 次连 2 帧 = 3 帧，含本人）
        assert stats["delivered"] >= 3
        assert "rejected_epoch" in stats

    def test_rejection_buckets_are_typed(self, ws, pair, conv_id):
        """拒绝分桶按终态类型计数（REJECTED_* 键集绑定）。"""
        alice, _ = pair
        client = ws(alice)
        _drain(client)
        gate.mark_quarantined(_sid_of(client))
        client.emit("conversation:join", {"conversation_id": conv_id})
        stats = gate_stats_epoch_keys()
        assert stats["rejected_quarantined"] >= 1
        assert stats["quarantine_marks"] >= 1
