"""订单域服务（b3be）：创建 / 列表 / 详情 / 支付 / 完成 / 取消 / 超时关闭。

事务与事件口径（任务卡「内部行为契约」，签名不得偏离）：

- **下单双保险（NFR-10 / AC-10）**：Redis 锁 ``lock:product:{id}``（系统库
  ``SET NX EX 10s``）为第一道，DB 条件更新（``WHERE status='on_sale'``）为
  **权威**——两道各自失败均 3001「商品已被锁定」；订单 + 商品锁定 + 首条
  状态流水同一事务；**锁在 commit 后释放**（try/finally 防异常悬挂）。
- **全部事件先 commit 后 emit**（订阅者异常由总线隔离）；商品状态联动
  （on_sale→trading / trading→on_sale / trading→sold）经条件更新，commit
  后失效商品详情缓存并 emit ``product.status_changed``。
- **订单不建缓存**（决策点 6）；``pay-status`` 严格前置（无支付记录 9003
  不自动补建）、幂等、恒成功；``close_expired`` 每单独立事务（线程可安全
  中断）。
- 状态机唯一流转入口在 service 层，每次流转写 ``order_status_logs``
  （创建行 ``from_status=None``），非法边一律 9003。
- 订单查询按买家/卖家本人过滤（订单冗余 school_id 且买卖双方必同校）；
  防探测：非买卖双方 / 不存在一律 404/9002；管理员所有交易接口 9003。
"""

import logging
import secrets
from datetime import datetime, timedelta

from flask import current_app
from sqlalchemy import update as sa_update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from src.common import redis_client
from src.common.auth import scoped_key
from src.common.errors import ApiError, ErrorCode
from src.common.redis_client import SYSTEM_DB_OFFSET
from src.common.scope import scoped_query
from src.model import (
    ORDER_STATUSES,
    Order,
    OrderStatusLog,
    Product,
    ProductImage,
    Review,
    User,
    cst_now,
    db,
)
from src.services import events, product_service

logger = logging.getLogger(__name__)

# ---- 契约常量 ----
# 单号前缀：ORD 订单号 / PAY 模拟支付流水号（同构生成规则，契约 0.4.0）
ORDER_NO_PREFIX = "ORD"
PAY_NO_PREFIX = "PAY"
# AC-11 固定二维码文案（与契约 pay-intent 示例逐字一致，前后端同源，勿改一字）
PAY_QR_CONTENT = "校园二手交易平台模拟支付：本二维码不具备真实支付能力"
# 下单锁 TTL（秒，任务卡钉死 SET NX EX 10）
LOCK_TTL_SECONDS = 10

# 订单状态中文标签（仅出现在 message 文案）
STATUS_LABELS = {
    "pending_payment": "待支付",
    "paid": "已支付",
    "completed": "已完成",
    "cancelled": "已取消",
    "closed": "已关闭",
}

# 状态机合法边（含创建行 from=None）；不在表内的流转一律 9003
_LEGAL_TRANSITIONS: dict[str | None, set[str]] = {
    None: {"pending_payment"},
    "pending_payment": {"paid", "cancelled", "closed"},
    "paid": {"completed", "cancelled"},
}

# 下单时商品非 on_sale 的 3001 文案（契约 create 示例逐字；deleted 走 404）
_ORDERABLE_CONFLICT_MESSAGES = {
    "trading": "商品已被锁定，请稍后重试",
    "sold": "商品已售出，无法下单",
    "off_sale": "商品已下架，无法下单",
}

# 列表/详情序列化预载（product 快照自身关联 + 买卖双方头像 + 时间线操作者）
ORDER_SUMMARY_LOADS = (
    selectinload(Order.product)
    .selectinload(Product.product_images)
    .selectinload(ProductImage.image),
    selectinload(Order.product).selectinload(Product.seller).selectinload(User.avatar),
    selectinload(Order.product).selectinload(Product.category),
    selectinload(Order.product).selectinload(Product.campus),
    selectinload(Order.buyer).selectinload(User.avatar),
    selectinload(Order.seller).selectinload(User.avatar),
)
ORDER_DETAIL_LOADS = ORDER_SUMMARY_LOADS + (
    selectinload(Order.status_logs)
    .selectinload(OrderStatusLog.operator)
    .selectinload(User.avatar),
    selectinload(Order.payment),
    selectinload(Order.review).selectinload(Review.reviewer).selectinload(User.avatar),
    selectinload(Order.review).selectinload(Review.product),
)


# ---- 错误助手（跨 service 只读复用的公开名）----


def _fields_error(fields: dict[str, str]) -> ApiError:
    return ApiError(ErrorCode.VALIDATION_ERROR, data={"fields": fields})


def order_not_found() -> ApiError:
    """防探测统一口径：不存在 / 非买卖双方（非买家）一律 404/9002。"""
    return ApiError(ErrorCode.NOT_FOUND, message="订单不存在")


def admin_rejected(action: str) -> ApiError:
    """管理员无交易能力（与 b2 发布/收藏口径一致，契约 create 9003 示例）。"""
    return ApiError(ErrorCode.CONFLICT, message=f"管理员无交易能力，不能{action}")


def _status_conflict(message: str) -> ApiError:
    return ApiError(ErrorCode.CONFLICT, message=message)


# ---- 内部工具 ----


def _generate_no(prefix: str) -> str:
    """单号：前缀 + yyyyMMddHHMMSS + 6 位随机大写十六进制（契约 0.4.0）。"""
    return f"{prefix}{cst_now().strftime('%Y%m%d%H%M%S')}{secrets.token_hex(3).upper()}"


def _lock_key(product_id: int) -> str:
    return scoped_key("lock:product", product_id)


def _acquire_product_lock(product_id: int) -> bool:
    """下单锁第一道（系统库 ``SET NX EX 10s``）。

    Redis 故障降级放行（可用性优先，与黑名单/限流同款降级哲学）——DB 条件
    更新仍兜底（权威），不会因 Redis down 而放行双卖。
    """
    try:
        return (
            redis_client.get_redis(SYSTEM_DB_OFFSET).set(
                _lock_key(product_id), "1", nx=True, ex=LOCK_TTL_SECONDS
            )
            is True
        )
    except Exception as exc:  # noqa: BLE001 - 锁降级：DB 条件更新兜底
        current_app.logger.warning(
            "下单锁获取失败，降级放行（DB 条件更新兜底）product_id=%s: %s",
            product_id,
            exc,
        )
        return True


def _release_product_lock(product_id: int) -> None:
    """释放下单锁（commit 后 / 异常路径 finally；失败等 TTL 自然过期）。"""
    try:
        redis_client.get_redis(SYSTEM_DB_OFFSET).delete(_lock_key(product_id))
    except Exception as exc:  # noqa: BLE001 - 释放失败不阻断主流程
        current_app.logger.warning(
            "下单锁释放失败（等 TTL 自然过期）product_id=%s: %s", product_id, exc
        )


def _pay_deadline_of(order: Order) -> datetime:
    """支付截止 = 下单时间 + PAY_TIMEOUT_MINUTES（配置唯一读 app.config）。"""
    timeout = current_app.config["PAY_TIMEOUT_MINUTES"]
    return order.created_at + timedelta(minutes=timeout)


def _orderable_product_or_error(buyer: User, product_id: object) -> Product:
    """下单校验链（契约顺序：管理员在 create 入口已拦）：

    字段类型 9001 → 存在且本校且未删除 404/9002 → 非 on_sale 3001
    （message 区分 已被锁定/已售/已下架）→ 自家商品 9003。
    """
    if isinstance(product_id, bool) or not isinstance(product_id, int):
        raise _fields_error({"product_id": "商品 id 必须为整数"})
    product = db.session.get(Product, product_id)
    if product is None or product.school_id != buyer.school_id or product.status == "deleted":
        raise product_service.product_not_found()
    if product.status != "on_sale":
        raise ApiError(
            ErrorCode.PRODUCT_STATUS_CONFLICT,
            message=_ORDERABLE_CONFLICT_MESSAGES[product.status],
        )
    if product.seller_id == buyer.id:
        raise _status_conflict("不能购买自己发布的商品")
    return product


def _write_log(
    order: Order, from_status: str | None, to_status: str, operator_id: int, note: str
) -> None:
    """状态流水（创建行 from_status=None）；order 需已有主键（先 flush）。"""
    db.session.add(
        OrderStatusLog(
            order_id=order.id,
            from_status=from_status,
            to_status=to_status,
            operator_id=operator_id,
            note=note,
        )
    )


def _transition(order: Order, to_status: str, operator_id: int, note: str) -> None:
    """状态机唯一流转入口：非法边 9003；合法则改状态并写流水（随调用方事务提交）。"""
    if to_status not in _LEGAL_TRANSITIONS.get(order.status, set()):
        raise _status_conflict(f"订单当前状态为{STATUS_LABELS[order.status]}，不允许该操作")
    from_status = order.status
    order.status = to_status
    _write_log(order, from_status, to_status, operator_id, note)


def _lock_product_row_or_conflict(product_id: int) -> None:
    """DB 条件更新（权威第二道）：``WHERE status='on_sale'`` → trading。

    影响行数 0 → 回滚并 3001（他人抢先锁定/售出/下架）。
    """
    result = db.session.execute(
        sa_update(Product)
        .where(Product.id == product_id, Product.status == "on_sale")
        .values(status="trading", updated_at=Product.updated_at)
    )
    if result.rowcount == 0:
        db.session.rollback()
        raise ApiError(
            ErrorCode.PRODUCT_STATUS_CONFLICT, message="商品已被锁定，请稍后重试"
        )


def _restore_product_on_sale(product_id: int) -> None:
    """商品回架（取消/超时）：条件更新 ``WHERE status='trading'`` → on_sale。

    影响行数 0 属竞态防御（订单已被并发处置）——close_expired 场景调用方
    需先以订单条件更新抢到处置权，此处理论恒命中；0 行则交由调用方回滚。
    """
    result = db.session.execute(
        sa_update(Product)
        .where(Product.id == product_id, Product.status == "trading")
        .values(status="on_sale", updated_at=Product.updated_at)
    )
    if result.rowcount == 0:
        db.session.rollback()
        raise _status_conflict("商品状态已变化，操作未生效")


def _mark_product_sold(product_id: int, sold_at: datetime) -> None:
    """商品转已售（完成）：条件更新 ``WHERE status='trading'`` → sold + sold_at。"""
    result = db.session.execute(
        sa_update(Product)
        .where(Product.id == product_id, Product.status == "trading")
        .values(status="sold", sold_at=sold_at, updated_at=Product.updated_at)
    )
    if result.rowcount == 0:
        db.session.rollback()
        raise _status_conflict("商品状态已变化，操作未生效")


# ---- 创建 ----


def create(buyer: User, payload: dict) -> Order:
    """下单（AC-10）：校验链 → Redis 锁 → 订单+商品+流水单事务 → 锁释放 → emit。

    ``order_no`` uk 冲突（并发同秒同随机串，概率极低）重试一次；重试自
    条件更新重跑（首个尝试已整体回滚，商品未落 trading）。
    """
    if buyer.role == "admin":
        raise admin_rejected("下单")
    if not isinstance(payload, dict):
        raise _fields_error({"body": "请求体必须为 JSON 对象"})
    product = _orderable_product_or_error(buyer, payload.get("product_id"))
    # 字段校验在状态检查之后（契约校验链顺序对齐 b2 收藏先例）
    fields: dict[str, str] = {}
    deal_place = payload.get("deal_place")
    if deal_place is not None and (not isinstance(deal_place, str) or len(deal_place) > 50):
        fields["deal_place"] = "交易地点不得超过 50 字符"
    buyer_remark = payload.get("buyer_remark")
    if buyer_remark is not None and (
        not isinstance(buyer_remark, str) or len(buyer_remark) > 200
    ):
        fields["buyer_remark"] = "买家备注不得超过 200 字符"
    if fields:
        raise _fields_error(fields)

    if not _acquire_product_lock(product.id):
        raise ApiError(
            ErrorCode.PRODUCT_STATUS_CONFLICT, message="商品已被锁定，请稍后重试"
        )
    try:
        order: Order | None = None
        for attempt in (1, 2):
            _lock_product_row_or_conflict(product.id)  # 影响行数 0 → 3001（内部已回滚）
            order = Order(
                order_no=_generate_no(ORDER_NO_PREFIX),
                product_id=product.id,
                seller_id=product.seller_id,
                buyer_id=buyer.id,
                school_id=product.school_id,
                amount=product.price,  # price 快照（DECIMAL(10,2)）
                status="pending_payment",
                deal_place=deal_place or None,
                buyer_remark=buyer_remark or None,
            )
            db.session.add(order)
            db.session.flush()  # 取 order.id 供首条流水
            _write_log(order, None, "pending_payment", buyer.id, "创建订单，锁定商品")
            try:
                db.session.commit()
            except IntegrityError:  # uk_order_no 撞唯一约束：整体回滚后重试一次
                db.session.rollback()
                if attempt == 2:
                    raise _status_conflict("订单号生成冲突，请重试") from None
                continue
            break
    finally:
        # commit 后释放（成功）/ 异常路径释放（防悬挂）；先释放再提交 = 并发窗口
        _release_product_lock(product.id)

    db.session.refresh(product)  # 条件更新绕过会话对象，回读 trading 供 emit 载荷
    product_service.invalidate_detail_cache(product)
    events.emit(events.PRODUCT_STATUS_CHANGED, product, "on_sale")
    assert order is not None  # 循环必然 commit 成功或抛出
    return order


# ---- 列表 / 详情 ----


def detail_payload(order: Order) -> dict:
    """组装契约 OrderDetail 响应（详情 / 下单 / 完成 / 取消成功响应共用）。"""
    return order.to_detail_dict(pay_deadline=_pay_deadline_of(order))


def list_orders(
    user: User, role: str, status: str | None, page: int, page_size: int
) -> dict:
    """订单列表：role=bought 买到的（缺省）/ sold 卖出的；status 单选；倒序分页。

    只看自己为买家/卖家的订单（本校天然满足）；经 ``scoped_query`` 起点与
    隔离三件套对齐（管理员在入口即 9003，实际恒走学生作用域分支）。
    """
    if user.role == "admin":
        raise admin_rejected("查看订单")
    fields: dict[str, str] = {}
    if role not in ("bought", "sold"):
        fields["role"] = "role 取值须为 bought 或 sold"
    if status is not None and status not in ORDER_STATUSES:
        fields["status"] = "status 取值非法"
    if fields:
        raise _fields_error(fields)
    owner_column = Order.buyer_id if role == "bought" else Order.seller_id
    query = scoped_query(Order).filter(owner_column == user.id)
    if status is not None:
        query = query.filter(Order.status == status)
    query = query.order_by(Order.created_at.desc(), Order.id.desc())
    total = query.count()
    rows = query.options(*ORDER_SUMMARY_LOADS).offset((page - 1) * page_size).limit(page_size).all()
    return {
        "items": [o.to_summary_dict() for o in rows],
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": (total + page_size - 1) // page_size,
    }


def _own_order_or_404(user: User, order_id: int, *, buyer_only: bool) -> Order:
    """取本人订单：详情买卖双方皆可；支付/完成/取消/评价仅买家本人。

    非本人 / 不存在一律 404/9002（防探测，不区分两种情况）。
    """
    order = db.session.get(Order, order_id)
    if order is None:
        raise order_not_found()
    if buyer_only:
        if order.buyer_id != user.id:
            raise order_not_found()
    elif user.id not in (order.buyer_id, order.seller_id):
        raise order_not_found()
    return order


def get_detail(user: User, order_id: int) -> dict:
    """订单详情（买卖双方；product 快照绕过可见性矩阵由序列化实现）。"""
    if user.role == "admin":
        raise admin_rejected("查看订单")
    order = _own_order_or_404(user, order_id, buyer_only=False)
    return detail_payload(order)
