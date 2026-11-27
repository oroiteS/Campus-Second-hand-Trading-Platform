import uuid
from datetime import timedelta
from flask import Blueprint, request
from utils.times import utcnow
from extensions import db
from models import Order, Product, User, EscrowFlow, Dispute
from middlewares.auth import jwt_required, cert_required, get_current_user
from services.credit_service import apply_delta
from services.notification_service import notify
from services import audit_service
from utils.errors import (ERR_NOT_FOUND, ERR_FORBIDDEN, ERR_PRODUCT_ALREADY_ORDERED, ERR_INVALID_STATE,
                          ERR_VALIDATION, ERR_ALREADY_HANDLED)
from utils.response import success
from schemas import OrderCreateSchema, RefundApplySchema, RefundDecideSchema, DisputeCreateSchema

bp = Blueprint("orders", __name__, url_prefix="/api/v1/orders")

ACTIVE_STATUS = ("待支付", "待发货", "待收货", "退款中")


def _gen_order_no():
    return f"O{uuid.uuid4().hex[:12].upper()}"


def _get_order_or_403(order_no, user, require=None):
    order = Order.query.filter_by(order_no=order_no).first()
    if order is None:
        raise ERR_NOT_FOUND("订单不存在")
    if user.id not in (order.buyer_id, order.seller_id):
        raise ERR_FORBIDDEN("无权访问该订单")
    if require and user.id != require:
        raise ERR_FORBIDDEN("无权执行该操作")
    return order


@bp.post("")
@cert_required()
def create():
    user = get_current_user()
    data = OrderCreateSchema().load(request.get_json())
    product = Product.query.get(data["product_id"])
    if product is None or product.status != "在售":
        raise ERR_INVALID_STATE("商品不可下单")
    if product.seller_id == user.id:
        raise ERR_VALIDATION({"product_id": "不能购买自己发布的商品"})
    seller = User.query.get(product.seller_id)
    if seller.credit_level == "待提升":
        from utils.errors import ERR_CREDIT_BLOCKED
        raise ERR_CREDIT_BLOCKED()

    result = Product.query.filter_by(id=product.id, status="在售").update({"status": "已下单"})
    if result == 0:
        raise ERR_PRODUCT_ALREADY_ORDERED()

    active = Order.query.filter(Order.product_id == product.id, Order.status.in_(ACTIVE_STATUS)).first()
    if active:
        product.status = "在售"
        db.session.commit()
        raise ERR_PRODUCT_ALREADY_ORDERED()

    order = Order(
        order_no=_gen_order_no(),
        product_id=product.id,
        buyer_id=user.id,
        seller_id=product.seller_id,
        amount=product.price,
        status="待支付",
        escrow_status="未托管",
    )
    db.session.add(order)
    db.session.commit()
    notify(product.seller_id, "order", "新订单", f"您的商品「{product.title}」已被下单，等待买家支付")
    return success({"order": order.to_summary()}, 201)


@bp.post("/<order_no>/pay")
@jwt_required()
def pay(order_no):
    user = get_current_user()
    order = _get_order_or_403(order_no, user, require=order.buyer_id)
    if order.status != "待支付":
        raise ERR_INVALID_STATE("订单状态不允许支付")
    db.session.add(EscrowFlow(order_id=order.id, action="支付托管", amount=order.amount,
                              from_status="未托管", to_status="已托管", operator_id=user.id))
    order.status = "待发货"
    order.escrow_status = "已托管"
    order.paid_at = utcnow()
    order.auto_confirm_at = None
    db.session.commit()
    product = Product.query.get(order.product_id)
    notify(order.seller_id, "order", "买家已支付", f"订单 {order.order_no} 货款已托管，请尽快发货")
    return success({"order_no": order.order_no, "status": order.status, "escrow_status": order.escrow_status})


@bp.post("/<order_no>/ship")
@jwt_required()
def ship(order_no):
    user = get_current_user()
    order = _get_order_or_403(order_no, user, require=order.seller_id)
    if order.status != "待发货":
        raise ERR_INVALID_STATE("订单状态不允许发货")
    order.status = "待收货"
    order.shipped_at = utcnow()
    order.auto_confirm_at = utcnow() + timedelta(days=10)
    db.session.commit()
    notify(order.buyer_id, "order", "卖家已发货", f"订单 {order.order_no} 已发货，请确认收货")
    return success({"status": order.status})


@bp.post("/<order_no>/confirm")
@jwt_required()
def confirm(order_no):
    user = get_current_user()
    order = _get_order_or_403(order_no, user, require=order.buyer_id)
    if order.status != "待收货":
        raise ERR_INVALID_STATE("订单状态不允许确认收货")
    old = order.escrow_status
    db.session.add(EscrowFlow(order_id=order.id, action="确认结算", amount=order.amount,
                              from_status=old, to_status="已结算", operator_id=user.id))
    order.status = "已完成"
    order.escrow_status = "已结算"
    order.confirmed_at = utcnow()
    product = Product.query.get(order.product_id)
    if product:
        product.status = "已售出"
        product.sold_at = utcnow()
    apply_delta(order.buyer_id, 5, "trade_complete", "order", order.id)
    apply_delta(order.seller_id, 5, "trade_complete", "order", order.id)
    db.session.commit()
    notify(order.seller_id, "order", "货款已到账", f"订单 {order.order_no} 已确认收货，货款已结算")
    return success({"status": order.status, "escrow_status": order.escrow_status,
                    "seller_credit_delta": 5, "buyer_credit_delta": 5})


@bp.post("/<order_no>/cancel")
@jwt_required()
def cancel(order_no):
    user = get_current_user()
    order = _get_order_or_403(order_no, user, require=order.buyer_id)
    if order.status not in ("待支付", "待发货"):
        raise ERR_INVALID_STATE("订单当前状态不可取消")
    from_status = order.escrow_status
    if order.escrow_status == "已托管":
        db.session.add(EscrowFlow(order_id=order.id, action="退款退回", amount=order.amount,
                                  from_status="已托管", to_status="已退回", operator_id=user.id))
        order.escrow_status = "已退回"
    else:
        db.session.add(EscrowFlow(order_id=order.id, action="订单取消", amount=order.amount,
                                  from_status=from_status, to_status="未托管", operator_id=user.id))
    order.status = "已取消"
    order.closed_at = utcnow()
    product = Product.query.get(order.product_id)
    if product and product.status == "已下单":
        product.status = "在售"
    db.session.commit()
    return success({"status": order.status, "escrow_status": order.escrow_status})


@bp.post("/<order_no>/refund/apply")
@jwt_required()
def refund_apply(order_no):
    user = get_current_user()
    order = _get_order_or_403(order_no, user, require=order.buyer_id)
    if order.status not in ("待发货", "待收货"):
        raise ERR_INVALID_STATE("订单当前状态不可申请退款")
    data = RefundApplySchema().load(request.get_json())
    order.refund_reason = data["reason"]
    order.status = "退款中"
    db.session.commit()
    notify(order.seller_id, "order", "买家申请退款", f"订单 {order.order_no} 买家申请退款：{data['reason']}")
    return success({"status": order.status})


@bp.post("/<order_no>/refund/decide")
@jwt_required()
def refund_decide(order_no):
    user = get_current_user()
    order = _get_order_or_403(order_no, user, require=order.seller_id)
    if order.status != "退款中":
        raise ERR_INVALID_STATE("订单当前状态不可处理退款")
    data = RefundDecideSchema().load(request.get_json())
    if data["approve"]:
        db.session.add(EscrowFlow(order_id=order.id, action="退款退回", amount=order.amount,
                                  from_status="已托管", to_status="已退回", operator_id=user.id))
        order.status = "已退款"
        order.escrow_status = "已退回"
        order.closed_at = utcnow()
        product = Product.query.get(order.product_id)
        if product and product.status == "已下单":
            product.status = "在售"
        db.session.commit()
        notify(order.buyer_id, "order", "退款成功", f"订单 {order.order_no} 已退款")
        return success({"status": order.status})
    notify(order.buyer_id, "order", "退款被拒绝", f"订单 {order.order_no} 退款申请被卖家拒绝")
    return success({"status": order.status})


@bp.post("/<order_no>/dispute")
@jwt_required()
def dispute(order_no):
    user = get_current_user()
    order = _get_order_or_403(order_no, user, require=order.buyer_id)
    if order.status not in ("待收货", "已完成"):
        raise ERR_INVALID_STATE("订单当前状态不可发起投诉")
    if order.dispute:
        raise ERR_INVALID_STATE("该订单已有进行中的投诉")
    data = DisputeCreateSchema().load(request.get_json())
    import json
    evidence = json.dumps(data.get("evidence_files") or [], ensure_ascii=False)
    disput = Dispute(order_id=order.id, applicant_id=user.id, reason=data["reason"], evidence=evidence)
    db.session.add(disput)
    order.status = "仲裁中"
    db.session.commit()
    notify(order.seller_id, "dispute", "收到售后投诉", f"订单 {order.order_no} 被申请仲裁")
    return success({"dispute_id": disput.id, "status": "待仲裁"}, 201)


@bp.get("")
@jwt_required()
def list_orders():
    user = get_current_user()
    role = request.args.get("role", "buyer")
    status = request.args.get("status")
    page = request.args.get("page", 1, type=int)
    size = request.args.get("size", 10, type=int)
    q = Order.query.filter(Order.buyer_id == user.id if role == "buyer" else Order.seller_id == user.id)
    if status:
        q = q.filter_by(status=status)
    q = q.order_by(Order.id.desc())
    total = q.count()
    rows = q.offset((page - 1) * size).limit(size).all()
    products = {p.id: p for p in Product.query.filter(Product.id.in_({r.product_id for r in rows})).all()}
    users = {u.id: u for u in User.query.filter(User.id.in_({r.buyer_id for r in rows} | {r.seller_id for r in rows})).all()}
    items = []
    for r in rows:
        p = products.get(r.product_id)
        cp_id = r.seller_id if role == "buyer" else r.buyer_id
        cp = users.get(cp_id)
        items.append(r.to_summary(product=p, counter_party={"id": cp.id, "nickname": cp.nickname, "avatar": cp.avatar_url} if cp else None))
    return success({"items": items, "total": total, "page": page, "size": size})


@bp.get("/<order_no>")
@jwt_required()
def detail(order_no):
    user = get_current_user()
    order = _get_order_or_403(order_no, user)
    product = Product.query.get(order.product_id)
    peer_id = order.seller_id if user.id == order.buyer_id else order.buyer_id
    peer = User.query.get(peer_id)
    flows = EscrowFlow.query.filter_by(order_id=order.id).order_by(EscrowFlow.id).all()
    return success({
        **order.to_summary(product=product, counter_party={"id": peer.id, "nickname": peer.nickname, "avatar": peer.avatar_url}),
        "buyer_id": order.buyer_id,
        "seller_id": order.seller_id,
        "paid_at": order.paid_at.isoformat() if order.paid_at else None,
        "shipped_at": order.shipped_at.isoformat() if order.shipped_at else None,
        "confirmed_at": order.confirmed_at.isoformat() if order.confirmed_at else None,
        "auto_confirm_at": order.auto_confirm_at.isoformat() if order.auto_confirm_at else None,
        "refund_reason": getattr(order, "refund_reason", None),
        "dispute": {"id": order.dispute.id, "status": order.dispute.status, "reason": order.dispute.reason} if order.dispute else None,
        "escrow_flows": [{"action": f.action, "amount": float(f.amount), "from_status": f.from_status,
                          "to_status": f.to_status, "operator_id": f.operator_id,
                          "created_at": f.created_at.isoformat() if f.created_at else None} for f in flows],
    })