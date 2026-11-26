"""用户域服务：个人资料读取/更新、密码修改、头像更新、用户主页（b3be）。

字段规则按批次计划「3.0 字段校验对照表」在 service 独立复验，不信任
客户端；``phone`` 须匹配 ``^1\\d{10}$``、空串清除存 NULL；approved 且
昵称变更 → ``display_name`` 重算（FR-USR-10 / AC-04）。
"""

import logging
import re
import time
from typing import TYPE_CHECKING

from sqlalchemy import func, or_

from src.common import security, token_store, uploads
from src.common.errors import ApiError, ErrorCode
from src.model import Order, Product, User, db, iso8, money
from src.services import admin_log_service, review_service
from src.services.auth_service import EMAIL_RE, PASSWORD_RE

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from werkzeug.datastructures import FileStorage

# 契约 3.0：phone 填写时为 1 开头的 11 位纯数字；空串 = 清除
PHONE_RE = re.compile(r"^1\d{10}$")


def _fields_error(fields: dict[str, str]) -> ApiError:
    return ApiError(ErrorCode.VALIDATION_ERROR, data={"fields": fields})


def user_not_found() -> ApiError:
    """防探测统一口径：不存在 / 非本校一律 404/9002，不区分两种情况。"""
    return ApiError(ErrorCode.NOT_FOUND, message="用户不存在")


def get_profile(user_id: int) -> User:
    """当前登录用户资料；登录态用户已不存在视为登录失效（401/1001）。"""
    user = db.session.get(User, user_id)
    if user is None:
        raise ApiError(ErrorCode.TOKEN_INVALID)
    return user


def update_profile(user: User, payload: object) -> User:
    """更新资料：仅更新请求体中出现的字段（username / student_no 不可改）。"""
    if not isinstance(payload, dict):
        raise _fields_error({"body": "请求体必须为 JSON 对象"})

    fields: dict[str, str] = {}
    updates: dict[str, object] = {}
    if "nickname" in payload:
        nickname = payload["nickname"]
        if not isinstance(nickname, str) or not 1 <= len(nickname) <= 32:
            fields["nickname"] = "昵称长度须为 1–32 字符"
        else:
            updates["nickname"] = nickname
    if "email" in payload:
        email = payload["email"]
        if not isinstance(email, str) or not EMAIL_RE.fullmatch(email):
            fields["email"] = "邮箱格式不正确"
        else:
            updates["email"] = email
    if "phone" in payload:
        phone = payload["phone"]
        if phone is None or phone == "":
            updates["phone"] = None  # 空串/null = 清除，存 NULL
        elif isinstance(phone, str) and PHONE_RE.fullmatch(phone):
            updates["phone"] = phone
        else:
            fields["phone"] = "手机号须为 1 开头的 11 位纯数字；空串表示清除"
    if fields:
        raise _fields_error(fields)

    nickname_changed = False
    for key, value in updates.items():
        if key == "nickname" and value != user.nickname:
            nickname_changed = True
        setattr(user, key, value)
    if nickname_changed:
        if user.auth_status == "approved":
            user.display_name_recalc(user.school, user.campus)
        else:
            # 未认证 / pending / rejected：展示名 = 昵称（FR-USR-10）
            user.display_name_recalc(None, None)
    db.session.commit()
    return user


def change_password(user: User, old_password: object, new_password: object) -> None:
    """修改密码：原密码错误 400/2003；新密码强度同注册（9001）；bcrypt 落库。"""
    fields: dict[str, str] = {}
    if not isinstance(old_password, str) or not old_password:
        fields["old_password"] = "原密码必填"
    if not isinstance(new_password, str) or not PASSWORD_RE.fullmatch(new_password):
        fields["new_password"] = "密码长度须为 8–64 位且同时包含字母与数字"
    if fields:
        raise _fields_error(fields)
    if not security.verify_password(old_password, user.password_hash):
        raise ApiError(ErrorCode.OLD_PASSWORD_MISMATCH)
    user.password_hash = security.hash_password(new_password)
    db.session.commit()


def update_avatar(user: User, file_storage: "FileStorage | None") -> User:
    """头像上传：四件套校验 + images 落库 + user 头像指针，同一事务提交。

    旧头像文件保留，头像绑定后标记为已使用。
    """
    image = uploads.validate_and_save(file_storage, "avatar")
    image.owner_id = user.id
    db.session.add(image)
    if user.avatar is not None and user.avatar.preview_state == "unused":
        user.avatar.preview_state = "consumed"  # 旧版本已绑定的头像
    image.preview_state = "consumed"
    user.avatar = image  # 关系赋值，插入顺序由 ORM 保证
    db.session.commit()
    return user


# ---- 用户主页（b3be，FR-USR-11）----


def _visible_user_or_404(viewer: User, target_id: int) -> User:
    """主页可见性：本人 / 同校 / 管理员跨校；非本校或不存在一律 404/9002
    （防探测，不区分两种情况）。"""
    target = db.session.get(User, target_id)
    if target is None:
        raise user_not_found()
    if viewer.role != "admin" and target.school_id != viewer.school_id:
        raise user_not_found()
    return target


def _count_on_sale(seller_id: int) -> int:
    """在售商品数（命中 ``idx_seller_status`` 复合索引）。"""
    return (
        db.session.query(func.count(Product.id))
        .filter(Product.seller_id == seller_id, Product.status == "on_sale")
        .scalar()
    )


def get_public_profile(viewer: User, target_id: int) -> dict:
    """契约 UserPublicProfile 组装（命名裁定决策点 19：UserProfile 已被占用）。

    信誉分与评价统计经 review_service（stats 缓存优先）；不含用户名/学号/
    邮箱等私密字段。
    """
    target = _visible_user_or_404(viewer, target_id)
    return {
        "id": target.id,
        "display_name": target.display_name,
        "nickname": target.nickname,
        "avatar": target.avatar.ref_dict() if target.avatar is not None else None,
        "credit_score": money(target.credit_score),
        "review_stats": review_service.review_stats(target.id),
        "on_sale_count": _count_on_sale(target.id),
    }


def list_received_reviews(
    viewer: User, target_id: int, page: int, page_size: int
) -> dict:
    """收到的评价分页（v2.3 PublicReviewItem 匿名投影；created_at 倒序；
    条目缓存 TTL 300s 评价提交时失效——v2 键版本隔离旧 ReviewItem 缓存）。"""
    target = _visible_user_or_404(viewer, target_id)
    total = review_service.count_reviews(target.id)
    items = review_service.list_public_reviews(target.id, page, page_size)
    return {
        "items": items,
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": (total + page_size - 1) // page_size,
    }


# ============================================================
# b5 用户管理（跨校列表 / 封禁 / 撤销认证）
# ============================================================

# 注意：管理端查询不走 scoped_query（管理员跨校是需求本职，g.school_id
# 语义不适用；admin 路由全部 admin_required）。
_BAN_LOG_REASON = "已触发令牌版本失效 + jti 拉黑"  # 事务内不含数量（R2/B6）
_KEYWORD_MAX = 100


def _escape_like(keyword: str) -> str:
    """keyword 字面化：``\\`` ``%`` ``_`` 转义后按普通字符匹配（参数化）。"""
    return keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _admin_user_item(user: User, product_count: int, order_count: int) -> dict:
    """契约 AdminUserItem 组装——**零 email/phone**（需求硬约束）。"""
    return {
        "id": user.id,
        "username": user.username,
        "student_no": user.student_no,
        "nickname": user.nickname,
        "display_name": user.display_name,
        "school": user.school.ref_dict() if user.school is not None else None,
        "campus": user.campus.ref_dict() if user.campus is not None else None,
        "role": user.role,
        "auth_status": user.auth_status,
        "status": user.status,
        "product_count": product_count,
        "order_count": order_count,
        "created_at": iso8(user.created_at),
    }


def admin_list_users(
    school_id: int | None,
    auth_status: str | None,
    status: str | None,
    keyword: str | None,
    page: int,
    page_size: int,
) -> dict:
    """跨校用户列表：筛选 + 字面 keyword + 计数聚合（一次算齐，防 N+1）。

    ``product_count`` = 未删除商品数；``order_count`` = 本人作为买家或卖家
    参与的全部状态订单并集（同一订单双角色只计一次，按订单 id 去重）。
    ``(created_at DESC, id DESC)`` 排序；非法值域由路由层校验。
    """
    conditions = []
    if school_id:
        conditions.append(User.school_id == school_id)
    if auth_status:
        conditions.append(User.auth_status == auth_status)
    if status:
        conditions.append(User.status == status)
    if keyword:
        pattern = f"%{_escape_like(keyword[:_KEYWORD_MAX])}%"
        conditions.append(
            or_(
                User.username.like(pattern, escape="\\"),
                User.student_no.like(pattern, escape="\\"),
                User.display_name.like(pattern, escape="\\"),
            )
        )

    # 聚合子查询一次算齐（对齐 b2 S-1 先例；SQL 计数断言见 test_admin_users）
    product_sq = (
        db.session.query(func.count(Product.id))
        .filter(Product.seller_id == User.id, Product.status != "deleted")
        .scalar_subquery()
    )
    order_sq = (
        db.session.query(func.count(func.distinct(Order.id)))
        .filter(or_(Order.buyer_id == User.id, Order.seller_id == User.id))
        .scalar_subquery()
    )
    base = db.session.query(User, product_sq, order_sq)
    if conditions:
        base = base.filter(*conditions)
    total = db.session.query(func.count(User.id))
    if conditions:
        total = total.filter(*conditions)
    total = total.scalar()
    rows = (
        base.order_by(User.created_at.desc(), User.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "items": [
            _admin_user_item(user, int(product_count or 0), int(order_count or 0))
            for user, product_count, order_count in rows
        ],
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": (total + page_size - 1) // page_size,
    }


def admin_set_status(admin: User, user_id: int, payload: dict) -> dict:
    """封禁 / 解封（校验链 R1 顺序；ban 双保险 + 持久版本层 + WS 扫描）。

    校验链：9001(action) → 404/9002(不存在) → 409/9003(目标是自己) →
    404/9002(目标 role!=student——admin 不可封，防枚举) → 409/9003(重复
    封禁/解封)。ban 单事务（R7 规则 3 + 第 10 步接线）：目标行
    ``FOR UPDATE``（与握手当前读全序互斥）→ **关门 bump** → status=banned
    + token_version += 1 + 日志（reason 不含数量）→ commit/rollback →
    **开门 bump**（世代绝不回退）；commit 后 revoke_all（加速层，失败仅
    告警——拒绝即时性由版本层 + 汇合点保证）与 ``disconnect_user_sockets``
    （§链.3 commit → 扫描；清理失败 → quarantine，S9 模式）。unban 仅翻
    status、version 不回退。
    """
    if not isinstance(payload, dict):
        raise _fields_error({"body": "请求体必须为 JSON 对象"})
    action = payload.get("action")
    if action not in ("ban", "unban"):
        raise _fields_error({"action": "action 取值非法"})
    from src.common import socketio as ws_common

    # 目标行 FOR UPDATE 当前读（SQLite 下 no-op，语义由锁后判定承担；
    # 与握手 FOR UPDATE 读全序互斥——封禁期间的握手必读到 banned）
    target = db.session.execute(
        db.select(User).where(User.id == user_id).with_for_update()
    ).scalar_one_or_none()
    if target is None:
        raise ApiError(ErrorCode.NOT_FOUND)
    if target.id == admin.id:
        raise ApiError(ErrorCode.CONFLICT)  # 自封禁/自解封（先于 admin-404）
    if target.role != "student":
        raise ApiError(ErrorCode.NOT_FOUND)  # 管理员账号不可封（防枚举）
    expected = "banned" if action == "ban" else "active"
    if target.status == expected:
        raise ApiError(ErrorCode.CONFLICT)  # 重复封禁/解封

    failures = []
    if action == "ban":
        ws_common.close_gate([target.id])  # 先锁用户行 → 关门 bump（持锁）
        try:
            target.status = "banned"
            target.token_version += 1  # 与 status 同一 commit（MySQL 权威）
            admin_log_service.record_admin_log(
                admin, "user", target.id, f"用户 {target.nickname}", "ban",
                reason=_BAN_LOG_REASON,
            )
            db.session.commit()
        except Exception:
            db.session.rollback()  # 回滚后开门（结果与提交对称，R7）
            raise
        finally:
            ws_common.open_gate([target.id])  # commit/rollback 后开门 bump
        # commit 后加速层 + WS 扫描（失败仅告警；commit → 扫描为顺序约定）
        _, token_failed = token_store.revoke_all_with_status(target.id, time.time())
        disconnected, socket_failed = ws_common.disconnect_user_sockets_with_status(target.id)
        if token_failed:
            failures.append("令牌黑名单同步失败，封禁已生效")
        if socket_failed:
            failures.append("部分在线连接断开失败，连接已限制")
        logger.info(
            "ban post-commit sweep user=%s disconnected_sids=%d",
            target.id, disconnected)
    else:
        target.status = "active"  # token_version 不回退（解封不复活旧令牌）
        admin_log_service.record_admin_log(
            admin, "user", target.id, f"用户 {target.nickname}", "unban"
        )
        db.session.commit()
    result = _admin_user_item(target, *_admin_counts(target.id))
    if failures:
        result.update(degraded=True, degraded_reason="。".join(failures))
    return result


def _admin_counts(user_id: int) -> tuple[int, int]:
    """单用户 product/order 计数（封禁/撤证响应组装复用）。"""
    product_count = (
        db.session.query(func.count(Product.id))
        .filter(Product.seller_id == user_id, Product.status != "deleted")
        .scalar()
    )
    order_count = (
        db.session.query(func.count(func.distinct(Order.id)))
        .filter(or_(Order.buyer_id == user_id, Order.seller_id == user_id))
        .scalar()
    )
    return int(product_count or 0), int(order_count or 0)


def admin_revoke_certification(admin: User, user_id: int) -> dict:
    """撤销校园认证（仅 student；其他角色含 admin 一律 404/9002）。

    锁序（R5/B3 + R7 规则 3 + 第 10 步接线）：卖家行 FOR UPDATE（当前读
    复核仍 approved——并发审核败者 9003）→ **关门 bump** → 该用户名下
    商品行批量 FOR UPDATE（持卖家行期间发布与订单回架无法并发，集合锁内
    稳定）→ on_sale 置 off_sale → 认证态 unverified + school/campus 清空 +
    展示名仅昵称 + 日志 → commit/rollback → **开门 bump**（世代绝不回退）。
    不动 forced_off/moderation_status；``last_approved_school_id``/``known``
    保留（撤销保留旧校）；commit 后 ``disconnect_user_sockets``（§链.3
    commit → 扫描；清理失败 → quarantine，S9 模式）。
    """
    from src.common import socketio as ws_common

    # ① 卖家行 FOR UPDATE，覆盖 identity map 中可能存在的旧认证状态。
    target = db.session.get(User, user_id, with_for_update=True, populate_existing=True)
    if target is None or target.role != "student":  # 含管理员自请求 → 404
        raise ApiError(ErrorCode.NOT_FOUND)
    if target.auth_status != "approved":
        raise ApiError(ErrorCode.CONFLICT)
    ws_common.close_gate([target.id])  # 先锁用户行 → 关门 bump（持锁）
    try:
        # ② 商品行批量 FOR UPDATE 扫描（集合锁内稳定）
        products = db.session.scalars(
            db.select(Product)
            .where(
                Product.seller_id == target.id,
                Product.status.in_(("on_sale", "off_sale")),
            )
            .with_for_update()
        ).all()
        for product in products:
            if product.status == "on_sale":
                product.status = "off_sale"  # trading 保持（由活跃订单保护）
        # ③ 认证态回退（保留 last_approved_school_id / school_history_state）
        target.auth_status = "unverified"
        target.school_id = None
        target.campus_id = None
        target.display_name_recalc(None, None)
        admin_log_service.record_admin_log(
            admin, "user", target.id, f"用户 {target.nickname}", "revoke_cert"
        )
        db.session.commit()
    except Exception:
        db.session.rollback()  # 回滚后开门（结果与提交对称，R7）
        raise
    finally:
        ws_common.open_gate([target.id])  # commit/rollback 后开门 bump
    # commit 后 WS 扫描（静默客户端一并断开；清理失败 → quarantine 并告警）
    disconnected, socket_failed = ws_common.disconnect_user_sockets_with_status(target.id)
    logger.info(
        "revoke post-commit sweep user=%s disconnected_sids=%d",
        target.id, disconnected)
    result = _admin_user_item(target, *_admin_counts(target.id))
    if socket_failed:
        result.update(degraded=True, degraded_reason="部分在线连接断开失败，认证撤销已生效")
    return result
