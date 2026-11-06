"""购买画像接线测试（b3be）：ORDER_PAID → purchase 0.55 触发 / 24h 去重 /
下单-取消-超时零触发 / 评价零触发 / 协商取消不回滚（决策点 12 备案）。

事件链路走 ``wired_events``（register_all 真实接线 + fake_mongo/fake_embedding
桩），断言风格与 b2be2 既有测试一致。
"""

from decimal import Decimal

from src.model import OrderStatusLog, User, db
from src.services import events, order_service, review_service
from tests.test_products import _verified


def _user(user_id: int):
    return db.session.get(User, user_id)


def _order_and_pay(seller, buyer, product):
    """造数：下单 → pay-intent → pay-status（触发 ORDER_PAID）。"""
    buyer_obj = _user(buyer["id"])
    order = order_service.create(buyer_obj, {"product_id": product.id}, Decimal(product.price))
    order_service.pay_intent(buyer_obj, order.id, None)
    order_service.pay_status(buyer_obj, order.id)
    return order


class TestPurchaseProfileWiring:
    def test_pay_status_triggers_purchase_055(
        self, app, wired_events, fake_mongo, fake_chroma, fake_embedding, db_create_all,
        school_fixtures, user_factory, category_fixtures, product_factory,
    ):
        """支付成功（pay-status 推进）→ 流水 action=purchase w=0.55 + 画像更新。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        _order_and_pay(seller, buyer, product)

        behaviors = fake_mongo["user_behaviors"].docs
        assert len(behaviors) == 1
        assert behaviors[0]["action"] == "purchase"
        assert behaviors[0]["weight"] == 0.55
        assert behaviors[0]["source"] == "order"
        assert behaviors[0]["user_id"] == buyer["id"]
        assert behaviors[0]["product_id"] == product.id
        profile = fake_mongo["user_profiles"].find_one({"user_id": buyer["id"]})
        assert profile is not None
        assert profile["behavior_count"] == 1
        # L2 归一化（AC-08）：模长 1
        norm = sum(v * v for v in profile["vector"]) ** 0.5
        assert abs(norm - 1.0) < 1e-9
        _ = seller

    def test_pay_status_idempotent_no_duplicate_behavior(
        self, app, wired_events, fake_mongo, fake_chroma, fake_embedding, db_create_all,
        school_fixtures, user_factory, category_fixtures, product_factory,
    ):
        """pay-status 幂等复访：不重复 emit → 不重复流水/画像计数。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        buyer_obj = _user(buyer["id"])
        order = order_service.create(buyer_obj, {"product_id": product.id}, Decimal(product.price))
        order_service.pay_intent(buyer_obj, order.id, None)
        order_service.pay_status(buyer_obj, order.id)
        order_service.pay_status(buyer_obj, order.id)  # 幂等复访
        assert len(fake_mongo["user_behaviors"].docs) == 1
        assert (
            fake_mongo["user_profiles"].find_one({"user_id": buyer["id"]})[
                "behavior_count"
            ]
            == 1
        )

    def test_reemit_same_order_dedup_keeps_profile_count(
        self, app, wired_events, fake_mongo, fake_chroma, fake_embedding, db_create_all,
        school_fixtures, user_factory, category_fixtures, product_factory,
    ):
        """24h 去重沿用 (user_id, product_id, action)：重放 ORDER_PAID 流水照记、
        画像计数不增。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        buyer_obj = _user(buyer["id"])
        order = order_service.create(buyer_obj, {"product_id": product.id}, Decimal(product.price))
        order_service.pay_intent(buyer_obj, order.id, None)
        order_service.pay_status(buyer_obj, order.id)
        db.session.expire_all()
        events.emit(events.ORDER_PAID, db.session.get(type(order), order.id), product)
        assert len(fake_mongo["user_behaviors"].docs) == 2  # 流水无条件记录
        assert (
            fake_mongo["user_profiles"].find_one({"user_id": buyer["id"]})[
                "behavior_count"
            ]
            == 1
        )

    def test_create_cancel_close_never_trigger_purchase(
        self, app, wired_events, fake_mongo, fake_chroma, fake_embedding, db_create_all,
        school_fixtures, user_factory, category_fixtures, product_factory,
    ):
        """下单 / 取消 / 超时关闭均不触发画像（仅支付时点，决策点 12）。"""
        from datetime import timedelta

        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        buyer_obj = _user(buyer["id"])
        p1 = product_factory(seller, category_fixtures.items[0].id)
        order = order_service.create(buyer_obj, {"product_id": p1.id}, Decimal(p1.price))
        order_service.cancel(buyer_obj, order.id)  # 下单 + 取消：零触发
        p2 = product_factory(seller, category_fixtures.items[1].id)
        expired = order_service.create(buyer_obj, {"product_id": p2.id}, Decimal(p2.price))
        order_service.close_expired(now=expired.created_at + timedelta(minutes=31))
        assert fake_mongo["user_behaviors"].docs == []
        assert fake_mongo["user_profiles"].find_one({"user_id": buyer["id"]}) is None

    def test_review_create_never_triggers_behavior(
        self, app, wired_events, fake_mongo, fake_chroma, fake_embedding, db_create_all,
        school_fixtures, user_factory, category_fixtures, product_factory,
    ):
        """评价零触发（画像只在支付时点）：真实评价后流水无新增、画像维持原状。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        buyer_obj = _user(buyer["id"])
        order = order_service.create(buyer_obj, {"product_id": product.id}, Decimal(product.price))
        order_service.pay_intent(buyer_obj, order.id, None)
        order_service.pay_status(buyer_obj, order.id)
        order_service.complete(buyer_obj, order.id)
        review_service.create(buyer_obj, order.id, {"rating": 5, "content": "好评"})
        assert len(fake_mongo["user_behaviors"].docs) == 1  # 仅支付那笔，评价零新增
        profile = fake_mongo["user_profiles"].find_one({"user_id": buyer["id"]})
        assert profile is not None and profile["behavior_count"] == 1  # 维持支付后原状

    def test_negotiated_cancel_keeps_profile(
        self, app, wired_events, fake_mongo, fake_chroma, fake_embedding, db_create_all,
        school_fixtures, user_factory, category_fixtures, product_factory,
    ):
        """已支付协商取消：画像不回滚（决策点 12 已知取舍），且无新流水。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        buyer_obj = _user(buyer["id"])
        order = order_service.create(buyer_obj, {"product_id": product.id}, Decimal(product.price))
        order_service.pay_intent(buyer_obj, order.id, None)
        order_service.pay_status(buyer_obj, order.id)
        order_service.cancel(buyer_obj, order.id)
        assert len(fake_mongo["user_behaviors"].docs) == 1  # 仅支付那笔
        profile = fake_mongo["user_profiles"].find_one({"user_id": buyer["id"]})
        assert profile is not None and profile["behavior_count"] == 1

    def test_order_paid_subscribed_via_register_all(
        self, wired_events,
    ):
        """接线存在性：ORDER_PAID 有订阅者（register_all 幂等接线后可达）。"""
        assert events.ORDER_PAID in events._HANDLERS
        assert events._HANDLERS[events.ORDER_PAID]  # 非空

    def test_transition_log_written_on_pay(
        self, app, wired_events, fake_mongo, fake_chroma, fake_embedding, db_create_all,
        school_fixtures, user_factory, category_fixtures, product_factory,
    ):
        """事件时点后置 commit：订阅者读到的订单已持久化为 paid。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        order = _order_and_pay(seller, buyer, product)
        db.session.expire_all()
        logs = db.session.query(OrderStatusLog).filter_by(order_id=order.id).all()
        assert [(log.from_status, log.to_status) for log in logs] == [
            (None, "pending_payment"),
            ("pending_payment", "paid"),
        ]
