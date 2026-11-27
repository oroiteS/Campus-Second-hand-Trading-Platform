from flask import Blueprint, request
from extensions import db
from models import Favorite, Product, User
from middlewares.auth import jwt_required, get_current_user
from utils.errors import ERR_NOT_FOUND, ERR_INVALID_STATE
from utils.response import success

bp = Blueprint("favorites", __name__, url_prefix="/api/v1/favorites")


@bp.post("")
@jwt_required()
def create():
    user = get_current_user()
    product_id = (request.get_json() or {}).get("product_id")
    if not product_id:
        raise ERR_NOT_FOUND("缺少商品ID")
    product = Product.query.get(product_id)
    if product is None or product.status != "在售":
        raise ERR_INVALID_STATE("商品不可收藏")
    existing = Favorite.query.filter_by(user_id=user.id, product_id=product_id).first()
    if existing:
        return success({"result": "already_favorited"})
    db.session.add(Favorite(user_id=user.id, product_id=product_id))
    db.session.commit()
    return success({"result": "ok"}, 201)


@bp.delete("/<int:product_id>")
@jwt_required()
def delete(product_id):
    user = get_current_user()
    fav = Favorite.query.filter_by(user_id=user.id, product_id=product_id).first()
    if fav:
        db.session.delete(fav)
        db.session.commit()
    return success({"result": "ok"}), 204


@bp.get("")
@jwt_required()
def list_favorites():
    user = get_current_user()
    page = request.args.get("page", 1, type=int)
    size = request.args.get("size", 12, type=int)
    q = Favorite.query.filter_by(user_id=user.id).order_by(Favorite.id.desc())
    total = q.count()
    favs = q.offset((page - 1) * size).limit(size).all()
    products = {p.id: p for p in Product.query.filter(Product.id.in_({f.product_id for f in favs})).all()}
    items = []
    for f in favs:
        p = products.get(f.product_id)
        if p is None:
            continue
        valid = p.status == "在售"
        items.append({
            "id": f.id,
            "product": {"id": p.id, "title": p.title, "price": float(p.price),
                        "cover_image": p.images[0].file_key if p.images else None,
                        "current_status": p.status},
            "item_valid": valid,
            "created_at": f.created_at.isoformat() if f.created_at else None,
        })
    return success({"items": items, "total": total, "page": page, "size": size})