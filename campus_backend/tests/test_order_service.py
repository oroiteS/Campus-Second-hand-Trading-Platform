"""订单域测试（b3be）：创建校验链 / AC-10 锁与条件更新双保险 / 状态机全边 /
取消分叉 / 支付幂等与严格前置 / 防探测与准入 / 列表与详情。"""

import pytest

from src.common.errors import ApiError
from src.model import Order, OrderStatusLog, Payment, Product, User, db
from src.services import order_service
from tests.test_products import _verified

ORDERS_URL = "/api/orders"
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
            json={"product_id": product.id, "deal_place": "北门", "buyer_remark": "周末"},
        )
        assert res.status_code == 200
        data = res.get_json()["data"]
        assert data["status"] == "pending_payment"
        assert data["amount"] == 199.0
        assert data["order_no"].startswith("ORD") and len(data["order_no"]) == 3 + 14 + 6
        assert data["product"]["status"] == "trading"  # 快照实时关联（绕过可见性矩阵）
        assert data["product"]["id"] == product.id
        assert data["buyer"]["id"] == buyer["id"] and data["seller"]["id"] == seller["id"]
        assert len(data["timeline"]) == 1
        assert data["timeline"][0]["from_status"] is None
        assert data["timeline"][0]["to_status"] == "pending_payment"
        assert data["timeline"][0]["note"] == "创建订单，锁定商品"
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
            json={"product_id": product.id},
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
            json={"product_id": product.id},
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
            json={"product_id": product.id},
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
            json={"product_id": product.id},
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
            json={"product_id": product.id},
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
            json={"product_id": product.id},
        )
        assert (res.status_code, res.get_json()["code"]) == (409, 9003)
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
            json={"product_id": product.id},
        )
        assert (res.status_code, res.get_json()["code"]) == (403, 1004)
        res = client.post(ORDERS_URL, json={"product_id": product.id})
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
            json={"product_id": product.id},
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
            json={"product_id": product.id},
        )
        second = client.post(
            ORDERS_URL, headers=make_auth_header(buyer_b["id"]),
            json={"product_id": product.id},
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
        order_service.create(buyer_obj, {"product_id": product.id})
        assert fake_redis.get(f"lock:product:{product.id}") is None  # commit 后释放

        product2 = product_factory(seller, category_fixtures.items[0].id)
        # 首条流水写入即炸：异常路径锁必须释放（try/finally）
        def _boom(*args, **kwargs):
            raise RuntimeError("boom")

        monkeypatch.setattr(order_service, "_write_log", _boom)
        with pytest.raises(RuntimeError):
            order_service.create(buyer_obj, {"product_id": product2.id})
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
            json={"product_id": product.id},
        ).get_json()["data"]
        res = client.post(
            f"{ORDERS_URL}/{order['id']}/pay-intent",
            headers=make_auth_header(buyer["id"]),
        )
        assert res.status_code == 200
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
            json={"product_id": product.id},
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
            json={"product_id": product.id},
        ).get_json()["data"]
        url = f"{ORDERS_URL}/{order['id']}/pay-intent"
        client.post(url, headers=make_auth_header(buyer["id"]))
        client.get(f"{ORDERS_URL}/{order['id']}/pay-status", headers=make_auth_header(buyer["id"]))
        res = client.post(url, headers=make_auth_header(buyer["id"]))
        assert (res.status_code, res.get_json()["code"]) == (409, 9003)
        assert "已支付" in res.get_json()["message"]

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
            json={"product_id": product.id},
        ).get_json()["data"]
        res = client.get(
            f"{ORDERS_URL}/{order['id']}/pay-status", headers=make_auth_header(buyer["id"])
        )
        assert (res.status_code, res.get_json()["code"]) == (409, 9003)
        assert res.get_json()["message"] == "请先发起支付"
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
            json={"product_id": product.id},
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
        assert first.headers["Cache-Control"] == "no-store"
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
            json={"product_id": product.id},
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
            json={"product_id": product.id},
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
            ORDERS_URL, headers=headers, json={"product_id": product.id}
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
        data = res.get_json()["data"]
        assert data["status"] == "completed"
        assert data["product"]["status"] == "sold"  # 订单语境快照：sold 可见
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
        assert res.get_json()["message"] == "订单当前状态为待支付，确认完成前须先完成支付"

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
        data = res.get_json()["data"]
        assert data["status"] == "cancelled"
        assert data["product"]["status"] == "on_sale"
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
        assert data["product"]["status"] == "on_sale"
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
        assert "无法" in res.get_json()["message"]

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
            client.post(ORDERS_URL, headers=headers, json={"product_id": p.id})
        bought = client.get(
            ORDERS_URL, headers=headers, query_string={"role": "bought"}
        ).get_json()["data"]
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
            client.post(ORDERS_URL, headers=headers, json={"product_id": p.id})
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
            json={"product_id": product.id},
        ).get_json()["data"]
        for viewer, expected in ((buyer["id"], 200), (seller["id"], 200), (third["id"], 404)):
            res = client.get(
                f"{ORDERS_URL}/{order['id']}", headers=make_auth_header(viewer)
            )
            assert res.status_code == expected
            if expected != 200:
                assert res.get_json()["code"] == 9002
        detail = client.get(
            f"{ORDERS_URL}/{order['id']}", headers=make_auth_header(buyer["id"])
        ).get_json()["data"]
        assert detail["product"]["id"] == product.id  # trading 态订单语境可见
        assert detail["timeline"][0]["operator"]["id"] == buyer["id"]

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
            json={"product_id": product.id},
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
        """决策点 15：deleted 商品在订单语境 product: null（绕过可见性矩阵）。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        order = client.post(
            ORDERS_URL, headers=make_auth_header(buyer["id"]),
            json={"product_id": product.id},
        ).get_json()["data"]
        client.post(f"{ORDERS_URL}/{order['id']}/cancel", headers=make_auth_header(buyer["id"]))
        db.session.expire_all()
        deleted = db.session.get(Product, product.id)
        deleted.status = "deleted"
        db.session.commit()
        detail = client.get(
            f"{ORDERS_URL}/{order['id']}", headers=make_auth_header(buyer["id"])
        ).get_json()["data"]
        assert detail["product"] is None
