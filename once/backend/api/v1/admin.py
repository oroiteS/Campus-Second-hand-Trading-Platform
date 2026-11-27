import json
from flask import Blueprint, request
from utils.times import utcnow
from extensions import db
from models import (User, Product, Order, Dispute, AdminLog, Notification, Review, CreditRecord, Message)
from middlewares.auth import admin_required, get_current_user
from services.credit_service import apply_delta
from services import audit_service
from services.notification_service import notify
from utils.errors import ERR_NOT_FOUND, ERR_VALIDATION, ERR_ALREADY_HANDLED, ERR_INVALID_STATE
from utils.response import success

bp = Blueprint("admin", __name__, url_prefix="/api/v1/admin")


@bp.get("/products")
@admin_required()
def products():
    status = request.args.get("status", "待审核")
    page = request.args.get("page", 1, type=int)
    size = request.args.get("size", 10, type=int)
    q = Product.query.filter_by(status=status).order_by(Product.id.asc())
    total = q.count()
    rows = q.offset((page - 1) * size).limit(size).all()
    sellers = {u.id: u for u in User.query.filter(User.id.in_({p.seller_id for p in rows})).all()}
    items = []
    for p in rows:
        s = sellers.get(p.seller_id)
        items.append({
            "id": p.id, "title": p.title, "price": float(p.price), "category": p.category,
            "condition": p.condition, "trade_mode": p.trade_mode, "status": p.status,
            "images": [i.file_key for i in p.images],
            "seller": {"id": p.seller_id, "nickname": s.nickname if s else "", "campus_name": s.campus_name if s else ""},
            "submitted_at": p.created_at.isoformat() if p.created_at else None,
        })
    return success({"items": items, "total": total, "page": page, "size": size})


@bp.post("/products/<int:product_id>/review")
@admin_required()
def review_product(product_id):
    user = get_current_user()
    data = request.get_json() or {}
    decision = data.get("decision")
    if decision not in ("approve", "reject"):
        raise ERR_VALIDATION({"decision": "decision 必须为 approve 或 reject"})
    if decision == "reject" and not data.get("reject_reason"):
        raise ERR_VALIDATION({"reject_reason": "驳回必须填写原因"})
    result = Product.query.filter_by(id=product_id, status="待审核").update({"status": "在售" if decision == "approve" else "已驳回",
                                                          "reject_reason": None if decision == "approve" else data.get("reject_reason"),
                                                          "reviewed_at": utcnow()})
    if result == 0:
        raise ERR_ALREADY_HANDLED()
    product = Product.query.get(product_id)
    if decision == "reject":
        reject_count = Product.query.filter(Product.seller_id == product.seller_id, Product.status == "已驳回").count()
        if reject_count >= 2:
            apply_delta(product.seller_id, -10, "rejected_product_penalty", "product", product.id)
        notify(product.seller_id, "product", "商品被驳回", f"您的商品「{product.title}」被驳回：{data.get('reject_reason')}")
    else:
        notify(product.seller_id, "product", "商品已上架", f"您的商品「{product.title}」已通过审核并上架")
    audit_service.record(user.id, user.nickname, f"product_{decision}", "product", product_id,
                         {"product_id": product_id, "reason": data.get("reject_reason")})
    db.session.commit()
    return success({"status": product.status})


@bp.get("/users")
@admin_required()
def users():
    keyword = request.args.get("keyword")
    status = request.args.get("status")
    page = request.args.get("page", 1, type=int)
    size = request.args.get("size", 10, type=int)
    q = User.query
    if keyword:
        q = q.filter(User.nickname.like(f"%{keyword}%") | User.account.like(f"%{keyword}%"))
    if status:
        q = q.filter_by(account_status=status)
    q = q.order_by(User.id.desc())
    total = q.count()
    rows = q.offset((page - 1) * size).limit(size).all()
    return success({
        "items": [{"id": u.id, "account": u.account, "nickname": u.nickname, "campus_name": u.campus_name,
                   "cert_status": u.cert_status, "account_status": u.account_status,
                   "credit_level": u.credit_level, "credit_score": u.credit_score,
                   "created_at": u.created_at.isoformat() if u.created_at else None} for u in rows],
        "total": total, "page": page, "size": size,
    })


@bp.get("/users/<int:user_id>")
@admin_required()
def user_detail(user_id):
    user = User.query.get(user_id)
    if user is None:
        raise ERR_NOT_FOUND("用户不存在")
    sel = Order.query.filter_by(seller_id=user_id).count()
    buy = Order.query.filter_by(buyer_id=user_id).count()
    reviews = Review.query.filter_by(reviewee_id=user_id).count()

    return success({**user.to_profile(), "trade_stats": {"sell_count": sel, "buy_count": buy, "review_count": reviews}})


@bp.post("/users/<int:user_id>/status")
@admin_required()
def user_status(user_id):
    user = get_current_user()
    data = request.get_json() or {}
    action = data.get("action")
    reason = data.get("reason", "")
    if action not in ("disable", "enable"):
        raise ERR_VALIDATION({"action": "action 必须为 disable 或 enable"})
    if not reason:
        raise ERR_VALIDATION({"reason": "必须填写处置原因"})
    target = User.query.get(user_id)
    if target is None:
        raise ERR_NOT_FOUND("用户不存在")
    new_status = "禁用" if action == "disable" else "正常"
    target.account_status = new_status
    audit_service.record(user.id, user.nickname, f"user_{action}", "user", user_id,
                         {"reason": reason, "to_status": new_status})
    notify(user_id, "system", "账号状态变更", f"您的账号已被{'禁用' if action == 'disable' else '解禁'}：{reason}")
    db.session.commit()
    return success({"status": target.account_status})


@bp.get("/disputes")
@admin_required()
def disputes():
    status = request.args.get("status", "待仲裁")
    page = request.args.get("page", 1, type=int)
    size = request.args.get("size", 10, type=int)
    q = Dispute.query.filter_by(status=status).order_by(Dispute.id.asc())
    total = q.count()
    rows = q.offset((page - 1) * size).limit(size).all()
    orders = {o.id: o for o in Order.query.filter(Order.id.in_({d.order_id for d in rows})).all()}
    applicants = {u.id: u for u in User.query.filter(User.id.in_({d.applicant_id for d in rows})).all()}
    return success({
        "items": [{"id": d.id, "order_no": orders[d.order_id].order_no if d.order_id in orders else None,
                   "reason": d.reason, "status": d.status,
                   "applicant": {"id": d.applicant_id, "nickname": applicants[d.applicant_id].nickname if d.applicant_id in applicants else ""},
                   "created_at": d.created_at.isoformat() if d.created_at else None} for d in rows],
        "total": total, "page": page, "size": size,
    })


@bp.get("/disputes/<int:dispute_id>")
@admin_required()
def dispute_detail(dispute_id):
    d = Dispute.query.get(dispute_id)
    if d is None:
        raise ERR_NOT_FOUND("纠纷不存在")
    order = Order.query.get(d.order_id)
    return success({
        "id": d.id, "order_no": order.order_no if order else None,
        "amount": float(order.amount) if order else None,
        "reason": d.reason, "evidence": json.loads(d.evidence) if d.evidence else [],
        "status": d.status, "verdict": d.verdict, "comment": d.comment,
        "created_at": d.created_at.isoformat() if d.created_at else None,
    })


@bp.post("/disputes/<int:dispute_id>/arbitrate")
@admin_required()
def arbitrate(dispute_id):
    admin = get_current_user()
    data = request.get_json() or {}
    decision = data.get("decision")
    comment = data.get("comment")
    if decision not in ("support_buyer", "support_seller"):
        raise ERR_VALIDATION({"decision": "decision 必须为 support_buyer 或 support_seller"})
    if not comment:
        raise ERR_VALIDATION({"comment": "仲裁意见必填"})
    d = Dispute.query.filter_by(id=dispute_id, status="待仲裁").first()
    if d is None:
        raise ERR_ALREADY_HANDLED()
    order = Order.query.get(d.order_id)
    if order is None:
        raise ERR_NOT_FOUND("订单不存在")

    guilty_id = order.seller_id if decision == "support_buyer" else order.buyer_id
    if decision == "support_buyer":
        order.status = "已退款"
        order.escrow_status = "已退回"
        order.closed_at = utcnow()
    else:
        order.status = "已完成"
        order.escrow_status = "已结算"
        order.confirmed_at = utcnow()
        product = Product.query.get(order.product_id)
        if product:
            product.status = "已售出"
    d.status = "已裁决"
    d.verdict = decision
    d.comment = comment
    d.arbitrator_id = admin.id
    d.resolved_at = utcnow()
    apply_delta(guilty_id, -10, "arbitrate_guilty", "dispute", d.id)
    notify(order.buyer_id, "dispute", "仲裁结果", f"您发起的售后投诉已裁决：{comment}")
    notify(order.seller_id, "dispute", "仲裁结果", f"订单 {order.order_no} 仲裁结果：{comment}")
    audit_service.record(admin.id, admin.nickname, "dispute_arbitrate", "dispute", dispute_id,
                         {"decision": decision, "comment": comment, "order_no": order.order_no})
    db.session.commit()
    return success({"order_final_status": order.status, "escrow_status": order.escrow_status})


@bp.get("/stats")
@admin_required()
def stats():
    from sqlalchemy import func
    start = request.args.get("start_date")
    end = request.args.get("end_date")
    user_total = User.query.count()
    product_total = Product.query.count()
    pending = Product.query.filter_by(status="待审核").count()
    approved = Product.query.filter_by(status="在售").count()
    rejected = Product.query.filter_by(status="已驳回").count()
    order_total = Order.query.count()
    amount_sum = float(db.session.query(func.sum(Order.amount)).scalar() or 0)
    status_breakdown = {}
    for s, c in db.session.query(Order.status, func.count()).group_by(Order.status).all():
        status_breakdown[s] = c
    dispute_total = Dispute.query.count()
    pending_dispute = Dispute.query.filter_by(status="待仲裁").count()
    new_messages = Message.query.count()
    dau = User.query.filter(User.updated_at >= utcnow()).count() if False else User.query.count()
    return success({
        "users": {"total": user_total, "new": 0},
        "products": {"total": product_total, "pending": pending, "approved": approved, "rejected": rejected},
        "orders": {"total": order_total, "amount_sum": amount_sum, "status_breakdown": status_breakdown},
        "disputes": {"total": dispute_total, "pending": pending_dispute},
        "activity": {"dau": dau, "new_messages": new_messages},
    })


@bp.get("/audit-logs")
@admin_required()
def audit_logs():
    page = request.args.get("page", 1, type=int)
    size = request.args.get("size", 20, type=int)
    q = AdminLog.query.order_by(AdminLog.id.desc())
    total = q.count()
    rows = q.offset((page - 1) * size).limit(size).all()
    admins = {u.id: u for u in User.query.filter(User.id.in_({r.admin_id for r in rows})).all()}
    return success({
        "items": [{
            "operator_id": r.admin_id,
            "operator_name": admins[r.admin_id].nickname if r.admin_id in admins else "",
            "action": r.action,
            "target_type": r.target_type,
            "target_id": r.target_id,
            "detail": json.loads(r.detail) if r.detail else {},
            "created_at": r.created_at.isoformat() if r.created_at else None,
        } for r in rows],
        "total": total, "page": page, "size": size,
    })


