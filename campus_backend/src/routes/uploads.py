"""上传域路由（tag: uploads）：通用图片上传（purpose=product / image_message）。

两种用途同一接口、同一套五件套校验（契约 0.5.0：product 商品图批次 2 起 /
image_message 聊天图批次 4 起；聊天图 id 即 WS message:send 的 image_id）。
"""

from flask import Blueprint, g, request

from src.common import responses
from src.common.auth import verified_required
from src.common.errors import ApiError, ErrorCode
from src.services import upload_service

bp = Blueprint("uploads", __name__)

# 本接口接受的 purpose 值域（与 upload_service.SAVEABLE_PURPOSES 同源；
# b4 起扩 image_message）
_PURPOSES = ("product", "image_message")


@bp.post("/uploads")
@verified_required
def upload_image():
    """POST /api/uploads —— multipart：file + purpose（管理员 9003）。"""
    purpose = request.form.get("purpose")
    if purpose not in _PURPOSES:
        raise ApiError(
            ErrorCode.VALIDATION_ERROR,
            data={"fields": {"purpose": "上传用途必须为 product 或 image_message"}},
        )
    image = upload_service.save_user_image(g.current_user, request.files.get("file"), purpose)
    return responses.success(image.ref_dict())
