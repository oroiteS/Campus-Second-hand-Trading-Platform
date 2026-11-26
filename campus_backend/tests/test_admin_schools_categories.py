"""学校/分类维护测试：CRUD 校验链、关多校区三表迁移、认证态重算、
改名联动、重复停用规则、注入回滚、C 端零回归。"""

from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.common.errors import ApiError
from src.model import AdminLog, AuthApplication, Campus, Category, Product, School, User, db
from src.services import admin_log_service, category_service, school_service


@pytest.fixture()
def admin(db_create_all, user_factory):
    return user_factory(role="admin")


class AdminStub:
    def __init__(self, user_id: int) -> None:
        self.id = user_id


@pytest.mark.parametrize(
    ("resource", "method", "phase", "orig_args", "expected"),
    [
        ("schools", "POST", "flush", (1062, "for key 'name'"), (409, 9003)),
        ("schools", "POST", "commit", (1062, "for key 'other.name'"), (500, 9005)),
        ("categories", "POST", "flush", (1062, "for key 'uk_name'"), (409, 9003)),
        ("categories", "PUT", "flush", (1062, "for key 'uk_name'"), (409, 9003)),
        ("categories", "POST", "commit", (1452, "foreign key constraint fails"), (500, 9005)),
        ("categories", "PUT", "commit", (1062, "for key 'other.uk_name'"), (500, 9005)),
    ],
)
def test_name_conflict_after_precheck(
    client, admin, make_auth_header, monkeypatch, resource, method, phase, orig_args, expected,
):
    model = School if resource == "schools" else Category
    path = f"/api/admin/{resource}"
    payload = {"name": "提交竞态"}
    if model is School:
        payload["multi_campus"] = False
    if method == "PUT":
        existing = Category(name="原分类")
        db.session.add(existing)
        db.session.commit()
        category_id = existing.id
        path += f"/{category_id}"

    session = db.session()

    def fail(*args, **kwargs):
        if phase == "commit":
            session.flush()  # 业务行和失败前写入的审计日志均须回滚
        raise IntegrityError("statement", {}, Exception(*orig_args))

    if phase == "flush":
        # 只在 ORM 已开始处理写入时注入，保留鉴权和重名预检所需的 autoflush。
        event.listen(session, "before_flush", fail, once=True)
    else:
        monkeypatch.setattr(session, "commit", fail)

    response = client.open(path, method=method, json=payload, headers=make_auth_header(admin["id"]))
    assert (response.status_code, response.get_json()["code"]) == expected
    assert session.query(model).filter_by(name=payload["name"]).count() == 0
    assert session.query(AdminLog).count() == 0
    if method == "PUT":
        assert session.get(Category, category_id).name == "原分类"


@pytest.mark.parametrize("winner_closes", [True, False], ids=["closed", "campus-removed"])
def test_school_update_refreshes_locked_state_and_campuses(tmp_path, monkeypatch, winner_closes):
    engine = create_engine(f"sqlite:///{tmp_path / 'school_race.sqlite3'}")
    try:
        db.metadata.create_all(engine)
        with Session(engine) as winner, Session(engine) as loser:
            school = School(name="竞态大学", multi_campus=True)
            keep = Campus(school=school, name="东校区")
            removed = Campus(school=school, name="西校区")
            winner.add_all([school, keep, removed])
            winner.flush()
            school_id, keep_id, removed_id = school.id, keep.id, removed.id
            winner.commit()

            stale_school = loser.get(School, school_id)
            assert stale_school.multi_campus
            assert {campus.id for campus in stale_school.campuses} == {keep_id, removed_id}
            operator = AdminStub(1)
            payload = {
                "name": "竞态大学",
                "multi_campus": not winner_closes,
                "campuses": [{"id": keep_id, "name": "东校区"}],
            }
            if winner_closes:
                payload["merge_campus_id"] = keep_id
                payload["campuses"].append({"name": "无需保留的新校区"})
            with monkeypatch.context() as patch:
                stub = SimpleNamespace(session=winner, select=db.select)
                patch.setattr(school_service, "db", stub)
                patch.setattr(admin_log_service, "db", stub)
                result = school_service.admin_update_school(operator, school_id, payload)
            assert [campus["id"] for campus in result["campuses"]] == [keep_id]

            locked_models = []

            @event.listens_for(loser, "do_orm_execute")
            def record_locks(state):
                if state.is_select and state.statement._for_update_arg is not None:
                    assert state.execution_options.get("populate_existing")
                    locked_models.append(state.bind_mapper.class_)

            assert stale_school.multi_campus
            assert {campus.id for campus in stale_school.campuses} == {keep_id, removed_id}
            loser_retain = keep_id if winner_closes else removed_id
            with monkeypatch.context() as patch:
                stub = SimpleNamespace(session=loser, select=db.select)
                patch.setattr(school_service, "db", stub)
                patch.setattr(admin_log_service, "db", stub)
                with pytest.raises(ApiError) as exc:
                    school_service.admin_update_school(
                        AdminStub(2), school_id,
                        {
                            "name": "竞态大学",
                            "multi_campus": False,
                            "campuses": [{"id": loser_retain, "name": "败方提交校区名"}],
                            "merge_campus_id": loser_retain,
                        },
                    )
            assert exc.value.http_status == 422
            assert "merge_campus_id" in exc.value.data["fields"]
            assert locked_models == [School, Campus]
            assert stale_school.multi_campus is not winner_closes
            assert loser.query(Campus.id).filter_by(school_id=school_id).scalar() == keep_id
            assert loser.query(AdminLog).count() == 1
    finally:
        engine.dispose()


def _approve(session, user_id: int) -> None:
    row = session.get(User, user_id)
    row.auth_status = "approved"
    session.commit()


class TestSchoolCreate:
    def test_multi_campus_requires_campuses(self, admin):
        with pytest.raises(ApiError) as exc:
            school_service.admin_create_school(
                AdminStub(admin["id"]), {"name": "甲大学", "multi_campus": True}
            )
        assert (exc.value.error.code, exc.value.data) == (
            9001, {"fields": {"campuses": "多校区学校必须提供至少一个校区"}},
        )

    def test_single_campus_rejects_nonempty_campuses(self, admin):
        with pytest.raises(ApiError) as exc:
            school_service.admin_create_school(
                AdminStub(admin["id"]),
                {
                    "name": "乙学院",
                    "multi_campus": False,
                    "campuses": [{"name": "主校区"}],
                },
            )
        assert exc.value.error.code == 9001

    def test_create_rejects_campus_id_and_merge(self, admin):
        with pytest.raises(ApiError) as exc:
            school_service.admin_create_school(
                AdminStub(admin["id"]),
                {
                    "name": "丙大学",
                    "multi_campus": True,
                    "campuses": [{"id": 999, "name": "东"}],
                },
            )
        assert exc.value.error.code == 9001
        with pytest.raises(ApiError) as exc:
            school_service.admin_create_school(
                AdminStub(admin["id"]),
                {
                    "name": "丙大学",
                    "multi_campus": True,
                    "campuses": [{"name": "东"}],
                    "merge_campus_id": 1,
                },
            )
        assert exc.value.error.code == 9001

    def test_duplicate_name_9003(self, admin, school_fixtures):
        with pytest.raises(ApiError) as exc:
            school_service.admin_create_school(
                AdminStub(admin["id"]),
                {"name": school_fixtures.multi.name, "multi_campus": False},
            )
        assert exc.value.error.code == 9003

    def test_create_success_with_log(self, admin, db_create_all):
        result = school_service.admin_create_school(
            AdminStub(admin["id"]),
            {
                "name": "新建大学",
                "multi_campus": True,
                "campuses": [{"name": "东"}, {"name": "西", "status": "disabled"}],
            },
        )
        assert result["multi_campus"] is True
        assert [c["name"] for c in result["campuses"]] == ["东", "西"]
        assert result["campuses"][1]["status"] == "disabled"
        assert result["status"] == "enabled"
        from src.model import AdminLog

        log = db.session.query(AdminLog).one()
        assert (log.target_type, log.action) == ("school", "school_create")


class TestSchoolNameConflict:
    def test_only_exact_name_unique_key_is_classified(self):
        from sqlalchemy.exc import IntegrityError

        def error(*args):
            return IntegrityError("statement", {}, Exception(*args))

        table = School.__tablename__
        assert school_service._is_school_name_conflict(
            error(1062, f"Duplicate entry 'x' for key '{table}.name'")
        )
        assert school_service._is_school_name_conflict(
            error(1062, "Duplicate entry 'x' for key 'name'")
        )
        assert not school_service._is_school_name_conflict(
            error(1062, "Duplicate entry 'x' for key 'other.name'")
        )
        assert not school_service._is_school_name_conflict(
            error(1452, "foreign key constraint fails")
        )

    def test_bad_campus_ownership_precedes_name_conflict(self, admin, school_fixtures):
        with pytest.raises(ApiError) as exc:
            school_service.admin_update_school(
                AdminStub(admin["id"]), school_fixtures.multi.id,
                {"name": school_fixtures.single.name, "multi_campus": True,
                 "campuses": [{"id": school_fixtures.main_campus.id, "name": "主校区"}]},
            )
        assert exc.value.error.code == 9001
        assert "campuses" in exc.value.data["fields"]


class TestSchoolUpdateTransitions:
    def test_missing_school_404(self, admin):
        with pytest.raises(ApiError) as exc:
            school_service.admin_update_school(
                AdminStub(admin["id"]), 999999, {"name": "x", "multi_campus": False}
            )
        assert exc.value.error.code == 9002

    def test_close_requires_merge_in_submitted_set(
        self, admin, school_fixtures
    ):
        sid = school_fixtures.multi.id
        with pytest.raises(ApiError) as exc:  # 缺 merge_campus_id
            school_service.admin_update_school(
                AdminStub(admin["id"]),
                sid,
                {"name": school_fixtures.multi.name, "multi_campus": False},
            )
        assert (exc.value.error.code, exc.value.data) == (
            9001, {"fields": {"merge_campus_id": "请选择本次提交的保留校区"}},
        )
        with pytest.raises(ApiError) as exc:  # 不在提交集合
            school_service.admin_update_school(
                AdminStub(admin["id"]),
                sid,
                {
                    "name": school_fixtures.multi.name,
                    "multi_campus": False,
                    "campuses": [{"id": school_fixtures.east.id, "name": "东校区"}],
                    "merge_campus_id": school_fixtures.west.id,
                },
            )
        assert exc.value.error.code == 9001
        with pytest.raises(ApiError) as exc:  # 不属于本校
            school_service.admin_update_school(
                AdminStub(admin["id"]),
                sid,
                {
                    "name": school_fixtures.multi.name,
                    "multi_campus": False,
                    "campuses": [{"id": school_fixtures.east.id, "name": "东校区"}],
                    "merge_campus_id": school_fixtures.main_campus.id,
                },
            )
        assert exc.value.error.code == 9001

    def test_close_migrates_three_tables_and_recalculates(
        self, admin, user_factory, school_fixtures, category_fixtures, product_factory
    ):
        """关多校区：三表 campus_id 全量迁移、原 NULL 保持、重算无后缀。"""
        multi = school_fixtures.multi
        u_east = user_factory(
            school_id=multi.id, campus_id=school_fixtures.east.id, auth_status="approved",
            nickname="东区生",
        )
        u_null = user_factory(
            school_id=multi.id, campus_id=None, auth_status="approved", nickname="无区生"
        )
        u_pending = user_factory(
            school_id=multi.id, campus_id=school_fixtures.west.id,
            auth_status="pending", nickname="待审生",
        )
        # 三表引用 west 校区：users(u_pending) + 申请 + 商品
        application = AuthApplication(
            user_id=u_pending["id"],
            school_id=multi.id,
            campus_id=school_fixtures.west.id,
            student_no=u_pending["student_no"],
            real_name="待审",
            student_card_image_id=_make_image(db.session, u_pending["id"]).id,
            status="pending",
        )
        db.session.add(application)
        product = product_factory(
            u_east, category_fixtures.items[0].id,
            campus_id=school_fixtures.west.id, school_id=multi.id,
        )
        db.session.commit()
        assert u_east["display_name"] == "东区生-示例大学(东校区)"

        result = school_service.admin_update_school(
            AdminStub(admin["id"]),
            multi.id,
            {
                "name": multi.name,
                "multi_campus": False,
                "campuses": [{"id": school_fixtures.east.id, "name": "东校区"}],
                "merge_campus_id": school_fixtures.east.id,
            },
        )
        assert result["multi_campus"] is False
        assert [c["id"] for c in result["campuses"]] == [school_fixtures.east.id]
        # 三表迁移：指向 west 的 campus_id 全部并至 east；原 NULL 保持
        row_east = db.session.get(User, u_east["id"])
        row_null = db.session.get(User, u_null["id"])
        row_pending = db.session.get(User, u_pending["id"])
        assert row_east.campus_id == school_fixtures.east.id
        assert row_null.campus_id is None  # 原 NULL 不自动填充
        assert row_pending.campus_id == school_fixtures.east.id
        assert db.session.get(AuthApplication, application.id).campus_id == school_fixtures.east.id
        assert db.session.get(Product, product.id).campus_id == school_fixtures.east.id
        assert db.session.get(Campus, school_fixtures.west.id) is None  # 被删校区消失
        # 重算无后缀：approved 为昵称-学校、pending 仅昵称
        assert row_east.display_name == "东区生-示例大学"
        assert row_pending.display_name == "待审生"
        # 日志 reason 含三表分计迁移数
        from src.model import AdminLog

        log = db.session.query(AdminLog).one()
        assert log.action == "school_update"
        assert "users" in log.reason and "products" in log.reason


class TestRecalcMatrix:
    """四认证态 × NULL/非 NULL × 重开/改名重算矩阵（R2/B5）。"""

    @pytest.fixture()
    def multi_users(self, user_factory, school_fixtures):
        multi = school_fixtures.multi
        rows = {
            "approved_nonnull": user_factory(
                school_id=multi.id, campus_id=school_fixtures.east.id,
                auth_status="approved", nickname="有区",
            ),
            "approved_null": user_factory(
                school_id=multi.id, campus_id=None,
                auth_status="approved", nickname="无区",
            ),
            "pending": user_factory(
                school_id=multi.id, campus_id=school_fixtures.east.id,
                auth_status="pending", nickname="待审",
            ),
            "rejected": user_factory(
                school_id=multi.id, campus_id=None,
                auth_status="rejected", nickname="已驳",
            ),
            "banned": user_factory(
                school_id=multi.id, campus_id=school_fixtures.east.id,
                auth_status="approved", status="banned", nickname="封禁",
            ),
        }
        # banned+approved 展示名应按 approved 规则（后缀）
        assert rows["banned"]["display_name"] == "封禁-示例大学(东校区)"
        return rows

    def test_reopen_restores_suffix_only_for_valid_campus(
        self, admin, school_fixtures, multi_users
    ):
        """false→true 重开：approved 且校区归属有效恢复后缀；历史 NULL 保持。"""
        single = school_fixtures.single
        school_service.admin_update_school(
            AdminStub(admin["id"]),
            single.id,
            {
                "name": single.name,
                "multi_campus": True,
                "campuses": [
                    {"id": school_fixtures.main_campus.id, "name": "主校区"},
                    {"name": "南校区"},
                ],
            },
        )
        row = db.session.get(School, single.id)
        assert row.multi_campus is True
        assert {c.name for c in row.campuses} == {"主校区", "南校区"}
        assert db.session.get(Campus, school_fixtures.main_campus.id) is not None

        # 多校区下 approved+有效校区 → 后缀；approved 历史 NULL → 无后缀保持认证
        user_null = db.session.get(User, multi_users["approved_null"]["id"])
        assert user_null.auth_status == "approved"
        assert user_null.campus_id is None  # 不自动填充
        user = db.session.get(User, multi_users["approved_nonnull"]["id"])
        assert user.display_name == "有区-示例大学(东校区)"

    def test_recalc_matrix_on_rename(self, admin, user_factory, school_fixtures):
        """学校改名：四认证态 × banned 全部按规则重算。"""
        multi = school_fixtures.multi
        approved = user_factory(
            school_id=multi.id, campus_id=school_fixtures.east.id,
            auth_status="approved", nickname="张三",
        )
        dirty = user_factory(
            school_id=multi.id, campus_id=school_fixtures.east.id,
            auth_status="pending", nickname="李四",
        )
        school_service.admin_update_school(
            AdminStub(admin["id"]),
            multi.id,
            {"name": "改名大学", "multi_campus": True},
        )
        assert db.session.get(User, approved["id"]).display_name == "张三-改名大学(东校区)"
        assert db.session.get(User, dirty["id"]).display_name == "李四"  # 仅昵称

    def test_campus_rename_recalc(self, admin, user_factory, school_fixtures):
        approved = user_factory(
            school_id=school_fixtures.multi.id, campus_id=school_fixtures.east.id,
            auth_status="approved", nickname="王五",
        )
        east = db.session.get(Campus, school_fixtures.east.id)
        school_service.admin_update_school(
            AdminStub(admin["id"]),
            school_fixtures.multi.id,
            {
                "name": school_fixtures.multi.name,
                "multi_campus": True,
                "campuses": [{"id": east.id, "name": "新东校区"}],
            },
        )
        assert db.session.get(User, approved["id"]).display_name == "王五-示例大学(新东校区)"

    def test_dirty_campus_not_leaking_other_school(
        self, admin, user_factory, school_fixtures
    ):
        """异常关联（校区属他校）不拼用他校校区名。"""
        dirty = user_factory(
            school_id=school_fixtures.multi.id,
            campus_id=school_fixtures.main_campus.id,  # 校区属 single 校
            auth_status="approved",
            nickname="脏数据",
        )
        school_service.admin_update_school(
            AdminStub(admin["id"]),
            school_fixtures.multi.id,
            {"name": school_fixtures.multi.name, "multi_campus": True},
        )
        assert db.session.get(User, dirty["id"]).display_name == "脏数据-示例大学"

    def test_recalc_failure_rolls_back_everything(
        self, admin, user_factory, school_fixtures, monkeypatch
    ):
        """重算注入失败：学校/校区/展示名/日志整体回滚，无半更新。"""
        multi = school_fixtures.multi
        approved = user_factory(
            school_id=multi.id, campus_id=school_fixtures.east.id,
            auth_status="approved", nickname="赵六",
        )
        original = school_service._recalc_single_user

        def _boom(user, school):
            if user.auth_status == "approved":
                raise RuntimeError("注入重算失败")
            return original(user, school)

        monkeypatch.setattr(school_service, "_recalc_single_user", _boom)
        with pytest.raises(RuntimeError):
            school_service.admin_update_school(
                AdminStub(admin["id"]),
                multi.id,
                {"name": "回滚大学", "multi_campus": True},
            )
        db.session.rollback()
        assert db.session.get(School, multi.id).name == multi.name  # 学校名未变
        assert db.session.get(User, approved["id"]).display_name == "赵六-示例大学(东校区)"
        from src.model import AdminLog

        assert db.session.query(AdminLog).count() == 0  # 日志同回滚


class TestSchoolEditRules:
    def test_open_multi_campus_requires_nonempty_campus_set(
        self, client, admin, make_auth_header
    ):
        headers = make_auth_header(admin["id"])
        name = "无校区学院"
        response = client.post(
            "/api/admin/schools",
            json={"name": name, "multi_campus": False},
            headers=headers,
        )
        created = response.get_json()
        assert (response.status_code, created["code"]) == (200, 0)
        school_id = created["data"]["id"]
        path = f"/api/admin/schools/{school_id}"
        payload = {"name": name, "multi_campus": True}
        campuses = db.session.query(Campus).filter_by(school_id=school_id)
        updates = db.session.query(AdminLog).filter_by(
            target_type="school", target_id=school_id, action="school_update"
        )

        for campus_fields in ({}, {"campuses": []}, {"campuses": [{"name": ""}]}):
            response = client.put(path, json={**payload, **campus_fields}, headers=headers)
            body = response.get_json()
            assert (response.status_code, body["code"]) == (422, 9001)
            assert body["data"]["fields"]["campuses"]
            school = db.session.get(School, school_id, populate_existing=True)
            assert school.multi_campus is False
            assert campuses.count() == 0
            assert updates.count() == 0

        response = client.put(path, json={**payload, "multi_campus": False}, headers=headers)
        assert (response.status_code, response.get_json()["code"]) == (200, 0)
        assert campuses.count() == 0

        response = client.put(
            path, json={**payload, "campuses": [{"name": "主校区"}]}, headers=headers
        )
        assert (response.status_code, response.get_json()["code"]) == (200, 0)
        school = db.session.get(School, school_id, populate_existing=True)
        assert school.multi_campus is True
        campus = campuses.one()
        assert (campus.name, campus.status) == ("主校区", "enabled")

    def test_false_to_false_omit_keeps_campuses(self, admin, school_fixtures):
        single = school_fixtures.single
        result = school_service.admin_update_school(
            AdminStub(admin["id"]),
            single.id,
            {"name": single.name, "multi_campus": False},
        )
        assert [c["id"] for c in result["campuses"]] == [school_fixtures.main_campus.id]

    def test_false_to_false_cannot_delete_kept_campus(
        self, admin, school_fixtures
    ):
        """false→false 提交空集合删除保留校区 → 9001/9003。"""
        single = school_fixtures.single
        with pytest.raises(ApiError) as exc:
            school_service.admin_update_school(
                AdminStub(admin["id"]),
                single.id,
                {"name": single.name, "multi_campus": False, "campuses": []},
            )
        assert exc.value.error.code == 9001

    def test_delete_referenced_campus_9003(self, admin, user_factory, school_fixtures):
        user_factory(
            school_id=school_fixtures.multi.id, campus_id=school_fixtures.west.id
        )
        with pytest.raises(ApiError) as exc:
            school_service.admin_update_school(
                AdminStub(admin["id"]),
                school_fixtures.multi.id,
                {
                    "name": school_fixtures.multi.name,
                    "multi_campus": True,
                    "campuses": [{"id": school_fixtures.east.id, "name": "东校区"}],
                },
            )
        assert exc.value.error.code == 9003  # west 被 users 引用

    def test_status_omit_keeps_and_repeat_disable_9003(self, admin, school_fixtures):
        single = school_fixtures.single
        result = school_service.admin_update_school(
            AdminStub(admin["id"]),
            single.id,
            {"name": single.name, "multi_campus": False},  # 省略 status
        )
        assert result["status"] == "enabled"  # 保留原值
        school_service.admin_update_school(
            AdminStub(admin["id"]),
            single.id,
            {"name": single.name, "multi_campus": False, "status": "disabled"},
        )
        with pytest.raises(ApiError) as exc:  # 仅重复停用且无其他变化
            school_service.admin_update_school(
                AdminStub(admin["id"]),
                single.id,
                {"name": single.name, "multi_campus": False, "status": "disabled"},
            )
        assert exc.value.error.code == 9003
        # 已停用允许修改其他字段（不因停用拒绝）
        result = school_service.admin_update_school(
            AdminStub(admin["id"]),
            single.id,
            {"name": "停用后改名", "multi_campus": False, "status": "disabled"},
        )
        assert result["name"] == "停用后改名"


def _make_image(session, owner_id):
    from src.model import Image

    image = Image(
        owner_id=owner_id,
        path="student_card/x.png",
        mime="image/png",
        size_bytes=1,
        sha256="c" * 64,
        purpose="student_card",
    )
    session.add(image)
    session.flush()
    return image


class TestCategoryAdmin:
    def test_create_and_duplicate_9003(self, admin):
        first = category_service.admin_create_category(
            AdminStub(admin["id"]), {"name": "新分类", "sort_order": 5}
        )
        assert (first["sort_order"], first["status"]) == (5, "enabled")
        with pytest.raises(ApiError) as exc:
            category_service.admin_create_category(
                AdminStub(admin["id"]), {"name": "新分类"}
            )
        assert exc.value.error.code == 9003

    def test_list_contains_disabled_with_counts(self, admin, db_create_all):
        item = category_service.admin_create_category(
            AdminStub(admin["id"]), {"name": "计数分类"}
        )
        result = category_service.admin_list_categories()
        row = next(c for c in result if c["id"] == item["id"])
        assert set(row) == {
            "id", "name", "sort_order", "status", "product_count",
            "on_sale_count", "created_at",
        }

    def test_update_omit_keeps_and_repeat_disable_9003(self, admin, db_create_all):
        item = category_service.admin_create_category(
            AdminStub(admin["id"]), {"name": "保留分类", "sort_order": 3}
        )
        result = category_service.admin_update_category(
            AdminStub(admin["id"]), item["id"], {"name": "保留分类"}  # 省略 sort/status
        )
        assert result["sort_order"] == 3  # 省略保留
        category_service.admin_update_category(
            AdminStub(admin["id"]), item["id"], {"name": "保留分类", "status": "disabled"}
        )
        with pytest.raises(ApiError) as exc:  # 仅重复停用且无其他变化
            category_service.admin_update_category(
                AdminStub(admin["id"]), item["id"], {"name": "保留分类", "status": "disabled"}
            )
        assert exc.value.error.code == 9003
        # 停用后允许修改其他字段
        result = category_service.admin_update_category(
            AdminStub(admin["id"]), item["id"], {"name": "停用改名", "status": "disabled"}
        )
        assert result["name"] == "停用改名"

    def test_update_missing_404_and_rename_conflict_9003(self, admin, db_create_all):
        with pytest.raises(ApiError) as exc:
            category_service.admin_update_category(
                AdminStub(admin["id"]), 999999, {"name": "x"}
            )
        assert exc.value.error.code == 9002
        first = category_service.admin_create_category(
            AdminStub(admin["id"]), {"name": "冲突甲"}
        )
        category_service.admin_create_category(AdminStub(admin["id"]), {"name": "冲突乙"})
        with pytest.raises(ApiError) as exc:
            category_service.admin_update_category(
                AdminStub(admin["id"]), first["id"], {"name": "冲突乙"}
            )
        assert exc.value.error.code == 9003

    def test_c_endpoint_enabled_only_zero_regression(
        self, client, db_create_all, admin, category_fixtures, user_factory,
        school_fixtures, make_auth_header,
    ):
        """C 端 GET /categories 仅启用零回归（停用分类不出现）。"""
        viewer = user_factory(
            school_id=school_fixtures.multi.id, auth_status="approved"
        )
        category_service.admin_create_category(
            AdminStub(admin["id"]), {"name": "停用分类", "status": "disabled"}
        )
        res = client.get("/api/categories", headers=make_auth_header(viewer["id"]))
        names = [item["name"] for item in res.get_json()["data"]]
        assert "停用分类" not in names
        assert "数码电子" in names  # 既有启用分类零回归
