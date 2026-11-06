"""v2.3 C 文件协调单测：规范路径/别名拒绝、注册表锁语义、独占写原语、单实例锁。

桩边界：进程内 threading 锁与独占写可全测；**跨进程 flock 互斥/多线程
真实交错/断电持久不属本文件能证明的面**（标注移交 int5——单实例守卫的
真实子进程互斥与同进程多线程同 path 上传×下单交错按 v2.3 测试矩阵在
真实环境复核）。
"""

import os
import threading

import pytest

from src.common import file_coordination, uploads
from src.common.errors import ApiError


class TestCanonicalUploadPath:
    def test_rel_path_resolves_under_upload_dir(self, tmp_path):
        path = file_coordination.canonical_upload_path(tmp_path, "product/2026-11/a.png")
        assert path == (tmp_path / "product/2026-11/a.png").resolve()

    def test_rejects_dotdot_component(self, tmp_path):
        with pytest.raises(ValueError, match=r"\.\."):
            file_coordination.canonical_upload_path(tmp_path, "../escape.png")

    def test_rejects_absolute_path(self, tmp_path):
        with pytest.raises(ValueError, match="相对路径"):
            file_coordination.canonical_upload_path(tmp_path, "/etc/passwd")

    def test_rejects_symlink_component(self, tmp_path):
        real = tmp_path / "real"
        real.mkdir()
        link = tmp_path / "link"
        os.symlink(real, link)
        with pytest.raises(ValueError, match="符号链接"):
            file_coordination.canonical_upload_path(tmp_path, "link/a.png")

    def test_rejects_symlink_tail(self, tmp_path):
        target = tmp_path / "outside.png"
        target.write_bytes(b"x")
        link = tmp_path / "evil.png"
        os.symlink(target, link)
        with pytest.raises(ValueError, match="符号链接"):
            file_coordination.canonical_upload_path(tmp_path, "evil.png")


class TestPathLockRegistry:
    def test_same_path_same_lock_object(self, tmp_path):
        a = file_coordination.lock_for(tmp_path / "x" / "a.bin")
        b = file_coordination.lock_for(str(tmp_path / "x" / "." / "a.bin"))
        assert a is b

    def test_different_paths_different_locks(self, tmp_path):
        a = file_coordination.lock_for(tmp_path / "a.bin")
        b = file_coordination.lock_for(tmp_path / "b.bin")
        assert a is not b

    def test_locked_paths_serializes_same_keys(self, tmp_path):
        """同键集合的两个 with 块互斥（字节序取锁不产生交叉等待死锁）。"""
        p1 = tmp_path / "a.bin"
        p2 = tmp_path / "b.bin"
        order: list[str] = []
        gate = threading.Event()
        in_cs = threading.Event()

        def first():
            with file_coordination.locked_paths((p2, p1)):
                order.append("first")
                in_cs.set()
                assert gate.wait(timeout=5)

        t = threading.Thread(target=first)
        t.start()
        assert in_cs.wait(timeout=5)
        acquired = threading.Event()

        def second():
            with file_coordination.locked_paths((p1, p2)):
                order.append("second")
                acquired.set()

        t2 = threading.Thread(target=second)
        t2.start()
        assert not acquired.wait(timeout=0.2)  # first 未退 => second 阻塞
        gate.set()
        t.join(timeout=5)
        t2.join(timeout=5)
        assert acquired.is_set()
        assert order == ["first", "second"]

    def test_locked_paths_releases_on_error(self, tmp_path):
        p = tmp_path / "c.bin"
        with pytest.raises(RuntimeError), file_coordination.locked_paths((p,)):
            raise RuntimeError("boom")
        with file_coordination.locked_paths((p,)):  # 锁可立即重新获取
            pass


class TestExclusivePrimitives:
    def test_exclusive_write_creates_then_refuses_overwrite(self, tmp_path):
        target = tmp_path / "d.png"
        file_coordination.exclusive_write(target, b"AAA")
        assert target.read_bytes() == b"AAA"
        with pytest.raises(FileExistsError):
            file_coordination.exclusive_write(target, b"BBB")
        assert target.read_bytes() == b"AAA"  # 未被截断覆盖

    def test_write_temp_exclusive_unique_names(self, tmp_path):
        t1 = file_coordination.write_temp_exclusive(tmp_path, b"1")
        t2 = file_coordination.write_temp_exclusive(tmp_path, b"2")
        assert t1 != t2 and t1.parent == tmp_path and t1.name.startswith(".tmp-")

    def test_read_exclusive_source_rejects_hardlink(self, tmp_path):
        src = tmp_path / "src.png"
        src.write_bytes(b"body")
        hard = tmp_path / "hard.png"
        os.link(src, hard)
        with pytest.raises(ValueError, match="硬链接"):
            file_coordination.read_exclusive_source(src, 1024)

    def test_read_exclusive_source_rejects_oversize(self, tmp_path):
        src = tmp_path / "big.png"
        src.write_bytes(b"x" * 10)
        with pytest.raises(ValueError, match="上限"):
            file_coordination.read_exclusive_source(src, 5)


class TestSingleInstanceLock:
    def test_acquire_then_second_acquire_fails_same_process(self, tmp_path):
        lease = file_coordination.acquire_single_instance_lock(tmp_path)
        assert lease.lock_path.name == ".single-instance.lock"
        assert lease.lock_path.is_file()
        with pytest.raises(RuntimeError, match="单实例锁获取失败"):
            file_coordination.acquire_single_instance_lock(tmp_path)
        # 原 lease 仍持有（未受二次失败影响）
        with pytest.raises(RuntimeError):
            file_coordination.acquire_single_instance_lock(tmp_path)

    def test_creates_upload_dir_if_missing(self, tmp_path):
        target = tmp_path / "nested" / "uploads"
        file_coordination.acquire_single_instance_lock(target)
        assert (target / ".single-instance.lock").is_file()


class TestUploadsExclusiveSave:
    """_save_exclusive：同哈希并发复用核验一致；异哈希拒绝（不覆盖）。"""

    def _rel(self, digest: str) -> str:
        return f"product/2026-11/{digest}.png"

    def test_first_write_then_same_hash_reuse(self, app, tmp_path, monkeypatch):
        app.config["UPLOAD_DIR"] = str(tmp_path / "uploads")
        data = b"png-bytes"
        digest = uploads.hashlib.sha256(data).hexdigest()
        with app.app_context():
            uploads._save_exclusive(self._rel(digest), data)
            uploads._save_exclusive(self._rel(digest), data)  # 复用不抛
        saved = tmp_path / "uploads" / "product" / "2026-11" / f"{digest}.png"
        assert saved.read_bytes() == data

    def test_conflicting_content_rejected_without_overwrite(
        self, app, tmp_path, monkeypatch
    ):
        app.config["UPLOAD_DIR"] = str(tmp_path / "uploads")
        digest = "e" * 64
        rel = self._rel(digest)
        target = tmp_path / "uploads" / "product" / "2026-11" / f"{digest}.png"
        target.parent.mkdir(parents=True)
        target.write_bytes(b"tampered")
        with app.app_context(), pytest.raises(ApiError) as exc_info:
            uploads._save_exclusive(rel, b"incoming")
        assert exc_info.value.error.code == 9001
        assert target.read_bytes() == b"tampered"  # 未覆盖
