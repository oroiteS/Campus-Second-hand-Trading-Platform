"""在线状态服务测试（b4be）：在线键三态（SET/续期/DEL）+ is_online 降级。

覆盖任务卡 §交付物 6 第四项。续期任务的真实循环用极小间隔 +
monkeypatch 计数器验证（不依赖真实等待时长）。
"""

import threading
import time

import pytest

from src.services import presence_service as ps


@pytest.fixture()
def student(school_fixtures, user_factory):
    return user_factory(
        username="online01", student_no="2024050501", nickname="在线者",
        school_id=school_fixtures.multi.id, auth_status="approved",
    )


class TestOnlineKeyStates:
    def test_on_connect_sets_key(self, app, student, fake_redis):
        with app.test_request_context():
            ps.on_connect(student["id"])
        try:
            assert fake_redis.get(f"chat:online:{student['id']}") == "1"
        finally:
            with app.test_request_context():
                ps.on_disconnect(student["id"])

    def test_on_connect_redis_failure_tolerated(self, app, student, fake_redis):
        """Redis 故障：SET 失败仅日志，不抛出（连接主流程不受阻）。"""
        fake_redis.fail = True
        with app.test_request_context():
            ps.on_connect(student["id"])  # 不抛
        fake_redis.fail = False
        with app.test_request_context():
            ps.on_disconnect(student["id"])

    def test_on_disconnect_deletes_key_and_stops_task(self, app, student, fake_redis):
        with app.test_request_context():
            ps.on_connect(student["id"])
        assert student["id"] in ps._renew_stops
        with app.test_request_context():
            ps.on_disconnect(student["id"])
        assert fake_redis.get(f"chat:online:{student['id']}") is None
        assert student["id"] not in ps._renew_stops

    def test_on_disconnect_redis_failure_tolerated(self, app, student, fake_redis):
        with app.test_request_context():
            ps.on_connect(student["id"])
        fake_redis.fail = True
        with app.test_request_context():
            ps.on_disconnect(student["id"])  # 不抛（等 TTL 自然过期）
        fake_redis.fail = False
        assert student["id"] not in ps._renew_stops  # 任务仍被取消

    def test_renew_extends_existing_key(self, app, student, fake_redis):
        with app.test_request_context():
            ps.on_connect(student["id"])
        with app.test_request_context():
            assert ps.renew(student["id"]) is None  # EXPIRE 成功无异常
        assert fake_redis.get(f"chat:online:{student['id']}") == "1"

    def test_renew_missing_key_is_silent(self, app, student, fake_redis):
        """键不存在（已 DEL / 已过期）：EXPIRE no-op，静默结束不重建。"""
        with app.test_request_context():
            ps.renew(student["id"])  # 不抛、不建键
        assert fake_redis.get(f"chat:online:{student['id']}") is None

    def test_renew_redis_failure_tolerated(self, app, student, fake_redis):
        fake_redis.fail = True
        with app.test_request_context():
            ps.renew(student["id"])  # 不抛（TTL 自然过期兜底）


class TestIsOnline:
    def test_online_true(self, app, student, fake_redis):
        fake_redis.set(f"chat:online:{student['id']}", "1")
        with app.test_request_context():
            assert ps.is_online(student["id"]) is True

    def test_offline_false(self, app, student, fake_redis):
        with app.test_request_context():
            assert ps.is_online(student["id"]) is False

    def test_redis_failure_returns_none(self, app, student, fake_redis):
        """降级：Redis 故障 → None（前端呈「未知」；无推送副作用）。"""
        fake_redis.fail = True
        with app.test_request_context():
            assert ps.is_online(student["id"]) is None


class TestRenewLoop:
    def test_background_task_renews_periodically(self, app, student, fake_redis, monkeypatch):
        """续期循环真实运行：小间隔下 renew 被周期调用、stop 后即停。"""
        calls = []
        monkeypatch.setattr(ps, "renew", lambda uid: calls.append(uid))
        monkeypatch.setitem(app.config, "CHAT_ONLINE_RENEW_INTERVAL_SECONDS", 0.05)
        with app.test_request_context():
            ps.on_connect(student["id"])
        time.sleep(0.3)  # ≥ 数个周期
        with app.test_request_context():
            ps.on_disconnect(student["id"])
        time.sleep(0.1)
        count_after_stop = len(calls)
        time.sleep(0.15)
        assert len(calls) >= 2  # 周期续期确已发生
        assert len(calls) == count_after_stop  # disconnect 后任务已停

    def test_reconnect_replaces_old_task(self, app, student, fake_redis, monkeypatch):
        """同 user 复连：旧任务被替换（不泄漏、单一活跃任务）。"""
        monkeypatch.setitem(app.config, "CHAT_ONLINE_RENEW_INTERVAL_SECONDS", 60)
        with app.test_request_context():
            ps.on_connect(student["id"])
            first_stop = ps._renew_stops[student["id"]]
            ps.on_connect(student["id"])
        assert first_stop.is_set()  # 旧任务停止
        assert ps._renew_stops[student["id"]] is not first_stop
        with app.test_request_context():
            ps.on_disconnect(student["id"])


class TestRenewThreadDaemon:
    """审查 S-2：续期线程 daemon 化（SIGINT 立即退出，功能零回归）。"""

    def _renew_thread(self, user_id: int) -> threading.Thread:
        threads = [
            t for t in threading.enumerate()
            if t.name == f"chat-presence-renew-{user_id}"
        ]
        assert len(threads) == 1  # 连接级单任务（具名可寻址）
        return threads[0]

    def test_renew_thread_is_daemon(self, app, student, fake_redis, monkeypatch):
        """续期线程 daemon=True：SIGINT 优雅退出不再等待活跃连接续期周期。"""
        monkeypatch.setitem(app.config, "CHAT_ONLINE_RENEW_INTERVAL_SECONDS", 60)
        with app.test_request_context():
            ps.on_connect(student["id"])
        try:
            thread = self._renew_thread(student["id"])
            assert thread.daemon is True
        finally:
            with app.test_request_context():
                ps.on_disconnect(student["id"])
        # 断开后任务被 stop.set 精确取消（非靠 daemon 随进程退出兜底）
        time.sleep(0.05)
        assert all(
            t.name != f"chat-presence-renew-{student['id']}"
            for t in threading.enumerate()
        )

    def test_stop_event_exits_thread(self, app, student, fake_redis, monkeypatch):
        """stop Event 置位后循环退出：join 级断言取消机制未被 daemon 化破坏。"""
        monkeypatch.setitem(app.config, "CHAT_ONLINE_RENEW_INTERVAL_SECONDS", 60)
        with app.test_request_context():
            ps.on_connect(student["id"])
            thread = self._renew_thread(student["id"])
            stop = ps._renew_stops[student["id"]]
        assert thread.is_alive()
        stop.set()
        thread.join(timeout=2)
        assert not thread.is_alive()
        with app.test_request_context():
            ps.on_disconnect(student["id"])
