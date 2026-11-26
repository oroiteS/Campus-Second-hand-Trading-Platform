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
import atexit
import csv
import json
import os
import sys
from pathlib import Path

def stop_gate_at_exit():
    module = sys.modules.get("src.common.socketio")
    if module is not None:
        module.gate.stop()
        if module.gate._reaper.is_alive() or module.gate._watchdog.is_alive():
            os._exit(71)  # atexit异常会被忽略；回收失败必须让父测试看到非零退出。

atexit.register(stop_gate_at_exit)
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


# B1：不预导入 app/socketio/router/services，观察器先于任何项目模块。
_ENTRY_CHILD = r'''
import importlib
import json
import os
import sys
import threading
from importlib.abc import Loader, MetaPathFinder
from importlib.machinery import PathFinder
from pathlib import Path

entry, scenario, temp = sys.argv[1:]
report = {"entry": entry, "scenario": scenario, "threads": [], "network": [],
          "guard_passed": False, "index_calls": 0, "run_calls": 0}
started_threads = []
original_start = threading.Thread.start

def observe_start(thread, *args, **kwargs):
    ready = False
    if report["guard_passed"]:
        sys.modules["src.common.xlsx_guard"].assert_import_runtime_ready()
        ready = True
    report["threads"].append({"name": thread.name, "guard_passed": ready})
    started_threads.append(thread)
    # 不能用 no-op 掩盖导入副作用；每次观察后均启动真实线程。
    return original_start(thread, *args, **kwargs)

threading.Thread.start = observe_start

def deny_network(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto",
                 "socket.sendmsg", "socket.bind"):
        report["network"].append(event)
        raise RuntimeError("network forbidden in entry test")

sys.addaudithook(deny_network)
assert not any(name == "src" or name.startswith("src.") for name in sys.modules)

if scenario.startswith("missing_"):
    missing = scenario.removeprefix("missing_")
    class BlockDependency(MetaPathFinder):
        def find_spec(self, fullname, path=None, target=None):
            if fullname == missing or fullname.startswith(missing + "."):
                raise ModuleNotFoundError("dependency blocked by entry test")
    sys.meta_path.insert(0, BlockDependency())
elif scenario == "early_unsafe_import":
    os.environ["OPENPYXL_DEFUSEDXML"] = "False"
    import openpyxl
    assert openpyxl.DEFUSEDXML is False
    os.environ["OPENPYXL_DEFUSEDXML"] = "True"

# 只加载无业务链的配置/guard，给真实默认配置设SQLite；不替换factory。
from src.config import Config
from src.common import xlsx_guard as guard
Config.SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
Config.SQLALCHEMY_ENGINE_OPTIONS = {}
assert Config.TESTING is False
assert Config.MIGRATION_WINDOW == 1
assert Config.VECTOR_RETRY_WORKER is False and Config.ORDER_TIMEOUT_SWEEPER is False
assert Config.DB_TABLE_PREFIX == "b5be2-" and Config.REDIS_DB_BASE == 8
assert Config.MONGO_DB == "campus_market_b5be2"
assert Config.CHROMA_COLLECTION_SUFFIX == "b5be2" and Config.PORT == 5020
assert Path(Config.UPLOAD_DIR).is_relative_to(Path(temp))
if scenario == "actual_config_disabled":
    assert os.environ["OPENPYXL_DEFUSEDXML"] == "True"
    Config.OPENPYXL_DEFUSEDXML = "False"

original_initialize = guard.initialize_import_runtime
def observe_initialize(config):
    # 此处收到的是工厂已加载的实际Flask配置，而非仅环境/Config类。
    from flask.config import Config as FlaskConfig
    assert isinstance(config, FlaskConfig)
    assert config["SQLALCHEMY_DATABASE_URI"] == "sqlite:///:memory:"
    assert config["DB_TABLE_PREFIX"] == "b5be2-" and config["REDIS_DB_BASE"] == 8
    report["actual_flag"] = config["OPENPYXL_DEFUSEDXML"]
    original_initialize(config)
    report["guard_passed"] = True

guard.initialize_import_runtime = observe_initialize

# 按真实导入时序执行整个业务模块，仅在其执行完后替换外部Mongo索引操作。
# 不提前import服务，避免缓存业务链遮蔽入口问题。
class IndexLoader(Loader):
    def __init__(self, original):
        self.original = original
    def create_module(self, spec):
        return self.original.create_module(spec)
    def exec_module(self, module):
        self.original.exec_module(module)
        def isolated_indexes():
            guard.assert_import_runtime_ready()
            report["index_calls"] += 1
            return True
        module.ensure_indexes = isolated_indexes

class IsolateIndexes(MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "src.services.events_subscribers":
            spec = PathFinder.find_spec(fullname, path)
            spec.loader = IndexLoader(spec.loader)
            return spec

sys.meta_path.insert(0, IsolateIndexes())
assert "src.app" not in sys.modules and "src.common.socketio" not in sys.modules
assert "src.router" not in sys.modules
assert not any(name.startswith("src.services") for name in sys.modules)

try:
    try:
        if entry == "factory":
            from src.app import create_app
            app = create_app()
        elif entry == "main":
            module = importlib.import_module("main")
            app = module.app
        else:
            # Flask自身应用发现机制：真正import main，或寻找并调用真实factory。
            from flask.cli import ScriptInfo
            path = "main" if entry == "cli_main" else "src.app:create_app"
            app = ScriptInfo(app_import_path=path).load_app()
        report["rejected"] = False
    except guard.ImportRuntimeError as error:
        report.update(rejected=True, reason=str(error))
    if not report["rejected"]:
        assert app.config["SQLALCHEMY_DATABASE_URI"] == "sqlite:///:memory:"
        assert app.extensions.get("single_instance_lock") is not None
        assert "/api/admin/schools" in {rule.rule for rule in app.url_map.iter_rules()}
        sio = sys.modules["src.common.socketio"].socketio
        assert sio.server.async_mode == "threading"
        assert all(thread.is_alive() for thread in started_threads)
        if entry == "main":
            # 不起监听服务：只替换最终run边界，检查入口仍传同一app及原参数。
            original_run = sio.run
            def observe_run(application, **kwargs):
                assert application is app
                assert kwargs == {"host": app.config["HOST"], "port": 5020,
                                  "debug": app.config["DEBUG"],
                                  "use_reloader": False,
                                  "allow_unsafe_werkzeug": True}
                report["run_calls"] += 1
            sio.run = observe_run
            try:
                module.main()
            finally:
                sio.run = original_run
finally:
    socket_module = sys.modules.get("src.common.socketio")
    if socket_module is not None:
        socket_module.gate.stop()  # 既有停止接口，不改生产生命周期
    for thread in started_threads:
        thread.join(timeout=2)
    report["threads_reclaimed"] = all(not thread.is_alive() for thread in started_threads)
    threading.Thread.start = original_start
    guard.initialize_import_runtime = original_initialize

print(json.dumps(report))
'''


@pytest.mark.parametrize("entry", ["factory", "main", "cli_main", "cli_factory"])
@pytest.mark.parametrize(("scenario", "reason"), [
    ("normal", None),
    ("actual_config_disabled", "defusedxml_flag_must_be_literal_True"),
    ("missing_openpyxl", "xml_dependency_unavailable"),
    ("missing_defusedxml", "xml_dependency_unavailable"),
    ("early_unsafe_import", "defusedxml_inactive"),
])
def test_entry_guard_precedes_real_threads(tmp_path, entry, scenario, reason):
    # 白名单环境，避免从本机/父测试进程继承真实凭据；不读取.env。
    env = {
        "PATH": os.defpath,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHON_DOTENV_DISABLED": "1",
        "OPENPYXL_DEFUSEDXML": "True",
        "FLASK_ENV": "production",
        "CORS_ORIGINS": "https://campus.example.test",
        "DB_TABLE_PREFIX": "b5be2-",
        "REDIS_DB_BASE": "8",
        "PORT": "5020",
        "MONGO_DB": "campus_market_b5be2",
        "MONGO_URI": "mongodb://127.0.0.1:9/campus_market_b5be2",
        "CHROMA_COLLECTION_SUFFIX": "b5be2",
        "MYSQL_HOST": "127.0.0.1", "MYSQL_PORT": "9",
        "MYSQL_PASSWORD": "test-unused",
        "REDIS_HOST": "127.0.0.1", "REDIS_PORT": "9",
        "REDIS_PASSWORD": "test-unused",
        "CHROMA_HOST": "127.0.0.1", "CHROMA_PORT": "9",
        "EMBEDDING_BASE_URL": "", "EMBEDDING_API_KEY": "",
        "EMBEDDING_LOCAL_BASE_URL": "http://127.0.0.1:9/v1",
        "SECRET_KEY": "entry-test-secret-0123456789abcdef-0123456789abcdef",
        "UPLOAD_DIR": str(tmp_path / "uploads"),
        "VECTOR_RETRY_WORKER": "0", "ORDER_TIMEOUT_SWEEPER": "0",
        "MIGRATION_WINDOW": "1",
    }
    result = subprocess.run(
        [sys.executable, "-c", _ENTRY_CHILD, entry, scenario, str(tmp_path)],
        cwd=_BACKEND, env=env, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, f"entry child exit={result.returncode}"
    report = json.loads(result.stdout.splitlines()[-1])
    assert report["network"] == [] and report["threads_reclaimed"] is True
    if reason is not None:
        assert report["rejected"] is True and report["guard_passed"] is False
        assert report["reason"] == f"import runtime guard rejected: {reason}"
        assert report["threads"] == []
        assert report["index_calls"] == report["run_calls"] == 0
    else:
        assert report["rejected"] is False and report["guard_passed"] is True
        assert report["actual_flag"] == "True"
        assert report["threads"] == [
            {"name": "gate-reaper", "guard_passed": True},
            {"name": "gate-watchdog", "guard_passed": True},
        ]
        assert report["index_calls"] == 1
        assert report["run_calls"] == (1 if entry == "main" else 0)


# 第 2 块：CSV 请求/文件/行与真实 SQLite SAVEPOINT 事务。
# 上方 45 个 guard 用例、子进程线程观察和回收保持原样。
def _csv_file(rows=None, *, raw=None, filename="schools.csv", bom=False):
    import csv
    from io import BytesIO, StringIO

    from werkzeug.datastructures import FileStorage

    if raw is None:
        output = StringIO(newline="")
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(["学校名称", "是否多校区", "校区名称"])
        writer.writerows(rows or [])
        raw = output.getvalue().encode("utf-8-sig" if bom else "utf-8")
    return FileStorage(stream=BytesIO(raw), filename=filename,
                       content_type="application/octet-stream", content_length=1)


@pytest.fixture()
def csv_db(db_create_all, user_factory):
    from src.model import User, db
    from src.services import school_import_service

    # 不改公共 conftest；在尚未写入的真实连接上启用并实查 FK。
    connection = db.session.connection()
    connection.exec_driver_sql("PRAGMA foreign_keys=ON")
    assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
    admin = user_factory(role="admin")
    return db.session.get(User, admin["id"]), school_import_service


class TestCSVImport:
    @pytest.fixture(autouse=True)
    def setup_csv(self, csv_db):
        from src.common.errors import ApiError, ErrorCode
        from src.model import AdminLog, Campus, School, db

        self.admin, self.service = csv_db
        self.db, self.School, self.Campus, self.Log = db, School, Campus, AdminLog
        self.ApiError, self.ErrorCode = ApiError, ErrorCode

    def assert_empty(self):
        # 清除 ORM 缓存再查数据库；不是只检查 session.new。
        self.db.session.expire_all()
        assert self.School.query.count() == 0
        assert self.Campus.query.count() == 0
        assert self.Log.query.count() == 0

    def assert_error(self, file, code):
        with pytest.raises(self.ApiError) as caught:
            self.service.import_schools(self.admin, file)
        assert caught.value.error.code == code
        assert caught.value.http_status == (500 if code == 9005 else 422)
        if code == 9001:
            assert set(caught.value.data) == {"fields"}
            assert set(caught.value.data["fields"]) == {"file"}
        else:
            assert caught.value.data is None
        self.assert_empty()
        return caught.value

    @pytest.mark.parametrize("bom", [False, True])
    def test_csv_schema_success_boolean_enumeration_and_log(self, bom, monkeypatch):
        flags = ["是", "true", "TrUe", "1", "否", "false", "FaLsE", "0", ""]
        rows = [[f"中文大学{i}", flag, "东区；西区;南区" if i < 4 else ""]
                for i, flag in enumerate(flags)]
        commits = []
        original_commit = self.db.session.commit

        def commit():
            self.db.session.flush()
            assert self.School.query.count() == 9 and self.Campus.query.count() == 12
            assert self.Log.query.count() == 1
            commits.append(True)
            original_commit()

        with monkeypatch.context() as patch:
            patch.setattr(self.db.session, "commit", commit)
            result = self.service.import_schools(self.admin, _csv_file(rows, bom=bom))
        assert result == {"total_rows": 9, "success_count": 9,
                          "failure_count": 0, "failures": []}
        assert commits == [True]
        self.db.session.expire_all()
        schools = self.School.query.order_by(self.School.id).all()
        assert [s.name for s in schools] == [r[0] for r in rows]
        assert [s.multi_campus for s in schools] == [True] * 4 + [False] * 5
        assert all(s.status == "enabled" for s in schools)
        assert {c.name for c in self.Campus.query.all()} == {"东区", "西区", "南区"}
        assert all(c.status == "enabled" for c in self.Campus.query.all())
        log = self.Log.query.one()
        assert (log.operator_id, log.target_type, log.target_id, log.target_label,
                log.action, log.reason) == (
            self.admin.id, "import", 0, "学校批量导入", "import_schools", "成功 9 / 失败 0")
        assert self.ErrorCode.IMPORT_PARSE_ERROR.value == (6001, 422, "导入文件无法解析")

    def test_csv_mixed_failures_physical_end_line_and_empty_records(self):
        raw = ('学校名称,是否多校区,校区名称\n\n,,\n  ,  , \n'
               '好大学,否,\n"坏\n大学",maybe,\n少列,否\n多列,否,,额外\n'
               '后续大学,是,北区；南区\n').encode()
        result = self.service.import_schools(self.admin, _csv_file(raw=raw))
        assert result == {
            "total_rows": 5, "success_count": 2, "failure_count": 3,
            "failures": [
                {"row": 7, "reason": "是否多校区取值非法"},
                {"row": 8, "reason": "列数必须为 3"},
                {"row": 9, "reason": "列数必须为 3"},
            ],
        }
        assert {s.name for s in self.School.query.all()} == {"好大学", "后续大学"}
        assert self.Log.query.one().reason == "成功 2 / 失败 3"

    def test_csv_row_validation_unicode_boundaries_and_plain_text(self):
        bad = [
            ["", "否", "主区"], ["　", "否", "主区"], ["学" * 51, "否", ""],
            ["布尔", "yes", ""], ["数字", "2", ""], ["中文", "真", ""],
            ["单校", "否", "主区"], ["无校区", "是", ""],
            ["前空段", "是", ";东区"], ["后空段", "是", "东区；"],
            ["中空段", "是", "东区; ;西区"], ["校区超长", "是", "区" * 65],
            ["重复校区", "是", "东区;东区"],
            [" " + "学" * 49 + " ", "否", ""], ["😀" * 51, "否", ""],
            ["校区原文65", "是", " " + "区" * 63 + " "],
            ["布尔不能trim", " true ", ""], ["布尔空白", " ", ""],
        ]
        names = ["学" * 50, "😀" * 50, "e\u0301" * 25, " " + "学" * 48 + " ",
                 '=SUM(1;2)', "+公式", "-公式", "@公式", "<script>文本</script>"]
        good = [[name, "否", ""] for name in names]
        raw_school = "  保留边空白大学　"
        raw_campus = " " + "区" * 62 + " "
        good += [[raw_school, "TRUE", raw_campus]]
        result = self.service.import_schools(self.admin, _csv_file(bad + good))
        assert result["total_rows"] == len(bad + good)
        assert result["failure_count"] == len(bad)
        assert result["success_count"] == len(good)
        assert [r["row"] for r in result["failures"]] == list(range(2, len(bad) + 2))
        assert {s.name for s in self.School.query.all()} == {*names, raw_school}
        assert self.Campus.query.one().name == raw_campus
        assert all(len(f["reason"]) < 80 for f in result["failures"])

    def test_csv_original_multiline_names_segments_and_database_comparison(self):
        existing = " 已存在 "
        self.db.session.add(self.School(name=existing))
        self.db.session.commit()
        # 当前SQLite BINARY对原始值比较，不擅自strip；MySQL规则留真实库验收。
        assert self.School.query.filter(self.School.name == "已存在").first() is None
        raw_school = " 多\n行学校 "
        result = self.service.import_schools(self.admin, _csv_file([
            [existing, "否", ""], ["已存在", "否", ""],
            [raw_school, "是", " 东\n区 ;西区 "],
            [raw_school, "否", ""], ["多\n行学校", "否", ""],
        ]))
        assert result == {"total_rows": 5, "success_count": 3, "failure_count": 2,
                          "failures": [{"row": 2, "reason": "学校名称已存在"},
                                       {"row": 8, "reason": "学校名称已存在"}]}
        assert {s.name for s in self.School.query.all()} == {
            existing, "已存在", raw_school, "多\n行学校",
        }
        school = self.School.query.filter_by(name=raw_school).one()
        assert {c.name for c in school.campuses} == {" 东\n区 ", "西区 "}
        assert self.Log.query.one().reason == "成功 3 / 失败 2"

    @pytest.mark.parametrize(("raw", "filename", "code"), [
        (b"ignored", None, 9001), (b"ignored", "", 9001),
        (b"ignored", "schools.xls", 9001), (b"ignored", "schools.csv.exe", 9001),
        (b"", "schools.csv", 6001), (b"\xef\xbb\xbf", "schools.csv", 6001),
        (b"wrong,header,columns\na,b,c\n", "schools.csv", 6001),
        ("学校名称,是否多校区,校区名称\n".encode(), "schools.csv", 6001),
        ("学校名称,是否多校区,校区名称\n\n,,\n , , \n".encode(), "schools.csv", 6001),
        ("学校名称,是否多校区,校区名称\n合法,否,\n".encode() + b"\xff", "schools.csv", 6001),
        ("学校名称,是否多校区,校区名称\n合法,否,\n\"未闭合,否,".encode(), "schools.csv", 6001),
        ("学校名称,是否多校区,校区名称\n合法,否,\n\"损坏\"x,否,".encode(), "schools.csv", 6001),
        ("学校名称 ,是否多校区,校区名称\n合法,否,\n".encode(), "schools.csv", 6001),
    ])
    def test_csv_request_and_whole_file_error_matrix(self, raw, filename, code):
        file = None if filename is None else _csv_file(raw=raw, filename=filename)
        self.assert_error(file, code)

    @pytest.mark.parametrize("count", [1000, 1001])
    def test_csv_data_row_limit_is_whole_file(self, count):
        rows = [[f"学校{i}", "否", ""] for i in range(count)]
        rows.insert(1, [])  # 空行不占1000数据行预算。
        if count == 1001:
            self.assert_error(_csv_file(rows), 6001)
        else:
            result = self.service.import_schools(self.admin, _csv_file(rows))
            assert result == {"total_rows": 1000, "success_count": 1000,
                              "failure_count": 0, "failures": []}
            assert self.School.query.count() == 1000
            assert self.Log.query.one().reason == "成功 1000 / 失败 0"

    @pytest.mark.parametrize("delta", [-1, 0, 1])
    def test_csv_actual_bounded_bytes_not_metadata_or_filename(self, delta):
        from io import BytesIO

        prefix = "学校名称,是否多校区,校区名称\n".encode()
        suffix = b",false,\nnormal,false,\n"
        size = self.service.MAX_FILE_BYTES + delta
        data = prefix + b"x" * (size - len(prefix) - len(suffix)) + suffix
        calls = []

        class ObservedStream(BytesIO):
            def read(self, count=-1):
                calls.append(count)
                return super().read(count)

        file = _csv_file(raw=b"", filename="../../untrusted.CSV")
        file.stream = ObservedStream(data)
        file.headers["Content-Length"] = "0"  # 即使谎报大小也仍按实际字节。
        if delta > 0:
            self.assert_error(file, 9001)
        else:
            result = self.service.import_schools(self.admin, file)
            assert result == {"total_rows": 2, "success_count": 1, "failure_count": 1,
                              "failures": [{"row": 2, "reason": "学校名称长度须为 1–50 字符"}]}
            assert self.School.query.one().name == "normal"
        assert calls == [2 * 1024 * 1024 + 1]

    @pytest.mark.parametrize("size", [131072, 131073])
    def test_csv_large_field_is_row_failure_and_never_changes_global_limit(self, size, monkeypatch):
        import csv

        original = csv.field_size_limit

        def read_only(*args):
            assert not args, "request must not set or restore csv limit"
            return original()

        with monkeypatch.context() as patch:
            patch.setattr(csv, "field_size_limit", read_only)
            result = self.service.import_schools(self.admin, _csv_file([
                ["x" * size, "否", ""], ["正常", "否", ""],
            ]))
        assert (result["success_count"], result["failure_count"]) == (1, 1)
        assert result["failures"][0]["row"] == 2
        assert original() == 2 * 1024 * 1024

    @pytest.mark.parametrize("cells", [9999, 10000, 10001])
    def test_csv_cell_budget_counts_header_and_empty_cells(self, cells):
        # 表头3 + 合法行3 + 全空的超宽记录；空行不计total但消耗资源预算。
        file = _csv_file([["正常", "否", ""], [""] * (cells - 6)])
        if cells > 10000:
            self.assert_error(file, 6001)
        else:
            assert self.service.import_schools(self.admin, file) == {
                "total_rows": 1, "success_count": 1, "failure_count": 0, "failures": [],
            }

    def test_csv_all_failures_still_one_log_but_empty_file_has_none(self):
        result = self.service.import_schools(self.admin, _csv_file([
            ["坏学校", "unknown", ""], ["坏学校二", "否", "不应有校区"],
        ]))
        assert result["total_rows"] == result["failure_count"] == 2
        assert result["success_count"] == 0
        assert self.School.query.count() == self.Campus.query.count() == 0
        assert self.Log.query.one().reason == "成功 0 / 失败 2"

    def test_csv_database_and_batch_duplicates_follow_actual_collation(self):
        self.db.session.add(self.School(name="Alpha", status="disabled"))
        self.db.session.commit()
        # 直接查询实际列作为判断依据，不能用Python casefold推测MySQL。
        case_equal = self.School.query.filter(self.School.name == "alpha").first() is not None
        assert case_equal is False  # 本测试真实SQLite默认BINARY；不冒称MySQL实测。
        result = self.service.import_schools(self.admin, _csv_file([
            ["Alpha", "否", ""], ["alpha", "否", ""],
            ["批内", "否", ""], ["批内", "否", ""], ["结束", "否", ""],
        ]))
        assert result == {"total_rows": 5, "success_count": 3, "failure_count": 2,
                          "failures": [{"row": 2, "reason": "学校名称已存在"},
                                       {"row": 5, "reason": "学校名称已存在"}]}
        assert self.School.query.count() == 4
        assert self.Log.query.one().reason == "成功 3 / 失败 2"

    def test_csv_real_unique_race_rolls_back_savepoint_and_continues(self):
        from sqlalchemy import event

        inserted = []

        def collide(mapper, connection, target):
            if target.name == "竞争":
                target.name = "已成功"

        def observed(mapper, connection, target):
            inserted.append(target.name)

        event.listen(self.School, "before_insert", collide)
        event.listen(self.School, "after_insert", observed)
        try:
            result = self.service.import_schools(self.admin, _csv_file([
                ["已成功", "是", "东区"], ["竞争", "是", "西区"], ["后续", "否", ""],
            ]))
        finally:
            event.remove(self.School, "before_insert", collide)
            event.remove(self.School, "after_insert", observed)
        assert result == {"total_rows": 3, "success_count": 2, "failure_count": 1,
                          "failures": [{"row": 3, "reason": "学校名称已存在"}]}
        assert inserted == ["已成功", "后续"]
        assert {s.name for s in self.School.query.all()} == {"已成功", "后续"}
        assert self.Campus.query.one().name == "东区"

    @pytest.mark.parametrize("fault", [
        "foreign_key", "other_unique", "unknown", "log_fk", "log_runtime",
        "before_commit", "api_error",
    ])
    def test_csv_real_savepoints_outer_transaction_atomic_on_failure(self, fault, monkeypatch):
        from sqlalchemy import event

        engine = self.db.engine
        statements = []
        original_log = self.service.admin_log_service.record_admin_log
        original_insert = self.service._insert_school
        original_commit = self.db.session.commit
        expected = self.ApiError(self.ErrorCode.VALIDATION_ERROR,
                                 data={"fields": {"file": "受控失败"}})

        def observe(conn, cursor, statement, params, context, many):
            statements.append(statement)

        def campus_fault(mapper, connection, target):
            school = connection.execute(self.db.select(self.School.name).where(
                self.School.id == target.school_id)).scalar()
            if fault == "foreign_key" and school == "第二":
                target.school_id = 999999

        def school_fault(mapper, connection, target):
            if fault == "other_unique" and target.name == "第二":
                target.id = connection.execute(self.db.select(self.School.id)).scalar()

        def log_fault(mapper, connection, target):
            if fault == "log_fk":
                target.operator_id = 999999

        def insert(name, multi, campuses):
            original_insert(name, multi, campuses)
            if name == "第二" and fault in {"unknown", "api_error"}:
                raise expected if fault == "api_error" else RuntimeError("private path /secret")

        def log(*args, **kwargs):
            value = original_log(*args, **kwargs)
            if fault == "log_runtime":
                self.db.session.flush()  # 日志已真实INSERT，仍须随学校撤回。
                raise RuntimeError("private log failure")
            return value

        def commit():
            if fault == "before_commit":
                self.db.session.flush()  # 不假装commit后能撤回：故障在提交前。
                raise RuntimeError("before driver commit")
            return original_commit()

        listeners = [(engine, "after_cursor_execute", observe),
                     (self.Campus, "before_insert", campus_fault),
                     (self.School, "before_insert", school_fault),
                     (self.Log, "before_insert", log_fault)]
        for target, name, callback in listeners:
            event.listen(target, name, callback)
        try:
            with monkeypatch.context() as patch:
                patch.setattr(self.service, "_insert_school", insert)
                patch.setattr(self.service.admin_log_service, "record_admin_log", log)
                patch.setattr(self.db.session, "commit", commit)
                with pytest.raises(self.ApiError) as caught:
                    self.service.import_schools(self.admin, _csv_file([
                        ["第一", "是", "东区"], ["第二", "是", "西区"], ["第三", "否", ""],
                    ]))
            if fault == "api_error":
                assert caught.value is expected
            else:
                assert caught.value.error.code == 9005
                assert caught.value.message == self.ErrorCode.INTERNAL_ERROR.message
                assert caught.value.data is None
        finally:
            for target, name, callback in reversed(listeners):
                event.remove(target, name, callback)
        assert any(s == "BEGIN" for s in statements)  # 真实外事务，不skip legacy SQLite。
        releases = [s for s in statements if s.startswith("RELEASE SAVEPOINT")]
        assert len(releases) >= (3 if fault.startswith("log_") or fault == "before_commit" else 1)
        assert any(s.startswith("INSERT INTO") for s in statements)
        self.assert_empty()
        assert self.db.session.get(type(self.admin), self.admin.id) is not None

    @pytest.mark.parametrize("number", [1213, 1205, 1062, 2013])
    def test_csv_operational_error_rollback_and_busy_propagation(self, number, monkeypatch):
        from sqlalchemy.exc import OperationalError

        injected = OperationalError("test", {}, Exception(number, "injected"))
        original = self.service._insert_school

        def insert(name, multi, campuses):
            original(name, multi, campuses)
            if name == "第二":
                raise injected  # 明确发生在commit前；不模拟提交中2013结果确定。

        with monkeypatch.context() as patch:
            patch.setattr(self.service, "_insert_school", insert)
            error_type = OperationalError if number in {1213, 1205} else self.ApiError
            with pytest.raises(error_type) as caught:
                self.service.import_schools(self.admin, _csv_file([
                    ["第一", "是", "校区"], ["第二", "否", ""],
                ]))
        if number in {1213, 1205}:
            assert caught.value is injected
        else:
            assert caught.value.error.code == 9005
        self.assert_empty()

    @pytest.mark.parametrize("target_key", [True, False])
    def test_csv_injected_mysql_shape_after_real_insert(self, target_key):
        from pymysql.err import IntegrityError as MySQLIntegrityError
        from sqlalchemy import event
        from sqlalchemy.exc import IntegrityError

        inserted = []
        key = f"{self.School.__tablename__}.name" if target_key else "users.email"

        def fault(mapper, connection, target):
            inserted.append(target.name)
            if target.name == "竞争":
                # SQL已经真实执行；注入仅模拟驱动异常形态，不是MySQL实测。
                raise IntegrityError("injected after INSERT", {}, MySQLIntegrityError(
                    1062, f"Duplicate entry 'a, for key 'name', b' for key '{key}'"))

        event.listen(self.School, "after_insert", fault)
        try:
            file = _csv_file([["第一", "是", "东区"], ["竞争", "否", ""], ["后续", "否", ""]])
            if target_key:
                result = self.service.import_schools(self.admin, file)
                assert result == {"total_rows": 3, "success_count": 2, "failure_count": 1,
                                  "failures": [{"row": 3, "reason": "学校名称已存在"}]}
                assert {s.name for s in self.School.query.all()} == {"第一", "后续"}
                assert inserted == ["第一", "竞争", "后续"]
            else:
                self.assert_error(file, 9005)
                assert inserted == ["第一", "竞争"]
        finally:
            event.remove(self.School, "after_insert", fault)

    def test_csv_existing_outer_transaction_is_not_begun_twice(self):
        connection = self.db.session.connection()
        connection.exec_driver_sql("BEGIN")
        assert connection.connection.driver_connection.in_transaction is True
        result = self.service.import_schools(self.admin, _csv_file([["正常", "否", ""]]))
        assert result["success_count"] == 1
        assert self.School.query.count() == self.Log.query.count() == 1

    def test_xlsx_corrupt_bytes_rejected_6001(self):
        # 主agent裁决B：替换 CSV 阶段占位用例（原 test_csv_xlsx_boundary_
        # is_explicitly_undelivered，1:1）——XLSX 已交付，非 zip 字节属
        # 冻结矩阵「后缀合法但损坏 → 文件级 6001」，不 skip 不弱化。
        self.assert_error(
            _csv_file(raw=b"not a workbook", filename="a.xlsx"), 6001)


@pytest.mark.parametrize("prefix", ["", "b5be2-", "int5-"])
def test_csv_exact_integrity_error_samples(prefix, monkeypatch):
    import sqlite3

    from sqlalchemy.exc import IntegrityError

    from src.services import school_import_service as service

    table = prefix + "schools"
    cases = [
        (Exception(1062, "Duplicate entry 'value' for key 'name'"), True),
        (Exception(1062, f"Duplicate entry 'value' for key '{table}.name'"), True),
        (Exception(1062, "Duplicate entry 'a', 'for key 'fake.name', comma' "
                   f"for key '{table}.name'"), True),
        (Exception(1062, "Duplicate entry 'a' for key 'name'" + " for key 'other'"), False),
        (Exception(1062, "Duplicate entry 'a, for key 'name', b' for key 'other'"), False),
        (Exception(1062, "Duplicate entry 'value' for key 'users.name'"), False),
        (Exception(1062, "Duplicate entry 'value' for key 'different-schools.name'"), False),
        (Exception(1062, "Duplicate entry 'value' for key 'name' trailing"), False),
        (Exception(1062, "for key 'name'"), False),
        (Exception("1062", "Duplicate entry 'value' for key 'name'"), False),
        (Exception(1452, "Duplicate entry 'value' for key 'name'"), False),
        (sqlite3.IntegrityError(f"UNIQUE constraint failed: {table}.name"), True),
        (sqlite3.IntegrityError(f"UNIQUE constraint failed: {table}.name, {table}.id"), False),
        (sqlite3.IntegrityError(f"UNIQUE constraint failed: {table}.id"), False),
        (sqlite3.IntegrityError("UNIQUE constraint failed: users.name"), False),
        (sqlite3.IntegrityError(f"prefix UNIQUE constraint failed: {table}.name"), False),
        (sqlite3.IntegrityError("FOREIGN KEY constraint failed"), False),
    ]
    # 只替换解析所用的运行时表名；不改metadata/真实库、不冒称MySQL实测。
    with monkeypatch.context() as patch:
        patch.setattr(service.School, "__tablename__", table)
        for orig, expected in cases:
            assert service._is_school_name_conflict(IntegrityError("sample", {}, orig)) is expected


def test_csv_runtime_tamper_stops_service_without_repair(tmp_path):
    code = r'''
import csv
from io import BytesIO
from werkzeug.datastructures import FileStorage
from src.common import xlsx_guard as guard
from src.services.school_import_service import import_schools
guard.initialize_import_runtime({"OPENPYXL_DEFUSEDXML": "True"})
csv.field_size_limit(128)
try:
    import_schools(None, FileStorage(stream=BytesIO(b"header"), filename="a.csv"))
except guard.ImportRuntimeError:
    assert csv.field_size_limit() == 128
else:
    raise AssertionError("runtime tamper became a content error or success")
'''
    result = subprocess.run([sys.executable, "-c", code], cwd=_BACKEND,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, f"tamper child exit={result.returncode}"


def test_csv_concurrent_imports_never_mutate_parser_global(app, tmp_path, monkeypatch):
    import csv
    from concurrent.futures import ThreadPoolExecutor

    from flask import Flask

    from src.model import AdminLog, School, User, db
    from src.services.school_import_service import import_schools

    # 每线程独立SQLite库（不声称SQLite并发写锁等同MySQL）；检验共享CSV
    # 解析器在并发完整服务调用期间无setter，计数/真实写入/日志各自一致。
    applications = []
    for index in range(2):
        application = Flask(f"csv-concurrent-{index}")
        application.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{tmp_path}/{index}.sqlite"
        db.init_app(application)
        with application.app_context():
            db.session.connection().exec_driver_sql("PRAGMA foreign_keys=ON")
            assert db.session.connection().exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
            db.create_all()
            db.session.add(User(username="admin", student_no="admin", email="admin@example.test",
                                nickname="管理", display_name="管理", password_hash="unused",
                                role="admin", auth_status="unverified", status="active"))
            db.session.commit()
        applications.append(application)

    def run(application):
        with application.app_context():
            admin = User.query.one()
            result = import_schools(admin, _csv_file([
                ["x" * 131073, "否", ""], ["并发中文学校", "是", "东区;西区"],
            ]))
            assert School.query.one().name == "并发中文学校"
            assert AdminLog.query.one().reason == "成功 1 / 失败 1"
            return result

    original = csv.field_size_limit

    def read_only(*args):
        assert not args, "concurrent request mutated csv limit"
        return original()

    try:
        with monkeypatch.context() as patch:
            patch.setattr(csv, "field_size_limit", read_only)
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(run, applications))
        assert results == [{"total_rows": 2, "success_count": 1, "failure_count": 1,
                            "failures": [{"row": 2, "reason": "学校名称长度须为 1–50 字符"}]}] * 2
        assert original() == 2 * 1024 * 1024
    finally:
        for application in applications:
            with application.app_context():
                db.session.remove()
                db.engine.dispose()


# 第 3 块：XLSX reader——ZIP 资源闸前置 + 与 CSV 同构的行校验路径。
# 除主agent裁决的唯一 1:1 占位替换（test_xlsx_corrupt_bytes_rejected_6001）
# 外，本文件相对 CSV 交付基线纯追加。用例全部以 zipfile/openpyxl 现场构造
# 字节包，无手工文件依赖；运行环境必须 OPENPYXL_DEFUSEDXML=True（见正控）。
_MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_OFFICE_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_SENTINEL_SHARED = ["学校名称", "是否多校区", "校区名称", "哨兵大学", "否"]
_HAND_PROLOG = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
_HAND_HEADER_ROW = ('<row r="1"><c r="A1" t="s"><v>0</v></c>'
                    '<c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c></row>')


def _xlsx_bytes(rows=None, *, header=("学校名称", "是否多校区", "校区名称")):
    from io import BytesIO

    import openpyxl

    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(list(header))
    for row in rows or []:
        sheet.append(list(row))
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _xlsx_file(raw, filename="schools.xlsx"):
    from io import BytesIO

    from werkzeug.datastructures import FileStorage

    return FileStorage(stream=BytesIO(raw), filename=filename,
                       content_type="application/octet-stream", content_length=1)


def _hand_parts(shared, sheet_xml, shared_xml=None):
    """「除注明注入外完全有效」的手工 xlsx 部件表（共享字符串索引 s0..s4）。"""
    content_types = (
        _HAND_PROLOG
        + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        + '<Default Extension="rels" ContentType='
        + '"application/vnd.openxmlformats-package.relationships+xml"/>'
        + '<Default Extension="xml" ContentType="application/xml"/>'
        + '<Override PartName="/xl/workbook.xml" ContentType='
        + '"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        + '<Override PartName="/xl/worksheets/sheet1.xml" ContentType='
        + '"application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        + '<Override PartName="/xl/sharedStrings.xml" ContentType='
        + '"application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
        + "</Types>")
    root_rels = (
        _HAND_PROLOG + f'<Relationships xmlns="{_REL_NS}">'
        + f'<Relationship Id="rId1" Type="{_OFFICE_NS}/officeDocument" '
        + 'Target="xl/workbook.xml"/></Relationships>')
    workbook_xml = (
        _HAND_PROLOG + f'<workbook xmlns="{_MAIN_NS}" xmlns:r="{_OFFICE_NS}">'
        + '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>')
    workbook_rels = (
        _HAND_PROLOG + f'<Relationships xmlns="{_REL_NS}">'
        + f'<Relationship Id="rId1" Type="{_OFFICE_NS}/worksheet" '
        + 'Target="worksheets/sheet1.xml"/>'
        + f'<Relationship Id="rId2" Type="{_OFFICE_NS}/sharedStrings" '
        + 'Target="sharedStrings.xml"/></Relationships>')
    if shared_xml is None:
        shared_xml = (
            _HAND_PROLOG + f'<sst xmlns="{_MAIN_NS}" count="{len(shared)}" '
            + f'uniqueCount="{len(shared)}">'
            + "".join(f"<si><t>{text}</t></si>" for text in shared) + "</sst>")
    return [("[Content_Types].xml", content_types), ("_rels/.rels", root_rels),
            ("xl/workbook.xml", workbook_xml),
            ("xl/_rels/workbook.xml.rels", workbook_rels),
            ("xl/sharedStrings.xml", shared_xml),
            ("xl/worksheets/sheet1.xml", sheet_xml)]


def _handbuilt_xlsx(*, shared, sheet_xml, extra=None, shared_xml=None):
    import zipfile
    from io import BytesIO

    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in _hand_parts(shared, sheet_xml, shared_xml):
            archive.writestr(name, text)
        for name, blob in (extra or {}).items():
            archive.writestr(name, blob)
    return buffer.getvalue()


def _hand_sheet_xml(data_rows=((3, 4),)):
    """共享字符串版有效工作表：表头引用 s0/s1/s2；数据行给 A/B 列索引。"""
    rows = [_HAND_HEADER_ROW]
    for offset, indices in enumerate(data_rows, start=2):
        rendered = "".join(f'<c r="{column}{offset}" t="s"><v>{index}</v></c>'
                           for column, index in zip("ABC", indices, strict=False))
        rows.append(f'<row r="{offset}">{rendered}</row>')
    return (_HAND_PROLOG + f'<worksheet xmlns="{_MAIN_NS}">'
            + f'<dimension ref="A1:C{1 + len(data_rows)}"/>'
            + '<sheetData>' + "".join(rows) + "</sheetData></worksheet>")


def _entity_xlsx(kind, *, with_entity):
    """XXE/实体爆炸样本与「除实体外逐字节同构」的无实体对照组。"""
    if kind in ("xxe_sheet", "billion_laughs"):
        if not with_entity:
            doctype, text = "", "哨兵大学"
        elif kind == "xxe_sheet":
            doctype = ('<!DOCTYPE worksheet [<!ENTITY xxe SYSTEM '
                       '"http://127.0.0.1:9/xxe-probe">]>')
            text = "&xxe;"
        else:
            declarations = ['<!ENTITY e0 "AAAAAAAAAA">']
            for level in range(1, 9):
                declarations.append(f'<!ENTITY e{level} "{"&e{level - 1};"*10}>')
            doctype = "<!DOCTYPE worksheet [" + "".join(declarations) + "]>"
            text = "&e8;"
        sheet = (_HAND_PROLOG + doctype + f'<worksheet xmlns="{_MAIN_NS}">'
                 + '<dimension ref="A1:C2"/><sheetData>' + _HAND_HEADER_ROW
                 + '<row r="2"><c r="A2" t="inlineStr"><is><t>' + text
                 + "</t></is></c>" + '<c r="B2" t="s"><v>4</v></c></row>'
                 + "</sheetData></worksheet>")
        return _handbuilt_xlsx(shared=_SENTINEL_SHARED, sheet_xml=sheet)
    if with_entity:
        doctype = ('<!DOCTYPE sst [<!ENTITY xxe SYSTEM '
                   '"http://127.0.0.1:9/xxe-probe">]>')
        name_text = "&xxe;"
    else:
        doctype, name_text = "", "哨兵大学"
    shared_xml = (
        _HAND_PROLOG + doctype
        + f'<sst xmlns="{_MAIN_NS}" count="5" uniqueCount="5">'
        + "<si><t>学校名称</t></si><si><t>是否多校区</t></si>"
        + "<si><t>校区名称</t></si>"
        + f"<si><t>{name_text}</t></si><si><t>否</t></si></sst>")
    return _handbuilt_xlsx(shared=_SENTINEL_SHARED, sheet_xml=_hand_sheet_xml(),
                           shared_xml=shared_xml)


def _forbid_network(monkeypatch):
    """请求路径网络屏蔽：解析期间任何 socket/连接/DNS 调用即断言失败。"""
    import socket

    def banned(*args, **kwargs):
        raise AssertionError("xlsx 解析期间出现网络调用")

    for name in ("create_connection", "getaddrinfo", "socket"):
        monkeypatch.setattr(socket, name, banned)


def test_xlsx_runtime_positive_control():
    """正控：回归命令已注入 OPENPYXL_DEFUSEDXML=True，defusedxml 真实生效。"""
    import defusedxml.ElementTree
    import openpyxl
    import openpyxl.xml.functions as functions

    assert openpyxl.DEFUSEDXML is True
    assert functions.iterparse is defusedxml.ElementTree.iterparse
    assert functions.fromstring is defusedxml.ElementTree.fromstring
    assert openpyxl.LXML is False and functions.LXML is False


class TestXLSXImport:
    @pytest.fixture(autouse=True)
    def setup_xlsx(self, csv_db):
        from src.common.errors import ApiError, ErrorCode
        from src.model import AdminLog, Campus, School, db

        self.admin, self.service = csv_db
        self.db, self.School, self.Campus, self.Log = db, School, Campus, AdminLog
        self.ApiError, self.ErrorCode = ApiError, ErrorCode

    def assert_empty(self):
        # 清除 ORM 缓存再查数据库；不是只检查 session.new。
        self.db.session.expire_all()
        assert self.School.query.count() == 0
        assert self.Campus.query.count() == 0
        assert self.Log.query.count() == 0

    def assert_error(self, file, code):
        with pytest.raises(self.ApiError) as caught:
            self.service.import_schools(self.admin, file)
        assert caught.value.error.code == code
        assert caught.value.http_status == (500 if code == 9005 else 422)
        self.assert_empty()
        return caught.value

    def assert_control_imports(self):
        """哨兵对照：无注入的手工有效包可导入，证明负测 6001 归因于注入本身。"""
        assert self.service.import_schools(
            self.admin, _xlsx_file(_handbuilt_xlsx(
                shared=_SENTINEL_SHARED, sheet_xml=_hand_sheet_xml()))
        ) == {"total_rows": 1, "success_count": 1, "failure_count": 0, "failures": []}
        self.db.session.expire_all()
        assert self.School.query.one().name == "哨兵大学"

    def test_xlsx_success_boolean_enumeration_chinese_roundtrip_and_log(self):
        flags = ["是", "true", "TrUe", "1", "否", "false", "FaLsE", "0", ""]
        rows = [[f"中文大学{i}", flag, "东区；西区;南区" if i < 4 else ""]
                for i, flag in enumerate(flags)]
        result = self.service.import_schools(self.admin, _xlsx_file(_xlsx_bytes(rows)))
        assert result == {"total_rows": 9, "success_count": 9,
                          "failure_count": 0, "failures": []}
        self.db.session.expire_all()
        schools = self.School.query.order_by(self.School.id).all()
        assert [s.name for s in schools] == [r[0] for r in rows]  # 中文读回不乱码
        assert [s.multi_campus for s in schools] == [True] * 4 + [False] * 5
        assert {c.name for c in self.Campus.query.all()} == {"东区", "西区", "南区"}
        assert (self.Log.query.one().target_type, self.Log.query.one().target_id,
                self.Log.query.one().target_label, self.Log.query.one().action,
                self.Log.query.one().reason) == (
            "import", 0, "学校批量导入", "import_schools", "成功 9 / 失败 0")

    def test_xlsx_failures_use_physical_sheet_rows_and_blank_rows_skip(self):
        from io import BytesIO

        import openpyxl

        workbook = openpyxl.Workbook()
        sheet = workbook.active
        for column, text in zip("ABC", ("学校名称", "是否多校区", "校区名称"),
                                strict=False):
            sheet[f"{column}1"] = text
        sheet["A2"], sheet["B2"], sheet["C2"] = "好大学", "是", "东区；西区"
        sheet["A4"], sheet["B4"], sheet["C4"] = "布尔坏", "maybe", ""  # 物理第3行留空
        sheet["A5"], sheet["B5"], sheet["C5"] = "学" * 51, "否", ""
        sheet["A6"], sheet["B6"], sheet["C6"] = "尾大学", "否", ""
        buffer = BytesIO()
        workbook.save(buffer)
        result = self.service.import_schools(self.admin, _xlsx_file(buffer.getvalue()))
        assert result == {
            "total_rows": 4, "success_count": 2, "failure_count": 2,
            "failures": [
                {"row": 4, "reason": "是否多校区取值非法"},
                {"row": 5, "reason": "学校名称长度须为 1–50 字符"},
            ],
        }
        self.db.session.expire_all()
        assert {s.name for s in self.School.query.all()} == {"好大学", "尾大学"}
        assert self.Campus.query.count() == 2
        assert self.Log.query.one().reason == "成功 2 / 失败 2"

    def test_xlsx_leading_sparse_rows_keep_physical_numbering(self):
        from io import BytesIO

        import openpyxl

        workbook = openpyxl.Workbook()
        sheet = workbook.active
        for column, text in zip("ABC", ("学校名称", "是否多校区", "校区名称"),
                                strict=False):
            sheet[f"{column}1"] = text
        sheet["A4"], sheet["B4"], sheet["C4"] = "学" * 51, "否", ""  # 物理行2/3未写入
        sheet["A5"], sheet["B5"], sheet["C5"] = "😀大学", "否", ""
        buffer = BytesIO()
        workbook.save(buffer)
        result = self.service.import_schools(self.admin, _xlsx_file(buffer.getvalue()))
        assert result == {
            "total_rows": 2, "success_count": 1, "failure_count": 1,
            "failures": [{"row": 4, "reason": "学校名称长度须为 1–50 字符"}],
        }
        self.db.session.expire_all()
        assert self.School.query.one().name == "😀大学"  # emoji 读回不乱码

    @pytest.mark.parametrize("count", [1000, 1001])
    def test_xlsx_data_row_limit_is_whole_file(self, count):
        rows = [[f"学校{i}", "否", ""] for i in range(count)]
        if count == 1001:
            self.assert_error(_xlsx_file(_xlsx_bytes(rows)), 6001)
        else:
            result = self.service.import_schools(
                self.admin, _xlsx_file(_xlsx_bytes(rows)))
            assert result == {"total_rows": 1000, "success_count": 1000,
                              "failure_count": 0, "failures": []}
            self.db.session.expire_all()
            assert self.School.query.count() == 1000
            assert self.Log.query.one().reason == "成功 1000 / 失败 0"

    def test_xlsx_blank_wide_row_consumes_cell_budget(self):
        from openpyxl.utils import get_column_letter

        # 无 dimension 部件 → 读取端不补宽；单个全空行 10001 个空单元格，
        # 空行不计 total_rows 但仍计入单元格预算 → 与 CSV 同一 10000 预算闸。
        cells = "".join(f'<c r="{get_column_letter(column)}2"/>'
                        for column in range(1, 10002))
        sheet = (_HAND_PROLOG + f'<worksheet xmlns="{_MAIN_NS}"><sheetData>'
                 + _HAND_HEADER_ROW + f'<row r="2">{cells}</row>'
                 + "</sheetData></worksheet>")
        raw = _handbuilt_xlsx(shared=_SENTINEL_SHARED, sheet_xml=sheet)
        assert len(raw) < self.service.MAX_FILE_BYTES  # 未触发请求级 2MiB 闸
        self.assert_error(_xlsx_file(raw), 6001)
        self.assert_control_imports()

    @pytest.mark.parametrize(("header", "rows"), [
        (("错误列", "是否多校区", "校区名称"), [["大学", "否", ""]]),
        (("学校名称", "是否多校区", "校区名称"), None),
    ])
    def test_xlsx_wrong_header_and_empty_data_are_file_level(self, header, rows):
        self.assert_error(_xlsx_file(_xlsx_bytes(rows, header=header)), 6001)

    @pytest.mark.parametrize("corruption", ["truncated", "deflate_flipped"])
    def test_xlsx_corrupted_archive_variants_rejected(self, corruption):
        raw = _handbuilt_xlsx(shared=_SENTINEL_SHARED, sheet_xml=_hand_sheet_xml())
        if corruption == "truncated":
            damaged = raw[:-40]  # 截掉 EOCD，结构级损坏
        else:
            mutable = bytearray(raw)
            middle = len(mutable) // 2
            mutable[middle:middle + 32] = b"\xff" * 32  # 打断压缩流/中央目录
            damaged = bytes(mutable)
        self.assert_error(_xlsx_file(damaged), 6001)

    def test_xlsx_encrypted_member_rejected_and_clean_twin_imports(self):
        import zipfile
        from io import BytesIO

        # CPython writestr 会重置 flag_bits（_open_to_write 置 0x00），加密
        # 形态只能写后补旗标：加密成员固定末位写入，局部头 +6、中央目录
        # +8 分别置位，与真实加密包读取端所见一致。
        buffer = BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, text in _hand_parts(_SENTINEL_SHARED, _hand_sheet_xml()):
                archive.writestr(name, text)
            archive.writestr("xl/encrypted.bin", b"password-protected")
        raw = bytearray(buffer.getvalue())
        raw[raw.rfind(b"PK\x03\x04") + 6] |= 0x1
        raw[raw.rfind(b"PK\x01\x02") + 8] |= 0x1
        damaged = bytes(raw)
        assert len(damaged) < self.service.MAX_FILE_BYTES
        self.assert_error(_xlsx_file(damaged), 6001)
        self.assert_control_imports()

    def test_xlsx_zip_member_count_gate(self):
        extras = {f"xl/extra/filler{index:02d}.bin": "<x/>" for index in range(48)}
        raw = _handbuilt_xlsx(shared=_SENTINEL_SHARED, sheet_xml=_hand_sheet_xml(),
                              extra=extras)
        assert len(raw) < self.service.MAX_FILE_BYTES
        self.assert_error(_xlsx_file(raw), 6001)  # 6 有效部件 + 48 填充 = 54 > 50
        self.assert_control_imports()

    def test_xlsx_zip_single_member_size_gate(self):
        extras = {"xl/extra/huge.bin": b"\x00" * (20 * 1024 * 1024 + 1)}
        raw = _handbuilt_xlsx(shared=_SENTINEL_SHARED, sheet_xml=_hand_sheet_xml(),
                              extra=extras)
        assert len(raw) < self.service.MAX_FILE_BYTES  # 高压缩，远低于请求级 2MiB
        self.assert_error(_xlsx_file(raw), 6001)  # 单成员实际解压 20MiB+1
        self.assert_control_imports()

    def test_xlsx_zip_total_size_gate(self):
        # 前两个填充用「随机 16KiB 块×1280」：重复周期小于 deflate 32KiB
        # 窗口（32768 恰等窗宽时 zlib 无法回引，ratio=1），压缩比 ~60
        # （<200，不触发比例闸）且压缩后 ~350KiB/个（总和 <2MiB，不触发
        # 请求级 9001）；第三个用零填充，累计解压在读取途中越过 50MiB
        # → 中断读取 → 6001。
        stretch = os.urandom(16 * 1024) * 1280  # 恰 20MiB
        extras = {
            "xl/extra/one.bin": stretch,
            "xl/extra/two.bin": stretch,
            "xl/extra/three.bin": b"\x00" * (10 * 1024 * 1024 + 64 * 1024),
        }
        raw = _handbuilt_xlsx(shared=_SENTINEL_SHARED, sheet_xml=_hand_sheet_xml(),
                              extra=extras)
        assert len(raw) < self.service.MAX_FILE_BYTES
        self.assert_error(_xlsx_file(raw), 6001)  # 20MiB+20MiB+10.0625MiB > 50MiB
        self.assert_control_imports()

    def test_xlsx_zip_ratio_gate(self):
        extras = {"xl/extra/bomb.bin": b"\x00" * (8 * 1024 * 1024)}
        raw = _handbuilt_xlsx(shared=_SENTINEL_SHARED, sheet_xml=_hand_sheet_xml(),
                              extra=extras)
        assert len(raw) < self.service.MAX_FILE_BYTES
        self.assert_error(_xlsx_file(raw), 6001)  # 8MiB/压缩后 ~8KiB ≈ 比例 1000 ≥ 200
        self.assert_control_imports()

    def test_xlsx_giant_shared_strings_rejected(self):
        giant = _SENTINEL_SHARED + ["A" * (20 * 1024 * 1024 + 1)]
        raw = _handbuilt_xlsx(shared=giant, sheet_xml=_hand_sheet_xml())
        assert len(raw) < self.service.MAX_FILE_BYTES
        self.assert_error(_xlsx_file(raw), 6001)  # sharedStrings 单成员解压 >20MiB
        self.assert_control_imports()

    @pytest.mark.parametrize("kind", ["xxe_sheet", "xxe_sharedstrings", "billion_laughs"])
    def test_xlsx_entity_attacks_rejected_without_network(self, kind, monkeypatch):
        _forbid_network(monkeypatch)
        self.assert_error(_xlsx_file(_entity_xlsx(kind, with_entity=True)), 6001)
        # 对照：同包去掉实体后可导入 → 6001 归因于实体防护而非结构损坏。
        assert self.service.import_schools(
            self.admin, _xlsx_file(_entity_xlsx(kind, with_entity=False))
        ) == {"total_rows": 1, "success_count": 1, "failure_count": 0, "failures": []}
        self.db.session.expire_all()
        assert self.School.query.one().name == "哨兵大学"


class TestImportEndpointHTTP:
    """第 4 块：import 端点 HTTP 级接线（9001/6001 映射、越权、日志在册）。"""

    @pytest.fixture()
    def http(self, client, db_create_all, user_factory, make_auth_header):
        admin = user_factory(role="admin")
        student = user_factory()
        return client, make_auth_header(admin["id"]), make_auth_header(student["id"])

    @staticmethod
    def _post(client, headers=None, *, raw=b"", filename=None):
        from io import BytesIO

        data = {"file": (BytesIO(raw), filename)} if filename is not None else {}
        return client.post("/api/admin/schools/import", headers=headers or {},
                           data=data, content_type="multipart/form-data")

    @staticmethod
    def _assert_db_clear():
        from src.model import AdminLog, Campus, School, db

        db.session.expire_all()
        assert School.query.count() == Campus.query.count() == AdminLog.query.count() == 0

    def test_import_endpoint_missing_file_is_9001_fields(self, http):
        client, admin_headers, _ = http
        res = self._post(client, admin_headers)
        assert (res.status_code, res.get_json()["code"]) == (422, 9001)
        assert res.get_json()["data"] == {"fields": {"file": "请选择 csv 或 xlsx 文件"}}
        self._assert_db_clear()

    @pytest.mark.parametrize(("case", "message"), [
        ("suffix", "请选择 csv 或 xlsx 文件"),
        ("oversize", "文件不能超过 2 MiB"),
    ])
    def test_import_endpoint_request_level_9001(self, http, case, message):
        from src.services.school_import_service import MAX_FILE_BYTES

        client, admin_headers, _ = http
        header_line = "学校名称,是否多校区,校区名称\n".encode()
        if case == "suffix":
            res = self._post(client, admin_headers, raw=b"x", filename="schools.txt")
        else:
            res = self._post(client, admin_headers,
                             raw=header_line + b"x" * (MAX_FILE_BYTES + 1 - len(header_line)),
                             filename="schools.csv")
        assert (res.status_code, res.get_json()["code"]) == (422, 9001)
        assert res.get_json()["data"] == {"fields": {"file": message}}
        self._assert_db_clear()

    def test_import_endpoint_corrupt_xlsx_is_6001_data_null(self, http):
        client, admin_headers, _ = http
        res = self._post(client, admin_headers, raw=b"not a workbook", filename="a.xlsx")
        assert (res.status_code, res.get_json()["code"]) == (422, 6001)
        assert res.get_json()["data"] is None
        self._assert_db_clear()

    def test_import_endpoint_csv_success_and_log_in_store(self, http):
        from src.model import AdminLog, Campus, School, db

        client, admin_headers, _ = http
        raw = "学校名称,是否多校区,校区名称\nHTTP大学,是,东区;西区\n".encode()
        res = self._post(client, admin_headers, raw=raw, filename="schools.csv")
        assert (res.status_code, res.get_json()["code"]) == (200, 0)
        assert res.get_json()["data"] == {"total_rows": 1, "success_count": 1,
                                          "failure_count": 0, "failures": []}
        db.session.expire_all()
        school = School.query.one()
        assert school.name == "HTTP大学" and school.multi_campus is True
        assert {c.name for c in Campus.query.all()} == {"东区", "西区"}
        log = AdminLog.query.one()
        assert (log.target_type, log.target_id, log.target_label, log.action,
                log.reason) == ("import", 0, "学校批量导入", "import_schools",
                                "成功 1 / 失败 0")

    def test_import_endpoint_xlsx_success_http(self, http):
        from src.model import School, db

        client, admin_headers, _ = http
        res = self._post(client, admin_headers, raw=_xlsx_bytes([["接口大学", "否", ""]]),
                         filename="schools.xlsx")
        assert (res.status_code, res.get_json()["code"]) == (200, 0)
        assert res.get_json()["data"] == {"total_rows": 1, "success_count": 1,
                                          "failure_count": 0, "failures": []}
        db.session.expire_all()
        assert School.query.one().name == "接口大学"

    def test_import_endpoint_admin_required_envelope(self, http):
        client, admin_headers, student_headers = http
        for headers, expected in ((student_headers, (403, 1005)), (None, (401, None))):
            res = self._post(client, headers, raw=b"x", filename="schools.csv")
            assert res.status_code == expected[0]
            if expected[1] is not None:
                assert res.get_json()["code"] == expected[1]
            else:
                assert res.get_json()["code"] in (1001, 1002, 1003)
        self._assert_db_clear()


# 第 5 块：R10 §L-1213 双故障序列（真实 MySQL 死锁牺牲方，SQLite 事件注入复现）。
# 1213/1205 到达导入事务 → InnoDB 整事务隐式回滚使 SAVEPOINT 消亡 →
# begin_nested 退出重发 ROLLBACK TO SAVEPOINT 抛 1305 并替换原 errno →
# 修复要求：沿异常上下文链归并，原 errno 原样上抛（app handler → 409/9003）、
# 整事务回滚仅一次、三表零残留；1305 链不含系统忙 errno 时维持 9005 兜底。
def _import_busy_replay(csv_db, monkeypatch, *, busy_errno, busy_message):
    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError

    from src.model import AdminLog, Campus, School, db

    admin, service = csv_db
    statements = []
    rollbacks = []
    original_rollback = db.session.rollback
    busy = OperationalError(
        "busy", {}, Exception(busy_errno, busy_message))
    vanished = OperationalError(
        "savepoint", {}, Exception(1305, "SAVEPOINT sa_savepoint_2 does not exist"))

    def replay_mysql_faults(conn, cursor, statement, params, context, many):
        statements.append(statement)
        upper = statement.lstrip().upper()
        if upper.startswith("INSERT INTO") and "SCHOOLS" in upper:
            raise busy  # 牺牲方：整事务隐式回滚，SAVEPOINT 一并消亡
        if upper.startswith("ROLLBACK TO SAVEPOINT"):
            raise vanished  # begin_nested 退出清理重发，1305 替换原 errno

    def counting_rollback():
        rollbacks.append(True)
        original_rollback()

    event.listen(db.engine, "before_cursor_execute", replay_mysql_faults)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(db.session, "rollback", counting_rollback)
            with pytest.raises(OperationalError) as caught:
                service.import_schools(admin, _csv_file([
                    ["第一", "是", "东区"], ["第二", "否", ""],
                ]))
    finally:
        event.remove(db.engine, "before_cursor_execute", replay_mysql_faults)
    assert caught.value is busy  # 原 errno 原样上抛，1305 不得替换/掩盖
    assert rollbacks == [True]  # 整事务回滚仅一次（服务级语义）
    # 双故障序列确实经过 SAVEPOINT 路径：外事务与保存点均在场。
    assert any(s.upper().startswith("SAVEPOINT") for s in statements)
    assert any(s.upper().startswith("ROLLBACK TO SAVEPOINT") for s in statements)
    db.session.expire_all()
    assert School.query.count() == Campus.query.count() == AdminLog.query.count() == 0


@pytest.mark.parametrize(("busy_errno", "busy_message"), [
    (1213, "Deadlock found when trying to get lock; try restarting transaction"),
    (1205, "Lock wait timeout exceeded; try restarting transaction"),
])
def test_import_busy_errno_survives_savepoint_vanish(
        csv_db, monkeypatch, busy_errno, busy_message):
    _import_busy_replay(csv_db, monkeypatch, busy_errno=busy_errno, busy_message=busy_message)


def test_import_non_busy_errno_through_savepoint_vanish_stays_9005(
        csv_db, monkeypatch):
    """1305 链中仅含非系统忙 errno（如 2013）→ 维持整批 9005 兜底，不归并。"""
    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError

    from src.common.errors import ApiError
    from src.model import AdminLog, Campus, School, db

    admin, service = csv_db
    rollbacks = []
    original_rollback = db.session.rollback
    lost = OperationalError(
        "lost", {}, Exception(2013, "Lost connection to MySQL server during query"))
    vanished = OperationalError(
        "savepoint", {}, Exception(1305, "SAVEPOINT sa_savepoint_2 does not exist"))

    def replay_mysql_faults(conn, cursor, statement, params, context, many):
        upper = statement.lstrip().upper()
        if upper.startswith("INSERT INTO") and "SCHOOLS" in upper:
            raise lost
        if upper.startswith("ROLLBACK TO SAVEPOINT"):
            raise vanished

    def counting_rollback():
        rollbacks.append(True)
        original_rollback()

    event.listen(db.engine, "before_cursor_execute", replay_mysql_faults)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(db.session, "rollback", counting_rollback)
            with pytest.raises(ApiError) as caught:
                service.import_schools(admin, _csv_file([["第一", "否", ""]]))
    finally:
        event.remove(db.engine, "before_cursor_execute", replay_mysql_faults)
    assert caught.value.error.code == 9005
    assert caught.value.http_status == 500 and caught.value.data is None
    assert rollbacks == [True]
    db.session.expire_all()
    assert School.query.count() == Campus.query.count() == AdminLog.query.count() == 0
