"""迁移与降级保护测试（b5 本轮子集；v2.3 快照行为专项随第 12 步扩展）。

覆盖（本轮范围，任务卡交付物 1 + 验收「迁移三段重放 / 降级预检三态」中
可在桩环境钉住的面）：

- **降级预检三态 + 全零**：墓碑 / ``history_audit_state='pending'`` /
  ``snapshot_state='available'`` 各单独存在即拒绝；三者全零放行
  （迁移本体 ``_assert_downgrade_allowed`` 与 ``scripts/b5_migration_precheck.py``
  同口径）；
- **静态一致性**：迁移引用的 FK 约束名与 ``src.model`` 常量同源、
  业务表清单 = 17 张（15 存量 + admin_logs + order_covers）；
- **MIGRATION_WINDOW 严格解析（R9/be-5）**：默认 0、仅 "0"/"1"、
  非法值 fail-fast；窗口置 1 时 app 三处后台启动入口全部跳过。

**空库三段重放（upgrade→downgrade→upgrade）与 17+1 表清单的实测在
隔离真实 MySQL（``b5be-`` 前缀）执行，不属 pytest 桩可证明面**——b1 迁移
的成环 FK ``op.create_foreign_key`` 在 SQLite 不可执行（迁移纪律仅对
MySQL 承诺），实测命令与输出随交付说明移交（FK 名/前缀真实核对同）。
"""

import importlib.util
import os
import subprocess
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest

from src.config import Config
from src.model import (
    FK_ADMIN_LOGS_OPERATOR,
    FK_ORDER_COVERS_ORDER,
    FK_USERS_LAST_APPROVED_SCHOOL,
    Category,
    Conversation,
    Order,
    Product,
    School,
    User,
    db,
)

BACKEND_DIR = Path(__file__).resolve().parent.parent
_MIGRATION_PATH = (
    BACKEND_DIR
    / "migrations"
    / "versions"
    / "d5f1a2b3c4e5_b5_admin_domain_tables.py"
)

# 17 张业务表清单（b5 目标：15 存量 + admin_logs + order_covers）
_EXPECTED_BUSINESS_TABLES = frozenset(
    f"{Config.DB_TABLE_PREFIX}{name}"
    for name in (
        "schools",
        "campuses",
        "images",
        "users",
        "auth_applications",
        "categories",
        "products",
        "product_images",
        "favorites",
        "orders",
        "order_status_logs",
        "payments",
        "reviews",
        "conversations",
        "chat_messages",
        "admin_logs",
        "order_covers",
    )
)


def _load_migration_module():
    """按路径加载迁移模块（migrations/versions 非包，不能常规 import）。"""
    spec = importlib.util.spec_from_file_location("b5_admin_migration", _MIGRATION_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _make_user(conn, username: str, school_id: int, auth_status: str = "approved") -> User:
    return User(
        username=username,
        student_no=f"G{abs(hash(username)) % 10**8:08d}",
        email=f"{username}@example.edu.cn",
        nickname=username,
        display_name=username,
        password_hash="$2b$12$" + "x" * 53,
        school_id=school_id,
        auth_status=auth_status,
    )


def _seed_conversation(conn, *, tombstone=False, pending=False) -> None:
    """构造带 FK 合法性的会话行（可选墓碑 / pending）。"""
    school = School(name=f"守卫学校-{abs(hash(str(id(conn)))) % 10**6}", multi_campus=False)
    conn.add(school)
    conn.flush()
    user_a = _make_user(conn, f"guarda{abs(hash(str(id(conn)))) % 10**6}", school.id)
    user_b = _make_user(conn, f"guardb{abs(hash(str(id(conn)))) % 10**6}", school.id)
    conn.add_all([user_a, user_b])
    conn.flush()
    from src.model import cst_now

    conversation = Conversation(
        user_a_id=user_a.id,
        user_b_id=user_b.id,
        school_id=school.id,
    )
    if tombstone:
        conversation.invalidated_at = cst_now()
    if pending:
        conversation.history_audit_state = "pending"
    conn.add(conversation)
    conn.commit()


class TestDowngradeGuard:
    """降级预检三态 + 全零（迁移本体守卫，SQLite 桩库直连验证）。"""

    @pytest.fixture()
    def guard_env(self, app, db_create_all):
        """新建全部表（含 b5 新列/新表）的桩库 + 加载迁移模块。

        yield ``(迁移模块, db.session)``：守卫计数按
        ``session.connection()`` 传 bind，造数走 Session API。
        """
        migration = _load_migration_module()
        with app.app_context():
            yield migration, db.session

    def test_all_zero_allows_downgrade(self, guard_env):
        """三者全零：守卫放行（隔离空库结构回放的唯一合法形态）。"""
        migration, session = guard_env
        assert migration._count_guard_rows(session.connection()) == (0, 0, 0)
        migration._assert_downgrade_allowed(session.connection())  # 不抛

    def test_tombstone_alone_blocks_downgrade(self, guard_env):
        """墓碑（invalidated_at 非空）单独存在即拒绝。"""
        migration, session = guard_env
        _seed_conversation(session, tombstone=True)
        tombstones, pending, available = migration._count_guard_rows(
            session.connection()
        )
        assert (tombstones, pending, available) == (1, 0, 0)
        with pytest.raises(RuntimeError, match="降级被拒绝"):
            migration._assert_downgrade_allowed(session.connection())

    def test_pending_audit_alone_blocks_downgrade(self, guard_env):
        """pending 会话（history_audit_state='pending'）单独存在即拒绝。"""
        migration, session = guard_env
        _seed_conversation(session, pending=True)
        tombstones, pending, available = migration._count_guard_rows(
            session.connection()
        )
        assert (tombstones, pending, available) == (0, 1, 0)
        with pytest.raises(RuntimeError, match="降级被拒绝"):
            migration._assert_downgrade_allowed(session.connection())

    def test_available_snapshot_alone_blocks_downgrade(self, guard_env):
        """available 快照订单单独存在即拒绝（封面引用随单存在）。"""
        migration, session = guard_env
        school = School(name="快照守卫学校", multi_campus=False)
        category = Category(name="快照守卫分类")
        session.add_all([school, category])
        session.flush()
        seller = _make_user(session, "snapguard01", school.id)
        buyer = _make_user(session, "snapguard02", school.id)
        session.add_all([seller, buyer])
        session.flush()
        product = Product(
            seller_id=seller.id,
            school_id=school.id,
            category_id=category.id,
            title="快照守卫商品",
            description="守卫造数",
            price=Decimal("1.00"),
            condition="good",
            status="trading",
        )
        session.add(product)
        session.flush()
        session.add(
            Order(
                order_no="SNAPGUARD0001",
                product_id=product.id,
                seller_id=seller.id,
                buyer_id=buyer.id,
                school_id=school.id,
                amount=Decimal("1.00"),
                status="paid",
                snapshot_state="available",
            )
        )
        session.commit()
        tombstones, pending, available = migration._count_guard_rows(
            session.connection()
        )
        assert (tombstones, pending, available) == (0, 0, 1)
        with pytest.raises(RuntimeError, match="降级被拒绝"):
            migration._assert_downgrade_allowed(session.connection())


class TestPrecheckScript:
    """scripts/b5_migration_precheck.py 与迁移守卫同口径（退出码口径）。

    脚本自建 engine 连库：内存库彼此隔离，须用**文件库**（tmp_path）才能
    让脚本与造数会话看到同一份数据。
    """

    @pytest.fixture()
    def script_main(self):
        spec = importlib.util.spec_from_file_location(
            "b5_migration_precheck", BACKEND_DIR / "scripts" / "b5_migration_precheck.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    @pytest.fixture()
    def file_db_env(self, tmp_path, monkeypatch):
        """文件库 app：create_all 后把脚本侧 Config 指向同一文件库。"""
        from src.app import create_app
        from src.model import db

        class FileConfig(Config):
            TESTING = True
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'precheck.sqlite3'}"
            SECRET_KEY = "test-secret-key-0123456789abcdef-0123456789abcdef"
            JWT_SECRET_KEY = SECRET_KEY

        app = create_app(FileConfig)
        with app.app_context():
            db.create_all()
            monkeypatch.setattr(
                Config, "SQLALCHEMY_DATABASE_URI", app.config["SQLALCHEMY_DATABASE_URI"]
            )
            monkeypatch.setattr(
                Config, "DB_TABLE_PREFIX", app.config["DB_TABLE_PREFIX"]
            )
            yield db.session
        # 上下文退出即释放；文件随 tmp_path 清理

    def test_script_exit_zero_on_empty_db(self, file_db_env, script_main):
        """全零 → 退出码 0（仅允许隔离空库结构回放）。"""
        assert script_main.main() == 0

    def test_script_exit_nonzero_on_tombstone(self, file_db_env, script_main):
        """墓碑非零 → 退出码 1 + 提示（迁移中止）。"""
        _seed_conversation(file_db_env, tombstone=True)
        assert script_main.main() == 1


class TestMigrationModelParity:
    """迁移与模型的静态一致性（FK 常量同源 + 表清单）。"""

    def test_migration_references_model_fk_constants(self):
        """迁移脚本内 FK 约束名与 src.model 常量逐一同源（b1 教训）。"""
        module = _load_migration_module()
        for name, constant in (
            ("FK_ADMIN_LOGS_OPERATOR", FK_ADMIN_LOGS_OPERATOR),
            ("FK_ORDER_COVERS_ORDER", FK_ORDER_COVERS_ORDER),
            ("FK_USERS_LAST_APPROVED_SCHOOL", FK_USERS_LAST_APPROVED_SCHOOL),
        ):
            source = _MIGRATION_PATH.read_text(encoding="utf-8")
            # 常量按名 import 且使用（单一来源，无重复字面量）
            assert name in source
            # 迁移模块内的绑定值与模型常量相等
            assert getattr(module, name) == constant

    def test_business_table_inventory_is_17(self, db_create_all):
        """ORM 元数据业务表恰 17 张（15 存量 + admin_logs + order_covers）。

        Alembic 版本表不进 ORM 元数据；真实库 17+1=18 的实测在隔离 MySQL。
        """
        tables = set(db.metadata.tables)
        assert tables == set(_EXPECTED_BUSINESS_TABLES)
        assert len(tables) == 17


class TestMigrationWindow:
    """MIGRATION_WINDOW 严格解析（R9/be-5）+ 三处后台启动跳过。"""

    @staticmethod
    def _reload_config(monkeypatch, raw: str | None):
        import src.config as config_module

        if raw is None:
            monkeypatch.delenv("MIGRATION_WINDOW", raising=False)
        else:
            monkeypatch.setenv("MIGRATION_WINDOW", raw)
        return importlib.reload(config_module)

    def test_unset_defaults_to_zero(self, monkeypatch):
        config = self._reload_config(monkeypatch, None)
        assert config.Config.MIGRATION_WINDOW == 0

    def test_literal_zero_and_one_accepted(self, monkeypatch):
        config = self._reload_config(monkeypatch, "0")
        assert config.Config.MIGRATION_WINDOW == 0
        config = self._reload_config(monkeypatch, "1")
        assert config.Config.MIGRATION_WINDOW == 1
        config = self._reload_config(monkeypatch, "1 # 仅迁移窗口")
        assert config.Config.MIGRATION_WINDOW == 1

    @pytest.mark.parametrize("raw", ["yes", "ture", "on", "2", "true", ""])
    def test_invalid_values_fail_fast_with_raw_value(self, monkeypatch, raw):
        """非法取值（含 _env_bool 会吞的 yes/ture/on）一律 RuntimeError 并回显原值。"""
        with pytest.raises(RuntimeError, match="MIGRATION_WINDOW"):
            self._reload_config(monkeypatch, raw)

    def test_subprocess_startup_fails_fast(self):
        """真实子进程启动（import src.app）在非法取值下失败，不静默回落 0。"""
        env = {k: v for k, v in os.environ.items() if k != "MIGRATION_WINDOW"}
        env["MIGRATION_WINDOW"] = "ture"
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "import src.app; print('started')",
            ],
            cwd=str(BACKEND_DIR),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode != 0
        assert "MIGRATION_WINDOW 取值非法" in result.stderr
        assert "'ture'" in result.stderr

    def test_window_one_skips_all_background_starts(self, monkeypatch):
        """MIGRATION_WINDOW=1：两个 worker 与同步启动任务全部不启动。"""
        from src.app import create_app
        from src.config import Config

        calls: list[str] = []

        class WindowConfig(Config):
            TESTING = True
            SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
            SECRET_KEY = "test-secret-key-0123456789abcdef-0123456789abcdef"
            JWT_SECRET_KEY = SECRET_KEY
            MIGRATION_WINDOW = 1
            VECTOR_RETRY_WORKER = True
            ORDER_TIMEOUT_SWEEPER = True

        import src.services.order_timeout_sweeper as sweeper
        import src.services.upload_service as upload_service
        import src.services.vector_retry_worker as vector_worker

        monkeypatch.setattr(vector_worker, "start_worker", lambda app: calls.append("vector"))
        monkeypatch.setattr(sweeper, "start_worker", lambda app: calls.append("sweeper"))
        monkeypatch.setattr(upload_service, "run_startup_tasks", lambda: calls.append("startup"))
        create_app(WindowConfig)
        assert calls == []

    def test_legacy_gc_permanently_disabled_regardless_of_window(
        self, db_create_all, app, tmp_path,
    ):
        """v2.3 C：旧商品图启动 GC 永久停用（与 MIGRATION_WINDOW 正交）——
        run_startup_tasks 在任何窗口取值下都不清理孤儿（保留函数供停服
        维护窗口离线调用）。"""
        import hashlib
        from pathlib import Path as _Path

        from src.model import Image
        from src.services import upload_service

        # 造一条「超龄无引用」孤儿商品图记录 + 真实文件（满足旧 GC 判据）
        upload_dir = _Path(app.config["UPLOAD_DIR"])
        rel = "product/2020-01/orphan.png"
        data = b"orphan-bytes"
        (upload_dir / rel).parent.mkdir(parents=True, exist_ok=True)
        (upload_dir / rel).write_bytes(data)
        image = Image(
            owner_id=1,
            path=rel,
            mime="image/png",
            size_bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
            purpose="product",
            created_at=datetime(2020, 1, 2, 0, 0, 0),
        )
        db.session.add(image)
        db.session.commit()
        # 启动任务跑（窗口开关两种取值均等价——函数体不触 GC）
        upload_service.run_startup_tasks()
        db.session.expire_all()
        assert db.session.get(Image, image.id) is not None  # 记录保留
        assert (upload_dir / rel).is_file()  # 文件保留（未清理）

    def test_window_zero_starts_background_as_configured(self, monkeypatch):
        """未启用迁移窗口：两个 worker 与启动任务按原配置启动（TESTING 除外）。"""
        from src.app import create_app
        from src.config import Config

        calls: list[str] = []

        class NormalConfig(Config):
            TESTING = False  # 与窗口跳过正交：仅窗口开关控制
            DEBUG = False
            SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
            SECRET_KEY = "test-secret-key-0123456789abcdef-0123456789abcdef"
            JWT_SECRET_KEY = SECRET_KEY
            MIGRATION_WINDOW = 0
            VECTOR_RETRY_WORKER = True
            ORDER_TIMEOUT_SWEEPER = True

        import src.services.order_timeout_sweeper as sweeper
        import src.services.upload_service as upload_service
        import src.services.vector_retry_worker as vector_worker

        monkeypatch.setattr(vector_worker, "start_worker", lambda app: calls.append("vector"))
        monkeypatch.setattr(sweeper, "start_worker", lambda app: calls.append("sweeper"))
        monkeypatch.setattr(upload_service, "run_startup_tasks", lambda: calls.append("startup"))
        create_app(NormalConfig)
        assert calls == ["vector", "sweeper", "startup"]
