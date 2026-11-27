"""行为流水与用户画像更新（b2be2）：点击 0.82 / 收藏 0.70，购买 0.55 属 b3。

规则（需求「用户画像更新」节，任务卡钉死）：

1. **流水无条件记录**（``user_behaviors`` 只增不改）；
2. 同一 (user_id, product_id, action) 24h 内第二次起**跳过画像更新**
   （流水照记）；
3. 更新公式 ``new = product_vec × (1-w) + old × w``；无画像时
   ``new = product_vec``（w=0 特例，避免零向量污染）；
4. **L2 归一化**后 upsert ``user_profiles``（模长恒 1，与 Chroma 余弦
   距离同构），``behavior_count`` 递增（用于判断脱离冷启动）。

取消收藏（favorited=False）仅记流水、不更新画像——权重公式只会把画像
拉向商品，没有「拉离」语义（任务卡未定义负向更新，b3 购买接入时再议）。
商品向量缺失时先以 ``is_available()`` 发起轻量向量化探测，可用才现场 ``embed_texts`` 补算。
探测失败直接跳过（流水照记、画像跳过、不报错），避免请求线程内最长约 20s 的现场补算阻塞详情
响应（契约：画像记录不影响响应延迟）；探测可用但补算失败同样跳过
（向量侧已有重试队列补偿，此处不重复入队）。

陈旧画像防御（B-2 / S-3）：旧画像与新商品向量必须**同维且同模型**才能
混合——混维写库会让 Chroma 查询抛维度错误、该用户推荐永久降级。任一
不符即整条丢弃旧画像（``new = product_vec``、``behavior_count = 1``）并
记 error 日志；``dim`` 字段一律写真实向量长度，不写配置值。

熔断短路（S-4 保守缓解）：Mongo 故障期每次详情同步写画像最坏多付 2s
（``serverSelectionTimeoutMS``），与 NFR-02 冲突。模块级**连续**失败计数 +
冷却窗口：连续失败达阈值（3 次）才开启熔断——单次瞬时抖动不再影响同进程
其他用户；冷却期（30s）内直接跳过行为写入（仅 debug 日志），期满自动
**半开**：放行 1 次真实探测尝试，成功即清零关闭，失败则续期下一窗口。
不改同步语义，不加线程。
"""

from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

from flask import current_app

from src.common import embedding_client, mongo_client, redis_client
from src.common.auth import scoped_key
from src.common.redis_client import PRODUCT_DB_OFFSET
from src.services.vector_service import CST, build_text, now_cst

logger = logging.getLogger(__name__)

# 行为权重（需求「用户画像更新」节；purchase 0.55 属 b3 ORDER_PAID 接入）
ACTION_WEIGHTS = {"view": 0.82, "favorite": 0.70, "purchase": 0.55}
# 画像去重窗口（小时）：同 (user, product, action) 窗口内只更新一次画像
DEDUP_HOURS = 24
# 并发画像更新乐观锁最大重试次数（同毫秒并发建档/更新防丢更新）
PROFILE_UPDATE_MAX_RETRIES = 6
# 排空待处理更新时的最大 CAS 重试次数（有界且留足并发余量）
DRAIN_UPDATE_MAX_RETRIES = 12

# 熔断参数（S-4）：连续失败达阈值后冷却 N 秒，期间行为写入直接跳过；
# 冷却期满自动半开（放行一次真实尝试，失败续期、成功关闭）。
BREAKER_THRESHOLD = 3
BREAKER_COOLDOWN_S = 30.0

_failures = 0
_open_until = 0.0


def _circuit_open() -> bool:
    """熔断是否仍生效：未达阈值或冷却期满（半开）均返回 False。"""
    return _failures >= BREAKER_THRESHOLD and time.monotonic() < _open_until


def _note_failure(exc: Exception) -> None:
    """记一次失败；连续失败达阈值才开启冷却窗口（S-4 粒度收窄）。"""
    global _failures, _open_until
    _failures += 1
    if _failures < BREAKER_THRESHOLD:
        logger.warning(
            "行为写入失败（连续 %s 次，未达熔断阈值 %s）: %s",
            _failures,
            BREAKER_THRESHOLD,
            exc,
        )
        return
    _open_until = time.monotonic() + BREAKER_COOLDOWN_S
    logger.warning(
        "行为写入失败，画像写入熔断 %ss（连续失败 %s 次）: %s",
        BREAKER_COOLDOWN_S,
        _failures,
        exc,
    )


def _note_success() -> None:
    global _failures, _open_until
    _failures = 0
    _open_until = 0.0


def _reset_circuit_for_tests() -> None:
    """仅供测试：清空熔断状态。"""
    _note_success()


def _collections():
    database = mongo_client.get_db()
    return database["user_behaviors"], database["user_profiles"]


def _product_vector(product) -> tuple[list[float], str] | None:
    """取商品向量和生成模型：Mongo 优先，缺失时探测后现场补算。

    探测或补算失败时返回 None，保留行为流水并跳过画像更新。
    """
    collection = mongo_client.get_db()["product_vectors"]
    doc = collection.find_one({"product_id": int(product.id)})
    if doc is not None and doc.get("model"):
        stored = list(doc["vector"])
        if len(stored) == current_app.config["EMBEDDING_DIM"]:
            return stored, doc["model"]
        logger.error(
            "商品存量向量维度不符，画像改用现场补算 product_id=%s got=%s expect=%s",
            product.id,
            len(stored),
            current_app.config["EMBEDDING_DIM"],
        )
    available, _ = embedding_client.is_available()
    if not available:
        logger.warning(
            "商品向量缺失且 embedding 不可用，画像更新跳过"
        )
        return None
    try:
        category = product.category
        category_name = category.name if category is not None else ""
        vector = embedding_client.embed_texts([build_text(product, category_name)])[0]
    except Exception as exc:  # noqa: BLE001 - 补算失败：跳过本次画像更新
        logger.warning(
            "商品向量补算失败，画像更新跳过: %s", embedding_client.summarize_error(exc)
        )
        return None
    dim = current_app.config["EMBEDDING_DIM"]
    if len(vector) != dim:
        logger.error("商品向量补算维度不符，画像更新跳过 product_id=%s", product.id)
        return None
    return vector, embedding_client.active_model()


def _l2_normalize(vector: list[float]) -> list[float]:
    """L2 归一化（模长恒 1，AC-08）；零向量防御性原样返回。"""
    norm = math.sqrt(sum(component * component for component in vector))
    if norm == 0:
        return vector
    return [component / norm for component in vector]


def _invalidate_home_cache(school_id: int, user_id: int) -> None:
    """画像真实更新后主动失效首页推荐缓存；Redis 异常只记警告，不阻断也不计入 Mongo 熔断。"""
    key = scoped_key("product:home", school_id, user_id)
    try:
        redis_client.get_redis(PRODUCT_DB_OFFSET).delete(key)
    except Exception as exc:  # noqa: BLE001 - Redis 降级：不影响行为写入与 Mongo 熔断计数
        logger.warning("首页推荐缓存失效失败 key=%s: %s", key, exc)


@dataclass(frozen=True)
class _ProfileUpdateItem:
    """单笔待折入用户画像的行为更新载荷（实时或 pending 重放同构）。"""

    school_id: int
    product_id: int
    action: str
    weight: float
    product_vector: list[float]
    model: str
    occurred_at: datetime
    behavior_id: object | None = None
    pending_id: object | None = None
    check_behavior_expiry: bool = False
    legacy_dedup_hit: bool = False


def _profile_doc_id(user_id: int) -> str:
    """确定性画像文档主键：依赖 Mongo 原生 _id 唯一性，不依赖二级索引是否已建。"""
    return f"user:{user_id}"


def _claim_key(action: str, product_id: int) -> str:
    return f"{action}:{product_id}"


def _parse_timestamp(raw: object) -> datetime | None:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=CST)
    if isinstance(raw, str) and raw:
        try:
            parsed = datetime.fromisoformat(raw)
        except ValueError:
            return None
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=CST)
    return None


def _parse_claim_time(entry: object) -> datetime | None:
    raw = entry.get("at") if isinstance(entry, dict) else entry
    return _parse_timestamp(raw)


def _prune_claims(claims: object, cutoff: datetime) -> dict[str, dict]:
    """清理超过 24h 的旧认领键，保持单文档紧凑。"""
    if not isinstance(claims, dict):
        return {}
    pruned: dict[str, dict] = {}
    for key, entry in claims.items():
        ts = _parse_claim_time(entry)
        if ts is None or ts < cutoff:
            continue
        if isinstance(entry, dict):
            pruned[key] = dict(entry)
        else:
            pruned[key] = {"at": ts.isoformat()}
    return pruned


def _is_claimed(
    claims: dict[str, dict],
    item: _ProfileUpdateItem,
    cutoff: datetime,
    behaviors,
) -> bool:
    """判定 (action, product_id) 在 24h 窗口内是否已被原子认领。"""
    entry = claims.get(_claim_key(item.action, item.product_id))
    if entry is None:
        return False
    ts = _parse_claim_time(entry)
    if ts is None or ts < cutoff:
        return False
    if item.check_behavior_expiry and isinstance(entry, dict):
        owner_id = entry.get("behavior_id")
        if owner_id is not None:
            owner = behaviors.find_one({"_id": owner_id})
            if owner is not None:
                owner_ts = _parse_timestamp(owner.get("created_at"))
                if owner_ts is not None and owner_ts < cutoff:
                    return False
    return True


def _profile_cas_filter(
    user_id: int, profile: dict
) -> tuple[dict, int | None]:
    """构造条件更新过滤条件，同时兼容确定性 _id 与存量 ObjectId 文档。"""
    base_filter: dict = {"user_id": user_id}
    if "_id" in profile:
        base_filter["_id"] = profile["_id"]
    raw_rev = profile.get("profile_rev")
    if isinstance(raw_rev, int) and not isinstance(raw_rev, bool):
        return {**base_filter, "profile_rev": raw_rev}, raw_rev
    if "profile_rev" not in profile:
        return {**base_filter, "profile_rev": {"$exists": False}}, None
    return {**base_filter, "profile_rev": raw_rev}, None


def _pending_item_from_doc(doc: dict) -> _ProfileUpdateItem | None:
    try:
        vector = list(doc["product_vector"])
        model = str(doc["model"])
        school_id = int(doc["school_id"])
        product_id = int(doc["product_id"])
        action = str(doc["action"])
        weight = float(doc["weight"])
    except (KeyError, TypeError, ValueError):
        return None
    occurred_at = _parse_timestamp(doc.get("created_at")) or now_cst()
    return _ProfileUpdateItem(
        school_id=school_id,
        product_id=product_id,
        action=action,
        weight=weight,
        product_vector=vector,
        model=model,
        occurred_at=occurred_at,
        behavior_id=doc.get("behavior_id"),
        pending_id=doc.get("_id"),
        check_behavior_expiry=False,
    )


def _persist_pending_update(pending_col, user_id: int, item: _ProfileUpdateItem) -> None:
    """高冲突重试耗尽后落库待重放行为；确定性 _id 保证单事件幂等不重复。"""
    pending_id = (
        f"pending:{user_id}:{item.action}:{item.product_id}:{item.behavior_id}"
    )
    try:
        pending_col.insert_one(
            {
                "_id": pending_id,
                "user_id": user_id,
                "school_id": item.school_id,
                "product_id": item.product_id,
                "action": item.action,
                "weight": item.weight,
                "product_vector": list(item.product_vector),
                "model": item.model,
                "behavior_id": item.behavior_id,
                "created_at": item.occurred_at,
            }
        )
    except mongo_client.DuplicateKeyError:
        return


def _compute_next_profile(
    user_id: int,
    profile: dict | None,
    product_vector: list[float],
    model: str,
    dim: int,
    weight: float,
) -> tuple[list[float], int]:
    """根据当前画像快照计算下次写入向量与累计行为数。"""
    if profile is None:
        return product_vector, 1
    old = list(profile["vector"])
    old_model = profile.get("model")
    if len(old) != dim or len(product_vector) != dim or old_model != model:
        logger.error(
            "画像与当前向量口径不一致，丢弃旧画像 user_id=%s old_dim=%s "
            "new_dim=%s dim=%s old_model=%s current_model=%s",
            user_id,
            len(old),
            len(product_vector),
            dim,
            old_model,
            model,
        )
        return product_vector, 1
    blended = [
        product_component * (1 - weight) + old_component * weight
        for product_component, old_component in zip(product_vector, old, strict=True)
    ]
    return blended, int(profile.get("behavior_count", 0)) + 1


def _apply_profile_updates(
    user_id: int,
    live_item: _ProfileUpdateItem | None = None,
    *,
    max_retries: int = PROFILE_UPDATE_MAX_RETRIES,
    database=None,
) -> int:
    """将待处理队列与本次有效行为在单文档 CAS 中原子折入画像与 dedup_claims。

    - 首建采用确定性主键 ``_id = "user:<user_id>"``，无需依赖二级索引即可防重；
    - 更新锚定 ``_id`` 与单调递增 ``profile_rev``，兼容存量 ObjectId 文档；
    - 24h 认领表 ``dedup_claims`` 与向量/计数/修订号同一次 CAS 提交，消除并发双计；
    - 有界重试仍耗尽时，将本次有效行为写入 ``profile_pending_updates`` 供后续幂等重放。
    """
    db = database if database is not None else mongo_client.get_db()
    behaviors = db["user_behaviors"]
    profiles = db["user_profiles"]
    pending_col = db["profile_pending_updates"]

    # 仅排空路径快速短路：无 pending 时不触碰 user_profiles
    if live_item is None and pending_col.find_one({"user_id": user_id}) is None:
        return 0

    dim = current_app.config["EMBEDDING_DIM"]

    for _attempt in range(max_retries):
        pending_docs = list(
            pending_col.find({"user_id": user_id}).sort("created_at", 1)
        )
        batch: list[_ProfileUpdateItem] = []
        malformed_pending_ids: list = []
        for doc in pending_docs:
            parsed = _pending_item_from_doc(doc)
            if parsed is None or len(parsed.product_vector) != dim:
                if "_id" in doc:
                    malformed_pending_ids.append(doc["_id"])
                continue
            batch.append(parsed)
        if live_item is not None:
            batch.append(live_item)

        if not batch:
            if malformed_pending_ids:
                pending_col.delete_many({"_id": {"$in": malformed_pending_ids}})
            return 0

        profile = profiles.find_one({"user_id": user_id})
        now = now_cst()
        cutoff = now - timedelta(hours=DEDUP_HOURS)
        working_profile = profile
        claims = _prune_claims(
            profile.get("dedup_claims") if profile is not None else None, cutoff
        )
        applied_count = 0
        applied_schools: set[int] = set()
        consumed_pending_ids: list = list(malformed_pending_ids)

        has_claim_table = profile is not None and isinstance(
            profile.get("dedup_claims"), dict
        )
        for item in batch:
            legacy_skip = (
                item.pending_id is None
                and item.legacy_dedup_hit
                and profile is not None
                and not has_claim_table
            )
            if legacy_skip or _is_claimed(claims, item, cutoff, behaviors):
                if item.pending_id is not None:
                    consumed_pending_ids.append(item.pending_id)
                continue
            new_vector, behavior_count = _compute_next_profile(
                user_id,
                working_profile,
                item.product_vector,
                item.model,
                dim,
                item.weight,
            )
            normalized = _l2_normalize(new_vector)
            working_profile = {
                "vector": normalized,
                "model": item.model,
                "behavior_count": behavior_count,
            }
            if item.occurred_at >= cutoff:
                claims[_claim_key(item.action, item.product_id)] = {
                    "at": item.occurred_at.isoformat(),
                    "behavior_id": item.behavior_id,
                }
            applied_count += 1
            applied_schools.add(item.school_id)
            if item.pending_id is not None:
                consumed_pending_ids.append(item.pending_id)

        if applied_count == 0:
            if consumed_pending_ids:
                pending_col.delete_many({"_id": {"$in": consumed_pending_ids}})
            return 0

        if profile is None:
            try:
                profiles.insert_one(
                    {
                        "_id": _profile_doc_id(user_id),
                        "user_id": user_id,
                        "vector": working_profile["vector"],
                        "dim": len(working_profile["vector"]),
                        "model": working_profile["model"],
                        "behavior_count": working_profile["behavior_count"],
                        "profile_rev": applied_count,
                        "dedup_claims": claims,
                        "updated_at": now,
                    }
                )
            except mongo_client.DuplicateKeyError:
                continue
        else:
            filter_doc, raw_rev = _profile_cas_filter(user_id, profile)
            next_rev = (
                raw_rev + applied_count
                if raw_rev is not None
                else max(working_profile["behavior_count"], applied_count)
            )
            update_result = profiles.update_one(
                filter_doc,
                {
                    "$set": {
                        "vector": working_profile["vector"],
                        "dim": len(working_profile["vector"]),
                        "model": working_profile["model"],
                        "behavior_count": working_profile["behavior_count"],
                        "profile_rev": next_rev,
                        "dedup_claims": claims,
                        "updated_at": now,
                    }
                },
            )
            if update_result.modified_count == 0:
                continue

        if consumed_pending_ids:
            pending_col.delete_many({"_id": {"$in": consumed_pending_ids}})
        for sid in applied_schools:
            _invalidate_home_cache(sid, user_id)
        return applied_count

    if live_item is not None:
        _persist_pending_update(pending_col, user_id, live_item)
        logger.warning(
            "画像并发更新冲突超过最大重试次数，已暂存待重放 "
            "user_id=%s product_id=%s action=%s",
            user_id,
            live_item.product_id,
            live_item.action,
        )
    else:
        logger.warning(
            "待处理画像排空冲突超过最大重试次数，保留待后续重试 user_id=%s",
            user_id,
        )
    return 0


def drain_pending_profile_updates(user_id: int, *, database=None) -> int:
    """幂等排空指定用户的待处理画像更新，返回实际折入条数。"""
    return _apply_profile_updates(
        user_id,
        None,
        max_retries=DRAIN_UPDATE_MAX_RETRIES,
        database=database,
    )


def _clear_dedup_claim(user_id: int, claim_key: str, *, database=None) -> None:
    """取消收藏时仅原子清除该商品收藏认领，不改动向量、计数、修订号或首页缓存。"""
    db = database if database is not None else mongo_client.get_db()
    profiles = db["user_profiles"]
    for _attempt in range(PROFILE_UPDATE_MAX_RETRIES):
        profile = profiles.find_one({"user_id": user_id})
        if profile is None:
            return
        claims = profile.get("dedup_claims")
        if not isinstance(claims, dict) or claim_key not in claims:
            return
        next_claims = {key: val for key, val in claims.items() if key != claim_key}
        filter_doc, _raw_rev = _profile_cas_filter(user_id, profile)
        update_result = profiles.update_one(
            filter_doc,
            {"$set": {"dedup_claims": next_claims}},
        )
        if update_result.modified_count > 0:
            return


def _should_fast_skip_dedup(
    database,
    user_id: int,
    product_id: int,
    action: str,
    cutoff: datetime,
) -> bool:
    """已知近期存在正向流水时，若无 pending 且画像仍持有有效认领（或存量无认领表），直接短路。

    这样既避免重复行为触发无谓的向量补算，又防止同毫秒 ``favorite(True)->False->True``
    因 ``created_at`` 排序平手误伤已清除认领的再次收藏。
    """
    if database["profile_pending_updates"].find_one({"user_id": user_id}) is not None:
        return False
    profile = database["user_profiles"].find_one({"user_id": user_id})
    if profile is None:
        return False
    raw_claims = profile.get("dedup_claims")
    if not isinstance(raw_claims, dict):
        return True
    claims = _prune_claims(raw_claims, cutoff)
    return _claim_key(action, product_id) in claims


def _update_profile(
    user_id: int,
    product,
    weight: float,
    action: str,
    *,
    occurred_at: datetime | None = None,
    behavior_id: object | None = None,
    check_behavior_expiry: bool = False,
    legacy_dedup_hit: bool = False,
    database=None,
) -> None:
    """画像更新入口；向量不可得时静默跳过。"""
    result = _product_vector(product)
    if result is None:
        drain_pending_profile_updates(user_id, database=database)
        return
    product_vector, model = result
    item = _ProfileUpdateItem(
        school_id=int(product.school_id),
        product_id=int(product.id),
        action=action,
        weight=weight,
        product_vector=product_vector,
        model=model,
        occurred_at=occurred_at or now_cst(),
        behavior_id=behavior_id,
        check_behavior_expiry=check_behavior_expiry,
        legacy_dedup_hit=legacy_dedup_hit,
    )
    _apply_profile_updates(user_id, item, database=database)


def _record(user_id: int, product, action: str, source: str, favorited: bool = True) -> None:
    """流水无条件记录 + 画像 24h 去重更新（收藏取消仅记流水）。

    Mongo 故障经熔断短路（S-4）：冷却期内直接返回（仅 debug 日志），不抛异常。
    """
    if _circuit_open():
        logger.debug(
            "画像写入熔断中，跳过行为记录 user_id=%s product_id=%s action=%s",
            user_id,
            product.id,
            action,
        )
        return
    try:
        _write_behavior(user_id, product, action, source, favorited)
    except Exception as exc:  # noqa: BLE001 - 行为记录绝不影响详情响应
        _note_failure(exc)
    else:
        _note_success()


def _write_behavior(
    user_id: int, product, action: str, source: str, favorited: bool
) -> None:
    """落流水 + 按需更新画像（异常上抛给 ``_record`` 的熔断兜底）。"""
    weight = ACTION_WEIGHTS[action]
    database = mongo_client.get_db()
    behaviors = database["user_behaviors"]
    occurred_at = now_cst()
    cutoff = occurred_at - timedelta(hours=DEDUP_HOURS)
    dedup_hit = False
    # 取消收藏不更新画像，也不参与去重判定（B-W-2：取消不是同一行为方向，
    # 不得吃掉 24h 窗口）；其余按 (user, product, action) 最近一条的方向判定。
    if favorited or action != "favorite":
        # 有界查询：find_one + sort/limit(1) 只回最近一条；**不得**依赖
        # 游标真值判定（pymongo.Cursor 无 __bool__/__len__，空游标恒为真，
        # `if cursor:` + max() 会在首次行为时抛 ValueError 并吞掉流水）。
        latest = behaviors.find_one(
            {
                "user_id": user_id,
                "product_id": int(product.id),
                "action": action,
                "created_at": {"$gte": cutoff},
            },
            sort=[("created_at", -1)],
        )
        if latest is not None:
            dedup_hit = latest.get("favorited", True)
    record = {
        "user_id": user_id,
        "product_id": int(product.id),
        "action": action,
        "weight": weight,
        "school_id": int(product.school_id),
        "source": source,
        "created_at": occurred_at,
    }
    if action == "favorite":
        record["favorited"] = favorited  # 方向入流水：去重按最近方向判定
    insert_result = behaviors.insert_one(record)
    behavior_id = getattr(insert_result, "inserted_id", None)
    if dedup_hit and _should_fast_skip_dedup(
        database, user_id, int(product.id), action, cutoff
    ):
        logger.info(
            "画像 24h 去重跳过（流水已记）user_id=%s product_id=%s action=%s",
            user_id,
            product.id,
            action,
        )
        return
    if not favorited:
        # 取消收藏：先排空可能滞留的先前正向 pending，再清收藏认领以保留「取消后可再收藏」语义
        drain_pending_profile_updates(user_id, database=database)
        _clear_dedup_claim(
            user_id, _claim_key("favorite", int(product.id)), database=database
        )
        return  # 取消收藏：仅流水，不更新画像
    _update_profile(
        user_id,
        product,
        weight,
        action,
        occurred_at=occurred_at,
        behavior_id=behavior_id,
        check_behavior_expiry=not dedup_hit,
        legacy_dedup_hit=dedup_hit,
        database=database,
    )


def record_view(user_id: int, product) -> None:
    """点击行为（PRODUCT_VIEWED 订阅入口）：流水 + 画像（w=0.82）。"""
    _record(user_id, product, "view", source="detail")


def record_favorite(user_id: int, product, favorited: bool) -> None:
    """收藏/取消行为（FAVORITE_CHANGED 订阅入口）：流水；仅收藏更新画像。"""
    _record(user_id, product, "favorite", source="favorite", favorited=favorited)


def record_purchase(user_id: int, product) -> None:
    """购买行为（ORDER_PAID 订阅入口）：流水 + 画像（w=0.55）。

    触发时点为支付成功（pay-status 推进 commit 后，决策点 12）；下单/取消/
    超时不触发；已支付协商取消不回滚画像（需求无回滚设计，YAGNI 备案）。
    24h 去重沿用既有 (user_id, product_id, action) 口径。
    """
    _record(user_id, product, "purchase", source="order")
