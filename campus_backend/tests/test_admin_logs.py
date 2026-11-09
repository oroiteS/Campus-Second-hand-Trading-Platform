"""管理操作日志测试：record/list 语义、枚举值域、事务内写入、快照标签、
注入日志写入失败 → 四域业务变更整体回滚。

靶点清单逐动作「在册」断言随第 5–9 步各功能用例落（test_admin_certification
/ test_admin_users / test_admin_products / test_admin_schools_categories），
本文件钉住 helper 本身的口径与日志事务面；``import`` 靶点归 b5be2 卡验收。
"""

from types import SimpleNamespace

import pytest

from src.model import AdminLog, AuthApplication, Image, User, db
from src.services import (
    admin_log_service,
    certification_service,
    product_service,
    user_service,
)


def _make_admin(session) -> User:
    admin = User(
        username="logadmin",
        student_no="LOG00000001",
        email="logadmin@example.edu.cn",
        nickname="管理员",
        display_name="管理员",
        password_hash="$2b$12$" + "x" * 53,
        role="admin",
        auth_status="unverified",
    )
    session.add(admin)
    session.commit()
    return admin


class TestRecordAdminLog:
    def test_record_writes_all_fields_within_caller_transaction(self, app, db_create_all):
        with app.app_context():
            admin = _make_admin(db.session)
            log = admin_log_service.record_admin_log(
                admin, "product", 51, "商品 旧键盘", "force_off", reason="违规商品"
            )
            assert log.id is None  # 未 commit（调用方事务内）
            db.session.commit()
            assert log.id is not None
            row = db.session.get(AdminLog, log.id)
            assert row.target_type == "product"
            assert row.target_id == 51
            assert row.target_label == "商品 旧键盘"
            assert row.action == "force_off"
            assert row.reason == "违规商品"
            assert row.operator_id == admin.id

    def test_accepts_enum_contract_values_without_extra_whitelist(self, app, db_create_all):
        """契约枚举逐值可写（含 dismiss 与 import，实现不得加白名单拒写）。"""
        with app.app_context():
            admin = _make_admin(db.session)
            for target_type in ("certification", "user", "product", "school", "category", "import"):
                admin_log_service.record_admin_log(
                    admin, target_type, 0, f"靶点 {target_type}", "dismiss"
                )
            db.session.commit()
            rows = db.session.query(AdminLog).all()
            assert {r.target_type for r in rows} == {
                "certification", "user", "product", "school", "category", "import",
            }

    def test_target_label_is_write_time_snapshot(self, app, db_create_all):
        """快照标签写入时定值（不随对象后续改名漂移由无 update 接口保证）。"""
        with app.app_context():
            admin = _make_admin(db.session)
            admin_log_service.record_admin_log(admin, "user", 21, "用户 smokeA", "ban")
            db.session.commit()
            row = db.session.query(AdminLog).one()
            assert row.target_label == "用户 smokeA"


class TestListLogs:
    def test_list_orders_created_desc_and_paginates(self, app, db_create_all):
        with app.app_context():
            admin = _make_admin(db.session)
            for i in range(5):
                admin_log_service.record_admin_log(
                    admin, "product", i, f"商品 {i}", "force_off"
                )
                db.session.commit()
            page_one = admin_log_service.list_logs(None, None, 1, 3)
            assert (page_one["total"], page_one["pages"]) == (5, 2)
            assert [item["target_id"] for item in page_one["items"]] == [4, 3, 2]
            page_two = admin_log_service.list_logs(None, None, 2, 3)
            assert [item["target_id"] for item in page_two["items"]] == [1, 0]

    def test_list_filters_by_target_type_and_operator(self, app, db_create_all):
        with app.app_context():
            admin = _make_admin(db.session)
            other = User(
                username="logadmin2",
                student_no="LOG00000002",
                email="logadmin2@example.edu.cn",
                nickname="管理员2",
                display_name="管理员2",
                password_hash="$2b$12$" + "x" * 53,
                role="admin",
            )
            db.session.add(other)
            db.session.commit()
            admin_log_service.record_admin_log(admin, "user", 1, "用户 甲", "ban")
            admin_log_service.record_admin_log(other, "product", 2, "商品 乙", "restore")
            admin_log_service.record_admin_log(admin, "product", 3, "商品 丙", "dismiss")
            db.session.commit()
            only_user = admin_log_service.list_logs("user", None, 1, 20)
            assert [item["action"] for item in only_user["items"]] == ["ban"]
            only_admin = admin_log_service.list_logs(None, admin.id, 1, 20)
            assert {item["action"] for item in only_admin["items"]} == {"ban", "dismiss"}
            both = admin_log_service.list_logs("product", other.id, 1, 20)
            assert [item["action"] for item in both["items"]] == ["restore"]
            # deliverable 6：import_schools 动作经 target_type=import 筛选可见。
            admin_log_service.record_admin_log(
                admin, "import", 0, "学校批量导入", "import_schools"
            )
            db.session.commit()
            assert [
                item["action"]
                for item in admin_log_service.list_logs("import", None, 1, 20)["items"]
            ] == ["import_schools"]

    def test_item_shape_matches_contract(self, app, db_create_all):
        with app.app_context():
            admin = _make_admin(db.session)
            admin_log_service.record_admin_log(
                admin, "school", 3, "学校 示例大学", "school_create"
            )
            db.session.commit()
            item = admin_log_service.list_logs(None, None, 1, 20)["items"][0]
            assert set(item) == {
                "id", "operator", "target_type", "target_id",
                "target_label", "action", "reason", "created_at",
            }
            assert item["operator"]["role"] == "admin"  # operator 为当前 UserSummary 引用


class TestLogWriteFailureRollsBackFourDomains:
    """注入 record_admin_log 抛异常 → approve/revoke/ban/takedown 四域
    业务变更整体回滚、无半状态、无日志落库（T1 P5；审查重点 2）。

    机制依据：record_admin_log 纯 add 不 commit（调用方事务内），日志
    写入失败在 commit 前抛出 → 该域业务变更随事务整体回滚；学校域同款
    注入回滚用例（test_recalc_failure_rolls_back_everything）已先行在位，
    本参数化用例补齐其余四域。
    """

    @pytest.mark.parametrize("domain", ["approve", "revoke", "ban", "takedown"])
    def test_log_failure_rolls_back_whole_transaction(
        self, domain, app, db_create_all, user_factory, school_fixtures,
        category_fixtures, product_factory, monkeypatch,
    ):
        admin = user_factory(role="admin")
        admin_stub = SimpleNamespace(id=admin["id"])
        seller = user_factory(
            school_id=school_fixtures.multi.id,
            campus_id=school_fixtures.east.id,
            auth_status="approved",
        )
        # ---- 各域造数并定调用/零落库断言 ----
        if domain == "approve":
            applicant = user_factory()
            image = Image(
                owner_id=applicant["id"],
                path="student_card/2026-10/rollback.png",
                mime="image/png",
                size_bytes=100,
                sha256="b" * 64,
                purpose="student_card",
            )
            db.session.add(image)
            db.session.flush()
            application = AuthApplication(
                user_id=applicant["id"],
                school_id=school_fixtures.multi.id,
                campus_id=school_fixtures.east.id,
                student_no=applicant["student_no"],
                real_name="回滚同学",
                student_card_image_id=image.id,
                status="pending",
            )
            db.session.add(application)
            applicant_row = db.session.get(User, applicant["id"])
            applicant_row.auth_status = "pending"
            db.session.commit()

            def _call():
                certification_service.review_application(
                    admin_stub, application.id, {"action": "approve"}
                )

            def _assert_no_partial_state():
                assert db.session.get(AuthApplication, application.id).status == "pending"
                assert db.session.get(User, applicant["id"]).auth_status == "pending"

        elif domain == "revoke":
            target = seller
            product = product_factory(target, category_fixtures.items[0].id)

            def _call():
                user_service.admin_revoke_certification(admin_stub, target["id"])

            def _assert_no_partial_state():
                row = db.session.get(User, target["id"])
                assert row.auth_status == "approved"
                assert row.school_id == school_fixtures.multi.id
                assert db.session.get(type(product), product.id).status == "on_sale"

        elif domain == "ban":
            target = user_factory()

            def _call():
                user_service.admin_set_status(
                    admin_stub, target["id"], {"action": "ban"}
                )

            def _assert_no_partial_state():
                row = db.session.get(User, target["id"])
                assert (row.status, row.token_version) == ("active", 0)

        else:  # takedown（force_off）
            product = product_factory(seller, category_fixtures.items[0].id)

            def _call():
                product_service.admin_takedown(
                    admin_stub, product.id, {"action": "force_off", "reason": "x"}
                )

            def _assert_no_partial_state():
                row = db.session.get(type(product), product.id)
                assert (row.status, row.forced_off) == ("on_sale", False)
                assert row.moderation_status == "normal"

        # ---- 注入日志写入失败 → 调用 → 整体回滚 ----
        def _boom(*args, **kwargs):
            raise RuntimeError("注入日志写入失败")

        monkeypatch.setattr(admin_log_service, "record_admin_log", _boom)
        with pytest.raises(RuntimeError):
            _call()
        db.session.rollback()
        _assert_no_partial_state()
        assert db.session.query(AdminLog).count() == 0  # 日志同回滚
