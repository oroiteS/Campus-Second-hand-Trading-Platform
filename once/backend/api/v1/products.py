from datetime import datetime, timezone
from flask import Blueprint, request
from extensions import db
from models import Product, ProductImage, User, Favorite, Order
from middlewares.auth import jwt_required, cert_required, get_current_user
from schemas import ProductCreateSchema, ProductUpdateSchema
from services.sensitive_word_service import sensitive
from utils.errors import ERR_FORBIDDEN, ERR_NOT_FOUND, ERR_FORBIDDEN_ITEM, ERR_INVALID_STATE, ERR_CANNOT_OFF_SHELF
from utils.response import success
from utils import enums

bp = Blueprint("products", __name__, url_prefix="/api/v1/products")


@bp.post("")
@cert_required()
def create():
    user = get_current_user()
    schema = ProductCreateSchema()
    data = schema.load(request.get_json())
    hit = sensitive.check(data["title"] + data["description"], category="product")
    if hit["blocked"]:
        raise ERR_FORBIDDEN_ITEM("含违禁词：" + ",".join(hit["words"]))
    product = Product(
        seller_id=user.id,
        title=data["title"],
        description=data["description"],
        price=data["price"],
        category=data["category"],
        condition=data["condition"],
        trade_mode=data["trade_mode"],
        status="待审核",
    )
    db.session.add(product)
    db.session.flush()
    for idx, img in enumerate(data["images"]):
        db.session.add(ProductImage(product_id=product.id, file_key=img, sort_order=idx))
    db.session.commit()
    return success({"product_id": product.id, "status": product.status}, 201)


@bp.get("")
def list_products():
    q = Product.query.filter_by(status="在售")
    keyword = request.args.get("keyword")
    category = request.args.get("category")
    price_min = request.args.get("price_min", type=float)
    price_max = request.args.get("price_max", type=float)
    condition = request.args.get("condition")
    trade_mode = request.args.get("trade_mode")
    sort = request.args.get("sort", "newest")
    if keyword:
        q = q.filter(Product.title.like(f"%{keyword}%"))
    if category:
        q = q.filter_by(category=category)
    if price_min is not None:
        q = q.filter(Product.price >= price_min)
    if price_max is not None:
        q = q.filter(Product.price <= price_max)
    if condition:
        q = q.filter_by(condition=condition)
    if trade_mode:
        q = q.filter_by(trade_mode=trade_mode)
    if sort == "price_asc":
        q = q.order_by(Product.price.asc())
    elif sort == "price_desc":
        q = q.order_by(Product.price.desc())
    else:
        q = q.order_by(Product.id.desc())
    page = request.args.get("page", 1, type=int)
    size = request.args.get("size", 12, type=int)
    total = q.count()
    items = q.offset((page - 1) * size).limit(size).all()
    sellers = {u.id: u for u in User.query.filter(User.id.in_({p.seller_id for p in items})).all()}
    result = []
    for p in items:
        s = sellers.get(p.seller_id)
        result.append(p.to_card(seller={"id": p.seller_id, "nickname": s.nickname if s else "", "credit_level": s.credit_level if s else ""}))
    return success({"items": result, "total": total, "page": page, "size": size})


@bp.get("/<int:product_id>")
def detail(product_id):
    product = Product.query.get(product_id)
    if product is None or product.status not in ("在售", "已下单"):
        raise ERR_NOT_FOUND("商品不存在")

    seller = User.query.get(product.seller_id)
    is_fav = None
    try:
        from flask_jwt_extended import verify_jwt_in_request
        verify_jwt_in_request(optional=True)
        from flask_jwt_extended import get_jwt_identity
        identity = get_jwt_identity()
        if identity:
            uid = int(identity)
            is_fav = Favorite.query.filter_by(user_id=uid, product_id=product.id).first() is not None
    except Exception:
        pass

    return success(product.to_detail(
        seller={"id": seller.id, "nickname": seller.nickname, "avatar": seller.avatar_url, "credit_level": seller.credit_level},
        is_favorite=is_fav,
        can_trade=product.status == "在售" and (product.trade_mode == "escrow" or product.trade_mode == "offline"),
    ))


@bp.put("/<int:product_id>")
@jwt_required()
def update(product_id):
    user = get_current_user()
    product = Product.query.get(product_id)
    if product is None:
        raise ERR_NOT_FOUND("商品不存在")
    if product.seller_id != user.id:
        raise ERR_FORBIDDEN("只能编辑自己的商品")
    if product.status not in ("待审核", "在售", "已驳回"):
        raise ERR_INVALID_STATE("商品当前状态不可编辑")
    schema = ProductUpdateSchema()
    data = schema.load(request.get_json())
    if "title" in data:
        product.title = data["title"]
    if "description" in data:
        hit = sensitive.check(data["title"] if "title" in data else product.title, category="product")
        if hit["blocked"]:
            raise ERR_FORBIDDEN_ITEM()
        product.description = data["description"]
    if "price" in data:
        product.price = data["price"]
    if "category" in data:
        product.category = data["category"]
    if "condition" in data:
        product.condition = data["condition"]
    if "trade_mode" in data:
        product.trade_mode = data["trade_mode"]
    if "images" in data:
        ProductImage.query.filter_by(product_id=product.id).delete()
        for idx, img in enumerate(data["images"]):
            db.session.add(ProductImage(product_id=product.id, file_key=img, sort_order=idx))
    if product.status == "已驳回":
        product.status = "待审核"
        product.reject_reason = None
    db.session.commit()
    return success(product.to_detail())


@bp.post("/<int:product_id>/off")
@jwt_required()
def off_shelf(product_id):
    user = get_current_user()
    product = Product.query.get(product_id)
    if product is None:
        raise ERR_NOT_FOUND("商品不存在")
    if product.seller_id != user.id:
        raise ERR_FORBIDDEN()
    active = Order.query.filter(Order.product_id == product.id, Order.status.in_(["待支付", "待发货", "待收货", "退款中"])).first()
    if active:
        raise ERR_CANNOT_OFF_SHELF()
    if product.status != "在售":
        raise ERR_INVALID_STATE("商品当前状态不可下架")
    product.status = "已下架"
    db.session.commit()
    return success({"status": product.status})


@bp.post("/<int:product_id>/on")
@jwt_required()
def on_shelf(product_id):
    user = get_current_user()
    product = Product.query.get(product_id)
    if product is None:
        raise ERR_NOT_FOUND("商品不存在")
    if product.seller_id != user.id:
        raise ERR_FORBIDDEN()
    if product.status != "已下架":
        raise ERR_INVALID_STATE("商品当前状态不可上架")
    product.status = "在售"
    db.session.commit()
    return success({"status": product.status})