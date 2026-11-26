"""Embedding 业务客户端（b2be2）：批量向量化与可用性探测，OpenAI 兼容端点。

本模块负责 OpenAI 请求、批量向量化、端点选择和业务降级。

端点按 ``EMBEDDING_MODE`` 分派（语义与 config.py 一致）：

- ``local``（默认）：本地侧车（``EMBEDDING_LOCAL_BASE_URL`` / ``_MODEL``，
  api_key 用占位值——侧车不校验）；
- ``cloud``：云端（``EMBEDDING_BASE_URL`` / ``_API_KEY`` / ``_MODEL``）；
- ``auto``：云端优先，配置缺失、不可达或请求失败时尝试启用的本地侧车。
"""

from __future__ import annotations

import ipaddress
import logging
import socket
from typing import NamedTuple
from urllib.parse import urlparse

from flask import current_app, g

from src.common.deadline import Deadline, call_with_deadline, effective_timeout

# 批量上限（条/次）：超出自动分批（发布单条、rebuild_all 批量共用本入口）
BATCH_SIZE = 32
# 单批请求超时（秒）与失败重试次数（共尝试 1 + RETRIES 次）
TIMEOUT_S = 3.0
RETRIES = 1
PROBE_TIMEOUT_S = TIMEOUT_S
INTERACTIVE_TIMEOUT_S = TIMEOUT_S

logger = logging.getLogger(__name__)


def summarize_error(exc: Exception) -> str:
    """只记录异常类型和合法 HTTP 状态码，避免泄露 SDK 响应正文。"""
    status = getattr(exc, "status_code", None)
    name = type(exc).__name__
    return f"{name} (HTTP {status})" if type(status) is int and 100 <= status <= 599 else name


class _Endpoint(NamedTuple):
    mode: str
    base_url: str
    api_key: str
    model: str


def _is_loopback(base_url: str) -> bool:
    """判断 base_url 是否指向本机回环（与 system_service 同构判定，独立实现——
    common 层禁止反向 import services）。回环端点强制直连、不经系统代理：
    macOS 全局代理会把 127.0.0.1 请求绕去代理，让本地调用不可控。"""
    try:
        host = urlparse(base_url).hostname or ""
    except ValueError:
        return False
    if not host:
        return False
    if host.lower().rstrip(".") == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        try:
            packed = socket.inet_aton(host)
        except OSError:
            return False
        return packed[0] == 127
    if address.is_unspecified:
        return True
    if address.version == 6 and address.ipv4_mapped is not None:
        return address.ipv4_mapped.is_loopback
    return address.is_loopback


def _endpoint_mode() -> str:
    mode = (current_app.config.get("EMBEDDING_MODE") or "local").strip().lower()
    return mode if mode in {"cloud", "auto"} else "local"


def _candidate_endpoints(mode: str) -> list[_Endpoint]:
    """按与健康探测相同的模式和配置条件筛选端点。"""
    config = current_app.config
    candidates = []
    if mode in {"cloud", "auto"}:
        cloud = _Endpoint(
            "cloud",
            (config.get("EMBEDDING_BASE_URL") or "").strip(),
            (config.get("EMBEDDING_API_KEY") or "").strip(),
            (config.get("EMBEDDING_MODEL") or "").strip(),
        )
        if cloud.base_url and cloud.api_key and cloud.model:
            candidates.append(cloud)
    if mode == "local" or (mode == "auto" and config.get("EMBEDDING_LOCAL_ENABLED")):
        local = _Endpoint(
            "local",
            (config.get("EMBEDDING_LOCAL_BASE_URL") or "").strip(),
            "local",  # 本地侧车不校验 api_key，但 OpenAI 客户端要求非空
            (config.get("EMBEDDING_LOCAL_MODEL") or "").strip(),
        )
        if local.base_url and local.model:
            candidates.append(local)
    return candidates


def _request_embeddings(endpoint: _Endpoint, texts: list[str], timeout: float):
    """共享健康探活与业务推理的传输和墙钟时限。"""
    timeout = effective_timeout(timeout)

    def request(deadline: Deadline):
        from openai import DefaultHttpxClient, OpenAI

        http_client = DefaultHttpxClient(
            trust_env=not _is_loopback(endpoint.base_url), timeout=timeout,
        )
        try:
            deadline.close_on_timeout(http_client.close)
            client = OpenAI(
                base_url=endpoint.base_url,
                api_key=endpoint.api_key,
                timeout=timeout,
                max_retries=0,
                http_client=http_client,
            )
            return client.embeddings.create(input=texts, model=endpoint.model)
        finally:
            http_client.close()

    return call_with_deadline(request, timeout)


def ping_endpoint(base_url: str, api_key: str, model: str, timeout: float) -> None:
    if not base_url or not api_key:
        raise ValueError("embedding base_url/api_key 未配置，拒绝发起请求")
    _request_embeddings(_Endpoint("probe", base_url, api_key, model), ["ping"], timeout)


def _embed_batch(
    endpoint: _Endpoint, texts: list[str], *, timeout: float = TIMEOUT_S
) -> list[list[float]]:
    """一次真实向量化请求，重试由调用方控制。"""
    response = _request_embeddings(endpoint, texts, timeout)
    return [item.embedding for item in response.data]


def _embed_at(
    endpoint: _Endpoint, texts: list[str], *, timeout: float, retries: int
) -> list[list[float]]:
    vectors: list[list[float]] = []
    for start in range(0, len(texts), BATCH_SIZE):
        batch = texts[start : start + BATCH_SIZE]
        for attempt in range(retries + 1):
            try:
                vectors.extend(_embed_batch(endpoint, batch, timeout=timeout))
                break
            except Exception as exc:  # noqa: BLE001 - 网络类异常统一重试
                if attempt == retries:
                    raise
                logger.warning(
                    "embedding %s 请求失败（第 %s 次重试前）: %s",
                    endpoint.mode, attempt + 1, summarize_error(exc),
                )
    return vectors


def embed_texts(texts: list[str], *, interactive: bool = False) -> list[list[float]]:
    """按 ``BATCH_SIZE`` 分批，切换端点时重算整批输入，避免混用模型。"""
    if not texts:
        return []
    candidates = _candidate_endpoints(_endpoint_mode())
    g.pop("_embedding_endpoint", None)
    probed = g.pop("_embedding_probe", None)
    if probed in candidates:
        # 沿用本次业务的探测结果，避免对刚判定不可用的云端再次等待超时。
        candidates = candidates[candidates.index(probed) :]
    if not candidates:
        raise ValueError("embedding 端点配置不完整或未启用")
    endpoint, *fallback = candidates
    timeout = INTERACTIVE_TIMEOUT_S if interactive else TIMEOUT_S
    retries = 0 if interactive else RETRIES
    try:
        vectors = _embed_at(endpoint, texts, timeout=timeout, retries=retries)
    except Exception as exc:  # noqa: BLE001 - auto 请求失败时回退
        if not fallback:
            raise
        logger.warning("embedding 云端请求失败，回退本地侧车: %s", summarize_error(exc))
        endpoint = fallback[0]
        vectors = _embed_at(endpoint, texts, timeout=timeout, retries=retries)
    g._embedding_endpoint = endpoint
    return vectors


def active_model() -> str:
    """返回当前上下文成功执行向量化或探测的模型名。"""
    mode = _endpoint_mode()
    if mode == "auto":
        endpoint = g.get("_embedding_endpoint")
        if endpoint not in _candidate_endpoints(mode):
            is_available()
            endpoint = g.get("_embedding_endpoint")
        if endpoint is not None:
            return endpoint.model
    key = "EMBEDDING_LOCAL_MODEL" if mode == "local" else "EMBEDDING_MODEL"
    return (current_app.config.get(key) or "").strip()


def is_available() -> tuple[bool, str]:
    """对候选端点执行真实轻量推理探活（与健康探测超时及模式隔离口径一致）。"""
    mode = _endpoint_mode()
    candidates = _candidate_endpoints(mode)
    g.pop("_embedding_endpoint", None)
    g.pop("_embedding_probe", None)
    reason = "embedding 端点配置不完整或未启用"
    for endpoint in candidates:
        try:
            _embed_batch(endpoint, ["ping"], timeout=PROBE_TIMEOUT_S)
        except Exception as exc:  # noqa: BLE001 - 探测失败时尝试下一端点
            reason = f"embedding {endpoint.mode} 探测失败: {summarize_error(exc)}"
            if endpoint.mode == "cloud" and len(candidates) > 1:
                logger.warning("%s，回退本地侧车", reason)
            else:
                logger.warning("%s", reason)
        else:
            g._embedding_endpoint = endpoint
            if mode == "auto":
                g._embedding_probe = endpoint
            return True, "ok"
    return False, reason
