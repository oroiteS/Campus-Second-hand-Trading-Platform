"""jti 登记簿（横切件；Redis 系统库 = ``REDIS_DB_BASE + 3``）。

封禁双保险的**加速层**（R2/B6 + R5/B7 重定性）：读取已登记的未过期 jti
逐个写入既有 ``auth:blacklist:{jti}``（与登出拉黑**同键同语义**）后清空
登记集合——作用只是让被拉黑令牌在权威层拦截前即以 ``401/1003`` 返回
（省一次到版本比对的业务处理）。**拒绝语义由持久版本层
（``users.token_version``）+ ``common/auth`` 汇合点检查兜死**：
未登记 jti、登记竞态、Redis 故障三场景全部在版本比对处被拒，
``revoke_all`` 失败不阻断封禁（降级只影响 1003/2006 的返回时点与文案）。

键家族 ``auth:`` 无 school 段（用户 id 全局唯一，与 b4 chat 键同口径备案）。
"""

import math
import time
from typing import TYPE_CHECKING

from flask import current_app

from src.common import redis_client
from src.common.auth import scoped_key

if TYPE_CHECKING:
    from redis import Redis

# jti 登记集合键模板：ZSET（member=jti，score=令牌过期时间戳 epoch 秒）
JTIS_KEY = "auth:user_jtis:{user_id}"


def _jtis_key(user_id: int) -> str:
    return JTIS_KEY.format(user_id=user_id)


def register_jti(user_id: int, jti: str, expires_at: float) -> None:
    """登录成功后调用：ZADD + 惰性清理已过期条目 + 按最大过期时间设 TTL 兜底。

    Redis 故障仅告警（登记是加速层，拒绝语义由版本层保证，登录主流程
    不因登记失败失败）。
    """
    now = time.time()
    try:
        client: Redis = redis_client.get_redis()
        key = _jtis_key(user_id)
        client.zadd(key, {jti: expires_at})
        client.zremrangebyscore(key, "-inf", now)
        max_score = client.zrange(key, -1, -1, withscores=True)
        if max_score:
            ttl = max(int(math.ceil(float(max_score[0][1]) - now)), 1)
            client.expire(key, ttl)
    except Exception as exc:  # noqa: BLE001 - 加速层降级：仅告警
        current_app.logger.warning(
            "jti 登记失败（降级：版本层兜底）user_id=%s: %s", user_id, exc
        )


def remove_jti(user_id: int, jti: str) -> None:
    """登出时调用：ZREM 移除登记（登出黑名单由既有 logout 路径写入）。"""
    try:
        redis_client.get_redis().zrem(_jtis_key(user_id), jti)
    except Exception as exc:  # noqa: BLE001 - 加速层降级：仅告警
        current_app.logger.warning(
            "jti 移除失败（降级容忍）user_id=%s: %s", user_id, exc
        )


def revoke_all(user_id: int, now: float) -> int:
    """返回拉黑数量。Redis 不可用时保留原有的返回契约。"""
    revoked, failed = revoke_all_with_status(user_id, now)
    return 0 if failed else revoked


def revoke_all_with_status(user_id: int, now: float) -> tuple[int, bool]:
    """封禁时拉黑未过期 jti，返回实际拉黑数量与 Redis 清理失败标志。

    - ``ZRANGEBYSCORE(key, now, '+inf')`` 取**未过期**条目（方向钉死）；
    - 逐个 ``SET auth:blacklist:{jti}``（TTL = ``ceil(score - now) ≥ 1``
      秒，与既有登出拉黑同键同语义）→ ``DEL`` 集合；
    - Redis 故障告警（拒绝语义由版本层 + 汇合点保证）。
    """
    revoked = 0
    try:
        client: Redis = redis_client.get_redis()
        key = _jtis_key(user_id)
        rows = client.zrangebyscore(key, now, "+inf", withscores=True)
        for jti, score in rows:
            ttl = max(int(math.ceil(float(score) - now)), 1)
            client.setex(scoped_key("auth:blacklist", jti), ttl, "1")
            revoked += 1
        client.delete(key)
        return revoked, False
    except Exception as exc:  # noqa: BLE001 - 降级边界（R5/B7）：不阻断封禁
        current_app.logger.warning(
            "revoke_all 失败（降级：版本层兜底）user_id=%s: %s", user_id, exc
        )
        return revoked, True
