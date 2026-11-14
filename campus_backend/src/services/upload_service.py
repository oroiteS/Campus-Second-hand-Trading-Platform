"""上传域服务：图片上传（商品图 / 聊天图，五件套复用）与孤儿清理。

上传经 ``common/uploads.validate_and_save(file, purpose=...)`` 落
``uploads/<purpose>/<年月>/``（商品图与聊天图目录规则同构）；images 记录
随本层事务提交。孤儿清理在应用启动时执行一次（app.py 装配，TESTING 跳过），
日志输出结果。
"""

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import current_app

from src.common import uploads
from src.common.errors import ApiError, ErrorCode
from src.model import Image, ProductImage, db

logger = logging.getLogger(__name__)

# 孤子判定：purpose=product 且超龄且无 product_images 引用
ORPHAN_DEFAULT_HOURS = 24
_CST = timezone(timedelta(hours=8))

# 本服务受理的上传用途（与 routes/uploads.py 的 _PURPOSES 同值域；
# avatar / student_card 经各自域服务直达 validate_and_save）
SAVEABLE_PURPOSES = ("product", "image_message")

# 管理员 9003 文案后缀（契约 uploads 409 example 逐字：管理员无交易
# 能力，商品图与聊天图同口径——注意不是「无聊天能力」，勿与其他接口族混用）
_ADMIN_DENY_LABELS = {"product": "商品图片", "image_message": "聊天图片"}


def save_user_image(user, file_storage, purpose: str) -> Image:
    """五件套校验落盘 + images 入库（owner=本人；purpose=product/image_message）。

    管理员一律 9003（无交易能力，商品图与聊天图同口径，契约 409 examples）。
    """
    if user.role == "admin":
        raise ApiError(
            ErrorCode.CONFLICT,
            message=f"管理员无交易能力，不能上传{_ADMIN_DENY_LABELS[purpose]}",
        )
    image = uploads.validate_and_save(file_storage, purpose=purpose)
    image.owner_id = user.id
    db.session.add(image)
    db.session.commit()
    return image


def cleanup_orphan_product_images(older_than_hours: int = ORPHAN_DEFAULT_HOURS) -> int:
    """清理超龄无引用的**商品图**记录，返回清理数。

    三分支：
    - 无引用且超龄且 path 无其他记录共享 → 删记录 + 删文件；
    - 无引用且超龄但 path 被其他 images 记录共享（哈希改名致内容去重）→
      仅删记录不删文件；
    - 有 product_images 引用或未超龄 → 保留。

    聊天图（purpose=image_message）**不参与**本清理：无商品关联语义，
    消息即消费方（消息发送后即被 chat_messages.content 引用）；残留
    上传未发送的聊天图由 b6 种子/清账时统一复核（任务卡交付物 5）。
    """
    cutoff = datetime.now(_CST) - timedelta(hours=older_than_hours)
    referenced_ids = {row[0] for row in db.session.query(ProductImage.image_id).distinct()}
    candidates = (
        db.session.query(Image)
        .filter(
            Image.purpose == "product",
            Image.created_at < cutoff,
            ~Image.id.in_(referenced_ids),  # 空集时恒真（无任何引用）
        )
        .all()
    )
    cleaned = 0
    paths_to_unlink: list[str] = []
    for image in candidates:
        shared = (
            db.session.query(Image.id)
            .filter(Image.path == image.path, Image.id != image.id)
            .first()
            is not None
        )
        db.session.delete(image)
        if not shared:
            paths_to_unlink.append(image.path)
        cleaned += 1
    if cleaned:
        # 先 commit（记录删除生效）再删文件：若 commit 失败，文件仍在，
        # 记录与磁盘状态一致；反向顺序会造成「文件已删、记录仍在」。
        db.session.commit()
    for rel_path in paths_to_unlink:
        try:
            (Path(current_app.config["UPLOAD_DIR"]) / rel_path).unlink(missing_ok=True)
        except OSError as exc:  # 单个文件删除失败不中断其余清理
            logger.warning("孤儿文件删除失败（跳过）：%s: %s", rel_path, exc)
    logger.info(
        "孤儿商品图清理完成：删除 %d 条记录（older_than=%dh）", cleaned, older_than_hours
    )
    return cleaned


def run_startup_tasks() -> None:
    """应用启动任务入口（create_app 末尾调用，TESTING 跳过）。

    **v2.3 C：旧商品图启动自动 GC 永久停用**（不只是迁移窗口跳过）——
    任何环境变量组合（含 ``MIGRATION_WINDOW=0``、非迁移窗口）下启动路径
    都不再调用 ``cleanup_orphan_product_images``；孤儿/源图清理只在停服
    排空的受控维护窗口由离线脚本显式调用（先核全部引用与备份，未知提交
    未核实不得删）。本函数保留为空操作以维持 app factory 三处启动入口的
    结构与既有测试断言面（迁移窗口开关与 GC 停用**正交**）。
    """
    logger.info("启动任务：旧商品图自动 GC 已永久停用（v2.3 C；清理仅限停服维护窗口）")
