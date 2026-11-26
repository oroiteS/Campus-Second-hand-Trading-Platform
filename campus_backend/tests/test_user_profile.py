"""用户主页测试（b3be）：同校可见性 / 跨校 9002 防探测 / 管理员跨校 /
reviews 分页与缓存 / 准入（401/1004）。"""

from decimal import Decimal

import pytest

from src.common import security
from src.model import Order, Review, User, db
from src.services import order_service, review_service
from tests.test_products import _verified

USERS_URL = "/api/users"


def _profile_setup(
    school_fixtures, user_factory, category_fixtures, product_factory, *,
    n_reviews: int = 0,
):
    """造数：A 校卖家（可带 n 笔完成订单评价）+ A 校买家 + B 校外人。"""
    seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
    buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
    outsider = _verified(
        user_factory, school_fixtures.single, school_fixtures.main_campus
    )
    for i in range(n_reviews):
        product = product_factory(seller, category_fixtures.items[i % 6].id)
        order = order_service.create(
     _user(buyer["id"]), {"product_id": product.id}, Decimal(product.price)
 )
        order_service.pay_intent(_user(buyer["id"]), order.id, None)
        order_service.pay_status(_user(buyer["id"]), order.id)
        order_service.complete(_user(buyer["id"]), order.id)
        review_service.create(
            _user(buyer["id"]), order.id, {"rating": 5 if i % 2 == 0 else 4}
        )
    return seller, buyer, outsider


def _user(user_id: int):
    return db.session.get(User, user_id)


def _h(user_id: int) -> dict[str, str]:
    """按用户 id 签发 Authorization 头。"""
    token, _ = security.issue_token(type("O", (), {"id": user_id, "token_version": 0})())
    return {"Authorization": f"Bearer {token}"}


class TestPublicProfile:
    def test_profile_same_school_fields(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        seller, buyer, _ = _profile_setup(
            school_fixtures, user_factory, category_fixtures, product_factory, n_reviews=2
        )
        res = client.get(f"{USERS_URL}/{seller['id']}", headers=_h(buyer["id"]))
        data = res.get_json()["data"]
        assert res.status_code == 200
        assert data["id"] == seller["id"]
        assert data["nickname"] == seller["nickname"]
        assert data["display_name"] == seller["display_name"]
        assert data["avatar"] is None
        assert data["credit_score"] == 4.5  # (5+4)/2 两位小数
        assert data["review_stats"] == {
            "count": 2,
            "average": 4.5,
            "distribution": {"1": 0, "2": 0, "3": 0, "4": 1, "5": 1},
        }
        # 在售商品数：造数商品已完成交易（sold），不计入 on_sale
        assert data["on_sale_count"] == 0

    def test_profile_on_sale_count_hits_index_semantics(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        seller, buyer, _ = _profile_setup(
            school_fixtures, user_factory, category_fixtures, product_factory
        )
        product = product_factory(seller, category_fixtures.items[0].id)
        product_factory(seller, category_fixtures.items[1].id, status="sold")
        res = client.get(f"{USERS_URL}/{seller['id']}", headers=_h(buyer["id"]))
        assert res.get_json()["data"]["on_sale_count"] == 1
        _ = product

    def test_profile_cross_school_404_and_nonexistent_404(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        seller, buyer, outsider = _profile_setup(
            school_fixtures, user_factory, category_fixtures, product_factory
        )
        res = client.get(
            f"{USERS_URL}/{seller['id']}", headers=_h(outsider["id"])
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)
        res = client.get(
            f"{USERS_URL}/424242", headers=_h(buyer["id"])
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)

    def test_profile_self_allowed_and_admin_cross_school(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        seller, buyer, _ = _profile_setup(
            school_fixtures, user_factory, category_fixtures, product_factory
        )
        # 本人查看自己
        assert client.get(
            f"{USERS_URL}/{buyer['id']}", headers=_h(buyer["id"])
        ).status_code == 200
        # 管理员跨校可见
        admin = _verified(
            user_factory, school_fixtures.single, school_fixtures.main_campus,
            role="admin", username="adminprofile",
        )
        res = client.get(
            f"{USERS_URL}/{seller['id']}", headers=_h(admin["id"])
        )
        assert res.status_code == 200

    @pytest.mark.parametrize("path", ["/424242", "/424242/reviews"])
    def test_profile_endpoints_require_verified(
        self, path, client, db_create_all, school_fixtures, user_factory,
    ):
        """未认证学生 403/1004；未登录 401（两接口同准入）。"""
        unverified = user_factory(username="unv09", school_id=school_fixtures.multi.id)
        res = client.get(
            f"{USERS_URL}{path}", headers=_h(unverified["id"])
        )
        assert (res.status_code, res.get_json()["code"]) == (403, 1004)
        res = client.get(f"{USERS_URL}{path}")
        assert res.status_code == 401


class TestReceivedReviews:
    def test_reviews_pagination_desc_order(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        """2 笔评价按 created_at 倒序分页（page_size=1 → pages=2）。"""
        seller, buyer, _ = _profile_setup(
            school_fixtures, user_factory, category_fixtures, product_factory, n_reviews=2
        )
        res = client.get(
            f"{USERS_URL}/{seller['id']}/reviews",
            headers=_h(buyer["id"]),
            query_string={"page": 1, "page_size": 1},
        )
        assert res.status_code == 200
        data = res.get_json()["data"]
        assert (data["total"], data["pages"], data["page_size"]) == (2, 2, 1)
        assert len(data["items"]) == 1
        assert data["items"][0]["rating"] == 4  # 后提交的评价在前
        page2 = client.get(
            f"{USERS_URL}/{seller['id']}/reviews",
            headers=_h(buyer["id"]),
            query_string={"page": 2, "page_size": 1},
        ).get_json()["data"]
        assert page2["items"][0]["rating"] == 5

    def test_reviews_cross_school_404(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        seller, _, outsider = _profile_setup(
            school_fixtures, user_factory, category_fixtures, product_factory
        )
        res = client.get(
            f"{USERS_URL}/{seller['id']}/reviews",
            headers=_h(outsider["id"]),
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)

    def test_reviews_page_cache_hit_and_invalidation(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, fake_redis,
    ):
        """列表缓存 TTL 300s：首查落缓存；评价提交失效后再查为新数据。"""
        from src.services.review_service import review_list_cache_key

        seller, buyer, _ = _profile_setup(
            school_fixtures, user_factory, category_fixtures, product_factory, n_reviews=1
        )
        first = client.get(
            f"{USERS_URL}/{seller['id']}/reviews",
            headers=_h(buyer["id"]),
        ).get_json()["data"]
        assert len(first["items"]) == 1  # 仅造数的 1 笔评价
        assert review_list_cache_key(seller["id"], 1, 20) in fake_redis.store
        # 缓存窗口内的库变更：新完成订单 + 直插评价（绕过 service，缓存不知情）
        extra = product_factory(seller, category_fixtures.items[3].id)
        extra_order = order_service.create(
     _user(buyer["id"]), {"product_id": extra.id}, Decimal(extra.price)
 )
        order_service.pay_intent(_user(buyer["id"]), extra_order.id, None)
        order_service.pay_status(_user(buyer["id"]), extra_order.id)
        order_service.complete(_user(buyer["id"]), extra_order.id)
        db.session.add(
            Review(
                order_id=extra_order.id, product_id=extra.id,
                reviewer_id=buyer["id"], reviewee_id=seller["id"], rating=1,
            )
        )
        db.session.commit()
        second = client.get(
            f"{USERS_URL}/{seller['id']}/reviews",
            headers=_h(buyer["id"]),
        ).get_json()["data"]
        # total 恒查库已更新；条目命中缓存仍是旧快照（1 条）
        assert second["total"] == 2
        assert len(second["items"]) == 1
        # 评价提交失效缓存后：条目与 total 一致（2 条直插窗口 + 1 笔新评价 = 3）
        product = product_factory(seller, category_fixtures.items[2].id)
        order = order_service.create(
     _user(buyer["id"]), {"product_id": product.id}, Decimal(product.price)
 )
        order_service.pay_intent(_user(buyer["id"]), order.id, None)
        order_service.pay_status(_user(buyer["id"]), order.id)
        order_service.complete(_user(buyer["id"]), order.id)
        review_service.create(_user(buyer["id"]), order.id, {"rating": 3})
        third = client.get(
            f"{USERS_URL}/{seller['id']}/reviews",
            headers=_h(buyer["id"]),
        ).get_json()["data"]
        assert len(third["items"]) == 3


def _any_completed_order(buyer_id: int) -> int:
    return (
        db.session.query(Order.id)
        .filter(Order.buyer_id == buyer_id)
        .order_by(Order.id.desc())
        .first()[0]
    )
