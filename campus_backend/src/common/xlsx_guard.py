"""进程级导入安全门禁；不读/改环境，不修补第三方模块。

工厂加载实际配置后调用 initialize_import_runtime；导入服务须在每次解析
开始前（长流解析可逐行）调用 assert_import_runtime_ready。后者只检查，
绝不设置/恢复 csv 全局值。检测到篡改后本进程永久拒绝导入，需重启。

只支持独立启动/exec 的 worker。初始化后的 fork 子进程立即以 78 退出，
明确禁止 preload 后 fork（包括继承 app 而不再执行 factory 的情况）。
这不是 WS 多进程支持；既有单实例/单进程限制保持不变。
"""

import csv
import logging
import os
from collections.abc import Mapping
from threading import Lock
from typing import NoReturn

CSV_FIELD_SIZE_LIMIT = 2 * 1024 * 1024
FORK_EXIT_CODE = 78
_lock = Lock()
_initialized_pid: int | None = None
_failed = False
_logger = logging.getLogger(__name__)


class ImportRuntimeError(RuntimeError):
    """解析安全状态不可证；启动失败或停止导入，不得降级继续。"""


def _reject(reason: str) -> NoReturn:
    global _failed
    _failed = True
    # reason 全部为固定内部标识，不含文件内容、配置值或第三方异常。
    _logger.critical("import runtime guard rejected: %s", reason)
    raise ImportRuntimeError(f"import runtime guard rejected: {reason}") from None


def _reject_fork_child() -> NoReturn:
    # fork 后不操作可能继承锁的 logging，也不运行 Python 清理/共享库写者。
    try:
        os.write(2, b"import runtime guard: fork/preload is prohibited; use fresh exec\n")
    finally:
        os._exit(FORK_EXIT_CODE)


def _verify_xml_runtime() -> None:
    try:
        import defusedxml.ElementTree as safe_xml
        import openpyxl
        import openpyxl.xml.functions as functions
    except Exception:
        _reject("xml_dependency_unavailable")
    if openpyxl.DEFUSEDXML is not True or functions.DEFUSEDXML is not True:
        _reject("defusedxml_inactive")
    if functions.iterparse is not safe_xml.iterparse:
        _reject("unsafe_iterparse")
    # 当前已核验依赖基线无 lxml。不可证明其所有读路径时宁可拒绝启动，
    # 不设置 OPENPYXL_LXML、不替换 fromstring，未来启用须独立验证并审批。
    if openpyxl.LXML is not False or functions.LXML is not False:
        _reject("lxml_path_not_verified")
    if functions.fromstring is not safe_xml.fromstring:
        _reject("unsafe_fromstring")


def _check_locked() -> None:
    if _failed:
        _reject("runtime_poisoned")
    if _initialized_pid != os.getpid():
        _reject("runtime_not_initialized_in_this_process")
    if csv.field_size_limit() != CSV_FIELD_SIZE_LIMIT:
        _reject("csv_limit_changed")
    _verify_xml_runtime()


def initialize_import_runtime(config: Mapping[str, object]) -> None:
    """真实 factory 调用；精确开关、XML 实现、CSV 一次初始化，失败即抛错。

    config 来自已加载的 app.config；不能用 TESTING 或迁移窗口绕过门禁。
    同进程重复 factory 只校验不重设 CSV，锁保护并发初始化。
    """
    global _initialized_pid
    if _initialized_pid is not None and _initialized_pid != os.getpid():
        _reject("forked_runtime_prohibited")
    with _lock:
        if _failed:
            _reject("runtime_poisoned")
        if config.get("OPENPYXL_DEFUSEDXML") != "True":
            _reject("defusedxml_flag_must_be_literal_True")
        _verify_xml_runtime()
        if _initialized_pid is None:
            if hasattr(os, "fork"):
                if not hasattr(os, "register_at_fork"):
                    _reject("fork_protection_unavailable")
                os.register_at_fork(after_in_child=_reject_fork_child)
            try:
                csv.field_size_limit(CSV_FIELD_SIZE_LIMIT)
            except Exception:
                _reject("csv_limit_initialization_failed")
            _initialized_pid = os.getpid()
        _check_locked()


def assert_import_runtime_ready() -> None:
    """供后续 CSV/XLSX 解析入口复用；无环境读取、无全局值修复或恢复。"""
    if _initialized_pid != os.getpid():
        _reject("runtime_not_initialized_in_this_process")
    with _lock:
        _check_locked()
