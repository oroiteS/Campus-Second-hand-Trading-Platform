"""唯一蓝图注册处：所有蓝图在此集中注册（统一 /api 前缀）。"""

from flask import Flask

from src.common.socketio import socketio
from src.common.swagger import SWAGGER_URL, create_swagger_ui_blueprint
from src.routes import (
    admin,
    auth,
    categories,
    certification,
    conversations,
    favorites,
    images,
    orders,
    products,
    recommendations,
    schools,
    search,
    system,
    uploads,
    users,
)


def register_routes(app: Flask) -> None:
    """注册全部业务蓝图与文档蓝图。"""
    app.register_blueprint(system.bp, url_prefix="/api")
    app.register_blueprint(auth.bp, url_prefix="/api/auth")
    app.register_blueprint(users.bp, url_prefix="/api/users")
    app.register_blueprint(certification.bp, url_prefix="/api/certification")
    app.register_blueprint(schools.bp, url_prefix="/api/schools")
    app.register_blueprint(images.bp, url_prefix="/api/images")
    # b2 商品域（favorites 蓝图挂 /api 前缀：收藏接口路径横跨 /products 与 /favorites）
    app.register_blueprint(products.bp, url_prefix="/api/products")
    app.register_blueprint(favorites.bp, url_prefix="/api")
    app.register_blueprint(categories.bp, url_prefix="/api")
    app.register_blueprint(uploads.bp, url_prefix="/api")
    # b2be2: search.py / recommendations.py 注册位于其后
    app.register_blueprint(search.bp, url_prefix="/api/products")
    app.register_blueprint(recommendations.bp, url_prefix="/api/recommendations")
    # b3 交易域（订单 8 接口）
    app.register_blueprint(orders.bp, url_prefix="/api/orders")
    # b4 聊天域（conversations 4 接口）
    app.register_blueprint(conversations.bp, url_prefix="/api/conversations")
    # b5 管理域（admin_bp：15 operation / 13 route rule，全部 admin_required）
    app.register_blueprint(admin.bp, url_prefix="/api/admin")
    # Swagger UI 蓝图自带 url_prefix=/api/docs（静态资源路由挂在其下）
    app.register_blueprint(create_swagger_ui_blueprint())
    # flask-swagger-ui 首页路由注册为 /api/docs/（尾斜杠）；契约路径是
    # /api/docs，放开该组规则的 strict_slashes 使精确路径直接 200，
    # 避免 308 重定向偏离契约。
    for rule in app.url_map.iter_rules():
        if rule.rule.startswith(SWAGGER_URL):
            rule.strict_slashes = False
    # b2be2：向量/画像事件订阅接线（幂等；含 Mongo 索引初始化）。
    # create_app 执行期无请求上下文，ensure_indexes 经 mongo_client 读
    # app.config 需显式应用上下文（B-1：缺失时被容错 except 吞掉，
    # 索引从未建立）。
    from src.services.events_subscribers import register_all

    with app.app_context():
        register_all()
    # b4be：Socket.IO 事件 handler 接线（幂等；socketio 实例 init_app 在
    # app.py，同名事件覆盖语义保证多次 create_app 安全）
    from src.routes.chat_ws import register_socketio_handlers

    register_socketio_handlers(socketio)
