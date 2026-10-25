"""订单支付超时扫描线程（b3be）：对齐 ``vector_retry_worker`` 先例。

每 ``ORDER_SWEEP_INTERVAL_SECONDS`` 秒一轮 ``order_service.close_expired``
（每单独立事务、单单失败跳过），由 ``create_app()`` 按
``ORDER_TIMEOUT_SWEEPER``（默认开）条件启动，TESTING 跳过。线程自带应用
上下文与异常兜底，任何单轮失败不影响下一轮；``sweep_once`` 可独立调用
供测试（注入虚拟时钟由 service 层 ``close_expired(now=...)`` 承担）。
"""

from __future__ import annotations

import logging
import threading
import time

from flask import Flask

from src.services import order_service

logger = logging.getLogger(__name__)


def sweep_once(app: Flask) -> int:
    """单轮扫描：返回本轮关闭订单数（自建应用上下文）。"""
    with app.app_context():
        return order_service.close_expired()


def start_worker(app: Flask) -> threading.Thread:
    """启动 daemon 扫描线程（间隔读 ``ORDER_SWEEP_INTERVAL_SECONDS`` 配置）。"""

    def _loop() -> None:
        while True:
            time.sleep(app.config["ORDER_SWEEP_INTERVAL_SECONDS"])
            try:
                closed = sweep_once(app)
                if closed:
                    logger.info("支付超时扫描轮完成，关闭 %s 单", closed)
            except Exception:  # noqa: BLE001 - 线程常驻：单轮失败仅日志
                logger.exception("订单超时扫描线程单轮异常")

    thread = threading.Thread(target=_loop, name="order-timeout-sweeper", daemon=True)
    thread.start()
    return thread
