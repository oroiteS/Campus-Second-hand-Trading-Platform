"""按配置懒加载 Chroma 商品向量集合，并限制同步调用的墙钟耗时。"""

from __future__ import annotations

import logging
from threading import Lock
from typing import Any

import httpx
from flask import current_app

from src.common.deadline import Deadline, call_with_deadline

logger = logging.getLogger(__name__)

TIMEOUT_S = 3.0
_lock = Lock()
_client: Any = None
_signature: tuple[str, int, str] | None = None
_collection: Any = None


def _open_client(host: str, port: int, deadline: Deadline) -> Any:
    from chromadb.api.client import Client
    from chromadb.config import Settings

    sessions: list[httpx.Client] = []
    close_lock = Lock()

    class _BoundedClient(Client):
        """沿用 HttpClient 的同步实现，在构造阶段的首次请求前设置传输超时。"""

        def _bound_session(self, session: httpx.Client) -> None:
            if session not in sessions:
                sessions.append(session)
                session.timeout = httpx.Timeout(TIMEOUT_S)
                deadline.close_on_timeout(session.close)

        def get_user_identity(self):
            self._bound_session(self._server._session)
            return super().get_user_identity()

        def _validate_tenant_database(self, tenant, database):
            self._bound_session(self._admin_client._server._session)
            return super()._validate_tenant_database(tenant, database)

        def close(self) -> None:
            with close_lock:
                try:
                    for session in sessions:
                        session.close()
                finally:
                    super().close()

    settings = Settings(
        chroma_api_impl="chromadb.api.fastapi.FastAPI",
        chroma_server_host=host,
        chroma_server_http_port=port,
        chroma_server_ssl_enabled=False,
        chroma_server_headers=None,
    )
    try:
        return _BoundedClient(settings=settings)
    except BaseException:
        for session in sessions:
            session.close()
        raise


def _discard_client(client) -> None:
    global _client, _collection
    try:
        client.close()
    finally:
        with _lock:
            if _client is client:
                _client = _collection = None


def _ensure_client(signature: tuple[str, int, str], deadline: Deadline) -> Any:
    """调用方持有锁，建连前检查排队请求是否已经超时。"""
    global _client, _signature, _collection
    deadline.check()
    if _client is None or _signature != signature:
        if _client is not None:
            _client.close()
            _client = _collection = None
        _client = _open_client(signature[0], signature[1], deadline)
        _signature = signature
    return _client


def _config_signature() -> tuple[str, int, str]:
    config = current_app.config
    return config["CHROMA_HOST"], config["CHROMA_PORT"], config["CHROMA_COLLECTION_SUFFIX"]


class _Collection:
    def __init__(self, client, collection) -> None:
        self._client = client
        self._collection = collection

    def __getattr__(self, name):
        attribute = getattr(self._collection, name)
        if name not in ("count", "query"):
            return attribute

        def call(*args, **kwargs):
            def operation(deadline):
                deadline.close_on_timeout(lambda: _discard_client(self._client))
                return attribute(*args, **kwargs)

            return call_with_deadline(operation, TIMEOUT_S)

        return call


def get_collection() -> Any:
    """获取或创建余弦距离商品向量集合。建连和取集合共用一次截止时间。"""
    signature = _config_signature()

    def get(deadline: Deadline) -> Any:
        global _collection
        with _lock:
            client = _ensure_client(signature, deadline)
            if _collection is None:
                deadline.close_on_timeout(lambda: _discard_client(client))
                collection = client.get_or_create_collection(
                    name=f"product_vectors{signature[2]}",
                    metadata={"hnsw:space": "cosine"},
                )
                deadline.check()
                _collection = _Collection(client, collection)
            return _collection

    return call_with_deadline(get, TIMEOUT_S)


def delete_collection() -> None:
    """删除商品向量集合，只有集合不存在时可以继续重建。"""
    from chromadb.errors import NotFoundError

    signature = _config_signature()
    name = f"product_vectors{signature[2]}"

    def delete(deadline: Deadline) -> None:
        global _collection
        with _lock:
            client = _ensure_client(signature, deadline)
            deadline.close_on_timeout(lambda: _discard_client(client))
            try:
                client.delete_collection(name=name)
            except NotFoundError:
                logger.info("Chroma 集合尚不存在: %s", name)
            finally:
                _collection = None

    call_with_deadline(delete, TIMEOUT_S)


def get_heartbeat(host: str, port: int) -> None:
    """以独立连接探活，建连与 heartbeat 共用同一截止时间。"""

    def heartbeat(deadline: Deadline) -> None:
        client = _open_client(host, port, deadline)
        try:
            deadline.check()
            client.heartbeat()
        finally:
            client.close()

    call_with_deadline(heartbeat, TIMEOUT_S)
