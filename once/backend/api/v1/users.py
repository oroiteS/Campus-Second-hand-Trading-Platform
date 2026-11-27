from datetime import datetime, timezone
from flask import Blueprint, request, jsonify
from extensions import db
from models import User, Certification
from middlewares.auth import jwt_required, get_current_user
from schemas import ProfileUpdateSchema
from utils.errors import ERR_FORBIDDEN, ERR_NOT_FOUND, ERR_VALIDATION, BizError
from utils.response import success
from services.campus_auth_service import campus_auth
from utils import enums

bp = Blueprint("users", __name__, url_prefix="/api/v1/users")


@bp.get("/me")
@jwt_required()
def me():
    user = get_current_user()
    return success(user.to_profile())


@bp.put("/me")
@jwt_required()
def update_me():
    user = get_current_user()
    schema = ProfileUpdateSchema()
    data = schema.load(request.get_json())
    for field in ("nickname", "avatar_url", "contact"):
        if field in data:
            setattr(user, field, data[field])
    db.session.commit()
    return success(user.to_profile())


@bp.post("/me/certification")
@jwt_required()
def submit_certification():
    user = get_current_user()
    payload = request.get_json() or {}
    campus_no = payload.get("campus_no") or user.campus_no
    campus_name = payload.get("campus_name") or user.campus_name
    real_name = payload.get("real_name") or user.real_name

    if user.cert_status == "已认证":
        raise BizError("ALREADY_CERTIFIED", "您已完成认证", 409)
    dup = User.query.filter(User.campus_no == campus_no, User.id != user.id, User.cert_status == "已认证").first()
    if dup:
        raise BizError("CERT_DUPLICATE", "该学号已被其他账号认证", 409)
    result = campus_auth.verify(campus_no, campus_name, real_name)
    cert = Certification.query.filter_by(user_id=user.id).order_by(Certification.id.desc()).first()
    status = "已认证" if result["ok"] else "未通过"
    if cert:
        cert.campus_no = campus_no
        cert.campus_name = campus_name
        cert.real_name = real_name
        cert.status = "审核中" if result["ok"] else "驳回"
        cert.reject_reason = result.get("reason")
        cert.verified_by = "mock_campus"
    else:
        db.session.add(Certification(user_id=user.id, campus_no=campus_no, campus_name=campus_name,
                                     real_name=real_name, status="审核中", verified_by="mock_campus"))
    user.cert_status = status
    user.campus_no = campus_no
    user.campus_name = campus_name
    user.real_name = real_name
    db.session.commit()
    return success({"result": "审核中" if result["ok"] else "未通过", "cert_status": status}, 202)


@bp.get("/<int:user_id>")
def public_profile(user_id):
    from models import Review, Order
    user = User.query.get(user_id)
    if user is None:
        raise ERR_NOT_FOUND("用户不存在")
    sell_count = Order.query.filter_by(seller_id=user_id, status="已完成").count()
    buy_count = Order.query.filter_by(buyer_id=user_id, status="已完成").count()
    reviews = Review.query.filter_by(reviewee_id=user_id, status="正常").all()
    avg = round(sum(r.score for r in reviews) / len(reviews), 1) if reviews else None
    return success({
        "id": user.id,
        "nickname": user.nickname,
        "avatar": user.avatar_url,
        "credit_level": user.credit_level,
        "credit_score": user.credit_score,
        "cert_status": user.cert_status,
        "trade_stats": {"sell_count": sell_count, "buy_count": buy_count, "avg_rating": avg, "review_count": len(reviews)},
    })


@bp.get("/me/credit/records")
@jwt_required()
def credit_records():
    from models import CreditRecord
    user = get_current_user()
    page = request.args.get("page", 1, type=int)
    size = request.args.get("size", 20, type=int)
    q = CreditRecord.query.filter_by(user_id=user.id).order_by(CreditRecord.id.desc())
    total = q.count()
    items = q.offset((page - 1) * size).limit(size).all()
    return success({
        "items": [{"delta": r.delta, "reason": r.reason, "ref_type": r.ref_type, "ref_id": r.ref_id,
                   "created_at": r.created_at.isoformat() if r.created_at else None} for r in items],
        "total": total, "page": page, "size": size,
    })


@bp.get("/<int:user_id>/reviews")
def user_reviews(user_id):
    from models import Review
    page = request.args.get("page", 1, type=int)
    size = request.args.get("size", 20, type=int)
    q = Review.query.filter_by(reviewee_id=user_id, status="正常").order_by(Review.id.desc())
    total = q.count()
    items = q.offset((page - 1) * size).limit(size).all()
    reviewers = {r.id: r for r in User.query.filter(User.id.in_({i.reviewer_id for i in items})).all()}
    return success({
        "items": [{"score": r.score, "content": r.content,
                   "reviewer": {"id": r.reviewer_id, "nickname": reviewers[r.reviewer_id].nickname if r.reviewer_id in reviewers else "用户"},
                   "created_at": r.created_at.isoformat() if r.created_at else None} for r in items],
        "avg_score": round(sum(r.score for r in items) / len(items), 1) if items else None,
        "total": total, "page": page, "size": size,
    })