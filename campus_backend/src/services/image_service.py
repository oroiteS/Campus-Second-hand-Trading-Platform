"""图片域服务：鉴权访问控制与实体文件读取。

v2.3 A.4：订单私有封面走独立链 ``get_order_cover_for_viewer``（本人
active/approved/student + 订单成员 + 文件存在完整性；管理员/非成员/缺单
/缺文件统一 404/9002）。
v2.3 A.5/A.6：普通图片每次依**用途 + 真实关联**独立授权（product/avatar/
student_card/image_message 五类逐类；多引用取授权并集；preview_state
三态只控制 owner 独立预览、不是绑定资格；unknown purpose 拒绝）。
"""

import hashlib
from pathlib import Path

from flask import current_app

from src.common import file_coordination
from src.common.errors import ApiError, ErrorCode
from src.model import Image, User, db


def get_with_access_check(image_id: int, current_user: "User") -> Image:
    """按 id 取图并做访问控制（v2.3 A.5：按用途 + **真实关联**独立授权）。

    - ``student_card``：仅上传者本人与管理员（现状保持，不扩大）；
    - ``avatar``：本人可读（含未认证）；其他学生须已认证、同校且头像仍被
      引用；管理员可跨校管理，未绑定的新图仅上传者预览；
    - ``product``：owner 本人 unused 独立预览（须本人 approved）；或存在
      至少一个按请求者学校及状态/角色独立可见的关联商品（多关联取授权
      并集，逐个执行完整校验）；管理员保留原商品管理能力；不得仅因旧订
      单参与放行；
    - ``image_message``：未发送新图（unused）仅上传者本人；已绑消息仅
      「当前可读会话」成员（invalidated/suspended 不可读、pending 可读
      ——四态，多会话引用取并集；不得因订单成员或 owner 无条件放行）；
    - ``preview_state``（unused/consumed/unknown）**只控制 owner 的独立
      预览资格，不是绑定资格**——consumed/unknown 必须有可读关联才可读；
    - 未知 purpose 一律拒绝（404/9002）。越权与不存在不区分（防探测）。

    读取并集**不授予**他人图片写入权（绑定仍按 owner+purpose 校验）。
    """
    image = db.session.get(Image, image_id)
    if image is None:
        raise ApiError(ErrorCode.NOT_FOUND)
    is_owner = image.owner_id == current_user.id
    is_admin = current_user.role == "admin"

    if image.purpose == "student_card":
        if not (is_owner or is_admin):
            raise ApiError(ErrorCode.NOT_FOUND)
        return image

    if image.purpose == "avatar":
        if is_owner:
            return image
        if is_admin and image.preview_state != "unused":
            return image
        reference = db.select(User.id).where(User.avatar_image_id == image.id)
        if not is_admin:
            if (
                current_user.role != "student"
                or current_user.auth_status != "approved"
                or current_user.school_id is None
            ):
                raise ApiError(ErrorCode.NOT_FOUND)
            reference = reference.where(User.school_id == current_user.school_id)
        if db.session.scalar(reference.limit(1)) is not None:
            return image
        raise ApiError(ErrorCode.NOT_FOUND)

    if image.purpose == "product":
        if is_admin:
            return image  # 原商品管理能力（不扩为订单封面权）
        if is_owner and image.preview_state == "unused":
            if current_user.auth_status != "approved":
                raise ApiError(ErrorCode.CAMPUS_VERIFICATION_REQUIRED)
            return image  # 本人发布/编辑预览（新上传未绑定）
        # 关联商品逐个按请求者学校/状态/角色独立校验，取授权并集
        from src.model import Product, ProductImage
        from src.services.product_service import _assert_visible

        link_rows = db.session.execute(
            db.select(ProductImage.product_id).where(ProductImage.image_id == image.id)
        ).scalars()
        for product_id in link_rows:
            product = db.session.get(Product, product_id)
            if product is None or product.status == "deleted":
                continue
            try:
                _assert_visible(product, current_user)
            except ApiError:
                continue  # 该关联不可见，看下一关联（并集）
            return image
        raise ApiError(ErrorCode.NOT_FOUND)

    if image.purpose == "image_message":
        if is_owner and image.preview_state == "unused":
            return image  # 未发送新图仅上传者本人预览
        # 已绑消息：仅「当前可读会话」成员（四态；content 存 image_id 字符串）
        from src.model import ChatMessage
        from src.services.conversation_service import (
            conversation_readable_for_viewer,
        )

        messages = db.session.query(ChatMessage).filter(
            ChatMessage.content_type == "image",
            ChatMessage.content == str(image.id),
        ).all()
        seen_conversations: set[int] = set()
        for message in messages:
            if message.conversation_id in seen_conversations:
                continue
            seen_conversations.add(message.conversation_id)
            if conversation_readable_for_viewer(message.conversation, current_user):
                return image
        raise ApiError(ErrorCode.NOT_FOUND)

    raise ApiError(ErrorCode.NOT_FOUND)  # 未知 purpose 一律拒绝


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
