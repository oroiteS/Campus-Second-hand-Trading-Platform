"""v2.3 订单投影与五入口专项（A.1/A.2）：精确投影、成员过滤、固定文案、锁序复核。

覆盖：
- OrderSummary 精确七键 / OrderDetail 加且仅加六键、viewer_role 双方视角、
  零对端身份；timeline ``(created_at, id)`` 稳定排序与固定 operator/note；
- 列表按本人 buyer/seller 成员过滤（**不经 scoped_query**：迁校后旧校订单
  仍可读，注释声明由实现承担）；非成员/缺失 404、管理员列表/详情
  「管理员无交易能力，不能查看订单」；
- 旧单 unavailable 三项 null 不回填；OrderReview.product_title 旧单 null；
- 五入口（pay_intent/pay_status/cancel/complete/review）固定 9003 文案逐字
  （管理员/状态冲突/对端不满足/一单一评），本人未认证 403/1004 先序，
  撤证后 cancel 不可成功（§链.8）；
- 系统超时回架分叉（approved 回 on_sale / 未认证保持 off_sale / forced_off
  维持处置）。

真实 MySQL 双事务交错（双方分别先获胜）移交 int5；本文件为 SQLite 语义与
HTTP 面。
"""

import secrets
from decimal import Decimal

import pytest

from src.common.errors import ApiError
from src.model import (
    Order,
    OrderStatusLog,
    Product,
    User,
    cst_now,
    db,
)
from src.services import order_service, review_service
from src.services.order_service import ORDER_ACTION_UNAVAILABLE_MESSAGE
from tests.test_products import _verified

ORDERS_URL = "/api/orders"


def _user(user_id: int) -> User:
    return db.session.get(User, user_id)


@pytest.fixture()
def order_pair(user_factory, school_fixtures):
    seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
    buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
    return seller, buyer


def _create_order(client, product, buyer, headers) -> dict:
    res = client.post(
        ORDERS_URL,
        headers=headers,
        json={"product_id": product.id, "expected_price": float(product.price)},
    )
    assert res.status_code == 200
    return res.get_json()["data"]


def _drive_to_paid(client, order_id, buyer, headers) -> None:
    client.post(f"{ORDERS_URL}/{order_id}/pay-intent", headers=headers)
    res = client.get(f"{ORDERS_URL}/{order_id}/pay-status", headers=headers)
    assert res.status_code == 200


class TestProjectionShape:
    def test_summary_exact_seven_keys_and_viewer_role(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair, fake_redis,
    ):
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        data = _create_order(client, product, buyer, make_auth_header(buyer["id"]))
        # OrderSummary 精确七键（创建响应为 OrderDetail，先验其 summary 子集）
        summary_keys = {"id", "order_no", "status", "amount", "created_at",
                        "viewer_role", "product"}
        assert summary_keys <= set(data)
        assert data["viewer_role"] == "buyer"
        # 卖家视角同单详情 → viewer_role=seller（同快照体裁）
        detail_seller = client.get(
            f"{ORDERS_URL}/{data['id']}", headers=make_auth_header(seller["id"])
        ).get_json()["data"]
        assert detail_seller["viewer_role"] == "seller"
        assert detail_seller["product"] == data["product"]  # 同一快照
        # 零对端稳定身份/主页/商品链接
        assert "buyer" not in data and "seller" not in data
        assert "id" not in data["product"]

    def test_list_membership_filters_and_scoping(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair, fake_redis, user_factory, school_fixtures,
    ):
        """列表按成员（不按当前学校）：买方迁校后旧校订单 bought/sold 仍可见。"""
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        data = _create_order(client, product, buyer, make_auth_header(buyer["id"]))
        # 买方「迁校」（改 school_id 模拟；订单 school 冗余列不动）
        buyer_row = db.session.get(User, buyer["id"])
        buyer_row.school_id = None  # unverified 语义但仅作用域变化面测试
        db.session.commit()
        bought = client.get(
            f"{ORDERS_URL}?role=bought", headers=make_auth_header(buyer["id"])
        ).get_json()["data"]
        assert bought["total"] == 1 and bought["items"][0]["id"] == data["id"]
        sold = client.get(
            f"{ORDERS_URL}?role=sold", headers=make_auth_header(seller["id"])
        ).get_json()["data"]
        assert sold["total"] == 1
        # 详情同样按成员（非成员 404）
        third = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        res = client.get(
            f"{ORDERS_URL}/{data['id']}", headers=make_auth_header(third["id"])
        )
        assert (res.status_code, res.get_json()["code"]) == (404, 9002)

    def test_detail_exact_keys_timeline_order_and_review(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair, fake_redis,
    ):
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        data = _create_order(client, product, buyer, make_auth_header(buyer["id"]))
        _drive_to_paid(client, data["id"], buyer, make_auth_header(buyer["id"]))
        res = client.post(
            f"{ORDERS_URL}/{data['id']}/complete", headers=make_auth_header(buyer["id"])
        )
        assert res.status_code == 200
        detail = res.get_json()["data"]
        assert set(detail) == {
            "id", "order_no", "status", "amount", "created_at", "viewer_role",
            "product", "deal_place", "buyer_remark", "pay_deadline",
            "timeline", "payment", "review",
        }
        # timeline (pending→paid→completed) 全部固定 operator/note
        assert [t["to_status"] for t in detail["timeline"]] == [
            "pending_payment", "paid", "completed",
        ]
        for entry in detail["timeline"]:
            assert set(entry) == {
                "from_status", "to_status", "operator", "note", "created_at",
            }
            assert entry["operator"] == {"label": "操作方不可确定"}
            assert entry["note"] == "订单状态已更新"
        # payment 概要四键；review 为 null（未评价）
        assert set(detail["payment"]) == {
            "channel", "status", "transaction_no", "paid_at",
        }
        assert detail["review"] is None

    def test_review_payload_shape_via_create(
        self, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory, fake_redis,
    ):
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        order = order_service.create(
            _user(buyer["id"]), {"product_id": product.id}, Decimal(product.price)
        )
        order_service.pay_intent(_user(buyer["id"]), order.id, None)
        order_service.pay_status(_user(buyer["id"]), order.id)
        order_service.complete(_user(buyer["id"]), order.id)
        item = review_service.create(_user(buyer["id"]), order.id, {"rating": 5})
        assert set(item) == {
            "id", "order_id", "rating", "content", "reviewer",
            "created_at", "product_title",
        }
        assert item["reviewer"] == {"label": "买家"}
        assert item["product_title"] == order.snapshot_title
        # 详情 review 与评价创建响应同型
        detail = order_service.detail_payload(
            db.session.get(Order, order.id), buyer["id"]
        )
        assert detail["review"] == item

    def test_legacy_order_unavailable_projection(
        self, client, db_create_all, category_fixtures, school_fixtures, user_factory,
        make_auth_header, order_pair, product_factory,
    ):
        """旧单（迁移前存量，快照列默认 unavailable）：三项 null 不回填。"""
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        order = Order(
            order_no="ORDLEGACY00000000000001",
            product_id=product.id,
            seller_id=seller["id"],
            buyer_id=buyer["id"],
            school_id=product.school_id,
            amount=Decimal("50.00"),
            status="pending_payment",
            snapshot_state="unavailable",  # 显式旧单（模型默认即此值）
        )
        db.session.add(order)
        db.session.commit()
        detail = client.get(
            f"{ORDERS_URL}/{order.id}", headers=make_auth_header(buyer["id"])
        ).get_json()["data"]
        assert detail["product"] == {
            "snapshot_state": "unavailable",
            "title": None,
            "condition": None,
            "cover": None,
        }
        # 驱动旧单到 completed 后评价：OrderReview.product_title 仍 null
        # （不读当前商品标题，仅订单快照——旧单快照列为 null）
        product.status = "trading"  # 旧单造数未经下单条件更新，补 trading 语义
        db.session.commit()
        order_service.pay_intent(_user(buyer["id"]), order.id, None)
        order_service.pay_status(_user(buyer["id"]), order.id)
        order_service.complete(_user(buyer["id"]), order.id)
        review_service.create(_user(buyer["id"]), order.id, {"rating": 3})
        db.session.expire_all()
        detail = order_service.detail_payload(
            db.session.get(Order, order.id), buyer["id"]
        )
        assert detail["review"]["product_title"] is None

    def test_admin_list_detail_messages(
        self, client, db_create_all, category_fixtures, product_factory,
        make_auth_header, order_pair, user_factory, school_fixtures,
    ):
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        data = _create_order(client, product, buyer, make_auth_header(buyer["id"]))
        admin = _verified(
            user_factory, school_fixtures.multi, school_fixtures.east,
            role="admin", username="projadmin",
        )
        res = client.get(ORDERS_URL, headers=make_auth_header(admin["id"]))
        assert (res.status_code, res.get_json()["code"]) == (409, 9003)
        assert res.get_json()["message"] == "管理员无交易能力，不能查看订单"
        res = client.get(
            f"{ORDERS_URL}/{data['id']}", headers=make_auth_header(admin["id"])
        )
        assert res.get_json()["message"] == "管理员无交易能力，不能查看订单"


class TestFiveEntryFixedMessage:
    """五入口 409/9003 固定文案逐字（管理员/业务冲突/撤证后禁写）。"""

    FIXED = ORDER_ACTION_UNAVAILABLE_MESSAGE
    _ENTRIES = ("pay-intent", "pay-status", "cancel", "complete", "review")

    def _prepare(self, client, db_create_all, category_fixtures, product_factory,
                 order_pair, make_auth_header, *, pay=False, complete=False):
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        data = _create_order(client, product, buyer, make_auth_header(buyer["id"]))
        headers = make_auth_header(buyer["id"])
        if pay:
            _drive_to_paid(client, data["id"], buyer, headers)
        if complete:
            res = client.post(
                f"{ORDERS_URL}/{data['id']}/complete", headers=headers
            )
            assert res.status_code == 200
        return data, seller, buyer, headers

    def test_admin_hits_all_five_entries_fixed_message(
        self, client, db_create_all, category_fixtures, product_factory,
        order_pair, make_auth_header, user_factory, school_fixtures,
    ):
        data, _, _, _ = self._prepare(
            client, db_create_all, category_fixtures, product_factory, order_pair,
            make_auth_header,
        )
        admin = _verified(
            user_factory, school_fixtures.multi, school_fixtures.east,
            role="admin", username="fiveadmin",
        )
        headers = make_auth_header(admin["id"])
        assert client.post(
            f"{ORDERS_URL}/{data['id']}/pay-intent", headers=headers
        ).get_json()["message"] == self.FIXED
        assert client.get(
            f"{ORDERS_URL}/{data['id']}/pay-status", headers=headers
        ).get_json()["message"] == self.FIXED
        for action in ("cancel", "complete", "review"):
            res = client.post(
                f"{ORDERS_URL}/{data['id']}/{action}",
                headers=headers, json={"rating": 5},
            )
            assert (res.status_code, res.get_json()["code"]) == (409, 9003)
            assert res.get_json()["message"] == self.FIXED

    def test_status_conflicts_fixed_message(
        self, client, db_create_all, category_fixtures, product_factory,
        order_pair, make_auth_header,
    ):
        data, _, buyer, headers = self._prepare(
            client, db_create_all, category_fixtures, product_factory, order_pair,
            make_auth_header,
        )
        # pending：complete 9003（先支付前置，固定文案）
        assert client.post(
            f"{ORDERS_URL}/{data['id']}/complete", headers=headers
        ).get_json()["message"] == self.FIXED
        # pending：pay-status 无支付记录（未发起支付属状态冲突）固定文案
        assert client.get(
            f"{ORDERS_URL}/{data['id']}/pay-status", headers=headers
        ).get_json()["message"] == self.FIXED
        assert db.session.query(OrderStatusLog).count() == 1  # 无补建/流转
        # pay 后：pay-intent 重复发起固定文案；cancel pending 分支成功面不变
        client.post(f"{ORDERS_URL}/{data['id']}/pay-intent", headers=headers)
        client.get(f"{ORDERS_URL}/{data['id']}/pay-status", headers=headers)
        assert client.post(
            f"{ORDERS_URL}/{data['id']}/pay-intent", headers=headers
        ).get_json()["message"] == self.FIXED

    def test_review_conflicts_fixed_message_and_window_4001_kept(
        self, client, db_create_all, category_fixtures, product_factory,
        order_pair, make_auth_header,
    ):
        data, seller, buyer, headers = self._prepare(
            client, db_create_all, category_fixtures, product_factory, order_pair,
            make_auth_header, pay=True, complete=True,
        )
        # 未完成订单评价 → 固定文案（另一笔 pending 单）
        pending = product_factory(
            seller, category_fixtures.items[1].id
        )
        other = _create_order(client, pending, buyer, headers)
        assert client.post(
            f"{ORDERS_URL}/{other['id']}/review",
            headers=headers, json={"rating": 5},
        ).get_json()["message"] == self.FIXED
        # 窗口 4001 独立码保留（非 9003 面）
        from datetime import timedelta

        from src.model import as_cst

        completed = db.session.get(Order, data["id"])
        completed.completed_at = as_cst(cst_now()) - timedelta(days=31)
        db.session.commit()
        res = client.post(
            f"{ORDERS_URL}/{data['id']}/review",
            headers=headers, json={"rating": 5},
        )
        assert (res.status_code, res.get_json()["code"]) == (409, 4001)
        # 重置窗口后正常评价；重复评价固定文案
        completed.completed_at = as_cst(cst_now())
        db.session.commit()
        assert client.post(
            f"{ORDERS_URL}/{data['id']}/review",
            headers=headers, json={"rating": 5},
        ).status_code == 200
        assert client.post(
            f"{ORDERS_URL}/{data['id']}/review",
            headers=headers, json={"rating": 4},
        ).get_json()["message"] == self.FIXED

    def test_unverified_self_blocked_1004_and_peer_9003(
        self, db_create_all, category_fixtures, product_factory, order_pair,
        fake_redis,
    ):
        """锁内复核：本人未认证 403/1004（先序）；对端未认证 → 固定 9003。"""
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        order = order_service.create(
            _user(buyer["id"]), {"product_id": product.id}, Decimal(product.price)
        )
        # 本人被撤证（绕过装饰器直调 service 层——锁内复核收口）
        me = db.session.get(User, buyer["id"])
        me.auth_status = "unverified"
        db.session.commit()
        with pytest.raises(ApiError) as self_err:
            order_service.cancel(_user(buyer["id"]), order.id)
        assert (self_err.value.error.code, self_err.value.http_status) == (1004, 403)
        # 对端（卖家）被撤证 → 买家操作固定 9003
        db.session.expire_all()
        me.auth_status = "approved"
        peer = db.session.get(User, seller["id"])
        peer.auth_status = "unverified"
        db.session.commit()
        with pytest.raises(ApiError) as peer_err:
            order_service.cancel(_user(buyer["id"]), order.id)
        assert (peer_err.value.error.code, peer_err.value.message) == (
            9003, self.FIXED,
        )
        db.session.expire_all()
        assert db.session.get(Order, order.id).status == "pending_payment"  # 零写


class TestTimeoutRestockFork:
    """系统超时回架分叉（R7）：approved 回架 / 未认证保持 / forced_off 维持。"""

    def _seed_pending(self, product, buyer_id) -> Order:
        order = Order(
            order_no=f"ORDT{cst_now().strftime('%Y%m%d%H%M%S')}"
            + secrets.token_hex(3).upper(),
            product_id=product.id,
            seller_id=product.seller_id,
            buyer_id=buyer_id,
            school_id=product.school_id,
            amount=product.price,
            status="pending_payment",
        )
        db.session.add(order)
        db.session.commit()
        return order

    def _expire(self, order_id: int) -> None:
        from datetime import timedelta

        from src.model import as_cst

        order = db.session.get(Order, order_id)
        order.created_at = as_cst(cst_now()) - timedelta(minutes=31)
        db.session.commit()

    def test_approved_seller_restocks_on_sale(
        self, db_create_all, category_fixtures, product_factory, order_pair, fake_redis,
    ):
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        order = self._seed_pending(product, buyer["id"])
        # 下单即 trading（条件更新）；手动置回 trading 模拟下单后状态
        product.status = "trading"
        db.session.commit()
        self._expire(order.id)
        assert order_service.close_expired() == 1
        db.session.expire_all()
        assert db.session.get(Product, product.id).status == "on_sale"
        assert db.session.get(Order, order.id).status == "closed"

    def test_unverified_seller_keeps_off_sale(
        self, db_create_all, category_fixtures, product_factory, order_pair, fake_redis,
    ):
        seller, buyer = order_pair
        product = product_factory(seller, category_fixtures.items[0].id)
        order = self._seed_pending(product, buyer["id"])
        product.status = "trading"
        db.session.get(User, seller["id"]).auth_status = "unverified"
        db.session.commit()
        self._expire(order.id)
        assert order_service.close_expired() == 1
        db.session.expire_all()
        assert db.session.get(Product, product.id).status == "off_sale"
        assert db.session.get(Order, order.id).status == "closed"  # 关单不受回架影响

    def test_forced_off_keeps_off_sale(
        self, db_create_all, category_fixtures, product_factory, order_pair, fake_redis,
    ):
        seller, buyer = order_pair
        product = product_factory(
            seller, category_fixtures.items[0].id, forced_off=True
        )
        order = self._seed_pending(product, buyer["id"])
        product.status = "trading"  # 处置冻结前已 trading（force_off trading 场景）
        db.session.commit()
        self._expire(order.id)
        assert order_service.close_expired() == 1
        db.session.expire_all()
        fresh = db.session.get(Product, product.id)
        assert fresh.status == "off_sale" and fresh.forced_off is True  # 维持处置
