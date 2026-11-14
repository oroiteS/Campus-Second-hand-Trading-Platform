"""admin 蓝图路由测试：18 operation / 16 path 权限全覆盖（学生 1005 / 未
登录 401）+ HTTP 冒烟 + url_map 与冻结契约 0.6.0 全量对齐（b5be2 3/3 已
接线；既有 b5be 13 path / 15 operation 零回归由独立断言保留）。"""

import re

import pytest
import yaml

from src.config import Config

# 15 个 admin endpoint（路径, 方法）——逐一越权断言，漏一个 = 阻断
_ADMIN_ENDPOINTS = [
    ("/api/admin/certifications", "get"),
    ("/api/admin/certifications/1/review", "post"),
    ("/api/admin/users", "get"),
    ("/api/admin/users/1/status", "patch"),
    ("/api/admin/users/1/certification/revoke", "post"),
    ("/api/admin/products", "get"),
    ("/api/admin/products/1/takedown", "post"),
    ("/api/admin/products/1", "delete"),
    ("/api/admin/schools", "get"),
    ("/api/admin/schools", "post"),
    ("/api/admin/schools/1", "put"),
    ("/api/admin/categories", "get"),
    ("/api/admin/categories", "post"),
    ("/api/admin/categories/1", "put"),
    ("/api/admin/logs", "get"),
    ("/api/admin/stats/overview", "get"),
    ("/api/admin/stats/trend", "get"),
    ("/api/admin/schools/import", "post"),
]


class TestAdminPermissionMatrix:
    def test_student_is_rejected_1005_on_every_endpoint(
        self, client, db_create_all, approved_user, make_auth_header
    ):
        """学生访问任一 /admin/* → 403/1005（18 endpoint 逐一）。"""
        headers = make_auth_header(approved_user["id"])
        for path, method in _ADMIN_ENDPOINTS:
            res = getattr(client, method)(path, headers=headers, json={})
            assert res.status_code == 403, f"{method.upper()} {path}"
            assert res.get_json()["code"] == 1005, f"{method.upper()} {path}"

    def test_anonymous_gets_401_envelope(self, client, db_create_all):
        """未登录先 401/10xx（黑名单/失效语义由 JWT 层先行，抽样断言）。"""
        sampled = _ADMIN_ENDPOINTS[::3]
        for path, method in sampled:
            res = getattr(client, method)(path, json={})
            assert res.status_code == 401, f"{method.upper()} {path}"
            assert res.get_json()["code"] in (1001, 1002, 1003)


class TestAdminHttpSmoke:
    """HTTP 层核心链路冒烟（业务矩阵在各自 service 测试文件钉）。"""

    @pytest.fixture()
    def admin_client(self, client, db_create_all, user_factory, make_auth_header):
        admin = user_factory(role="admin")
        return client, make_auth_header(admin["id"])

    def test_certifications_queue_http(
        self, admin_client, user_factory, school_fixtures
    ):
        client, headers = admin_client
        res = client.get("/api/admin/certifications", headers=headers)
        assert res.status_code == 200
        assert res.get_json()["code"] == 0
        assert {"items", "page", "page_size", "total", "pages"} <= set(
            res.get_json()["data"]
        )
        # 非法筛选 → 9001
        res = client.get("/api/admin/certifications?status=bogus", headers=headers)
        assert (res.status_code, res.get_json()["code"]) == (422, 9001)

    def test_users_list_http_no_contact_fields(
        self, admin_client
    ):
        client, headers = admin_client
        res = client.get("/api/admin/users", headers=headers)
        assert res.status_code == 200
        for item in res.get_json()["data"]["items"]:
            assert "email" not in item and "phone" not in item

    def test_schools_and_categories_http(self, admin_client):
        client, headers = admin_client
        res = client.post(
            "/api/admin/schools",
            headers=headers,
            json={"name": "HTTP大学", "multi_campus": False},
        )
        assert res.status_code == 200
        school_id = res.get_json()["data"]["id"]
        res = client.get("/api/admin/schools", headers=headers)
        assert any(s["id"] == school_id for s in res.get_json()["data"])
        res = client.post(
            "/api/admin/categories", headers=headers, json={"name": "HTTP分类"}
        )
        assert res.status_code == 200
        res = client.get("/api/admin/categories", headers=headers)
        assert any(c["name"] == "HTTP分类" for c in res.get_json()["data"])

    def test_school_rename_duplicate_rolls_back(self, admin_client, school_fixtures):
        from src.model import AdminLog, Campus, School, db

        client, headers = admin_client
        school_id = school_fixtures.multi.id
        east_id = school_fixtures.east.id
        before_name = school_fixtures.multi.name
        response = client.put(
            f"/api/admin/schools/{school_id}", headers=headers,
            json={"name": school_fixtures.single.name, "multi_campus": True,
                  "campuses": [{"id": east_id, "name": "改名校区"}]},
        )
        assert (response.status_code, response.get_json()["code"]) == (409, 9003)
        db.session.expire_all()
        assert db.session.get(School, school_id).name == before_name
        assert db.session.get(Campus, east_id).name == "东校区"
        assert db.session.query(AdminLog).count() == 0

    def test_school_rename_unique_key_race(self, admin_client, school_fixtures, monkeypatch):
        from src.model import AdminLog, Campus, School, db
        from src.services import school_service

        client, headers = admin_client
        school_id = school_fixtures.multi.id
        east_id = school_fixtures.east.id
        original_name = school_fixtures.multi.name
        # 模拟预检后并发提交了同名：让数据库唯一键作为最终裁判。
        monkeypatch.setattr(school_service, "_school_name_taken", lambda *_: False)
        response = client.put(
            f"/api/admin/schools/{school_id}", headers=headers,
            json={"name": school_fixtures.single.name, "multi_campus": True,
                  "campuses": [{"id": east_id, "name": "改名校区"}]},
        )
        assert (response.status_code, response.get_json()["code"]) == (409, 9003)
        db.session.expire_all()
        assert db.session.get(School, school_id).name == original_name
        assert db.session.get(Campus, east_id).name == "东校区"
        assert db.session.query(AdminLog).count() == 0

    @pytest.mark.parametrize("key,expected", [("name", (409, 9003)), ("other", (500, 9005))])
    def test_school_rename_mysql_integrity_error_injected(
        self, admin_client, school_fixtures, key, expected
    ):
        from pymysql.err import IntegrityError as MySQLIntegrityError
        from sqlalchemy import event
        from sqlalchemy.exc import IntegrityError

        from src.model import AdminLog, School, db

        client, headers = admin_client
        school_id = school_fixtures.multi.id
        original_name = school_fixtures.multi.name
        injected = []

        def before_execute(_conn, _cursor, statement, _params, _context, _many):
            if (
                statement.lstrip().upper().startswith("UPDATE")
                and School.__tablename__ in statement
            ):
                injected.append(True)
                raise IntegrityError(
                    statement, {}, MySQLIntegrityError(1062, f"Duplicate entry 'x' for key '{key}'")
                )

        event.listen(db.engine, "before_cursor_execute", before_execute)
        try:
            response = client.put(
                f"/api/admin/schools/{school_id}", headers=headers,
                json={"name": "独立新名称", "multi_campus": True},
            )
        finally:
            event.remove(db.engine, "before_cursor_execute", before_execute)
        assert injected
        assert (response.status_code, response.get_json()["code"]) == expected
        db.session.expire_all()
        assert db.session.get(School, school_id).name == original_name
        assert db.session.query(AdminLog).count() == 0

    def test_logs_http(self, admin_client):
        client, headers = admin_client
        client.post(
            "/api/admin/categories", headers=headers, json={"name": "日志分类"}
        )
        res = client.get("/api/admin/logs?target_type=category", headers=headers)
        assert res.status_code == 200
        items = res.get_json()["data"]["items"]
        assert items and items[0]["action"] == "category_create"


class TestUrlMapMatchesContract:
    """url_map 与冻结契约 0.6.0 全量对齐：本卡 18 op / 16 path 在场
    （含 HEAD 为自动派生语义、非契约 operation，与契约口径说明一致）。

    b5be2 三 path（import/stats）已接线（例外#1 挂账清除）；既有 b5be
    13 path / 15 operation 零回归由 ``test_b5be_existing_paths_zero_regression``
    独立断言保留，不虚增也不遗漏。
    """

    _B5BE2_PATHS = {"/admin/schools/import", "/admin/stats/overview", "/admin/stats/trend"}

    def test_admin_paths_match_contract(self, app):
        actual: dict[str, set[str]] = {}
        for rule in app.url_map.iter_rules():
            if not rule.rule.startswith("/api/admin"):
                continue
            path = re.sub(r"<(?:int|string|path):[^>]+>", "{}", rule.rule).removeprefix("/api")
            methods = {
                m for m in rule.methods if m in ("GET", "POST", "PUT", "PATCH", "DELETE")
            }
            actual.setdefault(path, set()).update(methods)

        with open(Config.OPENAPI_YAML_PATH, encoding="utf-8") as f:
            contract = yaml.safe_load(f)
        contract_admin = {}
        for path, methods in contract["paths"].items():
            if not path.startswith("/admin/"):
                continue
            normalized = re.sub(r"\{[^}]+\}", "{}", path)
            contract_admin[normalized] = {
                m.upper()
                for m in methods
                if m.upper() in ("GET", "POST", "PUT", "PATCH", "DELETE")
            }
        assert len(actual) == 16
        assert sum(len(m) for m in actual.values()) == 18
        assert actual == contract_admin

    def test_b5be_existing_paths_zero_regression(self, app):
        """既有 b5be 面：除 b5be2 三 path 外 13 path / 15 op 与契约全等。"""
        actual: dict[str, set[str]] = {}
        for rule in app.url_map.iter_rules():
            if not rule.rule.startswith("/api/admin"):
                continue
            path = re.sub(r"<(?:int|string|path):[^>]+>", "{}", rule.rule).removeprefix("/api")
            methods = {
                m for m in rule.methods if m in ("GET", "POST", "PUT", "PATCH", "DELETE")
            }
            actual.setdefault(path, set()).update(methods)
        existing = {p: ops for p, ops in actual.items() if p not in self._B5BE2_PATHS}
        with open(Config.OPENAPI_YAML_PATH, encoding="utf-8") as f:
            contract = yaml.safe_load(f)
        expected = {}
        for path, methods in contract["paths"].items():
            normalized = re.sub(r"\{[^}]+\}", "{}", path)
            if not normalized.startswith("/admin/") or normalized in self._B5BE2_PATHS:
                continue
            expected[normalized] = {
                m.upper()
                for m in methods
                if m.upper() in ("GET", "POST", "PUT", "PATCH", "DELETE")
            }
        assert len(existing) == 13
        assert sum(len(ops) for ops in existing.values()) == 15
        assert existing == expected

    def test_b5be2_routes_registered_with_contract_ops(self, app):
        """接线面（例外#1 挂账清除）：三 path 契约在场且实现侧规则精确在位。"""
        actual_paths = {
            re.sub(r"<(?:int|string|path):[^>]+>", "{}", r.rule).removeprefix("/api")
            for r in app.url_map.iter_rules()
            if r.rule.startswith("/api/")
        }
        for path in self._B5BE2_PATHS:
            assert path in self._contract_paths()  # 契约在场
            assert path in actual_paths  # 实现已挂（挂账清除）

    def test_order_cover_route_registered(self, app):
        """第 12 步实装面：/api/images/order-covers/<order_id> 规则在位，
        GET 显式注册、HEAD 自动派生（非契约 operation）。"""
        for rule in app.url_map.iter_rules():
            if rule.rule == "/api/images/order-covers/<int:order_id>":
                assert "GET" in rule.methods and "HEAD" in rule.methods
                break
        else:  # pragma: no cover - 断言守护
            raise AssertionError("order-covers route missing")

    @staticmethod
    def _contract_paths() -> set[str]:
        with open(Config.OPENAPI_YAML_PATH, encoding="utf-8") as f:
            import yaml

            return {
                re.sub(r"\{[^}]+\}", "{}", path)
                for path in yaml.safe_load(f)["paths"]
            }
