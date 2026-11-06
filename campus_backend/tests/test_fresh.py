"""v2.3 B：``GET /products/{id}`` fresh 参数矩阵与权威重取专项。

覆盖：
- 参数矩阵：缺省/单个小写 false → 原 Redis 缓存链路；单个小写 true →
  独立会话 RC 当前读权威重取（绕 Redis/旧 RR/identity map）；空/大小写/
  1/0/其他字面量/任何重复（含同值）→ 授权与可见性通过后
  ``422/9001 fields.fresh`` 固定文案「fresh 须为 true 或 false 且只能出
  现一次」；
- 授权优先：未登录/异校/不存在先于参数校验（不做存在性侧信道）；
- 含任意 fresh 的成功与错误统一 ``Cache-Control: private, no-store``；
  无 fresh 不打头；
- true 保留完整 ProductDetail（图集/view_count/is_favorited）、原子计数
  +1、commit 后按原签名 PRODUCT_VIEWED（订阅者消费 detach 对象兼容）；
  权限/参数失败不加计数不发事件；
- v2.3 A.7：所有状态先验本校再判角色（异校 trading 买方迁校后 404）。

真实 MySQL RC 隔离/行锁与锁外消费者屏障（barrier 证明）移交 int5。
"""

import pytest

from src.model import Product, db
from src.services import events
from tests.test_products import _verified

PRODUCTS_URL = "/api/products"
FRESH_FIELD_MSG = {"fresh": "fresh 须为 true 或 false 且只能出现一次"}


@pytest.fixture()
def detail_pair(user_factory, school_fixtures):
    seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
    buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
    return seller, buyer


class TestFreshParamMatrix:
    @pytest.mark.parametrize(
        ("query", "ok"),
        [
            ("", True),                      # 缺省 → 缓存路径
            ("?fresh=false", True),          # 单个小写 false → 缓存路径
            ("?fresh=true", True),           # 单个小写 true → 权威路径
        ],
    )
    def test_legal_forms(self, client, db_create_all, category_fixtures,
                         product_factory, make_auth_header, detail_pair, query, ok):
        seller, buyer = detail_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        res = client.get(
            f"{PRODUCTS_URL}/{product.id}{query}", headers=make_auth_header(buyer["id"])
        )
        assert res.status_code == 200 and res.get_json()["code"] == 0

    @pytest.mark.parametrize(
        "query",
        [
            "?fresh=",                  # 空值
            "?fresh=TRUE",              # 大小写
            "?fresh=True",
            "?fresh=1",
            "?fresh=0",
            "?fresh=yes",
            "?fresh=true&fresh=true",   # 重复（同值）
            "?fresh=true&fresh=false",  # 重复（异值）
        ],
    )
    def test_illegal_forms_after_visibility(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, detail_pair, query,
    ):
        seller, buyer = detail_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        res = client.get(
            f"{PRODUCTS_URL}/{product.id}{query}", headers=make_auth_header(buyer["id"])
        )
        body = res.get_json()
        assert (res.status_code, body["code"]) == (422, 9001), query
        assert body["data"]["fields"] == FRESH_FIELD_MSG, query

    def test_unauthorized_precedes_param_error(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, detail_pair, user_factory, school_fixtures,
    ):
        """未经授权/不存在 401/403/404 优先（不做存在性侧信道）。"""
        seller, buyer = detail_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        # 未登录（含非法 fresh）→ 401
        res = client.get(f"{PRODUCTS_URL}/{product.id}?fresh=true&fresh=x")
        assert (res.status_code, res.get_json()["code"]) == (401, 1001)
        # 异校学生（含非法 fresh）→ 404 而非 422
        other_school_user = user_factory(
            school_id=school_fixtures.single.id, campus_id=school_fixtures.main_campus.id,
            auth_status="approved",
        )
        res = client.get(
            f"{PRODUCTS_URL}/{product.id}?fresh=xx",
            headers=make_auth_header(other_school_user["id"]),
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)
        # 不存在商品（含非法 fresh）→ 404
        res = client.get(
            f"{PRODUCTS_URL}/424242?fresh=", headers=make_auth_header(buyer["id"])
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)


class TestFreshNoStoreHeader:
    def test_success_and_error_all_no_store(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, detail_pair,
    ):
        seller, buyer = detail_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        ok = client.get(
            f"{PRODUCTS_URL}/{product.id}?fresh=true",
            headers=make_auth_header(buyer["id"]),
        )
        assert ok.headers.get("Cache-Control") == "private, no-store"
        bad = client.get(
            f"{PRODUCTS_URL}/{product.id}?fresh=1",
            headers=make_auth_header(buyer["id"]),
        )
        assert bad.headers.get("Cache-Control") == "private, no-store"
        missing = client.get(
            f"{PRODUCTS_URL}/424242?fresh=true",
            headers=make_auth_header(buyer["id"]),
        )
        assert missing.headers.get("Cache-Control") == "private, no-store"
        plain = client.get(
            f"{PRODUCTS_URL}/{product.id}", headers=make_auth_header(buyer["id"])
        )
        assert plain.headers.get("Cache-Control") != "private, no-store"


class TestFreshAuthoritativeRead:
    def test_true_bypasses_stale_cache(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, detail_pair, fake_redis, app,
    ):
        """true 绕 Redis：预置旧缓存 → 改价后 true 返回权威新价、false 仍旧。"""
        seller, buyer = detail_pair
        product = product_factory(seller, category_fixtures.items[0].id, price="100.00")
        headers = make_auth_header(buyer["id"])
        # 预热缓存（旧价）
        old = client.get(f"{PRODUCTS_URL}/{product.id}", headers=headers).get_json()["data"]
        assert old["price"] == 100.0
        # 直改库（模拟 Redis 600s 窗口内的漂移）
        db.session.expire_all()
        db.session.get(Product, product.id).price = None
        row = db.session.get(Product, product.id)
        from decimal import Decimal

        row.price = Decimal("123.45")
        db.session.commit()
        # false：仍命中旧缓存
        cached = client.get(
            f"{PRODUCTS_URL}/{product.id}?fresh=false", headers=headers
        ).get_json()["data"]
        assert cached["price"] == 100.0
        # true：权威新价 + 完整 ProductDetail
        fresh = client.get(
            f"{PRODUCTS_URL}/{product.id}?fresh=true", headers=headers
        ).get_json()["data"]
        assert fresh["price"] == 123.45
        assert fresh["status"] == "on_sale"
        assert set(fresh) >= {
            "id", "title", "price", "condition", "status", "images",
            "view_count", "is_favorited", "seller", "category",
        }
        assert isinstance(fresh["images"], list) and fresh["images"]
        assert fresh["is_favorited"] is False

    def test_true_counts_once_and_emits_with_detached_product(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, detail_pair, fake_redis, wired_events, fake_mongo,
    ):
        """true：恰好 +1 浏览、commit 后按原签名 emit、订阅者消费 detach
        对象兼容（behavior 画像写入 fake Mongo 成功）。"""
        seller, buyer = detail_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        headers = make_auth_header(buyer["id"])
        before = client.get(
            f"{PRODUCTS_URL}/{product.id}?fresh=true", headers=headers
        ).get_json()["data"]["view_count"]
        after = client.get(
            f"{PRODUCTS_URL}/{product.id}?fresh=true", headers=headers
        ).get_json()["data"]["view_count"]
        assert after == before + 1  # 每次成功 fresh 请求各计一次
        # 事件可达真实订阅者（detached product 兼容）：浏览画像已写入
        behavior = fake_mongo["user_behaviors"].find_one(
            {"user_id": buyer["id"], "action": "view"}
        )
        assert behavior is not None  # record_view 消费 detach 对象未炸（含 category.name）

    def test_true_with_permission_failure_no_count_no_emit(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, detail_pair, monkeypatch,
    ):
        """权限失败：不加计数、不发事件。"""
        seller, buyer = detail_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        emitted: list[str] = []
        monkeypatch.setattr(events, "emit", lambda name, *a: emitted.append(name))
        # 卖家把商品下架 + 买方「迁出本校」→ 权威复核拒绝
        db.session.expire_all()
        row = db.session.get(Product, product.id)
        row.status = "trading"  # trading 仅卖家/活跃订单买方
        viewer = db.session.get(_user_model(), buyer["id"])
        viewer.school_id = None  # 模拟迁校后 school 清空（撤证语义）
        db.session.commit()
        res = client.get(
            f"{PRODUCTS_URL}/{product.id}?fresh=true", headers=make_auth_header(buyer["id"])
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)
        db.session.expire_all()
        assert db.session.get(Product, product.id).view_count == 0  # 零计数
        assert emitted == []  # 零事件

    def test_conditional_headers_ignored_no_304(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, detail_pair,
    ):
        seller, buyer = detail_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        res = client.get(
            f"{PRODUCTS_URL}/{product.id}?fresh=true",
            headers={
                **make_auth_header(buyer["id"]),
                "If-None-Match": '"abc"',
                "If-Modified-Since": "Wed, 21 Oct 2026 07:28:00 GMT",
            },
        )
        assert res.status_code == 200  # 忽略条件头、不返 304
        assert res.headers.get("ETag") is None


class TestSchoolCheckBeforeRole:
    def test_offcampus_trading_buyer_after_migration_404(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, detail_pair,
    ):
        """v2.3 A.7：trading 先验本校再判角色——买方迁校后旧校商品 404。"""
        seller, buyer = detail_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        # 下单（商品 trading、买方为活跃订单买方——旧行为下可见）
        res = client.post(
            "/api/orders",
            headers=make_auth_header(buyer["id"]),
            json={"product_id": product.id, "expected_price": float(product.price)},
        )
        assert res.status_code == 200
        # 买方迁出本校（school_id 置他校）
        db.session.expire_all()
        db.session.get(_user_model(), buyer["id"]).school_id = 424242
        db.session.commit()
        res = client.get(
            f"{PRODUCTS_URL}/{product.id}", headers=make_auth_header(buyer["id"])
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)


def _user_model():
    from src.model import User

    return User
