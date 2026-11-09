"""学校导入：有界读取 → 完整文件解析 → 共用行校验/批事务。

Reader 交付 (记录结束物理行号, 原始单元格列表)；文件级检查必须全部完成
才允许写库。后续 XLSX reader 复用 _collect_rows / _validate_row / _import_rows，
本阶段 XLSX 明确未实现，也不挂路由。请求不读取环境、不修改解析器全局值。
"""

import csv
import re
from collections.abc import Iterable
from io import StringIO
from pathlib import PurePath

from sqlalchemy.exc import IntegrityError, OperationalError

from src.common import xlsx_guard as guard
from src.common.errors import ApiError, ErrorCode
from src.model import Campus, School, User, db
from src.services import admin_log_service

MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_ROWS = 1000
ALLOWED_SUFFIX = {".csv", ".xlsx"}
_MAX_CELLS = 10000
_HEADER = ["学校名称", "是否多校区", "校区名称"]


class _RowFailure(Exception):
    """仅携带固定行校验原因，不携带上传原文或数据库异常。"""


def _read_upload(file_storage) -> tuple[str, bytes]:
    filename = getattr(file_storage, "filename", None)
    if file_storage is None or not isinstance(filename, str):
        raise ApiError(ErrorCode.VALIDATION_ERROR,
                       data={"fields": {"file": "请选择 csv 或 xlsx 文件"}})
    suffix = PurePath(filename).suffix.lower()
    if suffix not in ALLOWED_SUFFIX:
        raise ApiError(ErrorCode.VALIDATION_ERROR,
                       data={"fields": {"file": "请选择 csv 或 xlsx 文件"}})
    # content_length、MIME、文件名均不能证明真实内容大小；不 seek、不落盘。
    try:
        data = file_storage.read(MAX_FILE_BYTES + 1)
    except (OSError, ValueError):
        raise ApiError(ErrorCode.IMPORT_PARSE_ERROR) from None
    if not isinstance(data, bytes):
        raise ApiError(ErrorCode.IMPORT_PARSE_ERROR)
    if len(data) > MAX_FILE_BYTES:
        raise ApiError(ErrorCode.VALIDATION_ERROR,
                       data={"fields": {"file": "文件不能超过 2 MiB"}})
    return suffix, data


def _collect_rows(records: Iterable[tuple[int, list[str]]]) -> list[tuple[int, list[str]]]:
    """公共文件层：严格表头、空行跳过、整文件上限，不提前写入合法前缀。"""
    iterator = iter(records)
    first = next(iterator, None)
    if first is None or first[1] != _HEADER:
        raise ApiError(ErrorCode.IMPORT_PARSE_ERROR)
    cells = len(first[1])
    rows = []
    for row_number, values in iterator:
        cells += len(values)
        if cells > _MAX_CELLS:
            raise ApiError(ErrorCode.IMPORT_PARSE_ERROR)
        if not any(value.strip() for value in values):
            continue
        rows.append((row_number, values))
        if len(rows) > MAX_ROWS:
            raise ApiError(ErrorCode.IMPORT_PARSE_ERROR)
    if not rows:
        raise ApiError(ErrorCode.IMPORT_PARSE_ERROR)
    return rows


def _read_csv(data: bytes) -> list[tuple[int, list[str]]]:
    try:
        text = data.decode("utf-8-sig")
        reader = csv.reader(StringIO(text, newline=""), strict=True)

        def records():
            while True:
                guard.assert_import_runtime_ready()
                values = next(reader, None)
                if values is None:
                    break
                yield reader.line_num, values

        return _collect_rows(records())
    except (UnicodeDecodeError, csv.Error):
        # csv.Error 若源于运行时篡改，必须保留 guard 的 fail-closed 语义。
        guard.assert_import_runtime_ready()
        raise ApiError(ErrorCode.IMPORT_PARSE_ERROR) from None


def _read_xlsx(data: bytes) -> list[tuple[int, list[str]]]:
    """第 3 块内部边界；不能以空结果或 6001 冒充已交付的 XLSX reader。"""
    raise NotImplementedError("XLSX reader is not delivered in the CSV stage")


def _validate_row(values: list[str]) -> tuple[str, bool, list[str]]:
    if len(values) != 3:
        raise _RowFailure("列数必须为 3")
    # 名称仅去空白判空；计长、比较、存库均保留原始Unicode码点。
    name, flag, campus_text = values
    if not name.strip() or not 1 <= len(name) <= 50:
        raise _RowFailure("学校名称长度须为 1–50 字符")
    flag = flag.lower()
    if flag in {"是", "true", "1"}:
        multi_campus = True
    elif flag in {"否", "false", "0", ""}:
        multi_campus = False
    else:
        raise _RowFailure("是否多校区取值非法")
    if not multi_campus:
        if campus_text.strip():
            raise _RowFailure("单校区学校不能填写校区名称")
        return name, False, []
    campuses = re.split("[;；]", campus_text)
    if any(not part.strip() or not 1 <= len(part) <= 64 for part in campuses):
        raise _RowFailure("校区名称长度须为 1–64 字符，不能包含空分段")
    if len(set(campuses)) != len(campuses):
        raise _RowFailure("校区名称不能重复")
    return name, True, campuses


def _is_school_name_conflict(exc: IntegrityError) -> bool:
    """只识别运行时学校 name 唯一键；不解析/匹配 duplicate value。

    样本匹配不代表已验证真实 MySQL 驱动；部署形态仍需 int5 后验。
    """
    args = getattr(exc.orig, "args", ())
    table_column = f"{School.__tablename__}.name"
    if len(args) == 2 and type(args[0]) is int and args[0] == 1062:
        message = args[1]
        if not isinstance(message, str) or not message.startswith("Duplicate entry '"):
            return False
        match = re.search(r"' for key '([^']+)'\Z", message)
        return bool(match and match.group(1) in {"name", table_column})
    return str(exc.orig) == f"UNIQUE constraint failed: {table_column}"


def _ensure_outer_transaction() -> None:
    connection = db.session.connection()
    # sqlite3 legacy 模式 SELECT 不发 BEGIN，孤立 SAVEPOINT 的 RELEASE
    # 会直接提交。只在同一真实连接尚无事务时补 BEGIN，不更改全局引擎。
    if (connection.dialect.name == "sqlite"
            and not connection.connection.driver_connection.in_transaction):
        connection.exec_driver_sql("BEGIN")


def _insert_school(name: str, multi_campus: bool, campuses: list[str]) -> None:
    # 已 flush 的本批学校也参与相同查询；绝不用 casefold 猜数据库 collation。
    if db.session.scalar(db.select(School.id).where(School.name == name).limit(1)):
        raise _RowFailure("学校名称已存在")
    school = School(name=name, multi_campus=multi_campus, status="enabled")
    db.session.add(school)
    db.session.flush()
    for campus_name in campuses:
        # 校区也按实际列比较规则查重，避免 Python 大小写规则替代数据库规则。
        if db.session.scalar(db.select(Campus.id).where(
            Campus.school_id == school.id, Campus.name == campus_name,
        ).limit(1)):
            raise _RowFailure("校区名称不能重复")
        db.session.add(Campus(school_id=school.id, name=campus_name, status="enabled"))
        db.session.flush()


def _import_rows(admin: User, rows: list[tuple[int, list[str]]]) -> dict:
    failures = []
    success_count = 0
    try:
        _ensure_outer_transaction()
        for row_number, values in rows:
            guard.assert_import_runtime_ready()
            try:
                name, multi_campus, campuses = _validate_row(values)
                with db.session.begin_nested():
                    _insert_school(name, multi_campus, campuses)
            except _RowFailure as exc:
                failures.append({"row": row_number, "reason": str(exc)})
            except IntegrityError as exc:
                if not _is_school_name_conflict(exc):
                    raise
                failures.append({"row": row_number, "reason": "学校名称已存在"})
            else:
                success_count += 1
        result = {
            "total_rows": len(rows), "success_count": success_count,
            "failure_count": len(failures), "failures": failures,
        }
        admin_log_service.record_admin_log(
            admin, target_type="import", target_id=0, target_label="学校批量导入",
            action="import_schools", reason=f"成功 {success_count} / 失败 {len(failures)}",
        )
        guard.assert_import_runtime_ready()
        db.session.commit()
        return result
    except (ApiError, guard.ImportRuntimeError):
        db.session.rollback()
        raise
    except OperationalError as exc:
        db.session.rollback()
        args = getattr(exc.orig, "args", ())
        if args and type(args[0]) is int and args[0] in {1213, 1205}:
            # 交既有 app handler 映射系统忙；不是未知错误，不自动重试。
            raise
        # 尤其提交中 2013：回滚仅作清理，不能证明数据库没有提交。
        raise ApiError(ErrorCode.INTERNAL_ERROR) from None
    except Exception:
        db.session.rollback()
        raise ApiError(ErrorCode.INTERNAL_ERROR) from None


def import_schools(admin: User, file_storage) -> dict:
    """导入学校并返回 SchoolImportResult；请求/文件错误不写业务或日志。"""
    suffix, data = _read_upload(file_storage)
    guard.assert_import_runtime_ready()
    rows = _read_csv(data) if suffix == ".csv" else _read_xlsx(data)
    del data  # 文件字节不进入事务、不缓存、不落盘。
    return _import_rows(admin, rows)
