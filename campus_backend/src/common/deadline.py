"""墙钟截止与阻塞式依赖请求的超时清理。"""

from collections.abc import Callable
from concurrent.futures import Future, wait
from threading import Event, Lock, Thread
from time import monotonic


def submit_daemon[T](operation: Callable[[], T]) -> Future[T]:
    """执行阻塞调用，调用方无需等待超时线程退出。"""
    future: Future[T] = Future()

    def run() -> None:
        try:
            future.set_result(operation())
        except BaseException as exc:
            future.set_exception(exc)

    Thread(target=run, daemon=True).start()
    return future


class Deadline:
    def __init__(self) -> None:
        self._expired = Event()
        self._lock = Lock()
        self._closers: list[Callable[[], None]] = []

    def check(self) -> None:
        if self._expired.is_set():
            raise TimeoutError("依赖请求超过墙钟时限")

    def close_on_timeout(self, close: Callable[[], None]) -> None:
        with self._lock:
            if not self._expired.is_set():
                self._closers.append(close)
                return
        submit_daemon(close)
        self.check()

    def expire(self) -> None:
        with self._lock:
            self._expired.set()
            for close in self._closers:
                # SDK 清理也可能阻塞，独立执行以守住调用方的截止时间。
                submit_daemon(close)
            self._closers.clear()


def call_with_deadline[T](operation: Callable[[Deadline], T], timeout: float) -> T:
    expires_at = monotonic() + timeout
    deadline = Deadline()
    future = submit_daemon(lambda: operation(deadline))
    if not wait([future], timeout=max(0, expires_at - monotonic())).done:
        deadline.expire()
        raise TimeoutError("依赖请求超过墙钟时限")
    return future.result()
