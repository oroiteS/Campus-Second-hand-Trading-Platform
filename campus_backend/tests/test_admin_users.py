"""管理用户测试：列表（零 email/phone + 订单去重 + 字面 keyword）、封禁
两码两链（R8/裁定 3 + R9/裁定 4 顺序）、解封不回退、撤销认证联动、
display_name_recalc 后缀微改回归。"""

from decimal import Decimal
from types import SimpleNamespace

import pytest

from src.common import security, token_store
from src.model import Order, Product, User, db
from src.services import user_service


@pytest.fixture()
def admin(db_create_all, user_factory):
    return user_factory(role="admin")


@pytest.fixture()
def make_token(app):
    """按用户 id 直签 token（可指定 tv），返回 Bearer 头。"""
    from types import SimpleNamespace

    def _make(user_id: int, *, token_version: int = 0, with_tv: bool = True) -> dict:
        with app.app_context():
            if with_tv:
                token, _ = security.issue_token(
                    SimpleNamespace(id=user_id, token_version=token_version)
                )
            else:
                from flask_jwt_extended import create_access_token

                token = create_access_token(identity=str(user_id))
        return {"Authorization": f"Bearer {token}"}

    return _make


class TestAdminListUsers:
    def test_items_contain_no_email_or_phone(self, admin, user_factory):
        user_factory(nickname="甲")
        result = user_service.admin_list_users(None, None, None, None, 1, 20)
        for item in result["items"]:
            assert "email" not in item and "phone" not in item
            assert set(item) == {
                "id", "username", "student_no", "nickname", "display_name",
                "school", "campus", "role", "auth_status", "status",
                "product_count", "order_count", "created_at",
            }

    def test_filters_by_school_auth_status_status(self, admin, user_factory, school_fixtures):
        a = user_factory(school_id=school_fixtures.multi.id, auth_status="approved")
        b = user_factory(school_id=school_fixtures.single.id)
        result = user_service.admin_list_users(
            school_fixtures.multi.id, "approved", None, None, 1, 20
        )
        assert [item["id"] for item in result["items"]] == [a["id"]]
        banned = user_factory(status="banned")
        result = user_service.admin_list_users(None, None, "banned", None, 1, 20)
        assert [item["id"] for item in result["items"]] == [banned["id"]]
        result = user_service.admin_list_users(None, None, None, None, 1, 20)
        ids = {item["id"] for item in result["items"]}
        assert {a["id"], b["id"], banned["id"]} <= ids

    def test_order_count_dedupes_buyer_and_seller(
        self, admin, user_factory, school_fixtures, category_fixtures, product_factory
    ):
        """买卖两侧参与同一订单只计一次；全部状态都计入。"""
        seller = user_factory(school_id=school_fixtures.multi.id, auth_status="approved")
        buyer = user_factory(school_id=school_fixtures.multi.id, auth_status="approved")
        other = user_factory()
        product = product_factory(seller, category_fixtures.items[0].id)
        product2 = product_factory(seller, category_fixtures.items[0].id)
        for status in ("pending_payment", "paid", "completed", "cancelled", "closed"):
            db.session.add(
                Order(
                    order_no=f"DUP{status[:4].upper()}{status[-2:].upper()}1",
                    product_id=product.id,
                    seller_id=seller["id"],
                    buyer_id=buyer["id"],
                    school_id=school_fixtures.multi.id,
                    amount=Decimal("1.00"),
                    status=status,
                )
            )
        # 同一订单双方唯一；product2 上成交旧单（已完成）也计入
        db.session.commit()
        db.session.add(
            Order(
                order_no="DUPSELLER0001",
                product_id=product2.id,
                seller_id=seller["id"],
                buyer_id=other["id"],
                school_id=school_fixtures.multi.id,
                amount=Decimal("1.00"),
                status="completed",
            )
        )
        db.session.commit()
        result = user_service.admin_list_users(None, None, None, None, 1, 20)
        by_id = {item["id"]: item for item in result["items"]}
        assert by_id[buyer["id"]]["order_count"] == 5  # 仅 5 单（每单一次）
        assert by_id[seller["id"]]["order_count"] == 6  # 5 + 自家另 1 单
        assert by_id[other["id"]]["order_count"] == 1

    def test_product_count_excludes_deleted(
        self, admin, user_factory, school_fixtures, category_fixtures, product_factory
    ):
        seller = user_factory(school_id=school_fixtures.multi.id)
        product_factory(seller, category_fixtures.items[0].id)
        deleted = product_factory(seller, category_fixtures.items[0].id)
        deleted.status = "deleted"
        db.session.commit()
        result = user_service.admin_list_users(None, None, None, None, 1, 20)
        by_id = {item["id"]: item for item in result["items"]}
        assert by_id[seller["id"]]["product_count"] == 1

    @pytest.mark.parametrize("literal", ["%", "_", "\\", "a%b_c\\d"])
    def test_keyword_literal_matching_escapes_wildcards(
        self, admin, user_factory, literal
    ):
        """``%`` ``_`` ``\\`` 按普通字符字面匹配（不误匹配通配结果）。"""
        hit = user_factory(username="lituser1")
        decoy = user_factory(username="litxuser1")  # 若 % 未转义会误命中
        result = user_service.admin_list_users(None, None, None, literal, 1, 20)
        ids = [item["id"] for item in result["items"]]
        assert ids == []  # 无用户名含这些字面字符
        named = user_factory(username="weird_name")
        result = user_service.admin_list_users(None, None, None, "weird_name", 1, 20)
        assert [item["id"] for item in result["items"]] == [named["id"]]
        # 字面子串按原样命中
        result = user_service.admin_list_users(None, None, None, "lituser1", 1, 20)
        assert hit["id"] in [item["id"] for item in result["items"]]
        assert decoy["id"] not in [item["id"] for item in result["items"]]

    def test_orders_desc_and_pagination(self, admin, user_factory):
        for _ in range(3):
            user_factory()
        result = user_service.admin_list_users(None, None, None, None, 1, 2)
        assert (result["total"], result["pages"]) == (4, 2)  # 3 人 + admin
        first_page_ids = [item["id"] for item in result["items"]]
        assert len(first_page_ids) == 2


class TestAdminSetStatusChains:
    def test_chain_order_action_then_missing_then_self_then_role_then_repeat(
        self, admin, user_factory
    ):
        # 9001 action
        with pytest.raises(Exception) as exc:
            user_service.admin_set_status(
                SimpleAdmin(admin["id"]), admin["id"] + 9999, {"action": "nope"}
            )
        assert exc.value.error.code == 9001
        # 404 不存在
        with pytest.raises(Exception) as exc:
            user_service.admin_set_status(
                SimpleAdmin(admin["id"]), admin["id"] + 9999, {"action": "ban"}
            )
        assert exc.value.error.code == 9002
        # 9003 自己（先于 role!=student 判定——自封禁可达性）
        with pytest.raises(Exception) as exc:
            user_service.admin_set_status(
                SimpleAdmin(admin["id"]), admin["id"], {"action": "ban"}
            )
        assert exc.value.error.code == 9003
        # 404 目标非 student（管理员账号不可封）
        with pytest.raises(Exception) as exc:
            user_service.admin_set_status(
                SimpleAdmin(admin["id"]), admin["id"], {"action": "unban"}
            )
        assert exc.value.error.code == 9003  # 仍是自操作 9003（顺序）
        other_admin = user_factory(role="admin")
        with pytest.raises(Exception) as exc:
            user_service.admin_set_status(
                SimpleAdmin(admin["id"]), other_admin["id"], {"action": "ban"}
            )
        assert exc.value.error.code == 9002
        # 9003 重复封禁 / 解封
        target = user_factory()
        user_service.admin_set_status(
            SimpleAdmin(admin["id"]), target["id"], {"action": "ban"}
        )
        with pytest.raises(Exception) as exc:
            user_service.admin_set_status(
                SimpleAdmin(admin["id"]), target["id"], {"action": "ban"}
            )
        assert exc.value.error.code == 9003

    def test_unban_without_ban_is_conflict(self, admin, user_factory):
        target = user_factory()
        with pytest.raises(Exception) as exc:
            user_service.admin_set_status(
                SimpleAdmin(admin["id"]), target["id"], {"action": "unban"}
            )
        assert exc.value.error.code == 9003


class SimpleAdmin:
    """service 层管理员桩（仅 id 字段被消费）。"""

    def __init__(self, user_id: int) -> None:
        self.id = user_id


class TestBanTwoChains:
    """封禁两码两条链分离断言 + 顺序断言（链 A/B；WS 同码属第 10 步）。"""

    def test_chain_a_registered_jti_returns_1003(
        self, app, client, db_create_all, user_factory, fake_redis, admin
    ):
        """链 A：登录（jti 已登记）→ ban → 存量 token → 401/1003（黑名单先行）。"""
        target = user_factory()
        # 真实登录路径：register_jti 登记 jti
        res = client.post(
            "/api/auth/login",
            json={"account": target["username"], "password": target["password"]},
        )
        assert res.status_code == 200
        old_token = res.get_json()["data"]["access_token"]
        headers = {"Authorization": f"Bearer {old_token}"}
        # ban 前可用
        assert client.get("/api/users/me", headers=headers).status_code == 200
        user_service.admin_set_status(SimpleAdmin(admin["id"]), target["id"], {"action": "ban"})
        # ban 后：黑名单先行 1003
        res = client.get("/api/users/me", headers=headers)
        assert (res.status_code, res.get_json()["code"]) == (401, 1003)
        assert fake_redis.zsets.get(token_store.JTIS_KEY.format(user_id=target["id"])) is None

    def test_chain_b_unregistered_token_returns_2006_on_four_entries(
        self, app, client, db_create_all, user_factory, admin, make_token
    ):
        """链 B：未登记（登录前签发）→ 403/2006，verified/admin/img/login
        四装饰器入口各显式请求断言（任务卡验收口径）。

        此时 tv 必然落后（ban 同事务自增），返回 2006 而非 1003 即同时
        证明汇合点 status 先于 tv；admin 入口断言返回 2006 而非角色拒绝
        1005，同时钉住「汇合点（status/tv 比对）先于角色检查」的顺序
        语义——admin_required 同经 ``_load_current_user()`` 汇合点后才
        做 role 判定。
        """
        target = user_factory()
        stale = make_token(target["id"], token_version=0)
        user_service.admin_set_status(SimpleAdmin(admin["id"]), target["id"], {"action": "ban"})
        # verified 入口（真实路由）
        res = client.get("/api/products", headers=stale)
        assert (res.status_code, res.get_json()["code"]) == (403, 2006)
        # login 入口（真实路由）
        res = client.get("/api/users/me", headers=stale)
        assert (res.status_code, res.get_json()["code"]) == (403, 2006)
        # img 入口（真实路由；无有效 Authorization 头时也走 Bearer 装回路径）
        res = client.get("/api/images/999999", headers=stale)
        assert (res.status_code, res.get_json()["code"]) == (403, 2006)
        # admin 入口（真实路由）：封禁拦截先于角色检查——若角色检查先行
        # 则此处为 403/1005，断言 2006 即排除该颠倒
        res = client.get("/api/admin/users", headers=stale)
        assert (res.status_code, res.get_json()["code"]) == (403, 2006)

    def test_chain_b_redis_down_still_2006(
        self, app, client, db_create_all, user_factory, admin, make_token, fake_redis
    ):
        """Redis 故障注入：revoke_all 失败不阻断封禁，仍 2006（版本层兜底）。"""
        target = user_factory()
        stale = make_token(target["id"], token_version=0)
        fake_redis.fail = True
        result = user_service.admin_set_status(
            SimpleAdmin(admin["id"]), target["id"], {"action": "ban"}
        )
        assert result["status"] == "banned"
        assert result["degraded"] is True
        assert "令牌黑名单同步失败" in result["degraded_reason"]
        fake_redis.fail = False
        res = client.get("/api/products", headers=stale)
        assert (res.status_code, res.get_json()["code"]) == (403, 2006)

    def test_multi_device_two_tokens_both_blacklisted(
        self, app, client, db_create_all, user_factory, admin, make_token
    ):
        """多设备两 token：登录登记的 jti 全部被 revoke_all 拉黑。"""
        target = user_factory()
        t1 = client.post(
            "/api/auth/login",
            json={"account": target["username"], "password": target["password"]},
        ).get_json()["data"]["access_token"]
        t2 = client.post(
            "/api/auth/login",
            json={"account": target["username"], "password": target["password"]},
        ).get_json()["data"]["access_token"]
        user_service.admin_set_status(SimpleAdmin(admin["id"]), target["id"], {"action": "ban"})
        for token in (t1, t2):
            res = client.get("/api/users/me", headers={"Authorization": f"Bearer {token}"})
            assert (res.status_code, res.get_json()["code"]) == (401, 1003)

    def test_unban_does_not_reactivate_old_token_then_relogin(
        self, app, client, db_create_all, user_factory, admin, make_token
    ):
        """unban 后旧 token 仍 401/1003（tv 未回退）→ 重新登录正常。"""
        target = user_factory()
        stale = make_token(target["id"], token_version=0)
        user_service.admin_set_status(SimpleAdmin(admin["id"]), target["id"], {"action": "ban"})
        user_service.admin_set_status(SimpleAdmin(admin["id"]), target["id"], {"action": "unban"})
        res = client.get("/api/users/me", headers=stale)
        assert (res.status_code, res.get_json()["code"]) == (401, 1003)
        # 重新登录正常（tv=1 携带）
        res = client.post(
            "/api/auth/login",
            json={"account": target["username"], "password": target["password"]},
        )
        assert res.status_code == 200
        fresh = res.get_json()["data"]["access_token"]
        assert client.get(
            "/api/users/me", headers={"Authorization": f"Bearer {fresh}"}
        ).status_code == 200

    def test_stale_tv_with_active_status_returns_1003(
        self, app, client, db_create_all, user_factory, make_token, admin
    ):
        """status=active 且 tv 落后 → 401/1003（如解封后的旧令牌）。"""
        target = user_factory()
        stale = make_token(target["id"], token_version=0)
        with app.app_context():
            row = db.session.get(User, target["id"])
            row.token_version = 1  # 直接推进版本（active 状态）
            db.session.commit()
        res = client.get("/api/users/me", headers=stale)
        assert (res.status_code, res.get_json()["code"]) == (401, 1003)

    def test_ban_log_reason_contains_no_count(self, app, admin, user_factory, db_create_all):
        """事务内 ban 日志 reason 不含数量（R2/B6）。"""
        from src.model import AdminLog

        target = user_factory()
        with app.app_context():
            admin_row = db.session.get(User, admin["id"])
            target_row = db.session.get(User, target["id"])
            user_service.admin_set_status(
                admin_row, target_row.id, {"action": "ban"}
            )
            log = db.session.query(AdminLog).one()
            assert log.action == "ban"
            assert log.reason == "已触发令牌版本失效 + jti 拉黑"
            assert "1" not in log.reason  # 不写数量


class TestRevokeCertification:
    def test_chain_missing_or_non_student_404_including_self(
        self, admin, user_factory
    ):
        other_admin = user_factory(role="admin")
        for target_id in (admin["id"] + 9999, other_admin["id"], admin["id"]):
            with pytest.raises(Exception) as exc:
                user_service.admin_revoke_certification(SimpleAdmin(admin["id"]), target_id)
            assert exc.value.error.code == 9002

    def test_non_approved_student_409(self, admin, user_factory):
        target = user_factory(auth_status="pending")
        with pytest.raises(Exception) as exc:
            user_service.admin_revoke_certification(SimpleAdmin(admin["id"]), target["id"])
        assert exc.value.error.code == 9003

    def test_revoke_takes_down_on_sale_and_clears_school(
        self, app, admin, user_factory, school_fixtures, category_fixtures, product_factory
    ):
        target = user_factory(
            school_id=school_fixtures.multi.id,
            campus_id=school_fixtures.east.id,
            auth_status="approved",
        )
        with app.app_context():
            row = db.session.get(User, target["id"])
            row.last_approved_school_id = school_fixtures.multi.id  # 历史审核所得
            row.school_history_state = "known"
            db.session.commit()
        on_sale = product_factory(target, category_fixtures.items[0].id)
        off_sale = product_factory(
            target, category_fixtures.items[0].id, status="off_sale"
        )
        trading = product_factory(target, category_fixtures.items[0].id, status="trading")
        result = user_service.admin_revoke_certification(SimpleAdmin(admin["id"]), target["id"])
        row = db.session.get(User, target["id"])
        assert row.auth_status == "unverified"
        assert row.school_id is None and row.campus_id is None
        assert row.display_name == row.nickname  # 仅昵称
        assert row.last_approved_school_id == school_fixtures.multi.id  # 保留旧校
        assert row.school_history_state == "known"  # 撤销保留 known
        assert db.session.get(Product, on_sale.id).status == "off_sale"  # 批量下架
        assert db.session.get(Product, off_sale.id).status == "off_sale"
        assert db.session.get(Product, trading.id).status == "trading"  # 活跃单保护
        assert result["status"] == "active"
        from src.model import AdminLog

        log = db.session.query(AdminLog).one()
        assert (log.target_type, log.target_id, log.action) == (
            "user", target["id"], "revoke_cert",
        )
        assert log.operator_id == admin["id"]

    def test_concurrent_revoke_loser_9003(
        self, app, tmp_path, school_fixtures
    ):
        """双事务交错（revoke × revoke）：败者锁后复核非 approved → 9003。"""
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        engine = create_engine(f"sqlite:///{tmp_path / 'revoke_race.sqlite3'}")
        db.metadata.create_all(engine)
        session_a, session_b = sessionmaker(bind=engine)(), sessionmaker(bind=engine)()
        try:
            with app.app_context():
                from src.model import School

                session_a.add(
                    School(id=school_fixtures.multi.id, name="竞速大学", multi_campus=False)
                )
                seller = User(
                    username="revoke_race",
                    student_no="RVK00000001",
                    email="rvk@example.edu.cn",
                    nickname="rvk",
                    display_name="rvk",
                    password_hash="$2b$12$" + "x" * 53,
                    school_id=school_fixtures.multi.id,
                    auth_status="approved",
                )
                session_a.add(seller)
                session_a.flush()
                admin_row = User(
                    username="rvk_admin",
                    student_no="RVK00000002",
                    email="rvk-admin@example.edu.cn",
                    nickname="管理员",
                    display_name="管理员",
                    password_hash="$2b$12$" + "x" * 53,
                    role="admin",
                )
                session_a.add(admin_row)
                session_a.commit()

                def _run(session):
                    from src.services import admin_log_service

                    original = user_service.db
                    original_log = admin_log_service.db
                    try:
                        stub = SimpleNamespace(session=session, select=original.select)
                        user_service.db = stub
                        admin_log_service.db = stub
                        return user_service.admin_revoke_certification(
                            SimpleNamespace(id=admin_row.id), seller.id
                        )
                    finally:
                        user_service.db = original
                        admin_log_service.db = original_log

                stale_seller = session_b.get(User, seller.id)
                assert stale_seller.auth_status == "approved"
                _run(session_a)  # B 仍持有 A 提交前的旧对象
                assert stale_seller.auth_status == "approved"
                with pytest.raises(Exception) as exc:
                    _run(session_b)  # 败者当前读 non-approved → 9003
                assert exc.value.error.code == 9003
                assert stale_seller.auth_status == "unverified"
                from src.model import AdminLog

                assert session_b.query(AdminLog).filter_by(
                    target_id=seller.id, action="revoke_cert"
                ).count() == 1
        finally:
            session_a.close()
            session_b.close()
            engine.dispose()


class TestDisplayNameRecalcRegression:
    def test_suffix_only_for_multi_campus(
        self, user_factory, school_fixtures
    ):
        """后缀条件微改（R2/B5）：仅多校区学校追加 (校区)。"""
        multi_user = user_factory(
            school_id=school_fixtures.multi.id,
            campus_id=school_fixtures.east.id,
            auth_status="approved",
            nickname="小张",
        )
        assert multi_user["display_name"] == "小张-示例大学(东校区)"
        single_user = user_factory(
            school_id=school_fixtures.single.id,
            campus_id=school_fixtures.main_campus.id,  # 合并残留形态
            auth_status="approved",
            nickname="小李",
        )
        assert single_user["display_name"] == "小李-示例学院"  # 无后缀


@pytest.mark.parametrize("action", ["ban", "revoke"])
@pytest.mark.parametrize("fail_disconnect", [False, True])
def test_admin_result_reports_only_real_socket_cleanup_failure(
    client, admin, user_factory, school_fixtures, make_auth_header, monkeypatch,
    action, fail_disconnect,
):
    from src.common import socketio as ws_common

    target = user_factory(school_id=school_fixtures.multi.id, auth_status="approved")
    headers = make_auth_header(admin["id"])
    url = f"/api/admin/users/{target['id']}"
    if fail_disconnect:
        ws_common.gate.register("sid-cleanup-failure", target["id"])

    def fail(sid, *, namespace):
        assert namespace == "/"
        assert sid == "sid-cleanup-failure"
        stored = db.session.get(User, target["id"])
        if action == "ban":
            assert stored.status == "banned"
        else:
            assert stored.auth_status == "unverified"
        raise ConnectionError("socket disconnect failed")

    monkeypatch.setattr(ws_common.socketio.server, "disconnect", fail)
    if action == "ban":
        response = client.patch(f"{url}/status", headers=headers, json={"action": action})
    else:
        response = client.post(f"{url}/certification/revoke", headers=headers)
    assert response.status_code == 200
    data = response.get_json()["data"]
    if fail_disconnect:
        assert data["degraded"] is True
        assert "连接断开失败" in data["degraded_reason"]
        assert ws_common.is_quarantined("sid-cleanup-failure")
    else:
        assert "degraded" not in data and "degraded_reason" not in data

    if action == "ban":
        response = client.patch(f"{url}/status", headers=headers, json={"action": "unban"})
        assert response.status_code == 200
        assert "degraded" not in response.get_json()["data"]
