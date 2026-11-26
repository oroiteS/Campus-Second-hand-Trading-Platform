"""v2.3 C 文件协调单测：规范路径/别名拒绝、注册表锁语义、独占写原语、单实例锁。

桩边界：进程内 threading 锁与独占写可全测；**跨进程 flock 互斥/多线程
真实交错/断电持久不属本文件能证明的面**（标注移交 int5——单实例守卫的
真实子进程互斥与同进程多线程同 path 上传×下单交错按 v2.3 测试矩阵在
真实环境复核）。
"""

import errno
import fcntl
import os
import subprocess
import sys
import threading
from pathlib import Path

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


class TestSingleInstanceLeaseGuard:
    """P2 lease 接口（卡 :41）：守卫唯一验证接口的进程内矩阵。

    - 伪造/外部构造/其他 PID/失效 FD/路径或文件身份不符/未持锁一律拒绝；
    - FD 不可继承（O_CLOEXEC + set_inheritable False），lease 不可传给
      子进程使用；
    - FD 存在或 inode 相等不构成持锁证明——以 FD 锁定状态两步判据为准。

    真实子进程互斥矩阵（应用×脚本双向冲突、退出释放）见
    tests/test_p2_audit_script.py（本文件只核进程内验证语义）。
    """

    def _acquire(self, tmp_path):
        return file_coordination.acquire_single_instance_lock(tmp_path)

    def test_external_construction_rejected(self, tmp_path):
        """绕过守卫直接构造 SingleInstanceLease 一律拒绝（无内部令牌）。"""
        lock = tmp_path / ".single-instance.lock"
        lock.write_bytes(b"")
        fd = os.open(lock, os.O_RDWR)
        try:
            with pytest.raises(RuntimeError, match="外部构造|守卫"):
                file_coordination.SingleInstanceLease(lock, fd)
        finally:
            os.close(fd)

    def test_validate_passes_for_active_lease(self, tmp_path):
        lease = self._acquire(tmp_path)
        canonical = file_coordination.validate_single_instance_lease(
            lease, tmp_path
        )
        assert canonical == (tmp_path / ".single-instance.lock").resolve()

    def test_validate_rejects_forged_object(self, tmp_path):
        from types import SimpleNamespace

        lease = self._acquire(tmp_path)
        forged = SimpleNamespace(
            lock_path=lease.lock_path,
            owner_pid=os.getpid(),
            file_identity=lease.file_identity,
            _fd=lease._fd,
        )
        with pytest.raises(RuntimeError, match="伪造|类型"):
            file_coordination.validate_single_instance_lease(forged, tmp_path)

    def test_validate_rejects_other_pid(self, tmp_path):
        lease = self._acquire(tmp_path)
        # 白盒模拟「lease 由其他 PID 取得」（跨进程传递被拒）
        lease._owner_pid = os.getpid() + 100000
        with pytest.raises(RuntimeError, match="owner_pid"):
            file_coordination.validate_single_instance_lease(lease, tmp_path)

    def test_validate_rejects_closed_fd(self, tmp_path):
        lease = self._acquire(tmp_path)
        os.close(lease._fd)  # 白盒模拟 FD 失效（守卫外关闭属非法操作）
        with pytest.raises(RuntimeError, match="FD"):
            file_coordination.validate_single_instance_lease(lease, tmp_path)

    def test_validate_rejects_replaced_lock_file(self, tmp_path):
        lease = self._acquire(tmp_path)
        lock = tmp_path / ".single-instance.lock"
        lock.unlink()  # 替换锁文件（新 inode）——不替换锁文件是 P2 前提
        lock.write_bytes(b"replaced")
        with pytest.raises(RuntimeError, match="身份|替换"):
            file_coordination.validate_single_instance_lease(lease, tmp_path)

    def test_validate_rejects_foreign_lock_file(self, tmp_path):
        lease = self._acquire(tmp_path / "a")
        other = tmp_path / "b"
        other.mkdir()
        file_coordination.acquire_single_instance_lock(other)
        with pytest.raises(RuntimeError, match="路径"):
            file_coordination.validate_single_instance_lease(lease, other)

    def test_validate_rejects_unlocked_lease_with_valid_fd(self, tmp_path):
        """FD 有效、文件身份一致但锁空闲 → 拒绝（FD 存在≠持锁）。"""
        from src.common import file_coordination as fc

        lease = self._acquire(tmp_path)
        forged = fc.SingleInstanceLease.__new__(fc.SingleInstanceLease)
        forged._lock_path = lease.lock_path
        forged._fd = os.open(lease.lock_path, os.O_RDWR | os.O_CLOEXEC)
        forged._owner_pid = os.getpid()
        st = os.fstat(forged._fd)
        forged._identity = (st.st_dev, st.st_ino)
        try:
            with pytest.raises(RuntimeError, match="持锁"):
                file_coordination.validate_single_instance_lease(forged, tmp_path)
        finally:
            os.close(forged._fd)
        # 原 lease 仍持锁、仍可通过验证（ forged 未影响守卫状态）
        file_coordination.validate_single_instance_lease(lease, tmp_path)

    def test_fd_not_inheritable_and_cloexec(self, tmp_path):
        lease = self._acquire(tmp_path)
        fd = lease._fd
        assert os.get_inheritable(fd) is False
        flags = fcntl.fcntl(fd, fcntl.F_GETFD)
        assert flags & fcntl.FD_CLOEXEC

    def test_lease_fd_not_usable_in_child_process(self, tmp_path):
        """真实子进程（exec 后）核 fd 已随 CLOEXEC 关闭——lease 不可传给子进程。"""
        lease = self._acquire(tmp_path)
        code = (
            "import fcntl, os, sys\n"
            "try:\n"
            "    fcntl.fcntl(int(sys.argv[1]), fcntl.F_GETFD)\n"
            "except OSError:\n"
            "    print('closed')\n"
            "else:\n"
            "    print('open')\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code, str(lease._fd)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == "closed"

    def test_validate_twice_stable_while_held(self, tmp_path):
        lease = self._acquire(tmp_path)
        fd_before = lease._fd  # S3：记录验证前 FD，比较而非自比自
        first = file_coordination.validate_single_instance_lease(lease, tmp_path)
        second = file_coordination.validate_single_instance_lease(lease, tmp_path)
        assert first == second == lease.lock_path.resolve()
        # 守卫独占同一 FD：两次验证后 FD 未被另开/更换，且仍然有效开放
        assert lease._fd == fd_before
        assert fcntl.fcntl(lease._fd, fcntl.F_GETFD) >= 0

    def test_validate_rejects_fully_unlocked_lease(self, tmp_path):
        """S2 锚定两步判据分支①：锁完全空闲 + FD 有效且身份相符 +
        lease 未持锁 → validate 拒绝（FD 存在≠持锁的本义场景）。

        现有「未持锁」用例均处「他人持锁」场景被分支②拦截（独审负控
        1a：移除实现分支①后仍全绿）；本用例钉死分支①——临时移除
        实现①分支后本用例必须恰红（锚定自证见修复证据）。
        """
        upload_dir = tmp_path / "uploads"
        lock = upload_dir / ".single-instance.lock"
        lock.parent.mkdir(parents=True)
        # 锁文件存在但**无任何 flock 持有者**（本进程未 acquire）
        fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o644)
        forged = file_coordination.SingleInstanceLease.__new__(
            file_coordination.SingleInstanceLease
        )
        forged._lock_path = lock
        forged._fd = fd
        forged._owner_pid = os.getpid()
        st = os.fstat(fd)
        forged._identity = (st.st_dev, st.st_ino)  # FD 有效且身份相符
        try:
            with pytest.raises(RuntimeError, match="无持有者"):
                file_coordination.validate_single_instance_lease(
                    forged, upload_dir
                )
        finally:
            os.close(fd)


class TestUploadsExclusiveSave:
    """save_exclusive：同哈希并发复用核验一致；异哈希拒绝（不覆盖）。"""

    def _rel(self, digest: str) -> str:
        return f"product/2026-11/{digest}.png"

    def test_first_write_then_same_hash_reuse(self, app, tmp_path, monkeypatch):
        app.config["UPLOAD_DIR"] = str(tmp_path / "uploads")
        data = b"png-bytes"
        digest = uploads.hashlib.sha256(data).hexdigest()
        with app.app_context():
            uploads.save_exclusive(self._rel(digest), data)
            uploads.save_exclusive(self._rel(digest), data)  # 复用不抛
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
            uploads.save_exclusive(rel, b"incoming")
        assert exc_info.value.error.code == 9001
        assert target.read_bytes() == b"tampered"  # 未覆盖


@pytest.mark.parametrize("existing", [False, True])
def test_exclusive_upload_recovers_after_disk_failure(app, monkeypatch, existing):
    rel_path = "student_card/seed/example.png"
    directory = Path(app.config["UPLOAD_DIR"]) / "student_card/seed"
    target = directory / "example.png"
    data = b"complete PNG"
    with app.app_context():
        if existing:
            assert uploads.save_exclusive(rel_path, data) == target

        def fail_mid_write(fd):
            os.ftruncate(fd, 2)
            raise OSError(errno.ENOSPC, "No space left on device")

        with monkeypatch.context() as patch:
            patch.setattr(file_coordination.os, "fsync", fail_mid_write)
            with pytest.raises(OSError) as failure:
                uploads.save_exclusive(rel_path, data)
            assert failure.value.errno == errno.ENOSPC
            assert list(directory.iterdir()) == ([target] if existing else [])
            if existing:
                assert target.read_bytes() == data

        assert uploads.save_exclusive(rel_path, data) == (None if existing else target)
        assert target.read_bytes() == data
        assert list(directory.iterdir()) == [target]
