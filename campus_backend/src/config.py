"""集中定义全部配置项——全项目唯一读取环境变量的地方。

运行期从 ``app.config`` 取值。包入口在声明 ORM 表名前注入这里的前缀。

变量清单对齐项目规范「配置管理」；worktree 隔离参数（表前缀 / 独立
Mongo 库 / Redis 库基址 / Chroma 集合后缀）同样经环境变量注入。
"""

import logging
import os
import re
from datetime import timedelta
from pathlib import Path
from urllib.parse import quote_plus, urlsplit

from dotenv import load_dotenv

# campus_backend/ 目录；仓库根（worktree 检出根）为其上一级。
BASE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BASE_DIR.parent

# load_dotenv 只在本模块执行一次；override=False 表示已存在的进程环境变量
# 优先于 .env 文件（便于测试与临时覆盖）。
load_dotenv(BASE_DIR / ".env", override=False)


def _env_str(key: str, default: str = "") -> str:
    value = os.getenv(key)
    return default if value is None else value


def _strip_inline_comment(raw: str) -> str:
    """剥离 ``#`` 起的行内注释并去空白。

    只用于数值 / 布尔这类「取值里不可能含 #」的变量；字符串型变量（密钥、
    密码、URI）不走这里，避免把合法的 ``#`` 当注释吃掉。
    """
    return raw.split("#", 1)[0].strip()


def _env_int(key: str, default: int) -> int:
    raw = os.getenv(key)
    if raw is None:
        return default
    value = _strip_inline_comment(raw)
    if value == "":
        return default
    try:
        return int(value)
    except ValueError:
        return default


def _env_float(key: str, default: float) -> float:
    """浮点型环境变量（容错哲学同 _env_int：笔误回退默认值不致停机）。

    b3 的 ``PAY_TIMEOUT_MINUTES`` 联调演练要调小数（0.05 = 3 秒），
    整数解析会把 0.05 截成 0（下单即超时），故单独提供浮点解析。
    """
    raw = os.getenv(key)
    if raw is None:
        return default
    value = _strip_inline_comment(raw)
    if value == "":
        return default
    try:
        return float(value)
    except ValueError:
        return default


_TRUE_VALUES = {"1", "true", "yes", "on"}
_FALSE_VALUES = {"0", "false", "no", "off"}


def _env_bool(key: str, default: bool) -> bool:
    """布尔型环境变量；无法识别的取值回退默认值（笔误不应导致启动失败）。

    兼容两种写法：``true`` 与带行内注释的 ``true # 说明``。``python-dotenv``
    对不带引号的值会把 ``#`` 之后的内容原样保留，若不做剥离，
    ``EMBEDDING_LOCAL_ENABLED=true # false=...`` 会被当成未知值而回落到默认，
    行为与字面相反。
    """
    raw = os.getenv(key)
    if raw is None:
        return default
    normalized = _strip_inline_comment(raw).lower()
    if normalized == "":
        return default
    if normalized in _TRUE_VALUES:
        return True
    if normalized in _FALSE_VALUES:
        return False
    return default


def _env_migration_window() -> int:
    """``MIGRATION_WINDOW`` 严格解析（R9/be-5；**禁止改用 ``_env_bool``**）。

    迁移窗口安全开关：默认 ``0``（不启用）；设置时仅接受字面 ``"0"`` /
    ``"1"``（先剥离行内注释），其余任何取值（``yes``/``ture``/``on``/``2``
    等）一律 **fail-fast**——``raise RuntimeError`` 使进程启动失败并打印
    原始值。``_env_bool`` 对未知取值**静默回退默认值**，会把
    ``MIGRATION_WINDOW=ture`` 吞成「未启用」，把安全开关退化为流程约定，
    故本开关绝不复用容错解析。
    """
    raw = os.getenv("MIGRATION_WINDOW")
    if raw is None:  # 未设置 = 0（不启用）
        return 0
    value = _strip_inline_comment(raw)
    if value in ("0", "1"):
        return int(value)
    raise RuntimeError(
        f"MIGRATION_WINDOW 取值非法：{raw!r}（仅接受 0 或 1；"
        "仅迁移窗口临时置 1）"
    )


_UPLOAD_DIR_RAW = _env_str("UPLOAD_DIR", "uploads")
_UPLOAD_PATH = Path(_UPLOAD_DIR_RAW)


def _env_choice(key: str, default: str, allowed: tuple[str, ...]) -> str:
    """枚举型环境变量；取值非法（含空串）回退默认值并落 WARNING。

    与 ``_env_int`` / ``_env_bool`` 同一容错哲学：笔误不应让应用起不来，
    但也绝不能静默——非法取值必须留下 WARNING，否则「以为切了 cloud
    实际还在 local」这类问题极难排查。取值大小写不敏感，且剥离行内注释
    （``local # 默认`` 视为 ``local``）。
    """
    if key not in os.environ:  # 未设置：静默用默认值
        return default
    value = _strip_inline_comment(_env_str(key)).lower()
    if value in allowed:
        return value
    logging.getLogger(__name__).warning(
        "%s 取值非法（%r），回退默认值 %r；合法取值：%s",
        key,
        value,
        default,
        " | ".join(allowed),
    )
    return default


def _cors_origins() -> list[str]:
    return [origin.strip() for origin in _env_str("CORS_ORIGINS").split(",") if origin.strip()]


def _is_http_origin(origin: str) -> bool:
    """接受浏览器的 HTTP(S) Origin 形式，包含可选端口和 IPv6。"""
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    host = rf"(?:{label}(?:\.{label})*\.?|\[[0-9a-f:.]+\])"
    if not re.fullmatch(rf"https?://{host}(?::[0-9]+)?", origin):
        return False
    try:
        return urlsplit(origin).port != 0
    except ValueError:
        return False


class Config:
    """基础配置：全部配置项集中于此。"""

    # ---- 应用与运行 ----
    HOST = "127.0.0.1"  # 监听地址（本地开发默认仅绑回环，不走环境变量）
    PORT = _env_int("PORT", 5000)
    SECRET_KEY = _env_str("SECRET_KEY", "dev-insecure-secret-key")
    CORS_ORIGINS = _cors_origins() or ["*"]
    JWT_EXPIRE_MINUTES = _env_int("JWT_EXPIRE_MINUTES", 1440)
    DEBUG = False
    TESTING = False

    # ---- XLSX 进程安全（精确字面；不容错、不在请求中更改第三方环境）----
    # 缺失/非 "True" 由真实 app factory 门禁拒绝，不能假设 shell 自检已生效。
    OPENPYXL_DEFUSEDXML = _env_str("OPENPYXL_DEFUSEDXML")

    # ---- MySQL（SQLAlchemy / Alembic）----
    MYSQL_HOST = _env_str("MYSQL_HOST", "127.0.0.1")
    MYSQL_PORT = _env_int("MYSQL_PORT", 3306)
    MYSQL_DB = _env_str("MYSQL_DB", "campus_trading")
    MYSQL_USER = _env_str("MYSQL_USER", "campus_app")
    MYSQL_PASSWORD = _env_str("MYSQL_PASSWORD", "")
    SQLALCHEMY_DATABASE_URI = (
        f"mysql+pymysql://{quote_plus(MYSQL_USER)}:{quote_plus(MYSQL_PASSWORD)}"
        f"@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DB}?charset=utf8mb4"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 3600}

    # ---- worktree 表前缀（业务表与 Alembic 版本表共用）----
    DB_TABLE_PREFIX = _env_str("DB_TABLE_PREFIX")

    # ---- MongoDB ----
    # 默认值只指向本机（无认证、无 authSource 歧义）；库名由 MONGO_DB 决定。
    # 远端集群凭据只写本地 .env，绝不入仓（NFR-13）。
    MONGO_URI = _env_str("MONGO_URI", "mongodb://127.0.0.1:27017/campus_market")
    MONGO_DB = _env_str("MONGO_DB", "campus_market")

    # ---- Redis ----
    REDIS_HOST = _env_str("REDIS_HOST", "127.0.0.1")
    REDIS_PORT = _env_int("REDIS_PORT", 6379)
    REDIS_PASSWORD = _env_str("REDIS_PASSWORD", "")
    REDIS_DB_BASE = _env_int("REDIS_DB_BASE", 0)

    # ---- Chroma ----
    CHROMA_HOST = _env_str("CHROMA_HOST", "127.0.0.1")
    CHROMA_PORT = _env_int("CHROMA_PORT", 8000)
    CHROMA_COLLECTION_SUFFIX = _env_str("CHROMA_COLLECTION_SUFFIX", "")

    # ---- Embedding（OpenAI 兼容端点；生效策略由 EMBEDDING_MODE 决定）----
    # EMBEDDING_MODE：local（默认，只打本地侧车、零云端请求）|
    # cloud（只探云端）| auto（旧行为：云端优先、本地兜底）。
    EMBEDDING_MODE = _env_choice("EMBEDDING_MODE", "local", ("local", "cloud", "auto"))
    # 以下三项仅在 EMBEDDING_MODE=cloud|auto 时读取；默认 local 不读、不请求。
    EMBEDDING_BASE_URL = _env_str("EMBEDDING_BASE_URL", "")
    EMBEDDING_API_KEY = _env_str("EMBEDDING_API_KEY", "")
    EMBEDDING_MODEL = _env_str("EMBEDDING_MODEL", "")
    EMBEDDING_DIM = _env_int("EMBEDDING_DIM", 1024)

    # ---- 本地 Embedding 侧车（tools/local_embedding，OpenAI 兼容，默认 8010）----
    # 默认 local 模式下生效；auto 模式下作为云端不可用时的兜底。
    # EMBEDDING_LOCAL_ENABLED 只在 auto 模式下用于关闭兜底，local 模式恒探测。
    # 三者均非敏感信息，可入 .env 与文档。
    EMBEDDING_LOCAL_BASE_URL = _env_str("EMBEDDING_LOCAL_BASE_URL", "http://127.0.0.1:8010/v1")
    EMBEDDING_LOCAL_MODEL = _env_str("EMBEDDING_LOCAL_MODEL", "qwen3_embedding_0_6b")
    EMBEDDING_LOCAL_ENABLED = _env_bool("EMBEDDING_LOCAL_ENABLED", True)

    # ---- b2be2 向量与推荐 ----
    # 检索指令前缀：搜索时拼在用户查询前（Qwen3 为指令感知模型）。默认取
    # Qwen3 官方检索指令；切模型时按模型卡调整——修改后须全量重建向量。
    EMBEDDING_QUERY_PREFIX = _env_str(
        "EMBEDDING_QUERY_PREFIX",
        "Given a web search query, retrieve relevant passages that answer the query",
    )
    # 向量重试补偿线程开关（默认开）：1/true 开，0/false 关
    VECTOR_RETRY_WORKER = _env_bool("VECTOR_RETRY_WORKER", True)

    # ---- b3be 订单与评价 ----
    # 支付超时扫描 daemon 线程开关（默认开；对齐 VECTOR_RETRY_WORKER 先例）
    ORDER_TIMEOUT_SWEEPER = _env_bool("ORDER_TIMEOUT_SWEEPER", True)
    # 支付超时分钟数（下单 + N 分钟未支付可被关闭；联调演练可调 0.05=3 秒）
    PAY_TIMEOUT_MINUTES = _env_float("PAY_TIMEOUT_MINUTES", 30.0)
    # 扫描线程轮询间隔（秒）
    ORDER_SWEEP_INTERVAL_SECONDS = _env_int("ORDER_SWEEP_INTERVAL_SECONDS", 60)
    # 评价窗口（订单完成后 N 天内可评价，超窗 4001）
    REVIEW_WINDOW_DAYS = _env_int("REVIEW_WINDOW_DAYS", 30)

    # ---- b5be 迁移窗口（R9/be-5 严格解析，见 _env_migration_window）----
    # 默认 0（不启用）；仅迁移窗口临时置 1——置 1 时 app.py 三处后台启动
    # 入口（向量补偿线程 / 支付超时扫描线程 / 同步启动任务）全部跳过，
    # 保证 flask db upgrade 期间无后台写者（停写覆盖迁移进程自身线程）。
    # 非法取值 fail-fast：进程启动即失败并打印原始值。
    MIGRATION_WINDOW = _env_migration_window()

    # ---- b4be 聊天域 ----
    # 在线键 TTL（秒）：连接 SET EX + 断开 DEL，键过期即离线（FR-CHT-06）
    CHAT_ONLINE_TTL_SECONDS = _env_int("CHAT_ONLINE_TTL_SECONDS", 60)
    # 在线键续期间隔（秒）：连接级后台任务周期 EXPIRE（< TTL，联调演练可调）
    CHAT_ONLINE_RENEW_INTERVAL_SECONDS = _env_int("CHAT_ONLINE_RENEW_INTERVAL_SECONDS", 45)

    # ---- 上传 ----
    UPLOAD_DIR = str(_UPLOAD_PATH if _UPLOAD_PATH.is_absolute() else BASE_DIR / _UPLOAD_PATH)
    MAX_UPLOAD_MB = _env_int("MAX_UPLOAD_MB", 5)

    # ---- 契约文档（供 /api/openapi.json 读取；相对 worktree 检出根定位）----
    OPENAPI_YAML_PATH = str(REPO_ROOT / "docs" / "api" / "openapi.yaml")

    # ---- JWT（flask-jwt-extended）----
    JWT_SECRET_KEY = SECRET_KEY
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(minutes=JWT_EXPIRE_MINUTES)


class DevConfig(Config):
    """开发环境（FLASK_ENV=development，默认）。"""

    DEBUG = True


class ProdConfig(Config):
    """生产环境（FLASK_ENV=production）。"""

    CORS_ORIGINS = _cors_origins()


class TestingConfig(Config):
    """测试环境（FLASK_ENV=testing）。"""

    TESTING = True


def validate_config(config_object: object, config: dict) -> None:
    config_class = config_object if isinstance(config_object, type) else type(config_object)
    if not issubclass(config_class, ProdConfig):
        return
    origins = config["CORS_ORIGINS"]
    if not isinstance(origins, (list, tuple)) or not origins or not all(
        isinstance(origin, str) and _is_http_origin(origin) for origin in origins
    ):
        raise ValueError("生产环境 CORS_ORIGINS 必须配置显式 HTTP(S) origin 白名单")
    secret = config["SECRET_KEY"]
    if secret == "replace-this-example-with-a-random-secret":
        raise ValueError("生产环境 SECRET_KEY 不能使用 .env.example 中的示例值")
    if not isinstance(secret, str) or len(secret.encode("utf-8")) < 32:
        raise ValueError("生产环境 SECRET_KEY 至少需要 32 字节（UTF-8）")


def get_config_class() -> type[Config]:
    """按 FLASK_ENV 选择配置类，拼写错误时拒绝启动。"""
    env = _env_str("FLASK_ENV", "development")
    configs = {"development": DevConfig, "production": ProdConfig, "testing": TestingConfig}
    try:
        return configs[env]
    except KeyError:
        raise ValueError(f"未知 FLASK_ENV {env!r}，可用值：{', '.join(configs)}") from None
