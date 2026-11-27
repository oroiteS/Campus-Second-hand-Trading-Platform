import os
from flask import Blueprint, request
from middlewares.auth import jwt_required, get_current_user
from services.storage_service import storage
from utils.errors import BizError
from utils.response import success

bp = Blueprint("files", __name__, url_prefix="/api/v1/files")

ALLOWED = {"jpeg", "jpg", "png", "webp"}
MAX_SIZE = 5 * 1024 * 1024


@bp.post("")
@jwt_required()
def upload():
    user = get_current_user()
    f = request.files.get("file")
    if f is None:
        raise BizError("NO_FILE", "未上传文件", 422)
    ext = (f.filename or "").rsplit(".", 1)[-1].lower() if "." in (f.filename or "") else ""
    if ext not in ALLOWED:
        raise BizError("INVALID_FORMAT", "仅支持 jpeg/png/webp 图片", 422)
    f.stream.seek(0, os.SEEK_END)
    size = f.stream.tell()
    f.stream.seek(0)
    if size > MAX_SIZE:
        raise BizError("FILE_TOO_LARGE", "文件不能超过5MB", 422)
    file_key = storage.save(user.id, f)
    return success({"file_key": file_key, "url": storage.url(file_key)}, 201)