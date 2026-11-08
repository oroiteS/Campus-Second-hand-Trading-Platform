"""第 0 块：真实 factory 的进程启动安全；后续接力再追加导入解析矩阵。

所有状态污染在独立子进程内；不拆 conftest autouse、不接真实共享存储。
子进程保留本槽隔离配置，socket 审计钩子禁止任何网络连接/DNS。
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_BACKEND = Path(__file__).resolve().parents[1]
_CHILD = r'''
import csv
import json
import os
import sys
from pathlib import Path

scenario = sys.argv[1]
effects = []
network = []
def audit(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
        network.append(event)
        raise RuntimeError("network prohibited in guard test")
sys.addaudithook(audit)

if scenario in ("missing_openpyxl", "missing_defusedxml"):
    from importlib.abc import MetaPathFinder
    missing = scenario.removeprefix("missing_")
    class BlockDependency(MetaPathFinder):
        def find_spec(self, fullname, path=None, target=None):
            if fullname == missing or fullname.startswith(missing + "."):
                raise ModuleNotFoundError("dependency blocked by test")
    sys.meta_path.insert(0, BlockDependency())
if scenario == "early_unsafe_import":
    os.environ["OPENPYXL_DEFUSEDXML"] = "False"
    import openpyxl
    assert openpyxl.DEFUSEDXML is False
    os.environ["OPENPYXL_DEFUSEDXML"] = "True"

import src.app as factory
from src.common import xlsx_guard as guard
from src.config import Config

class IsolatedConfig(Config):
    TESTING = False  # 真实非 testing 工厂路径；外部副作用逐点替换而非跳过 guard
    DEBUG = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    SECRET_KEY = "guard-test-secret-0123456789abcdef-0123456789abcdef"
    JWT_SECRET_KEY = SECRET_KEY
    VECTOR_RETRY_WORKER = True
    ORDER_TIMEOUT_SWEEPER = True
    MIGRATION_WINDOW = 0  # 证明三种启动副作用均晚于 guard

assert Config.DB_TABLE_PREFIX == "b5be2-"
assert Config.REDIS_DB_BASE == 8
assert Config.MONGO_DB == "campus_market_b5be2"
assert Config.CHROMA_COLLECTION_SUFFIX == "b5be2"
assert Path(Config.UPLOAD_DIR).is_relative_to(Path(sys.argv[2]))
assert "src.router" not in sys.modules

# 所有副作用观察点执行前，必须已经可以调用无环境读取的 ready 接口。
def record(name):
    guard.assert_import_runtime_ready()
    effects.append(name)

def wrap(obj, name, label):
    original = getattr(obj, name)
    def call(*args, **kwargs):
        record(label)
        return original(*args, **kwargs)
    setattr(obj, name, call)

wrap(factory.db, "init_app", "db_init")
wrap(factory, "_register_error_handlers", "error_handlers")
wrap(factory.Flask, "register_blueprint", "blueprint")
from src.common import file_coordination
wrap(file_coordination, "acquire_single_instance_lock", "instance_lock")
from src.services import events_subscribers, vector_retry_worker, order_timeout_sweeper
from src.services import upload_service
# 精确替换外部操作，不撤销任何父进程 autouse 桩。
events_subscribers.ensure_indexes = lambda: (record("mongo_indexes") or True)
vector_retry_worker.start_worker = lambda app: record("vector_worker")
order_timeout_sweeper.start_worker = lambda app: record("order_worker")
upload_service.run_startup_tasks = lambda: record("startup_tasks")

# router 导入本身也必须在 guard 之后，不能仅证明 register_routes 的顺序。
from importlib.abc import MetaPathFinder
class RouterObserver(MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "src.router":
            record("router_import")
sys.meta_path.insert(0, RouterObserver())

if scenario == "actual_config_disabled":
    IsolatedConfig.OPENPYXL_DEFUSEDXML = "False"
if scenario in ("unsafe_iterparse", "unsafe_fromstring", "lxml_unverified"):
    import openpyxl
    import openpyxl.xml.functions as functions
    import xml.etree.ElementTree as unsafe
    if scenario == "unsafe_iterparse":
        functions.iterparse = unsafe.iterparse
    elif scenario == "unsafe_fromstring":
        functions.fromstring = unsafe.fromstring
    else:
        openpyxl.LXML = functions.LXML = True
if scenario == "csv_initialization_failed":
    original_limit = csv.field_size_limit
    def unavailable(*args):
        if args:
            raise OverflowError("injected")
        return original_limit()
    csv.field_size_limit = unavailable
if scenario == "not_initialized":
    try:
        guard.assert_import_runtime_ready()
    except guard.ImportRuntimeError:
        print(json.dumps({"rejected": True, "effects": effects, "network": network}))
        sys.exit(23)
    raise AssertionError("ready accepted an uninitialized process")

if scenario == "concurrent_first_initialization":
    from concurrent.futures import ThreadPoolExecutor
    original_limit = csv.field_size_limit
    setters = []
    def count_settings(*args):
        if args:
            setters.append(args[0])
        return original_limit(*args)
    csv.field_size_limit = count_settings
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda _: guard.initialize_import_runtime({
            "OPENPYXL_DEFUSEDXML": IsolatedConfig.OPENPYXL_DEFUSEDXML,
        }), range(32)))
    assert setters == [guard.CSV_FIELD_SIZE_LIMIT]

environment_before_factory = os.environ.copy()
try:
    app = factory.create_app(IsolatedConfig)
except guard.ImportRuntimeError as error:
    assert os.environ == environment_before_factory
    assert not effects and not network
    assert "src.router" not in sys.modules
    print(json.dumps({"rejected": True, "reason": str(error), "effects": effects,
                      "network": network}))
    sys.exit(23)

assert os.environ == environment_before_factory
assert all(name in effects for name in ("router_import", "db_init", "blueprint",
    "error_handlers", "instance_lock", "mongo_indexes", "vector_worker",
    "order_worker", "startup_tasks"))
assert effects.index("router_import") < effects.index("blueprint")
assert csv.field_size_limit() == 2 * 1024 * 1024
assert not network

if scenario == "csv_tampered":
    csv.field_size_limit(128)
    try:
        guard.assert_import_runtime_ready()
    except guard.ImportRuntimeError:
        pass
    else:
        raise AssertionError("tampered limit accepted")
    assert csv.field_size_limit() == 128  # 不偷偷修复
    csv.field_size_limit(guard.CSV_FIELD_SIZE_LIMIT)
    before = len(effects)
    try:
        factory.create_app(IsolatedConfig)
    except guard.ImportRuntimeError:
        pass
    else:
        raise AssertionError("poisoned runtime restarted")
    assert len(effects) == before
elif scenario == "csv_factory_tampered":
    csv.field_size_limit(128)
    before = len(effects)
    try:
        factory.create_app(IsolatedConfig)
    except guard.ImportRuntimeError:
        pass
    else:
        raise AssertionError("factory repaired tampered limit")
    assert len(effects) == before and csv.field_size_limit() == 128
elif scenario == "concurrent_idempotent":
    from concurrent.futures import ThreadPoolExecutor
    original_limit = csv.field_size_limit
    def read_only_limit(*args):
        assert not args, "idempotent check must never set limit"
        return original_limit()
    csv.field_size_limit = read_only_limit
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda _: guard.initialize_import_runtime(app.config), range(32)))
    class SecondConfig(IsolatedConfig):
        UPLOAD_DIR = str(Path(sys.argv[2]) / "second_uploads")
    factory.create_app(SecondConfig)
elif scenario == "csv_boundaries":
    from io import StringIO
    for size in (131072, 131073, guard.CSV_FIELD_SIZE_LIMIT - 16):
        guard.assert_import_runtime_ready()
        rows = list(csv.reader(StringIO("x" * size + "\nok\n"), strict=True))
        assert len(rows[0][0]) == size and rows[1] == ["ok"]
    assert csv.field_size_limit() == guard.CSV_FIELD_SIZE_LIMIT
elif scenario in ("fork_prohibited", "fork_stderr_closed"):
    saved_stderr = os.dup(2)
    try:
        if scenario == "fork_stderr_closed":
            os.close(2)
        pid = os.fork()
        if pid == 0:
            os._exit(99)  # 如继承 app 未被立即禁止，则用例失败
        _, status = os.waitpid(pid, 0)
        assert os.waitstatus_to_exitcode(status) == guard.FORK_EXIT_CODE
    finally:
        # 精确恢复父进程 fd，避免 Python 退出刷新 stderr 导致无关 exit 120。
        os.dup2(saved_stderr, 2)
        os.close(saved_stderr)
elif scenario == "xml_entities":
    from io import BytesIO
    import openpyxl.xml.functions as functions
    from defusedxml.common import DefusedXmlException
    samples = [
        b'<!DOCTYPE r [<!ENTITY x SYSTEM "http://127.0.0.1:9/no">]><r>&x;</r>',
        b'<!DOCTYPE r [<!ENTITY a "boom"><!ENTITY b "&a;&a;&a;">]><r>&b;</r>',
    ]
    for sample in samples:
        for parse in (functions.fromstring,
                      lambda data: list(functions.iterparse(BytesIO(data)))):
            try:
                parse(sample)
            except DefusedXmlException:
                pass
            else:
                raise AssertionError("entity sample accepted")
assert not network
print(json.dumps({"rejected": False, "effects": effects, "network": network,
                  "pid": os.getpid(), "scenario": scenario}))
'''


def _run_child(tmp_path, scenario, flag="True"):
    env = os.environ.copy()
    env.update(
        PYTHONDONTWRITEBYTECODE="1",
        PYTHON_DOTENV_DISABLED="1",
        OPENPYXL_DEFUSEDXML=flag,
        DB_TABLE_PREFIX="b5be2-",
        REDIS_DB_BASE="8",
        PORT="5020",
        MONGO_DB="campus_market_b5be2",
        CHROMA_COLLECTION_SUFFIX="b5be2",
        UPLOAD_DIR=str(tmp_path / "uploads"),
        VECTOR_RETRY_WORKER="0",
        ORDER_TIMEOUT_SWEEPER="0",
        MIGRATION_WINDOW="1",
        MYSQL_PASSWORD="test-unused",
        REDIS_PASSWORD="test-unused",
        MONGO_URI="mongodb://127.0.0.1:9/campus_market_b5be2",
        EMBEDDING_API_KEY="",
        EMBEDDING_BASE_URL="",
    )
    result = subprocess.run(
        [sys.executable, "-c", _CHILD, scenario, str(tmp_path)],
        cwd=_BACKEND, env=env, capture_output=True, text=True, timeout=30,
    )
    # 不把潜在第三方异常/配置全文放入 pytest 输出。
    assert result.returncode in (0, 23), f"child exit={result.returncode}"
    return result.returncode, json.loads(result.stdout.splitlines()[-1])


@pytest.mark.parametrize("flag", ["False", "false", "true", "1", "", "True "])
def test_factory_requires_exact_preinjected_flag(tmp_path, flag):
    code, payload = _run_child(tmp_path, "flag", flag)
    assert code == 23 and payload["rejected"] is True
    assert payload["reason"] == (
        "import runtime guard rejected: defusedxml_flag_must_be_literal_True"
    )
    assert payload["effects"] == [] and payload["network"] == []


@pytest.mark.parametrize(("scenario", "reason"), [
    ("missing_openpyxl", "xml_dependency_unavailable"),
    ("missing_defusedxml", "xml_dependency_unavailable"),
    ("early_unsafe_import", "defusedxml_inactive"),
    ("actual_config_disabled", "defusedxml_flag_must_be_literal_True"),
    ("unsafe_iterparse", "unsafe_iterparse"),
    ("unsafe_fromstring", "unsafe_fromstring"),
    ("lxml_unverified", "lxml_path_not_verified"),
    ("csv_initialization_failed", "csv_limit_initialization_failed"),
])
def test_factory_fails_closed_before_side_effects(tmp_path, scenario, reason):
    code, payload = _run_child(tmp_path, scenario)
    assert code == 23 and payload["rejected"] is True
    assert payload["reason"] == f"import runtime guard rejected: {reason}"
    assert payload["effects"] == [] and payload["network"] == []


def test_parser_check_rejects_uninitialized_process(tmp_path):
    code, payload = _run_child(tmp_path, "not_initialized")
    assert code == 23 and payload["rejected"] is True
    assert payload["effects"] == [] and payload["network"] == []


@pytest.mark.parametrize("scenario", [
    "normal", "csv_tampered", "csv_factory_tampered", "concurrent_idempotent",
    "csv_boundaries", "fork_prohibited", "fork_stderr_closed", "xml_entities",
    "concurrent_first_initialization",
])
def test_initialized_process_safety(tmp_path, scenario):
    code, payload = _run_child(tmp_path, scenario)
    assert code == 0 and payload["rejected"] is False
    assert payload["network"] == []
    assert "startup_tasks" in payload["effects"]


def test_each_fresh_worker_runs_real_factory_guard(app, tmp_path):
    # 父进程也已经经过 guard；正常 subprocess fresh exec 仍各自校验。
    from src.common.xlsx_guard import assert_import_runtime_ready

    assert_import_runtime_ready()
    first = _run_child(tmp_path / "first", "normal")
    second = _run_child(tmp_path / "second", "normal")
    assert first[0] == second[0] == 0
    assert first[1]["pid"] != second[1]["pid"]
    assert first[1]["effects"] == second[1]["effects"]
