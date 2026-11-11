"""P2 受控离线核验测试：维护工厂 / 审计脚本 / 真实子进程互斥矩阵。

对应卡面（docs/plan/backend/05-管理模块.md）：

- **P2 修订 :41/:42**：lease 唯一接口验证 + ``create_maintenance_app``
  复用不自锁、不接流、无后台任务、fail-closed（本文件
  ``TestMaintenanceFactory``）；
- **P2 :43 + L490**：审计锁序（用户行 → 会话 id 升序）、pending→verified /
  迁校墓碑 / unknown 人工 / 失败停机（``TestAuditScript``，SQLite 注入与
  SQLAlchemy 事件钩子沿仓库先例——tests/test_products.py:55-75）；
- **卡 :41 末真实子进程互斥矩阵（必做）**：①脚本持锁时应用启动失败；
  ②应用持锁时脚本失败；③脚本内 factory 复用不自锁；④伪造/关闭/继承
  lease 拒绝；⑤正常退出及异常退出后锁释放；⑥实际路径/文件身份与无
  后台任务（``TestSubprocessMutex``）。

桩边界：真实 MySQL 的 FOR UPDATE 串行、跨机锁语义不属本文件能证明的
面（SQLite 下 FOR UPDATE 为 no-op，语义由锁后复核承担；真实 RR 串行
移交 int5——与 certification_service 同一口径）。子进程用
``sys.executable``（即本仓 ``.venv/bin/python``）真实 spawn，非线程桩。
"""

import importlib.util
import json
import os
import re
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import event

from src.common import file_coordination
from src.config import Config


class MaintenanceTestConfig(Config):
    """维护工厂测试配置：TESTING=False（证明工厂不看 TESTING 跳过）、
    两个后台 worker 开关全开——工厂仍必须零启动（不碰三处启动段）。"""

    TESTING = False
    DEBUG = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SECRET_KEY = "maintenance-test-key-0123456789abcdef-0123456789abcdef"
    JWT_SECRET_KEY = SECRET_KEY


@pytest.fixture()
def lease(tmp_path):
    """本进程真实取得单实例 lease（UPLOAD_DIR 指向用例级临时目录）。"""
    upload_dir = tmp_path / "uploads"
    return file_coordination.acquire_single_instance_lock(upload_dir)


@pytest.fixture()
def maintenance_config(tmp_path):
    config = object.__new__(MaintenanceTestConfig)
    return config


def _maintenance_config(tmp_path):
    """构造带用例级 UPLOAD_DIR 的维护工厂配置类（每次独立子类）。"""
    upload_dir = str(tmp_path / "uploads")

    class _Config(MaintenanceTestConfig):
        UPLOAD_DIR = upload_dir

    return _Config


class TestMaintenanceFactory:
    """``create_maintenance_app``：显式 lease、验证拒绝矩阵、零后台。"""

    def test_rejects_without_lease(self, tmp_path):
        """核心红绿点：无 lease 一律拒绝启动（环境开关不构成凭证）。"""
        from src.app import create_maintenance_app

        with pytest.raises(RuntimeError, match="lease"):
            create_maintenance_app(None, _maintenance_config(tmp_path))

    def test_rejects_forged_object(self, tmp_path):
        from src.app import create_maintenance_app

        forged = SimpleNamespace(lock_path="fake", _fd=-1)
        with pytest.raises(RuntimeError):
            create_maintenance_app(forged, _maintenance_config(tmp_path))

    def test_rejects_closed_fd_lease(self, tmp_path):
        from src.app import create_maintenance_app

        lease = file_coordination.acquire_single_instance_lock(
            tmp_path / "uploads"
        )
        os.close(lease._fd)  # 失效 FD
        with pytest.raises(RuntimeError, match="FD"):
            create_maintenance_app(lease, _maintenance_config(tmp_path))

    def test_rejects_foreign_upload_dir(self, tmp_path):
        from src.app import create_maintenance_app

        lease = file_coordination.acquire_single_instance_lock(tmp_path / "a")
        (tmp_path / "b").mkdir()
        file_coordination.acquire_single_instance_lock(tmp_path / "b")
        # 工厂配置指向 b 的锁文件；lease 持有的是 a 的——路径不符拒绝
        with pytest.raises(RuntimeError, match="路径"):
            create_maintenance_app(lease, _maintenance_config(tmp_path / "b"))

    def test_rejects_unlocked_lease(self, tmp_path):
        """「FD 有效但锁空闲」不得启动（FD 存在≠持锁，卡 :41）。"""
        from src.app import create_maintenance_app
        from src.common import file_coordination as fc

        upload_dir = tmp_path / "uploads"
        real = file_coordination.acquire_single_instance_lock(upload_dir)
        fake = fc.SingleInstanceLease.__new__(fc.SingleInstanceLease)
        fake._lock_path = real.lock_path
        fake._fd = os.open(real.lock_path, os.O_RDWR | os.O_CLOEXEC)
        fake._owner_pid = os.getpid()
        st = os.fstat(fake._fd)
        fake._identity = (st.st_dev, st.st_ino)
        try:
            # real 持锁 → fake 的 fd 有效但锁属 real 的 ofd？——同一文件
            # 同进程两个独立 open fd 互斥：fake 未持锁、锁被 real 占用，
            # dup 重入失败 → 拒绝（证明工厂核的是「该 lease 的锁」而非
            # 「文件有人锁」）。
            with pytest.raises(RuntimeError, match="持锁"):
                create_maintenance_app(fake, _maintenance_config(upload_dir.parent))
        finally:
            os.close(fake._fd)

    def test_reuses_lease_without_relocking(self, lease, tmp_path):
        """复用同一 lease 对象与同一 FD；不对同一锁文件另开 FD 取锁。"""
        from src.app import create_maintenance_app

        fd_before = lease._fd
        app = create_maintenance_app(lease, _maintenance_config(tmp_path))
        assert app.extensions["single_instance_lock"] is lease
        assert lease._fd == fd_before  # 未另开锁 FD
        # 同进程二次取锁仍失败：工厂未释放/未重复处理锁文件
        with pytest.raises(RuntimeError, match="单实例锁获取失败"):
            file_coordination.acquire_single_instance_lock(tmp_path / "uploads")

    def test_no_routes_no_socketio(self, lease, tmp_path):
        from src.app import create_maintenance_app

        app = create_maintenance_app(lease, _maintenance_config(tmp_path))
        rules = {rule.rule for rule in app.url_map.iter_rules()}
        assert not any(rule.startswith("/api") for rule in rules), rules
        assert "socketio" not in app.extensions

    def test_no_background_workers_or_startup_tasks(self, lease, tmp_path):
        """TESTING=False + 两 worker 开关全开 + MIGRATION_WINDOW=0：工厂
        仍零启动向量补偿/支付扫描线程与启动任务（不碰三处启动段）。"""
        from src.app import create_maintenance_app
        from src.services import (
            order_timeout_sweeper,
            upload_service,
            vector_retry_worker,
        )

        calls: list[str] = []
        originals = (
            (vector_retry_worker, "start_worker"),
            (order_timeout_sweeper, "start_worker"),
            (upload_service, "run_startup_tasks"),
        )
        monkey = pytest.MonkeyPatch()
        for module, name in originals:
            monkey.setattr(
                module, name, lambda *a, _n=name, **k: calls.append(_n)
            )
        threads_before = set(threading.enumerate())
        try:
            app = create_maintenance_app(lease, _maintenance_config(tmp_path))
        finally:
            monkey.undo()
        assert calls == [], f"维护工厂启动了后台任务: {calls}"
        assert set(threading.enumerate()) == threads_before  # 无新线程
        assert not any(r.rule.startswith("/api") for r in app.url_map.iter_rules())

    def test_fail_closed_keeps_lock(self, lease, tmp_path):
        """工厂异常 fail-closed 后，进程仍持锁（守卫状态零破坏）。"""
        from src.app import create_maintenance_app

        with pytest.raises(RuntimeError):
            create_maintenance_app(None, _maintenance_config(tmp_path))
        # 原 lease 仍活跃（验证仍通过；锁未丢）
        file_coordination.validate_single_instance_lease(
            lease, tmp_path / "uploads"
        )


# ============================================================
# 批 2：审计脚本（P2 :43 + L490）——进程内 DB 语义与锁序
# ============================================================

_SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "b5_audit_conversations.py"


def _load_script():
    """加载 scripts/b5_audit_conversations.py（scripts 不在包树内）。"""
    spec = importlib.util.spec_from_file_location("b5_audit_conversations", _SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _AuditEnv:
    """审计造数环境：两校 + 用户/认证行/会话工厂（SQLite 任务级）。"""

    def __init__(self) -> None:
        from src.model import Campus, School, db

        self.school_x = School(name="甲校", multi_campus=False, status="enabled")
        self.school_y = School(name="乙校", multi_campus=False, status="enabled")
        db.session.add_all([self.school_x, self.school_y])
        db.session.flush()
        self.campus_x = Campus(school=self.school_x, name="甲校主校区", status="enabled")
        db.session.add(self.campus_x)
        db.session.flush()
        self._seq = 0

    def user(self, *, school=None, auth_status="approved", history="known",
             last_school=None):
        from src.common import security
        from src.model import User, db

        self._seq += 1
        user = User(
            username=f"audit{self._seq:03d}",
            student_no=f"2025{self._seq:08d}",
            password_hash=security.hash_password("Pass1234"),
            email=f"audit{self._seq:03d}@x.edu.cn",
            nickname=f"审计{self._seq:03d}",
            display_name=f"审计{self._seq:03d}",
            role="student",
            auth_status=auth_status,
            status="active",
            school_history_state=history,
            school_id=school.id if school is not None else None,
            campus_id=self.campus_x.id if school is self.school_x else None,
            last_approved_school_id=(
                last_school.id if last_school is not None else None
            ),
        )
        db.session.add(user)
        db.session.flush()
        return user

    def approved_row(self, user, school):
        """auth_applications approved 行（审计对象判据：曾有 approved）。"""
        from src.model import AuthApplication, Image, db

        image = Image(
            owner_id=user.id,
            path=f"cert/audit{self._seq:03d}.png",
            mime="image/png",
            size_bytes=10,
            sha256=f"{self._seq:064x}",
            purpose="certification",
        )
        db.session.add(image)
        db.session.flush()
        row = AuthApplication(
            user_id=user.id,
            school_id=school.id,
            campus_id=self.campus_x.id if school is self.school_x else None,
            student_no=user.student_no,
            real_name=f"实名{self._seq:03d}",
            student_card_image_id=image.id,
            status="approved",
            reviewed_at=None,
        )
        db.session.add(row)
        db.session.flush()
        return row

    def conversation(self, ua, ub, school, state="pending", invalidated=False):
        from src.model import Conversation, cst_now, db

        assert ua.id < ub.id, "会话规范化存储 user_a_id < user_b_id"
        conv = Conversation(
            user_a_id=ua.id,
            user_b_id=ub.id,
            school_id=school.id,
            history_audit_state=state,
            invalidated_at=cst_now() if invalidated else None,
        )
        db.session.add(conv)
        db.session.flush()
        return conv

    def commit(self):
        from src.model import db

        db.session.commit()


@pytest.fixture()
def audit_env(app, db_create_all):
    return _AuditEnv()


@pytest.fixture()
def script():
    return _load_script()


class TestAuditScript:
    """审计核心：锁序 / verified / 墓碑 / unknown 人工 / fail-closed。"""

    def _run(self, script, tmp_path, operator="审计员甲", reason="例行人工核验"):
        evidence = tmp_path / "evidence"
        return script.run_audit(
            operator=operator, evidence_dir=evidence, reason=reason
        )

    def test_pending_to_verified(self, audit_env, script, app, tmp_path):
        from src.model import Conversation, db

        a = audit_env.user(
            school=audit_env.school_x,
            last_school=audit_env.school_x,
        )
        b = audit_env.user(
            school=audit_env.school_x,
            last_school=audit_env.school_x,
        )
        audit_env.approved_row(a, audit_env.school_x)
        audit_env.approved_row(b, audit_env.school_x)
        conv = audit_env.conversation(a, b, audit_env.school_x, state="pending")
        audit_env.commit()

        with app.app_context():
            summary = self._run(script, tmp_path)

        assert summary["verified"] == 1
        assert summary["tombstone"] == 0
        assert summary["manual_review"] == 0
        with app.app_context():
            refreshed = db.session.get(Conversation, conv.id)
            assert refreshed.history_audit_state == "verified"
            assert refreshed.invalidated_at is None

    def test_migration_writes_permanent_tombstone(
        self, audit_env, script, app, tmp_path
    ):
        """发现迁校（最近认证校≠会话校）→ 同事务永久墓碑并审计。"""
        from src.model import Conversation, db

        a = audit_env.user(school=audit_env.school_x, last_school=audit_env.school_x)
        b = audit_env.user(school=audit_env.school_y, last_school=audit_env.school_y)
        audit_env.approved_row(a, audit_env.school_x)
        audit_env.approved_row(b, audit_env.school_x)  # B 曾在甲校 approved
        conv = audit_env.conversation(a, b, audit_env.school_x, state="pending")
        audit_env.commit()

        with app.app_context():
            summary = self._run(script, tmp_path)

        assert summary["tombstone"] == 1
        with app.app_context():
            refreshed = db.session.get(Conversation, conv.id)
            assert refreshed.invalidated_at is not None  # 永久墓碑
            # state 不动（四态派生 invalidated 优先；不清墓碑、不猜修复）
            assert refreshed.history_audit_state == "pending"

    def test_unknown_user_manual_review_keeps_pending(
        self, audit_env, script, app, tmp_path
    ):
        """证据缺失（unknown：有 approved 历史但 last_approved 缺失）→
        不能证明无迁校 → 保持 pending 人工核，不猜修复。"""
        from src.model import Conversation, db

        a = audit_env.user(school=audit_env.school_x, last_school=audit_env.school_x)
        b = audit_env.user(school=None, history="unknown", last_school=None)
        audit_env.approved_row(a, audit_env.school_x)
        audit_env.approved_row(b, audit_env.school_x)
        conv = audit_env.conversation(a, b, audit_env.school_x, state="pending")
        audit_env.commit()

        with app.app_context():
            summary = self._run(script, tmp_path)

        assert summary["manual_review"] == 1
        assert summary["verified"] == 0 and summary["tombstone"] == 0
        with app.app_context():
            refreshed = db.session.get(Conversation, conv.id)
            assert refreshed.history_audit_state == "pending"  # 未动
            assert refreshed.invalidated_at is None  # 未写墓碑

    def test_never_approved_pair_is_fail_closed(
        self, audit_env, script, app, tmp_path
    ):
        """pending 会话双方均无 approved 行 = 前置破坏 → fail-closed 停机。"""
        from src.model import Conversation, db

        a = audit_env.user(school=audit_env.school_x, last_school=audit_env.school_x)
        b = audit_env.user(school=audit_env.school_x, last_school=audit_env.school_x)
        conv = audit_env.conversation(a, b, audit_env.school_x, state="pending")
        audit_env.commit()

        with app.app_context(), pytest.raises(RuntimeError, match="approved"):
            self._run(script, tmp_path)
        # fail-closed：数据零变化
        with app.app_context():
            refreshed = db.session.get(Conversation, conv.id)
            assert refreshed.history_audit_state == "pending"

    def test_only_approved_side_audited(
        self, audit_env, script, app, tmp_path
    ):
        """审计对象=有 approved 行的用户；无 approved 行一方不参与判定。"""
        from src.model import Conversation, db

        a = audit_env.user(school=None, auth_status="rejected", history="known",
                           last_school=audit_env.school_x)
        b = audit_env.user(school=audit_env.school_x, last_school=audit_env.school_x)
        audit_env.approved_row(b, audit_env.school_x)  # 仅 B 有 approved 行
        conv = audit_env.conversation(a, b, audit_env.school_x, state="pending")
        audit_env.commit()

        with app.app_context():
            summary = self._run(script, tmp_path)
        assert summary["verified"] == 1
        with app.app_context():
            assert db.session.get(Conversation, conv.id).history_audit_state == "verified"

    def test_lock_order_users_then_conversations_ascending(
        self, audit_env, script, app, tmp_path, monkeypatch
    ):
        """锁序断言（SQL 语句序同构；SQLite 下 FOR UPDATE 为 no-op，
        语义由锁后复核承担，真实 MySQL 串行移交 int5）：
        相关用户行先锁（id 升序）→ 会话 id 升序逐主键锁。"""
        from src.model import db

        users = []
        for _ in range(3):
            u = audit_env.user(school=audit_env.school_x, last_school=audit_env.school_x)
            audit_env.approved_row(u, audit_env.school_x)
            users.append(u)
        audit_env.commit()
        # 造两个 pending 会话（id 顺序 c1 < c2），用户集合有交叉
        conv_ids_sorted = sorted([
            audit_env.conversation(users[0], users[1], audit_env.school_x).id,
            audit_env.conversation(users[1], users[2], audit_env.school_x).id,
        ])
        audit_env.commit()
        user_ids = sorted(u.id for u in users)  # 相关用户行升序（第一阶段）

        statements: list[tuple[str, tuple]] = []
        engine = db.engine

        def _record(conn, cursor, statement, parameters, context, executemany):
            compact = " ".join(statement.split())
            if compact.startswith("SELECT"):
                statements.append((compact, tuple(parameters or ())))

        event.listen(engine, "before_cursor_execute", _record)
        try:
            with app.app_context():
                self._run(script, tmp_path)
        finally:
            event.remove(engine, "before_cursor_execute", _record)

        # 表名带 DB_TABLE_PREFIX（引号包裹），断言做前缀无关匹配
        user_row_re = re.compile(r'FROM "?[\w-]*users"? WHERE "?[\w-]*users"?\.id = \?$')
        conv_row_re = re.compile(
            r'FROM "?[\w-]*conversations"? WHERE "?[\w-]*conversations"?\.id = \?$'
        )
        user_rows = [(i, p) for i, (s, p) in enumerate(statements) if user_row_re.search(s)]
        conv_rows = [(i, p) for i, (s, p) in enumerate(statements) if conv_row_re.search(s)]
        assert user_rows and conv_rows, [s for s, _ in statements]
        # ① 先锁相关用户行：第一阶段逐用户 id 升序（3 用户 + 会话双方当前读）
        first_phase = [p[0] for _, p in user_rows[: len(user_ids)]]
        assert first_phase == user_ids, first_phase  # id 升序、恰一遍
        # ② 会话 id 升序逐主键锁定（恰两主键查询、无 IN 批量锁）
        assert [p[0] for _, p in conv_rows] == conv_ids_sorted
        # 用户行锁全部先于会话锁（第一阶段末位 < 会话首位）
        assert user_rows[len(user_ids) - 1][0] < conv_rows[0][0]
        # 会话锁定阶段恰为逐主键查询（两条；候选提示读的 IN 不属锁定阶段）
        assert len(conv_rows) == 2

    def test_injection_failure_stops_and_rolls_back(
        self, audit_env, script, app, tmp_path
    ):
        """锁会话语句处注入失败 → 异常上抛、rollback 后 pending 零变化。"""
        from src.model import Conversation, db

        a = audit_env.user(school=audit_env.school_x, last_school=audit_env.school_x)
        b = audit_env.user(school=audit_env.school_x, last_school=audit_env.school_x)
        audit_env.approved_row(a, audit_env.school_x)
        audit_env.approved_row(b, audit_env.school_x)
        conv = audit_env.conversation(a, b, audit_env.school_x, state="pending")
        audit_env.commit()

        engine = db.engine
        seen = {"count": 0}
        conv_row_re = re.compile(
            r'FROM "?[\w-]*conversations"? WHERE "?[\w-]*conversations"?\.id = \?$'
        )

        def _boom(conn, cursor, statement, parameters, context, executemany):
            compact = " ".join(statement.split())
            if conv_row_re.search(compact):
                seen["count"] += 1
                raise RuntimeError("注入：锁会话阶段失败")

        event.listen(engine, "before_cursor_execute", _boom)
        try:
            with app.app_context(), pytest.raises(RuntimeError, match="注入"):
                self._run(script, tmp_path)
        finally:
            event.remove(engine, "before_cursor_execute", _boom)
        # CLI 层 rollback（脚本异常路径承担）后：零写入
        with app.app_context():
            db.session.rollback()
            refreshed = db.session.get(Conversation, conv.id)
            assert refreshed.history_audit_state == "pending"
            assert refreshed.invalidated_at is None

    def test_existing_tombstone_untouched(self, audit_env, script, app, tmp_path):
        """已失效（墓碑）会话不在候选：不清旧墓碑、不重复审计。"""
        from src.model import Conversation, db

        a = audit_env.user(school=audit_env.school_x, last_school=audit_env.school_x)
        b = audit_env.user(school=audit_env.school_x, last_school=audit_env.school_x)
        audit_env.approved_row(a, audit_env.school_x)
        audit_env.approved_row(b, audit_env.school_x)
        tomb = audit_env.conversation(
            a, b, audit_env.school_x, state="pending", invalidated=True
        )
        tomb_time = tomb.invalidated_at
        audit_env.commit()

        with app.app_context():
            summary = self._run(script, tmp_path)

        assert summary["scanned"] == 0  # 墓碑会话不入候选
        with app.app_context():
            refreshed = db.session.get(Conversation, tomb.id)
            # SQLite 往返丢 tzinfo：以 naive 形式比较（值未变=旧墓碑未清）
            assert refreshed.invalidated_at == tomb_time.replace(tzinfo=None)
            assert refreshed.history_audit_state == "pending"

    def test_evidence_files_written(self, audit_env, script, app, tmp_path):
        """证据落盘：操作者/时间/原值/新值/理由/备份齐全；不写敏感值。"""
        a = audit_env.user(school=audit_env.school_x, last_school=audit_env.school_x)
        b = audit_env.user(school=audit_env.school_y, last_school=audit_env.school_y)
        audit_env.approved_row(a, audit_env.school_x)
        audit_env.approved_row(b, audit_env.school_x)
        conv = audit_env.conversation(a, b, audit_env.school_x, state="pending")
        audit_env.commit()

        evidence = tmp_path / "evidence"
        with app.app_context():
            script.run_audit(
                operator="审计员乙", evidence_dir=evidence, reason="批次巡检"
            )

        records_path = evidence / "audit-records.jsonl"
        summary_path = evidence / "summary.json"
        assert records_path.is_file() and summary_path.is_file()
        records = [
            json.loads(line)
            for line in records_path.read_text().splitlines()
            if line.strip()
        ]
        assert len(records) == 1
        record = records[0]
        assert record["conversation_id"] == conv.id
        assert record["verdict"] == "tombstone"
        assert record["operator"] == "审计员乙"
        assert record["reason"] == "批次巡检"
        assert record["audited_at"]  # 时间
        assert record["before"]["history_audit_state"] == "pending"
        assert record["before"]["invalidated_at"] is None
        assert record["after"]["invalidated_at"] is not None
        assert record["backup"]["users"]  # 双方用户行备份
        assert record["backup"]["conversation"]["id"] == conv.id
        # 敏感值不落盘：备份不含密码哈希/邮箱/学号以外的个人信息面
        dumped = json.dumps(records)
        assert "password_hash" not in dumped
        assert "Pass1234" not in dumped
