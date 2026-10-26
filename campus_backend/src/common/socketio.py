"""Socket.IO 实例（横切件，类比 ``db`` 只在 model.py 创建的先例）。

实例全项目唯一：``app.py`` 负责 ``socketio.init_app(app)``（TESTING 也
初始化——``socketio.test_client`` 依赖）；事件 handler 注册在
``routes/chat_ws.py`` 的 ``register_socketio_handlers``（router 接线）。

服务形态（决策点 9）：单进程 ``threading`` 模式，不引入 message queue
（演示与课程定位 YAGNI；跨进程扩展备案答辩讲清）。``cors_allowed_origins``
与 ``app.py`` 既有 CORS ``origins:"*"`` 同口径（S-R1-1 CORS 收紧备案 b6
一并处理，本批不单独收紧）。
"""

from flask_socketio import SocketIO

socketio = SocketIO(async_mode="threading", cors_allowed_origins="*")
