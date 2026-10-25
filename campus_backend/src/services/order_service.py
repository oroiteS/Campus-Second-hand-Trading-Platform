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
    PAYMENT_CHANNELS,
    Order,
    OrderStatusLog,
    Payment,
    Product,
    ProductImage,
    Review,
    User,
    cst_now,
    db,
    iso8,
    money,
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


def get_buyer_order(user: User, order_id: int) -> Order:
    """公开入口：取买家本人的订单（非买家/不存在一律 404/9002）。

    review_service 跨 service 复用（遗留 #8 教训：不引用对方私有名）。
    """
    return _own_order_or_404(user, order_id, buyer_only=True)


# ---- 支付 / 完成 / 取消 ----


def pay_intent(user: User, order_id: int, payload: dict | None) -> dict:
    """发起模拟支付：仅买家、仅 pending_payment；创建（或复用）pending 支付记录。

    幂等复用：已有支付记录（含重复调用）原样返回二维码数据，channel 保持
    首次发起值；qr_content 为契约固定文案常量（AC-11，勿改一字）。
    """
    if user.role == "admin":
        raise admin_rejected("发起支付")
    order = _own_order_or_404(user, order_id, buyer_only=True)
    channel = "wechat"
    fields: dict[str, str] = {}
    raw_channel = (payload or {}).get("channel")
    if raw_channel is not None:
        if raw_channel in PAYMENT_CHANNELS:
            channel = raw_channel
        else:
            fields["channel"] = "channel 取值须为 wechat 或 alipay"
    if fields:
        raise _fields_error(fields)
    if order.status != "pending_payment":
        raise _status_conflict(
            f"订单当前状态为{STATUS_LABELS[order.status]}，不允许重复发起支付"
        )
    payment = order.payment
    if payment is None:
        payment = Payment(
            order_id=order.id,
            channel=channel,
            status="pending",
            transaction_no=_generate_no(PAY_NO_PREFIX),
        )
        db.session.add(payment)
        db.session.commit()
    return {
        "order_id": order.id,
        "order_no": order.order_no,
        "amount": money(order.amount),
        "channel": payment.channel,
        "qr_content": PAY_QR_CONTENT,
        "pay_deadline": iso8(_pay_deadline_of(order)),
    }


def _pay_status_payload(order: Order, payment: Payment) -> dict:
    """契约 PayStatusData（恒 paid——模拟支付不存在失败态）。"""
    return {
        "order_id": order.id,
        "status": "paid",
        "paid_at": iso8(payment.paid_at),
        "transaction_no": payment.transaction_no,
    }


def pay_status(user: User, order_id: int) -> dict:
    """查询支付状态（GET 携带推进副作用，需求显式简化；决策点 17 三查）：

    - **严格前置**：无支付记录 → 9003「请先发起支付」，**不自动补建**
      （决策点 10 用户改选）；
    - **查询即推进**：pending_payment → 同一事务（支付记录 paid + 订单
      paid + 状态流水）→ commit 后失效商品详情缓存并 emit ORDER_PAID
      （购买画像在支付时点触发，决策点 12）；
    - **并发防线**（B-1，对齐 ``_close_single`` 先例）：推进以条件更新
      ``WHERE status='pending_payment'`` 抢推进权；抢不到（rowcount=0，
      赢家可能是另一 pay-status，也可能是并发 cancel / 超时关单）→
      回滚回读复核终态：paid 幂等直返（不写流水、不 emit、不改支付
      记录），非 paid 转串行同款 9003（B-2）；
    - **幂等**：已 paid 直返（不重复推进、不重复 emit）；
    - cancelled / closed / completed → 9003。
    """
    if user.role == "admin":
        raise admin_rejected("查询支付")
    order = _own_order_or_404(user, order_id, buyer_only=True)
    payment = order.payment
    if payment is None:
        raise _status_conflict("请先发起支付")
    if order.status == "paid":
        return _pay_status_payload(order, payment)  # 幂等：复访直返
    if order.status != "pending_payment":
        raise _status_conflict("订单当前状态不允许查询支付")
    now = cst_now()
    # 条件更新抢推进权（唯一权威防线）：并发双轮询各持 pending 快照时，
    # 后到者 rowcount=0 → 回滚回读复核终态（paid 幂等直返 / 非 paid
    # 9003）——不再产生重复 (pending_payment, paid) 流水与重复
    # ORDER_PAID 发射。
    # synchronize_session=False：不同步会话对象，让 order 保持 pending
    # 快照交由 _transition 照常推进（默认 auto 会预同步为 paid 而误判
    # 非法边）。
    result = db.session.execute(
        sa_update(Order)
        .where(Order.id == order.id, Order.status == "pending_payment")
        .values(status="paid", paid_at=now)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount == 0:
        db.session.rollback()
        db.session.refresh(order)
        # 赢家未必是另一 pay-status：并发 cancel / 超时 ``_close_single``
        # 同样会抢走 pending——复核刷新后终态，非 paid 转串行同款 9003
        # （B-2：不得对 cancelled/closed 订单错报 paid）。
        if order.status != "paid":
            raise _status_conflict("订单当前状态不允许查询支付")
        return _pay_status_payload(order, order.payment)
    payment.status = "paid"
    payment.paid_at = now
    order.paid_at = now
    _transition(order, "paid", user.id, "模拟支付成功")
    db.session.commit()
    product_service.invalidate_detail_cache(order.product)
    events.emit(events.ORDER_PAID, order, order.product)
    return _pay_status_payload(order, payment)


def complete(user: User, order_id: int) -> Order:
    """确认交易完成：paid → completed + 商品 trading → sold（sold_at 落库）。

    订单 + 商品 + 流水同一事务；commit 后失效商品详情缓存并 emit
    product.status_changed（购买画像已在支付成功时点触发）。
    """
    if user.role == "admin":
        raise admin_rejected("确认完成")
    order = _own_order_or_404(user, order_id, buyer_only=True)
    if order.status != "paid":
        message = (
            "订单当前状态为待支付，确认完成前须先完成支付"
            if order.status == "pending_payment"
            else f"订单当前状态为{STATUS_LABELS[order.status]}，不允许确认完成"
        )
        raise _status_conflict(message)
    now = cst_now()
    order.completed_at = now
    _transition(order, "completed", user.id, "买家确认交易完成")
    _mark_product_sold(order.product_id, now)  # 条件更新；0 行 → 回滚 9003
    db.session.commit()
    product_service.invalidate_detail_cache(order.product)
    events.emit(events.PRODUCT_STATUS_CHANGED, order.product, "trading")
    return order


_CANCEL_BLOCK_MESSAGES = {
    "completed": "订单已完成，无法取消",
    "cancelled": "订单已取消，无法重复取消",
    "closed": "订单已关闭，无法取消",
}


def cancel(user: User, order_id: int) -> Order:
    """取消订单（按状态分叉）：pending 直接取消 / paid 协商取消（支付置 refunded）。

    商品回架（trading → on_sale 条件更新）、状态流水、缓存失效同一事务；
    commit 后 emit product.status_changed（向量 metadata 同步回 on_sale，
    复用 b2 订阅方）；购买画像不回滚（决策点 12 已知取舍）。
    """
    if user.role == "admin":
        raise admin_rejected("取消订单")
    order = _own_order_or_404(user, order_id, buyer_only=True)
    if order.status == "pending_payment":
        note = "买家取消订单，商品重新上架"
    elif order.status == "paid":
        note = "协商取消，支付退款，商品重新上架"
    else:
        raise _status_conflict(_CANCEL_BLOCK_MESSAGES[order.status])
    if order.status == "paid" and order.payment is not None:
        order.payment.status = "refunded"
    _transition(order, "cancelled", user.id, note)
    _restore_product_on_sale(order.product_id)
    db.session.commit()
    product_service.invalidate_detail_cache(order.product)
    events.emit(events.PRODUCT_STATUS_CHANGED, order.product, "trading")
    return order


# ---- 超时关闭（线程与测试共用入口）----


def close_expired(now: datetime | None = None) -> int:
    """关闭全部超时未支付订单，返回关闭单数（超时线程与测试共用）。

    超时判定：``created_at + PAY_TIMEOUT_MINUTES <= now``（now 缺省当前
    东八区时间，测试注入虚拟时钟，不 sleep 真实时间）。**每单独立事务**
    （线程可安全中断：单单失败回滚并跳过，不影响其余单）；订单条件更新
    ``WHERE status='pending_payment'`` 抢处置权——抢不到（恰被买家取消等
    竞态）跳过不报错（审查重点 4）。
    """
    now = now or cst_now()
    timeout = current_app.config["PAY_TIMEOUT_MINUTES"]
    cutoff = now - timedelta(minutes=timeout)
    # 系统批处理上下文（无线程请求作用域 g，同 vector worker 先例）：跨校
    # 全量扫描是超时关闭语义本身；写入仍走条件更新 + 独立事务。
    expired_ids = list(
        db.session.execute(
            db.select(Order.id).where(
                Order.status == "pending_payment", Order.created_at <= cutoff
            )
        ).scalars()
    )
    closed = 0
    for order_id in expired_ids:
        try:
            if _close_single(order_id):
                closed += 1
        except Exception:  # noqa: BLE001 - 单单失败跳过，线程循环继续
            db.session.rollback()
            logger.exception("关闭超时订单失败 order_id=%s（已跳过）", order_id)
    return closed


def _close_single(order_id: int) -> bool:
    """关闭单个超时订单（独立事务：订单关闭 + 商品回架 + 流水）。

    返回是否实际关闭（竞态落败 / 商品联动失败回滚均算未关闭）。
    """
    order = db.session.get(Order, order_id)
    if order is None or order.status != "pending_payment":
        return False
    result = db.session.execute(
        sa_update(Order)
        .where(Order.id == order_id, Order.status == "pending_payment")
        .values(status="closed")
    )
    if result.rowcount == 0:  # 与 cancel 并发竞态：订单已被处置，跳过
        db.session.rollback()
        return False
    db.session.refresh(order)  # 条件更新绕过会话对象，回读 closed 保持一致
    _write_log(order, "pending_payment", "closed", order.buyer_id, "支付超时自动关闭")
    _restore_product_on_sale(order.product_id)
    db.session.commit()
    product_service.invalidate_detail_cache(order.product)
    events.emit(events.PRODUCT_STATUS_CHANGED, order.product, "trading")
    return True
