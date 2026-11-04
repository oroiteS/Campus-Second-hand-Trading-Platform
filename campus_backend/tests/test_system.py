"""system 路由冒烟：health / openapi.json / docs 与全局错误 envelope 兜底。"""

import re

from src.services import system_service
from src.services.system_service import HealthProbes

CHECKED_AT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+08:00$")


def _up_probe(latency_ms: int = 2):
    return lambda: {"status": "up", "latency_ms": latency_ms, "error": None}


def _down_probe():
    return lambda: {"status": "down", "latency_ms": None, "error": "ConnectionRefusedError: 拒绝"}


def _cloud_up():
    return {"mode": "cloud", "model": "test-model", "dim": 1024, "status": "up"}


def _cloud_down():
    return {"mode": None, "model": "test-model", "dim": 1024, "status": "down"}


def _probes(**overrides) -> HealthProbes:
    fields = {
        "mysql": _up_probe(),
        "mongodb": _up_probe(),
        "redis": _up_probe(),
        "chroma": _up_probe(),
        "embedding": _cloud_up,
    }
    fields.update(overrides)
    return HealthProbes(**fields)


class TestHealthService:
    """service 层聚合逻辑（探针注入，不触真实依赖）。"""

    def test_all_up_aggregates_ok(self, app):
        with app.app_context():
            data = system_service.check_health(_probes())
        assert data["status"] == "ok"
        assert CHECKED_AT_RE.match(data["checked_at"])
        assert set(data["services"]) == {"mysql", "mongodb", "redis", "chroma"}
        assert data["embedding"] == _cloud_up()

    def test_one_service_down_aggregates_degraded(self, app):
        with app.app_context():
            data = system_service.check_health(_probes(mysql=_down_probe()))
        assert data["status"] == "degraded"
        assert data["services"]["mysql"]["status"] == "down"
        assert data["services"]["mysql"]["latency_ms"] is None
        assert data["services"]["redis"]["status"] == "up"

    def test_embedding_down_alone_degrades(self, app):
        with app.app_context():
            data = system_service.check_health(_probes(embedding=_cloud_down))
        assert data["status"] == "degraded"
        assert data["embedding"]["mode"] is None


class TestHealthEndpoint:
    def test_all_up_envelope_and_structure(self, client, monkeypatch):
        monkeypatch.setattr(system_service, "build_default_probes", lambda: _probes())
        res = client.get("/api/health")
        assert res.status_code == 200
        body = res.get_json()
        assert set(body) == {"code", "message", "data"}
        assert body["code"] == 0
        assert body["message"] == "ok"
        data = body["data"]
        assert set(data) == {"status", "checked_at", "services", "embedding"}
        assert data["status"] == "ok"
        assert CHECKED_AT_RE.match(data["checked_at"])
        for name in ("mysql", "mongodb", "redis", "chroma"):
            assert set(data["services"][name]) == {"status", "latency_ms", "error"}
            assert data["services"][name]["status"] == "up"
            assert isinstance(data["services"][name]["latency_ms"], int)
            assert data["services"][name]["error"] is None
        assert set(data["embedding"]) == {"mode", "model", "dim", "status"}
        assert data["embedding"]["mode"] == "cloud"

    def test_degraded_still_http_200(self, client, monkeypatch):
        probes = _probes(redis=_down_probe(), embedding=_cloud_down)
        monkeypatch.setattr(system_service, "build_default_probes", lambda: probes)
        res = client.get("/api/health")
        assert res.status_code == 200
        assert res.get_json()["code"] == 0
        data = res.get_json()["data"]
        assert data["status"] == "degraded"
        assert data["services"]["redis"] == {
            "status": "down",
            "latency_ms": None,
            "error": "ConnectionRefusedError: 拒绝",
        }
        assert data["embedding"]["mode"] is None
        assert data["embedding"]["status"] == "down"


class TestOpenApiEndpoints:
    def test_openapi_json_is_raw_spec(self, client):
        res = client.get("/api/openapi.json")
        assert res.status_code == 200
        doc = res.get_json()
        assert doc["openapi"] == "3.0.3"
        # 契约已冻结为 0.6.0（b5 管理域 + §3.9/§3.10；钉死断言随契约更新，
        # 见 docs/api/CHANGELOG.md 0.6.0 条目）
        assert doc["info"]["version"] == "0.6.0"
        assert set(doc["paths"]) == {
            "/health",
            "/openapi.json",
            "/docs",
            "/auth/register",
            "/auth/login",
            "/auth/logout",
            "/auth/password/reset",
            "/users/me",
            "/users/me/password",
            "/users/me/avatar",
            "/certification/applications",
            "/certification/applications/mine",
            "/schools",
            "/images/{id}",
            # b2 商品域（契约 0.3.0 新增）
            "/products",
            "/products/mine",
            "/products/search",
            "/products/{id}",
            "/products/{id}/status",
            "/products/{id}/favorite",
            "/favorites/mine",
            "/categories",
            "/uploads",
            "/recommendations/home",
            # b3 交易域（契约 0.4.0 新增：orders 8 + users 主页 2）
            "/orders",
            "/orders/{id}",
            "/orders/{id}/pay-intent",
            "/orders/{id}/pay-status",
            "/orders/{id}/complete",
            "/orders/{id}/cancel",
            "/orders/{id}/review",
            "/users/{id}",
            "/users/{id}/reviews",
            # b4 聊天域（契约 0.5.0 新增：conversations 4）
            "/conversations",
            "/conversations/{id}/messages",
            "/conversations/{id}/read",
            # b5 管理域（契约 0.6.0：b5be 15 op/13 path + b5be2 3 op/3 path）
            "/admin/certifications",
            "/admin/certifications/{id}/review",
            "/admin/users",
            "/admin/users/{id}/status",
            "/admin/users/{id}/certification/revoke",
            "/admin/products",
            "/admin/products/{id}/takedown",
            "/admin/products/{id}",
            "/admin/schools",
            "/admin/schools/{id}",
            "/admin/categories",
            "/admin/categories/{id}",
            "/admin/logs",
            "/admin/schools/import",
            "/admin/stats/overview",
            "/admin/stats/trend",
            # §3.10 订单封面（b5be 第 12 步实现；契约路径先冻结在位）
            "/images/order-covers/{order_id}",
        }
        assert res.content_type.startswith("application/json")

    def test_url_map_matches_contract(self, app):
        """url_map 与契约 0.6.0 路径逐条对齐：契约每条路径有实现规则，
        实现也无多出的业务路由（swagger 静态资源规则除外）。

        归一口径：werkzeug ``<converter:name>`` 与契约 ``{name}`` 都映射为
        匿名占位符 ``{}``（实现侧变量名 product_id/order_id 与契约 id 不逐字）。

        **本轮挂账（显式，不虚勾）**：``/images/order-covers/{order_id}``
        与 b5be2 三 path（import/stats）属第 12 步 / 接力卡范围——契约
        路径已冻结在位、实现规则随对应步骤补齐后并入本断言集合。
        """
        import re

        import yaml

        from src.config import Config

        _PENDING = {
            "/images/order-covers/{}",
            "/admin/schools/import",
            "/admin/stats/overview",
            "/admin/stats/trend",
        }

        with open(Config.OPENAPI_YAML_PATH, encoding="utf-8") as f:
            contract_paths = {
                re.sub(r"\{[^}]+\}", "{}", path)
                for path in yaml.safe_load(f)["paths"]
                if path not in ("",)
            } - _PENDING

        _CONVERTER = re.compile(r"<(?:int|string|path):[^>]+>")

        def normalize(rule: str) -> str:
            rule = rule.removeprefix("/api")
            rule = _CONVERTER.sub("{}", rule)
            return rule.rstrip("/") or "/"

        actual: set[str] = set()
        for rule in app.url_map.iter_rules():
            if not rule.rule.startswith("/api"):
                continue
            normalized = normalize(rule.rule)
            # swagger-ui 静态资源规则（/docs/{}）不属契约路径；/docs 页面本身保留
            if rule.endpoint.startswith("swagger_ui") and normalized != "/docs":
                continue
            actual.add(normalized)

        assert actual == contract_paths

    def test_users_me_not_swallowed_by_int_converter(self, client, db_create_all):
        """/users/me 不被 /users/<int:id> 吞（契约路由登记注意）。"""
        res = client.get("/api/users/me")
        # 未登录 → 401 envelope（而非被 <int:id> 命中后 404）
        assert (res.status_code, res.get_json()["code"]) == (401, 1001)

    def test_docs_page_serves_html(self, client):
        res = client.get("/api/docs")
        assert res.status_code == 200
        assert res.content_type.startswith("text/html")


class TestErrorEnvelope:
    def test_unknown_path_404_envelope(self, client):
        res = client.get("/api/no-such-path")
        assert res.status_code == 404
        body = res.get_json()
        assert set(body) == {"code", "message", "data"}
        assert body["code"] == 9002
        assert body["data"] is None

    def test_method_not_allowed_envelope(self, client):
        res = client.delete("/api/health")
        assert res.status_code == 405
        body = res.get_json()
        assert set(body) == {"code", "message", "data"}
        # 契约 0.3.0：405 业务码由 9002 改为 9007（b2api 冻结；钉死断言随契约更新）
        assert body["code"] == 9007

    def test_unhandled_exception_500_envelope(self, app, client):
        @app.get("/api/__boom")
        def _boom():
            raise RuntimeError("boom")

        res = client.get("/api/__boom")
        assert res.status_code == 500
        body = res.get_json()
        assert set(body) == {"code", "message", "data"}
        assert body["code"] == 9005
        assert body["data"] is None
        assert "boom" not in body["message"]  # 内部错误细节不外泄
