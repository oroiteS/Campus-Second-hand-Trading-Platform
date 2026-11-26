"""商品域服务：发布 / 详情（含缓存与浏览计数）/ 在售列表 / 我的商品。

事务边界在本层：发布 = products + product_images 同一事务；全部事件
**先 commit 后 emit**（订阅者异常由总线隔离）。隔离三件套：查询经
``scoped_query``（零裸 ``Product.query``）；缓存键经 ``scoped_key`` 且
detail 键含 school_id；防探测一致性（非本人/他校/不存在一律 404/9002）。

b2be2 依赖的三个查询函数（``get_on_sale_by_ids`` / ``list_on_sale_random``
/ ``get_active_by_id``）以**显式 scope 参数**为签名（Interfaces 节钉死），
不读请求上下文，故不经 ``scoped_query``。
"""

import json
import random
from decimal import Decimal, InvalidOperation

from flask import current_app, g
from sqlalchemy import func
from sqlalchemy import update as sa_update
from sqlalchemy.orm import selectinload

from src.common import redis_client
from src.common.auth import scoped_key
from src.common.errors import ApiError, ErrorCode
from src.common.redis_client import PRODUCT_DB_OFFSET
from src.common.scope import scoped_query
from src.model import (
    MODERATION_STATUSES,
    PRODUCT_CONDITIONS,
    PRODUCT_STATUSES,
    Campus,
    Category,
    Favorite,
    Image,
    Order,
    Product,
    ProductImage,
    User,
    db,
    iso8,
    money,
)
from src.services import admin_log_service, events

# ---- 契约常量（3.0 字段校验对照表）----
PRICE_MIN = Decimal("0.01")
PRICE_MAX = Decimal("99999.99")
SORT_OPTIONS = ("newest", "price_asc", "price_desc")
TITLE_MAX = 50
DESCRIPTION_MAX = 2000
KEYWORD_MAX = 100
IMAGE_MIN, IMAGE_MAX = 1, 9

# 商品状态中文标签（仅出现在 message 文案）
# 公开名（跨 service 只读消费，如 favorite_service 的 3001 文案）。
STATUS_LABELS = {
    "on_sale": "上架",
    "trading": "交易中",
    "sold": "已售",
    "off_sale": "已下架",
    "deleted": "已删除",
}

# detail 缓存 TTL（任务卡：600s；category 见 category_service）
DETAIL_CACHE_TTL = 600


def _fields_error(fields: dict[str, str]) -> ApiError:
    return ApiError(ErrorCode.VALIDATION_ERROR, data={"fields": fields})


def product_not_found() -> ApiError:
    """防探测统一口径：不存在 / 他校 / 越权一律 404/9002，不区分三种情况。"""
    return ApiError(ErrorCode.NOT_FOUND, message="商品不存在")


def admin_rejected(action: str) -> ApiError:
    """管理员无交易能力（发布/编辑/收藏/上传），与 b1 认证提交口径一致。"""
    return ApiError(ErrorCode.CONFLICT, message=f"管理员无交易能力，不能{action}")


# ---- 字段校验（service 独立复验，绝不信任客户端）----


def _parse_price(value: object, field: str, fields: dict[str, str]) -> Decimal | None:
    """价格 → Decimal：数字类型、两位小数内、0.01–99999.99（全链路禁 float）。"""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        fields[field] = "价格必须为数字"
        return None
    try:
        price = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        fields[field] = "价格格式不正确"
        return None
    if not price.is_finite() or price.as_tuple().exponent < -2:
        fields[field] = "价格最多两位小数"
        return None
    if price < PRICE_MIN or price > PRICE_MAX:
        fields[field] = "价格须在 0.01–99999.99 元之间"
        return None
    return price


def _resolve_category(payload: dict, fields: dict[str, str]) -> int | None:
    category_id = payload.get("category_id")
    if isinstance(category_id, bool) or not isinstance(category_id, int):
        fields["category_id"] = "分类 id 必须为整数"
        return None
    category = db.session.get(Category, category_id)
    if category is None or category.status != "enabled":
        fields["category_id"] = "分类不存在或已停用"
        return None
    return category_id


def _resolve_campus(user: User, payload: dict, fields: dict[str, str]) -> int | None:
    """campus_id 缺省取发布者校区；填写时须为本人学校的启用校区。"""
    campus_id = payload.get("campus_id")
    if campus_id is None:
        return user.campus_id
    if isinstance(campus_id, bool) or not isinstance(campus_id, int):
        fields["campus_id"] = "校区 id 必须为整数"
        return None
    campus = db.session.get(Campus, campus_id)
    if campus is None or campus.status != "enabled" or campus.school_id != user.school_id:
        fields["campus_id"] = "校区须为本人学校的启用校区"
        return None
    return campus_id


def _resolve_image_ids(user: User, payload: dict, fields: dict[str, str]) -> list[int] | None:
    """image_ids：1–9 张、去重、逐个存在且 purpose=product 且上传者本人。"""
    image_ids = payload.get("image_ids")
    if not isinstance(image_ids, list):
        fields["image_ids"] = "图片 id 列表必填（1–9 张）"
        return None
    if not IMAGE_MIN <= len(image_ids) <= IMAGE_MAX:
        fields["image_ids"] = "图片须为本人上传的商品图，数量 1–9 张"
        return None
    if any(isinstance(i, bool) or not isinstance(i, int) for i in image_ids):
        fields["image_ids"] = "图片 id 必须为整数"
        return None
    if len(set(image_ids)) != len(image_ids):
        fields["image_ids"] = "图片 id 不得重复"
        return None
    for image_id in image_ids:
        image = db.session.get(Image, image_id)
        if image is None or image.purpose != "product" or image.owner_id != user.id:
            fields["image_ids"] = "图片须为本人上传的商品图，数量 1–9 张"
            return None
    return list(image_ids)


def _title_unencodable(title: str) -> bool:
    """标题含不可编码 Unicode（孤立代理码点等）检测（v2.3 A.8）。

    MySQL utf8mb4 无法存储孤立代理（U+D800–U+DFFF 不成对出现），写入将
    报错并 500/9005——按规格在 service 层拦截为 422/9001 字段错误且零
    写入。``str.encode("utf-8")`` 对任何含孤立代理的字符串抛
    UnicodeEncodeError，对全部合法标量值（含非 BMP 字符/组合字符/合法
    代理对）恒成功，无需逐码点枚举。
    """
    try:
        title.encode("utf-8")
    except UnicodeEncodeError:
        return True
    return False


def _validate_product_payload(user: User, payload: dict) -> dict:
    """发布/编辑共用校验（3.0 对照表逐项）；全部失败一次性收集为 9001。

    标题文字安全（v2.3 A.8「原样保存」口径）：
    - **非空判定**仅以去空白结果承担（固定空白集合 = ``str.strip()``
      默认集，U+FEFF 不在集合——纯 U+FEFF 是合法 1 码点标题）；
    - **长度按原文 Unicode 码点数**（``len``）1–50，前后空白计入；
    - 不可编码 Unicode（孤立代理）→ 422/9001 且零写入；
    - **入库/返回/订单快照一律存原文**，不将去空白后的值存库。
    """
    fields: dict[str, str] = {}
    title = payload.get("title")
    if not isinstance(title, str):
        fields["title"] = f"标题长度须为 1–{TITLE_MAX} 字符"
    elif _title_unencodable(title):
        fields["title"] = "标题含有无法存储的无效字符"
    elif not title.strip():
        # 纯空白（固定空白集合去空白后为空）→ 非空校验失败
        fields["title"] = "标题不能为空白"
    elif not 1 <= len(title) <= TITLE_MAX:
        # 长度按原文码点数（前后空白计入）；去空白仅用于上面的判空
        fields["title"] = f"标题长度须为 1–{TITLE_MAX} 字符"
    description = payload.get("description")
    if not isinstance(description, str) or not 1 <= len(description) <= DESCRIPTION_MAX:
        fields["description"] = f"描述长度须为 1–{DESCRIPTION_MAX} 字符"
    price = _parse_price(payload.get("price"), "price", fields)
    original_price = None
    if payload.get("original_price") is not None:
        original_price = _parse_price(
            payload.get("original_price"), "original_price", fields
        )
    category_id = _resolve_category(payload, fields)
    condition = payload.get("condition")
    if condition not in PRODUCT_CONDITIONS:
        fields["condition"] = "成色取值非法"
    campus_id = _resolve_campus(user, payload, fields)
    image_ids = _resolve_image_ids(user, payload, fields)
    if fields:
        raise _fields_error(fields)
    return {
        "title": title,  # 原样保存（v2.3 A.8）：不将去空白后的值存库
        "description": description,
        "price": price,
        "original_price": original_price,
        "category_id": category_id,
        "condition": condition,
        "campus_id": campus_id,
        "image_ids": image_ids,
    }


def _mark_images_consumed(image_ids: list[int]) -> None:
    """v2.3 A.6：合法绑定事务内 unused/unknown → consumed（失败回滚、解绑
    不回退；consumed 仍可由同一 owner 复用于其他商品/重复排序重建）。"""
    for image_id in image_ids:
        image = db.session.get(Image, image_id)
        if image is not None:
            image.preview_state = "consumed"


def _moderation_for_text(title: str, description: str) -> str:
    """敏感词挂钩（§链.4，决策点 6）：命中 → pending_review，否则 normal。

    挂钩点仅 create / update 两处；校验文本 = ``f"{title}{description}"``。
    **商品照常上架**（需求明文：命中即标记，不拦截发布）；命中词列表仅写
    结构化日志（不入库、不进响应——避免向发布者泄露词库）。词库静态内置，
    管理界面属范围外（批次计划决策点 6）。
    """
    from src.common import sensitive_words

    hits = sensitive_words.match(f"{title}{description}")
    if hits:
        # 结构化日志含词表内容属内部日志：不进 message 响应、不入库
        current_app.logger.info(
            "商品文本命中敏感词 moderation=pending_review hits=%s", hits
        )
        return "pending_review"
    return "normal"


# ---- 发布 ----


def create(user: User, payload: dict) -> Product:
    """发布：字段复验 → 敏感词标记 → products + product_images 同一事务
    → emit PUBLISHED。

    管理员一律 9003；发布即上架（status=on_sale）；``moderation_status``
    由敏感词匹配决定（命中 → pending_review，否则 normal，与 b2 建列
    默认一致）。
    """
    if user.role == "admin":
        raise admin_rejected("发布商品")
    normalized = _validate_product_payload(user, payload)
    product = Product(
        seller_id=user.id,
        school_id=user.school_id,
        campus_id=normalized["campus_id"],
        category_id=normalized["category_id"],
        title=normalized["title"],
        description=normalized["description"],
        price=normalized["price"],
        original_price=normalized["original_price"],
        condition=normalized["condition"],
        status="on_sale",
        moderation_status=_moderation_for_text(
            normalized["title"], normalized["description"]
        ),
    )
    for sort_order, image_id in enumerate(normalized["image_ids"]):
        product.product_images.append(
            ProductImage(image_id=image_id, sort_order=sort_order)
        )
    _mark_images_consumed(normalized["image_ids"])  # v2.3 A.6 同事务置 consumed
    db.session.add(product)
    db.session.commit()
    events.emit(events.PRODUCT_PUBLISHED, product)
    return product


# ---- 详情 ----


def _assert_visible(product: Product, viewer: User, session=None) -> None:
    """可见性矩阵（越权/他校/不存在一律 404/9002，防探测；v2.3 A.7）：

    **所有状态（含 trading/off_sale）先验学生本校，再判状态/角色**（管理员
    跨校例外不变——R8-be6：迁校后旧校商品详情不开放）。on_sale 本校全员；
    trading 卖家 / 该商品 active 订单买方 / 管理员（买方判定直查 Order
    模型，不 import order_service 防同层成环）；off_sale 仅卖家与管理员；
    sold / deleted 无人可见（订单语境走 order_service 快照投影）。

    ``session`` 供 fresh 权威路径传入锁定会话（同一版本当前读复核）。
    """
    if product.status in ("sold", "deleted"):
        raise product_not_found()
    is_admin = viewer.role == "admin"
    # v2.3 A.7：本校校验先于状态/角色（非管理员）
    if not is_admin and product.school_id != viewer.school_id:
        raise product_not_found()
    if product.status == "on_sale":
        return
    if product.status == "trading":
        if is_admin or product.seller_id == viewer.id:
            return
        query = (session or db.session).query(Order.id).filter(
            Order.product_id == product.id,
            Order.buyer_id == viewer.id,
            # trading 态商品的唯一 active 订单（取消/完成即脱离 trading）
            Order.status.in_(("pending_payment", "paid")),
        )
        if query.first() is None:
            raise product_not_found()
        return
    if product.seller_id == viewer.id or is_admin:
        return
    raise product_not_found()


def _get_visible_product(viewer: User, product_id: int) -> Product:
    """装载 + 可见性判定（无锁读取面；fresh=true 的锁内复核由
    ``_fresh_authoritative_detail`` 在锁定会话内用 ``_assert_visible`` 重做）。"""
    product = db.session.get(Product, product_id)
    if product is None:
        raise product_not_found()
    _assert_visible(product, viewer)
    return product


def _is_favorited(viewer: User, product_id: int) -> bool:
    """当前用户是否已收藏（管理员恒 false：管理员无法收藏，恒无记录）。"""
    if viewer.role == "admin":
        return False
    return (
        db.session.query(Favorite)
        .filter(Favorite.user_id == viewer.id, Favorite.product_id == product_id)
        .first()
        is not None
    )


def detail_payload(product: Product, viewer: User) -> dict:
    """组装契约 ProductDetail 响应（view_count/is_favorited 组装时补齐；
    发布/编辑成功响应与详情共用本入口）。"""
    body = product.to_detail_dict()
    body["view_count"] = product.view_count
    body["is_favorited"] = _is_favorited(viewer, product.id)
    return body


def _increment_view_count(product: Product) -> None:
    """浏览量 SQL 原子自增（updated_at 显式保持，浏览不改内容时间戳）。"""
    db.session.execute(
        sa_update(Product)
        .where(Product.id == product.id)
        .values(view_count=Product.view_count + 1, updated_at=Product.updated_at)
    )
    db.session.commit()
    db.session.refresh(product)


def _detail_cache_key(product: Product) -> str:
    return scoped_key("product:detail", product.school_id, product.id)


def _cached_detail_body(product: Product) -> dict:
    """detail 缓存：只缓存商品本体序列化（不含 view_count/is_favorited）；
    Redis 故障降级直查直算（业务照常，仅告警日志）。"""
    key = _detail_cache_key(product)
    try:
        raw = redis_client.get_redis(PRODUCT_DB_OFFSET).get(key)
    except Exception as exc:  # noqa: BLE001 - 缓存降级：可用性优先
        current_app.logger.warning("detail 缓存读取失败，降级直算 key=%s: %s", key, exc)
        raw = None
    if raw is not None:
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            current_app.logger.warning("detail 缓存反序列化失败，按未命中处理 key=%s", key)
    body = product.to_detail_dict()
    try:
        redis_client.get_redis(PRODUCT_DB_OFFSET).setex(
            key, DETAIL_CACHE_TTL, json.dumps(body, ensure_ascii=False)
        )
    except Exception as exc:  # noqa: BLE001
        current_app.logger.warning("detail 缓存写入失败 key=%s: %s", key, exc)
    return body


def invalidate_detail_cache(product: Product) -> None:
    """失效 detail 缓存（编辑/状态/删除后调用；含 school 段的键）。"""
    try:
        redis_client.get_redis(PRODUCT_DB_OFFSET).delete(_detail_cache_key(product))
    except Exception as exc:  # noqa: BLE001
        current_app.logger.warning("detail 缓存失效失败（降级容忍）: %s", exc)


def get_detail(
    viewer: User, product_id: int, *, fresh_values: list[str] | None = None
) -> dict:
    """详情（v2.3 B fresh 面）：可见性 → fresh 解析（**授权后**才校验参数）
    → false/缺省走原 Redis 缓存链路；true 走独立会话 RC 当前读权威重取。

    fresh 解析（契约）：缺省或单个小写 ``false`` → 缓存路径；单个小写
    ``true`` → 权威路径；空/大小写/1/0/其他值/任何重复（含同值）→ 在本人
    及目标可见性检查通过后 ``422/9001``（fields.fresh 固定文案；不做存在
    性侧信道）。含任意 fresh 的成功与错误统一由路由 after_request 打
    ``private, no-store``。
    """
    product = _get_visible_product(viewer, product_id)  # 授权/可见性优先
    fresh = _parse_fresh(fresh_values or [])
    if fresh is None:
        raise _FRESH_FIELD_ERROR
    if fresh:
        return _fresh_authoritative_detail(viewer, product_id)
    _increment_view_count(product)
    events.emit(events.PRODUCT_VIEWED, viewer.id, product)
    body = _cached_detail_body(product)
    body["view_count"] = product.view_count
    body["is_favorited"] = _is_favorited(viewer, product.id)
    return body


# fresh query 非法（空/大小写/1/0/其他值/任何重复含同值）→ 422 固定文案
# （契约 GET /products/{id} 422 example 逐字，勿改一字）
_FRESH_FIELD_ERROR = ApiError(
    ErrorCode.VALIDATION_ERROR,
    data={"fields": {"fresh": "fresh 须为 true 或 false 且只能出现一次"}},
)


def _parse_fresh(fresh_values: list[str]) -> bool | None:
    """fresh query 解析：False=缓存路径 / True=权威路径 / None=非法。"""
    if not fresh_values:
        return False
    if len(fresh_values) > 1:
        return None  # 任何重复（包括同值）非法
    if fresh_values[0] == "true":
        return True
    if fresh_values[0] == "false":
        return False
    return None  # 空串/TRUE/True/1/0/其他字面量


def _fresh_authoritative_detail(viewer: User, product_id: int) -> dict:
    """fresh=true 权威重取（设计 §3）：独立新会话 READ COMMITTED 当前读。

    - 商品行 ``FOR UPDATE``（``populate_existing`` 当前读）同一行版本复核
      school/status/可见性与 price——不使用旧 RR 快照或 identity map；
    - 同一行锁内原子 ``view_count + 1`` 并回读新计数；
    - commit 前**物化**完整 ``ProductDetail``（图集/卖家/校区/分类等关联
      预载 + is_favorited），``expire_on_commit=False`` + close 后对象
      detach（订阅者兼容实测见 tests/test_fresh）；
    - **先 commit 释放 DB 锁**，再按原签名 ``PRODUCT_VIEWED(viewer.id,
      product)`` 触发（订阅者异常由总线隔离、Mongo/向量/embedding 全在
      锁外），最后用已物化快照组装响应（不再访问 ORM/Redis 还原）；
    - 权限/参数失败不加浏览、不发事件。

    SQLite（测试库）无服务器端隔离级别（跳过 SET TRANSACTION，语义由
    ``populate_existing`` 当前读承担）；真实 MySQL RC/行锁/锁外消费者屏
    障移交 int5。
    """
    from sqlalchemy.orm import Session

    engine = db.engine
    session = Session(bind=engine, expire_on_commit=False)
    try:
        if engine.dialect.name != "sqlite":
            session.connection(
                execution_options={"isolation_level": "READ COMMITTED"}
            )
        locked = session.execute(
            db.select(Product)
            .options(*SUMMARY_LOADS)
            .where(Product.id == product_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if locked is None:
            raise product_not_found()
        # 同一行版本当前读复核可见性（期间编辑/下架/删除/迁校即拒绝）
        _assert_visible(locked, viewer, session=session)
        # 原子浏览计数 +1（同一行锁内），并回读更新后的计数
        session.execute(
            sa_update(Product)
            .where(Product.id == locked.id)
            .values(view_count=Product.view_count + 1, updated_at=Product.updated_at)
        )
        new_count = session.execute(
            db.select(Product.view_count).where(Product.id == locked.id)
        ).scalar_one()
        # commit 前物化响应快照（含事件订阅者所需 id/school_id/title/
        # description/condition/category.name——SUMMARY_LOADS 已预载）
        body = locked.to_detail_dict()
        body["view_count"] = int(new_count)
        body["is_favorited"] = _is_favorited(viewer, locked.id)
        session.commit()
    finally:
        session.close()
    events.emit(events.PRODUCT_VIEWED, viewer.id, locked)  # commit 后按原签名
    return body


# ---- 列表 / 我的商品 ----

# 概要序列化所需的关联预载（列表 N+1 规避）
SUMMARY_LOADS = (
    selectinload(Product.product_images).selectinload(ProductImage.image),
    selectinload(Product.seller).selectinload(User.avatar),
    selectinload(Product.category),
    selectinload(Product.campus),
)


def _parse_filter_decimal(raw: object, field: str, fields: dict[str, str]) -> Decimal | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
        fields[field] = "价格必须为数字"
        return None
    try:
        value = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        fields[field] = "价格必须为数字"
        return None
    if not value.is_finite() or value < 0:
        fields[field] = "价格不得为负"
        return None
    return value


def validate_list_filters(filters: dict) -> dict:
    """列表筛选校验（条件组合 price_min ≤ price_max → 9001 fields）。"""
    fields: dict[str, str] = {}
    category_id = filters.get("category_id")
    if category_id not in (None, ""):
        try:
            category_id = int(category_id)
        except (TypeError, ValueError):
            fields["category_id"] = "分类 id 必须为整数"
        else:
            category = db.session.get(Category, category_id)
            if category is None or category.status != "enabled":
                fields["category_id"] = "分类不存在或已停用"
    condition = filters.get("condition")
    if condition not in (None, "") and condition not in PRODUCT_CONDITIONS:
        fields["condition"] = "成色取值非法"
    price_min = _parse_filter_decimal(filters.get("price_min"), "price_min", fields)
    price_max = _parse_filter_decimal(filters.get("price_max"), "price_max", fields)
    if (
        price_min is not None
        and price_max is not None
        and price_min > price_max
    ):
        fields["price_min"] = "价格下界不得大于价格上界"
    campus_id = filters.get("campus_id")
    if campus_id not in (None, ""):
        try:
            campus_id = int(campus_id)
        except (TypeError, ValueError):
            fields["campus_id"] = "校区 id 必须为整数"
        else:
            campus = db.session.get(Campus, campus_id)
            # 管理员（scope_all）跨校可见，校区筛选允许任一启用校区
            if (
                campus is None
                or campus.status != "enabled"
                or (not g.scope_all and campus.school_id != g.school_id)
            ):
                fields["campus_id"] = "校区不存在或非本校启用校区"
    keyword = filters.get("keyword")
    if keyword not in (None, "") and (
        not isinstance(keyword, str) or len(keyword) > KEYWORD_MAX
    ):
        fields["keyword"] = f"关键词长度不得超过 {KEYWORD_MAX} 字符"
    sort = filters.get("sort") or "newest"
    if sort not in SORT_OPTIONS:
        fields["sort"] = "排序方式必须为 newest / price_asc / price_desc"
    if fields:
        raise _fields_error(fields)
    return {
        "category_id": category_id if category_id not in (None, "") else None,
        "condition": condition or None,
        "price_min": price_min,
        "price_max": price_max,
        "campus_id": campus_id if campus_id not in (None, "") else None,
        "keyword": (keyword or None) or None,
        "sort": sort,
    }


def _paginate(query, page: int, page_size: int, loads: tuple) -> dict:
    """分页执行 + 概要序列化（PaginatedData 容器）。"""
    total = query.count()
    rows = (
        query.options(*loads)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "items": [p.to_summary_dict() for p in rows],
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": (total + page_size - 1) // page_size,
    }


def list_on_sale(filters: dict, page: int, page_size: int) -> dict:
    """本校在售列表（经 scoped_query；筛选全参数化；sort 三态）。

    管理员 scope_all 跨校全量；学生自动注入本校过滤。
    """
    normalized = validate_list_filters(filters)
    query = scoped_query(Product).filter(Product.status == "on_sale")
    if normalized["category_id"] is not None:
        query = query.filter(Product.category_id == normalized["category_id"])
    if normalized["condition"] is not None:
        query = query.filter(Product.condition == normalized["condition"])
    if normalized["price_min"] is not None:
        query = query.filter(Product.price >= normalized["price_min"])
    if normalized["price_max"] is not None:
        query = query.filter(Product.price <= normalized["price_max"])
    if normalized["campus_id"] is not None:
        query = query.filter(Product.campus_id == normalized["campus_id"])
    if normalized["keyword"]:
        # LIKE 标题直配：``\`` ``%`` ``_`` 三字符字面化（遗留 #3）——escape
        # 指定转义符，搜「100%」「a_b」「c\d」按字面命中；搜索 LIKE 降级
        # 路径复用本函数自动同口径；ORM 参数化无注入面
        escaped = (
            normalized["keyword"]
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )
        query = query.filter(Product.title.like(f"%{escaped}%", escape="\\"))
    order = {
        "newest": Product.created_at.desc(),
        "price_asc": Product.price.asc(),
        "price_desc": Product.price.desc(),
    }[normalized["sort"]]
    query = query.order_by(order, Product.id.desc())
    return _paginate(query, page, page_size, SUMMARY_LOADS)


def mine(user: User, status: str | None, page: int, page_size: int) -> dict:
    """我的商品：只看自己的（seller 过滤；created_at 倒序）。

    status 缺省返回除 deleted 外全部；显式传某状态（含 deleted）则按该
    状态过滤——本人数据无探测面，按请求如实返回。

    口径澄清（评审 S-9，不改行为）：``status=deleted`` 是契约
    ``ProductStatus`` 的合法枚举值，查询恒以 ``seller_id = 本人`` 为前置
    条件，返回的只是本人已删商品，不构成越权、不泄露他人数据，故按请求
    如实返回而不额外 404/9001。
    """
    if status not in (None, "") and status not in PRODUCT_STATUSES:
        raise _fields_error({"status": "商品状态取值非法"})
    query = scoped_query(Product).filter(Product.seller_id == user.id)
    if status:
        query = query.filter(Product.status == status)
    else:
        query = query.filter(Product.status != "deleted")
    query = query.order_by(Product.created_at.desc(), Product.id.desc())
    return _paginate(query, page, page_size, SUMMARY_LOADS)


# ---- 编辑 / 上下架 / 删除 ----

# 可编辑状态：off_sale 编辑后仍 off_sale；trading/sold → 3001；deleted → 404
_EDITABLE_STATUSES = ("on_sale", "off_sale")
# 可删除状态：软删，图片与收藏记录保留（不可见，YAGNI）
_DELETABLE_STATUSES = ("on_sale", "off_sale")


def _own_product_or_404(user: User, product_id: int) -> Product:
    """本人本校商品，否则 404/9002（非本人/他校/不存在不区分，防探测）。

    仅编辑/上下架/删除调用；管理员在此口径下恒非本人（admin 无交易能力，
    不可发布即无自有商品）。
    """
    product = db.session.get(Product, product_id)
    if (
        product is None
        or product.seller_id != user.id
        or product.school_id != user.school_id
    ):
        raise product_not_found()
    return product


def update(user: User, product_id: int, payload: dict) -> Product:
    """编辑：全量替换（含 image_ids 重写）→ emit UPDATED(product, changed)。

    ``changed`` 为实际变化字段名集合（比对请求与原值；image_ids 变化不进
    集合——向量订阅方不关心图片）。失效 detail 缓存。
    """
    if user.role == "admin":
        raise admin_rejected("编辑商品")
    product = _own_product_or_404(user, product_id)
    if product.status == "deleted":
        raise product_not_found()
    if product.status not in _EDITABLE_STATUSES:
        raise ApiError(
            ErrorCode.PRODUCT_STATUS_CONFLICT,
            message=(
                f"商品当前状态为{STATUS_LABELS[product.status]}，不允许编辑；"
                "仅上架或已下架商品可编辑"
            ),
        )
    normalized = _validate_product_payload(user, payload)

    # changed 集合：比对请求与原值（Decimal 与 int 均按值比较）
    changed: set[str] = set()
    if product.title != normalized["title"]:
        changed.add("title")
    if product.description != normalized["description"]:
        changed.add("description")
    if product.price != normalized["price"]:
        changed.add("price")
    if product.original_price != normalized["original_price"]:
        changed.add("original_price")
    if product.category_id != normalized["category_id"]:
        changed.add("category_id")
    if product.condition != normalized["condition"]:
        changed.add("condition")
    if product.campus_id != normalized["campus_id"]:
        changed.add("campus_id")

    product.title = normalized["title"]
    product.description = normalized["description"]
    product.price = normalized["price"]
    product.original_price = normalized["original_price"]
    product.category_id = normalized["category_id"]
    product.condition = normalized["condition"]
    product.campus_id = normalized["campus_id"]
    # b5 敏感词挂钩（编辑重匹配；命中不改上下架状态与既有链路）
    product.moderation_status = _moderation_for_text(
        normalized["title"], normalized["description"]
    )
    # image_ids 全量替换（数组序=排序）。同表换血须先显式删旧关联并 flush：
    # 单纯 reassign 依赖 delete-orphan，而 UOW 对同 mapper 先 INSERT 新行
    # 后 DELETE 旧行，在 uk_product_image 下撞唯一约束（MySQL 1062 实测）。
    for stale in list(product.product_images):
        db.session.delete(stale)
    db.session.flush()
    product.product_images = [
        ProductImage(image_id=image_id, sort_order=i)
        for i, image_id in enumerate(normalized["image_ids"])
    ]
    _mark_images_consumed(normalized["image_ids"])  # v2.3 A.6 同事务置 consumed
    db.session.commit()
    invalidate_detail_cache(product)
    events.emit(events.PRODUCT_UPDATED, product, changed)
    return product


def change_status(user: User, product_id: int, new_status: str) -> Product:
    """上下架：仅本人；非法流转 3001；forced_off 重上架 3002。

    目标态与当前态相同视为幂等成功（无状态变化则不 emit、不失效缓存）。
    """
    if new_status not in ("on_sale", "off_sale"):
        raise _fields_error({"status": "目标状态必须为 on_sale 或 off_sale"})
    product = _own_product_or_404(user, product_id)
    if product.status == "deleted":
        raise product_not_found()
    if product.status not in _EDITABLE_STATUSES:
        raise ApiError(
            ErrorCode.PRODUCT_STATUS_CONFLICT,
            message=(
                f"商品当前状态为{STATUS_LABELS[product.status]}，"
                "仅上架或已下架商品可执行上下架"
            ),
        )
    if new_status == "on_sale" and product.forced_off:
        raise ApiError(
            ErrorCode.PRODUCT_FORCED_OFF,
            message="商品已被管理员强制下架，无法重新上架；如有疑问请联系管理员",
        )
    if product.status == new_status:
        return product  # 幂等：已是目标状态
    old_status = product.status
    product.status = new_status
    db.session.commit()
    invalidate_detail_cache(product)
    events.emit(events.PRODUCT_STATUS_CHANGED, product, old_status)
    return product


def delete(user: User, product_id: int) -> None:
    """软删：status=deleted，图片与收藏记录保留（不可见）；emit DELETED(id)。

    b5（R3/B6，§链.9）：卖家删除入口增加**活跃订单校验**——与管理员
    删除同判据（存在 pending_payment/paid 活跃单即 9003），封堵「处置中
    off_sale 商品被卖家从另一入口删除 → 订单无法闭合」路径。锁序
    （R5/B3 全序：用户/卖家行 → 商品行 → 订单行，与 revoke/admin_
    takedown 同序）：卖家行 FOR UPDATE（认证态当前读）→ 商品行 FOR
    UPDATE → 锁定当前读活跃订单 → 软删；状态域在商品行锁后复核。
    """
    product = _own_product_or_404(user, product_id)
    # 锁序：卖家行 → 商品行（SQLite FOR UPDATE 为 no-op，复核承担语义；
    # 真实 MySQL 交错验证移交 int5）
    db.session.execute(
        db.select(User).where(User.id == user.id).with_for_update()
    ).scalar_one()
    product = db.session.execute(
        db.select(Product).where(Product.id == product_id).with_for_update()
    ).scalar_one()
    if product.status == "deleted":
        raise product_not_found()
    if product.status not in _DELETABLE_STATUSES:
        raise ApiError(
            ErrorCode.PRODUCT_STATUS_CONFLICT,
            message=(
                f"商品当前状态为{STATUS_LABELS[product.status]}，不允许删除；"
                "仅上架或已下架商品可删除"
            ),
        )
    _assert_no_active_order_locked(product_id, "商品存在进行中订单，暂不可删除")
    product.status = "deleted"
    db.session.commit()
    invalidate_detail_cache(product)
    # emit 载荷只有 product_id（Interfaces 节）
    events.emit(events.PRODUCT_DELETED, product.id)


# ============================================================
# b5 管理商品处置（全校列表 / 强下架 / 恢复 / 误报放行 / 删除）
# ============================================================

# 注意：管理端查询不走 scoped_query（管理员跨校是需求本职）。
# 管理列表契约 status 筛选值域（不新增 deleted——默认排除软删，
# 传 deleted 按冻结契约拒绝）
_ADMIN_LIST_STATUSES = ("on_sale", "trading", "sold", "off_sale")
_TAKEDOWN_ACTIONS = ("force_off", "restore", "dismiss")


def _assert_no_active_order_locked(product_id: int, message: str) -> None:
    """活跃订单锁定当前读校验（R2/B3 判据：活跃订单而非商品状态）。

    ``SELECT id ... WHERE product_id=:id AND status IN ('pending_payment',
    'paid') FOR UPDATE``——当前读覆盖已提交订单，不用普通快照 EXISTS；
    命中即 9003（off_sale 且有活跃单同样禁删，否则订单完成/取消的条件
    更新永久失败）。五入口全序锁重排属第 12 步改造面。
    """
    active = db.session.execute(
        db.select(Order.id)
        .where(
            Order.product_id == product_id,
            Order.status.in_(("pending_payment", "paid")),
        )
        .with_for_update()
    ).first()
    if active is not None:
        raise ApiError(ErrorCode.CONFLICT, message=message)


def _admin_product_item(product: Product, active_order_count: int) -> dict:
    """契约 AdminProductItem 组装（cover_image 取图集首图）。"""
    first = product.product_images[0].image if product.product_images else None
    return {
        "id": product.id,
        "title": product.title,
        "price": money(product.price),
        "condition": product.condition,
        "status": product.status,
        "moderation_status": product.moderation_status,
        "forced_off": bool(product.forced_off),
        "active_order_count": int(active_order_count or 0),
        "school": product.school.ref_dict() if product.school is not None else None,
        "seller": product.seller.to_summary_dict(),
        "cover_image": first.ref_dict() if first is not None else None,
        "favorite_count": product.favorite_count,
        "created_at": iso8(product.created_at),
    }


def _active_order_count_sq():
    """该商品 pending_payment/paid 订单数（聚合子查询，一次算齐防 N+1）。"""
    return (
        db.session.query(func.count(Order.id))
        .filter(
            Order.product_id == Product.id,
            Order.status.in_(("pending_payment", "paid")),
        )
        .scalar_subquery()
    )


def _single_active_count(product_id: int) -> tuple[int]:
    """单商品活跃单数（takedown/delete 响应组装复用）。"""
    count = (
        db.session.query(func.count(Order.id))
        .filter(
            Order.product_id == product_id,
            Order.status.in_(("pending_payment", "paid")),
        )
        .scalar()
    )
    return (int(count or 0),)


def admin_list_products(
    school_id: int | None,
    status: str | None,
    moderation_status: str | None,
    keyword: str | None,
    page: int,
    page_size: int,
) -> dict:
    """全校商品列表：默认排除软删；keyword 字面转义；``created_at DESC``。"""
    fields: dict[str, str] = {}
    if status is not None and status not in _ADMIN_LIST_STATUSES:
        fields["status"] = "status 取值非法"
    if moderation_status is not None and moderation_status not in MODERATION_STATUSES:
        fields["moderation_status"] = "moderation_status 取值非法"
    if keyword is not None and (not isinstance(keyword, str) or len(keyword) > KEYWORD_MAX):
        fields["keyword"] = f"关键词长度不得超过 {KEYWORD_MAX} 字符"
    if fields:
        raise _fields_error(fields)

    conditions = [Product.status != "deleted"]  # 默认排除软删（契约口径）
    if school_id:
        conditions.append(Product.school_id == school_id)
    if status:
        conditions.append(Product.status == status)
    if moderation_status:
        conditions.append(Product.moderation_status == moderation_status)
    if keyword:
        pattern = (
            "%"
            + keyword[:KEYWORD_MAX].replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
            + "%"
        )
        conditions.append(Product.title.like(pattern, escape="\\"))
    count_sq = _active_order_count_sq()
    base = db.session.query(Product, count_sq).filter(*conditions)
    total = db.session.query(func.count(Product.id)).filter(*conditions).scalar()
    rows = (
        base.order_by(Product.created_at.desc(), Product.id.desc())
        .options(*SUMMARY_LOADS)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "items": [
            _admin_product_item(product, int(count or 0)) for product, count in rows
        ],
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": (total + page_size - 1) // page_size,
    }


def _validate_takedown_payload(payload: dict) -> tuple[str, str | None]:
    """takedown 请求体复验：action 枚举 + reason 条件（force_off 必填）。"""
    if not isinstance(payload, dict):
        raise _fields_error({"body": "请求体必须为 JSON 对象"})
    action = payload.get("action")
    reason = payload.get("reason")
    fields: dict[str, str] = {}
    if action not in _TAKEDOWN_ACTIONS:
        fields["action"] = "action 取值非法"
    if action == "force_off":
        if not isinstance(reason, str) or not 1 <= len(reason) <= 200:
            fields["reason"] = "请填写原因（1–200 字符）"
    elif reason is not None and (not isinstance(reason, str) or len(reason) > 200):
        fields["reason"] = "原因不得超过 200 字符"
    if fields:
        raise _fields_error(fields)
    return action, reason


def _admin_product_or_404(product_id: int) -> Product:
    """管理侧商品装载：不存在或已软删一律 404/9002（不可操作目标）。"""
    product = db.session.get(Product, product_id)
    if product is None or product.status == "deleted":
        raise product_not_found()
    return product


def admin_takedown(admin: User, product_id: int, payload: dict) -> dict:
    """强制下架 / 恢复 / 误报放行（FR-ADM-03 + 需求「驳回误报」）。

    校验链：9001 → 404/9002 → 409/9003(状态域)。锁序（R7 卖家单用户
    入口）：卖家行 FOR UPDATE（认证态当前读）→ 商品行 FOR UPDATE →
    锁后复核状态域（竞态败者 9003）；restore 再锁定当前读活跃订单分叉：
    有活跃单 → trading（NFR-10 零重复下单面）；无活跃单且卖家 approved
    且同商品校 → on_sale；未认证或异校 → 保持 off_sale（不代为上架）。
    moderation：force_off 时 pending_review→handled；restore/dismiss →
    normal（恢复 = 撤销处置）。写日志；状态迁移 commit 后 emit
    STATUS_CHANGED + 失效缓存（先 commit 后 emit 既有纪律）。
    """
    action, reason = _validate_takedown_payload(payload)
    product = _admin_product_or_404(product_id)
    # 锁序：卖家行 → 商品行（SQLite FOR UPDATE 为 no-op，复核承担语义；
    # 真实 MySQL 交错验证移交 int5）
    seller = db.session.execute(
        db.select(User).where(User.id == product.seller_id).with_for_update()
    ).scalar_one()
    product = db.session.execute(
        db.select(Product).where(Product.id == product_id).with_for_update()
        .execution_options(populate_existing=True)  # 覆盖提示读留在 identity map 的旧态
    ).scalar_one()
    if product is None or product.status == "deleted":
        raise product_not_found()

    old_status = product.status
    if action == "force_off":
        if product.status not in ("on_sale", "trading"):
            raise ApiError(ErrorCode.CONFLICT)
        product.status = "off_sale"
        product.forced_off = True
        if product.moderation_status == "pending_review":
            product.moderation_status = "handled"
        admin_log_service.record_admin_log(
            admin, "product", product.id, f"商品 {product.title}", "force_off",
            reason=reason,
        )
        db.session.commit()
    elif action == "restore":
        if not (product.status == "off_sale" and product.forced_off):
            raise ApiError(ErrorCode.CONFLICT)  # 卖家主动下架不归管理员恢复
        product.forced_off = False
        has_active_order = (
            db.session.execute(
                db.select(Order.id)
                .where(
                    Order.product_id == product.id,
                    Order.status.in_(("pending_payment", "paid")),
                )
                .with_for_update()
            ).first()
            is not None
        )
        if has_active_order:
            product.status = "trading"  # 活跃单分叉（交易冻结解除）
        elif (
            seller is not None
            and seller.auth_status == "approved"
            and seller.school_id == product.school_id
        ):
            product.status = "on_sale"
        # 未认证或异校：保持 off_sale（等卖家重新认证后自行上架）
        if product.moderation_status in ("pending_review", "handled"):
            product.moderation_status = "normal"  # 恢复 = 撤销处置
        admin_log_service.record_admin_log(
            admin, "product", product.id, f"商品 {product.title}", "restore",
            reason=reason,
        )
        db.session.commit()
    else:  # dismiss：仅置 normal，不动 status/forced_off
        if product.moderation_status != "pending_review":
            raise ApiError(ErrorCode.CONFLICT)
        product.moderation_status = "normal"
        admin_log_service.record_admin_log(
            admin, "product", product.id, f"商品 {product.title}", "dismiss",
            reason=reason,
        )
        db.session.commit()

    db.session.refresh(product)
    invalidate_detail_cache(product)
    if product.status != old_status:
        events.emit(events.PRODUCT_STATUS_CHANGED, product, old_status)
    return _admin_product_item(product, *_single_active_count(product.id))


def _validate_delete_payload(payload: dict) -> str:
    """管理员删除 reason 必填 1–200（FR-ADM-03/09 留痕）。"""
    if not isinstance(payload, dict):
        raise _fields_error({"body": "请求体必须为 JSON 对象"})
    reason = payload.get("reason")
    if not isinstance(reason, str) or not 1 <= len(reason) <= 200:
        raise _fields_error({"reason": "请填写原因（1–200 字符）"})
    return reason


def admin_delete(admin: User, product_id: int, payload: dict) -> dict:
    """管理员删除（软删，事件/缓存联动复用 b2 既有链路）。

    校验链：9001(reason 必填 1–200) → 404/9002 → 409/9003（sold 不可删
    与卖家侧同口径；存在 pending_payment/paid 活跃单即禁删——判据为活跃
    订单而非商品状态，off_sale 且有活跃单同样禁删）。商品行 FOR UPDATE
    后锁定当前读活跃订单；写日志（action=delete_product + reason）。
    """
    reason = _validate_delete_payload(payload)
    product = _admin_product_or_404(product_id)
    if product.status == "sold":
        raise ApiError(ErrorCode.CONFLICT)  # sold 不可删
    product = db.session.execute(
        db.select(Product).where(Product.id == product_id).with_for_update()
    ).scalar_one()
    _assert_no_active_order_locked(product_id, "商品存在进行中订单，暂不可删除")
    product.status = "deleted"
    admin_log_service.record_admin_log(
        admin, "product", product.id, f"商品 {product.title}", "delete_product",
        reason=reason,
    )
    db.session.commit()
    invalidate_detail_cache(product)
    events.emit(events.PRODUCT_DELETED, product.id)
    return {"id": product.id, "deleted": True}


# ---- b2be2 接口（Interfaces 节钉死签名；显式 scope 参数，不读 g）----


def has_on_sale_products(school_id: int | None, *, scope_all: bool = False) -> bool:
    """判断当前作用域是否有在售商品，用于识别空向量索引。"""
    stmt = db.select(Product.id).where(Product.status == "on_sale").limit(1)
    if not scope_all:
        stmt = stmt.where(Product.school_id == school_id)
    return db.session.scalar(stmt) is not None


def get_on_sale_by_ids(
    school_id: int | None, ids: list[int], *, scope_all: bool = False
) -> list[Product]:
    """按传入 id 顺序返回本校（或 scope_all 全部）在售商品；供向量召回后精筛。

    与列表同一组 ``SUMMARY_LOADS`` 预载：召回 90 件时 ``to_summary_dict``
    不再逐件懒加载 seller(.avatar)/category/campus/product_images(.image)
    （否则 90 件 ≈ 360 条额外 SELECT，撞 NFR-01/04 预算）。
    """
    if not ids:
        return []
    stmt = (
        db.select(Product)
        .options(*SUMMARY_LOADS)
        .where(Product.id.in_(ids), Product.status == "on_sale")
    )
    if not scope_all:
        stmt = stmt.where(Product.school_id == school_id)
    products = db.session.execute(stmt).scalars().all()
    by_id = {p.id: p for p in products}
    return [by_id[i] for i in ids if i in by_id]


def list_on_sale_random(
    school_id: int | None, exclude_ids: list[int], limit: int, *, scope_all: bool = False
) -> list[Product]:
    """随机补足：id 池抽样（量小池浅，避免方言差异的 RAND()）。

    取实体时套同一组 ``SUMMARY_LOADS`` 预载（推荐 40 件冷启动路径无 N+1）。
    """
    if limit <= 0:
        return []
    stmt = db.select(Product.id).where(Product.status == "on_sale").limit(500)
    if not scope_all:
        stmt = stmt.where(Product.school_id == school_id)
    if exclude_ids:
        stmt = stmt.where(~Product.id.in_(exclude_ids))
    pool = list(db.session.execute(stmt).scalars())
    random.shuffle(pool)
    chosen = pool[:limit]
    return get_on_sale_by_ids(school_id, chosen, scope_all=scope_all)


def get_active_by_id(product_id: int) -> Product | None:
    """任意非 deleted 商品（含本校校验由调用方 scope 决定）。"""
    product = db.session.get(Product, product_id)
    if product is None or product.status == "deleted":
        return None
    return product
