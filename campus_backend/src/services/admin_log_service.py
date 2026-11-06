"""管理操作日志服务（FR-ADM-09）：统一写入 helper 与后台查询。

写入纪律（§链.2）：``record_admin_log`` **在调用方事务内 INSERT**
（不 commit）——与业务变更同一 commit，杜绝「动作成功日志缺失」窗口；
靶点由调用方显式传参（审核/封禁/解封/撤销认证/商品处置/学校/分类，
``import`` 批次对象归 b5be2 卡）。``target_label`` 为写入时快照，不随
对象后续改名漂移。查询为 ``created_at DESC, id DESC`` 分页
（契约 AdminLogItem：operator 为当前 UserSummary 引用而非快照）。
"""

from src.model import AdminLog, User, db


def record_admin_log(
    operator: User,
    target_type: str,
    target_id: int,
    target_label: str,
    action: str,
    reason: str | None = None,
) -> AdminLog:
    """在调用方事务内追加一条管理操作日志（**不 commit**，不 flush 亦可）。

    枚举值域（契约 §3.8 逐值一致，实现不得额外加白名单拒写）：
    ``target_type ∈ certification|user|product|school|category|import``、
    ``action`` 含 ``dismiss``（误报放行）与 ``import_schools``（b5be2）。
    """
    log = AdminLog(
        operator_id=operator.id,
        target_type=target_type,
        target_id=target_id,
        target_label=target_label,
        action=action,
        reason=reason,
    )
    db.session.add(log)
    return log


def list_logs(
    target_type: str | None, operator_id: int | None, page: int, page_size: int
) -> dict:
    """日志分页（PaginatedData 组装；``created_at DESC, id DESC``）。

    ``target_type`` / ``operator_id`` 缺省不过滤；值域校验由路由层完成
    （service 只收已解析参数）。
    """
    query = AdminLog.query
    if target_type:
        query = query.filter(AdminLog.target_type == target_type)
    if operator_id:
        query = query.filter(AdminLog.operator_id == operator_id)
    query = query.order_by(AdminLog.created_at.desc(), AdminLog.id.desc())
    total = query.count()
    rows = query.offset((page - 1) * page_size).limit(page_size).all()
    return {
        "items": [log.to_dict() for log in rows],
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": (total + page_size - 1) // page_size,
    }
