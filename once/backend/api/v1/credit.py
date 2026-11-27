from datetime import timedelta
from flask import Blueprint, request
from extensions import db
from models import Order, User, Review
from middlewares.auth import jwt_required, get_current_user
from services.credit_service import apply_delta
from utils.errors import ERR_NOT_FOUND, ERR_FORBIDDEN, ERR_INVALID_STATE, ERR_EVALUATION_EXPIRED
from utils.response import success
from schemas import ReviewCreateSchema
from utils.times import utcnow

bp = Blueprint("credit", __name__, url_prefix="/api/v1/credit")


@bp.post("/orders/<order_no>/review")
@jwt_required()
def review(order_no):
    user = get_current_user()
    order = Order.query.filter_by(order_no=order_no).first()
    if order is None:
        raise ERR_NOT_FOUND("订单不存在")
    if user.id not in (order.buyer_id, order.seller_id):
        raise ERR_FORBIDDEN("仅订单双方可评价")
    if order.status != "已完成":
        raise ERR_INVALID_STATE("订单未完成，无法评价")
    if not order.confirmed_at:
        raise ERR_INVALID_STATE("订单未确认收货")
    if utcnow() > order.confirmed_at + timedelta(days=15):
        raise ERR_EVALUATION_EXPIRED()
    data = ReviewCreateSchema().load(request.get_json())
    if data["target_user_id"] not in (order.buyer_id, order.seller_id) or data["target_user_id"] == user.id:
        raise ERR_FORBIDDEN("评价对象无效")
    existing = Review.query.filter_by(order_id=order.id, reviewer_id=user.id).first()
    if existing:
        raise ERR_INVALID_STATE("您已评价过该订单")
    rv = Review(order_id=order.id, reviewer_id=user.id, reviewee_id=data["target_user_id"],
                score=data["score"], content=data.get("content"))
    db.session.add(rv)
    db.session.flush()
    delta = 0
    if data["score"] >= 4:
        delta = 2
    elif data["score"] <= 2:
        delta = -5
    if delta:
        apply_delta(data["target_user_id"], delta, "review" if data["score"] >= 4 else "bad_review", "review", rv.id)
    db.session.commit()
    return success({"review_id": rv.id, "credit_delta": {str(data["target_user_id"]): delta}}, 201)