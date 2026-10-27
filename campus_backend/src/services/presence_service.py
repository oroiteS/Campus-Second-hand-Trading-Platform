"""在线状态服务（b4be）：Redis 在线键 SET / 续期 / DEL 与 ``is_online`` 查询。

在线键 ``chat:online:{user_id}``（STRING ``"1"``，EX ``CHAT_ONLINE_TTL_SECONDS``）：
连接成功 SET、连接级后台任务每 ``CHAT_ONLINE_RENEW_INTERVAL_SECONDS`` 秒
``EXPIRE`` 续期、disconnect DEL、键过期即离线（FR-CHT-06）。

**presence 推送定稿口径**（websocket-事件.md v0.2.0）：``presence:update`` 的
服务端 emit 点恰为 connect / disconnect 各一次，在线键过期**不做**服务端
主动推送——本模块不含任何 emit（对端以前端在线标记超时判定兜底）。

Redis 故障降级（决策点 11）：SET / DEL / EXPIRE 失败仅日志不阻断连接主
流程；``is_online`` 失败返回 None（前端呈「未知」）。
"""

import logging
import threading

from flask import current_app

from src.common import redis_client
from src.common.auth import scoped_key
from src.common.redis_client import CHAT_DB_OFFSET

logger = logging.getLogger(__name__)

# 续期任务停止标志登记：user_id → Event（disconnect set 退出循环）。
# 同 user 复连（多标签页）先停旧任务防泄漏；首连断开会停掉当前任务并 DEL
# 在线键——同 user 双开场景的已知边界（课程演示量级 + 前端超时判定兜底）。
_renew_stops: dict[int, threading.Event] = {}


def online_key(user_id: int) -> str:
    """在线键（需求键表字面，无 school 段——user_id 全局唯一）。"""
    return scoped_key("chat:online", user_id)


def on_connect(user_id: int) -> None:
    """连接成功：SET 在线键 EX TTL + 启动连接级续期任务（句柄登记）。"""
    # 自持 app 对象（非代理）：续期线程无请求上下文，循环内显式 app_context
    app = current_app._get_current_object()
    ttl = app.config["CHAT_ONLINE_TTL_SECONDS"]
    interval = app.config["CHAT_ONLINE_RENEW_INTERVAL_SECONDS"]
    try:
        redis_client.get_redis(CHAT_DB_OFFSET).set(online_key(user_id), "1", ex=ttl)
    except Exception as exc:  # noqa: BLE001 - 降级容忍（连接主流程不受阻）
        logger.warning("在线键写入失败（降级容忍）user_id=%s: %s", user_id, exc)
    old_stop = _renew_stops.pop(user_id, None)
    if old_stop is not None:
        old_stop.set()  # 同 user 重连：先停旧任务防泄漏
    stop = threading.Event()
    _renew_stops[user_id] = stop
    _start_renew_task(user_id, stop, interval, app)


def _start_renew_task(
    user_id: int, stop: threading.Event, interval: int, app
) -> None:
    """以 daemon 线程启动续期循环（连接级任务）。

    不走 ``socketio.start_background_task``：threading 模式下其为普通
    非 daemon 线程，SIGINT 优雅退出会等待活跃连接的续期周期醒来；
    daemon 线程随进程立即退出（审查 S-2）。``stop`` Event 取消机制不变：
    正常 disconnect 仍经 set 精确停任务，daemon 属性只改变进程退出语义。
    循环体 ``stop.wait(interval)`` 周期醒来续期（False=超时继续 / True=已
    停止退出）；线程无请求上下文，续期前显式进入自持 app 上下文
    （``renew`` 内读 ``current_app.config``）。
    """

    def _loop() -> None:
        while not stop.wait(interval):
            with app.app_context():
                renew(user_id)

    threading.Thread(
        target=_loop, name=f"chat-presence-renew-{user_id}", daemon=True
    ).start()


def on_disconnect(user_id: int) -> None:
    """断开：取消续期任务 + DEL 在线键（失败仅日志，等 TTL 自然过期）。"""
    stop = _renew_stops.pop(user_id, None)
    if stop is not None:
        stop.set()
    try:
        redis_client.get_redis(CHAT_DB_OFFSET).delete(online_key(user_id))
    except Exception as exc:  # noqa: BLE001 - 降级容忍
        logger.warning("在线键删除失败（等 TTL 过期）user_id=%s: %s", user_id, exc)


def renew(user_id: int) -> None:
    """在线键 ``EXPIRE`` 续期（后台任务周期调用）。

    键不存在（已被 disconnect DEL 或 TTL 已过）时 EXPIRE 返回 False，静默
    结束——重建键是重连路径（on_connect SET）的职责，续期不越权。
    """
    ttl = current_app.config["CHAT_ONLINE_TTL_SECONDS"]
    try:
        redis_client.get_redis(CHAT_DB_OFFSET).expire(online_key(user_id), ttl)
    except Exception as exc:  # noqa: BLE001 - 降级容忍（键由 TTL 自然过期兜底）
        logger.warning("在线键续期失败（降级容忍）user_id=%s: %s", user_id, exc)


def is_online(user_id: int) -> bool | None:
    """在线键存在性；Redis 故障返回 None（前端呈「未知」，决策点 11）。

    返回 None 的降级分支无任何推送副作用（presence emit 点定稿恰为
    connect/disconnect 两处，在线键过期不主动推送）。
    """
    try:
        return bool(redis_client.get_redis(CHAT_DB_OFFSET).exists(online_key(user_id)))
    except Exception as exc:  # noqa: BLE001 - 降级呈「未知」
        logger.warning("在线状态查询失败（呈「未知」）user_id=%s: %s", user_id, exc)
        return None
