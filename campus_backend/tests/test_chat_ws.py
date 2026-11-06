"""聊天域 WebSocket 事件层测试（b4be）：socketio.test_client 全事件矩阵。

覆盖任务卡 §交付物 6 第三项：握手矩阵（无效 / 过期 / 已注销 / banned /
管理员 / 未认证负向 + 正向）、join 权限与幂等、send 全校验链（9001 四
分支 + 9002）、``message:new``→room 与 ``message:ack``→发送者路由正确性、
``message:read``→``conversation:read`` 同步（含 REST read 路径）、
``message:error`` 载荷、presence 推送与不泄露、权威序 commit 失败注入。

握手负向的**码级**断言直测 ``_handshake_user``（flask-socketio test_client
拒连仅置 connected=False，connect_error 载荷不进 queue）；拒连事实与在线键
副作用再以 test_client 集成断言。全部用例走 fake 桩，不依赖真实容器与
真实 WS 握手。
"""


import contextlib
import logging

import pytest
from flask_jwt_extended import create_access_token, decode_token

from src.common import security  # noqa: F401  (对齐既有测试 import 习惯)
from src.common.errors import ApiError
from src.model import ChatMessage, User, db
from src.routes import chat_ws
from src.services import conversation_service as cs
from src.services import presence_service as ps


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
    with app.app_context():
        return create_access_token(identity=str(user_id), **kwargs)


def _handshake_code(app, auth) -> tuple[int, str] | None:
    """直测握手校验链：返回 (code, message) 或 None（通过）。"""
    with app.app_context():
        try:
            chat_ws._handshake_user(auth)
        except ApiError as err:
            return err.error.code, err.message
        return None


@pytest.fixture()
def ws(app):
    """socketio.test_client 工厂；用例结束自动 disconnect（停续期线程、清映射）。"""
    from src.common.socketio import socketio

    created = []

    def _connect(user_dict: dict | None = None, token: str | None = None):
        if token is None:
            token = _token(app, user_dict["id"])
        client = socketio.test_client(app, auth={"token": token})
        created.append(client)
        return client

    yield _connect
    for client in created:
        with contextlib.suppress(Exception):  # 拒连/已断开的 client 清场兜底
            client.disconnect()


def _drain(client) -> list[dict]:
    """取走全部已收事件（未连接的拒连 client 不可调 get_received）。"""
    if not client.is_connected():
        return []
    return client.get_received()


def _of(events: list[dict], name: str) -> list[dict]:
    return [e["args"][0] for e in events if e["name"] == name]


class TestHandshakeMatrix:
    """四步校验链：JWT(1001/1002/1003) → banned(2006) → student(9003) → approved(1004)。"""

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

    def test_sid_ctx_registered_and_cleared(self, ws, pair, conv_id):
        alice, _ = pair
        client = ws(alice)
        assert any(ctx["user_id"] == alice["id"] for ctx in chat_ws._SID_CTX.values())
        client.disconnect()
        assert not any(ctx["user_id"] == alice["id"] for ctx in chat_ws._SID_CTX.values())


class TestAutoJoinAndPresence:
    def test_connect_auto_joins_and_pushes_presence(self, ws, pair, conv_id):
        """connect 自动 join 全部会话房间 + 对端收 presence:true（各一次）。"""
        alice, bob = pair
        alice_client = ws(alice)
        _drain(alice_client)  # 清掉 alice 连接时的自身事件
        ws(bob)
        presence = _of(_drain(alice_client), "presence:update")
        assert presence == [{"user_id": bob["id"], "online": True}]

    def test_disconnect_pushes_presence_false_and_deletes_key(
        self, ws, pair, conv_id, fake_redis
    ):
        alice, bob = pair
        alice_client = ws(alice)
        _drain(alice_client)
        bob_client = ws(bob)
        _drain(alice_client)
        assert fake_redis.get(f"chat:online:{bob['id']}") == "1"
        bob_client.disconnect()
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
        """连接后经 conversation:join 进的新房间，disconnect 时同样推送。"""
        alice, bob = pair
        alice_client = ws(alice)
        _drain(alice_client)
        bob_client = ws(bob)
        _drain(alice_client)
        _drain(bob_client)  # bob connect 时的房间推送（含本人）
        bob_client.emit("conversation:join", {"conversation_id": conv_id})
        assert _drain(bob_client) == []  # join 成功无回执
        bob_client.disconnect()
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
        """message:new → 会话房间（发送者自动 join 在房内，含本人）；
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
        # 发送者自动 join 在房间内：会收到自己的 message:new（房间模型语义，
        # emit to=房间含发送者；恰 1 条）
        assert len(_of(sender_events, "message:new")) == 1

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
        """message:read → 会话房间 conversation:read（对端渲染已读勾选）。"""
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
    回执 + 安全拒连 + 半建立状态零残留，进程不崩；disconnect 异常 → 仅
    结构化日志不抛出（连接已断无回执通道）。
    """

    def test_connect_establish_error_9005_refuse_and_recover(
        self, ws, pair, fake_redis, monkeypatch
    ):
        """自动 join 查询注入异常：9005 可达、拒连、零残留、可恢复。"""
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
        # 半建立状态零残留：sid 映射未登记、在线键未写（presence 未执行）
        assert not any(ctx["user_id"] == alice["id"] for ctx in chat_ws._SID_CTX.values())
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
        """sid 登记后（presence 段）注入异常：拒连且映射自清。

        拒连路径由 python-socketio 直接 manager.disconnect、不再触发
        disconnect handler，半建立映射必须由建立段兜底自清（S-1）。
        """

        def _boom(user_id):
            raise RuntimeError("注入异常：presence 登记失败")

        monkeypatch.setattr(ps, "on_connect", _boom)
        client = ws(pair[0])
        assert not client.is_connected()
        assert not any(
            ctx["user_id"] == pair[0]["id"] for ctx in chat_ws._SID_CTX.values()
        )

    def test_disconnect_error_logs_only_without_raise(
        self, ws, pair, conv_id, fake_redis, monkeypatch, caplog
    ):
        """disconnect 清理异常：仅结构化日志（带栈），不向调用方抛出。"""
        alice, bob = pair
        alice_client = ws(alice)
        _drain(alice_client)
        bob_client = ws(bob)
        _drain(alice_client)

        def _boom(user_id):
            raise RuntimeError("注入异常：在线键删除失败")

        monkeypatch.setattr(ps, "on_disconnect", _boom)
        with caplog.at_level(logging.ERROR, logger="src.routes.chat_ws"):
            bob_client.disconnect()  # 异常就地吞掉，不抛
        # 无回执通道：映射已清、DEL 与 presence:false 均未发出（仅日志）
        assert not any(ctx["user_id"] == bob["id"] for ctx in chat_ws._SID_CTX.values())
        assert fake_redis.get(f"chat:online:{bob['id']}") == "1"
        assert _of(_drain(alice_client), "presence:update") == []
        records = [r for r in caplog.records if "disconnect" in r.getMessage()]
        assert records and records[0].exc_info is not None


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


class TestNewConversationRoomAttach:
    """b4 联调 F1：connect 快照后新建的会话，在线对端补挂进房间。

    connect 自动 join 是时点快照；REST（POST /api/conversations）新建会话
    后，双方在线连接须已被补挂进 ``conv:{id}``，首条 ``message:new`` 才能实时
    到达未显式 join 的对端（websocket-事件.md §5.4「前端任意页面可实时收
    message:new」）。事件名 / 载荷 / emit 顺序与既有矩阵逐字一致——本类只
    验证房间成员管理效果，非协议变更。
    """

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
        # 发送者本人同样在房间内（创建路径已补挂）：收到自己的 message:new
        mine = _of(sender_events, "message:new")
        assert len(mine) == 1
        # 对端（未显式 join、停会话列表页）实时收到首条 message:new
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

    def test_offline_peer_covered_by_auto_join_on_reconnect(
        self, ws, client, pair, make_auth_header
    ):
        """对端离线创建 → 首条仅落库；重连自动 join 后实时收第二条（路径不回退）。"""
        alice, bob = pair
        alice_client = ws(alice)
        _drain(alice_client)
        conv_id = _rest_create_conversation(client, make_auth_header, alice["id"], bob["id"])
        _emit_send(alice_client, conv_id, content="首条（对端离线）")
        assert len(_of(_drain(alice_client), "message:new")) == 1  # 仅发送者本人在房内

        bob_client = ws(bob)  # B 重连：connect 自动 join（快照内已含新会话）
        _drain(bob_client)
        _emit_send(alice_client, conv_id, client_msg_id="cmid-2", content="第二条")
        news = _of(_drain(bob_client), "message:new")
        assert [n["content"] for n in news] == ["第二条"]  # 无需显式 join 即实时达

    def test_reuse_path_also_attaches_online_peer(
        self, ws, client, pair, make_auth_header, monkeypatch
    ):
        """复用出口同样触发补挂：首轮补挂被注入停用时，复用调用收口。"""
        alice, bob = pair
        alice_client, bob_client = ws(alice), ws(bob)
        _drain(alice_client)
        _drain(bob_client)
        # 注入停用补挂钩子：创建成功但双方不在房间（模拟快照盲区残留态）
        original_attacher = cs._room_attacher
        monkeypatch.setattr(cs, "_room_attacher", None)
        conv_id = _rest_create_conversation(client, make_auth_header, alice["id"], bob["id"])
        _emit_send(alice_client, conv_id, content="无人收的一条")
        assert _of(_drain(alice_client), "message:new") == []  # 房间内无人（含发送者）
        assert _of(_drain(bob_client), "message:new") == []
        # b5be 隔离卫生修正：改回**只恢复补挂钩子**——原先的 monkeypatch.undo()
        # 会连 autouse fake_redis 桩一并拆掉，其后 WS send 的消息缓存落真实
        # Redis db4（隔离槽位残留键根因）；只精确还原本用例注入的目标。
        monkeypatch.setattr(cs, "_room_attacher", original_attacher)
        _rest_create_conversation(client, make_auth_header, alice["id"], bob["id"])  # 复用
        _emit_send(alice_client, conv_id, client_msg_id="cmid-2", content="恢复后一条")
        assert [n["content"] for n in _of(_drain(bob_client), "message:new")] == ["恢复后一条"]

    def test_attach_extends_disconnect_presence_scope(self, ws, client, pair, make_auth_header):
        """补挂同步登记 ctx 房间清单：新会话断开时对端照常收 presence:false。"""
        alice, bob = pair
        alice_client, bob_client = ws(alice), ws(bob)
        _drain(alice_client)
        _drain(bob_client)
        conv_id = _rest_create_conversation(client, make_auth_header, alice["id"], bob["id"])
        ctx = next(c for c in chat_ws._SID_CTX.values() if c["user_id"] == bob["id"])
        assert conv_id in ctx["conversation_ids"]  # 补挂已登记（conversation:join 同款）
        bob_client.disconnect()
        presence = _of(_drain(alice_client), "presence:update")
        assert presence == [{"user_id": bob["id"], "online": False}]

    def test_attach_returns_joined_count_and_noop_without_connections(self, pair, app, conv_id):
        """直测补挂函数：按活跃连接计数；无连接时安全 no-op 返回 0。"""
        alice, bob = pair
        with app.test_request_context("/"):  # join_room 需要 app 上下文即可
            assert chat_ws.attach_room_to_online_sids(conv_id, (alice["id"], bob["id"])) == 0
            assert chat_ws.attach_room_to_online_sids(conv_id, ()) == 0
