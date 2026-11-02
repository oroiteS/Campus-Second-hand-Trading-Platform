"""E1 exploratory fail-fast probe: a lock-held Socket.IO emit is not callback-safe.

This intentionally tests the naive candidate, not a production gate. A negative
result blocks E1; it does not prove that every possible gate is impossible.
Run from campus_backend with the worktree's isolated configuration.
"""

import threading
import time
from importlib.metadata import version

import redis
import socketio as socketio_client
from flask import Flask, request
from flask_socketio import SocketIO
from werkzeug.serving import make_server

from src.config import Config


def main():
    assert Config.PORT == 5010
    assert Config.DB_TABLE_PREFIX == "b5be-"
    assert Config.REDIS_DB_BASE == 4
    assert Config.MONGO_DB == "campus_market_b5be"
    assert Config.CHROMA_COLLECTION_SUFFIX == "b5be"
    assert version("Flask-SocketIO") == "5.7.0"
    r = redis.Redis(
        host=Config.REDIS_HOST,
        port=Config.REDIS_PORT,
        password=Config.REDIS_PASSWORD or None,
        db=4,
        socket_connect_timeout=2,
        socket_timeout=2,
    )
    assert r.ping()
    r.close()
    print("redis db4: real PING succeeded; no redis writes", flush=True)

    app = Flask(__name__)
    sio = SocketIO(app, async_mode="threading", logger=False, engineio_logger=False)
    gate = threading.Lock()
    sids = []
    callback_saw_locked_gate = threading.Event()

    @sio.on("connect")
    def connected():
        sids.append(request.sid)

    @sio.on("disconnect")
    def disconnected(reason):
        acquired = gate.acquire(blocking=False)
        if acquired:
            gate.release()
        else:
            callback_saw_locked_gate.set()

    server = make_server("127.0.0.1", 5010, app, threaded=True)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    clients = [socketio_client.Client(), socketio_client.Client()]
    try:
        for client in clients:
            client.connect("http://127.0.0.1:5010", transports=["websocket"], wait_timeout=5)
        assert len(sids) == 2 and clients[0].connected and clients[1].connected
        print("threading server and two real websocket clients connected", flush=True)
        original_emit = sio.emit

        def injected_emit(event, data=None, **kwargs):
            # Simulate an emit hook invoking library operations synchronously.
            # The actual server manager executes enter_room/disconnect; the
            # disconnect handler above observes whether the gate can re-enter.
            sid = kwargs["to"]
            sio.server.enter_room(sid, "e1-probe", namespace="/")
            sio.server.disconnect(sid, namespace="/")
            return original_emit(event, data, **kwargs)

        sio.emit = injected_emit
        with gate:
            sio.emit("e1-probe", {"probe": True}, to=sids[0])
        assert callback_saw_locked_gate.is_set()
        print(
            "FAIL injected candidate: real disconnect handler ran synchronously while gate held; "
            "a blocking gate reacquire would deadlock", flush=True
        )
        # Real library path, no monkeypatch: expire the other live socket's ping,
        # then invoke the original emit under the same candidate lock. Engine.IO
        # checks the timeout during send and invokes the disconnect handler.
        sio.emit = original_emit
        callback_saw_locked_gate.clear()
        eio_sid = sio.server.manager.eio_sid_from_sid(sids[1], "/")
        engine_socket = sio.server.eio.sockets[eio_sid]
        engine_socket.last_ping = time.time() - sio.server.eio.ping_timeout - 10
        with gate:
            sio.emit("e1-ping-timeout", {"probe": True}, to=sids[1])
        assert callback_saw_locked_gate.is_set()
        print(
            "FAIL native emit candidate: real expired ping synchronously entered disconnect "
            "while the gate was held; no emit monkeypatch", flush=True
        )
        print(
            "E1 NOT PASSED: remaining five scenarios and transmission boundary unproven",
            flush=True,
        )
        return 1
    finally:
        for client in clients:
            if client.connected:
                client.disconnect()
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
