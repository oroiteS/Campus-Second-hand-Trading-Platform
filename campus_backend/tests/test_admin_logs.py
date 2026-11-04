"""管理操作日志测试：record/list 语义、枚举值域、事务内写入、快照标签。

靶点清单逐动作「在册」断言随第 5–9 步各功能用例落（test_admin_certification
/ test_admin_users / test_admin_products / test_admin_schools_categories），
本文件钉住 helper 本身的口径；``import`` 靶点归 b5be2 卡验收。
"""

from src.model import AdminLog, User, db
from src.services import admin_log_service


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
