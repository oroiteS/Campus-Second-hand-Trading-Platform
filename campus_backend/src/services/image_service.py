"""图片域服务：鉴权访问控制与实体文件读取。

v2.3 A.4：订单私有封面走独立链 ``get_order_cover_for_viewer``（本人
active/approved/student + 订单成员 + 文件存在完整性；管理员/非成员/缺单
/缺文件统一 404/9002）。普通图片按用途+真实关联的五类授权改造面见
第 7 步（image-policy 提交）。
"""

import hashlib
from pathlib import Path
from typing import TYPE_CHECKING

from flask import current_app

from src.common import file_coordination
from src.common.errors import ApiError, ErrorCode
from src.model import Image, db

if TYPE_CHECKING:
    from src.model import User


def get_with_access_check(image_id: int, current_user: "User") -> Image:
    """按 id 取图并做访问控制（NFR-08）。

    ``student_card`` 仅上传者本人与管理员可读；越权与不存在一律
    404/9002，不区分两种情况（防探测）。其余用途（``avatar`` /
    ``product`` 同口径）登录即可读。
    """
    image = db.session.get(Image, image_id)
    if image is None:
        raise ApiError(ErrorCode.NOT_FOUND)
    if image.purpose == "student_card":
        is_owner = image.owner_id == current_user.id
        is_admin = current_user.role == "admin"
        if not (is_owner or is_admin):
            raise ApiError(ErrorCode.NOT_FOUND)
    return image


def open_file(image: Image) -> Path:
    """解析图片实体文件绝对路径；文件缺失同样 404/9002（不泄露细节）。"""
    path = Path(current_app.config["UPLOAD_DIR"]) / image.path
    if not path.is_file():
        raise ApiError(ErrorCode.NOT_FOUND)
    return path


def get_order_cover_for_viewer(user: "User", order_id: int) -> tuple[Path, str]:
    """订单私有历史封面（v2.3 A.4）：逐请求权威复验本人及成员。

    校验链（契约顺序；JWT/黑名单与本人 status→tv 由装饰器/汇合点先行）：
    ① 本人非 student（含管理员）→ ``404/9002``；② 本人 student 未
    approved → ``403/1004``；③ 缺单/非订单成员 → ``404/9002``（统一资源
    不存在，不依赖对端当前状态）；④ 封面引用缺失（升级前旧单）→ 404；
    ⑤ 规范路径解析（拒绝 ``..``/链接别名，别名面 404 不 500）→ 文件存在
    + sha256 完整性 → 不符 ``404/9002``（受控告警不泄露路径/哈希）。

    返回 ``(文件绝对路径, 存储 MIME)``；成功/错误响应头由路由统一
    ``private, no-store`` + ``nosniff``。
    """
    from src.model import Order, OrderCover

    if user.role != "student":
        raise ApiError(ErrorCode.NOT_FOUND)  # 管理员无封面参与权（统一 404）
    if user.auth_status != "approved":
        raise ApiError(ErrorCode.CAMPUS_VERIFICATION_REQUIRED)  # 本人未认证
    order = db.session.get(Order, order_id)
    if order is None or user.id not in (order.buyer_id, order.seller_id):
        raise ApiError(ErrorCode.NOT_FOUND)  # 缺单/非成员统一 404（防探测）
    cover = db.session.get(OrderCover, order_id)
    if cover is None:
        raise ApiError(ErrorCode.NOT_FOUND)  # 旧单/引用缺失（不用当前图补造）
    try:
        path = file_coordination.canonical_upload_path(
            current_app.config["UPLOAD_DIR"], cover.storage_key
        )
    except ValueError:
        raise ApiError(ErrorCode.NOT_FOUND) from None  # 别名/越界防御面
    if not path.is_file():
        current_app.logger.warning(
            "订单封面文件缺失 order_id=%s（快照保持，不回填）", order_id
        )
        raise ApiError(ErrorCode.NOT_FOUND)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != cover.sha256:
        current_app.logger.warning(
            "订单封面完整性校验失败 order_id=%s（按缺失处理）", order_id
        )
        raise ApiError(ErrorCode.NOT_FOUND)
    return path, cover.mime
