"""向量搜索服务。Chroma 按学校、在售状态和模型召回，MySQL 精筛后保序分页。

向量不可用或在售商品缺少兼容索引时，按标题匹配并标记降级。
"""

from __future__ import annotations

import logging

from flask import g

from src.common import chroma_client, embedding_client
from src.common.deadline import request_budget
from src.common.errors import ApiError, ErrorCode
from src.model import Product
from src.services import product_service
from src.services.degradation import VECTOR_DEGRADED_REASON

logger = logging.getLogger(__name__)

# 召回上限：搜索召回 60 × 1.5 倍过滤损耗余量（任务卡钉死 90）
RECALL_LIMIT = 90
VECTOR_TOP_K = 60
# 指令前缀与查询的拼接分隔（Qwen3 指令感知格式：指令独占一行在前）
_INSTRUCTION_SEP = "\n"
# q 长度上限（契约 §3.0 对照表）
QUERY_MAX = 100


def _fields_error(fields: dict[str, str]) -> ApiError:
    return ApiError(ErrorCode.VALIDATION_ERROR, data={"fields": fields})


def _validate_q(q: object) -> str:
    """q 必填 1–100 字符；空白视为未填写（契约 9001）。"""
    if not isinstance(q, str):
        raise _fields_error({"q": "搜索词长度须为 1–100 字符"})
    normalized = q.strip()
    if not normalized or len(normalized) > QUERY_MAX:
        raise _fields_error({"q": "搜索词长度须为 1–100 字符"})
    return normalized


def _apply_business_filters(products: list[Product], filters: dict) -> list[Product]:
    """MySQL 精筛的业务条件（保序过滤；价格 Decimal 直比，禁 float）。"""
    result = []
    for product in products:
        if filters["category_id"] is not None and product.category_id != filters["category_id"]:
            continue
        if filters["condition"] is not None and product.condition != filters["condition"]:
            continue
        if filters["price_min"] is not None and product.price < filters["price_min"]:
            continue
        if filters["price_max"] is not None and product.price > filters["price_max"]:
            continue
        if filters["campus_id"] is not None and product.campus_id != filters["campus_id"]:
            continue
        result.append(product)
    return result


def _paginate_items(items: list[Product], page: int, page_size: int) -> dict:
    """保序内存分页（结果 ≤ 60，无 N+1 顾虑；序列化复用概要形态）。"""
    total = len(items)
    offset = (page - 1) * page_size
    return {
        "items": [p.to_summary_dict() for p in items[offset : offset + page_size]],
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": (total + page_size - 1) // page_size,
    }


def _vector_search(normalized_q: str, filters: dict, page: int, page_size: int) -> dict | None:
    """召回、精筛并分页。索引缺少兼容数据时返回 None，交给 LIKE 路径。"""
    prefixed = f"{_query_prefix()}{_INSTRUCTION_SEP}{normalized_q}"
    vector = embedding_client.embed_texts([prefixed], interactive=True)[0]
    model = embedding_client.active_model()
    scope_all = getattr(g, "scope_all", False)
    conditions = [{"status": "on_sale"}, {"model": model}]
    if not scope_all:
        conditions.insert(0, {"school_id": int(g.school_id)})
    response = chroma_client.get_collection().query(
        query_embeddings=[vector],
        n_results=RECALL_LIMIT,
        where={"$and": conditions},
    )
    ids = [int(item_id) for item_id in response["ids"][0]]
    products = product_service.get_on_sale_by_ids(g.school_id, ids, scope_all=scope_all)
    if not products and product_service.has_on_sale_products(g.school_id, scope_all=scope_all):
        return None
    filtered = _apply_business_filters(products, filters)
    return _paginate_items(filtered[:VECTOR_TOP_K], page, page_size)


def _query_prefix() -> str:
    """检索指令前缀（app.config 唯一读取处约定经 config）。"""
    from flask import current_app

    return current_app.config["EMBEDDING_QUERY_PREFIX"]


def _like_fallback(
    normalized_q: str, raw_filters: dict, reason: str, page: int, page_size: int
) -> dict:
    """LIKE 降级：MySQL 标题匹配（created_at 倒序）+ degraded 标记。

    复用公开的 ``product_service.list_on_sale``（scoped_query + on_sale +
    keyword LIKE 同口径 + newest 序 + 同分页与概要预载），不依赖其私有
    分页/预载实现（跨 service 只用公开名）；``raw_filters``
    为路由层原始（未归一化）字典，值均为 str，由 list_on_sale 内的首次
    （唯一一次）校验完成归一化——不得透传已归一化值，否则 Decimal 过
    不 ``_parse_filter_decimal`` 的类型门 → 误 9001（N-1）。``sort`` 钉死
    newest，与原降级实现的固定排序保持一致。
    """
    result = product_service.list_on_sale(
        {**raw_filters, "keyword": normalized_q, "sort": "newest"}, page, page_size
    )
    result["degraded"] = True
    result["degraded_reason"] = reason
    return result


def search(user, q: str, filters: dict, page: int, page_size: int) -> dict:
    """校验查询后直接向量化，端点失败或索引不兼容时返回 LIKE 降级结果。"""
    normalized_q = _validate_q(q)
    normalized_filters = product_service.validate_list_filters(filters)
    try:
        with request_budget(10.0):
            result = _vector_search(normalized_q, normalized_filters, page, page_size)
        if result is not None:
            return result
        logger.warning("搜索降级：缺少同模型的在售向量")
    except Exception as exc:  # noqa: BLE001 - 向量链路异常时使用 LIKE
        logger.warning("搜索降级：向量链路异常 %s", embedding_client.summarize_error(exc))
    return _like_fallback(normalized_q, filters, VECTOR_DEGRADED_REASON, page, page_size)
