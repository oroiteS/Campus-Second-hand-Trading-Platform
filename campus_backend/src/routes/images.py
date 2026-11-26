"""图片域路由（tag: images）：实体鉴权访问 + v2.3 订单私有封面。

契约明确：成功响应不走统一响应体 envelope，直接输出文件流；
错误仍按 ErrorEnvelope JSON 结构输出（ApiError 走全局处理器）。

v2.3 A.4 封面语义：GET/HEAD 同授权同状态（HEAD 无体，Flask/werkzeug
自动处理）；Bearer 优先、无头才 Cookie（有无效头不回退）；鉴权后忽略
Range 返回完整 200 不返 206；忽略条件头、无 ETag/Last-Modified、不返
304；成功/错误一律 ``private, no-store`` + ``nosniff``（蓝图 after_
request 覆盖错误处理器输出）。
"""

from flask import Blueprint, g, request, send_file

from src.common.auth import login_required_img
from src.services import image_service

bp = Blueprint("images", __name__)

_COVER_PREFIX = "/api/images/order-covers/"


@bp.get("/<int:image_id>")
@login_required_img
def get_image(image_id: int):
    """GET /api/images/{id} —— 图片实体二进制（Bearer 头优先，缺失回退
    img_token Cookie；二者同一 JWT 校验与黑名单，契约 0.3.0 双通道）。"""
    image = image_service.get_with_access_check(image_id, g.current_user)
    response = send_file(image_service.open_file(image), mimetype=image.mime)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@bp.get("/order-covers/<int:order_id>")
@login_required_img
def get_order_cover(order_id: int):
    """GET/HEAD /api/images/order-covers/{order_id} —— 订单私有历史封面。

    鉴权链在 service（本人 student/approved → 订单成员 → 文件存在完整
    性）；``send_file(conditional=False)`` 忽略 Range/条件头返回完整 200，
    ``Last-Modified`` 显式移除（禁 validator/304 面）。"""
    path, mime = image_service.get_order_cover_for_viewer(g.current_user, order_id)
    response = send_file(path, mimetype=mime, conditional=False)
    # 禁 validator 面：send_file 依 mtime/size 自动补 ETag/Last-Modified，
    # 契约要求无 ETag/Last-Modified/304（条件头鉴权后忽略）
    response.headers.pop("ETag", None)
    response.headers.pop("Last-Modified", None)
    response.headers.pop("Accept-Ranges", None)
    return response


@bp.after_request
def _cover_response_headers(response):
    """订单封面成功/错误（含 401/403/404 envelope）统一隐私响应头。"""
    if request.path.startswith(_COVER_PREFIX):
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
    return response
