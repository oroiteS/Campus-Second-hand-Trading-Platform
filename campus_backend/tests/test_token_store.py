"""token_store 三函数单元测试（加速层；真实 Redis 键家族/TTL 归 int5）。"""

import time

from src.common import token_store
from src.common.auth import scoped_key


class TestRegisterJti:
    def test_register_adds_member_with_expiry_score(self, app, fake_redis):
        now = time.time()
        with app.app_context():
            token_store.register_jti(7, "jti-a", now + 1000)
            token_store.register_jti(7, "jti-b", now + 2000)
        key = token_store.JTIS_KEY.format(user_id=7)
        assert fake_redis.zsets[key] == {"jti-a": now + 1000, "jti-b": now + 2000}

    def test_register_lazy_cleans_expired(self, app, fake_redis):
        now = time.time()
        with app.app_context():
            token_store.register_jti(8, "expired", now - 100)
            token_store.register_jti(8, "fresh", now + 600)
        key = token_store.JTIS_KEY.format(user_id=8)
        assert set(fake_redis.zsets[key]) == {"fresh"}

    def test_register_redis_failure_does_not_raise(self, app, fake_redis):
        fake_redis.fail = True
        with app.app_context():
            # 登记是加速层：故障仅告警，登录主流程不被阻断
            token_store.register_jti(9, "jti-x", time.time() + 60)


class TestRemoveJti:
    def test_remove_only_target_member(self, app, fake_redis):
        with app.app_context():
            token_store.register_jti(10, "jti-keep", time.time() + 600)
            token_store.register_jti(10, "jti-drop", time.time() + 600)
            token_store.remove_jti(10, "jti-drop")
        key = token_store.JTIS_KEY.format(user_id=10)
        assert set(fake_redis.zsets[key]) == {"jti-keep"}

    def test_remove_redis_failure_does_not_raise(self, app, fake_redis):
        fake_redis.fail = True
        with app.app_context():
            token_store.remove_jti(11, "jti-y")


class TestRevokeAll:
    def _seed(self, fake_redis, user_id: int, now: float) -> None:
        fake_redis.zadd(
            token_store.JTIS_KEY.format(user_id=user_id),
            {"live-a": now + 300, "live-b": now + 1200, "dead": now - 60},
        )

    def test_revokes_only_unexpired_and_clears_set(self, app, fake_redis):
        now = time.time()
        self._seed(fake_redis, 12, now)
        with app.app_context():
            revoked = token_store.revoke_all(12, now)
        assert revoked == 2
        for jti in ("live-a", "live-b"):
            assert fake_redis.store[scoped_key("auth:blacklist", jti)] == "1"
        key = token_store.JTIS_KEY.format(user_id=12)
        assert key not in fake_redis.zsets  # DEL 集合

    def test_blacklist_ttl_is_ceil_remaining_at_least_one(self, app, fake_redis):
        now = time.time()
        fake_redis.zadd(
            token_store.JTIS_KEY.format(user_id=13), {"near": now + 30.2}
        )
        with app.app_context():
            token_store.revoke_all(13, now)
        assert fake_redis.ttls[scoped_key("auth:blacklist", "near")] == 31

    def test_zrangebyscore_direction_is_now_to_inf(self, app, fake_redis):
        """方向钉死：ZRANGEBYSCORE(key, now, '+inf') 只取未过期（反向即阻断）。"""
        now = time.time()
        self._seed(fake_redis, 14, now)
        with app.app_context():
            revoked = token_store.revoke_all(14, now)
        assert revoked == 2
        assert scoped_key("auth:blacklist", "dead") not in fake_redis.store

    def test_redis_failure_returns_zero_not_raise(self, app, fake_redis):
        now = time.time()
        self._seed(fake_redis, 15, now)
        fake_redis.fail = True
        with app.app_context():
            assert token_store.revoke_all(15, now) == 0
        # 封禁不因加速层失败失败：拉黑集合未写入但登记簿保留原状
        assert "live-a" in fake_redis.zsets[token_store.JTIS_KEY.format(user_id=15)]
