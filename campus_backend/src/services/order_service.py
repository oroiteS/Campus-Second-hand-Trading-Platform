"""订单域服务（b3be）：创建 / 列表 / 详情 / 支付 / 完成 / 取消 / 超时关闭。

事务与事件口径（任务卡「内部行为契约」+ v2.3 订单快照与价格执行规格）：

- **下单双保险（NFR-10 / AC-10）**：Redis 锁 ``lock:product:{id}``（系统库
  ``SET NX EX 10s``）为第一道，DB 条件更新（``WHERE status='on_sale'``）为
  **权威**——两道各自失败均 3001「商品已被锁定」；订单 + 快照三列 +
  封面引用 + 商品锁定 + 首条状态流水同一事务；**锁在 commit 后释放**
  （try/finally 防异常悬挂）。
- **v2.3 下单锁序（§链.8 / R7 / 设计 §7）**：Redis 锁 → 买卖双方用户 id
  升序逐主键 ``FOR UPDATE`` → 商品行 ``FOR UPDATE``（当前读复核本校/
  on_sale/非自购/卖家 approved）→ ``expected_price`` 锁内精确比价
  （不等仅本入口 ``409/9003`` 变价文案且零写）→ 图集 ProductImage/Image
  行锁 → 「源+目标」按字节序文件锁（持至 DB commit 与最后文件操作
  结束）→ 同版本写订单 amount/标题/成色/封面引用。SQLite（测试库）
  ``FOR UPDATE`` 为 no-op，语义由锁后复核承担；真实 MySQL 交错移交 int5。
- **封面私有副本（v2.3 A.3）**：源首图原始字节（含 EXIF）复制到
  ``UPLOAD_DIR/order_cover/YYYY-MM/<随机唯一存储键>/<sha256>.<ext>``，
  独占临时写入 + MIME/魔数 + 长度与 hash 核验 + ``O_CREAT|O_EXCL`` 不可
  覆盖终建；源图缺失/损坏/写盘失败回滚并 ``503/9004``「商品图片暂不可
  用，请稍后重试」，仅清理本次确认独占且确定未被引用的文件。
  **结果未知语义（A.3，诚实边界）**：提交开始后连接异常（含 MySQL
  2013）、提交成功后响应中断或代理 5xx 均可能结果未知——不可把返回
  500/9005 或 rollback 尝试当成未提交证明，保留可能被引用的最终文件，
  不自动重发、不发明强幂等；前端对一切创建 5xx 保守视为未知（前端面
  归 b5fe/int5）。
- **全部事件先 commit 后 emit**（订阅者异常由总线隔离）；商品状态联动
  （on_sale→trading / trading→on_sale / trading→sold）经条件更新，commit
  后失效商品详情缓存并 emit ``product.status_changed``。
- **订单不建缓存**（决策点 6）；``pay-status`` 严格前置（无支付记录 9003
  不自动补建）、幂等、恒成功；``close_expired`` 每单独立事务（线程可安全
  中断）。
- 状态机唯一流转入口在 service 层，每次流转写 ``order_status_logs``
  （创建行 ``from_status=None``），非法边一律 9003。流水投影（v2.3）统一
  ``operator.label=操作方不可确定``、``note=订单状态已更新``，原始 note
  仅留库不回显。
- 订单读授权按参与者（v2.3 A.1/R8-be6：列表按本人 buyer/seller 成员，
  不按当前学校）；防探测：非买卖双方 / 不存在一律 404/9002；管理员所有
  交易接口 9003。
"""

import hashlib
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from flask import current_app
from sqlalchemy import update as sa_update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from src.common import file_coordination, redis_client, uploads
from src.common.auth import scoped_key
from src.common.errors import ApiError, ErrorCode
from src.common.redis_client import SYSTEM_DB_OFFSET
from src.model import (
    ORDER_STATUSES,
    PAYMENT_CHANNELS,
    Image,
    Order,
    OrderCover,
    OrderStatusLog,
    Payment,
    Product,
    ProductImage,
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
# v2.3 B：expected_price 域（与商品 price 同域，契约 OrderCreateInput）
EXPECTED_PRICE_MIN = Decimal("0.01")
EXPECTED_PRICE_MAX = Decimal("99999.99")
# v2.3 五入口（pay_intent/pay_status/cancel/complete/review）固定 9003 文案
# （契约逐字，含管理员/业务冲突/1213/1205；勿改一字）
ORDER_ACTION_UNAVAILABLE_MESSAGE = "订单当前不可操作，请稍后刷新重试"
# v2.3 B：创建入口变价固定文案（仅 POST /orders；勿改一字）
PRICE_CHANGED_MESSAGE = "商品价格已变化，请刷新后重新确认"
# v2.3 A.3：封面不可用固定文案（勿改一字）
ORDER_COVER_UNAVAILABLE_MESSAGE = "商品图片暂不可用，请稍后重试"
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

# v2.3 投影预载：列表投影仅用 orders 自身列（快照三列），零关联预载；
# 详情投影需 timeline/payment/review（单订单懒加载无 N+1 面，不预载
# operator/reviewer/product——投影固定不读实时 User/商品）。
ORDER_DETAIL_LOADS = (
    selectinload(Order.status_logs),
    selectinload(Order.payment),
    selectinload(Order.review),
)


# ---- 错误助手（跨 service 只读复用的公开名）----


@dataclass(frozen=True)
class ExpectedPriceToken:
    """``POST /orders`` 的 ``expected_price`` 原始 JSON token 解析结果（v2.3 B）。

    由 ``routes/orders`` 从**原始 body** 以 ``json.loads(parse_float=
    Decimal)`` 保真解析构造——**不经默认 float**，``1.000``/``1.23e0`` 的
    词法尾零与指数被 Decimal 精确保留；``NaN``/``Infinity`` 等非有限字面量
    以哨兵对象表示（``type_error=True``）。``value`` 仅在语法合法且为 JSON
    number（int/Decimal）时非空。
    """

    present: bool = False
    value: Decimal | None = None
    type_error: bool = False

    @classmethod
    def from_value(cls, value: Decimal) -> "ExpectedPriceToken":
        """测试/内部便利构造：合法数值 token。"""
        return cls(present=True, value=value, type_error=False)


def _fields_error(fields: dict[str, str]) -> ApiError:
    return ApiError(ErrorCode.VALIDATION_ERROR, data={"fields": fields})


def _expected_price_field_error() -> ApiError:
    """契约 create 422：fields.expected_price 固定文案（勿改一字）。"""
    return _fields_error({"expected_price": "请提供有效的确认价格"})


def _is_multiple_of_cent(price: Decimal) -> bool:
    """数学 ``multipleOf 0.01`` 判断：``price × 100`` 必须为整数。

    用 ``as_tuple()`` 纯整数判断，**不受 Decimal 上下文精度影响**（超长
    token 不会在乘法处被静默舍入）：``1.000``（×100 后指数 -3+2+3=2）合法；
    ``1.0000000000000001``（-16+2+0=-14）与 ``0.0100000000000000001``
    （-19+2+0=-17）非整数倍拒绝。
    """
    _sign, digits, exponent = price.as_tuple()
    if not isinstance(exponent, int):  # Infinity/NaN 无整数指数
        return False
    stripped = len(digits)
    while stripped > 0 and digits[stripped - 1] == 0:  # 尾部零提升指数
        stripped -= 1
    if stripped == 0:  # 值恒为 0（范围校验已单独拒绝）
        return True
    effective_exponent = exponent + 2 + (len(digits) - stripped)
    return effective_exponent >= 0


def _validated_expected_price(token: ExpectedPriceToken) -> Decimal:
    """expected_price 统一校验（锁内资源复核之后调用，契约校验链顺序）。

    必填、非 null、JSON number、0.01–99999.99、数学 0.01 倍数；缺失/null/
    string/bool/容器/非有限数/越界/非整数分一律 ``422/9001`` 固定文案
    （语法坏/非对象由路由按 body 错先行，见 routes/orders）。
    """
    value = token.value
    if (
        not token.present
        or token.type_error
        or value is None
        or not value.is_finite()
        or value < EXPECTED_PRICE_MIN
        or value > EXPECTED_PRICE_MAX
        or not _is_multiple_of_cent(value)
    ):
        raise _expected_price_field_error()
    return value


def order_not_found() -> ApiError:
    """防探测统一口径：不存在 / 非买卖双方（非买家）一律 404/9002。"""
    return ApiError(ErrorCode.NOT_FOUND, message="订单不存在")


def admin_rejected(action: str) -> ApiError:
    """管理员无交易能力（与 b2 发布/收藏口径一致，契约 create 9003 示例）。

    v2.3：五订单写入口（pay_intent/pay_status/cancel/complete/review）的
    管理员拦截**不再走本函数**——统一改用五入口固定文案
    ``ORDER_ACTION_UNAVAILABLE_MESSAGE``（契约 0.6.0 逐字）；创建入口
    （POST /orders）管理员文案按契约 example 保持本函数原文。
    """
    return ApiError(ErrorCode.CONFLICT, message=f"管理员无交易能力，不能{action}")


def _order_action_unavailable() -> ApiError:
    """五入口固定 9003（含管理员/状态冲突/认证学校不满足/1213·1205 兜底）。"""
    return ApiError(ErrorCode.CONFLICT, message=ORDER_ACTION_UNAVAILABLE_MESSAGE)


def _order_cover_unavailable() -> ApiError:
    """v2.3 A.3：源图缺失/损坏/写盘失败 → 503/9004 固定文案（勿改一字）。"""
    return ApiError(
        ErrorCode.DEPENDENCY_UNAVAILABLE, message=ORDER_COVER_UNAVAILABLE_MESSAGE
    )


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


def _assert_orderable(product: Product | None, buyer: User) -> None:
    """下单可购性复核（无锁读提示与商品行锁内当前读复核共用同一语义）：

    存在且本校且未删除 404/9002 → 非 on_sale 3001（message 区分
    已被锁定/已售/已下架）→ 自家商品 9003。
    """
    if product is None or product.school_id != buyer.school_id or product.status == "deleted":
        raise product_service.product_not_found()
    if product.status != "on_sale":
        raise ApiError(
            ErrorCode.PRODUCT_STATUS_CONFLICT,
            message=_ORDERABLE_CONFLICT_MESSAGES[product.status],
        )
    if product.seller_id == buyer.id:
        raise _status_conflict("不能购买自己发布的商品")


def _orderable_product_or_error(buyer: User, product_id: object) -> Product:
    """无锁读提示（非锁定）：product_id 类型 9001 先行 + ``_assert_orderable``。

    取到的行仅作 ID 提示；真正的判定在锁内当前读复核（v2.3 锁序）。
    """
    if isinstance(product_id, bool) or not isinstance(product_id, int):
        raise _fields_error({"product_id": "商品 id 必须为整数"})
    product = db.session.get(Product, product_id)
    _assert_orderable(product, buyer)
    return product


def _lock_row(model, /, **filters):
    """单行锁定当前读：``FOR UPDATE`` + ``populate_existing``。

    ``populate_existing`` 是「锁后当前读复核」的 ORM 承接点——identity map
    中已加载的旧快照**必须**被本次当前读刷新（否则锁外旧值会被当作锁内
    复核结论，B-1/B-2 交错面回归）。SQLite（测试库）``FOR UPDATE`` 为
    no-op，刷新语义仍生效；真实 MySQL 行锁等待验证移交 int5。
    """
    stmt = (
        db.select(model)
        .filter_by(**filters)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return db.session.execute(stmt).scalar_one_or_none()


def _lock_party_rows(buyer_id: int, seller_id: int) -> dict[int, User]:
    """买卖双方用户行按 **id 升序**逐主键 ``FOR UPDATE``（§链.8 / R7 锁序）。"""
    rows: dict[int, User] = {}
    for uid in sorted({buyer_id, seller_id}):
        rows[uid] = _lock_row(User, id=uid)
    return rows


def _lock_first_product_image(product_id: int) -> Image | None:
    """图集行锁（ProductImage sort_order=0 → Image）后取首图（v2.3 A.3 锁序：
    业务父资源商品 → 图集 → 文件锁）。图集为空按源图缺失（9004）处理。"""
    link = db.session.execute(
        db.select(ProductImage)
        .where(ProductImage.product_id == product_id, ProductImage.sort_order == 0)
        .with_for_update()
    ).scalar_one_or_none()
    if link is None:
        return None
    return db.session.execute(
        db.select(Image)
        .where(Image.id == link.image_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()


def _cleanup_unreferenced_cover(target_abs: Path) -> None:
    """仅清理本次确认独占创建、确定未被引用（事务已回滚）的封面文件。

    目录键本次随机独占生成：只删文件 + 尝试移除空目录（非空保留防御）；
    复用（``FileExistsError``）与他人终建文件绝不清理；清理失败保留待
    人工核查（不阻断主流程）。
    """
    try:
        target_abs.unlink(missing_ok=True)
        target_abs.parent.rmdir()
    except OSError as exc:
        logger.warning("下单封面清理失败（保留待核查）：%s: %s", target_abs, exc)


def _copy_cover_and_write_order(
    locked_product: Product,
    buyer: User,
    amount: Decimal,
    deal_place: str | None,
    buyer_remark: str | None,
) -> tuple[Order, Path | None]:
    """图集/文件锁内：源首图核验 → 私有副本独占创建 → 订单/快照/引用/流水
    与商品 trading 同事务落库（commit 由调用方重试语义承担）。

    源图缺失/损坏/写盘失败：rollback 并 503/9004；尚未产生本次终建文件
    时无清理面。返回 ``(已 flush 的 Order, 本次独占终建的绝对路径 | None)``
    ——``None`` 表示复用了并发同哈希文件（uk 重试时**不得**清理他人文件）。
    """
    first_image = _lock_first_product_image(locked_product.id)
    if first_image is None:
        db.session.rollback()
        raise _order_cover_unavailable()

    upload_dir = Path(current_app.config["UPLOAD_DIR"])
    max_bytes = int(current_app.config["MAX_UPLOAD_MB"]) * 1024 * 1024
    ext = uploads.ext_for_mime(first_image.mime)
    if ext is None:
        db.session.rollback()
        raise _order_cover_unavailable()

    src_abs = file_coordination.canonical_upload_path(upload_dir, first_image.path)
    # 目标存储键：order_cover/YYYY-MM/<随机唯一订单存储键>/<sha256>.<ext>
    # （设计 §5：目录键本次随机生成、永不复用；哈希命名原始字节）
    storage_key = (
        f"order_cover/{cst_now().strftime('%Y-%m')}/"
        f"{secrets.token_hex(8)}/{first_image.sha256}.{ext}"
    )
    target_abs = file_coordination.canonical_upload_path(upload_dir, storage_key)

    with file_coordination.locked_paths((src_abs, target_abs)):
        # 源字节核验（长度与 hash 对 Image 记录；魔数对存储 MIME 再校验）
        try:
            data = file_coordination.read_exclusive_source(src_abs, max_bytes)
        except (OSError, ValueError):
            db.session.rollback()
            raise _order_cover_unavailable() from None
        digest = hashlib.sha256(data).hexdigest()
        if (
            len(data) != first_image.size_bytes
            or digest != first_image.sha256
            or not uploads.magic_matches(first_image.mime, data[:12])
        ):
            db.session.rollback()
            raise _order_cover_unavailable()

        target_abs.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = file_coordination.write_temp_exclusive(target_abs.parent, data)
        created_final = False
        try:
            # 独占临时写入核验后，最终哈希文件不可覆盖创建
            file_coordination.exclusive_write(target_abs, data)
            created_final = True
        except FileExistsError:
            existing = target_abs.read_bytes()
            if hashlib.sha256(existing).hexdigest() != digest:
                db.session.rollback()
                raise _order_cover_unavailable() from None
        finally:
            tmp_path.unlink(missing_ok=True)

        # 同版本写订单 amount/标题/成色/封面引用 + 首流水（同一事务）
        order = Order(
            order_no=_generate_no(ORDER_NO_PREFIX),
            product_id=locked_product.id,
            seller_id=locked_product.seller_id,
            buyer_id=buyer.id,
            school_id=locked_product.school_id,
            amount=amount,  # 锁内一致版本（与 expected_price 相等后写入）
            status="pending_payment",
            deal_place=deal_place or None,
            buyer_remark=buyer_remark or None,
            snapshot_state="available",
            snapshot_title=locked_product.title,
            snapshot_condition=locked_product.condition,
        )
        db.session.add(order)
        try:
            db.session.flush()  # 取 order.id 供首条流水与封面引用
        except IntegrityError:
            # ``uk_order_no`` 冲突在 flush 即抛（早于 commit，报告 F3）：
            # 事务将被调用方整体回滚，本次独占终建文件确定未被引用 →
            # 就地清理后原样抛出，由调用方 except 分支重试（新目录键）；
            # 复用他人文件（created_final=False）绝不清理
            if created_final:
                _cleanup_unreferenced_cover(target_abs)
            raise
        db.session.add(
            OrderCover(
                order_id=order.id,
                storage_key=storage_key,
                mime=first_image.mime,
                size_bytes=len(data),
                sha256=digest,
            )
        )
        _write_log(order, None, "pending_payment", buyer.id, "创建订单，锁定商品")
        _lock_product_row_or_conflict(locked_product.id)  # 条件更新（权威）
        return order, (target_abs if created_final else None)


def create(
    buyer: User,
    payload: dict,
    expected_price: ExpectedPriceToken | Decimal | None = None,
) -> Order:
    """下单（AC-10 + v2.3）：校验链 → Redis 锁 → 用户升序/商品/图集/文件锁
    → ``expected_price`` 锁内精确比价 → 订单+快照三列+封面引用+流水+商品
    锁定单事务 → 锁释放 → emit。

    ``expected_price``：路由传保真 ``ExpectedPriceToken``（原始 JSON token
    Decimal，不经 float）；service 直调面允许传 ``Decimal``（测试便利）或
    ``None``（视为缺价，字段错）。校验顺序（契约）：鉴权与本人状态 →
    body/product_id → 非锁读提示 → 双用户升序锁 → 商品锁内当前读复核
    资格/同校/状态/自购 → 价格及地点备注字段 → 价格比较 → 封面复制与
    同版本写入。

    - 变价：锁内比较不等仅本入口 ``409/9003``「商品价格已变化，请刷新后
      重新确认」且零写（无订单/状态/流水/图集读取/文件/缓存变化/事件）；
    - 1213/1205 由 app 级 ``OperationalError`` handler 映射「系统繁忙」，
      **不误判变价**；提交中 2013 等结果未知面见模块 docstring（A.3）；
    - ``order_no`` uk 冲突（并发同秒同随机串）整体回滚重试一次：本次终建
      封面文件确定未被引用 → 清理后再试（新目录键）。
    """
    if buyer.role == "admin":
        raise admin_rejected("下单")
    if not isinstance(payload, dict):
        raise _fields_error({"body": "请求体必须为 JSON 对象"})
    if isinstance(expected_price, Decimal):
        token = ExpectedPriceToken.from_value(expected_price)
    elif expected_price is None:
        token = ExpectedPriceToken()
    else:
        token = expected_price
    # 非锁读提示（product_id 类型 9001 与可购性先在锁外给出稳定错误）
    product = _orderable_product_or_error(buyer, payload.get("product_id"))

    if not _acquire_product_lock(product.id):
        raise ApiError(
            ErrorCode.PRODUCT_STATUS_CONFLICT, message="商品已被锁定，请稍后重试"
        )
    try:
        order: Order | None = None
        for attempt in (1, 2):
            # ---- v2.3 锁序：买卖双方用户 id 升序逐主键 → 商品行 ----
            party_rows = _lock_party_rows(buyer.id, product.seller_id)
            locked_product = _lock_row(Product, id=product.id)
            _assert_orderable(locked_product, buyer)  # 锁后当前读复核
            seller_row = party_rows[locked_product.seller_id]
            # 卖家认证/学校防御复核（撤证与下架同事务原子，此态仅理论存在；
            # 失败按「已下架」3001 语义映射，不泄漏对端状态）
            if (
                seller_row is None
                or seller_row.auth_status != "approved"
                or seller_row.school_id != locked_product.school_id
            ):
                raise ApiError(
                    ErrorCode.PRODUCT_STATUS_CONFLICT,
                    message=_ORDERABLE_CONFLICT_MESSAGES["off_sale"],
                )
            # ---- 价格及地点备注字段（资源复核后，契约校验链顺序）----
            fields: dict[str, str] = {}
            deal_place = payload.get("deal_place")
            if deal_place is not None and (
                not isinstance(deal_place, str) or len(deal_place) > 50
            ):
                fields["deal_place"] = "交易地点不得超过 50 字符"
            buyer_remark = payload.get("buyer_remark")
            if buyer_remark is not None and (
                not isinstance(buyer_remark, str) or len(buyer_remark) > 200
            ):
                fields["buyer_remark"] = "买家备注不得超过 200 字符"
            if fields:
                db.session.rollback()
                raise _fields_error(fields)
            amount = _validated_expected_price(token)
            # ---- 锁内精确比价（不等仅本入口变价 9003 且零写）----
            if amount != locked_product.price:
                db.session.rollback()
                raise ApiError(ErrorCode.CONFLICT, message=PRICE_CHANGED_MESSAGE)

            # ---- 图集/文件锁 + 私有封面副本 + 同版本写入 ----
            # created_final_abs 先置 None（报告 F3）：uk 冲突真实发生在
            # helper 内 flush 处（早于返回赋值），except 分支不得引用未
            # 绑定变量；flush 处冲突的本次独占终建文件已由 helper 就地
            # 清理，None 不二次清理；commit 处冲突（理论面）变量已绑定 →
            # 由此处清理
            created_final_abs: Path | None = None
            try:
                order, created_final_abs = _copy_cover_and_write_order(
                    locked_product, buyer, amount, deal_place, buyer_remark
                )
                db.session.commit()
            except IntegrityError:  # uk_order_no 撞唯一：整体回滚后重试一次
                db.session.rollback()
                # 仅清理本次独占创建且确定未被引用的终建文件（helper 已
                # 就地清理 flush 处冲突时为 None）；复用他人文件绝不清理
                if created_final_abs is not None:
                    _cleanup_unreferenced_cover(created_final_abs)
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
    """取消时正常回架：条件更新 ``WHERE status='trading'`` → on_sale。

    处置豁免由 cancel 在锁后判定；其余异常状态影响行数 0 时整批回滚，
    包括已 flush 的订单、退款及流水，返回固定订单 9003。
    """
    result = db.session.execute(
        sa_update(Product)
        .where(Product.id == product_id, Product.status == "trading")
        .values(status="on_sale", updated_at=Product.updated_at)
    )
    if result.rowcount == 0:
        db.session.rollback()
        raise _order_action_unavailable()


def _mark_product_sold(product_id: int, sold_at: datetime) -> None:
    """商品转已售（完成）：条件更新 ``WHERE status='trading'`` → sold + sold_at。"""
    result = db.session.execute(
        sa_update(Product)
        .where(Product.id == product_id, Product.status == "trading")
        .values(status="sold", sold_at=sold_at, updated_at=Product.updated_at)
    )
    if result.rowcount == 0:
        db.session.rollback()
        raise _order_action_unavailable()


# ---- 投影（v2.3 A.2：精确字段 + viewer_role，不含实时对端身份/商品链接）----


def _snapshot_payload(order: Order) -> dict:
    """OrderProductSnapshot：新单 available（标题/成色/封面非空）；旧单
    unavailable 三者 null——**永久不回填当前商品/图片**（含封面文件丢失，
    仍保持 available 标记，由封面路由 404 表达）。"""
    if order.snapshot_state != "available":
        return {
            "snapshot_state": "unavailable",
            "title": None,
            "condition": None,
            "cover": None,
        }
    return {
        "snapshot_state": "available",
        "title": order.snapshot_title,
        "condition": order.snapshot_condition,
        "cover": {"url": f"/api/images/order-covers/{order.id}"},
    }


def _review_payload(order: Order) -> dict | None:
    """OrderReview：reviewer 恒 ``{"label": "买家"}``；product_title 仅取
    本订单快照标题（旧单 null），不读 Review.product 当前标题、不含商品/
    评价者 ID。评价创建成功响应共用本投影（review_service）。"""
    review = order.review
    if review is None:
        return None
    return {
        "id": review.id,
        "order_id": order.id,
        "rating": review.rating,
        "content": review.content,
        "reviewer": {"label": "买家"},
        "created_at": iso8(review.created_at),
        "product_title": order.snapshot_title,
    }


def summary_payload(order: Order, viewer_id: int) -> dict:
    """契约 OrderSummary：``id, order_no, status, amount, created_at,
    viewer_role, product`` 精确七字段——viewer_role 仅为本人角色，不返回
    对端稳定 ID/主页/商品链接（防探测：调用方已保证 viewer 是参与者）。"""
    return {
        "id": order.id,
        "order_no": order.order_no,
        "status": order.status,
        "amount": money(order.amount),
        "created_at": iso8(order.created_at),
        "viewer_role": "buyer" if viewer_id == order.buyer_id else "seller",
        "product": _snapshot_payload(order),
    }


def detail_payload(order: Order, viewer_id: int) -> dict:
    """契约 OrderDetail：Summary 加且仅加 ``deal_place, buyer_remark,
    pay_deadline, timeline, payment, review``。timeline 按 ``(created_at,
    id)`` 稳定排序（元素形态见 ``OrderStatusLog.to_dict`` 固定投影）；
    ``pay_deadline`` 为配置派生值。"""
    data = summary_payload(order, viewer_id)
    data.update(
        {
            "deal_place": order.deal_place,
            "buyer_remark": order.buyer_remark,
            "pay_deadline": iso8(_pay_deadline_of(order)),
            "timeline": [
                log.to_dict()
                for log in sorted(order.status_logs, key=lambda item: (item.created_at, item.id))
            ],
            "payment": order.payment.to_dict() if order.payment is not None else None,
            "review": _review_payload(order),
        }
    )
    return data


# ---- 列表 / 详情 ----


def list_orders(
    user: User, role: str, status: str | None, page: int, page_size: int
) -> dict:
    """订单列表（v2.3 A.1 / R8-be6）：按本人 buyer/seller **成员**过滤，
    **显式绕过 ``scoped_query``**——订单读授权按参与者，不按当前学校
    （迁校后旧校订单仍可读历史；商品/用户等旧校资源仍按各自可见性）。

    role=bought 买到的（缺省）/ sold 卖出的；status 单选；
    ``(created_at DESC, id DESC)`` 倒序分页。管理员入口 9003。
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
    # 订单读授权按参与者（buyer_id/seller_id 成员），不按当前学校——
    # 注释即实现意图声明（R8/be-6：不注入 school_id 过滤）
    member_column = Order.buyer_id if role == "bought" else Order.seller_id
    query = db.session.query(Order).filter(member_column == user.id)
    if status is not None:
        query = query.filter(Order.status == status)
    query = query.order_by(Order.created_at.desc(), Order.id.desc())
    total = query.count()
    rows = query.offset((page - 1) * page_size).limit(page_size).all()
    return {
        "items": [summary_payload(o, user.id) for o in rows],
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": (total + page_size - 1) // page_size,
    }


def _own_order_or_404(user: User, order_id: int, *, buyer_only: bool) -> Order:
    """取本人订单（防探测）：详情买卖双方皆可；支付/完成/取消/评价仅买家。

    非本人 / 不存在一律 404/9002（不区分两种情况）。v2.3 读路径不按当前
    学校过滤（订单读授权按参与者）。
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
    """订单详情（买卖双方；v2.3 快照投影——不含实时对端身份/商品链接）。"""
    if user.role == "admin":
        raise admin_rejected("查看订单")
    order = _own_order_or_404(user, order_id, buyer_only=False)
    return detail_payload(order, user.id)


def get_buyer_order(user: User, order_id: int) -> Order:
    """公开入口：取买家本人的订单（非买家/不存在一律 404/9002）。

    review_service 五入口锁定改造后经 ``_locked_order_for_action`` 取单，
    本函数保留为非锁定读取面（跨 service 只读复用，不引用对方私有名）。
    """
    return _own_order_or_404(user, order_id, buyer_only=True)


# ---- 支付 / 完成 / 取消（v2.3 五入口锁序重排 §链.8 / R7 规则 3）----


def _locked_order_for_action(
    user: User, order_id: int, *, buyer_only: bool
) -> tuple[Order, Product]:
    """五入口（pay_intent/pay_status/cancel/complete/review）共用锁定取单。

    锁序（R7 规则 3）：防探测取单（无锁提示，非成员/缺失 404/9002）→
    买卖双方用户 id **升序**逐主键 ``FOR UPDATE`` → 商品行 → 订单行；
    锁后当前读复核：

    - 本人成员资格（防探测面，404/9002）；
    - 本人 ``approved`` 且 ``school_id == order.school_id``——不满足即
      ``403/1004``（本人未认证先 1004；装饰器先拦后此处复核收口时窗）；
    - 对端 ``approved`` 且同订单校——不满足即五入口固定 ``409/9003``
      （双方禁写、不透露对端状态；不核对端当前学校以外的实时资料）；
    - 订单状态域由各入口在持有订单行锁后继续复核（固定文案）。

    SQLite（测试库）``FOR UPDATE`` 为 no-op，语义由锁后复核承担；真实
    MySQL 双事务交错验证移交 int5。
    """
    if user.role == "admin":
        raise _order_action_unavailable()
    hint = db.session.get(Order, order_id)
    if hint is None:
        raise order_not_found()
    if buyer_only:
        if hint.buyer_id != user.id:
            raise order_not_found()
    elif user.id not in (hint.buyer_id, hint.seller_id):
        raise order_not_found()
    party_rows = _lock_party_rows(hint.buyer_id, hint.seller_id)
    product = _lock_row(Product, id=hint.product_id)
    order = _lock_row(Order, id=order_id)
    # 锁后复核成员资格（订单行当前读；buyer/seller 于行内固定，防会话
    # 对象陈旧/并发换单的假阳性）
    if buyer_only:
        if order.buyer_id != user.id:
            raise order_not_found()
    elif user.id not in (order.buyer_id, order.seller_id):
        raise order_not_found()
    me = party_rows[user.id]
    other_id = order.seller_id if user.id == order.buyer_id else order.buyer_id
    other = party_rows.get(other_id)
    if me is None or me.auth_status != "approved" or me.school_id != order.school_id:
        raise ApiError(ErrorCode.CAMPUS_VERIFICATION_REQUIRED)  # 本人未认证 403/1004
    if (
        other is None
        or other.auth_status != "approved"
        or other.school_id != order.school_id
    ):
        raise _order_action_unavailable()  # 对端不满足 → 双方禁写固定文案
    return order, product


def pay_intent(user: User, order_id: int, payload: dict | None) -> dict:
    """发起模拟支付：仅买家、仅 pending_payment；创建（或复用）pending 支付记录。

    幂等复用：已有支付记录（含重复调用）原样返回二维码数据，channel 保持
    首次发起值；qr_content 为契约固定文案常量（AC-11，勿改一字）。
    v2.3：全部状态冲突（含管理员/重复发起）统一五入口固定 9003 文案。
    """
    fields: dict[str, str] = {}
    order, product = _locked_order_for_action(user, order_id, buyer_only=True)
    channel = "wechat"
    raw_channel = (payload or {}).get("channel")
    if raw_channel is not None:
        if raw_channel in PAYMENT_CHANNELS:
            channel = raw_channel
        else:
            fields["channel"] = "channel 取值须为 wechat 或 alipay"
    if fields:
        db.session.rollback()
        raise _fields_error(fields)
    if order.status != "pending_payment" or product.forced_off:
        db.session.rollback()
        raise _order_action_unavailable()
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
    else:
        db.session.rollback()  # 幂等复用零写入（释放行锁）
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

    - **v2.3 锁序**：五入口共用 ``_locked_order_for_action``（用户升序→
      商品→订单行锁）后复核推进——订单行锁持有下无并发推进者，原条件
      更新抢权（B-1）由行锁 + 当前读复核承接（SQLite 测试库由复核承担）；
    - **严格前置**：无支付记录 → 五入口固定 9003（契约「未发起支付属状
      态冲突」），**不自动补建**（决策点 10 用户改选）；
    - **查询即推进**：pending_payment → 同一事务（支付记录 paid + 订单
      paid + 状态流水）→ commit 后失效商品详情缓存并 emit ORDER_PAID
      （购买画像在支付时点触发，决策点 12）；
    - **幂等**：已 paid 直返（不重复推进、不重复 emit，rollback 释放锁）；
    - cancelled / closed / completed → 五入口固定 9003。
    """
    order, product = _locked_order_for_action(user, order_id, buyer_only=True)
    payment = order.payment
    if payment is None:
        db.session.rollback()
        raise _order_action_unavailable()  # 未发起支付属状态冲突（契约固定文案）
    if order.status == "paid":
        db.session.rollback()  # 幂等直返（零写入；释放行锁）
        return _pay_status_payload(order, payment)
    # 已 paid 的零写幂等保持原序；仅 pending 推进消费锁后处置态。
    if order.status != "pending_payment" or product.forced_off:
        db.session.rollback()
        raise _order_action_unavailable()
    now = cst_now()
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

    订单 + 商品 + 流水同一事务（v2.3 五入口锁序）；commit 后失效商品详情
    缓存并 emit product.status_changed（购买画像已在支付成功时点触发）。
    全部状态冲突统一五入口固定 9003 文案。
    """
    order, _product = _locked_order_for_action(user, order_id, buyer_only=True)
    if order.status != "paid":
        db.session.rollback()
        raise _order_action_unavailable()
    now = cst_now()
    order.completed_at = now
    _transition(order, "completed", user.id, "买家确认交易完成")
    _mark_product_sold(order.product_id, now)  # 条件更新；0 行 → 回滚 9003
    db.session.commit()
    product_service.invalidate_detail_cache(order.product)
    events.emit(events.PRODUCT_STATUS_CHANGED, order.product, "trading")
    return order


def cancel(user: User, order_id: int) -> Order:
    """取消订单（按状态分叉）：pending 直接取消 / paid 协商取消（支付置 refunded）。

    商品回架（trading → on_sale 条件更新）与状态流水同一事务；仅
    off_sale + forced_off 处置豁免回架，仍可取消/退款。commit 后失效缓存并
    emit product.status_changed（真实旧/最终状态，复用 b2 订阅方）；
    购买画像不回滚（决策点 12 已知取舍）。
    v2.3：撤销认证后用户 cancel 不可成功（锁内本人复核 1004/对端复核
    9003）；全部状态冲突统一五入口固定 9003 文案。
    """
    order, product = _locked_order_for_action(user, order_id, buyer_only=True)
    if order.status == "pending_payment":
        note = "买家取消订单，"
    elif order.status == "paid":
        note = "协商取消，支付退款，"
    else:
        db.session.rollback()
        raise _order_action_unavailable()
    old_status = product.status
    if product.forced_off:
        if old_status != "off_sale":  # 只豁免真实处置态，不吞掉异常组合
            db.session.rollback()
            raise _order_action_unavailable()
        note += "商品保持下架"
    else:
        # 共用锁定入口已当前读核卖家 approved 且同订单校；回架还须同商品校。
        if product.school_id != order.school_id:
            db.session.rollback()
            raise _order_action_unavailable()
        note += "商品重新上架"
    if order.status == "paid" and order.payment is not None:
        order.payment.status = "refunded"
    _transition(order, "cancelled", user.id, note)
    if not product.forced_off:
        _restore_product_on_sale(order.product_id)  # 其他非 trading 态仍整批回滚
    db.session.commit()
    product_service.invalidate_detail_cache(product)
    events.emit(events.PRODUCT_STATUS_CHANGED, product, old_status)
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
    """关闭单个超时订单（独立事务：订单关闭 + 商品回架分叉 + 流水）。

    v2.3/R7 系统超时锁序：**卖家用户 → 商品 → 订单**当前读（不检查买家
    准入）。订单行锁 + 当前读复核承担竞态判定（并发 cancel/另一扫描已
    处置 → 复核非 pending → 跳过）。回架分叉（R7 规则 3）：
    ``trading`` 且卖家 approved 且同商品校 → on_sale；卖家未认证/异校 →
    保持 off_sale（不代为上架）；``forced_off`` 维持处置（off_sale 不动）；
    商品已脱离 trading（并发编辑/删除等）→ 保持原状不回滚关单。
    返回是否实际关闭。
    """
    hint = db.session.get(Order, order_id)
    if hint is None or hint.status != "pending_payment":
        return False
    seller = db.session.execute(
        db.select(User).where(User.id == hint.seller_id).with_for_update()
    ).scalar_one()
    product = _lock_row(Product, id=hint.product_id)
    order = _lock_row(Order, id=order_id)
    if order.status != "pending_payment":  # 与 cancel/另一轮扫描竞态：跳过
        db.session.rollback()
        return False
    order.status = "closed"
    _write_log(order, "pending_payment", "closed", order.buyer_id, "支付超时自动关闭")
    _restock_after_timeout(product, seller)
    db.session.commit()
    product_service.invalidate_detail_cache(order.product)
    events.emit(events.PRODUCT_STATUS_CHANGED, order.product, "trading")
    return True


def _restock_after_timeout(product: Product, seller: User | None) -> None:
    """超时关闭后的商品回架分叉（R7：不承诺回架成功才允许关单）。

    - 商品非 ``trading``（已并发处置/删除）→ 保持原状；
    - ``forced_off`` → 置回 off_sale（处置维持，商品不回架——R2/B3）；
    - 卖家 approved 且 ``school_id == product.school_id`` → on_sale；
    - 卖家未认证/异校（或行缺失防御）→ 置 off_sale（R7 规则 3，不代为
      上架；等卖家重新认证后自行上架）。
    """
    if product.status != "trading":
        return
    if product.forced_off:
        product.status = "off_sale"
        return
    if (
        seller is not None
        and seller.auth_status == "approved"
        and seller.school_id == product.school_id
    ):
        product.status = "on_sale"
    else:
        product.status = "off_sale"
