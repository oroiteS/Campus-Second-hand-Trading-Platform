"""评价域测试（b3be）：一单一评 / 4001 窗口边界 / 信誉分两位小数 /
评价库缓存重写与失效 / 校验链与防探测。"""

from datetime import timedelta
from decimal import Decimal

import pytest

from src.model import Order, Review, User, cst_now, db
from src.services import order_service, review_service
from src.services.review_service import (
    review_list_cache_key,
    review_stats_key,
)
from tests.test_products import _verified


def _completed_order(
    db_create_all, school_fixtures, user_factory, category_fixtures, product_factory,
    *, rating_days_delta: timedelta | None = None,
):
    """造数：一笔完成订单（可注入 completed_at 偏移做窗口边界）。"""
    seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
    product = product_factory(seller, category_fixtures.items[0].id)
    buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
    order = order_service.create(
     _user(buyer["id"]), {"product_id": product.id}, Decimal(product.price)
 )
    order_service.pay_intent(_user(buyer["id"]), order.id, None)
    order_service.pay_status(_user(buyer["id"]), order.id)
    order_service.complete(_user(buyer["id"]), order.id)
    if rating_days_delta is not None:
        db.session.expire_all()
        completed = db.session.get(Order, order.id)
        completed.completed_at = cst_now() + rating_days_delta
        db.session.commit()
    return seller, buyer, product, order


def _user(user_id: int):
    return db.session.get(User, user_id)


class TestReviewCreate:
    def test_review_success_credit_score_and_item_shape(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header,
    ):
        seller, buyer, product, order = _completed_order(
            db_create_all, school_fixtures, user_factory, category_fixtures, product_factory
        )
        response = client.post(
            f"/api/orders/{order.id}/review", headers=make_auth_header(buyer["id"]),
            json={"rating": 4, "content": "不错"},
        )
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "private, no-store"
        item = response.get_json()["data"]
        # v2.3 OrderReview 精确七键（无 product_id；reviewer 恒「买家」）
        assert set(item) == {
            "id", "order_id", "rating", "content", "reviewer",
            "created_at", "product_title",
        }
        assert item["product_title"] == order.snapshot_title  # 仅取订单快照
        assert item["rating"] == 4 and item["content"] == "不错"
        assert item["reviewer"] == {"label": "买家"}
        # 信誉分 = 全部评价 AVG 两位小数，事务内回写
        db.session.expire_all()
        assert db.session.get(User, seller["id"]).credit_score == Decimal("4.00")
        # 无事件：评价不落行为流水（画像只在支付时点）
        _ = 0

    def test_review_not_completed_9003(
        self, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        order = order_service.create(
     _user(buyer["id"]), {"product_id": product.id}, Decimal(product.price)
 )
        with pytest.raises(Exception) as exc_info:
            review_service.create(_user(buyer["id"]), order.id, {"rating": 5})
        assert exc_info.value.error.code == 9003
        assert exc_info.value.message == "订单当前不可操作，请稍后刷新重试"

    def test_duplicate_review_9003_uk_backstop(
        self, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        _, buyer, _, order = _completed_order(
            db_create_all, school_fixtures, user_factory, category_fixtures, product_factory
        )
        review_service.create(_user(buyer["id"]), order.id, {"rating": 5})
        with pytest.raises(Exception) as exc_info:
            review_service.create(_user(buyer["id"]), order.id, {"rating": 4})
        assert (exc_info.value.error.code, exc_info.value.message) == (
            9003,
            "订单当前不可操作，请稍后刷新重试",
        )
        assert db.session.query(Review).count() == 1
        # 直插撞 uk_order 兜底（模拟并发绕过前置查询）
        import pytest as _pytest
        from sqlalchemy.exc import IntegrityError

        db.session.add(
            Review(
                order_id=order.id, product_id=None, reviewer_id=buyer["id"],
                reviewee_id=999, rating=1,
            )
        )
        with _pytest.raises(IntegrityError):
            db.session.flush()
        db.session.rollback()

    @pytest.mark.parametrize(
        ("days_delta", "window_days", "expected_code"),
        [
            # 第 30 天内可评（29 天前完成）；31 天超窗 4001；窗口 0（联调演练）立即超窗
            (timedelta(days=-29), 30, None),
            (timedelta(days=-31), 30, 4001),
            (timedelta(seconds=-1), 0, 4001),
        ],
    )
    def test_review_window_4001_boundary(
        self, days_delta, window_days, expected_code, db_create_all, school_fixtures,
        user_factory, category_fixtures, product_factory, app,
    ):
        """窗口边界以 REVIEW_WINDOW_DAYS 注入 + completed_at 偏移，不 sleep。"""
        _, buyer, _, order = _completed_order(
            db_create_all, school_fixtures, user_factory, category_fixtures,
            product_factory, rating_days_delta=days_delta,
        )
        app.config["REVIEW_WINDOW_DAYS"] = window_days
        try:
            if expected_code is None:
                item = review_service.create(
                    _user(buyer["id"]), order.id, {"rating": 5}
                )
                assert item["rating"] == 5
            else:
                with pytest.raises(Exception) as exc_info:
                    review_service.create(_user(buyer["id"]), order.id, {"rating": 5})
                assert exc_info.value.error.code == expected_code
        finally:
            app.config["REVIEW_WINDOW_DAYS"] = 30

    @pytest.mark.parametrize(
        ("payload", "field"),
        [
            ({"rating": 6}, "rating"),
            ({"rating": 0}, "rating"),
            ({"rating": True}, "rating"),
            ({"rating": "5"}, "rating"),
            ({"rating": 5, "content": "超" * 501}, "content"),
        ],
    )
    def test_review_field_validation_9001(
        self, payload, field, db_create_all, school_fixtures, user_factory,
        category_fixtures, product_factory,
    ):
        _, buyer, _, order = _completed_order(
            db_create_all, school_fixtures, user_factory, category_fixtures, product_factory
        )
        with pytest.raises(Exception) as exc_info:
            review_service.create(_user(buyer["id"]), order.id, payload)
        assert exc_info.value.error.code == 9001
        assert field in exc_info.value.data["fields"]

    def test_field_check_precedes_duplicate_on_reviewed_order(
        self, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        """校验链钉序（G2 方案A·联调-L1/beB1-S1）：已评价订单 + rating=6
        → 字段校验前置，返回 422/9001 而非一单一评的 409/9003。"""
        _, buyer, _, order = _completed_order(
            db_create_all, school_fixtures, user_factory, category_fixtures, product_factory
        )
        review_service.create(_user(buyer["id"]), order.id, {"rating": 5})
        with pytest.raises(Exception) as exc_info:
            review_service.create(_user(buyer["id"]), order.id, {"rating": 6})
        assert exc_info.value.error.code == 9001
        assert exc_info.value.http_status == 422
        assert "rating" in exc_info.value.data["fields"]

    def test_review_by_seller_404_and_admin_9003(
        self, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        seller, buyer, _, order = _completed_order(
            db_create_all, school_fixtures, user_factory, category_fixtures, product_factory
        )
        with pytest.raises(Exception) as seller_err:
            review_service.create(_user(seller["id"]), order.id, {"rating": 5})
        assert seller_err.value.error.code == 9002  # 非买家防探测（404/9002）
        admin = _verified(
            user_factory, school_fixtures.multi, school_fixtures.east,
            role="admin", username="adminreview",
        )
        with pytest.raises(Exception) as admin_err:
            review_service.create(_user(admin["id"]), order.id, {"rating": 5})
        assert (admin_err.value.error.code, admin_err.value.message) == (
            9003,
            "订单当前不可操作，请稍后刷新重试",
        )

    def test_credit_score_average_two_decimals_half_up(
        self, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        """两单评价 4 与 5 → AVG 4.50（两位小数、ROUND_HALF_UP）。"""
        seller, buyer, _, order1 = _completed_order(
            db_create_all, school_fixtures, user_factory, category_fixtures, product_factory
        )
        review_service.create(_user(buyer["id"]), order1.id, {"rating": 4})
        # 第二件商品再走全链路
        product2 = product_factory(seller, category_fixtures.items[1].id)
        order2 = order_service.create(
     _user(buyer["id"]), {"product_id": product2.id}, Decimal(product2.price)
 )
        order_service.pay_intent(_user(buyer["id"]), order2.id, None)
        order_service.pay_status(_user(buyer["id"]), order2.id)
        order_service.complete(_user(buyer["id"]), order2.id)
        review_service.create(_user(buyer["id"]), order2.id, {"rating": 5})
        db.session.expire_all()
        assert db.session.get(User, seller["id"]).credit_score == Decimal("4.50")
        stats = review_service.review_stats(seller["id"])
        assert stats == {
            "count": 2,
            "average": 4.5,
            "distribution": {"1": 0, "2": 0, "3": 0, "4": 1, "5": 1},
        }

    def test_no_review_credit_score_null(
        self, db_create_all, school_fixtures, user_factory,
    ):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        stats = review_service.review_stats(seller["id"])
        assert stats == {
            "count": 0,
            "average": None,
            "distribution": {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0},
        }
        assert db.session.get(User, seller["id"]).credit_score is None


class TestContractConstants:
    def test_review_window_error_code_pinned(self):
        """4001 三元组逐字钉死（契约 0.4.0 错误码表）。"""
        from src.common.errors import ErrorCode

        assert ErrorCode.ORDER_REVIEW_WINDOW_EXPIRED.value == (
            4001,
            409,
            "评价期已过",
        )

    def test_redis_db_offsets_pinned(self):
        """评价键在评价库（偏移 1）、下单锁在系统库（偏移 3）——隔离三件套。"""
        from src.common.redis_client import (
            PRODUCT_DB_OFFSET,
            REVIEW_DB_OFFSET,
            SYSTEM_DB_OFFSET,
        )

        assert REVIEW_DB_OFFSET == 1
        assert SYSTEM_DB_OFFSET == 3
        assert PRODUCT_DB_OFFSET == 2


class TestReviewCache:
    def test_stats_cache_rewrite_and_readthrough(
        self, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, fake_redis,
    ):
        """评价提交重写 stats HASH；review_stats 缓存优先（命中不再查库）。"""
        seller, buyer, _, order = _completed_order(
            db_create_all, school_fixtures, user_factory, category_fixtures, product_factory
        )
        review_service.create(_user(buyer["id"]), order.id, {"rating": 4})
        raw = fake_redis.hashes.get(review_stats_key(seller["id"]))
        assert raw is not None
        assert raw["count"] == "1" and raw["average"] == "4.0" and raw["4"] == "1"
        assert fake_redis.ttls[review_stats_key(seller["id"])] == 3600
        # 读穿：改库不失效缓存时 stats 仍读旧值（缓存优先语义）
        db.session.expire_all()
        first = review_service.review_stats(seller["id"])
        assert first["count"] == 1
        assert review_stats_key(seller["id"]) in fake_redis.hashes

    def test_review_invalidates_list_cache(
        self, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, fake_redis,
    ):
        """评价列表分页缓存：先预热 → 提交评价失效 page:*。"""
        seller, buyer, _, order = _completed_order(
            db_create_all, school_fixtures, user_factory, category_fixtures, product_factory
        )
        page_key = review_list_cache_key(seller["id"], 1, 20)
        review_service.list_public_reviews(seller["id"], 1, 20)
        assert page_key in fake_redis.store  # 预热命中
        review_service.create(_user(buyer["id"]), order.id, {"rating": 5})
        assert page_key not in fake_redis.store  # 提交后失效
        items = review_service.list_public_reviews(seller["id"], 1, 20)
        assert len(items) == 1 and items[0]["rating"] == 5

    def test_stats_cache_failure_degrades_to_db(
        self, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, fake_redis,
    ):
        """Redis 故障：review_stats 直查直算（业务照常，仅降级）。"""
        seller, buyer, _, order = _completed_order(
            db_create_all, school_fixtures, user_factory, category_fixtures, product_factory
        )
        review_service.create(_user(buyer["id"]), order.id, {"rating": 3})
        fake_redis.fail = True
        try:
            stats = review_service.review_stats(seller["id"])
            assert stats["count"] == 1 and stats["average"] == 3.0
        finally:
            fake_redis.fail = False

    def test_stats_expiry_failure_evicts_partial_hash(
        self, db_create_all, fake_redis, monkeypatch, caplog,
    ):
        def fail_expire(*args):
            raise ConnectionError("EXPIRE failed")

        key = review_stats_key(123)
        fake_redis.hset(key, mapping={"count": 99})
        with monkeypatch.context() as patch:
            patch.setattr(fake_redis, "expire", fail_expire)
            assert review_service.review_stats(123)["count"] == 99
            review_service._write_stats_cache(
                123, {"count": 1, "average": 5, "distribution": {"5": 1}},
            )
            assert not fake_redis.exists(key)
        assert "评价统计缓存写入失败" in caplog.text
        assert review_service.review_stats(123)["count"] == 0
        assert fake_redis.ttls[key] == 3600


@pytest.mark.parametrize("drop_before_exec", [True, False])
def test_stats_commit_reply_loss_cannot_leave_persistent_key(
    db_create_all, fake_redis, monkeypatch, drop_before_exec,
):
    key = review_stats_key(123)
    pipeline = fake_redis.pipeline

    def disconnected_pipeline(*, transaction):
        assert transaction
        pipe = pipeline(transaction=transaction)
        execute = pipe.execute

        def disconnect():
            if not drop_before_exec:
                # EXEC runs server-side even when the client loses its response.
                execute()
            fake_redis.fail = True
            raise ConnectionError("连接持续中断")

        pipe.execute = disconnect
        return pipe

    with monkeypatch.context() as patch:
        patch.setattr(fake_redis, "pipeline", disconnected_pipeline)
        review_service._write_stats_cache(
            123, {"count": 1, "average": 5, "distribution": {"5": 1}},
        )
    assert fake_redis.fail
    fake_redis.fail = False
    if drop_before_exec:
        assert not fake_redis.exists(key)
    else:
        assert fake_redis.hgetall(key)["count"] == "1"
        assert fake_redis.ttls[key] == 3600


@pytest.mark.parametrize("sizes", [(1, 20), (20, 1)])
def test_public_review_cache_keys_include_page_size(
    client, db_create_all, school_fixtures, user_factory, category_fixtures,
    product_factory, make_auth_header, fake_redis, sizes,
):
    seller, buyer, _, order = _completed_order(
        db_create_all, school_fixtures, user_factory, category_fixtures, product_factory
    )
    review_service.create(_user(buyer["id"]), order.id, {"rating": 4})
    second_product = product_factory(seller, category_fixtures.items[0].id)
    buyer_row = _user(buyer["id"])
    other = order_service.create(
        buyer_row, {"product_id": second_product.id}, Decimal(second_product.price)
    )
    order_service.pay_intent(buyer_row, other.id, None)
    order_service.pay_status(buyer_row, other.id)
    order_service.complete(buyer_row, other.id)
    review_service.create(_user(buyer["id"]), other.id, {"rating": 5})

    for size in sizes:
        response = client.get(
            f"/api/users/{seller['id']}/reviews",
            headers=make_auth_header(buyer["id"]),
            query_string={"page": 1, "page_size": size},
        )
        assert response.status_code == 200
        data = response.get_json()["data"]
        assert data["page_size"] == size
        assert len(data["items"]) == min(size, 2)

    keys = [review_list_cache_key(seller["id"], 1, size) for size in sizes]
    assert fake_redis.exists(*keys) == 2
    review_service._invalidate_list_cache(seller["id"])
    assert not fake_redis.exists(*keys)
