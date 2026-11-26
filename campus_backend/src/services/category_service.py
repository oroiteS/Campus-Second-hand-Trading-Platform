"""分类域服务：启用分类列表（读侧；维护 CRUD 属批次 5）。

全局表无 school 段，缓存键 ``scoped_key("product:category", "all")`` →
``product:category:all``；TTL 3600s，管理员维护后的失效由 b5 接手。
"""

import json
import re

from flask import current_app
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from src.common import redis_client
from src.common.auth import scoped_key
from src.common.errors import ApiError, ErrorCode
from src.common.redis_client import PRODUCT_DB_OFFSET
from src.model import Category, Product, User, db, iso8
from src.services import admin_log_service

CATEGORY_CACHE_TTL = 3600
_CACHE_KEY = scoped_key("product:category", "all")


def list_enabled() -> list[dict]:
    """全部启用分类（CategoryRef 形态，按 sort_order、id 升序，不分页）。

    返回序列化 dict（缓存一致性：命中路径无 ORM 实体可返）；Redis 故障
    降级直查直算，业务照常。
    """
    try:
        raw = redis_client.get_redis(PRODUCT_DB_OFFSET).get(_CACHE_KEY)
    except Exception as exc:  # noqa: BLE001 - 缓存降级：可用性优先
        current_app.logger.warning("分类缓存读取失败，降级直查: %s", exc)
        raw = None
    if raw is not None:
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            current_app.logger.warning("分类缓存反序列化失败，按未命中处理")
    rows = (
        db.session.query(Category)
        .filter(Category.status == "enabled")
        .order_by(Category.sort_order.asc(), Category.id.asc())
        .all()
    )
    payload = [row.ref_dict() for row in rows]
    try:
        redis_client.get_redis(PRODUCT_DB_OFFSET).setex(
            _CACHE_KEY, CATEGORY_CACHE_TTL, json.dumps(payload, ensure_ascii=False)
        )
    except Exception as exc:  # noqa: BLE001
        current_app.logger.warning("分类缓存写入失败: %s", exc)
    return payload


# ============================================================
# b5 分类维护（管理 CRUD + C 端缓存失效）
# ============================================================

# 注意：管理端查询不走 scoped_query。
_CATEGORY_NAME_MAX = 50
_CATEGORY_STATUSES = ("enabled", "disabled")


def _fields_error(fields: dict[str, str]) -> ApiError:
    return ApiError(ErrorCode.VALIDATION_ERROR, data={"fields": fields})


def invalidate_list_cache() -> None:
    """C 端启用分类列表缓存失效（b5 接手「管理员维护后的失效」；失败仅日志）。"""
    try:
        redis_client.get_redis(PRODUCT_DB_OFFSET).delete(_CACHE_KEY)
    except Exception as exc:  # noqa: BLE001 - 缓存降级：可用性优先
        current_app.logger.warning("分类缓存失效失败（降级容忍）: %s", exc)


def _category_manage_item(category: Category, product_count: int, on_sale_count: int) -> dict:
    """契约 CategoryManageItem（未删除商品计数 + 在售计数）。"""
    return {
        "id": category.id,
        "name": category.name,
        "sort_order": category.sort_order,
        "status": category.status,
        "product_count": int(product_count or 0),
        "on_sale_count": int(on_sale_count or 0),
        "created_at": iso8(category.created_at),
    }


def _category_counts(category_id: int) -> tuple[int, int]:
    product_count = (
        db.session.query(func.count(Product.id))
        .filter(Product.category_id == category_id, Product.status != "deleted")
        .scalar()
    )
    on_sale_count = (
        db.session.query(func.count(Product.id))
        .filter(Product.category_id == category_id, Product.status == "on_sale")
        .scalar()
    )
    return int(product_count or 0), int(on_sale_count or 0)


def admin_list_categories() -> list[dict]:
    """分类全量（含停用；按 ``(sort_order ASC, id ASC)``, 沿用 C 端排序）。"""
    rows = (
        db.session.query(Category)
        .order_by(Category.sort_order.asc(), Category.id.asc())
        .all()
    )
    return [
        _category_manage_item(category, *_category_counts(category.id))
        for category in rows
    ]


def _validate_category_payload(payload: dict) -> dict:
    """name 必填 1–50；sort_order ≥0 缺省 0；status 枚举缺省 enabled（POST）。"""
    if not isinstance(payload, dict):
        raise _fields_error({"body": "请求体必须为 JSON 对象"})
    fields: dict[str, str] = {}
    name = payload.get("name")
    if not isinstance(name, str) or not 1 <= len(name) <= _CATEGORY_NAME_MAX:
        fields["name"] = "名称长度须为 1–50 字符"
    sort_order = payload.get("sort_order")
    if sort_order is not None and (
        isinstance(sort_order, bool) or not isinstance(sort_order, int) or sort_order < 0
    ):
        fields["sort_order"] = "sort_order 必须为非负整数"
    status = payload.get("status")
    if status is not None and status not in _CATEGORY_STATUSES:
        fields["status"] = "status 取值非法"
    if fields:
        raise _fields_error(fields)
    return {"name": name, "sort_order": sort_order, "status": status}


def admin_create_category(operator: User, payload: dict) -> dict:
    """新增分类：9001 → 409/9003(重名，预检 + 唯一约束兜底)；日志同事务。"""
    normalized = _validate_category_payload(payload)
    if db.session.query(Category.id).filter(Category.name == normalized["name"]).first():
        raise ApiError(ErrorCode.CONFLICT)
    category = Category(
        name=normalized["name"],
        sort_order=normalized["sort_order"] or 0,
        status=normalized["status"] or "enabled",
    )
    db.session.add(category)
    _commit_category_change(operator, category, "category_create")
    invalidate_list_cache()
    return _category_manage_item(category, *_category_counts(category.id))


def admin_update_category(operator: User, category_id: int, payload: dict) -> dict:
    """编辑分类：404/9002 → 9001 → 409/9003(重名)。

    省略 status / sort_order 保留原值（PUT 语义，不适用创建默认）；
    **仅重复停用且无其他变化 → 9003**，有其他合法更改不因此拒绝；
    停用不改商品引用（决策点 12：在售商品保留引用照常展示，C 端列表
    不再提供该分类筛选项）。日志同事务；成功后失效 C 端缓存。
    """
    category = db.session.get(Category, category_id)
    if category is None:
        raise ApiError(ErrorCode.NOT_FOUND)
    normalized = _validate_category_payload(payload)

    name_changed = normalized["name"] != category.name
    sort_changed = (
        normalized["sort_order"] is not None
        and normalized["sort_order"] != category.sort_order
    )
    new_status = normalized["status"] or category.status
    only_repeat_disable = (
        category.status == "disabled"
        and new_status == "disabled"
        and not name_changed
        and not sort_changed
    )
    if only_repeat_disable:
        raise ApiError(ErrorCode.CONFLICT)  # 仅重复停用且无其他变化

    if name_changed and db.session.query(Category.id).filter(
        Category.name == normalized["name"], Category.id != category_id
    ).first():
        raise ApiError(ErrorCode.CONFLICT)  # 重名预检
    category.name = normalized["name"]
    if normalized["sort_order"] is not None:
        category.sort_order = normalized["sort_order"]
    if normalized["status"] is not None:
        category.status = normalized["status"]
    _commit_category_change(operator, category, "category_update")
    invalidate_list_cache()
    return _category_manage_item(category, *_category_counts(category.id))


def _commit_category_change(operator: User, category: Category, action: str) -> None:
    try:
        db.session.flush()
        admin_log_service.record_admin_log(
            operator, "category", category.id, f"分类 {category.name}", action
        )
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        if _is_category_name_conflict(exc):
            raise ApiError(ErrorCode.CONFLICT) from None
        raise


def _is_category_name_conflict(exc: IntegrityError) -> bool:
    table = Category.__tablename__
    args = exc.orig.args
    if len(args) >= 2 and args[0] == 1062:
        match = re.search(r"for key '([^']+)'\s*$", str(args[1]))
        return bool(match and match.group(1) in {"uk_name", f"{table}.uk_name"})
    return str(exc.orig).lower() == f"unique constraint failed: {table}.name".lower()
