"""v2.3 §链.8：OperationalError 兜底（1213/1205 → 409/9003 分岔）专项。

覆盖：
- 五入口（pay_intent/pay_status/cancel/complete/review）各自注入
  1213/1205 → ``409/9003``「订单当前不可操作，请稍后刷新重试」（逐字）
  + ``data=None`` + 回滚无部分写入（订单/流水/商品态不变）；
- 创建入口与其他接口注入 → ``409/9003``「系统繁忙，请稍后重试」（不误判
  创建变价）；
- 非映射错误号（1062/2013）不误映射 409——走 ``Exception`` 兜底
  ``500/9005``；
- 鉴权先序不变：未登录请求在守卫处 401，OperationalError handler 不参与。

真实 MySQL 死锁/锁等待交错移交 int5（SQLite 注入仅证明 HTTP/回滚语义）。
"""

import pytest
from sqlalchemy.exc import OperationalError

from src.model import Order, OrderStatusLog, db
from tests.test_order_projection import (
    ORDERS_URL,
    _create_order,
    _drive_to_paid,
)
from tests.test_products import _verified


@pytest.fixture()
def order_pair(user_factory, school_fixtures):
    """买家/卖家一对（与 test_order_projection 同构，避免跨文件 fixture 继承）。"""
    seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
    buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
    return seller, buyer

FIXED = "订单当前不可操作，请稍后刷新重试"
BUSY = "系统繁忙，请稍后重试"


def _inject(code: int):
    """让 ``db.session.execute`` 直接抛 MySQL 风格 OperationalError。"""

    def _execute(*_args, **_kwargs):
        raise OperationalError("stmt", {}, Exception(code, "injected"))

    return _execute


@pytest.fixture()
def pending_order(client, db_create_all, category_fixtures, product_factory,
                  make_auth_header, order_pair, fake_redis):
    seller, buyer = order_pair
    product = product_factory(seller, category_fixtures.items[0].id)
    data = _create_order(client, product, buyer, make_auth_header(buyer["id"]))
    return data, seller, buyer, product, make_auth_header(buyer["id"])


class TestFiveEntryBusyMapping:
    @pytest.mark.parametrize("code", [1213, 1205])
    @pytest.mark.parametrize(
        ("action", "method", "setup"),
        [
            ("pay-intent", "post", "pending"),
            ("pay-status", "get", "pay_intent"),
            ("cancel", "post", "pending"),
            ("complete", "post", "paid"),
            ("review", "post", "completed"),
        ],
    )
    def test_entry_maps_to_fixed_message(
        self, client, pending_order, make_auth_header, monkeypatch,
        code, action, method, setup,
    ):
        data, _, buyer, product, headers = pending_order
        order_id = data["id"]
        if setup == "pay_intent":
            client.post(f"{ORDERS_URL}/{order_id}/pay-intent", headers=headers)
        elif setup == "paid":
            _drive_to_paid(client, order_id, buyer, headers)
        elif setup == "completed":
            _drive_to_paid(client, order_id, buyer, headers)
            client.post(f"{ORDERS_URL}/{order_id}/complete", headers=headers)

        monkeypatch.setattr(db.session, "execute", _inject(code))
        if method == "get":
            res = client.get(f"{ORDERS_URL}/{order_id}/{action}", headers=headers)
        else:
            res = client.post(
                f"{ORDERS_URL}/{order_id}/{action}",
                headers=headers, json={"rating": 5},
            )
        body = res.get_json()
        assert (res.status_code, body["code"], body["message"], body["data"]) == (
            409, 9003, FIXED, None,
        )

    @pytest.mark.parametrize("code", [1213, 1205])
    def test_rollback_leaves_no_partial_writes(
        self, client, pending_order, make_auth_header, monkeypatch, code,
    ):
        """pay_status 推进注入 1213：回滚后订单/支付/流水零部分写入。"""
        data, _, buyer, _, headers = pending_order
        client.post(f"{ORDERS_URL}/{data['id']}/pay-intent", headers=headers)
        monkeypatch.setattr(db.session, "execute", _inject(code))
        res = client.get(f"{ORDERS_URL}/{data['id']}/pay-status", headers=headers)
        assert res.get_json()["message"] == FIXED
        db.session.expire_all()
        fresh = db.session.get(Order, data["id"])
        assert fresh.status == "pending_payment"  # 未推进
        assert fresh.payment is not None and fresh.payment.status == "pending"
        assert db.session.query(OrderStatusLog).count() == 1  # 仅创建流水


class TestCreateAndOtherBusyMapping:
    @pytest.mark.parametrize("code", [1213, 1205])
    def test_create_entry_uses_busy_not_price_changed(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair, fake_redis, monkeypatch, code,
    ):
        """创建入口 1213/1205 为「系统繁忙」，不误判为变价文案。"""
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        monkeypatch.setattr(db.session, "execute", _inject(code))
        res = client.post(
            ORDERS_URL,
            headers=make_auth_header(buyer["id"]),
            json={"product_id": product.id, "expected_price": 1.0},  # 故意不等价
        )
        body = res.get_json()
        assert (res.status_code, body["code"], body["message"], body["data"]) == (
            409, 9003, BUSY, None,
        )

    def test_other_endpoint_uses_busy(
        self, client, db_create_all, category_fixtures, school_fixtures,
        user_factory, product_factory, make_auth_header, monkeypatch,
    ):
        """非订单入口（GET /api/products）注入 1205 → 系统忙（同 409/9003）。

        列表走 legacy ``Query``（内部持真实 Session），注入点须在
        ``Session.execute`` 类级才能覆盖所有会话路径。
        """
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product_factory(seller, category_fixtures.items[0].id)
        monkeypatch.setattr("sqlalchemy.orm.Session.execute", _inject(1205))
        res = client.get("/api/products", headers=make_auth_header(seller["id"]))
        body = res.get_json()
        assert (res.status_code, body["code"], body["message"]) == (409, 9003, BUSY)


class TestNonMappedOperationalErrors:
    @pytest.mark.parametrize("code", [1062, 2013])
    def test_other_mysql_codes_not_mapped_to_409(
        self, client, pending_order, make_auth_header, monkeypatch, code,
    ):
        """1062/2013 不误映射 409——交 Exception 兜底 500/9005。"""
        data, _, _, _, headers = pending_order
        monkeypatch.setattr(db.session, "execute", _inject(code))
        res = client.post(f"{ORDERS_URL}/{data['id']}/cancel", headers=headers)
        body = res.get_json()
        assert (res.status_code, body["code"]) == (500, 9005)

    def test_auth_check_precedes_handler(
        self, client, pending_order, monkeypatch,
    ):
        """鉴权先序：未登录请求 401，OperationalError 不参与。"""
        data, _, _, _, _ = pending_order
        monkeypatch.setattr(db.session, "execute", _inject(1213))
        res = client.post(f"{ORDERS_URL}/{data['id']}/cancel")
        assert (res.status_code, res.get_json()["code"]) == (401, 1001)
