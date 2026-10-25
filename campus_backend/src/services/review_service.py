"""评价域服务（b3be）：订单评价 + 卖家信誉分重算 + 评价库缓存。

事务与缓存口径（任务卡「内部行为契约」）：

- **单事务**：写评价 + ``AVG(rating)`` 两位小数回写 ``users.credit_score``
  （决策点 18：全量重算、增量触发）；Redis 评价库 stats HASH 重写与列表
  缓存失效在 commit 后（缓存非事务资源，失败降级容忍）。
- **信誉分行锁**：回写前 ``SELECT ... FOR UPDATE`` 锁卖家行——并发评价同
  一卖家时后到事务阻塞至前序提交，AVG 快照不漂移（审查重点 5）。
- **一单一评**：uk_order 兜底，IntegrityError 转 9003；重复评价同语义。
- **评价窗口**：``completed_at + REVIEW_WINDOW_DAYS``，超窗 4001
  （``ORDER_REVIEW_WINDOW_EXPIRED``，契约 0.4.0）。
- 评价键（评价库 ``REVIEW_DB_OFFSET``）：
  ``review:user:{id}:page:{n}``（STRING JSON TTL 300s，维度修正备案：
  需求键表写 product，接口落位用户主页故按 user）、
  ``review:user:{id}:stats``（HASH count/average/1..5）。
"""

import json
import logging
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from flask import current_app
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from src.common import redis_client
from src.common.auth import scoped_key
from src.common.errors import ApiError, ErrorCode
from src.common.redis_client import REVIEW_DB_OFFSET
from src.model import Review, User, as_cst, cst_now, db
from src.services.order_service import admin_rejected, get_buyer_order

logger = logging.getLogger(__name__)

RATING_MIN, RATING_MAX = 1, 5
CONTENT_MAX = 500
# 评价列表缓存 TTL（契约 GET /users/{id}/reviews 描述钉死 300s）
LIST_CACHE_TTL = 300
# 平均分两位小数
_AVERAGE_QUANT = Decimal("0.01")

REVIEW_ITEM_LOADS = (
    selectinload(Review.reviewer).selectinload(User.avatar),
    selectinload(Review.product),
)


# ---- 缓存键（评价库）----


def review_list_cache_key(user_id: int, page: int) -> str:
    return scoped_key("review:user", user_id, f"page:{page}")


def review_stats_key(user_id: int) -> str:
    return scoped_key("review:user", user_id, "stats")


# ---- 统计计算（DB 权威口径）----


def _compute_stats(user_id: int) -> dict:
    """该用户收到的全部评价聚合：count / average（两位小数）/ 1..5 分布。

    平均分 ``Decimal`` 相除后 ``ROUND_HALF_UP`` 量化（禁 float 直算漂移）；
    无评价 average 为 None（契约 nullable，前端展示「暂无」）。
    """
    rows = db.session.execute(
        db.select(Review.rating, func.count(Review.id))
        .where(Review.reviewee_id == user_id)
        .group_by(Review.rating)
    ).all()
    distribution = {str(star): 0 for star in range(1, 6)}
    count = 0
    weighted_total = 0
    for rating, n in rows:
        distribution[str(rating)] = int(n)
        count += int(n)
        weighted_total += int(rating) * int(n)
    average = None
    if count:
        average = float(
            (Decimal(weighted_total) / Decimal(count)).quantize(
                _AVERAGE_QUANT, rounding=ROUND_HALF_UP
            )
        )
    return {"count": count, "average": average, "distribution": distribution}


def _stats_from_hash(raw: dict) -> dict:
    """stats HASH → ReviewStats 形态（average 空串 = 无评价 null）。"""
    raw_average = raw.get("average")
    return {
        "count": int(raw.get("count", 0)),
        "average": float(raw_average) if raw_average not in ("", None) else None,
        "distribution": {
            str(star): int(raw.get(str(star), 0)) for star in range(1, 6)
        },
    }


def _write_stats_cache(user_id: int, stats: dict) -> None:
    """重写 stats HASH（评价提交后调用；失败降级容忍，下次读回源 DB）。"""
    try:
        redis_client.get_redis(REVIEW_DB_OFFSET).hset(
            review_stats_key(user_id),
            mapping={
                "count": stats["count"],
                "average": "" if stats["average"] is None else stats["average"],
                **stats["distribution"],
            },
        )
    except Exception as exc:  # noqa: BLE001 - 缓存降级：可用性优先
        current_app.logger.warning(
            "评价统计缓存写入失败（降级容忍）user_id=%s: %s", user_id, exc
        )


def _invalidate_list_cache(user_id: int) -> None:
    """失效该用户评价列表分页缓存（page:* 全部；评价库键空间小，KEYS 可接受）。"""
    try:
        client = redis_client.get_redis(REVIEW_DB_OFFSET)
        prefix = f"{review_list_cache_key(user_id, '')}*"
        keys = client.keys(prefix)
        if keys:
            client.delete(*keys)
    except Exception as exc:  # noqa: BLE001
        current_app.logger.warning(
            "评价列表缓存失效失败（降级容忍）user_id=%s: %s", user_id, exc
        )


# ---- 评价创建 ----


def create(buyer: User, order_id: int, payload: dict) -> dict:
    """提交评价（买家评卖家）：校验链 → 单事务（评价 + 信誉分）→ 缓存维护。

    校验链（契约顺序）：管理员 9003 → 订单存在且买家本人 404/9002 → 仅
    completed 可评 9003 → 字段 9001 → 一单一评 9003 → 窗口 4001。
    返回契约 ReviewItem（无事件——评价不触发画像/向量）。
    """
    if buyer.role == "admin":
        raise admin_rejected("评价")
    if not isinstance(payload, dict):
        raise ApiError(
            ErrorCode.VALIDATION_ERROR,
            data={"fields": {"body": "请求体必须为 JSON 对象"}},
        )
    order = get_buyer_order(buyer, order_id)
    if order.status != "completed":
        raise ApiError(ErrorCode.CONFLICT, message="订单完成后才能评价")

    # 字段校验前置于「一单一评」：非法参数错误码不随订单评价状态漂移
    # （G2 方案A·联调-L1/beB1-S1），completed 之前的状态检查语义不变。
    rating = payload.get("rating")
    fields: dict[str, str] = {}
    if isinstance(rating, bool) or not isinstance(rating, int) or not (
        RATING_MIN <= rating <= RATING_MAX
    ):
        fields["rating"] = "评分须为 1–5 的整数"
    content = payload.get("content")
    if content is not None and (
        not isinstance(content, str) or len(content) > CONTENT_MAX
    ):
        fields["content"] = f"评价内容不得超过 {CONTENT_MAX} 字符"
    if fields:
        raise ApiError(ErrorCode.VALIDATION_ERROR, data={"fields": fields})

    existing = db.session.query(Review.id).filter(Review.order_id == order.id).first()
    if existing is not None:
        raise ApiError(ErrorCode.CONFLICT, message="该订单已评价过")
    window_days = current_app.config["REVIEW_WINDOW_DAYS"]
    deadline = as_cst(order.completed_at) + timedelta(days=window_days)
    if cst_now() > deadline:
        raise ApiError(ErrorCode.ORDER_REVIEW_WINDOW_EXPIRED)

    review = Review(
        order_id=order.id,
        product_id=order.product_id,
        reviewer_id=buyer.id,
        reviewee_id=order.seller_id,
        rating=rating,
        content=content or None,
    )
    db.session.add(review)
    try:
        db.session.flush()
        _recalc_credit_score(order.seller_id)
        db.session.commit()
    except IntegrityError:  # uk_order 兜底（并发重复评价）
        db.session.rollback()
        raise ApiError(ErrorCode.CONFLICT, message="该订单已评价过") from None

    stats = _compute_stats(order.seller_id)
    _write_stats_cache(order.seller_id, stats)
    _invalidate_list_cache(order.seller_id)
    return review.to_item_dict()


def _recalc_credit_score(seller_id: int) -> None:
    """全量 ``AVG(rating)`` 两位小数回写 ``users.credit_score``（决策点 18）。

    先 ``SELECT ... FOR UPDATE`` 锁卖家行：并发评价同一卖家时后到事务阻塞
    至前序提交后才读 AVG，计数不漂移（SQLite 测试库忽略 FOR UPDATE，生产
    MySQL 行锁生效）。
    """
    seller = db.session.execute(
        db.select(User).where(User.id == seller_id).with_for_update()
    ).scalar_one()
    stats = _compute_stats(seller_id)
    seller.credit_score = (
        Decimal(str(stats["average"])).quantize(_AVERAGE_QUANT, rounding=ROUND_HALF_UP)
        if stats["average"] is not None
        else None
    )


# ---- 统计 / 列表（用户主页消费）----


def review_stats(user_id: int) -> dict:
    """ReviewStats 组装（缓存优先）：stats HASH 命中直转；未命中/故障回源 DB。"""
    try:
        raw = redis_client.get_redis(REVIEW_DB_OFFSET).hgetall(review_stats_key(user_id))
    except Exception as exc:  # noqa: BLE001 - 缓存降级：直查直算
        current_app.logger.warning("评价统计缓存读取失败，回源 DB user_id=%s: %s", user_id, exc)
        raw = {}
    if raw:
        return _stats_from_hash(raw)
    stats = _compute_stats(user_id)
    _write_stats_cache(user_id, stats)
    return stats


def count_reviews(user_id: int) -> int:
    """该用户收到的评价总数（分页 total；恒查库，不随列表缓存失效波动）。"""
    return (
        db.session.query(func.count(Review.id)).filter(Review.reviewee_id == user_id).scalar()
    )


def list_review_items(user_id: int, page: int, page_size: int) -> list[dict]:
    """评价列表条目（缓存优先 TTL 300s；评价提交时失效）。

    缓存只存条目 JSON（分页容器 total/pages 恒查库组装），键含 user 段。
    """
    cache_key = review_list_cache_key(user_id, page)
    try:
        raw = redis_client.get_redis(REVIEW_DB_OFFSET).get(cache_key)
    except Exception as exc:  # noqa: BLE001
        current_app.logger.warning("评价列表缓存读取失败，回源 DB key=%s: %s", cache_key, exc)
        raw = None
    if raw is not None:
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            logger.warning("评价列表缓存反序列化失败，按未命中处理 key=%s", cache_key)
    rows = (
        db.session.query(Review)
        .options(*REVIEW_ITEM_LOADS)
        .filter(Review.reviewee_id == user_id)
        .order_by(Review.created_at.desc(), Review.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    items = [r.to_item_dict() for r in rows]
    try:
        redis_client.get_redis(REVIEW_DB_OFFSET).setex(
            cache_key, LIST_CACHE_TTL, json.dumps(items, ensure_ascii=False)
        )
    except Exception as exc:  # noqa: BLE001
        current_app.logger.warning("评价列表缓存写入失败 key=%s: %s", cache_key, exc)
    return items
