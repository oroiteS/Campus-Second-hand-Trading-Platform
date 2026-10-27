"""Redis 客户端：懒初始化、按库偏移缓存连接（0-3 四库一组）。

全项目仅本模块 import redis；其他模块一律经 ``get_redis(db_offset)``
取用。库号分配约定（项目规范「数据与端口隔离」）：自 ``REDIS_DB_BASE``
起 4 库一组——0 聊天 / 1 评价 / 2 商品 / 3 系统。系统库固定 +3：登录
限流 ``rate:login:{ip}`` 与 jti 黑名单 ``auth:blacklist:{jti}`` 落这里；
商品库 +2：商品 detail/category 缓存（b2be）；向量重试队列落系统库
+3（b2be2，任务卡「向量同步」节钉死）；评价库 +1（b3be：评价列表 /
统计缓存）；聊天库 +0（b4be：``chat:conv:{id}:recent`` / ``chat:conv:
{id}:meta`` / ``chat:online:{user_id}`` 三类键，需求键表字面无 school 段
——会话 id 全局唯一替代 school 前缀，b3 批次审查 S-3 同族备案）。

b4 联调 F3：客户端构造显式故障快速失败重试策略（``_FAIL_FAST_RETRY``，
NoBackoff + 0 重试）——降级语义由调用方各自承担（既有约定），本模块只
保证「失败尽快暴露」，不改变任何调用方的降级口径。
"""

import redis as redis_lib
from flask import current_app
from redis.backoff import NoBackoff
from redis.retry import Retry

# 聊天库相对 REDIS_DB_BASE 的偏移（b4be：recent/meta/online 三类键）
CHAT_DB_OFFSET = 0
# 系统库相对 REDIS_DB_BASE 的偏移（既有 b1 调用点 get_redis() 的默认值）
SYSTEM_DB_OFFSET = 3
# 商品库相对 REDIS_DB_BASE 的偏移
PRODUCT_DB_OFFSET = 2
# 评价库相对 REDIS_DB_BASE 的偏移（b3：评价列表/统计缓存）
REVIEW_DB_OFFSET = 1
# 一组 4 库的合法偏移域
_DB_OFFSET_RANGE = range(0, 4)

# 故障快速失败重试策略（b4 联调 F3）：redis-py 8.1 默认
# Retry(ExponentialWithJitterBackoff, 10)，对 refused 连接单命令实测
# ~3.7–4.5s（退避主导，socket_connect_timeout 不约束重试路径）——降级态
# 会话列表 13.9s，前端 axios 必超时，「降级回源不影响核心链路」在前端
# 体感上不成立。显式 NoBackoff + 0 重试：失败立即抛出（实测 ~0.3ms），
# 各调用方既有降级语义（fail-open / 回源 / 仅日志）不变；正常路径零变化
# （重试仅作用于失败场景）。不再叠加故障短熔：修复后残留成本 = 每次
# 调用一次立即被拒的 TCP 连接尝试（本机 refused 亚毫秒；对端黑洞场景由
# socket_connect_timeout=1.0 上界），熔断引入的模块级状态与测试隔离复杂度
# 相对收益不成比例（b1–b3 共用横切件，改动面就小不就大）。
_FAIL_FAST_RETRY = Retry(NoBackoff(), 0)

# 懒初始化的连接池：offset → (client, 建库签名)；配置变化时按 offset 重建
_clients: dict[int, redis_lib.Redis] = {}
_client_signatures: dict[int, tuple[str, int, str, int]] = {}


def get_redis(db_offset: int = SYSTEM_DB_OFFSET) -> redis_lib.Redis:
    """返回指定偏移库的 Redis 客户端；需在应用上下文内调用（读 app.config）。

    b1 既有 ``get_redis()`` 调用点等价于 ``db_offset=3``（系统库），行为
    不变。连接惰性建立：本函数不触网，Redis 不可用时首次真实命令才报错，
    由调用方按各自的降级语义处理（黑名单 fail-open、限流放行、缓存降级）。

    b4 联调 F3：构造显式携带 ``_FAIL_FAST_RETRY``（NoBackoff + 0 重试），
    故障时快速失败；其余连接参数（超时双件 / decode_responses）不变。
    """
    if db_offset not in _DB_OFFSET_RANGE:
        raise ValueError(f"db_offset 必须在 0-3 内（聊天/评价/商品/系统），收到 {db_offset}")
    config = current_app.config
    signature = (
        config["REDIS_HOST"],
        config["REDIS_PORT"],
        config["REDIS_PASSWORD"],
        config["REDIS_DB_BASE"] + db_offset,
    )
    cached = _clients.get(db_offset)
    if cached is None or _client_signatures.get(db_offset) != signature:
        cached = redis_lib.Redis(
            host=signature[0],
            port=signature[1],
            password=signature[2] or None,
            db=signature[3],
            decode_responses=True,
            socket_connect_timeout=1.0,
            socket_timeout=1.0,
            retry=_FAIL_FAST_RETRY,
        )
        _clients[db_offset] = cached
        _client_signatures[db_offset] = signature
    return cached
