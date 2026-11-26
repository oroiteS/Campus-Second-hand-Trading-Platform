"""墙钟截止与阻塞式依赖请求的超时清理。"""

from collections.abc import Callable, Iterator
from concurrent.futures import Future, wait
from contextlib import contextmanager
from threading import Event, Lock, Thread
from time import monotonic

from flask import g, has_app_context


@contextmanager
def request_budget(total_seconds: float) -> Iterator[None]:
    """Share an absolute deadline across synchronous dependency calls."""
    if not has_app_context():
        yield
        return

    previous = g.get("_request_deadline")
    expires_at = monotonic() + total_seconds
    g._request_deadline = min(expires_at, previous) if previous is not None else expires_at
    try:
        yield
    finally:
        if previous is None:
            g.pop("_request_deadline", None)
        else:
            g._request_deadline = previous


def effective_timeout(step_timeout: float) -> float:
    expires_at = g.get("_request_deadline") if has_app_context() else None
    if expires_at is None:
        return step_timeout
    remaining = expires_at - monotonic()
    if remaining <= 0:
        raise TimeoutError("request deadline exceeded")
    return min(step_timeout, remaining)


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
    # Capture the start first so the worker's wait cannot extend the request deadline.
    started_at = monotonic()
    expires_at = started_at + effective_timeout(timeout)
    deadline = Deadline()
    future = submit_daemon(lambda: operation(deadline))
    if not wait([future], timeout=max(0, expires_at - monotonic())).done:
        deadline.expire()
        raise TimeoutError("依赖请求超过墙钟时限")
    return future.result()
