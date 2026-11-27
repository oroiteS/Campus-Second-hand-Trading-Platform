"""首页推荐服务（b2be2）：画像召回 32 + 随机补 8，冷启动全随机 40。

流程（契约 §3.5 / 需求「首页推荐」节）：缓存未命中（或 ``refresh=True``）
时计算——① ``user_profiles`` 无文档（冷启动）→ 全随机 40；② 有画像 →
Chroma ``query(user_vector, n_results=90, where 本校+on_sale+画像模型)`` 召回 →
过滤自己发布 / 非 on_sale（保底）/ 批内 id 去重 → 取前 32 → 随机补足缺
口 → 合并（不足即实际数）；③ 写缓存 ``product:home:{school}:{user}``
（``scoped_key``，商品库 offset=2）TTL 300s。随机路径（冷启动 / 随机
补足 / 降级）均排除自家在售商品（需求「首页推荐排除自己发布」）。

降级矩阵：embedding / chroma / mongo 任一不可用 → 全随机 + ``degraded:
true`` + reason（固定对外文案，异常/主机/端口只进 ``logger.warning``；
**Redis 不可用 → 跳过缓存直算，不算 degraded**）；管理员 → ``{"items": []}``
（无推荐语义）。「纯随机冒充推荐」反目标：有画像用户必经画像向量召回
路径，全随机仅出现在冷启动与显式降级。
"""

from __future__ import annotations

import json
import logging

from flask import current_app, g

from src.common import chroma_client, embedding_client, mongo_client, redis_client
from src.common.auth import scoped_key
from src.common.deadline import call_with_deadline, request_budget
from src.common.redis_client import PRODUCT_DB_OFFSET
from src.model import Product, db
from src.services import behavior_service, product_service
from src.services.degradation import (
    EMBEDDING_UNAVAILABLE_REASON,
    PROFILE_STORE_UNAVAILABLE_REASON,
    RECALL_DEGRADED_REASON,
)

logger = logging.getLogger(__name__)

# 配比常量（AC-07）：画像召回目标 / 总数 / 缓存 TTL / 召回候选数
PROFILE_TARGET = 32
FEED_TOTAL = 40
CACHE_TTL_S = 300
RECALL_LIMIT = 90


def _cache_key(user) -> str:
    """``product:home:{school}:{user}``（scoped_key 含 school 与 user）。"""
    return scoped_key("product:home", g.school_id, user.id)


def _serialize(products: list) -> list[dict]:
    return [p.to_summary_dict() for p in products]


def _own_on_sale_ids(user) -> list[int]:
    """用户全部自家 on_sale 商品 id（随机路径排除自家发布，需求「首页推荐」节）。"""
    rows = db.session.query(Product.id).filter_by(seller_id=user.id, status="on_sale").all()
    return [row[0] for row in rows]


def _random_feed(exclude_ids: list[int], limit: int = FEED_TOTAL) -> list:
    return product_service.list_on_sale_random(g.school_id, exclude_ids, limit, scope_all=False)


def _read_cache(user) -> dict | None:
    """读缓存；Redis 不可用返回 None（直算，不算 degraded）。"""
    try:
        raw = redis_client.get_redis(PRODUCT_DB_OFFSET).get(_cache_key(user))
    except Exception as exc:  # noqa: BLE001 - Redis 降级：跳过缓存
        logger.warning("推荐缓存读取失败，直算 key=%s: %s", _cache_key(user), exc)
        return None
    if raw is None:
        return None
    try:
        cached = json.loads(raw)
        if isinstance(cached, dict) and isinstance(cached.get("items"), list):
            return cached
        return None
    except (TypeError, ValueError):
        logger.warning("推荐缓存反序列化失败，按未命中处理 key=%s", _cache_key(user))
        return None


def _write_cache(
    user, items: list[dict], model: str, profile_version: str | None = None
) -> None:
    try:
        redis_client.get_redis(PRODUCT_DB_OFFSET).setex(
            _cache_key(user),
            CACHE_TTL_S,
            json.dumps(
                {"model": model, "profile_version": profile_version, "items": items},
                ensure_ascii=False,
            ),
        )
    except Exception as exc:  # noqa: BLE001 - 缓存降级：可用性优先
        logger.warning("推荐缓存写入失败 key=%s: %s", _cache_key(user), exc)


def _profile_version(profile: dict | None) -> str | None:
    """提取画像版本签名：优先单调递增的 profile_rev，兼容存量无该字段画像与冷启动。"""
    if profile is None:
        return None
    profile_rev = profile.get("profile_rev")
    if isinstance(profile_rev, int) and not isinstance(profile_rev, bool):
        return f"rev:{profile_rev}"
    behavior_count = profile.get("behavior_count")
    updated_at = profile.get("updated_at")
    if behavior_count is None and updated_at is None:
        return None
    updated_str = (
        updated_at.isoformat()
        if hasattr(updated_at, "isoformat")
        else ("" if updated_at is None else str(updated_at))
    )
    count_str = "" if behavior_count is None else str(int(behavior_count))
    return f"{count_str}:{updated_str}"


def _profile_vector(user_id: int) -> tuple[list[float], str | None, str | None] | None:
    """读画像向量与版本签名；无文档返回 None（冷启动），故障上抛（降级矩阵处理）。"""
    profiles = mongo_client.get_db()["user_profiles"]
    profile = call_with_deadline(lambda _: profiles.find_one({"user_id": user_id}), 3.0)
    if profile is None:
        return None
    return list(profile["vector"]), profile.get("model"), _profile_version(profile)


def _recall_by_profile(user_vector: list[float], model: str) -> list[int]:
    """按画像模型召回同校在售商品 ID，去重并保留排名。"""
    where = {"$and": [{"school_id": int(g.school_id)}, {"status": "on_sale"}, {"model": model}]}
    response = chroma_client.get_collection().query(
        query_embeddings=[user_vector], n_results=RECALL_LIMIT, where=where
    )
    return list(dict.fromkeys(int(item_id) for item_id in response["ids"][0]))


def _degraded_random(user, reason: str) -> dict:
    logger.info("推荐降级 user_id=%s: %s", user.id, reason)
    items = _serialize(_random_feed(_own_on_sale_ids(user)))
    return {
        "items": items,
        "degraded": True,
        "degraded_reason": reason,
    }


def _probe_chroma(user) -> dict | None:
    """轻量校验 Chroma 可用性；异常时返回降级随机响应。"""
    try:
        chroma_client.get_collection().count()
    except Exception as exc:  # noqa: BLE001 - Chroma 不可用
        logger.warning(
            "推荐降级 user_id=%s：向量库异常 %s: %s", user.id, type(exc).__name__, exc
        )
        return _degraded_random(user, RECALL_DEGRADED_REASON)
    return None


def _drain_pending_in_context(app, user_id: int) -> int:
    with app.app_context():
        return behavior_service.drain_pending_profile_updates(user_id)


def _probe_profile_and_embedding(
    user,
) -> tuple[tuple[list[float], str | None, str | None] | None, dict | None]:
    """按 Mongo → Embedding 顺序探测依赖；任一失败直接返回降级响应。"""
    try:
        pending_col = mongo_client.get_db()["profile_pending_updates"]
        has_pending = (
            call_with_deadline(lambda _: pending_col.find_one({"user_id": user.id}), 3.0)
            is not None
        )
        if has_pending:
            app = current_app._get_current_object()
            call_with_deadline(
                lambda _: _drain_pending_in_context(app, user.id), 3.0
            )
        profile = _profile_vector(user.id)
    except Exception as exc:  # noqa: BLE001 - Mongo 不可用
        logger.warning(
            "推荐降级 user_id=%s：画像存储异常 %s: %s", user.id, type(exc).__name__, exc
        )
        return None, _degraded_random(user, PROFILE_STORE_UNAVAILABLE_REASON)
    available, _ = embedding_client.is_available()
    if not available:
        return None, _degraded_random(user, EMBEDDING_UNAVAILABLE_REASON)
    return profile, None


def _compute(user, cached: dict | None = None) -> dict:
    """校验依赖和暖缓存（含模型与画像版本），按需重算并刷新。"""
    profile, degraded = _probe_profile_and_embedding(user)
    if degraded is not None:
        return degraded
    model = embedding_client.active_model()
    if cached is not None or profile is None:
        degraded = _probe_chroma(user)
        if degraded is not None:
            return degraded
    recalled = []
    current_profile_version: str | None = None
    if profile is not None:
        vector, profile_model, current_profile_version = profile
        if not profile_model or profile_model != model:
            return _degraded_random(user, RECALL_DEGRADED_REASON)
        try:
            ids = _recall_by_profile(vector, profile_model)
        except Exception as exc:  # noqa: BLE001 - Chroma 不可用或索引不兼容
            logger.warning("推荐画像召回失败: %s", embedding_client.summarize_error(exc))
            return _degraded_random(user, RECALL_DEGRADED_REASON)
        products = product_service.get_on_sale_by_ids(g.school_id, ids, scope_all=False)
        if not products and product_service.has_on_sale_products(g.school_id):
            return _degraded_random(user, RECALL_DEGRADED_REASON)
        recalled = [p for p in products if p.seller_id != user.id][:PROFILE_TARGET]

    if (
        cached is not None
        and cached.get("model") == model
        and cached.get("profile_version") == current_profile_version
    ):
        items = cached["items"]
        cached_ids = [item["id"] for item in items]
        current = product_service.get_on_sale_by_ids(g.school_id, cached_ids, scope_all=False)
        if len(current) == len(cached_ids) and all(p.seller_id != user.id for p in current):
            return {"items": items}

    exclude_ids = list({*_own_on_sale_ids(user), *(p.id for p in recalled)})
    random_fill = _random_feed(exclude_ids, FEED_TOTAL - len(recalled))
    items = _serialize(recalled + random_fill)
    _write_cache(user, items, model, current_profile_version)
    return {"items": items}


def home_feed(user, refresh: bool = False) -> dict:
    """管理员返回空列表，学生可用 refresh 强制换一批。"""
    if user.role == "admin":
        return {"items": []}
    with request_budget(10.0):
        return _compute(user, None if refresh else _read_cache(user))
