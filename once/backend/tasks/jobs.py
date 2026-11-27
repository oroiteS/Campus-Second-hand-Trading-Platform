from datetime import timedelta
from extensions import db
from models import Order, Product
from services.notification_service import notify
from utils import enums
from utils.times import utcnow


def _now():
    return utcnow()


def auto_process(app):
    with app.app_context():
        now = _now()
        _auto_force_ship_remind(now)
        _auto_confirm_receive(now)


def _auto_force_ship_remind(now):
    pending_ship = Order.query.filter(Order.status == "待发货").all()
    for order in pending_ship:
        if not order.paid_at:
            continue
        deadline = order.paid_at + timedelta(hours=48)
        if now >= deadline:
            notify(order.seller_id, "order", "发货超时提醒", "您的订单已超过48小时未发货，请尽快发货，否则买家可申请退款")
            notify(order.buyer_id, "order", "卖家发货超时", "卖家超过48小时未发货，您现在可以申请退款")


def _auto_confirm_receive(now):
    pending_receive = Order.query.filter_by(status="待收货").all()
    from services.credit_service import apply_delta
    for order in pending_receive:
        if not order.auto_confirm_at:
            continue
        if now >= order.auto_confirm_at:
            order.status = "已完成"
            order.escrow_status = "已结算"
            order.confirmed_at = now
            apply_delta(order.buyer_id, -5, "aggressive_fail_confirm", "order", order.id)
            apply_delta(order.seller_id, 5, "trade_complete", "order", order.id)
            product = Product.query.get(order.product_id)
            if product:
                product.status = "已售出"
                product.sold_at = now
            notify(order.buyer_id, "order", "自动确认收货", "订单超时已自动确认收货，货款已结算给卖家")
            notify(order.seller_id, "order", "货款已到账", "订单已自动确认收货，货款已结算到账")
            db.session.commit()