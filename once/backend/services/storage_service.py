import os
import uuid
from werkzeug.utils import secure_filename
from extensions import db
from models import FileRecord
from utils.errors import BizError


class StorageService:
    def save(self, uploader_id, file_storage) -> str:
        raise NotImplementedError

    def read(self, file_key: str):
        raise NotImplementedError

    def delete(self, file_key: str):
        raise NotImplementedError

    def url(self, file_key: str) -> str:
        raise NotImplementedError


class LocalStorageService(StorageService):
    def __init__(self, base_dir):
        self.base_dir = base_dir
        os.makedirs(base_dir, exist_ok=True)

    def save(self, uploader_id, file_storage):
        ext = secure_filename(file_storage.filename or "").rsplit(".", 1)[-1].lower() if "." in (file_storage.filename or "") else "bin"
        file_key = f"{uuid.uuid4().hex}.{ext}"
        path = os.path.join(self.base_dir, file_key)
        file_storage.save(path)
        record = FileRecord(file_key=file_key, uploader_id=uploader_id, mime=file_storage.mimetype, size=os.path.getsize(path))
        db.session.add(record)
        db.session.commit()
        return file_key

    def read(self, file_key: str):
        path = os.path.join(self.base_dir, file_key)
        if not os.path.exists(path):
            raise BizError("FILE_NOT_FOUND", "文件不存在", 404)
        return open(path, "rb").read()

    def delete(self, file_key: str):
        try:
            os.remove(os.path.join(self.base_dir, file_key))
        except FileNotFoundError:
            pass

    def url(self, file_key: str) -> str:
        return f"/uploads/{file_key}"


storage = LocalStorageService(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "uploads"))