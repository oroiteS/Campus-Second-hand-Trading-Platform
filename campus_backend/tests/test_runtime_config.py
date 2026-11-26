"""运行模式、生产密钥与跨源配置。"""

import runpy

import pytest

from src import config
from src.app import create_app, create_maintenance_app
from src.common import file_coordination
from src.common.socketio import socketio
from tests.conftest import TestConfig as FixtureConfig


@pytest.mark.parametrize(
    "value, expected",
    [(None, config.DevConfig), ("development", config.DevConfig),
     ("testing", config.TestingConfig), ("production", config.ProdConfig)],
)
def test_flask_env_modes(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("FLASK_ENV", raising=False)
    else:
        monkeypatch.setenv("FLASK_ENV", value)
    assert config.get_config_class() is expected


@pytest.mark.parametrize("value", ["", "develop", "Production", " testing "])
def test_unrecognised_flask_env_refuses_startup(monkeypatch, value):
    monkeypatch.setenv("FLASK_ENV", value)
    with pytest.raises(ValueError, match="FLASK_ENV"):
        create_app()


@pytest.mark.parametrize("raw", [None, "", " , , "])
def test_missing_or_empty_cors_uses_wildcard_only_outside_production(monkeypatch, raw):
    # run_path 重新执行配置文件，避免重载影响其他测试拿到的配置类。
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **kw: False)
    if raw is None:
        monkeypatch.delenv("CORS_ORIGINS", raising=False)
    else:
        monkeypatch.setenv("CORS_ORIGINS", raw)
    configs = runpy.run_path(config.__file__)
    assert configs["DevConfig"].CORS_ORIGINS == ["*"]
    assert configs["TestingConfig"].CORS_ORIGINS == ["*"]
    assert configs["ProdConfig"].CORS_ORIGINS == []


@pytest.mark.parametrize(
    "origins",
    [
        [], ["*"], ["https://campus.example.com", "*"], ["https://*.example.com"],
        ["https://campus.example.com/api"], ["https://host:65536"], ["https://a@host"],
        ["ftp://host"], ["null"], ["https://-"], ["https://[12345::1]"],
    ],
)
def test_production_rejects_missing_or_invalid_origins(origins):
    class Production(config.ProdConfig):
        CORS_ORIGINS = origins
        SECRET_KEY = FixtureConfig.SECRET_KEY

    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        create_app(Production)


@pytest.mark.parametrize("secret", ["", "x" * 31, "密" * 10])
def test_production_rejects_short_utf8_secret(secret):
    class Production(config.ProdConfig):
        CORS_ORIGINS = ["https://campus.example.com"]
        SECRET_KEY = secret

    with pytest.raises(ValueError, match="SECRET_KEY"):
        create_app(Production)


@pytest.mark.parametrize("factory", [create_app, create_maintenance_app])
@pytest.mark.parametrize("as_instance", [False, True], ids=["class", "instance"])
@pytest.mark.parametrize("invalid", [None, "CORS_ORIGINS", "SECRET_KEY", "example"])
def test_production_validation_for_both_factories(monkeypatch, tmp_path, factory,
                                                  as_instance, invalid):
    origins = ["https://campus.example.com"]
    secret = FixtureConfig.SECRET_KEY
    if invalid == "CORS_ORIGINS":
        origins = []
    if invalid == "SECRET_KEY":
        secret = "密" * 10
    if invalid == "example":
        example = (config.BASE_DIR / ".env.example").read_text(encoding="utf-8")
        secret = next(line.removeprefix("SECRET_KEY=") for line in example.splitlines()
                      if line.startswith("SECRET_KEY="))

    class Production(config.ProdConfig, FixtureConfig):
        CORS_ORIGINS = origins
        SECRET_KEY = secret
        UPLOAD_DIR = str(tmp_path)

    source = Production() if as_instance else Production
    args = ()
    if factory is create_maintenance_app:
        # 独占锁的行为在 test_p2_audit_script.py 独立覆盖。
        monkeypatch.setattr(file_coordination, "validate_single_instance_lease",
                            lambda lease, path: path)
        args = (object(),)

    if invalid is None:
        app = factory(*args, source)
        assert app.config["SECRET_KEY"] == secret
        assert app.config["CORS_ORIGINS"] == origins
    else:
        match = "SECRET_KEY.*示例值" if invalid == "example" else invalid
        with pytest.raises(ValueError, match=match):
            factory(*args, source)


def test_rest_and_websocket_use_the_same_origin_list(monkeypatch):
    first = "https://campus.example.com"
    second = "http://[::1]:5173"
    monkeypatch.setenv("CORS_ORIGINS", f"  {first}, , {second} , ")
    origins = config._cors_origins()
    assert origins == [first, second]

    class Production(config.ProdConfig, FixtureConfig):
        CORS_ORIGINS = origins
        SECRET_KEY = "密" * 10 + "ab"  # UTF-8 恰好 32 字节
        JWT_SECRET_KEY = SECRET_KEY

    app = create_app(Production)
    client = app.test_client()
    for origin in (first, second, "https://campus.example.com.evil.example"):
        headers = {"Origin": origin}
        allowed = origin in origins
        rest = client.get("/api/openapi.json", headers=headers)
        assert rest.headers.get("Access-Control-Allow-Origin") == (origin if allowed else None)
        polling = client.get("/socket.io/?EIO=4&transport=polling", headers=headers)
        assert polling.status_code == (200 if allowed else 400)
        if allowed:
            assert polling.headers["Access-Control-Allow-Origin"] == origin

    assert socketio.server.eio.cors_allowed_origins == origins


def test_testing_default_allows_arbitrary_origin(app):
    origin = "https://preview.example.com"
    headers = {"Origin": origin}
    client = app.test_client()
    assert client.get("/api/openapi.json", headers=headers).headers[
        "Access-Control-Allow-Origin"
    ] == origin
    polling = client.get("/socket.io/?EIO=4&transport=polling", headers=headers)
    assert polling.status_code == 200
    assert polling.headers["Access-Control-Allow-Origin"] == origin
