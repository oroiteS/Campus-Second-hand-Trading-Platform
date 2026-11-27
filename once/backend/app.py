import os
from flask import Flask, send_from_directory
from sqlalchemy import event
from extensions import db, jwt, migrate, cors, socketio
from utils.response import fail, error
from utils.errors import BizError, ERR_VALIDATION
import config as config_module


def create_app(config_name=None):
    app = Flask(__name__)
    app.config.from_object(config_module.get_config(config_name))

    db.init_app(app)
    jwt.init_app(app)
    migrate.init_app(app, db)
    cors.init_app(app, resources={r"/api/*": {"origins": app.config.get("CORS_ORIGINS", "*")}})
    socketio.init_app(app, cors_allowed_origins="*", async_mode="threading")


    from models import (User, Certification, Product, ProductImage, Conversation, Message,
                        Favorite, Order, EscrowFlow, Dispute, Review, CreditRecord,
                        WantBuy, Offer, AdminLog, Notification, FileRecord, SensitiveWord)


    @app.after_request
    def enable_wal(response):
        return response

    with app.app_context():
        event.listen(db.engine, "connect", _sqlite_pragmas)
        db.create_all()
        from seeds.seed_data import run_seed
        run_seed()

    @app.errorhandler(BizError)
    def handle_biz_error(e):
        return fail(e.code, e.message, e.http_status, e.extra)

    from marshmallow import ValidationError as MarshError

    @app.errorhandler(MarshError)
    def handle_validation_error(e):
        return fail("VALIDATION_ERROR", "参数校验失败", 422, {"errors": e.messages})

    @app.errorhandler(404)
    def handle_404(e):
        return error("NOT_FOUND", "接口不存在", 404)

    @app.errorhandler(405)
    def handle_405(e):
        return error("METHOD_NOT_ALLOWED", "请求方法不允许", 405)

    @app.errorhandler(500)
    def handle_500(e):
        return error("INTERNAL_ERROR", "服务器内部错误", 500)

    from api.v1 import auth, users, products, favorites, conversations, orders, credit, wantbuys, notifications, files, meta, admin
    for bp in (auth.bp, users.bp, products.bp, favorites.bp, conversations.bp, orders.bp,
               credit.bp, wantbuys.bp, notifications.bp, files.bp, meta.bp, admin.bp):
        app.register_blueprint(bp)

    from ws import chat_events, notify_events
    chat_events.register(socketio)
    notify_events.register(socketio)

    @app.route("/uploads/<path:file_key>")
    def uploaded_file(file_key):
        upload_dir = app.config["UPLOAD_DIR"]
        return send_from_directory(upload_dir, file_key)

    @app.route("/health")
    def health():
        return {"status": "ok"}

    return app


def _sqlite_pragmas(dbapi_conn, connection_record):
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


app = create_app()

if __name__ == "__main__":
    port = int(os.getenv("PORT", 5001))
    socketio.run(app, host="0.0.0.0", port=port, debug=True, allow_unsafe_werkzeug=True)