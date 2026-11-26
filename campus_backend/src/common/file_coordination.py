"""v2.3 C 节文件协调：单实例系统锁 + 进程内规范路径锁注册表。

部署限定（任务卡 v2.3 C）：**同机单应用进程、多请求/后台线程**——非单
线程、非多机。本模块是横切件：只被 app factory / services / common 引用，
不依赖 routes/model。

1. **单实例守卫**：应用进程启动时对共享 ``UPLOAD_DIR`` 下固定锁文件取
   非阻塞系统独占锁（``flock(LOCK_EX | LOCK_NB)``）并持至所有线程退出
   （lease 挂 ``app.extensions``，进程存活期不释放、锁文件不删除/替换）；
   取锁失败即抛 ``RuntimeError`` 停止启动。该锁只防遵约进程意外双启，
   **不是线程锁或多机协调机制**；TESTING 由调用方（app factory）跳过。
   P2 修订：lease 是守卫**唯一凭证接口**——``acquire_single_instance_lock``
   取得、``validate_single_instance_lease`` 验证（owner_pid/FD 有效性/
   规范路径/st_dev+st_ino 文件身份/FD 锁定状态两步判据），供受控离线
   脚本（scripts/b5_audit_conversations.py）在本进程取 lease 后显式传入
   维护专用工厂复用；FD 不可继承（O_CLOEXEC）、不可传子进程、拒绝失效/
   伪造/外部构造 lease。真实子进程互斥验证见
   tests/test_p2_audit_script.py（任务级）；int5 真实环境复核独立。
2. **路径锁注册表**：长生命周期「规范物理 path → ``threading.Lock``」
   映射；注册表自身用短锁原子获取或创建锁对象，运行期间不移除、不替换
   ——同 path 不同 Image id / owner 的线程必取同一锁对象。多路径按规范
   路径**字节序**逐个取锁（防环），锁内完成文件读写与相关 DB 写入，
   持至 DB commit/rollback 与最后文件操作结束（由调用方组织）。
3. **路径安全**：统一规范路径；拒绝 ``..`` 组件、软/硬链接别名（逐级
   ``lstat`` 检查）；``ensure_private_dir`` / ``exclusive_write`` 提供独占
   临时写与不可覆盖最终创建（``os.link``），绝不截断覆盖。
"""

from __future__ import annotations

import contextlib
import fcntl
import os
import secrets
import stat as stat_module
import tempfile
import threading
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import BinaryIO

# ---- 进程内路径锁注册表（长生命周期；运行期间不移除、不替换） ----

_REGISTRY_LOCK = threading.Lock()
_REGISTRY: dict[str, threading.Lock] = {}


def canonical_upload_path(upload_dir: str | Path, rel_path: str | Path) -> Path:
    """相对路径 → UPLOAD_DIR 下规范绝对路径；拒绝 ``..`` 与链接别名。

    - ``rel_path`` 不得为绝对路径、任何组件不得为 ``..``；
    - 逐级 ``lstat`` 检查既有组件不得为符号链接（软链接别名）；
    - 返回 ``Path.resolve()`` 规范路径（不跟随不存在的尾段——尾段由
      调用方在文件锁内以 ``O_EXCL`` 创建）。

    路径越界/别名一律 ``ValueError``（调用方按各自语义转业务错误，
    本模块不感知 HTTP 面）。
    """
    base = Path(upload_dir).resolve()
    raw = Path(rel_path)
    if raw.is_absolute():
        raise ValueError(f"路径须为 UPLOAD_DIR 相对路径: {rel_path}")
    parts = raw.parts
    if any(part == ".." for part in parts):
        raise ValueError(f"路径不得包含 .. 组件: {rel_path}")
    current = base
    for part in parts:
        current = current / part
        # 逐级拒绝符号链接（含最终段）；不存在的组件跳过（尚未创建）
        with contextlib.suppress(OSError):
            if current.is_symlink():
                raise ValueError(f"路径组件为符号链接: {current}")
    resolved = current.resolve()
    if base != resolved and base not in resolved.parents:
        raise ValueError(f"路径越出 UPLOAD_DIR: {rel_path}")
    return resolved


def lock_for(path: str | Path) -> threading.Lock:
    """取规范路径对应的进程内互斥锁（短锁原子创建；同一物理路径同一锁）。"""
    key = os.path.normpath(str(Path(path).resolve()))
    with _REGISTRY_LOCK:
        lock = _REGISTRY.get(key)
        if lock is None:
            lock = threading.Lock()
            _REGISTRY[key] = lock
        return lock


@contextlib.contextmanager
def locked_paths(paths: Iterable[str | Path]) -> Iterator[list[str]]:
    """按规范路径**字节序**逐个取锁（防环）；上下文退出逆序释放。

    调用方须先确定全体路径集合再进入（锁后发现集合变化则全部释放并
    从事务重试——注册表运行期间不移除，集合不稳定性只来自调用方传入
    顺序，本 helper 已按字节序固定，见 v2.3 C 多路径锁序）。
    """
    keys = sorted({os.path.normpath(str(Path(p).resolve())) for p in paths})
    acquired: list[threading.Lock] = []
    try:
        for key in keys:
            lock = lock_for(key)
            lock.acquire()
            acquired.append(lock)
        yield keys
    finally:
        for lock in reversed(acquired):
            lock.release()


# ---- 独占写原语（临时文件私有校验 → 最终哈希路径不可覆盖创建） ----


def ensure_private_dir(dir_path: str | Path) -> Path:
    """创建私有目录（已存在则复用）；``parents=True`` 幂等。"""
    path = Path(dir_path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def exclusive_write(target: str | Path, data: bytes) -> None:
    """写完整文件后原子发布。目标已存在时由调用方处理 FileExistsError。"""
    target = Path(target)
    fd, temporary = tempfile.mkstemp(prefix=".write-", dir=target.parent)
    try:
        with os.fdopen(fd, "wb", closefd=False) as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.close(fd)
        fd = None
        os.link(temporary, target)
    finally:
        if fd is not None:
            with contextlib.suppress(OSError):
                os.close(fd)
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temporary)


def read_exclusive_source(source: str | Path, max_bytes: int) -> bytes:
    """读取源文件全部字节（上限 ``max_bytes``）；超限/缺失/别名由调用方校验。

    读取前确认是普通文件且无硬链接别名（``st_nlink > 1`` 拒绝——共享源
    禁止硬链接别名，v2.3 C）；不跟随符号链接（``lstat`` 已由规范路径
    检查承担）。返回完整字节。
    """
    path = Path(source)
    stat = path.stat()
    if not stat_module.S_ISREG(stat.st_mode):
        raise ValueError(f"源不是普通文件: {source}")
    if stat.st_nlink > 1:
        raise ValueError(f"源存在硬链接别名（nlink={stat.st_nlink}）: {source}")
    if stat.st_size > max_bytes:
        raise ValueError(f"源超过大小上限: {source}")
    return path.read_bytes()


def temp_sibling_path(target: str | Path) -> Path:
    """同目录独占临时文件名（``.tmp-<随机>``）；供「先临时校验后终建」流程。"""
    target = Path(target)
    return target.parent / f".tmp-{secrets.token_hex(8)}"


def write_temp_exclusive(target_dir: str | Path, data: bytes) -> Path:
    """在目录内独占创建临时文件写入全部字节（本次独占；失败由调用方清理）。"""
    directory = Path(target_dir)
    tmp = directory / f".tmp-{secrets.token_hex(8)}"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        with os.fdopen(fd, "wb", closefd=False) as fh:
            fh.write(data)
            fh.flush()
    finally:
        os.close(fd)
    return tmp


def open_binary(path: str | Path) -> BinaryIO:
    """只读打开已核验文件（封面输出用）。"""
    return open(path, "rb")


# ---- 单实例系统锁（进程级；TESTING 由调用方跳过） ----

# lease 内部创建令牌：SingleInstanceLease 仅可由本模块（守卫）构造，外部
# 直接实例化一律拒绝（P2 :41「不将普通调用者自行构造的对象视为凭证」）。
_LEASE_CREATION_TOKEN = object()


class SingleInstanceLease:
    """启动单实例锁 lease：持有 flock 文件描述符至进程退出。

    锁文件不删除、不替换；释放仅发生在进程退出（fd 由 OS 回收）。不提供
    主动释放接口（防误放）。

    P2 修订（docs/plan/backend/05-管理模块.md :41 候选）：lease 是单实例
    守卫的唯一 lease 接口——进程内可显式传递给维护专用工厂
    （create_maintenance_app），经 validate_single_instance_lease 验证后
    复用同一 FD，不对同一锁文件另开 FD 取锁。FD 由守卫独占管理（外部
    不得 close/继承/复制使用）：

    - 构造期快照取得锁的 PID（owner_pid）与锁文件设备/文件身份
      （file_identity = st_dev/st_ino）供守卫核对；lease 不可传给子进程
      使用（owner_pid 核对拒绝，见验证函数）；
    - FD 打开即带 O_CLOEXEC 且 set_inheritable(False)（PEP 446 默认 +
      显式双保险）——fork/exec 后子进程不可见，杜绝继承；
    - FD 存在或 inode 相等本身不作为持锁证明：持锁状态必须经
      validate_single_instance_lease 的 FD 锁定状态两步判据核验。
    """

    __slots__ = ("_lock_path", "_fd", "_owner_pid", "_identity")

    def __init__(self, lock_path: Path, fd: int, *, _token: object = None) -> None:
        if _token is not _LEASE_CREATION_TOKEN:
            raise RuntimeError(
                "SingleInstanceLease 不允许外部构造：lease 是单实例守卫的"
                "唯一凭证，请经 acquire_single_instance_lock()（守卫唯一"
                "取锁接口）取得"
            )
        self._lock_path = lock_path
        self._fd = fd
        self._owner_pid = os.getpid()
        st = os.fstat(fd)
        self._identity = (st.st_dev, st.st_ino)

    @property
    def lock_path(self) -> Path:
        return self._lock_path

    @property
    def owner_pid(self) -> int:
        """取得锁时的进程 PID（守卫核对本进程所有权用）。"""
        return self._owner_pid

    @property
    def file_identity(self) -> tuple[int, int]:
        """创建期锁文件身份快照 (st_dev, st_ino)。"""
        return self._identity

    @property
    def canonical_lock_path(self) -> Path:
        """锁文件规范绝对路径（守卫核对路径一致用）。"""
        return self._lock_path.resolve()


def validate_single_instance_lease(
    lease: SingleInstanceLease, upload_dir: str | Path
) -> Path:
    """守卫唯一验证接口：核对 lease 是本进程活跃的唯一 lease（P2 :41）。

    验证矩阵（任一不符抛 RuntimeError——fail-closed，调用方停止）：

    1. 类型/构造来源：仅接受本模块构造的 SingleInstanceLease（伪造对象/
       外部构造在构造期已被令牌拒绝，此处再拒鸭子类型仿冒）；
    2. 本进程所有权：owner_pid == os.getpid()——lease 不可跨进程或传给
       子进程使用；
    3. FD 有效：fcntl(fd, F_GETFD) 成功（已关闭/非本进程 fd 拒绝）；
    4. 规范路径一致：lease 锁路径 resolve() 后等于
       UPLOAD_DIR/.single-instance.lock 规范路径；
    5. 锁文件设备/文件身份三重核对：FD 所指文件、当前磁盘锁文件、创建
       期快照三者的 st_dev/st_ino 全等——锁文件被替换/陈旧一律拒绝；
    6. FD 锁定状态两步判据（FD 存在或 inode 相等不构成持锁证明）：
       ① 守卫另开独立 fd 非阻塞试锁——成功说明文件锁空闲，lease 必未
       持锁，拒绝（该独立 fd 随即 LOCK_UN 自释，不影响 lease 的 open
       file description）；② 失败说明有人持锁——再对 lease FD 的 dup
       （F_DUPFD_CLOEXEC，共享同一 open file description）非阻塞重入：
       成功即本 ofd 持锁（同一 ofd 重入不与自身互斥）；失败即锁属其他
       ofd（其他进程或进程内其他 fd），拒绝。dup fd 核验后立即关闭——
       close 不释放挂在该 ofd 上的锁（lease FD 仍引用）。

    全部通过返回锁文件规范路径；验证不改变 lease 持锁生命周期（FD 由
    守卫独占管理，持至进程退出）。

    竞态说明：两步判据间存在理论 TOCTOU 窗口（独立 fd 释放后他人抢锁），
    但 P2 运行前提是停服排空后的单机单写者（卡 :40），窗口内无并发取锁
    者；跨机/多写者场景文件锁语义本身不成立（卡 :40「不把文件锁声称为
    多机锁」）。
    """
    if type(lease) is not SingleInstanceLease:
        raise RuntimeError(
            f"lease 类型不符（拒绝伪造/外部构造对象）: {type(lease).__name__}"
        )
    if lease.owner_pid != os.getpid():
        raise RuntimeError(
            f"lease 非本进程取得（owner_pid={lease.owner_pid}，"
            f"当前 pid={os.getpid()}）——lease 不可跨进程/传子进程使用"
        )
    expected = (ensure_private_dir(upload_dir) / ".single-instance.lock").resolve()
    canonical = lease.lock_path.resolve()
    if canonical != expected:
        raise RuntimeError(f"lease 锁路径与守卫期望不符: {canonical} != {expected}")
    fd = lease._fd  # FD 由守卫独占管理：仅本模块验证逻辑访问
    try:
        fcntl.fcntl(fd, fcntl.F_GETFD)
    except OSError as exc:
        raise RuntimeError(f"lease FD 已失效（已关闭或非本进程 fd）: {exc}") from None
    st_fd = os.fstat(fd)
    try:
        st_path = expected.stat()
    except OSError as exc:
        raise RuntimeError(f"锁文件不可达（被删除/替换）: {exc}") from None
    if (st_fd.st_dev, st_fd.st_ino) != (st_path.st_dev, st_path.st_ino):
        raise RuntimeError(
            "锁文件身份不符（FD 所指与磁盘文件 st_dev/st_ino 不一致"
            "——文件已被替换，拒绝陈旧 lease）"
        )
    if lease.file_identity != (st_fd.st_dev, st_fd.st_ino):
        raise RuntimeError("lease FD 所指文件与创建期快照身份不符")
    # ---- FD 锁定状态两步判据 ----
    probe_fd = os.open(expected, os.O_RDWR | os.O_CLOEXEC)
    try:
        try:
            fcntl.flock(probe_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            pass  # ① 有持有者 → 进入 ② 判归属
        else:
            # ① 文件锁空闲：lease 必未持锁（FD 存在不构成持锁证明）。
            # 立即释放本 probe 刚取得的锁（独立 ofd，不影响 lease 的锁）。
            fcntl.flock(probe_fd, fcntl.LOCK_UN)
            raise RuntimeError(
                "锁文件当前无持有者——lease 未持锁（FD 存在/身份相符"
                "不构成持锁证明），拒绝"
            )
        dup_fd = fcntl.fcntl(fd, fcntl.F_DUPFD_CLOEXEC, 0)
        try:
            try:
                fcntl.flock(dup_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise RuntimeError(
                    "dup 重入失败——锁由其他 open file description 持有"
                    f"（其他进程/进程内其他 fd），lease 未持锁: {exc}"
                ) from None
        finally:
            os.close(dup_fd)  # 共享 ofd：close 不释放 lease 持有的锁
    finally:
        os.close(probe_fd)
    return canonical


def acquire_single_instance_lock(upload_dir: str | Path) -> SingleInstanceLease:
    """对 ``UPLOAD_DIR/.single-instance.lock`` 取非阻塞系统独占锁。

    成功 → lease（持至进程退出）；已被其他进程持有 → ``RuntimeError``
    （工厂据此停止启动，禁止第二实例）。锁文件先于 flock 创建且**永不
    删除**；同进程二次调用（不同 fd）会因 flock 互斥失败——工厂以
    ``app.extensions`` 幂等挂载，TESTING 整体跳过。

    P2 修订：FD 打开即带 ``O_CLOEXEC`` 且显式 ``set_inheritable(False)``
    （禁止被子进程继承）；lease 记录 owner_pid 与文件身份快照，供
    ``validate_single_instance_lease`` 核对后复用于维护专用工厂。
    """
    directory = ensure_private_dir(upload_dir)
    lock_path = directory / ".single-instance.lock"
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o644)
    try:
        os.set_inheritable(fd, False)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        os.close(fd)
        raise RuntimeError(
            f"单实例锁获取失败（已有应用进程占用 {lock_path}）：{exc}"
        ) from None
    return SingleInstanceLease(lock_path, fd, _token=_LEASE_CREATION_TOKEN)
