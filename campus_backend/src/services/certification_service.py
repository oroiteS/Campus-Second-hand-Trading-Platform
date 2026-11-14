"""校园认证域服务：申请提交与我的历史 + 管理审核（批次 5）。

提交 = 图片记录 + 申请记录 + 用户状态置 pending，同一事务 commit，
部分失败全回滚；审核动作（队列 / approve / reject）自批次 5 起在本层。

审核锁序（R7，总纲规则 2）：先无锁取申请 ``user_id`` 作提示（只取标量、
不缓存实体，锁后复核不读旧快照）→ 用户主键 FOR UPDATE → 申请主键
FOR UPDATE → 锁后复核归属与 pending（双管理员串行，败者 9003）。
approve 单事务：申请落库 + 用户学校/校区/认证态 + ``last_approved_school_id``
/ ``known`` + 展示名重算 + **既有会话迁校审计三分支**（异校 → ``invalidated_at``；
同校保持；有 approved 历史且无法证明无迁校 → ``history_audit_state=pending``
只读）+ 操作日志；reject 单事务：申请驳回 + **用户认证态同步置 rejected**
（R1：保证「驳回 → 修改材料重提」可达）+ 操作日志。
"""

from typing import TYPE_CHECKING

from sqlalchemy import or_

from src.common import uploads
from src.common.errors import ApiError, ErrorCode
from src.model import (
    AuthApplication,
    Campus,
    Conversation,
    School,
    User,
    cst_now,
    db,
    iso8,
)
from src.services import admin_log_service

if TYPE_CHECKING:
    from werkzeug.datastructures import FileStorage

# 允许提交的认证状态（契约：pending / approved 不允许，管理员无需认证）
_SUBMITTABLE_STATUSES = ("unverified", "rejected")
# 审核队列合法筛选值（契约 query `status`，缺省 pending）
_REVIEW_STATUS_FILTERS = ("pending", "approved", "rejected")


def _fields_error(fields: dict[str, str]) -> ApiError:
    return ApiError(ErrorCode.VALIDATION_ERROR, data={"fields": fields})


def _parse_id(form, name: str, fields: dict[str, str], *, required: bool) -> int | None:
    """解析表单整数 id（multipart 字段均为字符串），异常写入字段错误。"""
    raw = form.get(name)
    if raw is None or raw == "":
        if required:
            fields[name] = "必填"
        return None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        fields[name] = "必须为整数"
        return None
    if value < 1:
        fields[name] = "必须为正整数"
        return None
    return value


def submit(
    user: User, form, file_storage: "FileStorage | None"
) -> AuthApplication:
    """提交认证申请；表单复验 9001，状态闸门 9003（管理员提交亦 9003）。"""
    # 1) 状态闸门（先于文件校验，避免无谓的落盘）
    if user.role == "admin":
        raise ApiError(ErrorCode.CONFLICT, message="管理员无需校园认证")
    if (
        user.role != "student"
        or user.auth_status not in _SUBMITTABLE_STATUSES
    ):
        raise ApiError(ErrorCode.CONFLICT)  # pending / approved 重复提交

    # 2) 表单字段独立复验（不信任客户端）
    fields: dict[str, str] = {}
    school_id = _parse_id(form, "school_id", fields, required=True)
    campus_id = _parse_id(form, "campus_id", fields, required=False)

    real_name = form.get("real_name")
    if not isinstance(real_name, str) or not 1 <= len(real_name) <= 32:
        fields["real_name"] = "真实姓名长度须为 1–32 字符"

    student_no = form.get("student_no")
    if student_no != user.student_no:  # 防代认证：须与注册学号完全一致
        fields["student_no"] = "学号须与注册学号完全一致"

    school = db.session.get(School, school_id) if school_id is not None else None
    if school is None or school.status != "enabled":
        fields["school_id"] = "学校不存在或已停用"
    elif school.multi_campus:
        campus = db.session.get(Campus, campus_id) if campus_id is not None else None
        if campus is None or campus.school_id != school.id or campus.status != "enabled":
            fields["campus_id"] = "多校区学校必须选择该校启用中的校区"
    elif campus_id is not None:
        fields["campus_id"] = "单校区学校必须省略校区"

    if fields:
        raise _fields_error(fields)

    # 3) 学生证照片四件套（类型/大小不符 → 9001 fields.file）
    image = uploads.validate_and_save(file_storage, "student_card")
    image.owner_id = user.id

    # 4) 同一事务：图片 + 申请 + 用户状态 pending，部分失败全回滚
    application = AuthApplication(
        user_id=user.id,
        school_id=school.id,
        campus_id=campus_id,
        student_no=user.student_no,
        real_name=real_name,
        status="pending",
    )
    application.student_card = image
    user.auth_status = "pending"
    db.session.add(image)
    db.session.add(application)
    db.session.commit()
    return application


def my_applications(user_id: int) -> list[AuthApplication]:
    """我的全部认证申请，created_at 倒序；不分页（个人历史量小，契约注明）。"""
    return list(
        db.session.scalars(
            db.select(AuthApplication)
            .where(AuthApplication.user_id == user_id)
            .order_by(AuthApplication.created_at.desc(), AuthApplication.id.desc())
        )
    )


# ============================================================
# b5 管理审核（队列 + approve / reject）
# ============================================================


def _fields_error(fields: dict[str, str]) -> ApiError:
    return ApiError(ErrorCode.VALIDATION_ERROR, data={"fields": fields})


def _application_admin_item(application: AuthApplication) -> dict:
    """契约 CertificationAdminItem 组装（approved/rejected 同样保留申请快照，
    不回落用户当前态；school 必填取申请快照，campus 可空）。"""
    reviewer = (
        db.session.get(User, application.reviewer_id)
        if application.reviewer_id is not None
        else None
    )
    applicant = db.session.get(User, application.user_id)
    return {
        "id": application.id,
        "applicant": applicant.to_summary_dict() if applicant is not None else None,
        "school": application.school.ref_dict(),
        "campus": (
            application.campus.ref_dict() if application.campus is not None else None
        ),
        "student_no": application.student_no,
        "real_name": application.real_name,
        "student_card_image": application.student_card.ref_dict(),
        "status": application.status,
        "reject_reason": application.reject_reason,
        "reviewer": reviewer.to_summary_dict() if reviewer is not None else None,
        "reviewed_at": iso8(application.reviewed_at),
        "created_at": iso8(application.created_at),
    }


def admin_list_applications(status: str | None, page: int, page_size: int) -> dict:
    """审核队列：status 缺省 pending；``(created_at ASC, id ASC)`` 先到先审。"""
    normalized = status if status in (None, "") else status
    if normalized not in (None, "") and normalized not in _REVIEW_STATUS_FILTERS:
        raise _fields_error({"status": "status 取值非法"})
    query = AuthApplication.query
    if normalized:
        query = query.filter(AuthApplication.status == normalized)
    query = query.order_by(AuthApplication.created_at.asc(), AuthApplication.id.asc())
    total = query.count()
    rows = query.offset((page - 1) * page_size).limit(page_size).all()
    return {
        "items": [_application_admin_item(application) for application in rows],
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": (total + page_size - 1) // page_size,
    }


def _validate_review_payload(payload: dict) -> tuple[str, str | None]:
    """审核请求体复验：action 枚举 + reason 条件必填（reject 1–200 字）。"""
    if not isinstance(payload, dict):
        raise _fields_error({"body": "请求体必须为 JSON 对象"})
    action = payload.get("action")
    reason = payload.get("reason")
    fields: dict[str, str] = {}
    if action not in ("approve", "reject"):
        fields["action"] = "action 取值非法"
    if action == "reject":
        if not isinstance(reason, str) or not 1 <= len(reason) <= 200:
            fields["reason"] = "请填写原因（1–200 字符）"
    elif reason is not None and (not isinstance(reason, str) or len(reason) > 200):
        fields["reason"] = "原因不得超过 200 字符"
    if fields:
        raise _fields_error(fields)
    return action, reason


def _audit_conversations_on_approve(
    user: User,
    new_school_id: int,
    prev_history_state: str,
    prev_school_id: int | None,
) -> None:
    """approve 同事务的既有会话迁校审计三分支（裁定 1 + R9/be-6）。

    旧态由调用方在**覆写用户列之前**捕获传入（approve 先落
    ``known``/新校会使「同校/异校/无证据」判定失真）：

    - ``never_approved``：无历史会话（会话创建要求双方 approved 且同校），
      不产出 pending、不做失效（审计对象前置）；
    - ``prev_school_id`` 与本次学校**同校**：保持（自动恢复语义，不清既有
      墓碑、不动既有 pending）；
    - **异校**：全部既有会话（未失效者）同事务置 ``invalidated_at``
      （单向永久墓碑，迁回原校不复活）；
    - 有 approved 历史但 ``prev_school_id`` 缺失（unknown 证据不完整）：
      不能证明无迁校 → 全部既有会话标 ``pending``（只读）。
    """
    if prev_history_state == "never_approved":
        return
    conversations = (
        Conversation.query.filter(
            or_(
                Conversation.user_a_id == user.id,
                Conversation.user_b_id == user.id,
            ),
            Conversation.invalidated_at.is_(None),
        ).all()
    )
    if prev_school_id is None:
        for conversation in conversations:
            conversation.history_audit_state = "pending"
    elif prev_school_id != new_school_id:
        for conversation in conversations:
            conversation.invalidated_at = cst_now()
    # prev_school_id == new_school_id：同校保持（不改任何会话）


def review_application(admin: User, application_id: int, payload: dict) -> dict:
    """审核通过或驳回（FR-ADM-01）；校验链 9001 → 404/9002 → 409/9003。

    锁序（R7）：无锁取申请 user_id 标量提示 → 用户主键 FOR UPDATE →
    申请主键 FOR UPDATE → 锁后复核归属与 pending（双管理员串行——败者
    读到非 pending 转 9003）。approve / reject 各自单事务
    （申请 + 用户态 + 会话审计 + 日志同 commit）。
    """
    action, reason = _validate_review_payload(payload)
    # 无锁提示只取标量 user_id（不加载实体：identity map 不缓存申请行，
    # 锁后复核读到的一定是 FOR UPDATE 当前读的行，败者必见最新提交态）
    user_id = db.session.execute(
        db.select(AuthApplication.user_id).where(AuthApplication.id == application_id)
    ).scalar_one_or_none()
    if user_id is None:
        raise ApiError(ErrorCode.NOT_FOUND)

    # 锁序：用户主键 → 申请主键（SQLite 下 FOR UPDATE 为 no-op，语义由
    # 锁后复核承担；真实 MySQL 串行验证移交 int5）
    user = db.session.execute(
        db.select(User).where(User.id == user_id).with_for_update()
    ).scalar_one()
    application = db.session.execute(
        db.select(AuthApplication)
        .where(AuthApplication.id == application_id)
        .with_for_update()
    ).scalar_one()
    if application is None or application.user_id != user_id:
        raise ApiError(ErrorCode.NOT_FOUND)
    if application.status != "pending":
        raise ApiError(ErrorCode.CONFLICT)  # 重复审核（败者读到非 pending）

    school = db.session.get(School, application.school_id)
    campus = (
        db.session.get(Campus, application.campus_id)
        if application.campus_id is not None
        else None
    )
    now = cst_now()
    # 旧认证历史态须在覆写用户列**之前**捕获（approve 判同校/异校/无证据）
    prev_history_state = user.school_history_state
    prev_school_id = user.last_approved_school_id

    # 第 10 步接线（R7 规则 3）：锁后复核通过 → 关门 bump（WS 出站门控；
    # 在线审核致会话状态迁移窗口内零新授权下行）→ 业务事务 → commit/
    # rollback → 开门 bump（世代绝不回退）。失败者/校验链失败不经此处。
    from src.common import socketio as ws_common

    ws_common.close_gate([user_id])
    try:
        return _review_application_locked(
            admin, application, user, school, campus, action, reason, now,
            prev_history_state, prev_school_id,
        )
    finally:
        ws_common.open_gate([user_id])


def _review_application_locked(
    admin: User, application: AuthApplication, user: User, school, campus,
    action: str, reason: str | None, now, prev_history_state: str,
    prev_school_id: int | None,
) -> dict:
    """锁+关门窗口内的审核事务本体（approve/reject 各自单事务同 commit）。"""
    if action == "approve":
        application.status = "approved"
        application.reviewer_id = admin.id
        application.reviewed_at = now
        # 用户态落库（按申请快照；approve 一律按本次审核置 known——裁定 1，
        # unknown 不阻断审核、不产生任何错误分支）
        user.school_id = application.school_id
        user.campus_id = application.campus_id
        user.auth_status = "approved"
        user.school_history_state = "known"
        user.last_approved_school_id = application.school_id
        user.display_name_recalc(school, campus)
        _audit_conversations_on_approve(
            user, application.school_id, prev_history_state, prev_school_id
        )
        admin_log_service.record_admin_log(
            admin,
            "certification",
            application.id,
            f"认证申请 {application.student_no} {application.real_name}",
            "approve",
            reason,
        )
        db.session.commit()
    else:
        application.status = "rejected"
        application.reject_reason = reason
        application.reviewer_id = admin.id
        application.reviewed_at = now
        # R1：用户认证态同步置 rejected——保证「驳回 → 修改材料重提」可达
        user.auth_status = "rejected"
        admin_log_service.record_admin_log(
            admin,
            "certification",
            application.id,
            f"认证申请 {application.student_no} {application.real_name}",
            "reject",
            reason,
        )
        db.session.commit()
    return _application_admin_item(application)
