"""v2.3 C 节文件协调：单实例系统锁 + 进程内规范路径锁注册表。

部署限定（任务卡 v2.3 C）：**同机单应用进程、多请求/后台线程**——非单
线程、非多机。本模块是横切件：只被 app factory / services / common 引用，
不依赖 routes/model。

1. **单实例守卫**：应用进程启动时对共享 ``UPLOAD_DIR`` 下固定锁文件取
   非阻塞系统独占锁（``flock(LOCK_EX | LOCK_NB)``）并持至所有线程退出
   （lease 挂 ``app.extensions``，进程存活期不释放、锁文件不删除/替换）；
   取锁失败即抛 ``RuntimeError`` 停止启动。该锁只防遵约进程意外双启，
   **不是线程锁或多机协调机制**；TESTING 由调用方（app factory）跳过，
   真实子进程互斥验证移交 int5。
2. **路径锁注册表**：长生命周期「规范物理 path → ``threading.Lock``」
   映射；注册表自身用短锁原子获取或创建锁对象，运行期间不移除、不替换
   ——同 path 不同 Image id / owner 的线程必取同一锁对象。多路径按规范
   路径**字节序**逐个取锁（防环），锁内完成文件读写与相关 DB 写入，
   持至 DB commit/rollback 与最后文件操作结束（由调用方组织）。
3. **路径安全**：统一规范路径；拒绝 ``..`` 组件、软/硬链接别名（逐级
   ``lstat`` 检查）；``ensure_private_dir`` / ``exclusive_write`` 提供独占
   临时写与不可覆盖最终创建（``O_CREAT | O_EXCL``），绝不截断覆盖。
"""

from __future__ import annotations

import contextlib
import fcntl
import os
import secrets
import stat as stat_module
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
    """以 ``O_CREAT | O_EXCL`` **不可覆盖**创建最终文件并写入全部字节。

    目标已存在（并发同哈希写入）→ ``FileExistsError`` 由调用方决定复用
    （读回核验同哈希）或报错；绝不 ``write_bytes`` 截断覆盖既有文件。
    """
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        with os.fdopen(fd, "wb", closefd=False) as fh:
            fh.write(data)
            fh.flush()
    finally:
        os.close(fd)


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


class SingleInstanceLease:
    """启动单实例锁 lease：持有 flock 文件描述符至进程退出。

    锁文件不删除、不替换；释放仅发生在进程退出（fd 由 OS 回收）。不提供
    主动释放接口（防误放）；P2 离线脚本 lease 复用机制属受控维护脚本
    范围（scripts/），本模块不承载。
    """

    def __init__(self, lock_path: Path, fd: int) -> None:
        self._lock_path = lock_path
        self._fd = fd

    @property
    def lock_path(self) -> Path:
        return self._lock_path


def acquire_single_instance_lock(upload_dir: str | Path) -> SingleInstanceLease:
    """对 ``UPLOAD_DIR/.single-instance.lock`` 取非阻塞系统独占锁。

    成功 → lease（持至进程退出）；已被其他进程持有 → ``RuntimeError``
    （工厂据此停止启动，禁止第二实例）。锁文件先于 flock 创建且**永不
    删除**；同进程二次调用（不同 fd）会因 flock 互斥失败——工厂以
    ``app.extensions`` 幂等挂载，TESTING 整体跳过。
    """
    directory = ensure_private_dir(upload_dir)
    lock_path = directory / ".single-instance.lock"
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        os.close(fd)
        raise RuntimeError(
            f"单实例锁获取失败（已有应用进程占用 {lock_path}）：{exc}"
        ) from None
    return SingleInstanceLease(lock_path, fd)
