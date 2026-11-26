"""用回环 HTTP 桩验证真实 SDK 的慢首包和持续慢响应。"""

import json
import time
from collections.abc import Callable
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread

import pytest

from src.common import chroma_client, deadline, embedding_client
from src.services import system_service

_GET_COLLECTION = chroma_client.get_collection
_EMBEDDING_FUNCTIONS = {
    name: getattr(embedding_client, name)
    for name in ("is_available", "embed_texts", "active_model")
}


@pytest.fixture()
def http_stub():
    stop = Event()
    servers = []

    def start(respond: Callable):
        class Handler(BaseHTTPRequestHandler):
            def handle_request(self):
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                with suppress(BrokenPipeError, ConnectionResetError):
                    respond(self, stop)

            do_GET = do_POST = handle_request

            def log_message(self, *_args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=server.serve_forever, daemon=True, kwargs={"poll_interval": 0.05}).start()
        servers.append(server)
        return server.server_port

    yield start
    stop.set()
    for server in servers:
        server.shutdown()
        server.server_close()


def _send_json(handler, data, status=200):
    body = json.dumps(data).encode()
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _healthy_other_databases(monkeypatch):
    for name in ("_ping_mysql", "_ping_mongodb", "_ping_redis"):
        monkeypatch.setattr(system_service, name, lambda *_args: None)


@pytest.fixture()
def viewer_headers(db_create_all, school_fixtures, user_factory, make_auth_header):
    user = user_factory(school_id=school_fixtures.multi.id, auth_status="approved")
    return make_auth_header(user["id"])


@pytest.mark.parametrize("slow_step", ["auth/identity", "count", "query"])
def test_slow_chroma_returns_degraded_before_five_seconds(
    app, client, viewer_headers, fake_redis, fake_mongo, fake_embedding,
    http_stub, monkeypatch, slow_step,
):
    seen = []
    collection_id = "00000000-0000-0000-0000-000000000123"
    tenant = "default_tenant"
    database = "default_database"

    def respond(handler, stop):
        path = handler.path.partition("?")[0]
        seen.append(path)
        if path.endswith(f"/{slow_step}") or path.endswith("/heartbeat"):
            stop.wait(16)
            _send_json(handler, {"message": "slow upstream"}, 503)
        elif path.endswith("/auth/identity"):
            _send_json(handler, {"user_id": "test", "tenant": tenant, "databases": [database]})
        elif path.endswith(f"/tenants/{tenant}"):
            _send_json(handler, {"name": tenant})
        elif path.endswith(f"/databases/{database}"):
            _send_json(handler, {"id": collection_id, "name": database, "tenant": tenant})
        elif path.endswith("/collections"):
            _send_json(handler, {
                "id": collection_id, "name": "product_vectors", "configuration_json": {},
                "schema": None, "metadata": {"hnsw:space": "cosine"}, "dimension": 1024,
                "tenant": tenant, "database": database,
            })
        else:
            _send_json(handler, {"message": f"unexpected path {path}"}, 404)

    app.config.update(CHROMA_HOST="127.0.0.1", CHROMA_PORT=http_stub(respond))
    monkeypatch.setattr(chroma_client, "_client", None)
    monkeypatch.setattr(chroma_client, "_collection", None)
    monkeypatch.setattr(chroma_client, "_signature", None)
    monkeypatch.setattr(chroma_client, "get_collection", _GET_COLLECTION)
    _healthy_other_databases(monkeypatch)
    app.config.update(
        EMBEDDING_MODE="local", EMBEDDING_LOCAL_BASE_URL="http://127.0.0.1:1/v1",
        EMBEDDING_LOCAL_MODEL="fake-embedding-model",
    )
    monkeypatch.setattr(system_service, "_embedding_ping", lambda *args: None)
    business_url = "/api/products/search?q=键盘" if slow_step == "query" else (
        "/api/recommendations/home"
    )
    for url in ("/api/health", business_url):
        started = time.monotonic()
        response = client.get(url, headers=viewer_headers)
        assert time.monotonic() - started < 5
        assert response.status_code == 200
        data = response.get_json()["data"]
        if url == "/api/health":
            assert data["status"] == "degraded"
            assert data["services"]["chroma"]["status"] == "down"
        else:
            assert data["degraded"] is True
    assert any(path.endswith(f"/{slow_step}") for path in seen)
    if slow_step != "auth/identity":
        assert any(path.endswith("/heartbeat") for path in seen)


@pytest.mark.parametrize(
    "url, mode",
    [
        ("/api/health", "auto"),
        ("/api/products/search?q=键盘", "auto"),
        ("/api/recommendations/home", "auto"),
        ("/api/health", "local"),
    ],
)
def test_slow_drip_embedding_is_cut_off(
    app, client, viewer_headers, fake_redis, fake_mongo, http_stub, monkeypatch, url, mode,
):
    seen = []

    def drip(handler, stop):
        seen.append(handler.path)
        handler.send_response(503)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", "8")
        handler.end_headers()
        for _ in range(8):
            handler.wfile.write(b" ")
            handler.wfile.flush()
            if stop.wait(2.05):
                break

    port = http_stub(drip)
    app.config.update(
        EMBEDDING_MODE=mode, EMBEDDING_BASE_URL=f"http://127.0.0.1:{port}/cloud",
        EMBEDDING_API_KEY="fixture", EMBEDDING_MODEL="cloud",
        EMBEDDING_LOCAL_ENABLED=True, EMBEDDING_LOCAL_BASE_URL=f"http://127.0.0.1:{port}/local",
        EMBEDDING_LOCAL_MODEL="local",
    )
    _healthy_other_databases(monkeypatch)
    monkeypatch.setattr(system_service, "_ping_chroma", lambda *args: None)
    for name, function in _EMBEDDING_FUNCTIONS.items():
        monkeypatch.setattr(embedding_client, name, function)

    started = time.monotonic()
    response = client.get(url, headers=viewer_headers)
    assert time.monotonic() - started < (6.5 if mode == "auto" else 3.5)
    assert response.status_code == 200
    data = response.get_json()["data"]
    if url == "/api/health":
        assert data["status"] == "degraded" and data["embedding"]["status"] == "down"
    else:
        assert data["degraded"] is True
    assert seen == (
        ["/cloud/embeddings", "/local/embeddings"] if mode == "auto" else ["/local/embeddings"]
    )


def test_all_health_probes_share_one_wall_clock_budget(client, app, monkeypatch):
    stop = Event()

    def stall(*args):
        stop.wait(16)

    app.config.update(
        EMBEDDING_MODE="local",
        EMBEDDING_LOCAL_BASE_URL="http://127.0.0.1:1/v1",
        EMBEDDING_LOCAL_MODEL="local",
    )
    for name in ("mysql", "mongodb", "redis", "chroma"):
        monkeypatch.setattr(system_service, f"_ping_{name}", stall)
    monkeypatch.setattr(system_service, "_embedding_ping", stall)
    try:
        started = time.monotonic()
        response = client.get("/api/health")
        assert time.monotonic() - started < 5
        assert response.status_code == 200
        data = response.get_json()["data"]
        assert data["status"] == "degraded"
        assert {entry["status"] for entry in data["services"].values()} == {"down"}
        assert data["embedding"]["status"] == "down"
    finally:
        stop.set()


def test_nested_request_budget_restores_deadline_and_short_circuits(app, monkeypatch):
    now = 100.0
    monkeypatch.setattr(deadline, "monotonic", lambda: now)
    assert deadline.effective_timeout(3.0) == 3.0
    with app.app_context():
        with deadline.request_budget(10.0):
            now = 108.0
            with deadline.request_budget(5.0):
                assert deadline.effective_timeout(3.0) == 2.0
            with (
                pytest.raises(TimeoutError, match="request deadline exceeded"),
                deadline.request_budget(1.0),
            ):
                now = 109.0
                deadline.call_with_deadline(lambda _: pytest.fail("unexpected call"), 3.0)
            assert deadline.effective_timeout(3.0) == 1.0
        assert deadline.effective_timeout(3.0) == 3.0


def test_warm_home_shares_mongo_embedding_and_chroma_budget(
    app, client, db_create_all, school_fixtures, user_factory, make_auth_header,
    fake_redis, fake_mongo, monkeypatch, http_stub, record_property,
):
    stages = []
    collection_id = "00000000-0000-0000-0000-000000000123"
    tenant = "default_tenant"
    database = "default_database"

    def respond(handler, stop):
        path = handler.path.partition("?")[0]
        if path.endswith("/cloud/embeddings") or path.endswith("/query"):
            stages.append("query" if path.endswith("/query") else "cloud")
            stop.wait(16)
            return
        if path.endswith("/local/embeddings"):
            stages.append("local")
            stop.wait(2.6)
            payload = {
                "object": "list", "model": "local",
                "data": [{"object": "embedding", "index": 0, "embedding": [1.0, 0.0]}],
                "usage": {"prompt_tokens": 1, "total_tokens": 1},
            }
        elif path.endswith("/auth/identity"):
            payload = {"user_id": "test", "tenant": tenant, "databases": [database]}
        elif path.endswith(f"/tenants/{tenant}"):
            payload = {"name": tenant}
        elif path.endswith(f"/databases/{database}"):
            payload = {"id": collection_id, "name": database, "tenant": tenant}
        elif path.endswith("/collections"):
            stages.append("collection")
            stop.wait(2.6)
            payload = {
                "id": collection_id, "name": "product_vectors", "configuration_json": {},
                "schema": None, "metadata": {"hnsw:space": "cosine"}, "dimension": 1024,
                "tenant": tenant, "database": database,
            }
        elif path.endswith("/count"):
            stages.append("count")
            stop.wait(2.7)
            payload = 1
        else:
            _send_json(handler, {"message": f"unexpected path {path}"}, 404)
            return
        _send_json(handler, payload)

    port = http_stub(respond)
    app.config.update(
        EMBEDDING_MODE="auto", EMBEDDING_API_KEY="fixture", EMBEDDING_MODEL="cloud",
        EMBEDDING_LOCAL_ENABLED=True, EMBEDDING_LOCAL_MODEL="local",
        EMBEDDING_BASE_URL=f"http://127.0.0.1:{port}/cloud",
        EMBEDDING_LOCAL_BASE_URL=f"http://127.0.0.1:{port}/local",
        CHROMA_HOST="127.0.0.1", CHROMA_PORT=port,
    )
    for name, function in _EMBEDDING_FUNCTIONS.items():
        monkeypatch.setattr(embedding_client, name, function)
    for name in ("_client", "_collection", "_signature"):
        monkeypatch.setattr(chroma_client, name, None)
    monkeypatch.setattr(chroma_client, "get_collection", _GET_COLLECTION)

    school_id = school_fixtures.multi.id
    user_id = user_factory(school_id=school_id, auth_status="approved")["id"]
    profiles = fake_mongo["user_profiles"]
    profiles.insert_one({"user_id": user_id, "vector": [1.0, 0.0], "model": "local"})
    fake_redis.setex(
        f"product:home:{school_id}:{user_id}", 300, json.dumps({"model": "local", "items": []}),
    )
    find_one = profiles.find_one

    def slow_find_one(*args, **kwargs):
        stages.append("mongo")
        time.sleep(1.8)
        return find_one(*args, **kwargs)

    monkeypatch.setattr(profiles, "find_one", slow_find_one)
    headers = make_auth_header(user_id)
    started = time.monotonic()
    response = client.get("/api/recommendations/home", headers=headers)
    elapsed = time.monotonic() - started
    record_property("home_elapsed_seconds", elapsed)
    assert response.status_code == 200
    assert response.get_json()["data"]["degraded"] is True
    assert elapsed < 12.0
    assert stages == ["mongo", "cloud", "local", "collection"]
