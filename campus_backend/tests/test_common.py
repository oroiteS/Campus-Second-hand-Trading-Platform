"""common 公共件测试：错误码表、分页解析、统一响应封装、表名前缀助手。"""

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

from src.common.errors import ApiError, ErrorCode
from src.common.pagination import parse_pagination
from src.common.responses import failure, success

BACKEND_DIR = Path(__file__).resolve().parents[1]


class TestErrorCodeTable:
    """错误码表与契约 0.1.0 已定义的 10xx / 90xx 段逐条对齐。"""

    @pytest.mark.parametrize(
        ("member", "code", "http_status"),
        [
            ("TOKEN_INVALID", 1001, 401),
            ("TOKEN_EXPIRED", 1002, 401),
            ("TOKEN_REVOKED", 1003, 401),
            ("CAMPUS_VERIFICATION_REQUIRED", 1004, 403),
            ("ADMIN_REQUIRED", 1005, 403),
            ("LOGIN_RATE_LIMITED", 1006, 429),
            ("VALIDATION_ERROR", 9001, 422),
            ("NOT_FOUND", 9002, 404),
            ("CONFLICT", 9003, 409),
            ("DEPENDENCY_UNAVAILABLE", 9004, 503),
            ("INTERNAL_ERROR", 9005, 500),
            ("RATE_LIMITED", 9006, 429),
        ],
    )
    def test_contract_codes(self, member: str, code: int, http_status: int):
        item = ErrorCode[member]
        assert item.code == code
        assert item.http_status == http_status
        assert item.message  # 默认中文文案非空


class TestParsePagination:
    def test_defaults(self):
        paged = parse_pagination({})
        assert (paged.page, paged.page_size) == (1, 20)
        assert paged.offset == 0

    def test_valid_values(self):
        paged = parse_pagination({"page": "3", "page_size": "50"})
        assert (paged.page, paged.page_size) == (3, 50)
        assert paged.offset == 100

    def test_page_size_upper_bound(self):
        assert parse_pagination({"page_size": "100"}).page_size == 100

    @pytest.mark.parametrize(
        ("query", "field"),
        [
            ({"page": "0"}, "page"),
            ({"page": "-1"}, "page"),
            ({"page": "abc"}, "page"),
            ({"page_size": "0"}, "page_size"),
            ({"page_size": "101"}, "page_size"),
            ({"page_size": "1.5"}, "page_size"),
        ],
    )
    def test_invalid_raises_9001_with_field_errors(self, query, field):
        with pytest.raises(ApiError) as exc_info:
            parse_pagination(query)
        err = exc_info.value
        assert err.error is ErrorCode.VALIDATION_ERROR
        assert err.http_status == 422
        assert field in err.data["fields"]


class TestEnvelopeHelpers:
    def test_success_shape(self, app):
        with app.app_context():
            resp, status = success({"k": 1})
        assert status == 200
        assert resp.get_json() == {"code": 0, "message": "ok", "data": {"k": 1}}

    def test_failure_uses_table_defaults(self, app):
        with app.app_context():
            resp, status = failure(ErrorCode.NOT_FOUND)
        assert status == 404
        body = resp.get_json()
        assert body["code"] == 9002
        assert body["message"] == ErrorCode.NOT_FOUND.message
        assert body["data"] is None


class TestTablePrefix:
    @pytest.mark.parametrize("table_prefix", ["", "testp-"])
    @pytest.mark.parametrize("first_import", ["src.model", "src.app"])
    def test_startup_prefix(self, table_prefix, first_import):
        code = """
import sys
from importlib import import_module

import_module(sys.argv[1])
from src.app import create_app
from src.model import FK_USERS_AVATAR_IMAGE, User, db, prefix
from tests.conftest import TestConfig

expected = sys.argv[2]
app = create_app(TestConfig)
migration = import_module("migrations.versions.b7da4a2a0b72_b1_user_domain_tables")
assert User.__tablename__ == migration.prefix("users") == expected + "users"
assert prefix("users") == expected + "users"
assert FK_USERS_AVATAR_IMAGE == migration.FK_USERS_AVATAR_IMAGE == (
    expected + "fk_users_avatar_image"
)
assert app.extensions["migrate"].configure_args["version_table"] == expected + "alembic_version"
for table in db.metadata.tables.values():
    assert table.name.startswith(expected)
    for foreign_key in table.foreign_keys:
        assert foreign_key.column.table.name.startswith(expected)
        if foreign_key.constraint.name is not None:
            assert foreign_key.constraint.name.startswith(expected)
"""
        result = subprocess.run(
            [sys.executable, "-c", code, first_import, table_prefix],
            cwd=BACKEND_DIR,
            env={**os.environ, "DB_TABLE_PREFIX": table_prefix},
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        assert result.returncode == 0, result.stderr

    def test_model_imports_only_external_modules(self):
        source = (BACKEND_DIR / "src/model.py").read_text(encoding="utf-8")
        allowed = sys.stdlib_module_names | {"flask_sqlalchemy"}
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                assert all(alias.name.split(".")[0] in allowed for alias in node.names)
            if isinstance(node, ast.ImportFrom):
                assert node.level == 0 and (node.module or "").split(".")[0] in allowed
        assert "getenv" not in source and "environ" not in source
