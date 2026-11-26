"""v2.3 A.7：主页评价 PublicReviewItem 匿名投影与缓存隔离专项。

覆盖：
- 条目精确四键 ``rating/content/created_at/reviewer``（reviewer 恒字符串
  「买家」）；不输出评价/订单/商品 ID、标题、评价者身份或链接；
- ``(created_at DESC, id DESC)`` 稳定排序（id 不输出）；未填 content 为
  null；空评价 items=[] total=0 pages=0；
- 分页默认 page=1/page_size=20、上限 100（101 → 9001）；
- 旧 ``review:user:{id}:page:{n}`` ReviewItem 缓存**停读不迁移**（v2 键
  版本隔离；预置旧键后响应仍为新投影且新键独立读写）；
- 聚合缓存（count/average/分布 stats HASH）保留可用；
- 响应头 ``Cache-Control: private, no-store``。
"""

from datetime import timedelta

import pytest

from src.model import Review, User, as_cst, cst_now, db
from src.services import review_service
from src.services.review_service import (
    legacy_review_list_cache_key,
    review_list_cache_key,
)
from tests.test_products import _verified

REVIEWS_URL = "/api/users/{}/reviews"


@pytest.fixture()
def reviewed_pair(client, db_create_all, category_fixtures, product_factory,
                  make_auth_header, user_factory, school_fixtures, fake_redis):
    """卖家收到的两笔评价（不同 rating/content/created_at）。"""
    seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
    buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
    from src.services import order_service

    def _completed_order(category_item, price):
        product = product_factory(seller, category_item.id, price=price)
        res = client.post(
            "/api/orders",
            headers=make_auth_header(buyer["id"]),
            json={"product_id": product.id, "expected_price": float(product.price)},
        )
        assert res.status_code == 200
        order_id = res.get_json()["data"]["id"]
        order_service.pay_intent(_uid(buyer["id"]), order_id, None)
        order_service.pay_status(_uid(buyer["id"]), order_id)
        order_service.complete(_uid(buyer["id"]), order_id)
        return order_id, product

    # 第一笔：service 评价（OrderReview 面）
    order_id, _product = _completed_order(category_fixtures.items[0], "80.00")
    review_service.create(_uid(buyer["id"]), order_id, {"rating": 5, "content": "很好"})
    # 第二笔：直插评价（时间更早，验证 (created_at,id) 排序稳定）
    order2_id, product2 = _completed_order(category_fixtures.items[1], "60.00")
    db.session.add(
        Review(
            order_id=order2_id, product_id=product2.id, reviewer_id=buyer["id"],
            reviewee_id=seller["id"], rating=3, content="还行",
            created_at=as_cst(cst_now()) - timedelta(hours=1),
        )
    )
    db.session.commit()
    return seller, buyer, order_id


def _uid(user_id: int) -> User:
    return db.session.get(User, user_id)


class TestPublicReviewItemShape:
    def test_exact_four_keys_no_identifiers(
        self, client, reviewed_pair, make_auth_header,
    ):
        seller, buyer, _ = reviewed_pair
        res = client.get(
            REVIEWS_URL.format(seller["id"]), headers=make_auth_header(buyer["id"])
        )
        assert res.status_code == 200
        data = res.get_json()["data"]
        assert data["page"] == 1 and data["page_size"] == 20
        assert data["total"] == 2 and data["pages"] == 1
        assert len(data["items"]) == 2
        for item in data["items"]:
            assert set(item) == {"rating", "content", "created_at", "reviewer"}
            assert item["reviewer"] == "买家"  # 字符串字面量（非对象）
        # (created_at DESC) 稳定排序：较新评价在前
        assert data["items"][0]["rating"] == 5 and data["items"][0]["content"] == "很好"
        assert data["items"][1]["rating"] == 3
        assert res.headers["Cache-Control"] == "private, no-store"

    def test_null_content_and_empty_list(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, reviewed_pair, fake_redis,
    ):
        """未填 content → null；无评价用户 items=[] total=0 pages=0。"""
        seller, buyer, order_id = reviewed_pair
        # 第三笔无内容评价（新订单）
        product = product_factory(seller, category_fixtures.items[1].id)
        res = client.post(
            "/api/orders",
            headers=make_auth_header(buyer["id"]),
            json={"product_id": product.id, "expected_price": float(product.price)},
        )
        order2 = res.get_json()["data"]["id"]
        from src.services import order_service

        order_service.pay_intent(_uid(buyer["id"]), order2, None)
        order_service.pay_status(_uid(buyer["id"]), order2)
        order_service.complete(_uid(buyer["id"]), order2)
        review_service.create(_uid(buyer["id"]), order2, {"rating": 4})
        res = client.get(
            REVIEWS_URL.format(seller["id"]), headers=make_auth_header(buyer["id"])
        )
        items = res.get_json()["data"]["items"]
        assert items[0]["content"] is None  # 未填 → null（键必有）
        assert items[0]["rating"] == 4
        # 无评价用户（买家未收到任何评价）
        other = db.session.get(User, buyer["id"])
        res = client.get(
            REVIEWS_URL.format(other.id), headers=make_auth_header(buyer["id"])
        )
        data = res.get_json()["data"]
        assert data["items"] == [] and data["total"] == 0 and data["pages"] == 0

    def test_page_size_cap_100(self, client, reviewed_pair, make_auth_header):
        seller, buyer, _ = reviewed_pair
        res = client.get(
            REVIEWS_URL.format(seller["id"]) + "?page_size=101",
            headers=make_auth_header(buyer["id"]),
        )
        assert (res.status_code, res.get_json()["code"]) == (422, 9001)
        res = client.get(
            REVIEWS_URL.format(seller["id"]) + "?page_size=100",
            headers=make_auth_header(buyer["id"]),
        )
        assert res.status_code == 200


class TestCacheIsolationAndStats:
    def test_legacy_cache_key_never_read(
        self, client, reviewed_pair, make_auth_header, fake_redis,
    ):
        """旧 ReviewItem 缓存停读：预置旧键后响应仍为新投影（版本隔离）。"""
        seller, buyer, _ = reviewed_pair
        legacy_payload = (
            '[{"id": 999, "order_id": 1, "product_id": 1, "product_title": "旧",'
            ' "rating": 1, "content": "旧缓存", "reviewer": {"id": 42},'
            ' "created_at": "2020-01-01T00:00:00+08:00"}]'
        )
        fake_redis.store[legacy_review_list_cache_key(seller["id"], 1)] = legacy_payload
        res = client.get(
            REVIEWS_URL.format(seller["id"]), headers=make_auth_header(buyer["id"])
        )
        items = res.get_json()["data"]["items"]
        assert items[0]["reviewer"] == "买家"  # 未读旧键（旧键 reviewer 是对象）
        assert all(set(i) == {"rating", "content", "created_at", "reviewer"} for i in items)
        # 新键已写入（后续读取走 v2 缓存）
        assert review_list_cache_key(seller["id"], 1, 20) in fake_redis.store

    def test_stats_aggregate_cache_preserved(
        self, client, reviewed_pair, make_auth_header, fake_redis, user_factory,
        school_fixtures, category_fixtures, product_factory,
    ):
        """聚合缓存（count/average/分布）保留：缓存命中面与回源面均可用。"""
        seller, buyer, _ = reviewed_pair
        # 评价提交写入的聚合缓存保留（直插窗口内不失效——既有缓存语义）
        stats = review_service.review_stats(seller["id"])
        assert stats["count"] == 1 and stats["average"] == 5.0
        from src.services.review_service import review_stats_key

        assert review_stats_key(seller["id"]) in fake_redis.hashes
        # 删缓存后回源 DB：直插评价计入（聚合口径不因匿名投影改变）
        fake_redis.hashes.pop(review_stats_key(seller["id"]), None)
        stats2 = review_service.review_stats(seller["id"])
        assert stats2["count"] == 2 and stats2["average"] == 4.0
        assert stats2["distribution"]["5"] == 1 and stats2["distribution"]["3"] == 1
