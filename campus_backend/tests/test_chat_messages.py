"""聊天域 REST 4 接口与消息链路测试（b4be）。

覆盖任务卡 §交付物 6 第二项：4 REST 接口 API 级（分页方向 / 非双方 9002 /
read 幂等与范围 ``id<=last`` / image 消息组装 ImageRef）+ 消息权威序
（commit 失败注入：无 Redis 写；Redis 失败：消息仍落库）+ recent 缓存
直读与 MySQL 回源两路径口径一致。
"""

import json
from unittest.mock import Mock

import pytest
from redis.exceptions import ResponseError

from src.common.errors import ApiError
from src.model import ChatMessage, Conversation, Image, User, db
from src.services import conversation_service as cs


@pytest.fixture()
def pair(school_fixtures, user_factory):
    alice = user_factory(
        username="alice", student_no="2024020101", nickname="爱丽丝",
        school_id=school_fixtures.multi.id, campus_id=school_fixtures.east.id,
        auth_status="approved",
    )
    bob = user_factory(
        username="bob", student_no="2024020102", nickname="鲍勃",
        school_id=school_fixtures.multi.id, campus_id=school_fixtures.east.id,
        auth_status="approved",
    )
    return alice, bob


@pytest.fixture()
def outsider(school_fixtures, user_factory):
    """同校第三人（非会话双方，9002 防探测用）。"""
    return user_factory(
        username="carol", student_no="2024020103", nickname="卡罗尔",
        school_id=school_fixtures.multi.id, auth_status="approved",
    )


@pytest.fixture()
def admin_user(school_fixtures, user_factory):
    return user_factory(
        username="chatadmin", student_no="2024020199", nickname="管理员乙",
        school_id=school_fixtures.multi.id, auth_status="approved", role="admin",
    )


@pytest.fixture()
def conv_id(client, pair, make_auth_header):
    alice, bob = pair
    res = client.post(
        "/api/conversations", json={"peer_id": bob["id"]}, headers=make_auth_header(alice["id"])
    )
    assert res.status_code == 200
    return res.get_json()["data"]["id"]


def _service_send(alice_id, conv_id, content="你好", content_type="text", image_id=None,
                  client_msg_id="cmid-1"):
    """REST 契约无发送接口（决策点 2）：API 级用例经 service 造消息。"""
    return cs.send_message(
        alice_id,
        conv_id,
        {
            "client_msg_id": client_msg_id,
            "content": None if content_type == "image" else content,
            "content_type": content_type,
            "image_id": image_id,
        },
    )


class TestListConversationsAPI:
    def test_200_shape(self, client, pair, conv_id, make_auth_header):
        alice, _ = pair
        res = client.get("/api/conversations", headers=make_auth_header(alice["id"]))
        assert res.status_code == 200
        body = res.get_json()
        assert body["code"] == 0
        assert body["data"]["total"] == 1
        item = body["data"]["items"][0]
        assert set(item) >= {"id", "peer", "last_message", "unread_count", "created_at"}

    def test_unauthenticated_401(self, client, conv_id):
        res = client.get("/api/conversations")
        assert res.status_code == 401 and res.get_json()["code"] == 1001

    def test_unverified_403_1004(self, client, user_factory, school_fixtures):
        unverified = user_factory(
            username="unverified", student_no="2024020190", nickname="未认证",
            school_id=school_fixtures.multi.id, auth_status="unverified",
        )
        # make_auth_header 需要 app fixture；直接借用 client 所属 app
        from types import SimpleNamespace

        from src.common import security

        with client.application.app_context():
            token, _ = security.issue_token(SimpleNamespace(id=unverified["id"], token_version=0))
        res = client.get("/api/conversations", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 403 and res.get_json()["code"] == 1004

    def test_admin_409_9003(self, client, admin_user, make_auth_header):
        res = client.get("/api/conversations", headers=make_auth_header(admin_user["id"]))
        assert res.status_code == 409
        body = res.get_json()
        assert body["code"] == 9003
        assert body["message"] == "管理员无聊天能力，不能查看会话列表"

    @pytest.mark.parametrize("qs", ["page=0", "page_size=101", "page=abc"])
    def test_bad_pagination_422_9001(self, client, pair, make_auth_header, qs):
        alice, _ = pair
        res = client.get(f"/api/conversations?{qs}", headers=make_auth_header(alice["id"]))
        assert res.status_code == 422 and res.get_json()["code"] == 9001


class TestCreateConversationAPI:
    def test_create_and_reuse_200(self, client, pair, make_auth_header):
        alice, bob = pair
        headers = make_auth_header(alice["id"])
        first = client.post("/api/conversations", json={"peer_id": bob["id"]}, headers=headers)
        second = client.post(
            "/api/conversations", json={"peer_id": alice["id"]}, headers=make_auth_header(bob["id"])
        )
        assert first.status_code == second.status_code == 200
        assert first.get_json()["data"]["id"] == second.get_json()["data"]["id"]

    def test_self_422_9001(self, client, pair, make_auth_header):
        alice, _ = pair
        res = client.post(
            "/api/conversations",
            json={"peer_id": alice["id"]},
            headers=make_auth_header(alice["id"]),
        )
        assert res.status_code == 422
        body = res.get_json()
        assert body["code"] == 9001
        assert body["data"]["fields"]["peer_id"] == "不能与自己发起会话"

    def test_cross_school_404_9002(self, client, pair, school_fixtures, user_factory,
                                   make_auth_header):
        alice, _ = pair
        other = user_factory(
            username="b_school", student_no="2024030301", nickname="B校生",
            school_id=school_fixtures.single.id, auth_status="approved",
        )
        res = client.post(
            "/api/conversations",
            json={"peer_id": other["id"]},
            headers=make_auth_header(alice["id"]),
        )
        assert res.status_code == 404 and res.get_json()["code"] == 9002

    def test_admin_409_9003(self, client, pair, admin_user, make_auth_header):
        _, bob = pair
        res = client.post(
            "/api/conversations",
            json={"peer_id": bob["id"]},
            headers=make_auth_header(admin_user["id"]),
        )
        assert res.status_code == 409
        assert res.get_json()["message"] == "管理员无聊天能力，不能发起会话"

    def test_missing_peer_id_422(self, client, pair, make_auth_header):
        alice, _ = pair
        res = client.post("/api/conversations", json={}, headers=make_auth_header(alice["id"]))
        assert res.status_code == 422 and "peer_id" in res.get_json()["data"]["fields"]


class TestListMessagesAPI:
    def test_order_newest_first(self, client, pair, conv_id, make_auth_header):
        alice, _ = pair
        for i in range(3):
            _service_send(alice["id"], conv_id, content=f"msg-{i}", client_msg_id=f"c{i}")
        res = client.get(
            f"/api/conversations/{conv_id}/messages", headers=make_auth_header(alice["id"])
        )
        assert res.status_code == 200
        items = res.get_json()["data"]["items"]
        assert [m["content"] for m in items] == ["msg-2", "msg-1", "msg-0"]
        for m in items:
            assert m["conversation_id"] == conv_id
            assert m["sender_id"] == alice["id"]
            assert "read_at" in m

    def test_pagination_next_page_is_older(self, client, pair, conv_id, make_auth_header):
        alice, _ = pair
        for i in range(5):
            _service_send(alice["id"], conv_id, content=f"m{i}", client_msg_id=f"c{i}")
        page1 = client.get(
            f"/api/conversations/{conv_id}/messages?page_size=3",
            headers=make_auth_header(alice["id"]),
        ).get_json()["data"]
        page2 = client.get(
            f"/api/conversations/{conv_id}/messages?page=2&page_size=3",
            headers=make_auth_header(alice["id"]),
        ).get_json()["data"]
        assert page1["total"] == 5 and page1["pages"] == 2
        ids1 = {m["id"] for m in page1["items"]}
        ids2 = {m["id"] for m in page2["items"]}
        assert not ids1 & ids2
        assert max(ids2) < min(ids1)  # 翻更早页 = id 更小（更旧）

    def test_not_member_404_9002(self, client, outsider, conv_id, make_auth_header):
        res = client.get(
            f"/api/conversations/{conv_id}/messages", headers=make_auth_header(outsider["id"])
        )
        assert res.status_code == 404 and res.get_json()["code"] == 9002

    def test_not_exists_404_9002(self, client, pair, make_auth_header):
        alice, _ = pair
        res = client.get(
            "/api/conversations/999999/messages", headers=make_auth_header(alice["id"])
        )
        assert res.status_code == 404
        assert res.get_json()["message"] == "会话不存在"

    def test_admin_409_9003(self, client, admin_user, conv_id, make_auth_header):
        res = client.get(
            f"/api/conversations/{conv_id}/messages", headers=make_auth_header(admin_user["id"])
        )
        assert res.status_code == 409
        assert res.get_json()["message"] == "管理员无聊天能力，不能查看聊天记录"

    def test_image_message_assembles_image_ref(
        self, client, pair, conv_id, make_auth_header, db_create_all
    ):
        alice, _ = pair
        image = Image(
            owner_id=alice["id"], path="image_message/2026-10/x.png",
            mime="image/png", size_bytes=10, sha256="a" * 64, purpose="image_message",
        )
        db.session.add(image)
        db.session.commit()
        _service_send(alice["id"], conv_id, content_type="image", image_id=image.id)
        res = client.get(
            f"/api/conversations/{conv_id}/messages", headers=make_auth_header(alice["id"])
        )
        item = res.get_json()["data"]["items"][0]
        assert item["content_type"] == "image"
        assert item["content"] is None
        assert item["image"] == {"id": image.id, "url": f"/api/images/{image.id}"}

    def test_cache_and_mysql_paths_consistent(
        self, client, pair, conv_id, make_auth_header, fake_redis
    ):
        """第一页缓存直读与 Redis 故障回源 MySQL 输出逐字段一致（含 read_at）。"""
        alice, bob = pair
        _service_send(alice["id"], conv_id, content="a", client_msg_id="c0")
        _service_send(bob["id"], conv_id, content="b", client_msg_id="c1")
        recent = cs.recent_key(conv_id)
        fake_redis.expire(recent, 30)
        cs.mark_read(db.session.get(User, alice["id"]), conv_id, {})  # alice 读掉 b
        assert fake_redis.ttls[recent] == 3600
        cached = client.get(
            f"/api/conversations/{conv_id}/messages", headers=make_auth_header(alice["id"])
        ).get_json()["data"]["items"]
        fake_redis.fail = True  # 强制回源 MySQL
        from_mysql = client.get(
            f"/api/conversations/{conv_id}/messages", headers=make_auth_header(alice["id"])
        ).get_json()["data"]["items"]
        assert cached == from_mysql  # 两路径口径一致（read_at 同步是关键）
        # b 是 bob 发给 alice 的，alice 已读 → read_at 非空
        b_item = next(m for m in cached if m["content"] == "b")
        assert b_item["read_at"] is not None

    def test_first_page_falls_back_when_cache_short(
        self, client, pair, conv_id, make_auth_header, fake_redis
    ):
        """缓存条数 < page_size 且未覆盖全部消息（被 mark_read 清写过）→ 回源。

        recent 恒覆盖最近 50 条：构造缓存不足的方式为直接缩短桩内列表，
        验证「条数不足回源 MySQL」分支。
        """
        alice, _ = pair
        for i in range(3):
            _service_send(alice["id"], conv_id, content=f"m{i}", client_msg_id=f"c{i}")
        key = cs.recent_key(conv_id)
        fake_redis.lists[key] = fake_redis.lists[key][:1]  # 破坏缓存完整性
        res = client.get(
            f"/api/conversations/{conv_id}/messages?page_size=3",
            headers=make_auth_header(alice["id"]),
        )
        items = res.get_json()["data"]["items"]
        assert len(items) == 3  # 回源补齐，不丢消息


class TestMarkReadAPI:
    def test_read_default_marks_all(self, client, pair, conv_id, make_auth_header):
        alice, bob = pair
        for i in range(3):
            _service_send(alice["id"], conv_id, content=f"m{i}", client_msg_id=f"c{i}")
        res = client.post(
            f"/api/conversations/{conv_id}/read", headers=make_auth_header(bob["id"])
        )
        assert res.status_code == 200
        data = res.get_json()["data"]
        assert set(data) == {"conversation_id", "unread_count", "last_read_message_id"}
        assert data["unread_count"] == 0
        unread = (
            db.session.query(ChatMessage)
            .filter(ChatMessage.conversation_id == conv_id, ChatMessage.read_at.is_(None))
            .count()
        )
        assert unread == 0

    def test_read_idempotent(self, client, pair, conv_id, make_auth_header):
        alice, bob = pair
        _service_send(alice["id"], conv_id, content="x", client_msg_id="c0")
        headers = make_auth_header(bob["id"])
        first = client.post(f"/api/conversations/{conv_id}/read", headers=headers)
        second = client.post(f"/api/conversations/{conv_id}/read", headers=headers)
        assert first.status_code == second.status_code == 200
        # 响应体只含契约三字段（read_at 是 emit 素材，不进 REST 响应）
        assert set(first.get_json()["data"]) == {
            "conversation_id", "unread_count", "last_read_message_id",
        }

    def test_read_scope_limited_by_last_id(self, client, pair, conv_id, make_auth_header):
        """``id <= last_message_id`` 范围：旧截止点之后的消息保持未读。"""
        alice, bob = pair
        ids = []
        for i in range(3):
            result = _service_send(alice["id"], conv_id, content=f"m{i}", client_msg_id=f"c{i}")
            ids.append(result["message"]["id"])
        res = client.post(
            f"/api/conversations/{conv_id}/read",
            json={"last_message_id": ids[0]},
            headers=make_auth_header(bob["id"]),
        )
        assert res.get_json()["data"]["last_read_message_id"] == ids[0]
        rows = {m.id: m.read_at for m in db.session.query(ChatMessage).all()}
        assert rows[ids[0]] is not None
        assert rows[ids[1]] is None and rows[ids[2]] is None

    def test_read_only_marks_incoming_messages(self, client, pair, conv_id, make_auth_header):
        """receiver 维度：read 不动「我发给对方」的消息（审查重点 6）。"""
        alice, bob = pair
        sent = _service_send(alice["id"], conv_id, content="from-alice", client_msg_id="c0")
        client.post(f"/api/conversations/{conv_id}/read", headers=make_auth_header(alice["id"]))
        row = db.session.get(ChatMessage, sent["message"]["id"])
        assert row.read_at is None  # alice 自己发的（receiver=bob）不被置已读

    def test_read_meta_cleared(self, client, pair, conv_id, make_auth_header, fake_redis):
        alice, bob = pair
        _service_send(alice["id"], conv_id, content="x", client_msg_id="c0")
        client.post(f"/api/conversations/{conv_id}/read", headers=make_auth_header(bob["id"]))
        meta = fake_redis.hgetall(cs.meta_key(conv_id))
        assert meta["unread_b"] == "0"  # bob = user_b 视角字段清零

    def test_read_last_message_id_not_in_conversation_422(
        self, client, pair, school_fixtures, user_factory, conv_id, make_auth_header
    ):
        """截止 id 须为该会话内已存在的消息（他处消息 id 也不行）。"""
        _, bob = pair
        other = user_factory(
            username="dave", student_no="2024020104", nickname="戴夫",
            school_id=school_fixtures.multi.id, auth_status="approved",
        )
        other_conv = cs.get_or_create(db.session.get(User, other["id"]), {"peer_id": bob["id"]})
        result = _service_send(
            other["id"], other_conv["id"], content="elsewhere", client_msg_id="cx"
        )
        res = client.post(
            f"/api/conversations/{conv_id}/read",
            json={"last_message_id": result["message"]["id"]},
            headers=make_auth_header(bob["id"]),
        )
        assert res.status_code == 422
        assert "last_message_id" in res.get_json()["data"]["fields"]

    def test_read_bad_last_id_type_422(self, client, pair, conv_id, make_auth_header):
        _, bob = pair
        res = client.post(
            f"/api/conversations/{conv_id}/read",
            json={"last_message_id": "abc"},
            headers=make_auth_header(bob["id"]),
        )
        assert res.status_code == 422

    def test_not_member_404_9002(self, client, outsider, conv_id, make_auth_header):
        res = client.post(
            f"/api/conversations/{conv_id}/read", headers=make_auth_header(outsider["id"])
        )
        assert res.status_code == 404 and res.get_json()["code"] == 9002

    def test_admin_409_9003(self, client, admin_user, conv_id, make_auth_header):
        res = client.post(
            f"/api/conversations/{conv_id}/read", headers=make_auth_header(admin_user["id"])
        )
        assert res.status_code == 409
        assert res.get_json()["message"] == "管理员无聊天能力，不能上报已读"

    def test_read_empty_conversation_ok(self, client, pair, conv_id, make_auth_header):
        """空会话 read：幂等无害，last_read_message_id = 0。"""
        _, bob = pair
        res = client.post(f"/api/conversations/{conv_id}/read", headers=make_auth_header(bob["id"]))
        assert res.status_code == 200
        assert res.get_json()["data"]["last_read_message_id"] == 0


class TestSendMessageService:
    """权威序（FR-CHT-04）：commit 失败 → 无 Redis 写；Redis 失败 → 消息仍落库。"""

    def test_send_text_persists_and_caches(self, pair, conv_id, fake_redis):
        alice, bob = pair
        result = _service_send(alice["id"], conv_id, content="hello")
        message = result["message"]
        assert message["content"] == "hello" and message["image"] is None
        assert result["peer_id"] == bob["id"]
        row = db.session.get(ChatMessage, message["id"])
        assert row.receiver_id == bob["id"]
        conv = db.session.get(Conversation, conv_id)
        assert conv.last_message_id == message["id"]
        assert conv.last_message_at is not None
        recent = fake_redis.lrange(cs.recent_key(conv_id), 0, -1)
        assert len(recent) == 1
        assert fake_redis.ttls[cs.recent_key(conv_id)] == 3600
        entry = json.loads(recent[0])
        assert entry["message_id"] == message["id"] and entry["read_at"] is None
        meta = fake_redis.hgetall(cs.meta_key(conv_id))
        assert meta["unread_b"] == "1" and meta["last_message_id"] == str(message["id"])

    def test_commit_failure_no_redis_write(self, pair, conv_id, fake_redis, monkeypatch):
        """注入 commit 失败：无 Redis 写入、无消息行（权威序第一道）。

        b4 F2 后 get_or_create 的 unread 读 miss 会在创建时预建 meta
        （未读 0 回填），故「无写入」改为快照对照：发送路径不得新增任何
        meta 字段 / recent 条目。
        """
        alice, _ = pair
        from src.model import db as _db

        real_commit = _db.session.commit

        def _boom():
            raise RuntimeError("模拟 MySQL commit 失败")

        meta_before = dict(fake_redis.hashes.get(cs.meta_key(conv_id)) or {})
        monkeypatch.setattr(_db.session, "commit", _boom)
        with pytest.raises(RuntimeError):
            _service_send(alice["id"], conv_id, content="lost")
        monkeypatch.setattr(_db.session, "commit", real_commit)
        _db.session.rollback()
        assert db.session.query(ChatMessage).count() == 0
        assert fake_redis.lists.get(cs.recent_key(conv_id)) in (None, [])
        assert fake_redis.hashes.get(cs.meta_key(conv_id)) == meta_before

    def test_redis_failure_message_still_persisted(self, pair, conv_id, fake_redis):
        """Redis 故障：消息仍 200 落库、会话冗余列更新（降级仅日志）。"""
        alice, _ = pair
        fake_redis.fail = True
        result = _service_send(alice["id"], conv_id, content="degraded")
        fake_redis.fail = False
        row = db.session.get(ChatMessage, result["message"]["id"])
        assert row is not None and row.content == "degraded"
        conv = db.session.get(Conversation, conv_id)
        assert conv.last_message_id == row.id

    @pytest.mark.parametrize("rewrite", [False, True], ids=["first-write", "read-rewrite"])
    def test_recent_expire_error_discards_partial_list(
        self, pair, conv_id, fake_redis, monkeypatch, rewrite,
    ):
        alice, bob = pair
        recent = cs.recent_key(conv_id)
        message = None
        if rewrite:
            message = _service_send(alice["id"], conv_id)["message"]
            assert fake_redis.ttls[recent] == cs.CHAT_META_TTL_SECONDS
        real_expire = fake_redis.expire
        failed_entries = []

        def reject_recent_expiry(key, seconds):
            if key == recent:
                assert key not in fake_redis.ttls
                failed_entries.extend(json.loads(item) for item in fake_redis.lists[key])
                raise ResponseError("模拟 EXEC 内 EXPIRE 失败")
            return real_expire(key, seconds)

        monkeypatch.setattr(fake_redis, "expire", reject_recent_expiry)
        pipeline = Mock(wraps=fake_redis.pipeline)
        monkeypatch.setattr(fake_redis, "pipeline", pipeline)
        if rewrite:
            result, _ = cs.mark_read(db.session.get(User, bob["id"]), conv_id, {})
            assert result["last_read_message_id"] == message["id"]
        else:
            message = _service_send(alice["id"], conv_id)["message"]

        assert pipeline.call_count == 2  # 原写入与带版本推进的作废事务
        assert all(call.kwargs == {"transaction": True} for call in pipeline.call_args_list)
        assert [entry["message_id"] for entry in failed_entries] == [message["id"]]
        assert not fake_redis.exists(recent) and recent not in fake_redis.ttls
        items = cs.list_messages(db.session.get(User, bob["id"]), conv_id, 1, 20)["items"]
        assert [item["id"] for item in items] == [message["id"]]
        assert (items[0]["read_at"] is not None) == rewrite

    @pytest.mark.parametrize(
        "payload,field",
        [
            ({"content": "", "content_type": "text"}, "content"),
            ({"content": "x" * 2001, "content_type": "text"}, "content"),
            ({"content": "ok", "content_type": "voice"}, "content_type"),
            ({"content": "ok", "content_type": "text", "image_id": 5}, "image_id"),
            ({"content": "ok", "content_type": "image"}, "image_id"),
            ({"content": "not-null", "content_type": "image", "image_id": 5}, "content"),
            ({"client_msg_id": "", "content": "ok", "content_type": "text"}, "client_msg_id"),
            ({"client_msg_id": "x" * 65, "content": "ok", "content_type": "text"},
             "client_msg_id"),
        ],
    )
    def test_field_validation_9001(self, pair, conv_id, payload, field):
        alice, _ = pair
        base = {"client_msg_id": "cmid", "image_id": None}
        base.update(payload)

        with pytest.raises(ApiError) as ei:
            cs.send_message(alice["id"], conv_id, base)
        assert ei.value.error.code == 9001
        assert field in ei.value.data["fields"]

    def test_not_member_9002(self, pair, outsider, conv_id):

        with pytest.raises(ApiError) as ei:
            cs.send_message(outsider["id"], conv_id, {
                "client_msg_id": "c", "content": "x", "content_type": "text", "image_id": None,
            })
        assert ei.value.error.code == 9002

    def test_conversation_not_exists_9002(self, pair):
        alice, _ = pair

        with pytest.raises(ApiError) as ei:
            cs.send_message(alice["id"], 999999, {
                "client_msg_id": "c", "content": "x", "content_type": "text", "image_id": None,
            })
        assert ei.value.error.code == 9002

    def test_recent_trim_keeps_50(self, pair, conv_id, fake_redis):
        alice, _ = pair
        for i in range(55):
            _service_send(alice["id"], conv_id, content=f"m{i}", client_msg_id=f"c{i}")
        assert fake_redis.llen(cs.recent_key(conv_id)) == 50
        newest = json.loads(fake_redis.lrange(cs.recent_key(conv_id), 0, 0)[0])
        assert newest["content"] == "m54"  # 最新在头


@pytest.mark.parametrize(
    "send_during_watch, send_after_invalidation",
    [(True, False), (True, True), (False, False)],
    ids=["watch-conflict", "send-on-cold-meta", "newer-than-cutoff"],
)
def test_read_through_message_50_preserves_later_unread_messages(
    client, pair, conv_id, make_auth_header, fake_redis, monkeypatch,
    send_during_watch, send_after_invalidation,
):
    alice, bob = pair
    for number in range(1, 51):
        message = _service_send(alice["id"], conv_id, content=str(number))["message"]
    cutoff = message["id"]
    newest = {}
    lrange = fake_redis.lrange

    def send_newest():
        newest.update(_service_send(alice["id"], conv_id, content="51")["message"])

    def send_after_snapshot(key, start, end):
        result = lrange(key, start, end)
        if key == cs.recent_key(conv_id) and not newest:
            send_newest()
        return result

    if send_during_watch:
        monkeypatch.setattr(fake_redis, "lrange", send_after_snapshot)
    else:
        send_newest()
    headers = make_auth_header(bob["id"])
    response = client.post(
        f"/api/conversations/{conv_id}/read",
        headers=headers,
        json={"last_message_id": cutoff},
    )
    assert response.status_code == 200
    assert not fake_redis.exists(cs.recent_key(conv_id), cs.meta_key(conv_id))
    expected_unread = 1
    if send_after_invalidation:
        before_send = int(fake_redis.get(cs.meta_version_key(conv_id)))
        newest = _service_send(alice["id"], conv_id, content="52")["message"]
        expected_unread = 2
        assert not fake_redis.exists(cs.meta_key(conv_id))
        assert int(fake_redis.get(cs.meta_version_key(conv_id))) == before_send + 1
    history = client.get(f"/api/conversations/{conv_id}/messages", headers=headers)
    assert history.status_code == 200
    items = history.get_json()["data"]["items"]
    assert len(items) == 20
    assert items[0]["id"] == newest["id"] and items[0]["read_at"] is None
    assert [item["content"] for item in items[:expected_unread]] == (
        ["52", "51"] if send_after_invalidation else ["51"]
    )
    assert all(item["read_at"] is None for item in items[:expected_unread])
    assert all(item["read_at"] is not None for item in items[expected_unread:])
    sql_unread = ChatMessage.query.filter_by(
        conversation_id=conv_id, receiver_id=bob["id"], read_at=None,
    ).count()
    data = client.get("/api/conversations", headers=headers).get_json()["data"]
    assert data["items"][0]["unread_count"] == sql_unread == expected_unread
    meta = fake_redis.hgetall(cs.meta_key(conv_id))
    assert meta["unread_a"] == "0"
    assert meta["unread_b"] == str(expected_unread)
    assert meta["last_message_id"] == str(newest["id"])


@pytest.mark.parametrize("during_watch", [False, True], ids=["before-watch", "before-exec"])
def test_cold_unread_snapshot_does_not_restore_unread_after_mark_read(
    app, client, pair, conv_id, make_auth_header, fake_redis, monkeypatch, during_watch,
):
    alice, bob = pair
    headers = make_auth_header(bob["id"])
    for number in range(1, 53):
        message = _service_send(
            alice["id"], conv_id, content=str(number), client_msg_id=f"c{number}"
        )["message"]
        if number == 50:
            cutoff = message["id"]
    latest = message["id"]
    key_meta = cs.meta_key(conv_id)
    key_version = cs.meta_version_key(conv_id)
    read_url = f"/api/conversations/{conv_id}/read"
    response = client.post(read_url, headers=headers, json={"last_message_id": cutoff})
    assert response.status_code == 200
    assert not fake_redis.exists(key_meta)
    version_before = int(fake_redis.get(key_version))

    def mark_latest_read():
        # 独立应用上下文让 POST 使用另一 SQLAlchemy 会话，旧 GET 停在回填点。
        with app.app_context():
            marked = app.test_client().post(
                read_url, headers=headers, json={"last_message_id": latest}
            )
            assert marked.status_code == 200
            assert marked.get_json()["data"]["last_read_message_id"] == latest
            assert ChatMessage.query.filter_by(
                conversation_id=conv_id, receiver_id=bob["id"], read_at=None,
            ).count() == 0
        assert not fake_redis.exists(key_meta)
        assert int(fake_redis.get(key_version)) == version_before + 1
        assert fake_redis.ttls[key_version] >= 7200

    rebuild = cs._rebuild_unread_meta
    get_version = fake_redis.get
    snapshots = []

    def pause_before_rebuild(cache, conversation, counts, watermark, version, observed_meta):
        if not snapshots:
            assert counts == {bob["id"]: 2} and watermark == latest
            assert version == str(version_before) and not observed_meta
            snapshots.append(counts)
            if during_watch:
                # get() 已取得被监视版本。让 POST 在本次 EXEC 前推进该键。
                def advance_after_version_check(key):
                    value = get_version(key)
                    if key == key_version:
                        monkeypatch.setattr(fake_redis, "get", get_version)
                        mark_latest_read()
                    return value

                monkeypatch.setattr(fake_redis, "get", advance_after_version_check)
            else:
                mark_latest_read()
        rebuild(cache, conversation, counts, watermark, version, observed_meta)

    monkeypatch.setattr(cs, "_rebuild_unread_meta", pause_before_rebuild)
    old = client.get("/api/conversations", headers=headers)
    assert old.status_code == 200
    assert old.get_json()["data"]["items"][0]["unread_count"] == 2
    assert snapshots == [{bob["id"]: 2}]
    assert not fake_redis.exists(key_meta)
    for _ in range(2):
        current = client.get("/api/conversations", headers=headers)
        assert current.status_code == 200
        item = current.get_json()["data"]["items"][0]
        assert item["last_message"]["message_id"] == latest
        assert item["unread_count"] == 0
    assert fake_redis.hgetall(key_meta)["unread_b"] == "0"
