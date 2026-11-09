"""应用入口：仅 import + main()。

模块级 ``app = create_app()`` 供 WSGI 服务器与 Flask CLI
（``flask --app main ...``，迁移命令即经此入口）引用；迁移 CLI 路径
不进 ``main()``，不受 ``socketio.run`` 改造影响。
"""

from src.app import create_app

app = create_app()


def main() -> None:
    from src.common.socketio import socketio

    # b4be：app.run → socketio.run（WebSocket 升级要求）。开发定位：
    # werkzeug 下运行 Socket.IO 需 allow_unsafe_werkzeug=True（队列限制，
    # 生产换 eventlet/gunicorn 时不传该参数）；debug 读 app.config，
    # 与 FLASK_ENV 选择开发/生产配置同一来源。
    socketio.run(
        app,
        host=app.config["HOST"],
        port=app.config["PORT"],
        debug=app.config["DEBUG"],
        allow_unsafe_werkzeug=True,
    )


if __name__ == "__main__":
    main()
