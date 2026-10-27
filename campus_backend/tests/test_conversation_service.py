"""聊天域会话服务测试（b4be）：创建校验链 / 规范化唯一 / 列表排序 / unread 视角。

覆盖任务卡 §交付物 6 第一项：创建校验链全分支（管理员 / 跨校 / 不存在 /
自己 / 复用幂等 / uk 并发双开转复用）、列表排序（空会话最后）、unread
视角与降级回源。
"""

from contextlib import contextmanager

import pytest
from flask import g

from src.common.errors import ApiError
from src.model import ChatMessage, Conversation, User, db
from src.services import conversation_service as cs


@pytest.fixture()
def pair(school_fixtures, user_factory):
    """同校两名 approved 学生（alice id 小 / bob id 大，跨用例独立）。"""
    alice = user_factory(
        username="alice", student_no="2024010101", nickname="爱丽丝",
        school_id=school_fixtures.multi.id, campus_id=school_fixtures.east.id,
        auth_status="approved",
    )
    bob = user_factory(
        username="bob", student_no="2024010102", nickname="鲍勃",
        school_id=school_fixtures.multi.id, campus_id=school_fixtures.east.id,
        auth_status="approved",
    )
    return alice, bob


def _user(user_dict: dict) -> User:
    return db.session.get(User, user_dict["id"])


@contextmanager
def _scope_of(app, user_dict: dict):
    """学生请求作用域（service 级直调不经 before_request，按 b3 先例手动注入）。"""
    with app.test_request_context():
        g.current_user = None
        g.school_id = user_dict["school_id"]
        g.scope_all = False
        yield


def _raise_code(payload: dict, user: User) -> tuple[int, str, object]:
    """调 get_or_create 返回 (code, message, data)；不抛出。"""
    try:
        cs.get_or_create(user, payload)
    except ApiError as err:
        return err.error.code, err.message, err.data
    raise AssertionError("应当抛出 ApiError")



@pytest.fixture()
def list_as(app):
    """list_conversations 的请求作用域包装（service 级直调不经
    before_request，手动注入 g.school_id，b3 test_scoped_query 先例）。"""

    def _list(user_dict: dict, page: int = 1, page_size: int = 20) -> dict:
        with _scope_of(app, user_dict):
            return cs.list_conversations(_user(user_dict), page, page_size)

    return _list


@pytest.fixture()
def admin_user(school_fixtures, user_factory):
    return user_factory(
        username="chatadmin", student_no="2024010199", nickname="管理员甲",
        school_id=school_fixtures.multi.id,
        auth_status="approved", role="admin",
    )


class TestCreateValidationChain:
    """校验链顺序（契约）：管理员 9003 → 对端 9002 → 与自己 9001。"""

    def test_admin_9003(self, pair, admin_user, list_as):
        _, bob = pair
        code, message, _ = _raise_code({"peer_id": bob["id"]}, _user(admin_user))
        assert code == 9003
        assert message == "管理员无聊天能力，不能发起会话"

    def test_body_not_dict_9001(self, pair):
        alice, _ = pair
        code, _, data = _raise_code(None, _user(alice))
        assert code == 9001 and "body" in data["fields"]

    @pytest.mark.parametrize("bad", ["2", None, True, 2.5])
    def test_peer_id_not_int_9001(self, pair, bad):
        alice, _ = pair
        code, _, data = _raise_code({"peer_id": bad}, _user(alice))
        assert code == 9001 and "peer_id" in data["fields"]

    def test_peer_missing_9001(self, pair):
        alice, _ = pair
        code, _, data = _raise_code({}, _user(alice))
        assert code == 9001 and "peer_id" in data["fields"]

    def test_peer_not_exists_9002(self, pair):
        alice, _ = pair
        code, message, _ = _raise_code({"peer_id": 99999999}, _user(alice))
        assert code == 9002
        assert message == "对方不存在或不可发起会话"

    def test_peer_cross_school_9002(self, pair, school_fixtures, user_factory):
        alice, _ = pair
        other_school = user_factory(
            username="outsider", student_no="2024020201", nickname="外校生",
            school_id=school_fixtures.single.id,
            auth_status="approved",
        )
        code, message, _ = _raise_code({"peer_id": other_school["id"]}, _user(alice))
        assert (code, message) == (9002, "对方不存在或不可发起会话")

    def test_peer_is_admin_9002(self, pair, admin_user):
        alice, _ = pair
        code, _, _ = _raise_code({"peer_id": admin_user["id"]}, _user(alice))
        assert code == 9002

    @pytest.mark.parametrize("status", ["unverified", "pending", "rejected"])
    def test_peer_not_approved_9002(self, pair, user_factory, school_fixtures, status):
        alice, _ = pair
        peer = user_factory(
            username=f"peer-{status}", student_no=f"20240103{status[:2]}",
            nickname=f"未认证{status}", school_id=school_fixtures.multi.id,
            auth_status=status,
        )
        code, _, _ = _raise_code({"peer_id": peer["id"]}, _user(alice))
        assert code == 9002

    def test_self_conversation_9001(self, pair):
        alice, _ = pair
        code, _, data = _raise_code({"peer_id": alice["id"]}, _user(alice))
        assert code == 9001
        assert data["fields"]["peer_id"] == "不能与自己发起会话"


class TestCreateNormalizeAndReuse:
    def test_create_normalizes_pair(self, pair):
        """大 id 发起：user_a_id < user_b_id 规范化 + school_id 冗余落库。"""
        alice, bob = pair
        assert alice["id"] < bob["id"]
        summary = cs.get_or_create(_user(bob), {"peer_id": alice["id"]})
        conv = db.session.get(Conversation, summary["id"])
        assert (conv.user_a_id, conv.user_b_id) == (alice["id"], bob["id"])
        assert conv.school_id == alice["school_id"]

    def test_new_conversation_summary_shape(self, pair):
        alice, bob = pair
        summary = cs.get_or_create(_user(alice), {"peer_id": bob["id"]})
        assert summary["peer"]["id"] == bob["id"]
        assert summary["peer"]["nickname"] == bob["nickname"]
        assert summary["last_message"] is None
        assert summary["unread_count"] == 0
        assert summary["created_at"]

    def test_reuse_both_directions_same_id(self, pair):
        """双序复用：任一方向发起只会得到同一条会话（FR-CHT-02/03）。"""
        alice, bob = pair
        first = cs.get_or_create(_user(alice), {"peer_id": bob["id"]})
        second = cs.get_or_create(_user(bob), {"peer_id": alice["id"]})
        assert first["id"] == second["id"]

    def test_reuse_with_last_message(self, pair, fake_redis):
        alice, bob = pair
        conv_id = cs.get_or_create(_user(alice), {"peer_id": bob["id"]})["id"]
        cs.send_message(alice["id"], conv_id, {
            "client_msg_id": "c1", "content": "你好", "content_type": "text",
            "image_id": None,
        })
        summary = cs.get_or_create(_user(bob), {"peer_id": alice["id"]})
        assert summary["id"] == conv_id
        assert summary["last_message"]["message_id"] > 0
        assert summary["last_message"]["content"] == "你好"
        assert summary["unread_count"] == 1  # bob 作为接收方 1 条未读

    def test_concurrent_double_open_hits_uk_and_reuses(self, pair, monkeypatch):
        """并发双开：预插同 pair 行 + 首查放空 → INSERT 撞 uk_user_pair →
        回滚后按同一规范化口径转复用（对标 b3 下单锁审查项）。"""
        alice, bob = pair
        user_a, user_b = min(alice["id"], bob["id"]), max(alice["id"], bob["id"])
        db.session.add(Conversation(user_a_id=user_a, user_b_id=user_b,
                                    school_id=alice["school_id"]))
        db.session.commit()
        origin = cs._find_pair
        probe = {"first": True}

        def _fake(a, b):
            if probe["first"]:
                probe["first"] = False  # 模拟并发窗口：创建前查询未见表
                return None
            return origin(a, b)

        monkeypatch.setattr(cs, "_find_pair", _fake)
        summary = cs.get_or_create(_user(bob), {"peer_id": alice["id"]})
        assert not probe["first"]  # 复用路径确已回查
        assert db.session.query(Conversation).count() == 1  # 未产生第二条
        conv = db.session.get(Conversation, summary["id"])
        assert (conv.user_a_id, conv.user_b_id) == (user_a, user_b)


class TestListConversations:
    def test_admin_9003(self, pair, admin_user, list_as):
        try:
            list_as(admin_user)
        except ApiError as err:
            assert err.error.code == 9003
            assert err.message == "管理员无聊天能力，不能查看会话列表"
        else:
            raise AssertionError("应当抛出 ApiError")

    def test_only_my_conversations(self, pair, school_fixtures, user_factory, list_as):
        alice, bob = pair
        carol = user_factory(
            username="carol", student_no="2024010103", nickname="卡罗尔",
            school_id=school_fixtures.multi.id, auth_status="approved",
        )
        cs.get_or_create(_user(alice), {"peer_id": bob["id"]})
        cs.get_or_create(_user(carol), {"peer_id": bob["id"]})  # 他人会话
        result = list_as(alice)
        peers = [item["peer"]["id"] for item in result["items"]]
        assert peers == [bob["id"]]

    def test_empty_conversation_sorts_last(self, pair, user_factory, school_fixtures, list_as):
        """排序三键：last_message_at DESC, id DESC；空会话恒排最后。"""
        alice, bob = pair
        carol = user_factory(
            username="carol2", student_no="2024010104", nickname="卡罗尔二",
            school_id=school_fixtures.multi.id, auth_status="approved",
        )
        dave = user_factory(
            username="dave", student_no="2024010105", nickname="戴夫",
            school_id=school_fixtures.multi.id, auth_status="approved",
        )
        with_msg = cs.get_or_create(_user(alice), {"peer_id": bob["id"]})
        cs.send_message(alice["id"], with_msg["id"], {
            "client_msg_id": "c1", "content": "hi", "content_type": "text",
            "image_id": None,
        })
        empty = cs.get_or_create(_user(alice), {"peer_id": carol["id"]})
        later = cs.get_or_create(_user(alice), {"peer_id": dave["id"]})
        cs.send_message(dave["id"], later["id"], {
            "client_msg_id": "c2", "content": "in", "content_type": "text",
            "image_id": None,
        })
        result = list_as(alice)
        ids = [item["id"] for item in result["items"]]
        assert ids[0] == later["id"]      # 最新消息的会话在前
        assert ids[1] == with_msg["id"]
        assert ids[-1] == empty["id"]     # 空会话恒排最后
        assert set(ids) == {with_msg["id"], empty["id"], later["id"]}

    def test_pagination_container(self, pair, list_as):
        alice, bob = pair
        cs.get_or_create(_user(alice), {"peer_id": bob["id"]})
        result = list_as(alice)
        assert result["page"] == 1 and result["page_size"] == 20
        assert result["total"] == 1 and result["pages"] == 1

    def test_unread_by_viewer_perspective(self, pair, fake_redis, list_as):
        """unread_a = user_a 作为接收方的未读：视角互不串数。"""
        alice, bob = pair
        conv_id = cs.get_or_create(_user(alice), {"peer_id": bob["id"]})["id"]
        cs.send_message(alice["id"], conv_id, {
            "client_msg_id": "c1", "content": "1", "content_type": "text",
            "image_id": None,
        })
        cs.send_message(alice["id"], conv_id, {
            "client_msg_id": "c2", "content": "2", "content_type": "text",
            "image_id": None,
        })
        mine = list_as(bob)   # bob 收到 2 条未读
        peer_view = list_as(alice)  # alice 0 未读
        assert mine["items"][0]["unread_count"] == 2
        assert peer_view["items"][0]["unread_count"] == 0
        meta = fake_redis.hgetall(cs.meta_key(conv_id))
        assert meta["unread_b"] == "2"  # bob = user_b（id 大）

    def test_unread_fallback_to_mysql_when_redis_down(self, pair, fake_redis, list_as):
        alice, bob = pair
        conv_id = cs.get_or_create(_user(alice), {"peer_id": bob["id"]})["id"]
        cs.send_message(alice["id"], conv_id, {
            "client_msg_id": "c1", "content": "1", "content_type": "text",
            "image_id": None,
        })
        fake_redis.fail = True  # 缓存不可用 → 回源 COUNT（降级不影响正确性）
        result = list_as(bob)
        assert result["items"][0]["unread_count"] == 1

    def test_unread_missing_field_falls_back(self, pair, fake_redis, list_as):
        """meta 存在但缺当前视角字段（如键只写对端）→ 回源 MySQL。"""
        alice, bob = pair
        conv_id = cs.get_or_create(_user(alice), {"peer_id": bob["id"]})["id"]
        cs.send_message(alice["id"], conv_id, {
            "client_msg_id": "c1", "content": "1", "content_type": "text",
            "image_id": None,
        })
        # 清掉 unread_b 字段但保留 meta 键（保留其他字段）
        fake_redis.hashes[cs.meta_key(conv_id)].pop("unread_b")
        result = list_as(bob)
        assert result["items"][0]["unread_count"] == 1

    def test_unread_zero_after_mark_read(self, pair, fake_redis, list_as):
        alice, bob = pair
        conv_id = cs.get_or_create(_user(alice), {"peer_id": bob["id"]})["id"]
        cs.send_message(alice["id"], conv_id, {
            "client_msg_id": "c1", "content": "1", "content_type": "text",
            "image_id": None,
        })
        cs.mark_read(_user(bob), conv_id, {})
        result = list_as(bob)
        assert result["items"][0]["unread_count"] == 0
        unread_rows = (
            db.session.query(ChatMessage)
            .filter(ChatMessage.conversation_id == conv_id,
                    ChatMessage.read_at.is_(None))
            .count()
        )
        assert unread_rows == 0


class TestConversationIdsOfConsistency:
    """审查 S-3：conversation_ids_of 与会话列表查询口径统一（同构写法）。"""

    def test_ids_match_list_scope_for_same_user(
        self, pair, user_factory, school_fixtures, list_as
    ):
        """同用户场景：自动 join 集合与列表查询返回同一会话集合。"""
        alice, bob = pair
        carol = user_factory(
            username="carol9", student_no="2024010198", nickname="卡罗尔九",
            school_id=school_fixtures.multi.id, auth_status="approved",
        )
        first = cs.get_or_create(_user(alice), {"peer_id": bob["id"]})
        second = cs.get_or_create(_user(alice), {"peer_id": carol["id"]})
        ids = cs.conversation_ids_of(alice["id"], alice["school_id"])
        list_ids = [item["id"] for item in list_as(alice)["items"]]
        assert set(ids) == set(list_ids) == {first["id"], second["id"]}

    def test_school_scope_unified_dirty_row_excluded(
        self, pair, user_factory, school_fixtures, list_as
    ):
        """school 过滤真实生效：脏 school_id 行两查询一致排除。

        经 API 不可达的脏数据（直插绕过创建校验，模拟口径差异最坏情形）：
        旧裸 ``or_`` 口径会把它混入自动 join 集合，统一后与列表（scoped）
        口径一致排除——uk 双侧同校不变式下的语义零变化由此钉住。
        """
        alice, bob = pair
        carol = user_factory(
            username="carol8", student_no="2024010197", nickname="卡罗尔八",
            school_id=school_fixtures.multi.id, auth_status="approved",
        )
        dirty = Conversation(
            user_a_id=alice["id"], user_b_id=carol["id"],
            school_id=school_fixtures.single.id,  # 冗余 school 段为他校（脏）
        )
        db.session.add(dirty)
        db.session.commit()
        ids = cs.conversation_ids_of(alice["id"], alice["school_id"])
        assert dirty.id not in ids
        list_ids = {item["id"] for item in list_as(alice)["items"]}
        assert set(ids) == list_ids
        # 过滤条件非摆设：换他校 school 口径确能命中该行（正向对照证参数有效）
        assert cs.conversation_ids_of(alice["id"], school_fixtures.single.id) == [dirty.id]


class TestUnreadSelfHeal:
    """b4 联调 F2：meta 写失败自愈——DEL 作废 → 读 miss → 回源 COUNT 重建。

    联调实测场景：降级窗口 hincrby 漏记 1 条未读（meta 30 vs MySQL 权威
    31），恢复后缓存优先永久返回错值、无 TTL 无自愈。修复口径：写失败即
    DEL 作废半写 meta；恢复后 unread 读取 miss 回源 COUNT 并回填重建；
    meta 成功写顺续期 TTL（DEL 也失败时的兜底，裁量强化）。
    """

    def _send_n(self, sender_id: int, conv_id: int, ids: range) -> None:
        for i in ids:
            cs.send_message(sender_id, conv_id, {
                "client_msg_id": f"cmid-{i}", "content": str(i), "content_type": "text",
                "image_id": None,
            })

    def test_degraded_miss_self_heals_30_to_31(self, pair, fake_redis, list_as):
        """30 条正常入账 + 降级窗口漏记 1 条 → 恢复后读数 31（对齐联调场景）。"""
        alice, bob = pair
        conv_id = cs.get_or_create(_user(alice), {"peer_id": bob["id"]})["id"]
        self._send_n(alice["id"], conv_id, range(30))
        assert fake_redis.hgetall(cs.meta_key(conv_id))["unread_b"] == "30"

        # 降级窗口：仅 hincrby 失败（半写，联调 REDIS 断连期间漏记同型）
        real_hincrby = fake_redis.hincrby

        def _fail_hincrby(*args, **kwargs):
            raise ConnectionError("模拟降级窗口 hincrby 失败")

        fake_redis.hincrby = _fail_hincrby
        cs.send_message(alice["id"], conv_id, {
            "client_msg_id": "cmid-degraded", "content": "degraded",
            "content_type": "text", "image_id": None,
        })
        fake_redis.hincrby = real_hincrby  # Redis 恢复

        # MySQL 权威 31；半写 meta 已被写失败自愈 DEL 作废（不残留 30 带病服务）
        assert (
            db.session.query(ChatMessage).filter_by(conversation_id=conv_id).count() == 31
        )
        assert fake_redis.hashes.get(cs.meta_key(conv_id)) in (None, {})

        # 恢复后读取：miss → 回源 COUNT → 回填重建，读数与 MySQL 最终一致
        result = list_as(bob)
        assert result["items"][0]["unread_count"] == 31
        assert fake_redis.hgetall(cs.meta_key(conv_id))["unread_b"] == "31"

    def test_mark_read_failure_invalidates_and_rebuilds_zero(
        self, pair, fake_redis, list_as
    ):
        """已读清零写失败同样自愈：DEL 作废 → 读回源 COUNT=0 → 重建 0。"""
        alice, bob = pair
        conv_id = cs.get_or_create(_user(alice), {"peer_id": bob["id"]})["id"]
        self._send_n(alice["id"], conv_id, range(3))
        real_hset = fake_redis.hset

        def _fail_hset(*args, **kwargs):
            raise ConnectionError("模拟已读清零 hset 失败")

        fake_redis.hset = _fail_hset
        cs.mark_read(_user(bob), conv_id, {})
        fake_redis.hset = real_hset
        assert fake_redis.hashes.get(cs.meta_key(conv_id)) in (None, {})  # 已作废
        result = list_as(bob)
        assert result["items"][0]["unread_count"] == 0  # 回源 COUNT（MySQL 已置已读）
        assert fake_redis.hgetall(cs.meta_key(conv_id))["unread_b"] == "0"  # 已重建

    def test_rebuild_only_when_cache_readable(self, pair, fake_redis, list_as):
        """读取本身故障（Redis 仍不可用）只回源不回填（写必失败，零写放大）。"""
        alice, bob = pair
        conv_id = cs.get_or_create(_user(alice), {"peer_id": bob["id"]})["id"]
        self._send_n(alice["id"], conv_id, range(2))
        meta_before = dict(fake_redis.hashes[cs.meta_key(conv_id)])
        fake_redis.fail = True
        result = list_as(bob)
        assert result["items"][0]["unread_count"] == 2  # 回源正确
        # 无回填尝试：meta 恰为降级前内容（未新增字段，写放大为零）
        assert fake_redis.hashes.get(cs.meta_key(conv_id)) == meta_before

    def test_meta_write_sets_ttl(self, pair, fake_redis, list_as):
        """裁量强化：meta 成功写顺续期 TTL（DEL 也失败的降级窗口兜底）。"""
        alice, bob = pair
        conv_id = cs.get_or_create(_user(alice), {"peer_id": bob["id"]})["id"]
        self._send_n(alice["id"], conv_id, range(1))
        assert fake_redis.ttls.get(cs.meta_key(conv_id)) == cs.CHAT_META_TTL_SECONDS
        # 读 miss 重建路径同样续期
        fake_redis.hashes[cs.meta_key(conv_id)].pop("unread_b")
        list_as(bob)
        assert fake_redis.ttls.get(cs.meta_key(conv_id)) == cs.CHAT_META_TTL_SECONDS


class TestUnreadDirtyKeyDefense:
    """b4 联调 R2 F5：命中侧 last_message_id 便宜比对防脏键 HIT。

    R1 时代遗留的无 TTL meta 键在恢复后被 HIT，unread 与 MySQL 永久偏差
    （联调实测 31 vs 34 形态）。修复口径：命中时比对会话权威行（已加载
    列属性，零额外查询）与 meta 的 last_message_id 水位——不一致（含行
    为 None 而 meta 带水印的边缘）视同 miss → 回源 COUNT + 重建（顺带
    水位归一 + TTL）；一致键零行为变化。
    """

    def _send_n(self, sender_id: int, conv_id: int, ids: range) -> None:
        for i in ids:
            cs.send_message(sender_id, conv_id, {
                "client_msg_id": f"cmid-{i}", "content": str(i), "content_type": "text",
                "image_id": None,
            })

    def _legacy_advance_row(self, conv_id: int, sender: dict, receiver: dict, n: int) -> int:
        """绕开 Redis 直插 n 条消息并推进行水位（模拟 R1 降级窗 MySQL 推进而 meta 卡旧）。"""
        from src.model import cst_now

        conversation = db.session.get(Conversation, conv_id)
        last_id = conversation.last_message_id or 0
        for _ in range(n):
            row = ChatMessage(
                conversation_id=conv_id, sender_id=sender["id"],
                receiver_id=receiver["id"], content_type="text",
                content="legacy", created_at=cst_now(),
            )
            db.session.add(row)
            db.session.flush()
            last_id = row.id
        conversation.last_message_id = last_id
        conversation.last_message_at = cst_now()
        db.session.commit()
        return last_id

    def test_dirty_watermark_hit_falls_back_and_rebuilds(
        self, pair, fake_redis, list_as
    ):
        """脏键 HIT（meta 卡旧）→ 回源 COUNT 重建：读数对齐 MySQL 且水位归一。"""
        alice, bob = pair
        conv_id = cs.get_or_create(_user(alice), {"peer_id": bob["id"]})["id"]
        self._send_n(alice["id"], conv_id, range(3))
        meta = fake_redis.hgetall(cs.meta_key(conv_id))
        assert meta["unread_b"] == "3" and meta["last_message_id"].isdigit()

        new_watermark = self._legacy_advance_row(conv_id, alice, bob, 2)  # MySQL 3→5，meta 未动

        result = list_as(bob)  # HIT raw=3，但水印 id3 ≠ 行 id5 → 视同 miss
        assert result["items"][0]["unread_count"] == 5  # 回源 COUNT（联调 31 vs 34 同形态）
        healed = fake_redis.hgetall(cs.meta_key(conv_id))
        assert healed["unread_b"] == "5"  # 重建
        assert healed["last_message_id"] == str(new_watermark)  # 水位归一
        assert fake_redis.ttls.get(cs.meta_key(conv_id)) == cs.CHAT_META_TTL_SECONDS

    def test_consistent_hit_served_without_fallback(self, pair, fake_redis, list_as):
        """一致键零行为变化：缓存值照读（哪怕与 MySQL 不同）、meta 零改写。"""
        alice, bob = pair
        conv_id = cs.get_or_create(_user(alice), {"peer_id": bob["id"]})["id"]
        self._send_n(alice["id"], conv_id, range(1))
        # 水印一致、unread 人为置 7（≠ MySQL COUNT=1）：缓存照常服务
        fake_redis.hset(cs.meta_key(conv_id), key="unread_b", value=7)
        meta_before = dict(fake_redis.hashes[cs.meta_key(conv_id)])
        result = list_as(bob)
        assert result["items"][0]["unread_count"] == 7  # 命中缓存而非回源 COUNT
        assert fake_redis.hashes.get(cs.meta_key(conv_id)) == meta_before  # 零改写

    def test_empty_conversation_meta_watermark_edge(self, pair, fake_redis, list_as):
        """空会话边缘：行无消息而 meta 带水印 → 不一致 → 回源 0 + 清水印。"""
        alice, bob = pair
        conv_id = cs.get_or_create(_user(alice), {"peer_id": bob["id"]})["id"]
        # 干净空会话 meta（无水印）= 一致 HIT（零行为变化对照；get_or_create
        # 的 alice 视角回填 unread_a、bob 首读 miss 回填 unread_b）
        cs.unread_count(db.session.get(Conversation, conv_id), bob["id"])
        assert fake_redis.hgetall(cs.meta_key(conv_id)) == {"unread_a": "0", "unread_b": "0"}
        # 脏水印注入（R1 遗留形态）→ 视同 miss
        fake_redis.hset(cs.meta_key(conv_id), key="last_message_id", value=999)
        result = list_as(bob)
        assert result["items"][0]["unread_count"] == 0  # 回源 COUNT=0
        healed = fake_redis.hgetall(cs.meta_key(conv_id))
        assert healed == {"unread_a": "0", "unread_b": "0"}  # 脏水印已清、未再回填水印
        assert fake_redis.ttls.get(cs.meta_key(conv_id)) == cs.CHAT_META_TTL_SECONDS

    def test_read_failure_keeps_no_rebuild_semantics(self, pair, fake_redis, list_as):
        """读取本身故障维持既有口径：只回源不回填（F2 语义不被 F5 改动）。"""
        alice, bob = pair
        conv_id = cs.get_or_create(_user(alice), {"peer_id": bob["id"]})["id"]
        self._send_n(alice["id"], conv_id, range(2))
        meta_before = dict(fake_redis.hashes[cs.meta_key(conv_id)])
        fake_redis.fail = True
        result = list_as(bob)
        assert result["items"][0]["unread_count"] == 2
        assert fake_redis.hashes.get(cs.meta_key(conv_id)) == meta_before
