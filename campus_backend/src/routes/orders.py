"""订单域路由（tag: orders，b3be）：下单 / 列表 / 详情 / 支付 / 完成 / 取消 / 评价。

只做：解析/校验请求 → 调 service → 组装 envelope；校验链、状态机、事务
与事件全部在 service（本层不写 db.session）。全部接口 verified（学生；
管理员触发由 service 统一 9003）；pay-status 为 GET 且**不缓存**（轮询
副作用接口，响应体恒最新）。

v2.3 B：``POST /orders`` 从**原始 JSON token** 保真解析 ``expected_price``
（``parse_float=Decimal``，不经默认 float——``1.000``/``1.23e0`` 等词法
形态精确保留、超精度 token 在数学整数分判断处拒绝），构造
``ExpectedPriceToken`` 转交 service；语法错误/非对象沿原 body 错优先。
"""

import json
from decimal import Decimal

from flask import Blueprint, g, request

from src.common import responses
from src.common.auth import verified_required
from src.common.errors import ApiError, ErrorCode
from src.common.pagination import parse_pagination
from src.services import order_service, review_service

bp = Blueprint("orders", __name__)


@bp.after_request
def _private_response(response):
    response.headers["Cache-Control"] = "private, no-store"
    return response


# 非有限 JSON 常量哨兵（NaN/Infinity/-Infinity）：保真解析不落 float，
# expected_price 位置按类型错处理，其余字段按各自类型校验拒绝
_NON_FINITE = object()

_BODY_FIELDS_ERROR = ApiError(
    ErrorCode.VALIDATION_ERROR,
    data={"fields": {"body": "请求体必须为 JSON 对象"}},
)


def _load_exact_payload() -> dict:
    """原始 body 保真解析为 dict（``parse_float=Decimal``）。

    语法错误/非对象沿原 body 错（9001 fields.body）优先——与既有
    ``get_json(silent=True)`` 失败路径同一 envelope。
    """
    raw = request.get_data(cache=True)
    try:
        payload = json.loads(
            raw,
            parse_float=Decimal,
            parse_constant=lambda _name: _NON_FINITE,
        )
    except (ValueError, RecursionError):
        raise _BODY_FIELDS_ERROR from None
    if not isinstance(payload, dict):
        raise _BODY_FIELDS_ERROR
    return payload


def _expected_price_token(payload: dict) -> order_service.ExpectedPriceToken:
    """从保真 dict 提取 expected_price token（类型判定不触发任何 float 化）。

    - 缺失 → ``present=False``（必填拒绝）；
    - ``null``/string/bool/容器/非有限哨兵 → ``type_error=True``；
    - int/Decimal（JSON number token）→ 精确 Decimal 值。
    """
    if "expected_price" not in payload:
        return order_service.ExpectedPriceToken()
    raw = payload["expected_price"]
    if (
        raw is _NON_FINITE
        or raw is None
        or isinstance(raw, (str, bool, list, dict))
    ):
        return order_service.ExpectedPriceToken(present=True, type_error=True)
    value = raw if isinstance(raw, Decimal) else Decimal(raw)  # int → Decimal 精确
    return order_service.ExpectedPriceToken(present=True, value=value)


def _json_payload(optional: bool = False) -> dict:
    """解析 JSON 请求体；缺失/非对象统一 9001（``optional=True`` 允许缺省）。"""
    payload = request.get_json(silent=True)
    if payload is None and optional:
        return {}
    if not isinstance(payload, dict):
        raise ApiError(
            ErrorCode.VALIDATION_ERROR,
            data={"fields": {"body": "请求体必须为 JSON 对象"}},
        )
    return payload


@bp.post("")
@verified_required
def create_order():
    """POST /api/orders —— 下单（管理员 9003；返回 OrderDetail）。

    v2.3：expected_price 原始 token 保真解析后转交 service（锁内比价）。
    """
    payload = _load_exact_payload()
    token = _expected_price_token(payload)
    order = order_service.create(g.current_user, payload, token)
    return responses.success(order_service.detail_payload(order, g.current_user.id))


@bp.get("")
@verified_required
def list_orders():
    """GET /api/orders —— 我买到的 / 我卖出的（created_at 倒序分页）。"""
    pagination = parse_pagination()
    return responses.success(
        order_service.list_orders(
            g.current_user,
            request.args.get("role", "bought"),
            request.args.get("status"),
            pagination.page,
            pagination.page_size,
        )
    )


@bp.get("/<int:order_id>")
@verified_required
def order_detail(order_id: int):
    """GET /api/orders/{id} —— 详情与状态时间线（买卖双方）。"""
    return responses.success(order_service.get_detail(g.current_user, order_id))


@bp.post("/<int:order_id>/pay-intent")
@verified_required
def pay_intent(order_id: int):
    """POST /api/orders/{id}/pay-intent —— 发起模拟支付（body 可省略）。"""
    payload = _json_payload(optional=True)
    return responses.success(order_service.pay_intent(g.current_user, order_id, payload))


@bp.get("/<int:order_id>/pay-status")
@verified_required
def pay_status(order_id: int):
    """GET /api/orders/{id}/pay-status —— 恒成功（查询即推进；**不缓存**）。

    轮询副作用接口：no-store 保证前端 1s × 10 次轮询每次都拿到最新推进态。
    """
    return responses.success(order_service.pay_status(g.current_user, order_id))


@bp.post("/<int:order_id>/complete")
@verified_required
def complete_order(order_id: int):
    """POST /api/orders/{id}/complete —— 买家确认交易完成（返回 OrderDetail）。"""
    order = order_service.complete(g.current_user, order_id)
    return responses.success(order_service.detail_payload(order, g.current_user.id))


@bp.post("/<int:order_id>/cancel")
@verified_required
def cancel_order(order_id: int):
    """POST /api/orders/{id}/cancel —— 取消（pending 直接 / paid 协商退款）。"""
    order = order_service.cancel(g.current_user, order_id)
    return responses.success(order_service.detail_payload(order, g.current_user.id))


@bp.post("/<int:order_id>/review")
@verified_required
def review_order(order_id: int):
    """POST /api/orders/{id}/review —— 买家评卖家（信誉分同步重算）。"""
    return responses.success(
        review_service.create(g.current_user, order_id, _json_payload())
    )
