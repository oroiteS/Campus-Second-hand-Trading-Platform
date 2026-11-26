"""启动入口的 Socket.IO 参数回归测试。"""

import runpy
from unittest.mock import Mock

from src.common.socketio import socketio


def test_main_disables_reloader_in_debug_mode(app, monkeypatch):
    app.config["DEBUG"] = True
    run = Mock()
    monkeypatch.setattr("src.app.create_app", lambda: app)
    monkeypatch.setattr(socketio, "run", run)

    runpy.run_module("main")["main"]()

    run.assert_called_once_with(
        app,
        host=app.config["HOST"],
        port=app.config["PORT"],
        debug=True,
        use_reloader=False,
        allow_unsafe_werkzeug=True,
    )
