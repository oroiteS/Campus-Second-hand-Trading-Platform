"""管理域路由（tag: admin）：认证审核 2 + 用户管理 3 + 商品处置 3 +
学校维护 3 + 学校导入 1 + 分类维护 3 + 操作日志 1 + 统计 2 =
**18 operation / 16 route rule**。

分层红线：文件内只做 解析校验(fields) → 调 service → jsonify 统一响应，
**零 ``db.session``**（查询与事务全部在 service）。全部路由挂
``admin_required``（1005；未登录先 401/10xx）——漏一个即阻断级。管理端
查询不走 ``scoped_query``（管理员跨校是需求本职），``g.scope_all`` 现状
保留不动。清单核验：``flask routes`` / url_map 与冻结契约 0.6.0 逐条对齐
（``/admin/schools``、``/admin/categories`` 各 2 op 合 1 path）。
"""

from flask import Blueprint, g, request

from src.common import responses
from src.common.auth import admin_required
from src.common.errors import ApiError, ErrorCode
from src.common.pagination import parse_pagination
from src.services import (
    admin_log_service,
    category_service,
    certification_service,
    product_service,
    school_service,
    user_service,
)

bp = Blueprint("admin", __name__)

# ---- 契约值域（3.0 字段校验对照表 / §3.8）----
_CERT_STATUS_FILTERS = ("pending", "approved", "rejected")
_AUTH_STATUS_FILTERS = ("unverified", "pending", "approved", "rejected")
_ACCOUNT_STATUS_FILTERS = ("active", "banned")
_PRODUCT_STATUS_FILTERS = ("on_sale", "trading", "sold", "off_sale")
_LOG_TARGET_TYPES = ("certification", "user", "product", "school", "category", "import")
_KEYWORD_MAX = 100


def _json_payload() -> dict:
    """解析 JSON 请求体；缺失或非对象统一 9001。"""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise ApiError(
            ErrorCode.VALIDATION_ERROR,
            data={"fields": {"body": "请求体必须为 JSON 对象"}},
        )
    return payload


def _positive_int_arg(name: str) -> int | None:
    """query 正整数解析；非法 → 9001 fields。缺省返回 None（不过滤）。"""
    raw = request.args.get(name)
    if raw in (None, ""):
        return None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ApiError(
            ErrorCode.VALIDATION_ERROR, data={"fields": {name: f"{name} 必须为正整数"}}
        ) from None
    if value < 1:
        raise ApiError(
            ErrorCode.VALIDATION_ERROR, data={"fields": {name: f"{name} 必须为正整数"}}
        )
    return value


def _enum_arg(name: str, allowed: tuple[str, ...]) -> str | None:
    raw = request.args.get(name)
    if raw in (None, ""):
        return None
    if raw not in allowed:
        raise ApiError(
            ErrorCode.VALIDATION_ERROR, data={"fields": {name: f"{name} 取值非法"}}
        )
    return raw


def _keyword_arg() -> str | None:
    raw = request.args.get("keyword")
    if raw in (None, ""):
        return None
    if len(raw) > _KEYWORD_MAX:
        raise ApiError(
            ErrorCode.VALIDATION_ERROR,
            data={"fields": {"keyword": f"关键词长度不得超过 {_KEYWORD_MAX} 字符"}},
        )
    return raw


# ---- 认证审核（2 op / 2 rule）----


@bp.get("/certifications")
@admin_required
def list_certifications():
    """GET /api/admin/certifications —— 审核队列（缺省 pending；先到先审）。"""
    pagination = parse_pagination()
    status = _enum_arg("status", _CERT_STATUS_FILTERS)
    return responses.success(
        certification_service.admin_list_applications(
            status, pagination.page, pagination.page_size
        )
    )


@bp.post("/certifications/<int:application_id>/review")
@admin_required
def review_certification(application_id: int):
    """POST /api/admin/certifications/{id}/review —— 通过或驳回（FR-ADM-01）。"""
    return responses.success(
        certification_service.review_application(
            g.current_user, application_id, _json_payload()
        )
    )


# ---- 用户管理（3 op / 3 rule）----


@bp.get("/users")
@admin_required
def list_users():
    """GET /api/admin/users —— 跨校用户列表（零 email/phone；订单去重计数）。"""
    pagination = parse_pagination()
    return responses.success(
        user_service.admin_list_users(
            _positive_int_arg("school_id"),
            _enum_arg("auth_status", _AUTH_STATUS_FILTERS),
            _enum_arg("status", _ACCOUNT_STATUS_FILTERS),
            _keyword_arg(),
            pagination.page,
            pagination.page_size,
        )
    )


@bp.patch("/users/<int:user_id>/status")
@admin_required
def set_user_status(user_id: int):
    """PATCH /api/admin/users/{id}/status —— 封禁/解封（双保险 + 版本层）。"""
    return responses.success(
        user_service.admin_set_status(g.current_user, user_id, _json_payload())
    )


@bp.post("/users/<int:user_id>/certification/revoke")
@admin_required
def revoke_user_certification(user_id: int):
    """POST /api/admin/users/{id}/certification/revoke —— 撤销认证（仅 student）。"""
    return responses.success(user_service.admin_revoke_certification(g.current_user, user_id))


# ---- 商品处置（3 op / 3 rule）----


@bp.get("/products")
@admin_required
def list_products():
    """GET /api/admin/products —— 全校商品列表（默认排除软删；待复核复用）。"""
    pagination = parse_pagination()
    return responses.success(
        product_service.admin_list_products(
            _positive_int_arg("school_id"),
            _enum_arg("status", _PRODUCT_STATUS_FILTERS),
            _enum_arg("moderation_status", ("normal", "pending_review", "handled")),
            _keyword_arg(),
            pagination.page,
            pagination.page_size,
        )
    )


@bp.post("/products/<int:product_id>/takedown")
@admin_required
def takedown_product(product_id: int):
    """POST /api/admin/products/{id}/takedown —— 强下架/恢复/误报放行。"""
    return responses.success(
        product_service.admin_takedown(g.current_user, product_id, _json_payload())
    )


@bp.delete("/products/<int:product_id>")
@admin_required
def delete_product(product_id: int):
    """DELETE /api/admin/products/{id} —— 管理员删除（reason 必填留痕）。"""
    return responses.success(
        product_service.admin_delete(g.current_user, product_id, _json_payload())
    )


# ---- 学校维护（3 op / 2 rule：GET+POST 合 1 path）----


@bp.get("/schools")
@admin_required
def list_schools():
    """GET /api/admin/schools —— 学校全量（含停用，不分页）。"""
    return responses.success(school_service.admin_list_schools())


@bp.post("/schools")
@admin_required
def create_school():
    """POST /api/admin/schools —— 新增学校（FR-ADM-06）。"""
    return responses.success(
        school_service.admin_create_school(g.current_user, _json_payload())
    )


@bp.put("/schools/<int:school_id>")
@admin_required
def update_school(school_id: int):
    """PUT /api/admin/schools/{id} —— 编辑学校（含关多校区三表迁移）。"""
    return responses.success(
        school_service.admin_update_school(g.current_user, school_id, _json_payload())
    )


# ---- 分类维护（3 op / 2 rule：GET+POST 合 1 path）----


@bp.get("/categories")
@admin_required
def list_categories():
    """GET /api/admin/categories —— 分类全量（含停用 + 计数）。"""
    return responses.success(category_service.admin_list_categories())


@bp.post("/categories")
@admin_required
def create_category():
    """POST /api/admin/categories —— 新增分类（FR-ADM-08）。"""
    return responses.success(
        category_service.admin_create_category(g.current_user, _json_payload())
    )


@bp.put("/categories/<int:category_id>")
@admin_required
def update_category(category_id: int):
    """PUT /api/admin/categories/{id} —— 编辑/排序/停用。"""
    return responses.success(
        category_service.admin_update_category(g.current_user, category_id, _json_payload())
    )


# ---- 操作日志（1 op / 1 rule）----


@bp.get("/logs")
@admin_required
def list_logs():
    """GET /api/admin/logs —— 操作日志分页（created_at DESC）。"""
    pagination = parse_pagination()
    target_type = _enum_arg("target_type", _LOG_TARGET_TYPES)
    operator_id = _positive_int_arg("operator_id")
    return responses.success(
        admin_log_service.list_logs(
            target_type, operator_id, pagination.page, pagination.page_size
        )
    )


# ---- 统计（2 op / 2 rule）+ 学校导入（1 op / 1 rule）—— b5be2 接力接线。
# 服务模块在视图内函数级导入：文件尾追加交付，既有 import 块零改动。----


def _trend_days_arg() -> int:
    """days query 解析：缺省 7；非整数 → 9001 fields（区间 1–30 归 service）。"""
    raw = request.args.get("days")
    if raw in (None, ""):
        return 7
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise ApiError(
            ErrorCode.VALIDATION_ERROR,
            data={"fields": {"days": "days 必须为 1–30 的整数"}},
        ) from None


@bp.get("/stats/overview")
@admin_required
def stats_overview():
    """GET /api/admin/stats/overview —— 全局核心指标（FR-ADM-05）。"""
    from src.services import stats_service

    return responses.success(stats_service.overview())


@bp.get("/stats/trend")
@admin_required
def stats_trend():
    """GET /api/admin/stats/trend —— 近 N 日趋势（缺省 7；非法 9001）。"""
    from src.services import stats_service

    return responses.success(stats_service.trend(_trend_days_arg()))


@bp.post("/schools/import")
@admin_required
def import_schools():
    """POST /api/admin/schools/import —— 学校批量导入（multipart file）。

    请求级 9001（缺 file/后缀/超 2MiB）与文件级 6001 由服务抛 ApiError
    走统一映射；路由不写业务、不重复记日志（import 日志在服务调用方
    事务内落库）。
    """
    from src.services import school_import_service

    return responses.success(
        school_import_service.import_schools(g.current_user, request.files.get("file"))
    )
