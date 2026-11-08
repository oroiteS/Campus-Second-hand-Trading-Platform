"""会话四态门控测试（REST；R8/裁定 2 + R9/be-2 按角色分码）。

pending 只读（读放行 / 写 9003）/ suspended 分码（对端 404/9002、被撤销
方本人 403/1004）/ invalidated 全禁（列表为过滤）/ can_write 能力字段 /
创建复用墓碑拒绝（防探测统一 404 体）。WS 事件层留待第 10 步。
"""

import pytest

from src.common.errors import ApiError
from src.model import Conversation, User, db
from src.services import conversation_service


@pytest.fixture()
def pair(db_create_all, user_factory, school_fixtures):
    """同校 approved 学生对。"""
    a = user_factory(
        school_id=school_fixtures.multi.id, campus_id=school_fixtures.east.id,
        auth_status="approved", nickname="甲",
    )
    b = user_factory(
        school_id=school_fixtures.multi.id, campus_id=school_fixtures.east.id,
        auth_status="approved", nickname="乙",
    )
    conversation = Conversation(
        user_a_id=a["id"], user_b_id=b["id"], school_id=school_fixtures.multi.id
    )
    db.session.add(conversation)
    db.session.commit()
    return a, b, conversation


def _user(user_id: int) -> User:
    return db.session.get(User, user_id)


def test_real_revoke_and_cross_school_recertification(
    client, db_create_all, user_factory, school_fixtures, make_auth_header, png_upload
):
    """从首次认证建立历史，再撤证、异校审核及迁回；不直接伪造用户状态。"""
    admin = user_factory(role="admin")
    a, b = user_factory(), user_factory()
    admin_headers = make_auth_header(admin["id"])

    def approve(user, school_id, campus_id=None):
        form = {"school_id": str(school_id), "real_name": "测试",
                "student_no": user["student_no"], **png_upload()}
        if campus_id is not None:
            form["campus_id"] = str(campus_id)
        response = client.post(
            "/api/certification/applications", headers=make_auth_header(user["id"]),
            data=form, content_type="multipart/form-data",
        )
        assert response.status_code == 200
        application_id = response.get_json()["data"]["id"]
        response = client.post(
            f"/api/admin/certifications/{application_id}/review",
            headers=admin_headers, json={"action": "approve"},
        )
        assert response.status_code == 200

    for user in (a, b):
        approve(user, school_fixtures.multi.id, school_fixtures.east.id)
    response = client.post(
        "/api/conversations", headers=make_auth_header(a["id"]), json={"peer_id": b["id"]}
    )
    assert response.status_code == 200
    conversation_id = response.get_json()["data"]["id"]
    assert client.post(
        f"/api/admin/users/{b['id']}/certification/revoke", headers=admin_headers
    ).status_code == 200
    for user, expected in ((a, (404, 9002)), (b, (403, 1004))):
        response = client.get(
            f"/api/conversations/{conversation_id}/messages",
            headers=make_auth_header(user["id"]),
        )
        assert (response.status_code, response.get_json()["code"]) == expected
    approve(b, school_fixtures.single.id)
    conversation = db.session.get(Conversation, conversation_id)
    assert db.session.get(User, b["id"]).school_id == school_fixtures.single.id
    assert conversation.invalidated_at is not None
    timestamp = conversation.invalidated_at
    assert client.post(
        f"/api/admin/users/{b['id']}/certification/revoke", headers=admin_headers
    ).status_code == 200
    approve(b, school_fixtures.multi.id, school_fixtures.east.id)
    db.session.expire_all()
    assert db.session.get(Conversation, conversation_id).invalidated_at == timestamp
    for user in (a, b):
        response = client.get(
            f"/api/conversations/{conversation_id}/messages",
            headers=make_auth_header(user["id"]),
        )
        assert (response.status_code, response.get_json()["code"]) == (404, 9002)


class TestPendingReadOnly:
    def test_pending_state_listed_and_readable_with_can_write_false(
        self, client, db_create_all, pair, make_auth_header
    ):
        a, b, conversation = pair
        conversation.history_audit_state = "pending"
        db.session.commit()
        # 列表照常出现（读放行；列表是过滤不是 404）
        res = client.get("/api/conversations", headers=make_auth_header(a["id"]))
        ids = [item["id"] for item in res.get_json()["data"]["items"]]
        assert conversation.id in ids
        # 历史 200 + can_write=false + 原分页字段齐全
        res = client.get(
            f"/api/conversations/{conversation.id}/messages",
            headers=make_auth_header(a["id"]),
        )
        assert res.status_code == 200
        data = res.get_json()["data"]
        assert data["can_write"] is False
        assert {"items", "page", "page_size", "total", "pages", "can_write"} == set(data)

    def test_pending_write_rejected_with_generic_9003(
        self, db_create_all, pair
    ):
        """pending 写拒绝：REST 已读 409/9003 通用文案；WS send 同码同文。"""
        a, b, conversation = pair
        conversation.history_audit_state = "pending"
        db.session.commit()
        for user_id in (a["id"], b["id"]):
            with pytest.raises(ApiError) as exc:
                conversation_service.mark_read(
                    _user(user_id), conversation.id, {}
                )
            assert (exc.value.error.code, exc.value.message) == (
                9003,
                "会话当前不可操作，请稍后刷新重试",
            )
        # 服务层 send_message（WS 入口权威口径）同拒 9003
        with pytest.raises(ApiError) as exc:
            conversation_service.send_message(
                a["id"], conversation.id,
                {"client_msg_id": "m1", "content_type": "text", "content": "hi"},
            )
        assert (exc.value.error.code, exc.value.message) == (
            9003,
            "会话当前不可操作，请稍后刷新重试",
        )

    def test_pending_to_verified_restores_full_capability(
        self, client, db_create_all, pair, make_auth_header
    ):
        a, b, conversation = pair
        conversation.history_audit_state = "pending"
        db.session.commit()
        with pytest.raises(ApiError):
            conversation_service.mark_read(_user(a["id"]), conversation.id, {})
        conversation.history_audit_state = "verified"  # 人工核验转 verified
        db.session.commit()
        res = client.get(
            f"/api/conversations/{conversation.id}/messages",
            headers=make_auth_header(a["id"]),
        )
        assert res.get_json()["data"]["can_write"] is True
        data, _conversation = conversation_service.mark_read(
            _user(a["id"]), conversation.id, {}
        )
        assert data["unread_count"] == 0

    def test_pending_to_invalidated_blocks_all(
        self, client, db_create_all, pair, make_auth_header
    ):
        """判迁校 → 同事务 invalidated：读取与写入一并 404/9002、列表不返回。"""
        from src.model import cst_now

        a, b, conversation = pair
        conversation.history_audit_state = "pending"
        db.session.commit()
        conversation.invalidated_at = cst_now()  # 判迁校（同事务置墓碑）
        db.session.commit()
        res = client.get("/api/conversations", headers=make_auth_header(a["id"]))
        ids = [item["id"] for item in res.get_json()["data"]["items"]]
        assert conversation.id not in ids
        res = client.get(
            f"/api/conversations/{conversation.id}/messages",
            headers=make_auth_header(a["id"]),
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)
        with pytest.raises(ApiError) as exc:
            conversation_service.mark_read(_user(a["id"]), conversation.id, {})
        assert exc.value.error.code == 9002


class TestSuspendedSplitCodes:
    def test_peer_gets_404_and_list_filters(
        self, client, db_create_all, pair, make_auth_header
    ):
        """对端（仍 approved）：列表不返回、历史/已读 404/9002、未读不计。"""
        a, b, conversation = pair
        row = db.session.get(User, b["id"])
        row.auth_status = "unverified"  # b 被撤销认证 → suspended
        db.session.commit()
        res = client.get("/api/conversations", headers=make_auth_header(a["id"]))
        ids = [item["id"] for item in res.get_json()["data"]["items"]]
        assert conversation.id not in ids  # 不返回且未读不计
        res = client.get(
            f"/api/conversations/{conversation.id}/messages",
            headers=make_auth_header(a["id"]),
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)
        with pytest.raises(ApiError) as exc:
            conversation_service.mark_read(_user(a["id"]), conversation.id, {})
        assert exc.value.error.code == 9002

    def test_revoked_user_hits_1004_at_route_guard(
        self, client, db_create_all, pair, make_auth_header
    ):
        """被撤销方本人：@verified_required 先拦 403/1004（到不了 service）。"""
        a, b, conversation = pair
        row = db.session.get(User, b["id"])
        row.auth_status = "unverified"
        db.session.commit()
        for path in (
            "/api/conversations",
            f"/api/conversations/{conversation.id}/messages",
        ):
            res = client.get(path, headers=make_auth_header(b["id"]))
            assert (res.status_code, res.get_json()["code"]) == (403, 1004)
        res = client.post(
            f"/api/conversations/{conversation.id}/read",
            headers=make_auth_header(b["id"]),
        )
        assert (res.status_code, res.get_json()["code"]) == (403, 1004)

    def test_same_school_reapprove_auto_restores(
        self, client, db_create_all, pair, make_auth_header
    ):
        """同校重新认证通过 → 自动恢复（无墓碑、无需人工核验）。"""
        a, b, conversation = pair
        row = db.session.get(User, b["id"])
        row.auth_status = "unverified"
        db.session.commit()
        with pytest.raises(ApiError):
            conversation_service.mark_read(_user(a["id"]), conversation.id, {})
        row.auth_status = "approved"  # 同校重认证通过
        db.session.commit()
        data, _conversation = conversation_service.mark_read(
            _user(a["id"]), conversation.id, {}
        )
        assert data["unread_count"] == 0
        conv_row = db.session.get(Conversation, conversation.id)
        assert conv_row.invalidated_at is None  # 不写墓碑


class TestInvalidatedTombstone:
    def test_tombstone_blocks_reuse_with_anti_probe_body(
        self, client, db_create_all, pair, make_auth_header
    ):
        """POST /conversations 墓碑拒绝复用：完整统一 404 体（§3.9-1）。"""
        from src.model import cst_now

        a, b, conversation = pair
        conversation.invalidated_at = cst_now()
        db.session.commit()
        res = client.post(
            "/api/conversations",
            headers=make_auth_header(a["id"]),
            json={"peer_id": b["id"]},
        )
        assert res.status_code == 404
        body = res.get_json()
        assert (body["code"], body["message"], body["data"]) == (
            9002,
            "对方不存在或不可发起会话",
            None,
        )

    def test_tombstone_not_in_list_and_messages_404(
        self, client, db_create_all, pair, make_auth_header
    ):
        from src.model import cst_now

        a, b, conversation = pair
        conversation.invalidated_at = cst_now()
        db.session.commit()
        res = client.get("/api/conversations", headers=make_auth_header(a["id"]))
        assert conversation.id not in [
            item["id"] for item in res.get_json()["data"]["items"]
        ]
        res = client.get(
            f"/api/conversations/{conversation.id}/messages",
            headers=make_auth_header(a["id"]),
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)
        # 与「普通不存在会话」同码同文（会话不存在文案不被墓碑改写）
        res_missing = client.get(
            "/api/conversations/999999/messages", headers=make_auth_header(a["id"])
        )
        assert res.get_json()["message"] == res_missing.get_json()["message"]

    def test_state_derivation_order_short_circuits(
        self, db_create_all, pair
    ):
        """四态派生顺序（按序短路，禁止合并）：墓碑优先于认证态与 pending。"""
        a, b, conversation = pair
        row_b = db.session.get(User, b["id"])
        row_b.auth_status = "unverified"  # suspended 形态
        conversation.history_audit_state = "pending"
        db.session.commit()
        from src.model import cst_now

        conversation.invalidated_at = cst_now()  # 墓碑优先
        db.session.commit()
        state = conversation_service.derive_conversation_state(
            conversation, _user(a["id"]), row_b
        )
        assert state == "invalidated"
        conversation.invalidated_at = None
        db.session.commit()
        assert conversation_service.derive_conversation_state(
            conversation, _user(a["id"]), row_b
        ) == "suspended"  # suspended 优先于 pending
        row_b.auth_status = "approved"
        db.session.commit()
        assert conversation_service.derive_conversation_state(
            conversation, _user(a["id"]), row_b
        ) == "pending"
        conversation.history_audit_state = "verified"
        db.session.commit()
        assert conversation_service.derive_conversation_state(
            conversation, _user(a["id"]), row_b
        ) == "verified"
