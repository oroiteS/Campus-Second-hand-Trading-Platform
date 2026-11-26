"""上传校验与落盘（NFR-07）。

五件套：扩展名（jpg/png/webp）+ MIME（与扩展名配对）+ 大小（≤
MAX_UPLOAD_MB）+ 内容魔数嗅探（客户端 MIME 可伪造，以文件头字节为
准）+ 文件名重写为内容 sha256。实体文件落
``UPLOAD_DIR/<purpose>/<年月>/``；images 表记录由调用方 service 随业务
同一事务提交（本模块只写文件、不碰 db.session）。

v2.3 C（文件协调）：落盘接统一路径锁注册表——哈希同名并发上传互斥，
最终哈希路径以 ``O_CREAT | O_EXCL`` 独占创建，已存在则读回核验同哈希
后复用，**绝不截断覆盖**；路径经规范路径检查（拒绝 ``..``/软硬链接
别名）。锁由调用方（先锁 owner User 后取文件锁）持有至事务结束，本
模块内的注册表锁覆盖「校验→落盘」窗口，防同 path 双写交错。
"""

import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING

from flask import current_app

from src.common import file_coordination
from src.common.errors import ApiError, ErrorCode
from src.model import Image

if TYPE_CHECKING:
    from werkzeug.datastructures import FileStorage

# 扩展名与 MIME 两两配对（契约：仅 jpg / png / webp）
_EXT_MIME = {
    "jpg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
}
# 值域随批次扩展（b2 商品图 product；b4 聊天图 image_message，复用同一
# 五件套校验），与模型 purpose 注释一致。孤儿清理只处理 product；
# image_message 的引用和读取随会话，不按商品关联判定可清理性。
_PURPOSES = ("avatar", "student_card", "product", "image_message")


# ---- 内容魔数嗅探（联调 P2 修复）----
# 客户端声明的 MIME 与扩展名均可伪造，落盘前按文件头字节校验真实类型；
# 手写字节比较即可，不引入 python-magic 等新依赖。
def _match_png(head: bytes) -> bool:
    """PNG 签名：8 字节固定序列。"""
    return head.startswith(b"\x89PNG\r\n\x1a\n")


def _match_jpeg(head: bytes) -> bool:
    """JPEG SOI：前 3 字节 FF D8 FF。"""
    return head.startswith(b"\xff\xd8\xff")


def _match_webp(head: bytes) -> bool:
    """RIFF 容器：0-3 字节 RIFF，4-7 为小端长度（任意），8-11 为 WEBP。"""
    return head[:4] == b"RIFF" and head[8:12] == b"WEBP"


_MAGIC_BY_EXT = {
    "jpg": _match_jpeg,
    "png": _match_png,
    "webp": _match_webp,
}

_EXT_BY_MIME = {mime: ext for ext, mime in _EXT_MIME.items()}


def magic_matches(mime: str, head: bytes) -> bool:
    """按存储 MIME 校验文件头魔数（订单封面复制等读回再校验面复用）。

    仅接受经五件套校验的 jpg/png/webp 三种 MIME；其余一律 False。
    """
    ext = _EXT_BY_MIME.get((mime or "").lower())
    return ext is not None and bool(_MAGIC_BY_EXT[ext](head[:12]))


def ext_for_mime(mime: str) -> str | None:
    """存储 MIME → 规范扩展名（订单封面哈希文件名用）。"""
    return _EXT_BY_MIME.get((mime or "").lower())

# 契约格式约定：统一东八区
_CST = timezone(timedelta(hours=8))


def _file_error(reason: str) -> ApiError:
    """契约 9001：字段级错误挂在 data.fields.file。"""
    return ApiError(ErrorCode.VALIDATION_ERROR, data={"fields": {"file": reason}})


def save_exclusive(rel_path: str, data: bytes) -> Path | None:
    """规范路径独占落盘（注册表锁内；同哈希复用前核验字节一致）。

    绝不截断覆盖：目标已存在 → 读回比对 sha256，一致复用、不一致拒绝
    （磁盘内容被外部改写属异常）。返回本次独占创建的规范路径，复用时返回 None。
    """
    upload_dir = current_app.config["UPLOAD_DIR"]
    abs_path = file_coordination.canonical_upload_path(upload_dir, rel_path)
    lock = file_coordination.lock_for(abs_path)
    with lock:
        abs_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            file_coordination.exclusive_write(abs_path, data)
            return abs_path
        except FileExistsError:
            pass  # 同哈希并发已写：读回核验后复用
        existing = abs_path.read_bytes()
        if hashlib.sha256(existing).hexdigest() != hashlib.sha256(data).hexdigest():
            raise _file_error("文件内容校验失败，请重试")
    return None


def validate_and_save(file_storage: "FileStorage | None", purpose: str) -> Image:
    """校验并保存上传文件，返回**未入库**的 Image（owner 由 service 补齐提交）。"""
    if purpose not in _PURPOSES:
        raise ValueError(f"未知的上传用途: {purpose}")
    if file_storage is None or not file_storage.filename:
        raise _file_error("缺少上传文件")

    filename = file_storage.filename
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    expected_mime = _EXT_MIME.get(ext)
    if expected_mime is None:
        raise _file_error("仅支持 jpg / png / webp 图片")
    mime = (file_storage.mimetype or "").lower()
    if mime != expected_mime:
        raise _file_error("文件实际类型与扩展名不符或不受支持")

    max_mb = int(current_app.config["MAX_UPLOAD_MB"])
    max_bytes = max_mb * 1024 * 1024
    # 一次性读入（读后即持有全部字节）：魔数比较与 sha256 均基于同一
    # data，无需二次读流，也就不存在 seek(0) 复位问题。
    data = file_storage.read(max_bytes + 1)
    if len(data) == 0:
        raise _file_error("文件为空")
    if len(data) > max_bytes:
        raise _file_error(f"文件不得超过 {max_mb} MB")
    if not _MAGIC_BY_EXT[ext](data[:12]):
        raise _file_error("文件内容与声明类型不符，请上传真实的 jpg / png / webp 图片")

    digest = hashlib.sha256(data).hexdigest()
    month_dir = datetime.now(_CST).strftime("%Y-%m")
    rel_path = f"{purpose}/{month_dir}/{digest}.{ext}"
    save_exclusive(rel_path, data)

    # v2.3 A.5/A.6 三态：**新上传一律 unused**（owner 未绑定独立预览的
    # 半边）；模型列默认 unknown 仅服务存量旧图（迁移 server_default 同），
    # 不得作为新上传值——在此定义点显式写，三个调用方（商品图/聊天图上
    # 传、avatar、student_card）统一生效；绑定资格不检查本字段（绑定事
    # 务 unused/unknown → consumed）。
    return Image(
        path=rel_path,
        mime=expected_mime,
        size_bytes=len(data),
        sha256=digest,
        purpose=purpose,
        preview_state="unused",
    )
