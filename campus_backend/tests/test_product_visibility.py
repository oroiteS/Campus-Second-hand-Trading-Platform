"""商品可见性 b3 增量测试：trading 买方可见（遗留 #7 后端半）、sold 仍不可见、
keyword LIKE 转义字面用例（遗留 #3）。b2 既有矩阵回归在 test_products.py。"""

from decimal import Decimal

import pytest

from src.model import User, db
from src.services import order_service
from tests.test_products import PRODUCTS_URL, _verified


def _h(client, user_id: int) -> dict[str, str]:
    from src.common import security

    token, _ = security.issue_token(type("O", (), {"id": user_id, "token_version": 0})())
    return {"Authorization": f"Bearer {token}"}


class TestTradingBuyerVisibility:
    def _order_on_product(self, seller, buyer, product):
        """service 直建订单（商品 on_sale → trading）。"""
        return order_service.create(
            db.session.get(User, buyer["id"]),
            {"product_id": product.id},
            Decimal(product.price),
        )

    def test_trading_buyer_can_view_detail(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        """trading 商品对 active 订单买方可见（收藏条目点入详情场景）。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        self._order_on_product(seller, buyer, product)
        res = client.get(f"{PRODUCTS_URL}/{product.id}", headers=_h(client, buyer["id"]))
        assert res.status_code == 200
        assert res.get_json()["data"]["status"] == "trading"

    def test_trading_same_school_third_party_404(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        third = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        self._order_on_product(seller, buyer, product)
        res = client.get(f"{PRODUCTS_URL}/{product.id}", headers=_h(client, third["id"]))
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)

    def test_trading_seller_still_visible_and_admin_cross_school(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        """既有口径保留：卖家可见；管理员跨校可见。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        self._order_on_product(seller, buyer, product)
        assert client.get(
            f"{PRODUCTS_URL}/{product.id}", headers=_h(client, seller["id"])
        ).status_code == 200
        admin = _verified(
            user_factory, school_fixtures.single, school_fixtures.main_campus,
            role="admin", username="adminvis",
        )
        assert client.get(
            f"{PRODUCTS_URL}/{product.id}", headers=_h(client, admin["id"])
        ).status_code == 200

    def test_sold_not_visible_even_to_buyer(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        """sold 仍不可见（订单语境的可见走订单序列化，决策点 15）。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        buyer_obj = db.session.get(User, buyer["id"])
        order = order_service.create(buyer_obj, {"product_id": product.id}, Decimal(product.price))
        order_service.pay_intent(buyer_obj, order.id, None)
        order_service.pay_status(buyer_obj, order.id)
        order_service.complete(buyer_obj, order.id)
        res = client.get(f"{PRODUCTS_URL}/{product.id}", headers=_h(client, buyer["id"]))
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)

    def test_after_cancel_product_on_sale_public_again(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        """取消后商品回 on_sale：本校任意用户（含原买方）可见。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        buyer_obj = db.session.get(User, buyer["id"])
        order = order_service.create(buyer_obj, {"product_id": product.id}, Decimal(product.price))
        order_service.cancel(buyer_obj, order.id)
        res = client.get(f"{PRODUCTS_URL}/{product.id}", headers=_h(client, buyer["id"]))
        assert res.status_code == 200
        assert res.get_json()["data"]["status"] == "on_sale"

    def test_buyer_visibility_requires_active_order(
        self, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        """历史取消单买方对再次 trading 的商品不可见（active 判定：仅
        pending_payment / paid）。"""
        from src.common.errors import ApiError

        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        buyer_obj = db.session.get(User, buyer["id"])
        old = order_service.create(buyer_obj, {"product_id": product.id}, Decimal(product.price))
        order_service.cancel(buyer_obj, old.id)  # 历史取消单
        # 商品被另一买家再次锁定为 trading
        other = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        order_service.create(
            db.session.get(User, other["id"]),
            {"product_id": product.id},
            Decimal(product.price),
        )
        with pytest.raises(ApiError) as exc_info:
            from src.services.product_service import _get_visible_product

            _get_visible_product(buyer_obj, product.id)
        assert exc_info.value.error.code == 9002


class TestKeywordLikeEscape:
    def _seed(self, school_fixtures, user_factory, category_fixtures, product_factory):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        titles = ["100%全棉T恤", "纯棉100分短袖", "a_b坐标贴", "aXb坐标贴", "c\\d斜杠包"]
        return seller, [
            product_factory(
                seller, category_fixtures.items[0].id, title=title
            )
            for title in titles
        ]

    def _search_titles(self, client, viewer_id, keyword):
        res = client.get(
            PRODUCTS_URL, headers=_h(client, viewer_id), query_string={"keyword": keyword}
        )
        assert res.status_code == 200
        return [item["title"] for item in res.get_json()["data"]["items"]]

    def test_percent_is_literal_not_wildcard(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        """`0%全` 按字面匹配 `100%全`；不再命中 `纯棉100分短袖`（遗留 #3）。"""
        seller, products = self._seed(
            school_fixtures, user_factory, category_fixtures, product_factory
        )
        titles = self._search_titles(client, seller["id"], "0%全")
        assert titles == ["100%全棉T恤"]

    def test_underscore_is_literal(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        """`a_b` 只命中 a_b；不命中 aXb（`_` 不再充当单字符通配）。"""
        seller, _ = self._seed(
            school_fixtures, user_factory, category_fixtures, product_factory
        )
        titles = self._search_titles(client, seller["id"], "a_b")
        assert titles == ["a_b坐标贴"]

    def test_backslash_is_literal(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        """`c\\d` 字面命中 c\\d（转义符自身被转义）。"""
        seller, _ = self._seed(
            school_fixtures, user_factory, category_fixtures, product_factory
        )
        titles = self._search_titles(client, seller["id"], "c\\d")
        assert titles == ["c\\d斜杠包"]

    def test_like_degrade_path_same_semantics(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, fake_embedding,
    ):
        """搜索 LIKE 降级路径复用 list_on_sale，转义口径自动一致。"""
        from src.services import search_service

        seller, _ = self._seed(
            school_fixtures, user_factory, category_fixtures, product_factory
        )
        fake_embedding.fail = True  # 向量链路不可用 → LIKE 降级
        res = client.get(
            f"{PRODUCTS_URL}/search",
            headers=_h(client, seller["id"]),
            query_string={"q": "0%全"},
        )
        assert res.status_code == 200
        data = res.get_json()["data"]
        assert data["degraded"] is True
        assert [item["title"] for item in data["items"]] == ["100%全棉T恤"]
        _ = search_service
