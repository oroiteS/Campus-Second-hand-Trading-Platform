from decimal import Decimal
from flask import Blueprint, request
from extensions import db
from models import WantBuy, Offer, User, Conversation
from middlewares.auth import jwt_required, cert_required, get_current_user
from services.sensitive_word_service import sensitive
from utils.errors import ERR_NOT_FOUND, ERR_FORBIDDEN, ERR_INVALID_STATE, ERR_FORBIDDEN_ITEM
from utils.response import success
from schemas import WantBuyCreateSchema, OfferCreateSchema

bp = Blueprint("wantbuys", __name__, url_prefix="/api/v1/wantbuys")


@bp.post("")
@cert_required()
def create():
    user = get_current_user()
    data = WantBuyCreateSchema().load(request.get_json())
    hit = sensitive.check(data["title"] + (data.get("description") or ""), category="wantbuy")
    if hit["blocked"]:
        raise ERR_FORBIDDEN_ITEM("含违禁词：" + ",".join(hit["words"]))
    wb = WantBuy(
        user_id=user.id,
        title=data["title"],
        price_min=data["price_min"],
        price_max=data["price_max"],
        condition=data.get("condition"),
        description=data.get("description"),
        status="进行中",
    )
    db.session.add(wb)
    db.session.commit()
    return success({"id": wb.id, "status": wb.status}, 201)


@bp.get("")
def list_wantbuys():
    status = request.args.get("status", "进行中")
    keyword = request.args.get("keyword")
    page = request.args.get("page", 1, type=int)
    size = request.args.get("size", 12, type=int)
    q = WantBuy.query.filter_by(status=status)
    if keyword:
        q = q.filter(WantBuy.title.like(f"%{keyword}%") | (WantBuy.description.like(f"%{keyword}%") if WantBuy.description else False))
    q = q.order_by(WantBuy.id.desc())
    total = q.count()
    rows = q.offset((page - 1) * size).limit(size).all()
    users = {u.id: u for u in User.query.filter(User.id.in_({w.user_id for w in rows})).all()}
    items = []
    for w in rows:
        u = users.get(w.user_id)
        items.append(w.to_card(publisher={"id": w.user_id, "nickname": u.nickname if u else "", "credit_level": u.credit_level if u else ""}))
    return success({"items": items, "total": total, "page": page, "size": size})


@bp.get("/<int:wantbuy_id>")
def detail(wantbuy_id):
    wb = WantBuy.query.get(wantbuy_id)
    if wb is None:
        raise ERR_NOT_FOUND("求购不存在")
    publisher = User.query.get(wb.user_id)
    my_offer = None
    try:
        from flask_jwt_extended import verify_jwt_in_request, get_jwt_identity
        verify_jwt_in_request(optional=True)
        identity = get_jwt_identity()
        if identity:
            off = Offer.query.filter_by(wantbuy_id=wb.id, seller_id=int(identity)).first()
            if off:
                my_offer = {"id": off.id, "price": float(off.price), "message": off.message, "status": off.status}
    except Exception:
        pass
    offers = Offer.query.filter_by(wantbuy_id=wb.id).order_by(Offer.id.desc()).all()
    sellers = {u.id: u for u in User.query.filter(User.id.in_({o.seller_id for o in offers})).all()}
    return success(dict(
        wb.to_card(publisher={"id": wb.user_id, "nickname": publisher.nickname if publisher else "",
                              "credit_level": publisher.credit_level if publisher else ""}),
        my_offer=my_offer,
        offers=[{
            "id": o.id, "price": float(o.price), "message": o.message, "status": o.status,
            "seller": {"id": o.seller_id, "nickname": (sellers[o.seller_id].nickname if o.seller_id in sellers else ""),
                       "credit_level": (sellers[o.seller_id].credit_level if o.seller_id in sellers else "")},
        } for o in offers],
    ))


@bp.post("/<int:wantbuy_id>/offers")
@cert_required()
def create_offer(wantbuy_id):
    user = get_current_user()
    wb = WantBuy.query.get(wantbuy_id)
    if wb is None:
        raise ERR_NOT_FOUND("求购不存在")
    if wb.status != "进行中":
        raise ERR_INVALID_STATE("该求购已结束")
    if wb.user_id == user.id:
        raise ERR_FORBIDDEN("不能对自己发布的求购报价")
    data = OfferCreateSchema().load(request.get_json())
    offer = Offer.query.filter_by(wantbuy_id=wantbuy_id, seller_id=user.id).first()
    if offer:
        offer.price = data["price"]
        offer.message = data.get("message")
        offer.status = "有效"
        db.session.commit()
        return success({"offer_id": offer.id, "updated": True}, 200)
    offer = Offer(wantbuy_id=wantbuy_id, seller_id=user.id, price=data["price"],
                  message=data.get("message"))
    db.session.add(offer)
    db.session.commit()
    return success({"offer_id": offer.id, "updated": False}, 201)


@bp.put("/<int:wantbuy_id>/offers/<int:offer_id>")
@jwt_required()
def update_offer(wantbuy_id, offer_id):
    user = get_current_user()
    offer = Offer.query.filter_by(id=offer_id, wantbuy_id=wantbuy_id, seller_id=user.id).first()
    if offer is None:
        raise ERR_NOT_FOUND("报价不存在")
    data = OfferCreateSchema().load(request.get_json())
    offer.price = data["price"]
    offer.message = data.get("message")
    db.session.commit()
    return success({"offer_id": offer.id})


@bp.post("/<int:wantbuy_id>/offers/<int:offer_id>/accept")
@jwt_required()
def accept_offer(wantbuy_id, offer_id):
    user = get_current_user()
    wb = WantBuy.query.get(wantbuy_id)
    if wb is None:
        raise ERR_NOT_FOUND("求购不存在")
    if wb.user_id != user.id:
        raise ERR_FORBIDDEN("仅求购者可接受报价")
    if wb.status != "进行中":
        raise ERR_INVALID_STATE("该求购已结束")
    offer = Offer.query.filter_by(id=offer_id, wantbuy_id=wantbuy_id, status="有效").first()
    if offer is None:
        raise ERR_NOT_FOUND("报价不存在")
    offer.status = "已接受"
    wb.status = "已达成"
    Offer.query.filter(Offer.wantbuy_id == wantbuy_id, Offer.id != offer_id).update({"status": "有效"})
    db.session.commit()
    return success({"result": "已达成", "order_draft": {"wantbuy_id": wb.id, "offer_id": offer.id,
                                                        "seller_id": offer.seller_id, "price": float(offer.price)}})


@bp.delete("/<int:wantbuy_id>")
@jwt_required()
def close(wantbuy_id):
    user = get_current_user()
    wb = WantBuy.query.get(wantbuy_id)
    if wb is None:
        raise ERR_NOT_FOUND("求购不存在")
    if wb.user_id != user.id:
        raise ERR_FORBIDDEN("仅求购者可关闭")
    if wb.status != "进行中":
        raise ERR_INVALID_STATE("该求购已结束")
    accepted = Offer.query.filter_by(wantbuy_id=wantbuy_id, status="已接受").first()
    if accepted:
        raise ERR_INVALID_STATE("存在已接受的报价，交易进行中不可关闭")
    wb.status = "已关闭"
    db.session.commit()
    return success({"status": wb.status})