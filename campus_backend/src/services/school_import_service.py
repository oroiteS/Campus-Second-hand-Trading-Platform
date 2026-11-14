"""学校导入：有界读取 → 完整文件解析 → 共用行校验/批事务。

Reader 交付 (记录结束物理行号, 原始单元格列表)；文件级检查必须全部完成
才允许写库。CSV 与 XLSX 共用 _collect_rows / _validate_row / _import_rows；
XLSX 的 ZIP 资源闸前置于 load_workbook。路由由后续接线块挂载；请求不读
取环境、不修改解析器全局值。
"""

import csv
import re
import zipfile
import zlib
from collections.abc import Iterable
from io import BytesIO, StringIO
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
# XLSX ZIP 资源闸（R4/统一）：与行/单元格上限职责分明——后者只防巨型工作表。
_MAX_ZIP_MEMBERS = 50
_MAX_ZIP_MEMBER_BYTES = 20 * 1024 * 1024
_MAX_ZIP_TOTAL_BYTES = 50 * 1024 * 1024
_MAX_ZIP_RATIO = 200
_ZIP_CHUNK_BYTES = 256 * 1024
# openpyxl/zip 解析面对损坏与恶意内容的异常收敛；guard.ImportRuntimeError
# 属 RuntimeError，不在其列，篡改防护保持 fail-closed 原样上抛。
_XLSX_PARSE_ERRORS = (
    zipfile.BadZipFile, zlib.error, EOFError, OSError, ValueError,
    KeyError, IndexError, TypeError, AttributeError, SyntaxError,
)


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


def _scan_xlsx_zip(data: bytes) -> None:
    """ZIP 逐成员有界校验，前置于 load_workbook；解压炸弹防护由本段承担。

    不信任 ZipInfo 元数据：用 zf.open 分块实际解压并累计，超限即中断
    读取。任一闸触发 → 整文件 6001（文件级，不做部分成功）。目录成员
    （/结尾、size=0）安全跳过，压缩比计算对零压缩尺寸防除零。本段无
    guard 调用，RuntimeError 捕获不会掩盖 ImportRuntimeError。
    """
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            members = archive.infolist()
            if len(members) > _MAX_ZIP_MEMBERS:
                raise ApiError(ErrorCode.IMPORT_PARSE_ERROR)
            total = 0
            for member in members:
                if member.is_dir():
                    continue
                consumed = 0
                with archive.open(member) as stream:
                    while chunk := stream.read(_ZIP_CHUNK_BYTES):
                        consumed += len(chunk)
                        total += len(chunk)
                        if (consumed > _MAX_ZIP_MEMBER_BYTES
                                or total > _MAX_ZIP_TOTAL_BYTES):
                            raise ApiError(ErrorCode.IMPORT_PARSE_ERROR)
                if member.compress_size <= 0:
                    if consumed:  # 元数据谎报零压缩尺寸却解出字节。
                        raise ApiError(ErrorCode.IMPORT_PARSE_ERROR)
                elif consumed >= _MAX_ZIP_RATIO * member.compress_size:
                    raise ApiError(ErrorCode.IMPORT_PARSE_ERROR)  # 压缩比 ≥ 200。
    except (zipfile.BadZipFile, zlib.error, RuntimeError, EOFError, OSError):
        # 伪 zip/损坏流/加密成员/未支持压缩法等：文件整体读不了。
        raise ApiError(ErrorCode.IMPORT_PARSE_ERROR) from None


def _cell_text(value: object) -> str:
    """单元格 → 与 csv 同构纯文本：空单元格为空串，其余按 str 纯文本。"""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return str(value)


def _read_xlsx(data: bytes) -> list[tuple[int, list[str]]]:
    """XLSX reader：ZIP 资源闸先行；行值进入与 CSV 完全相同的校验路径。

    行号 = 工作表物理行号（表头=1，数据自 2 起）；仅取首个工作表；
    XXE/实体爆炸由进程级 defusedxml 在解析时拒绝。openpyxl 延迟导入，
    顶层 import 链不早于 guard。
    """
    import openpyxl
    from openpyxl.utils.exceptions import InvalidFileException

    _scan_xlsx_zip(data)
    workbook = None
    try:
        workbook = openpyxl.load_workbook(BytesIO(data), read_only=True, data_only=True)
        worksheet = workbook.worksheets[0]  # 仅首个工作表；零工作表 → 6001

        def records():
            for index, values in enumerate(worksheet.iter_rows(values_only=True), start=1):
                guard.assert_import_runtime_ready()
                yield index, [_cell_text(value) for value in values]

        return _collect_rows(records())
    except (*_XLSX_PARSE_ERRORS, InvalidFileException):
        # 若源于运行时篡改，保留 guard 的 fail-closed 语义（对齐 _read_csv）。
        guard.assert_import_runtime_ready()
        raise ApiError(ErrorCode.IMPORT_PARSE_ERROR) from None
    finally:
        if workbook is not None:
            workbook.close()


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


def _busy_operational_error(exc: BaseException) -> OperationalError | None:
    """沿异常上下文链找 errno ∈ {1213, 1205} 的原 OperationalError。

    真实 MySQL 死锁（应用为牺牲方）触发 InnoDB 整事务隐式回滚、SAVEPOINT
    消亡：begin_nested 退出重发 ROLLBACK TO SAVEPOINT 抛 1305 并替换原
    errno（R10 §L-1213 双故障序列）。按链归并取原始异常对象，1305 不得
    掩盖原 errno；seen 集合防上下文环，只认精确 int errno。
    """
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if isinstance(exc, OperationalError):
            args = getattr(exc.orig, "args", ())
            if args and type(args[0]) is int and args[0] in {1213, 1205}:
                return exc
        exc = exc.__context__
    return None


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
        busy = _busy_operational_error(exc)
        if busy is not None:
            # 1213/1205 原样上抛（含被 1305 替换后沿链归并的原始异常），
            # 交既有 app handler 映射系统忙；回滚仅此一次，不自动重试。
            raise busy from exc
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
