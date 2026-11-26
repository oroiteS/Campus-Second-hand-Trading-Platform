"""Redis 客户端故障快速失败策略测试（b4 联调 F3）。

钉住两件事：
1. **策略对象**：``get_redis`` 构造的客户端显式携带
   ``Retry(NoBackoff(), 0)``（redis-py 8.1 默认为指数退避 × 10 次，
   refused 连接单命令实测 ~3.7–4.5s——降级态延迟根因）；
2. **计时性断言**（宽松阈值）：对未监听端口的单命令在 1s 内以
   ConnectionError 快速返回（本机实测 ~0.3ms；真实容器退避对照由联调
   复测，本阈值只需区分「秒级退避」与「快速失败」两档）。

注：测试绕过 autouse ``fake_redis`` 桩的方式是**顶层 from-import 绑定
原函数对象**（桩只替换模块属性，不影响既有绑定）；连接缓存按用例快照
还原，不污染其他用例。全程不触碰本机真实 Redis（计时用例经 monkeypatch
把 REDIS_PORT 指向确定未监听的端口）。
"""

import socket
import time
from inspect import signature

import pytest
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import ConnectionError as RedisConnectionError

from src.common import redis_client as redis_client_module
from src.common.redis_client import get_redis as real_get_redis  # 原函数绑定
from tests.conftest import FakeRedis


@pytest.mark.parametrize(
    ("method", "args", "kwargs"),
    [
        ("get", (), {"name": "k"}),
        ("set", ("k", "v", 30), {"nx": True}),
        ("set", (), {"name": "k", "value": "v", "ex": 30, "nx": True}),
        ("setex", (), {"name": "k", "time": 30, "value": "v"}),
        ("delete", ("k", "other"), {}),
        ("exists", ("k", "other"), {}),
        ("incr", (), {"name": "k", "amount": 2}),
        ("expire", (), {"name": "k", "time": 30}),
        ("hset", (), {"name": "k", "key": "f", "value": "v", "mapping": {"g": "w"}}),
        ("hgetall", (), {"name": "k"}),
        ("hincrby", (), {"name": "k", "key": "f", "amount": 2}),
        ("hdel", ("k", "f", "g"), {}),
        ("keys", (), {"pattern": "k*"}),
        ("rpush", ("k", "v", "w"), {}),
        ("lpop", (), {"name": "k"}),
        ("llen", (), {"name": "k"}),
        ("lpush", ("k", "v", "w"), {}),
        ("ltrim", (), {"name": "k", "start": 0, "end": 1}),
        ("lrange", (), {"name": "k", "start": 0, "end": 1}),
        ("zadd", (), {"name": "k", "mapping": {"v": 3}}),
        ("zrem", ("k", "v", "w"), {}),
        ("zremrangebyscore", (), {"name": "k", "min": "-inf", "max": 3}),
        ("zrangebyscore", (), {"name": "k", "min": 0, "max": "+inf", "withscores": True}),
        ("zrange", (), {"name": "k", "start": 0, "end": -1, "withscores": True}),
    ],
)
def test_fake_redis_binds_supported_arguments_both_ways(method, args, kwargs):
    real = signature(getattr(Redis, method))
    fake = signature(getattr(FakeRedis, method))
    for source, target in ((real, fake), (fake, real)):
        bound = source.bind(None, *args, **kwargs)
        assert target.bind(*bound.args, **bound.kwargs).arguments == bound.arguments


def test_fake_redis_zset_key_removed_when_empty(fake_redis):
    name = "scores"
    fake_redis.zadd(name, {"first": 1, "second": 2})
    assert fake_redis.zrem(name, "first") == 1
    assert fake_redis.exists(name) == 1
    assert fake_redis.zrem(name, "second") == 1
    assert fake_redis.exists(name) == 0

    fake_redis.zadd(name, {"first": 1, "second": 2})
    assert fake_redis.zremrangebyscore(name, "-inf", 1) == 1
    assert fake_redis.exists(name) == 1
    assert fake_redis.zremrangebyscore(name, "-inf", "+inf") == 1
    assert fake_redis.exists(name) == 0


def test_fake_redis_list_key_removed_when_empty(fake_redis):
    name = "queue"
    fake_redis.rpush(name, "first", "second")
    assert fake_redis.lpop(name) == "first"
    assert fake_redis.exists(name) == 1
    assert fake_redis.lpop(name) == "second"
    assert fake_redis.exists(name) == 0

    fake_redis.lpush(name, "first", "second")
    assert fake_redis.ltrim(name, 0, 0) is True
    assert fake_redis.exists(name) == 1
    assert fake_redis.ltrim(name, 1, -1) is True
    assert fake_redis.exists(name) == 0


def test_fake_redis_hash_key_removed_when_empty(fake_redis):
    name = "fields"
    fake_redis.hset(name, mapping={"first": "1", "second": "2"})
    assert fake_redis.hdel(name, "first") == 1
    assert fake_redis.exists(name) == 1
    assert fake_redis.hdel(name, "second") == 1
    assert fake_redis.exists(name) == 0


@pytest.fixture()
def _isolated_client_cache():
    """连接缓存快照还原：构造出的真实客户端不残留到其他用例。"""
    saved_clients = dict(redis_client_module._clients)
    saved_signatures = dict(redis_client_module._client_signatures)
    yield
    redis_client_module._clients.clear()
    redis_client_module._clients.update(saved_clients)
    redis_client_module._client_signatures.clear()
    redis_client_module._client_signatures.update(saved_signatures)


@pytest.fixture()
def refused_port(app, monkeypatch):
    """把 REDIS_PORT 指向一个确定未监听的本机端口（即关即用，无竞态窗口）。"""
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    monkeypatch.setitem(app.config, "REDIS_PORT", port)
    return port


class TestFailFastRetryPolicy:
    def test_policy_object_no_backoff_zero_retries(self, app, _isolated_client_cache):
        """get_redis 各库构造的客户端均携带 NoBackoff + 0 重试策略。"""
        with app.app_context():
            for offset in (
                redis_client_module.CHAT_DB_OFFSET,
                redis_client_module.REVIEW_DB_OFFSET,
                redis_client_module.PRODUCT_DB_OFFSET,
                redis_client_module.SYSTEM_DB_OFFSET,
            ):
                retry = real_get_redis(offset).get_retry()
                assert retry.get_retries() == 0, f"db_offset={offset} 重试次数须为 0"
                # redis-py 未暴露 backoff 只读接口，测试直读私有属性（策略钉住）
                assert isinstance(retry._backoff, NoBackoff), f"db_offset={offset} 须无退避"

    def test_module_default_matches_fail_fast_constant(self):
        """模块级策略常量即 NoBackoff+0（构造参数与本测试互为对照）。"""
        retry = redis_client_module._FAIL_FAST_RETRY
        assert retry.get_retries() == 0
        assert isinstance(retry._backoff, NoBackoff)

    def test_refused_connection_fails_fast(
        self, app, refused_port, _isolated_client_cache
    ):
        """refused 单命令快速返回（宽松阈值 1s；真实退避对照归联调复测）。"""
        with app.app_context():
            client = real_get_redis(redis_client_module.SYSTEM_DB_OFFSET)
            start = time.perf_counter()
            with pytest.raises(RedisConnectionError):
                client.exists("probe-key")
            elapsed = time.perf_counter() - start
        assert elapsed < 1.0, f"refused 单命令耗时 {elapsed * 1000:.1f}ms，退避未禁用？"
