"""应用工厂：创建 Flask、初始化扩展、注册路由与全局错误处理。"""

import re

from flask import Flask, request
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from flask_migrate import Migrate
from sqlalchemy.exc import OperationalError
from werkzeug.exceptions import HTTPException, MethodNotAllowed

from src.common import responses
from src.common.auth import inject_scope, register_jwt_hooks
from src.common.errors import ApiError, ErrorCode, map_http_status
from src.common.xlsx_guard import initialize_import_runtime
from src.config import get_config_class, validate_config
from src.model import db, prefix

# v2.3 §链.8：五个已有订单写入口的 endpoint 名（蓝图.视图函数）——按已
# 匹配的 method + endpoint 判别，**不凭 URL 子串或共享 code 推断**。
# 创建入口（orders.create_order）与其余接口走「系统繁忙」文案。
_ORDER_WRITE_ENDPOINTS = frozenset({
    "orders.pay_intent",
    "orders.pay_status",
    "orders.cancel_order",
    "orders.complete_order",
    "orders.review_order",
})
_MYSQL_DEADLOCK = 1213
_MYSQL_LOCK_WAIT_TIMEOUT = 1205
_BUSY_MESSAGE = "系统繁忙，请稍后重试"  # 契约 0.6.0 逐字（创建/其他接口）


def _configured_app(config_object: object) -> Flask:
    app = Flask(__name__)
    source = get_config_class() if config_object is None else config_object
    app.config.from_object(source)
    validate_config(source, app.config)
    initialize_import_runtime(app.config)
    return app


def create_app(config_object: object = None) -> Flask:
    """创建并装配 Flask 应用。"""
    app = _configured_app(config_object)
    # Socket.IO 模块会启动 Gate 线程，路由链可能导入解析器；两者均须后置。
    from src.common.socketio import socketio
    from src.router import register_routes

    app.json.ensure_ascii = False  # 中文 message 原样输出

    # 扩展初始化（db 实例来自 model.py，此处仅 init_app；
    # Alembic 版本表同样带 DB_TABLE_PREFIX 前缀，随 worktree 隔离）
    db.init_app(app)
    Migrate().init_app(app, db, version_table=prefix("alembic_version"))
    origins = app.config["CORS_ORIGINS"]
    # Flask-CORS 会将带方括号的字符串（例如 IPv6 origin）视为正则。
    rest_origins = [
        origin if origin == "*" else re.compile(rf"\A{re.escape(origin)}\Z")
        for origin in origins
    ]
    CORS(app, resources={r"/api/*": {"origins": rest_origins}})
    # b4be：Socket.IO 初始化（CORS 之后；实例在 common/socketio.py 唯一创建）。
    # TESTING 也初始化——socketio.test_client 依赖 init_app（决策点 9）。
    socketio.init_app(app, cors_allowed_origins=origins)
    _configure_jwt(JWTManager(app))
    # 每请求进入即注入同校作用域上下文（g.school_id / g.scope_all）
    app.before_request(inject_scope)
    # S-3：Mongo 索引补建兜底——启动失败（或补偿线程关闭）后由首个请求补建；
    # 函数内部双闸（未 pending 立即返回 / 60s 内不重试），不逐请求打 Mongo。
    app.before_request(_backfill_indexes_if_pending)

    register_routes(app)
    _register_error_handlers(app)
    # ---- v2.3 C：启动单实例守卫（R7/设计 §7）——先于任何后台线程与请求：
    # 对共享 UPLOAD_DIR 固定锁文件取非阻塞系统独占锁并持至进程退出；取锁
    # 失败即停止启动（禁止第二实例/未协调写者）。TESTING 跳过（同进程
    # 多次 create_app 与 flock ofd 语义天然互斥）；真实子进程互斥验证移交
    # int5。lease 挂 extensions 防同进程重复取锁，不继承子进程。
    if not app.config.get("TESTING"):
        from src.common.file_coordination import acquire_single_instance_lock

        app.extensions["single_instance_lock"] = acquire_single_instance_lock(
            app.config["UPLOAD_DIR"]
        )
    # ---- b5be 迁移窗口停写（R8/be-3 + R9/be-5）：三处后台启动入口在
    # MIGRATION_WINDOW=1 时全部跳过——flask db upgrade 同样经 create_app，
    # 迁移进程自身的后台线程/同步任务也必须停写（守卫先于任何后台启动）。
    _migration_window = bool(app.config.get("MIGRATION_WINDOW"))
    # b2be2：向量重试补偿线程（默认开；TESTING 跳过；迁移窗口跳过）
    if (
        app.config.get("VECTOR_RETRY_WORKER")
        and not app.config.get("TESTING")
        and not _migration_window
    ):
        from src.services.vector_retry_worker import start_worker

        start_worker(app)
    # b3be：支付超时扫描线程（默认开；TESTING 跳过；迁移窗口跳过；对齐 vector worker 模式）
    if (
        app.config.get("ORDER_TIMEOUT_SWEEPER")
        and not app.config.get("TESTING")
        and not _migration_window
    ):
        from src.services.order_timeout_sweeper import start_worker

        start_worker(app)
    # 启动任务（孤儿商品图清理等）：TESTING 跳过；迁移窗口跳过；失败仅日志、不阻断起服务
    if not app.config.get("TESTING") and not _migration_window:
        from src.services.upload_service import run_startup_tasks

        with app.app_context():
            run_startup_tasks()
    return app


def create_maintenance_app(lease, config_object: object = None) -> Flask:
    """P2 受控维护专用工厂：显式接收本进程 lease，经守卫验证后复用。

    供离线审计和种子脚本使用，无请求入口。

    与 ``create_app`` 的分野（既有段零触碰）：

    - 复用而非另取锁：不调用 ``acquire_single_instance_lock``——lease
      必须是调用方经守卫唯一接口在本进程取得的活跃唯一 lease，经
      ``validate_single_instance_lease`` 全矩阵验证（类型/owner_pid/FD
      有效性/规范路径/锁文件 st_dev+st_ino 身份/FD 锁定状态两步判据）
      后原对象挂 ``app.extensions["single_instance_lock"]``，全程不对
      同一锁文件另开 FD 取锁；
    - 维护模式不接流：不注册业务路由（不 import router）、不接
      Socket.IO（不 import ``src.common.socketio``——该模块导入即启动
      Gate reaper/watchdog 线程）、不注册 JWT 钩子与 before_request、
      不注册 errorhandler（无请求面；异常由脚本 fail-closed 处理）；
    - 零后台：不启动向量补偿/支付超时扫描线程与启动任务（三处
      MIGRATION_WINDOW 跳过段属 ``create_app``，本工厂完全不含），
      不 fork、不启 reloader；
    - fail-closed：无 lease、伪造对象、其他 PID、失效 FD、路径或文件
      身份不符、锁空闲一律 ``RuntimeError`` 拒绝启动；环境开关不构成
      凭证——lease 必须显式传入，无默认旁路。
    """
    from src.common.file_coordination import validate_single_instance_lease

    if lease is None:
        raise RuntimeError(
            "维护工厂拒绝启动：未显式提供进程内 lease（环境开关不构成凭证；"
            "请经 acquire_single_instance_lock 取得后传入）"
        )
    app = _configured_app(config_object)
    canonical = validate_single_instance_lease(lease, app.config["UPLOAD_DIR"])
    app.extensions["single_instance_lock"] = lease  # 复用同一对象，不另取锁
    app.json.ensure_ascii = False
    app.logger.info("维护工厂：lease 验证通过（复用不另取锁）lock=%s", canonical)
    db.init_app(app)  # 仅供离线审计的应用上下文与 db.session；无路由/无流
    return app


def _backfill_indexes_if_pending() -> None:
    """S-3 请求路径兜底：索引待补建时按闸门重试（失败不上抛）。"""
    from src.services.events_subscribers import ensure_indexes_if_pending

    ensure_indexes_if_pending()


def _configure_jwt(jwt: JWTManager) -> None:
    """JWT 校验错误统一转契约 envelope（1001/1002/1003）。

    外加 jti 黑名单检查（common.auth.register_jwt_hooks：Redis 故障
    fail-open 放行 + 告警日志，与降级决策一致）。
    """
    register_jwt_hooks(jwt)

    @jwt.expired_token_loader
    def _expired_token(_jwt_header, _payload):
        return responses.failure(ErrorCode.TOKEN_EXPIRED)

    @jwt.invalid_token_loader
    def _invalid_token(_reason):
        return responses.failure(ErrorCode.TOKEN_INVALID)

    @jwt.unauthorized_loader
    def _unauthorized(_reason):
        return responses.failure(ErrorCode.TOKEN_INVALID)

    @jwt.revoked_token_loader
    def _revoked_token(_jwt_header, _payload):
        return responses.failure(ErrorCode.TOKEN_REVOKED)


def _register_error_handlers(app: Flask) -> None:
    """全局兜底：一切错误响应输出契约 ``{code, message, data}`` envelope。"""

    @app.errorhandler(ApiError)
    def handle_api_error(err: ApiError):
        app.logger.info("业务错误 %s: %s", err.error.code, err.message)
        return responses.failure(
            err.error, message=err.message, data=err.data, status=err.http_status
        )

    @app.errorhandler(MethodNotAllowed)
    def handle_method_not_allowed(err: MethodNotAllowed):
        # 契约 0.3.0：405 场景统一走 envelope，业务码 9007（b0 遗留清账）
        app.logger.info("方法不支持 %s %s", request.method, request.path)
        return responses.failure(ErrorCode.METHOD_NOT_ALLOWED, status=405)

    @app.errorhandler(OperationalError)
    def handle_operational_error(err: OperationalError):
        """v2.3 §链.8（R5/B5 + R8/B2）：MySQL 1213/1205 → rollback 后按
        endpoint 判别五入口固定文案 / 其他接口系统忙，均 ``409/9003``。

        - 仅 ``e.orig`` 为 MySQL **1213（死锁）/1205（锁等待超时）** 映射
          409；**其他错误号（1062/2013 等）不误映射**——非映射错误号在
          本 handler 内直接构造 ``500/9005`` envelope 返回，不走 re-raise
          路径（errorhandler 内 re-raise 仍会被 ``wsgi_app`` 兜底采集并落
          入已注册 ``Exception`` handler，不能借 re-raise 跨 handler 采
          集）；提交中 2013 的 rollback
          不作未提交证明，结果未知语义由下单面 docstring 与前端保守未知
          承担；
        - **不自动重试**；真实交错移交 int5，SQLite 注入用例核 HTTP、
          完整 message、data、回滚与无部分写入（tests/test_app_errors）；
        - 鉴权（403/1004 等）由装饰器先序不变——本 handler 只处理
          view/service 内抛出的 OperationalError。
        """
        orig = getattr(err, "orig", None)
        code = None
        if orig is not None:
            args = getattr(orig, "args", ())
            code = args[0] if args else None
        if code not in (_MYSQL_DEADLOCK, _MYSQL_LOCK_WAIT_TIMEOUT):
            # 非映射错误号：不 rollback（语义未知）、不映射 409，直接 9005
            app.logger.exception("未映射 OperationalError（code=%s）: %s", code, err)
            return responses.failure(ErrorCode.INTERNAL_ERROR)
        db.session.rollback()  # 释放行锁/回滚未提交写（不含文件面清理）
        app.logger.warning(
            "MySQL %s：已回滚 endpoint=%s %s", code, request.method, request.endpoint
        )
        if request.endpoint in _ORDER_WRITE_ENDPOINTS:
            from src.services.order_service import ORDER_ACTION_UNAVAILABLE_MESSAGE

            return responses.failure(
                ErrorCode.CONFLICT, message=ORDER_ACTION_UNAVAILABLE_MESSAGE, status=409
            )
        return responses.failure(
            ErrorCode.CONFLICT, message=_BUSY_MESSAGE, status=409
        )

    @app.errorhandler(HTTPException)
    def handle_http_exception(err: HTTPException):
        error, message = map_http_status(err.code or 500)
        return responses.failure(error, message=message, status=err.code or 500)

    @app.errorhandler(Exception)
    def handle_unexpected_error(err: Exception):
        app.logger.exception("未处理异常: %s", err)
        return responses.failure(ErrorCode.INTERNAL_ERROR)
