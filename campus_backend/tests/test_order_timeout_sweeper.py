"""支付超时扫描测试（b3be）：扫描窗口 / 开关 / 重复关闭防御 / cancel 竞态。

窗口判定注入虚拟时钟（``close_expired(now=...)``），不 sleep 真实时间
（审查重点 9 同款纪律）。
"""

from datetime import timedelta
from decimal import Decimal

from src.model import Order, OrderStatusLog, Product, User, db
from src.services import order_service, order_timeout_sweeper
from tests.test_products import _verified


class TestCloseExpired:
    def _make_pending(self, db_create_all, school_fixtures, user_factory,
                      category_fixtures, product_factory):
        """造数：一笔待支付订单（商品随之 trading）。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        product = product_factory(seller, category_fixtures.items[0].id)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        order = order_service.create(
            _user(buyer["id"]), {"product_id": product.id}, Decimal(product.price)
        )
        return seller, buyer, product, order

    def test_within_window_not_closed(
        self, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        """窗口内（deadline 前 1 秒）不关闭。"""
        _, _, product, order = self._make_pending(
            db_create_all, school_fixtures, user_factory, category_fixtures, product_factory
        )
        now = order.created_at + timedelta(minutes=30, seconds=-1)
        assert order_service.close_expired(now=now) == 0
        db.session.expire_all()
        assert db.session.get(Order, order.id).status == "pending_payment"
        assert db.session.get(Product, product.id).status == "trading"

    def test_after_window_closes_and_restocks(
        self, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        """超窗关闭：订单 closed + 商品回 on_sale + 流水 pending→closed。"""
        _, buyer, product, order = self._make_pending(
            db_create_all, school_fixtures, user_factory, category_fixtures, product_factory
        )
        now = order.created_at + timedelta(minutes=30, seconds=1)
        assert order_service.close_expired(now=now) == 1
        db.session.expire_all()
        closed = db.session.get(Order, order.id)
        assert closed.status == "closed"
        assert db.session.get(Product, product.id).status == "on_sale"
        logs = db.session.query(OrderStatusLog).filter_by(order_id=order.id).all()
        assert [(log.from_status, log.to_status) for log in logs] == [
            (None, "pending_payment"),
            ("pending_payment", "closed"),
        ]
        assert logs[-1].note == "支付超时自动关闭"
        _ = buyer

    def test_repeat_close_no_double_processing(
        self, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        """重复关闭防御：第二轮 0 单（不重复回架、不重复写流水）。"""
        _, _, _, order = self._make_pending(
            db_create_all, school_fixtures, user_factory, category_fixtures, product_factory
        )
        now = order.created_at + timedelta(minutes=31)
        assert order_service.close_expired(now=now) == 1
        assert order_service.close_expired(now=now) == 0
        assert db.session.query(OrderStatusLog).filter_by(order_id=order.id).count() == 2

    def test_race_with_cancel_skips_silently(
        self, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        """竞态：线程扫描前订单恰被买家取消 → 跳过不报错、无 closed 流水。"""
        _, buyer, product, order = self._make_pending(
            db_create_all, school_fixtures, user_factory, category_fixtures, product_factory
        )
        order_service.cancel(_user(buyer["id"]), order.id)
        now = order.created_at + timedelta(minutes=31)
        assert order_service.close_expired(now=now) == 0  # 条件更新 0 行跳过
        db.session.expire_all()
        assert db.session.get(Order, order.id).status == "cancelled"
        assert db.session.get(Product, product.id).status == "on_sale"
        assert db.session.query(OrderStatusLog).filter_by(order_id=order.id).count() == 2

    def test_paid_and_completed_not_closed(
        self, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        """窗口只作用于 pending_payment：paid/completed 超窗不关。"""
        seller = _verified(user_factory, school_fixtures.multi, school_fixtures.east)
        buyer = _verified(user_factory, school_fixtures.multi, school_fixtures.west)
        p1 = product_factory(seller, category_fixtures.items[0].id)
        p2 = product_factory(seller, category_fixtures.items[1].id)
        paid = order_service.create(
            _user(buyer["id"]), {"product_id": p1.id}, Decimal(p1.price)
        )
        order_service.pay_intent(_user(buyer["id"]), paid.id, None)
        order_service.pay_status(_user(buyer["id"]), paid.id)
        completed = order_service.create(
            _user(buyer["id"]), {"product_id": p2.id}, Decimal(p2.price)
        )
        order_service.pay_intent(_user(buyer["id"]), completed.id, None)
        order_service.pay_status(_user(buyer["id"]), completed.id)
        order_service.complete(_user(buyer["id"]), completed.id)
        now = completed.created_at + timedelta(minutes=31)
        assert order_service.close_expired(now=now) == 0
        db.session.expire_all()
        assert db.session.get(Order, paid.id).status == "paid"
        assert db.session.get(Order, completed.id).status == "completed"

    def test_sweep_once_runs_in_app_context(
        self, app, db_create_all, school_fixtures, user_factory, category_fixtures,
        product_factory,
    ):
        """sweep_once 独立可调（自建应用上下文；空库返回 0）。"""
        assert order_timeout_sweeper.sweep_once(app) == 0


def _user(user_id: int):
    return db.session.get(User, user_id)
