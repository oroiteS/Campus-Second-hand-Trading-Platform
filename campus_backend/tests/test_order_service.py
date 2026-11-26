"""订单域测试（b3be）：创建校验链 / AC-10 锁与条件更新双保险 / 状态机全边 /
取消分叉 / 支付幂等与严格前置 / 防探测与准入 / 列表与详情。"""

from decimal import Decimal

import pytest

from src.common.errors import ApiError
from src.model import Order, OrderStatusLog, Payment, Product, User, db
from src.services import order_service
from tests.test_products import _verified

ORDERS_URL = "/api/orders"


@pytest.mark.parametrize(
    ("method", "suffix"),
    [
        ("GET", ""), ("POST", ""), ("GET", "/999999"),
        ("POST", "/999999/pay-intent"), ("GET", "/999999/pay-status"),
        ("POST", "/999999/complete"), ("POST", "/999999/cancel"),
        ("POST", "/999999/review"),
    ],
)
def test_order_errors_are_not_cached(
    client, user_factory, approved_user, make_auth_header, method, suffix,
):
    path = ORDERS_URL + suffix
    payload = {"product_id": 999999, "expected_price": 1, "rating": 5}
    anonymous = client.open(path, method=method, json=payload)
    assert (anonymous.status_code, anonymous.get_json()["code"]) == (401, 1001)
    assert anonymous.headers["Cache-Control"] == "private, no-store"

    unverified = client.open(
        path, method=method, json=payload, headers=make_auth_header(user_factory()["id"]),
    )
    assert (unverified.status_code, unverified.get_json()["code"]) == (403, 1004)
    assert unverified.headers["Cache-Control"] == "private, no-store"

    if suffix or method == "POST":
        missing = client.open(
            path, method=method, json=payload, headers=make_auth_header(approved_user["id"]),
        )
        assert (missing.status_code, missing.get_json()["code"]) == (404, 9002)
        assert missing.headers["Cache-Control"] == "private, no-store"


def _buy_payload(product, **extra):
    """v2.3 下单必带 expected_price（取商品当前价；变价负例显式传 expected）。"""
    payload = {"product_id": product.id, "expected_price": float(product.price)}
    payload.update(extra)
    return payload


QR_CONTENT = "校园二手交易平台模拟支付：本二维码不具备真实支付能力"


def _admin(user_factory, school_fixtures):
    return _verified(
        user_factory,
        school_fixtures.multi,
        school_fixtures.east,
        role="admin",
        username="adminorder",
    )


def _order_state(app, order_id: int) -> Order:
    """测试内取订单最新库态（expire 后回读，断言流转结果）。"""
    db.session.expire_all()
    return db.session.get(Order, order_id)


def _drive_to_paid(order_id: int, buyer_id: int) -> None:
    """造数：下单 → pay-intent → pay-status（恒成功模拟支付）。"""
    order_service.pay_intent(_user(buyer_id), order_id, None)
    order_service.pay_status(_user(buyer_id), order_id)


def _user(user_id: int):
    return db.session.get(User, user_id)


class TestCreateOrder:
    def test_create_success_locks_product_and_writes_log(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header, fake_redis,
    ):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id, price="199.00")
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        res = client.post(
            ORDERS_URL,
            headers=make_auth_header(buyer["id"]),
            json=_buy_payload(product, deal_place="北门", buyer_remark="周末"),
        )
        assert res.status_code == 200
        assert res.headers["Cache-Control"] == "private, no-store"
        data = res.get_json()["data"]
        assert data["status"] == "pending_payment"
        assert data["amount"] == 199.0
        assert data["order_no"].startswith("ORD") and len(data["order_no"]) == 3 + 14 + 6
        # v2.3 快照投影：product 仅 snapshot_state/title/condition/cover
        assert data["product"] == {
            "snapshot_state": "available",
            "title": product.title,
            "condition": product.condition,
            "cover": {"url": f"/api/images/order-covers/{data['id']}"},
        }
        assert data["viewer_role"] == "buyer"
        assert "buyer" not in data and "seller" not in data  # 零实时对端身份
        assert set(data) == {
            "id", "order_no", "status", "amount", "created_at", "viewer_role",
            "product", "deal_place", "buyer_remark", "pay_deadline",
            "timeline", "payment", "review",
        }  # OrderDetail 精确十三键
        assert len(data["timeline"]) == 1
        assert data["timeline"][0]["from_status"] is None
        assert data["timeline"][0]["to_status"] == "pending_payment"
        assert data["timeline"][0]["operator"] == {"label": "操作方不可确定"}
        assert data["timeline"][0]["note"] == "订单状态已更新"  # 投影固定文案（原始 note 留库）
        assert data["payment"] is None and data["review"] is None
        # pay_deadline = created_at + 30 分钟（配置默认）
        from datetime import datetime, timedelta

        from src.model import as_cst, iso8

        created = as_cst(datetime.fromisoformat(data["created_at"]))
        assert data["pay_deadline"] == iso8(created + timedelta(minutes=30))
        # 库态：商品 trading；一条创建流水；锁已释放（commit 后）
        db.session.expire_all()
        assert db.session.get(Product, product.id).status == "trading"
        order = db.session.query(Order).one()
        assert db.session.query(OrderStatusLog).count() == 1
        assert fake_redis.get(f"lock:product:{product.id}") is None
        _ = order

    def test_create_own_product_9003(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header,
    ):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        res = client.post(
            ORDERS_URL, headers=make_auth_header(seller["id"]),
            json=_buy_payload(product),
        )
        assert (res.status_code, res.get_json()["code"]) == (409, 9003)
        assert res.get_json()["message"] == "不能购买自己发布的商品"

    def test_create_state_conflict_before_own_check(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header,
    ):
        """校验链顺序：状态优先——自家商品但非 on_sale 先命中 3001。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(
            seller, category_fixtures.items[0].id, status="off_sale"
        )
        res = client.post(
            ORDERS_URL, headers=make_auth_header(seller["id"]),
            json=_buy_payload(product),
        )
        assert (res.status_code, res.get_json()["code"]) == (409, 3001)

    @pytest.mark.parametrize(
        ("status", "message"),
        [
            ("trading", "商品已被锁定，请稍后重试"),
            ("sold", "商品已售出，无法下单"),
            ("off_sale", "商品已下架，无法下单"),
        ],
    )
    def test_create_non_on_sale_3001_messages(
        self, status, message, client, db_create_all, school_fixtures, user_factory,
        category_fixtures, product_factory, make_auth_header,
    ):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id, status=status)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        res = client.post(
            ORDERS_URL, headers=make_auth_header(buyer["id"]),
            json=_buy_payload(product),
        )
        assert (res.status_code, res.get_json()["code"]) == (409, 3001)
        assert res.get_json()["message"] == message

    def test_create_deleted_product_404(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header,
    ):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id, status="deleted")
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        res = client.post(
            ORDERS_URL, headers=make_auth_header(buyer["id"]),
            json=_buy_payload(product),
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)

    def test_create_other_school_404_and_nonexistent_404(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header,
    ):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        outsider = _verified(
            user_factory, school_fixtures.single, school_fixtures.main_campus
        )
        res = client.post(
            ORDERS_URL, headers=make_auth_header(outsider["id"]),
            json=_buy_payload(product),
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)
        res = client.post(
            ORDERS_URL, headers=make_auth_header(outsider["id"]),
            json={"product_id": 424242},
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)

    @pytest.mark.parametrize(
        ("payload", "field", "reason_part"),
        [
            ({"deal_place": "超" * 51}, "deal_place", "50"),
            ({"buyer_remark": "长" * 201}, "buyer_remark", "200"),
            ({"product_id": "abc"}, "product_id", "整数"),
        ],
    )
    def test_create_field_validation_9001(
        self, payload, field, reason_part, client, db_create_all, school_fixtures,
        user_factory, category_fixtures, product_factory, make_auth_header,
    ):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        body = {"product_id": product.id}
        body.update(payload)
        res = client.post(ORDERS_URL, headers=make_auth_header(buyer["id"]), json=body)
        assert (res.status_code, res.get_json()["code"]) == (422, 9001)
        assert field in res.get_json()["data"]["fields"]
        assert reason_part in res.get_json()["data"]["fields"][field]

    def test_create_admin_9003(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header,
    ):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        res = client.post(
            ORDERS_URL, headers=make_auth_header(_admin(user_factory, school_fixtures)["id"]),
            json=_buy_payload(product),
        )
        assert (res.status_code, res.get_json()["code"]) == (409, 9003)
        assert res.headers["Cache-Control"] == "private, no-store"
        assert res.get_json()["message"] == "管理员无交易能力，不能下单"

    def test_create_unverified_403_1004_and_anonymous_401(
        self, client, db_create_all, school_fixtures, user_factory,
        category_fixtures, product_factory, make_auth_header,
    ):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        unverified = user_factory(username="unv01", school_id=school_fixtures.multi.id)
        res = client.post(
            ORDERS_URL, headers=make_auth_header(unverified["id"]),
            json=_buy_payload(product),
        )
        assert (res.status_code, res.get_json()["code"]) == (403, 1004)
        res = client.post(ORDERS_URL, json=_buy_payload(product))
        assert res.status_code == 401

    def test_create_missing_product_id_9001(
        self, client, db_create_all, school_fixtures, user_factory, make_auth_header,
    ):
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        res = client.post(ORDERS_URL, headers=make_auth_header(buyer["id"]), json={})
        assert (res.status_code, res.get_json()["code"]) == (422, 9001)


class TestLockDoubleInsurance:
    """AC-10：并发双保险两条拦截路径各自断言（单线程桩环境用预置/直调模拟）。"""

    def test_redis_lock_held_rejected_3001(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header, fake_redis,
    ):
        """第一道：他人持锁（SET NX EX）→ 3001「商品已被锁定」。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        fake_redis.set(f"lock:product:{product.id}", "1", nx=True, ex=10)
        res = client.post(
            ORDERS_URL, headers=make_auth_header(buyer["id"]),
            json=_buy_payload(product),
        )
        assert (res.status_code, res.get_json()["code"]) == (409, 3001)
        assert res.get_json()["message"] == "商品已被锁定，请稍后重试"
        # 商品未被误改状态
        db.session.expire_all()
        assert db.session.get(Product, product.id).status == "on_sale"

    def test_db_conditional_update_rowcount_zero_3001(
        self, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        """第二道（权威）：条件更新 WHERE status='on_sale' 影响行数 0 → 3001。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(
            seller, category_fixtures.items[0].id, status="trading"
        )
        with pytest.raises(ApiError) as exc_info:
            order_service._lock_product_row_or_conflict(product.id)
        assert (exc_info.value.error.code, exc_info.value.message) == (
            3001,
            "商品已被锁定，请稍后重试",
        )

    def test_sequential_double_order_second_rejected(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header,
    ):
        """两账号先后下单同一商品：恰一单成功（AC-10 串行等价断言）。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer_a = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        buyer_b = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        first = client.post(
            ORDERS_URL, headers=make_auth_header(buyer_a["id"]),
            json=_buy_payload(product),
        )
        second = client.post(
            ORDERS_URL, headers=make_auth_header(buyer_b["id"]),
            json=_buy_payload(product),
        )
        assert first.status_code == 200
        assert (second.status_code, second.get_json()["code"]) == (409, 3001)
        assert db.session.query(Order).count() == 1

    def test_lock_released_after_commit_and_on_failure(
        self, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, fake_redis, monkeypatch,
    ):
        """锁不悬挂：commit 后释放；异常路径 finally 释放。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        buyer_obj = db.session.get(User, buyer["id"])
        order_service.create(buyer_obj, {"product_id": product.id}, Decimal(product.price))
        assert fake_redis.get(f"lock:product:{product.id}") is None  # commit 后释放

        product2 = product_factory(seller, category_fixtures.items[0].id)
        # 首条流水写入即炸：异常路径锁必须释放（try/finally）
        def _boom(*args, **kwargs):
            raise RuntimeError("boom")

        monkeypatch.setattr(order_service, "_write_log", _boom)
        with pytest.raises(RuntimeError):
            order_service.create(buyer_obj, {"product_id": product2.id}, Decimal(product2.price))
        assert fake_redis.get(f"lock:product:{product2.id}") is None
        db.session.rollback()


class TestPayFlow:
    def test_pay_intent_fixed_qr_and_reuse(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header,
    ):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id, price="88.00")
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        order = client.post(
            ORDERS_URL, headers=make_auth_header(buyer["id"]),
            json=_buy_payload(product),
        ).get_json()["data"]
        res = client.post(
            f"{ORDERS_URL}/{order['id']}/pay-intent",
            headers=make_auth_header(buyer["id"]),
        )
        assert res.status_code == 200
        assert res.headers["Cache-Control"] == "private, no-store"
        data = res.get_json()["data"]
        assert data["qr_content"] == QR_CONTENT  # AC-11 固定文案逐字
        assert data["channel"] == "wechat" and data["amount"] == 88.0
        assert data["order_no"] == order["order_no"]
        assert db.session.query(Payment).count() == 1
        # 复用：重复发起不新建支付记录（幂等），channel 保持首次值
        res2 = client.post(
            f"{ORDERS_URL}/{order['id']}/pay-intent",
            headers=make_auth_header(buyer["id"]),
            json={"channel": "alipay"},
        )
        assert res2.get_json()["data"]["channel"] == "wechat"
        assert db.session.query(Payment).count() == 1

    def test_pay_intent_channel_validation_9001(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header,
    ):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        order = client.post(
            ORDERS_URL, headers=make_auth_header(buyer["id"]),
            json=_buy_payload(product),
        ).get_json()["data"]
        res = client.post(
            f"{ORDERS_URL}/{order['id']}/pay-intent",
            headers=make_auth_header(buyer["id"]),
            json={"channel": "bank"},
        )
        assert (res.status_code, res.get_json()["code"]) == (422, 9001)
        assert "channel" in res.get_json()["data"]["fields"]

    def test_pay_intent_non_pending_9003(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header,
    ):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        order = client.post(
            ORDERS_URL, headers=make_auth_header(buyer["id"]),
            json=_buy_payload(product),
        ).get_json()["data"]
        url = f"{ORDERS_URL}/{order['id']}/pay-intent"
        client.post(url, headers=make_auth_header(buyer["id"]))
        client.get(f"{ORDERS_URL}/{order['id']}/pay-status", headers=make_auth_header(buyer["id"]))
        res = client.post(url, headers=make_auth_header(buyer["id"]))
        assert (res.status_code, res.get_json()["code"]) == (409, 9003)
        assert res.get_json()["message"] == "订单当前不可操作，请稍后刷新重试"

    def test_pay_status_strict_precondition_9003(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header,
    ):
        """AC-11：未 pay-intent 直接检测 → 9003，不自动补建支付记录。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        order = client.post(
            ORDERS_URL, headers=make_auth_header(buyer["id"]),
            json=_buy_payload(product),
        ).get_json()["data"]
        res = client.get(
            f"{ORDERS_URL}/{order['id']}/pay-status", headers=make_auth_header(buyer["id"])
        )
        assert (res.status_code, res.get_json()["code"]) == (409, 9003)
        assert res.get_json()["message"] == "订单当前不可操作，请稍后刷新重试"
        assert db.session.query(Payment).count() == 0  # 未补建
        assert order["status"] == "pending_payment"

    def test_pay_status_advances_and_idempotent(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header,
    ):
        """AC-11：首查即 paid（流水 + 时间戳落库）；复访幂等（不重复推进）。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        order = client.post(
            ORDERS_URL, headers=make_auth_header(buyer["id"]),
            json=_buy_payload(product),
        ).get_json()["data"]
        client.post(
            f"{ORDERS_URL}/{order['id']}/pay-intent", headers=make_auth_header(buyer["id"])
        )
        first = client.get(
            f"{ORDERS_URL}/{order['id']}/pay-status", headers=make_auth_header(buyer["id"])
        )
        assert first.status_code == 200
        data = first.get_json()["data"]
        assert data["status"] == "paid"
        assert data["transaction_no"].startswith("PAY")
        assert data["paid_at"] is not None
        assert first.headers["Cache-Control"] == "private, no-store"
        db.session.expire_all()
        assert db.session.get(Order, order["id"]).status == "paid"
        assert db.session.get(Payment, db.session.query(Payment).one().id).status == "paid"
        logs = (
            db.session.query(OrderStatusLog)
            .filter_by(order_id=order["id"])
            .order_by(OrderStatusLog.created_at)
            .all()
        )
        assert [(log.from_status, log.to_status) for log in logs] == [
            (None, "pending_payment"),
            ("pending_payment", "paid"),
        ]
        # 幂等复访：仍 200 paid，流水不追加
        second = client.get(
            f"{ORDERS_URL}/{order['id']}/pay-status", headers=make_auth_header(buyer["id"])
        )
        assert second.get_json()["data"]["status"] == "paid"
        assert db.session.query(OrderStatusLog).filter_by(order_id=order["id"]).count() == 2

    def test_pay_status_after_cancel_9003(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header,
    ):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        order = client.post(
            ORDERS_URL, headers=make_auth_header(buyer["id"]),
            json=_buy_payload(product),
        ).get_json()["data"]
        client.post(f"{ORDERS_URL}/{order['id']}/cancel", headers=make_auth_header(buyer["id"]))
        res = client.get(
            f"{ORDERS_URL}/{order['id']}/pay-status", headers=make_auth_header(buyer["id"])
        )
        assert (res.status_code, res.get_json()["code"]) == (409, 9003)

    def test_pay_endpoints_buyer_only_404(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header,
    ):
        """非买家（卖家/第三人）→ 404/9002 防探测。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        third = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        order = client.post(
            ORDERS_URL, headers=make_auth_header(buyer["id"]),
            json=_buy_payload(product),
        ).get_json()["data"]
        seller_headers = make_auth_header(seller["id"])
        third_headers = make_auth_header(third["id"])
        for headers in (seller_headers, third_headers):
            res = client.post(f"{ORDERS_URL}/{order['id']}/pay-intent", headers=headers)
            assert (res.status_code, res.get_json()["code"]) == (404, 9002)
            res = client.get(f"{ORDERS_URL}/{order['id']}/pay-status", headers=headers)
            assert (res.status_code, res.get_json()["code"]) == (404, 9002)


class TestCompleteAndCancel:
    def _prepare(
        self, client, factory_bundle, *, status="paid"
    ):
        """造数：下单并推进到 status（pending_payment / paid）。返回 (product, order)。"""
        school_fixtures, user_factory, category_fixtures, product_factory, make_auth_header = (
            factory_bundle
        )
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        headers = make_auth_header(buyer["id"])
        order = client.post(
            ORDERS_URL, headers=headers, json=_buy_payload(product)
        ).get_json()["data"]
        if status == "paid":
            client.post(f"{ORDERS_URL}/{order['id']}/pay-intent", headers=headers)
            client.get(f"{ORDERS_URL}/{order['id']}/pay-status", headers=headers)
        return product, order, buyer, seller, headers

    @pytest.fixture()
    def bundle(
        self, school_fixtures, user_factory, category_fixtures, product_factory,
        make_auth_header,
    ):
        return (school_fixtures, user_factory, category_fixtures, product_factory, make_auth_header)

    def test_complete_success_marks_sold(
        self, client, db_create_all, bundle
    ):
        product, order, buyer, _, headers = self._prepare(client, bundle, status="paid")
        res = client.post(f"{ORDERS_URL}/{order['id']}/complete", headers=headers)
        assert res.status_code == 200
        assert res.headers["Cache-Control"] == "private, no-store"
        data = res.get_json()["data"]
        assert data["status"] == "completed"
        # v2.3：订单响应不再输出实时商品状态（sold 由库态断言）
        assert data["product"]["snapshot_state"] == "available"
        assert [entry["to_status"] for entry in data["timeline"]] == [
            "pending_payment", "paid", "completed",
        ]
        db.session.expire_all()
        sold_product = db.session.get(Product, product.id)
        assert sold_product.status == "sold" and sold_product.sold_at is not None
        assert db.session.get(Order, order["id"]).completed_at is not None

    def test_complete_pending_9003_message(
        self, client, db_create_all, bundle
    ):
        _, order, _, _, headers = self._prepare(client, bundle, status="pending_payment")
        res = client.post(f"{ORDERS_URL}/{order['id']}/complete", headers=headers)
        assert (res.status_code, res.get_json()["code"]) == (409, 9003)
        assert res.get_json()["message"] == "订单当前不可操作，请稍后刷新重试"

    def test_complete_twice_9003(self, client, db_create_all, bundle):
        _, order, _, _, headers = self._prepare(client, bundle, status="paid")
        client.post(f"{ORDERS_URL}/{order['id']}/complete", headers=headers)
        res = client.post(f"{ORDERS_URL}/{order['id']}/complete", headers=headers)
        assert (res.status_code, res.get_json()["code"]) == (409, 9003)

    def test_complete_seller_forbidden_404(self, client, db_create_all, bundle):
        _, order, _, seller, _ = self._prepare(client, bundle, status="paid")
        res = client.post(
            f"{ORDERS_URL}/{order['id']}/complete",
            headers=bundle[-1](seller["id"]),
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)

    def test_cancel_pending_restocks(
        self, client, db_create_all, bundle
    ):
        product, order, _, _, headers = self._prepare(client, bundle, status="pending_payment")
        res = client.post(f"{ORDERS_URL}/{order['id']}/cancel", headers=headers)
        assert res.status_code == 200
        assert res.headers["Cache-Control"] == "private, no-store"
        data = res.get_json()["data"]
        assert data["status"] == "cancelled"
        assert data["viewer_role"] == "buyer"
        assert data["payment"] is None  # 未支付取消无支付记录语义
        db.session.expire_all()
        assert db.session.get(Product, product.id).status == "on_sale"
        logs = db.session.query(OrderStatusLog).filter_by(order_id=order["id"]).all()
        edges = {(log.from_status, log.to_status) for log in logs}
        assert ("pending_payment", "cancelled") in edges

    def test_cancel_paid_refunds_payment(
        self, client, db_create_all, bundle
    ):
        """已支付协商取消：支付记录置 refunded + 商品回架（画像不回滚属 b3 备案）。"""
        product, order, _, _, headers = self._prepare(client, bundle, status="paid")
        res = client.post(f"{ORDERS_URL}/{order['id']}/cancel", headers=headers)
        assert res.status_code == 200
        data = res.get_json()["data"]
        assert data["status"] == "cancelled"
        assert data["payment"]["status"] == "refunded"
        db.session.expire_all()
        assert db.session.get(Product, product.id).status == "on_sale"

    @pytest.mark.parametrize("final_status", ["completed", "cancelled"])
    def test_cancel_terminal_states_9003(
        self, final_status, client, db_create_all, bundle
    ):
        _, order, _, _, headers = self._prepare(client, bundle, status="paid")
        if final_status == "completed":
            client.post(f"{ORDERS_URL}/{order['id']}/complete", headers=headers)
        else:
            client.post(f"{ORDERS_URL}/{order['id']}/cancel", headers=headers)
        res = client.post(f"{ORDERS_URL}/{order['id']}/cancel", headers=headers)
        assert (res.status_code, res.get_json()["code"]) == (409, 9003)
        assert res.get_json()["message"] == "订单当前不可操作，请稍后刷新重试"

    def test_cancel_by_seller_404(self, client, db_create_all, bundle):
        _, order, _, seller, _ = self._prepare(client, bundle, status="pending_payment")
        res = client.post(
            f"{ORDERS_URL}/{order['id']}/cancel",
            headers=bundle[-1](seller["id"]),
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)


class TestOrderListAndDetail:
    def test_list_bought_and_sold_roles(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header,
    ):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        p1 = product_factory(seller, category_fixtures.items[0].id, price="10.00")
        p2 = product_factory(seller, category_fixtures.items[1].id, price="20.00")
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        headers = make_auth_header(buyer["id"])
        for p in (p1, p2):
            client.post(ORDERS_URL, headers=headers, json=_buy_payload(p))
        response = client.get(
            ORDERS_URL, headers=headers, query_string={"role": "bought"}
        )
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "private, no-store"
        bought = response.get_json()["data"]
        assert bought["total"] == 2
        # created_at 倒序：后下的单在前（同秒内以 id 兜底）
        assert [i["amount"] for i in bought["items"]] == [20.0, 10.0]
        sold = client.get(
            ORDERS_URL, headers=make_auth_header(seller["id"]),
            query_string={"role": "sold"},
        ).get_json()["data"]
        assert sold["total"] == 2
        # 默认 role=bought
        default = client.get(ORDERS_URL, headers=headers).get_json()["data"]
        assert default["total"] == 2

    def test_list_status_filter_and_pagination(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header,
    ):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        p1 = product_factory(seller, category_fixtures.items[0].id)
        p2 = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        headers = make_auth_header(buyer["id"])
        for p in (p1, p2):
            client.post(ORDERS_URL, headers=headers, json=_buy_payload(p))
        client.post(f"{ORDERS_URL}/1/pay-intent", headers=headers)
        client.get(f"{ORDERS_URL}/1/pay-status", headers=headers)
        paid_only = client.get(
            ORDERS_URL, headers=headers, query_string={"status": "paid", "page_size": 1}
        ).get_json()["data"]
        assert paid_only["total"] == 1 and paid_only["pages"] == 1
        assert paid_only["items"][0]["status"] == "paid"

    def test_list_invalid_role_and_status_9001(
        self, client, db_create_all, school_fixtures, user_factory, make_auth_header,
    ):
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        res = client.get(
            ORDERS_URL, headers=make_auth_header(buyer["id"]), query_string={"role": "all"}
        )
        assert (res.status_code, res.get_json()["code"]) == (422, 9001)
        assert res.headers["Cache-Control"] == "private, no-store"
        res = client.get(
            ORDERS_URL, headers=make_auth_header(buyer["id"]), query_string={"status": "done"}
        )
        assert (res.status_code, res.get_json()["code"]) == (422, 9001)

    def test_list_admin_9003(
        self, client, db_create_all, school_fixtures, user_factory, make_auth_header,
    ):
        res = client.get(
            ORDERS_URL, headers=make_auth_header(_admin(user_factory, school_fixtures)["id"])
        )
        assert (res.status_code, res.get_json()["code"]) == (409, 9003)
        assert res.get_json()["message"] == "管理员无交易能力，不能查看订单"

    def test_detail_buyer_seller_third_party(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header,
    ):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        third = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        order = client.post(
            ORDERS_URL, headers=make_auth_header(buyer["id"]),
            json=_buy_payload(product),
        ).get_json()["data"]
        for viewer, expected in ((buyer["id"], 200), (seller["id"], 200), (third["id"], 404)):
            res = client.get(
                f"{ORDERS_URL}/{order['id']}", headers=make_auth_header(viewer)
            )
            assert res.status_code == expected
            assert res.headers["Cache-Control"] == "private, no-store"
            if expected != 200:
                assert res.get_json()["code"] == 9002
        detail = client.get(
            f"{ORDERS_URL}/{order['id']}", headers=make_auth_header(buyer["id"])
        ).get_json()["data"]
        # v2.3：快照投影（不含商品 ID/实时状态）；operator 不含实时身份
        assert detail["product"]["snapshot_state"] == "available"
        assert detail["product"]["title"] == product.title
        assert "id" not in detail["product"]
        assert detail["timeline"][0]["operator"] == {"label": "操作方不可确定"}

    def test_detail_nonexistent_404(
        self, client, db_create_all, school_fixtures, user_factory, make_auth_header,
    ):
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        res = client.get(f"{ORDERS_URL}/424242", headers=make_auth_header(buyer["id"]))
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)

    def test_detail_admin_9003(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header,
    ):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        order = client.post(
            ORDERS_URL, headers=make_auth_header(buyer["id"]),
            json=_buy_payload(product),
        ).get_json()["data"]
        res = client.get(
            f"{ORDERS_URL}/{order['id']}",
            headers=make_auth_header(_admin(user_factory, school_fixtures)["id"]),
        )
        assert (res.status_code, res.get_json()["code"]) == (409, 9003)

    def test_detail_deleted_product_snapshot_null(
        self, client, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, make_auth_header,
    ):
        """v2.3：快照与商品实时状态解耦——商品 deleted 不影响已保存快照
        （available 的 title/condition/cover 按下单版本保留，不回填不置空）。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        order = client.post(
            ORDERS_URL, headers=make_auth_header(buyer["id"]),
            json=_buy_payload(product),
        ).get_json()["data"]
        client.post(f"{ORDERS_URL}/{order['id']}/cancel", headers=make_auth_header(buyer["id"]))
        db.session.expire_all()
        deleted = db.session.get(Product, product.id)
        deleted.status = "deleted"
        db.session.commit()
        detail = client.get(
            f"{ORDERS_URL}/{order['id']}", headers=make_auth_header(buyer["id"])
        ).get_json()["data"]
        assert detail["product"]["snapshot_state"] == "available"
        assert detail["product"]["title"] == product.title


class TestPayStatusInterleavedAdvance:
    """B-1（T1 阻断）交错等价用例：双独立会话模拟并发轮询不重复推进。

    全局 conftest 为单连接内存库，表达不了并发窗口（审查 D1），故本类
    自带文件型 SQLite + 两个独立 Session（夹具仅本模块，不动全局）。
    交错时序与审查实证脚本同款：请求 A 加载 pending 快照 → 请求 B 完整
    推进并提交 → 请求 A 持旧快照续行——修复前 A 仍推进成功（第二条
    (pending_payment, paid) 流水 + 第二次 ORDER_PAID，审查动态验证 #5）；
    修复后 A 在订单条件更新处 rowcount=0 → 回滚回读复核终态：paid 幂等
    直返；变体二（B-2）B 改走真实 cancel，A 须转串行同款 9003，不得对
    cancelled 订单错报 paid。

    （夹具显式请求 ``fake_redis``：B 推进/取消路径的
    ``product_service.invalidate_detail_cache`` 触达 Redis，与 conftest
    「全用例隔离真实 Redis」惯例对齐，S-5。）
    """

    @staticmethod
    def _seed_pending_order(session) -> tuple[int, int]:
        """造一笔待支付订单（pending 支付 + 创建流水），返回 (order_id, buyer_id)。"""
        from decimal import Decimal

        from src.model import Campus, Category, School

        school = School(name="竞态大学", multi_campus=False, status="enabled")
        campus = Campus(school=school, name="主校区", status="enabled")
        category = Category(name="竞态分类", sort_order=1, status="enabled")
        seller = User(
            username="race_seller",
            student_no="2026race0001",
            password_hash="x" * 60,
            email="race_seller@example.edu.cn",
            nickname="卖家甲",
            display_name="卖家甲",
            school=school,
            campus=campus,
            auth_status="approved",
        )
        buyer = User(
            username="race_buyer",
            student_no="2026race0002",
            password_hash="x" * 60,
            email="race_buyer@example.edu.cn",
            nickname="买家乙",
            display_name="买家乙",
            school=school,
            campus=campus,
            auth_status="approved",
        )
        session.add_all([school, campus, category, seller, buyer])
        session.flush()  # 先落 school/campus/用户主键，供商品与订单的裸 FK 列取值
        product = Product(
            seller=seller,
            school_id=school.id,
            campus_id=campus.id,
            category=category,
            title="竞态交错商品",
            description="B-1 交错等价用例造数",
            price=Decimal("66.00"),
            condition="excellent",
            status="trading",
        )
        order = Order(
            order_no="ORD20260101235959000001",
            product=product,
            seller=seller,
            buyer=buyer,
            school_id=school.id,
            amount=Decimal("66.00"),
            status="pending_payment",
        )
        session.add_all([product, order])
        session.flush()
        session.add(
            OrderStatusLog(
                order_id=order.id,
                from_status=None,
                to_status="pending_payment",
                operator=buyer,
                note="创建订单，锁定商品",
            )
        )
        session.add(
            Payment(
                order_id=order.id,
                channel="wechat",
                status="pending",
                transaction_no="PAY20260101235959000001",
            )
        )
        session.commit()
        return order.id, buyer.id

    def test_interleaved_sessions_advance_exactly_once(
        self, app, monkeypatch, tmp_path, fake_redis
    ):
        """交错时序下恰一次推进：一条 (pending_payment, paid) 流水 + 一次 ORDER_PAID。"""
        from types import SimpleNamespace

        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from src.services import events

        emitted: list[str] = []

        def _record_emit(name, *args) -> None:
            emitted.append(name)

        from src.model import db as real_db  # 锁定 select 复用真实模型注册表

        engine = create_engine(f"sqlite:///{tmp_path / 'b1_race.sqlite3'}")
        db.metadata.create_all(engine)
        request_a = sessionmaker(bind=engine)()
        request_b = sessionmaker(bind=engine)()
        try:
            with app.app_context():
                order_id, buyer_id = self._seed_pending_order(request_a)
                # 请求 A：先加载 pending 快照（并发轮询的先到请求）
                order_a = request_a.get(Order, order_id)
                assert order_a.status == "pending_payment"
                assert order_a.payment.status == "pending"
                user_a = request_a.get(User, buyer_id)

                # 请求 B：另一独立会话完整推进并提交（真实 service 代码）
                monkeypatch.setattr(
                    order_service, "db", SimpleNamespace(session=request_b, select=real_db.select)
                )
                monkeypatch.setattr(
                    order_service,
                    "events",
                    SimpleNamespace(emit=_record_emit, ORDER_PAID=events.ORDER_PAID),
                )
                payload_b = order_service.pay_status(
                    request_b.get(User, buyer_id), order_id
                )
                assert payload_b["status"] == "paid"

                # 请求 A：持旧快照续行——修复前在此重复推进（B-1 阻断点）
                monkeypatch.setattr(
                    order_service, "db", SimpleNamespace(session=request_a, select=real_db.select)
                )
                payload_a = order_service.pay_status(user_a, order_id)

                # 1) 两请求响应均为 paid，且指向同一笔支付（载荷全等）
                assert payload_a["status"] == "paid"
                assert payload_a == payload_b

                # 2) 订单终态 paid、paid_at 落库
                request_a.expire_all()
                final = request_a.get(Order, order_id)
                assert final.status == "paid"
                assert final.paid_at is not None

                # 3) 支付记录恰 1 条且 paid
                payments = request_a.query(Payment).all()
                assert len(payments) == 1
                assert payments[0].status == "paid"
                assert payments[0].paid_at is not None

                # 4) (pending_payment, paid) 流水恰 1 条（总流水恰 2 条）
                edges = [
                    (log.from_status, log.to_status)
                    for log in request_a.query(OrderStatusLog).order_by(
                        OrderStatusLog.id
                    )
                ]
                assert edges.count(("pending_payment", "paid")) == 1
                assert edges == [(None, "pending_payment"), ("pending_payment", "paid")]

                # 5) ORDER_PAID 恰发射 1 次（A 的幂等直返路径不 emit）
                assert emitted.count(events.ORDER_PAID) == 1
        finally:
            request_a.close()
            request_b.close()
            engine.dispose()

    def test_interleaved_cancel_winner_returns_9003(
        self, app, monkeypatch, tmp_path, fake_redis
    ):
        """B-2：并发赢家是 cancel 时，A 的回退分支复核终态转 9003。

        时序同款交错：A 加载 pending 快照 → B 调真实 cancel 完整提交
        （pending→cancelled）→ A 持旧快照续行 pay_status——条件更新
        rowcount=0，回滚回读后终态非 paid，须转串行同款 9003；修复前
        该分支无条件直返，对 cancelled 订单错报 status=paid（且
        paid_at=null 违反契约非空定义）。
        """
        from types import SimpleNamespace

        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from src.services import events

        emitted: list[str] = []

        def _record_emit(name, *args) -> None:
            emitted.append(name)

        from src.model import db as real_db  # 锁定 select 复用真实模型注册表

        engine = create_engine(f"sqlite:///{tmp_path / 'b2_race.sqlite3'}")
        db.metadata.create_all(engine)
        request_a = sessionmaker(bind=engine)()
        request_b = sessionmaker(bind=engine)()
        try:
            with app.app_context():
                order_id, buyer_id = self._seed_pending_order(request_a)
                # 请求 A：先加载 pending 快照（并发轮询的先到请求）
                order_a = request_a.get(Order, order_id)
                assert order_a.status == "pending_payment"
                user_a = request_a.get(User, buyer_id)

                # 请求 B：另一独立会话真实取消并提交（pending→cancelled）
                monkeypatch.setattr(
                    order_service, "db", SimpleNamespace(session=request_b, select=real_db.select)
                )
                monkeypatch.setattr(
                    order_service,
                    "events",
                    SimpleNamespace(
                        emit=_record_emit,
                        ORDER_PAID=events.ORDER_PAID,
                        PRODUCT_STATUS_CHANGED=events.PRODUCT_STATUS_CHANGED,
                    ),
                )
                order_service.cancel(request_b.get(User, buyer_id), order_id)

                # 请求 A：持旧快照续行——rowcount=0 回退分支复核终态转
                # 9003（B-2 阻断点），不得对 cancelled 订单错报 paid。
                monkeypatch.setattr(
                    order_service, "db", SimpleNamespace(session=request_a, select=real_db.select)
                )
                with pytest.raises(ApiError) as exc_info:
                    order_service.pay_status(user_a, order_id)
                assert (exc_info.value.error.code, exc_info.value.message) == (
                    9003,
                    "订单当前不可操作，请稍后刷新重试",
                )

                # 1) 订单终态 cancelled（库态无污染）
                request_a.expire_all()
                final = request_a.get(Order, order_id)
                assert final.status == "cancelled"

                # 2) 支付记录仍恰 1 条且 pending（未被推进，也未走退款分叉）
                payments = request_a.query(Payment).all()
                assert len(payments) == 1
                assert payments[0].status == "pending"
                assert payments[0].paid_at is None

                # 3) 流水总边恰 2 条：创建 + 取消，无 paid 边
                edges = [
                    (log.from_status, log.to_status)
                    for log in request_a.query(OrderStatusLog).order_by(
                        OrderStatusLog.id
                    )
                ]
                assert edges == [
                    (None, "pending_payment"),
                    ("pending_payment", "cancelled"),
                ]

                # 4) ORDER_PAID 零发射（仅 cancel 侧 PRODUCT_STATUS_CHANGED）
                assert emitted.count(events.ORDER_PAID) == 0
        finally:
            request_a.close()
            request_b.close()
            engine.dispose()


@pytest.fixture()
def r7_order(
    client, db_create_all, school_fixtures, user_factory, category_fixtures,
    product_factory, make_auth_header, app, monkeypatch, wired_events,
):
    """test_client 经原路由串接下单/支付/处置；非真实TCP，外部沿用autouse桩。"""
    from pathlib import Path
    from types import SimpleNamespace

    from sqlalchemy import event

    from src.model import AdminLog, OrderCover
    from src.services import events

    seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
    buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
    admin = user_factory(role="admin")
    product = product_factory(seller, category_fixtures.items[0].id)
    headers = make_auth_header(buyer["id"])
    admin_headers = make_auth_header(admin["id"])
    response = client.post(ORDERS_URL, headers=headers, json=_buy_payload(product))
    assert response.status_code == 200
    original = response.get_json()["data"]
    oid, pid = original["id"], product.id
    cover = db.session.query(OrderCover).filter_by(order_id=oid).one()
    cover_row = tuple(getattr(cover, c.name) for c in OrderCover.__table__.columns)
    cover_path = Path(app.config["UPLOAD_DIR"]) / cover.storage_key
    cover_bytes = cover_path.read_bytes()
    observed = []
    commits = []
    session = db.session()
    after_commit = commits.append  # 保留同一回调对象供 teardown 精确注销
    event.listen(session, "after_commit", after_commit)
    original_emit = events.emit

    def emit(name, *args):
        # 透明观测，不移除或替换任何原消费者；固定标量防后续ORM变更污染证据。
        if name == events.PRODUCT_STATUS_CHANGED:
            observed.append((name, args[0].id, args[1], args[0].status, len(commits)))
        elif name == events.ORDER_PAID:
            observed.append((name, args[0].id, args[0].status, len(commits)))
        original_emit(name, *args)

    monkeypatch.setattr(events, "emit", emit)

    def action(name, *, who=None):
        method = client.get if name == "pay-status" else client.post
        return method(f"{ORDERS_URL}/{oid}/{name}", headers=who or headers)

    def moderate(name):
        result = client.post(
            f"/api/admin/products/{pid}/takedown", headers=admin_headers,
            json={"action": name, "reason": "R7 isolated regression"},
        )
        assert result.status_code == 200
        return result.get_json()["data"]

    def state():
        # 全列快照检查零业务写入（含时间戳/支付流水/原始日志/封面引用）。
        db.session.expire_all()
        return tuple(
            tuple(tuple(row) for row in db.session.execute(db.select(model.__table__)))
            for model in (Order, Payment, Product, OrderStatusLog, AdminLog, OrderCover)
        )

    def assert_snapshot():
        detail = client.get(f"{ORDERS_URL}/{oid}", headers=headers)
        assert detail.status_code == 200
        assert detail.get_json()["data"]["product"] == original["product"]
        current = db.session.query(OrderCover).filter_by(order_id=oid).one()
        assert tuple(getattr(current, c.name) for c in OrderCover.__table__.columns) == cover_row
        assert cover_path.read_bytes() == cover_bytes

    yield SimpleNamespace(
        oid=oid, pid=pid, buyer=buyer, seller=seller, headers=headers,
        action=action, moderate=moderate, state=state, assert_snapshot=assert_snapshot,
        observed=observed, commits=commits,
    )
    event.remove(session, "after_commit", after_commit)


@pytest.mark.parametrize("status", ["off_sale", "on_sale", "sold", "deleted"])
def test_r7_complete_product_update_conflict_fixed_message(r7_order, status):
    """新增授权：仅钉住complete商品条件UPDATE0的完整固定文案及整批回滚。"""
    case = r7_order
    assert case.action("pay-intent").status_code == 200
    assert case.action("pay-status").status_code == 200
    db.session.get(Product, case.pid).status = status
    db.session.commit()
    before, events_before = case.state(), list(case.observed)
    _r7_unavailable(case.action("complete"))
    assert case.state() == before
    assert case.observed == events_before
    case.assert_snapshot()


def _r7_unavailable(response):
    assert response.status_code == 409
    assert response.get_json() == {
        "code": 9003, "message": "订单当前不可操作，请稍后刷新重试", "data": None,
    }


@pytest.mark.parametrize(
    ("action", "has_payment"),
    [("pay-intent", False), ("pay-intent", True), ("pay-status", True)],
)
def test_r7_force_off_freezes_pending_then_restore_recovers(r7_order, action, has_payment):
    case = r7_order
    if has_payment:
        assert case.action("pay-intent").status_code == 200
    assert db.session.get(Order, case.oid).status == "pending_payment"
    assert db.session.query(Payment).count() == int(has_payment)
    assert case.moderate("force_off")["status"] == "off_sale"
    before = case.state()
    events_before, commits_before = list(case.observed), len(case.commits)
    _r7_unavailable(case.action(action))
    assert case.state() == before
    assert case.observed == events_before  # 尤其禁止 ORDER_PAID
    assert len(case.commits) == commits_before
    case.assert_snapshot()
    assert case.moderate("restore")["status"] == "trading"
    assert case.action("pay-intent").status_code == 200
    assert case.action("pay-status").status_code == 200
    assert case.action("complete").status_code == 200
    case.assert_snapshot()


def test_r7_paid_poll_stays_idempotent_during_force_off(r7_order):
    case = r7_order
    assert case.action("pay-intent").status_code == 200
    paid = case.action("pay-status")
    assert paid.status_code == 200
    case.moderate("force_off")
    before, events_before = case.state(), list(case.observed)
    assert case.action("pay-status").get_json() == paid.get_json()
    _r7_unavailable(case.action("pay-intent"))
    assert case.state() == before
    assert case.observed == events_before
    assert case.moderate("restore")["status"] == "trading"
    assert case.action("complete").status_code == 200
    case.assert_snapshot()


@pytest.mark.parametrize("paid", [False, True])
@pytest.mark.parametrize("forced_off", [False, True])
def test_r7_cancel_restock_or_disposition_exemption(r7_order, paid, forced_off):
    from src.services import events

    case = r7_order
    assert case.action("pay-intent").status_code == 200
    if paid:
        assert case.action("pay-status").status_code == 200
    if forced_off:
        case.moderate("force_off")
    previous_events = len(case.observed)
    previous_commits = len(case.commits)
    previous_logs = db.session.query(OrderStatusLog).count()
    result = case.action("cancel")
    assert result.status_code == 200
    assert result.get_json()["data"]["status"] == "cancelled"
    db.session.expire_all()
    product = db.session.get(Product, case.pid)
    assert (product.status, product.forced_off) == (
        "off_sale" if forced_off else "on_sale", forced_off,
    )
    assert db.session.query(Payment).one().status == ("refunded" if paid else "pending")
    assert db.session.query(OrderStatusLog).count() == previous_logs + 1
    log = db.session.query(OrderStatusLog).order_by(OrderStatusLog.id.desc()).first()
    assert (log.from_status, log.to_status) == (
        "paid" if paid else "pending_payment", "cancelled",
    )
    assert log.note == (
        ("协商取消，支付退款，" if paid else "买家取消订单，")
        + ("商品保持下架" if forced_off else "商品重新上架")
    )
    assert case.observed[previous_events:] == [(
        events.PRODUCT_STATUS_CHANGED, case.pid,
        "off_sale" if forced_off else "trading",
        "off_sale" if forced_off else "on_sale", previous_commits + 1,
    )]  # 原签名，恰一次，且在取消 commit 后；处置态绝不伪称回架
    before, events_before = case.state(), list(case.observed)
    _r7_unavailable(case.action("cancel"))
    assert case.state() == before
    assert case.observed == events_before
    if forced_off:
        assert case.moderate("restore")["status"] == "on_sale"
        assert db.session.get(Order, case.oid).status == "cancelled"
    case.assert_snapshot()


@pytest.mark.parametrize("paid", [False, True])
@pytest.mark.parametrize(
    ("status", "forced_off"),
    [("off_sale", False), ("on_sale", False), ("sold", False),
     ("deleted", False), ("unknown", False), ("trading", True)],
)
def test_r7_cancel_other_product_states_rollback(r7_order, paid, status, forced_off):
    """只有真实off_sale+forced_off豁免，不照抄超时的任意非trading放行。"""
    case = r7_order
    assert case.action("pay-intent").status_code == 200
    if paid:
        assert case.action("pay-status").status_code == 200
    product = db.session.get(Product, case.pid)
    product.status, product.forced_off = status, forced_off
    db.session.commit()
    before, events_before = case.state(), list(case.observed)
    _r7_unavailable(case.action("cancel"))
    assert case.state() == before  # 包括paid退款/取消日志全回滚
    assert case.observed == events_before


def test_r7_cancel_product_school_mismatch_must_not_restock(r7_order, school_fixtures):
    case = r7_order
    db.session.get(Product, case.pid).school_id = school_fixtures.single.id
    db.session.commit()
    before, events_before = case.state(), list(case.observed)
    _r7_unavailable(case.action("cancel"))
    assert case.state() == before
    assert case.observed == events_before


@pytest.mark.parametrize("action", ["pay-intent", "pay-status", "cancel"])
@pytest.mark.parametrize(
    "denial", ["self_unverified", "seller_unverified", "seller_moved", "other"],
)
def test_r7_disposition_does_not_relax_authorization(
    r7_order, action, denial, school_fixtures, user_factory, make_auth_header,
):
    case = r7_order
    assert case.action("pay-intent").status_code == 200
    case.moderate("force_off")
    headers = case.headers
    if denial == "self_unverified":
        db.session.get(User, case.buyer["id"]).auth_status = "unverified"
    elif denial == "seller_unverified":
        db.session.get(User, case.seller["id"]).auth_status = "unverified"
    elif denial == "seller_moved":
        db.session.get(User, case.seller["id"]).school_id = school_fixtures.single.id
    else:
        outsider = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        headers = make_auth_header(outsider["id"])
    db.session.commit()
    before, events_before = case.state(), list(case.observed)
    response = case.action(action, who=headers)
    if denial == "self_unverified":
        assert (response.status_code, response.get_json()["code"]) == (403, 1004)
    elif denial == "other":
        assert (response.status_code, response.get_json()["code"]) == (404, 9002)
    else:
        _r7_unavailable(response)
    assert case.state() == before
    assert case.observed == events_before
