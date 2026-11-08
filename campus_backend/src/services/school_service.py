"""学校域服务：公开列表（仅启用）+ b5 管理维护（CRUD / 三表迁移 / 重算）。

管理端查询不走 ``scoped_query``（管理员跨校是需求本职）；展示名重算
按认证态执行（``_recalc_single_user``：仅 approved 传本人学校/有效校区，
其余认证态仅昵称；banned 与认证态独立）；学校/校区/迁移/重算/日志同一
事务，失败整体回滚。唯一冲突判别同导入方言规则（MySQL 1062 末尾
``for key`` 精确键名 / SQLite 精确表名+列名）。
"""

import re

from sqlalchemy import update as sa_update
from sqlalchemy.exc import IntegrityError

from src.common.errors import ApiError, ErrorCode
from src.model import (
    AuthApplication,
    Campus,
    Product,
    School,
    User,
    db,
    prefix,
)
from src.services import admin_log_service


def list_enabled() -> list[dict]:
    """全部启用的学校与校区，按名称排序，返回契约 SchoolWithCampuses 裸数据。

    不分页——数据量小，注册/认证页选择器需一次取全（契约注明该取舍）；
    停用学校与停用校区一律不出现。维护入口属批次 5 管理域。
    """
    schools = list(
        db.session.scalars(
            db.select(School).where(School.status == "enabled").order_by(School.name)
        )
    )
    result: list[dict] = []
    for school in schools:
        item = school.ref_dict()
        # relationship 已按名称排序；仅暴露启用中的校区
        item["campuses"] = [
            campus.ref_dict() for campus in school.campuses if campus.status == "enabled"
        ]
        result.append(item)
    return result


# ============================================================
# b5 学校维护（管理 CRUD + 关多校区三表迁移 + 展示名联动重算）
# ============================================================

# 注意：管理端查询不走 scoped_query（管理员跨校是需求本职）。
_NAME_MAX = 50          # 学校名（契约 SchoolUpsertInput）
_CAMPUS_NAME_MAX = 64   # 校区名
_SCHOOL_STATUSES = ("enabled", "disabled")


def _fields_error(fields: dict[str, str]) -> ApiError:
    return ApiError(ErrorCode.VALIDATION_ERROR, data={"fields": fields})


def _school_manage_item(school: School) -> dict:
    """契约 SchoolManageItem（全量含停用；campuses 嵌套含停用校区）。"""
    return {
        "id": school.id,
        "name": school.name,
        "multi_campus": bool(school.multi_campus),
        "status": school.status,
        "campuses": [
            {
                "id": campus.id,
                "name": campus.name,
                "status": campus.status,
            }
            for campus in school.campuses  # relationship 已按名称排序
        ],
    }


def _unique_school_conflict(exc: Exception) -> ApiError:
    """学校名唯一冲突识别（判别同导入 §3.6 双方言规则，不复用用户域映射）。

    - MySQL：仅接受 driver 错误号 1062 且末尾 ``for key '<表>.<约束>'`` 提取
      后与 ``name`` 或精确运行时完整表名 ``<DB_TABLE_PREFIX>schools.name``
      比较；
    - SQLite：精确比较实际表名+列名。
    未识别冲突维持 9003 兜底（学校名唯一是唯一约束面）。
    """
    orig = getattr(exc, "orig", None)
    text = str(orig) if orig is not None else str(exc)
    full_table = f"{prefix('schools')}.name"
    lowered = text.lower()
    if "1062" in lowered or "duplicate entry" in lowered:
        # 末尾 for key '<...>' 提取：仅精确键名命中才判重名
        match = re.search(r"for key '([^']+)'", text)
        if match and (match.group(1).endswith(".name") or match.group(1) == full_table):
            return ApiError(ErrorCode.CONFLICT)
    if "unique constraint failed" in lowered:
        # SQLite：精确比较实际表名+列名
        for token in lowered.split(":")[-1].split(","):
            if token.strip() == full_table.lower():
                return ApiError(ErrorCode.CONFLICT)
    return ApiError(ErrorCode.CONFLICT)


def _school_name_taken(name: str, school_id: int) -> bool:
    return db.session.query(School.id).filter(
        School.name == name, School.id != school_id
    ).first() is not None


def _is_school_name_conflict(exc: IntegrityError) -> bool:
    """只识别学校名称唯一键，其他完整性错误不能伪装成重名。"""
    orig = exc.orig
    args = getattr(orig, "args", ())
    text = str(orig)
    table = prefix("schools")
    if len(args) >= 2 and args[0] == 1062:
        match = re.search(r"for key '([^']+)'\s*$", str(args[1]))
        return bool(match and match.group(1) in {"name", f"{table}.name"})
    return text.lower() == f"unique constraint failed: {table}.name".lower()


def _validate_campus_items(items, *, allow_ids: bool, fields: dict) -> list[dict]:
    """campuses[] 结构复验：name 1–64、status 枚举、id 归属与集合内唯一。"""
    if not isinstance(items, list) or not items:
        fields["campuses"] = "多校区学校必须提供至少一个校区"
        return []
    seen_ids: set[int] = set()
    normalized: list[dict] = []
    for _idx, item in enumerate(items):
        if not isinstance(item, dict):
            fields["campuses"] = "校区项必须为对象"
            return []
        name = item.get("name")
        if not isinstance(name, str) or not 1 <= len(name) <= _CAMPUS_NAME_MAX:
            fields["campuses"] = "校区名称长度须为 1–64 字符"
            return []
        status = item.get("status")
        if status is not None and status not in _SCHOOL_STATUSES:
            fields["campuses"] = "校区 status 取值非法"
            return []
        entry: dict = {"name": name, "status": status or "enabled"}
        raw_id = item.get("id")
        if raw_id is not None:
            if not allow_ids:
                fields["campuses"] = "创建不接受已有校区 id"
                return []
            if isinstance(raw_id, bool) or not isinstance(raw_id, int) or raw_id < 1:
                fields["campuses"] = "校区 id 必须为正整数"
                return []
            if raw_id in seen_ids:
                fields["campuses"] = "校区 id 在本次提交集合内重复"
                return []
            seen_ids.add(raw_id)
            entry["id"] = raw_id
        normalized.append(entry)
    return normalized


def _campus_referenced(campus_id: int) -> bool:
    """校区被 users / auth_applications / products 任一引用即不可删除。"""
    for model in (User, AuthApplication, Product):
        if db.session.query(model.id).filter(model.campus_id == campus_id).first():
            return True
    return False


def _recalc_single_user(user: User, school: School) -> None:
    """按认证态重算单个展示名（R1：调用方按 auth_status 选择传参）。

    - approved：学校关联有效时「昵称-学校」；**仅多校区且本人校区非 NULL
      且校区确属本校**才追加 ``(校区)`` 后缀（历史 NULL 保持无后缀；
      异常关联不拼用他校校区、不猜造）；
    - unverified / pending / rejected：仅昵称（即使残留 school/campus）；
    - banned 与认证态独立（banned+approved 按 approved 规则，不因 ban 剥
      后缀）——banned 不是认证态，不进本分支，保持原样。
    """
    if user.auth_status == "approved":
        campus = user.campus if user.campus_id is not None else None
        if campus is not None and campus.school_id != school.id:
            campus = None  # 异常关联（校区不属本人学校）不拼接、不猜造
        user.display_name_recalc(school, campus)
    else:
        user.display_name_recalc(None, None)


def _recalc_school_users(school: School) -> int:
    """受影响用户（school_id 挂本校）批量重算；返回重算人数。"""
    users = db.session.scalars(
        db.select(User).where(User.school_id == school.id)
    ).all()
    for user in users:
        _recalc_single_user(user, school)
    return len(users)


def _recalc_campus_users(campus: Campus) -> int:
    """校区改名后的受影响用户重算（本人校区 = 该校区的用户）。"""
    users = db.session.scalars(
        db.select(User).where(User.campus_id == campus.id)
    ).all()
    school = campus.school
    for user in users:
        _recalc_single_user(user, school)
    return len(users)


def admin_list_schools() -> list[dict]:
    """学校全量列表（含停用；管理端视角，不分页，按学校名升序）。"""
    schools = db.session.scalars(db.select(School).order_by(School.name)).all()
    return [_school_manage_item(school) for school in schools]


def _validate_school_base(payload: dict, fields: dict) -> dict:
    """name / multi_campus / status 复验（结构层；campuses 由转换层处理）。"""
    if not isinstance(payload, dict):
        raise _fields_error({"body": "请求体必须为 JSON 对象"})
    name = payload.get("name")
    if not isinstance(name, str) or not 1 <= len(name) <= _NAME_MAX:
        fields["name"] = f"名称长度须为 1–{_NAME_MAX} 字符"
    multi_campus = payload.get("multi_campus")
    if not isinstance(multi_campus, bool):
        fields["multi_campus"] = "multi_campus 必须为布尔"
    status = payload.get("status")
    if status is not None and status not in _SCHOOL_STATUSES:
        fields["status"] = "status 取值非法"
    return {
        "name": name,
        "multi_campus": multi_campus,
        "status": status if status is not None else None,
    }


def admin_create_school(operator: User, payload: dict) -> dict:
    """新增学校：结构 9001 → 重名 409/9003（预检 + 唯一约束兜底）。

    创建不接受已有 campus id 或 merge_campus_id（避免跨校引用）；
    multi_campus=true 必填 ≥1 campuses；false 拒绝非空 campuses；
    学校及新校区缺省 enabled；同事务写操作日志。
    """
    fields: dict[str, str] = {}
    base = _validate_school_base(payload, fields)
    campuses_in = payload.get("campuses")
    merge_campus_id = payload.get("merge_campus_id")
    if merge_campus_id is not None:
        fields["merge_campus_id"] = "创建不接受 merge_campus_id"
    if base["multi_campus"] is True:
        campuses = _validate_campus_items(campuses_in, allow_ids=False, fields=fields)
    else:
        if campuses_in:  # 单校区创建拒绝非空 campuses
            fields["campuses"] = "单校区学校必须省略校区集合"
        campuses = []
    if fields:
        raise _fields_error(fields)

    if db.session.query(School.id).filter(School.name == base["name"]).first():
        raise ApiError(ErrorCode.CONFLICT)  # 重名预检
    school = School(
        name=base["name"],
        multi_campus=base["multi_campus"],
        status=base["status"] or "enabled",
    )
    db.session.add(school)
    db.session.flush()
    for campus in campuses:
        db.session.add(Campus(school_id=school.id, name=campus["name"], status=campus["status"]))
    admin_log_service.record_admin_log(
        operator, "school", school.id, f"学校 {school.name}", "school_create"
    )
    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        raise _unique_school_conflict(exc) from None
    return _school_manage_item(school)


def _apply_campus_set(
    school: School, campuses: list[dict], fields: dict, *, delete_missing: bool = True
) -> tuple[int, set[int]]:
    """校区集合替换：带 id 更新/保留、不带新建、缺失既有 id 删除。

    删除前核引用（users/auth_applications/products 任一引用 → 9003）；
    ``true→false`` 关多校区场景传 ``delete_missing=False``——被删校区的
    三表迁移先行、迁移完成后由关闭分支统一删除（避免迁移前误判被引用）。
    返回 (被删除校区数, 改名校区 id 集合)——后者供改名联动展示名重算
    （recalc_targets）。id 归属校验（须属该校）在此处完成。
    """
    existing = {campus.id: campus for campus in school.campuses}
    submitted_ids = {item["id"] for item in campuses if "id" in item}
    for raw_id in submitted_ids:
        if raw_id not in existing:
            fields["campuses"] = "校区 id 须属于该校"
            raise _fields_error(fields)
    removed = 0
    renamed_ids: set[int] = set()
    if delete_missing:
        for campus_id, campus in existing.items():
            if campus_id not in submitted_ids:
                if _campus_referenced(campus_id):
                    raise ApiError(ErrorCode.CONFLICT)  # 删除被引用校区 → 9003
                db.session.delete(campus)
                removed += 1
    for item in campuses:
        if "id" in item:
            campus = existing[item["id"]]
            if campus.name != item["name"]:
                renamed_ids.add(campus.id)  # 校区改名 → 联动重算其用户
            campus.name = item["name"]
            campus.status = item["status"]
        else:
            db.session.add(
                Campus(school_id=school.id, name=item["name"], status=item["status"])
            )
    return removed, renamed_ids


def admin_update_school(operator: User, school_id: int, payload: dict) -> dict:
    """编辑学校（转换语义按 §3.4；重算与日志同事务，失败整体回滚）。

    - ``false→false`` 省略 campuses 保留既有校区（不得删除保留校区）；
    - ``false→true`` 保留原 campus ID，原 NULL 的三表行不自动迁移；
    - ``true→false``：``merge_campus_id`` 必填、须属本校且在本次提交集合
      内（9001 fields.merge_campus_id）——三表一并迁移至保留校区后删除
      其余校区、multi_campus=false，迁移计数写日志 reason，全校重算；
    - 可选 status 省略保留原值；**仅重复停用且无其他变化 → 9003**，
      有其他合法更改不因此拒绝；
    - 学校/校区改名按认证态联动重算受影响用户。
    """
    school = db.session.get(School, school_id)
    if school is None:
        raise ApiError(ErrorCode.NOT_FOUND)
    fields: dict[str, str] = {}
    base = _validate_school_base(payload, fields)
    campuses_in = payload.get("campuses")
    merge_campus_id = payload.get("merge_campus_id")
    if fields:
        raise _fields_error(fields)

    old_multi = school.multi_campus
    new_multi = base["multi_campus"]
    name_changed = base["name"] != school.name
    campuses_submitted = campuses_in is not None
    migrated_counts: dict[str, int] = {}

    # ---- 结构校验与迁移准备（先全部校验，再统一落库）----
    # 省略 campuses = 保留既有校区（false→false 不删保留校区；true→true
    # 不动校区集合；true→false 必须提交——merge_campus_id 须在集合内）
    campus_items: list[dict] = []
    closing = new_multi is False and old_multi is True
    if new_multi is True:
        if campuses_in is not None:
            campus_items = _validate_campus_items(campuses_in, allow_ids=True, fields=fields)
        if merge_campus_id is not None:
            fields["merge_campus_id"] = "仅关闭多校区时接受 merge_campus_id"
    elif closing:
        # true→false：merge_campus_id 必填、属本校、在提交集合内
        if merge_campus_id is None:
            raise _fields_error(
                {"merge_campus_id": "请选择本次提交的保留校区"}
            )
        if campuses_in is None:
            raise _fields_error(
                {"merge_campus_id": "请选择本次提交的保留校区"}
            )
        if (
            not isinstance(merge_campus_id, int)
            or db.session.get(Campus, merge_campus_id) is None
            or db.session.get(Campus, merge_campus_id).school_id != school.id
        ):
            fields["merge_campus_id"] = "保留校区须属于该校"
        campus_items = _validate_campus_items(campuses_in, allow_ids=True, fields=fields)
        if not fields and merge_campus_id not in {
            item.get("id") for item in campus_items
        }:
            fields["merge_campus_id"] = "请选择本次提交的保留校区"
    elif campuses_in is not None:
        campus_items = _validate_campus_items(campuses_in, allow_ids=True, fields=fields)
    if fields:
        raise _fields_error(fields)

    # 校区归属属于字段校验，必须先于名称冲突；避免先修改学校触发 autoflush。
    if campuses_submitted:
        existing_ids = {campus.id for campus in school.campuses}
        if any(item.get("id") not in existing_ids for item in campus_items if "id" in item):
            raise _fields_error({"campuses": "校区 id 须属于该校"})

    if name_changed and _school_name_taken(base["name"], school.id):
        raise ApiError(ErrorCode.CONFLICT)

    # ---- 重复停用判定：仅重复停用且无其他变化 → 9003 ----
    other_changes = name_changed or old_multi != new_multi or campuses_submitted
    if (
        school.status == "disabled"
        and (base["status"] or school.status) == "disabled"
        and not other_changes
    ):
        raise ApiError(ErrorCode.CONFLICT)  # 仅重复停用

    # ---- 落库（同一事务：学校/校区/迁移/重算/日志）----
    keep_campus_id = merge_campus_id if new_multi is False and old_multi is True else None
    school.name = base["name"]
    if name_changed:
        # 唯一键是并发竞争的最终裁判；在其他变更之前 flush，覆盖 autoflush。
        try:
            db.session.flush()
        except IntegrityError as exc:
            db.session.rollback()
            if _is_school_name_conflict(exc):
                raise ApiError(ErrorCode.CONFLICT) from None
            raise
    school.multi_campus = new_multi
    if base["status"] is not None:
        school.status = base["status"]
    renamed_campus_ids: set[int] = set()
    if campuses_submitted and not closing:
        _, renamed_campus_ids = _apply_campus_set(school, campus_items, fields)
    elif closing:
        # 关多校区：保留校区随集合更新/保留，其余校区**先迁移后删除**
        _, renamed_campus_ids = _apply_campus_set(
            school, campus_items, fields, delete_missing=False
        )

    if closing:
        # 三表迁移：users / auth_applications / products 指向被删校区的
        # campus_id 全部并至保留校区；原 NULL 保持；FK 无悬挂
        other_ids = [
            campus.id for campus in school.campuses if campus.id != keep_campus_id
        ]
        if other_ids:
            for model_name, model in (
                ("users", User),
                ("auth_applications", AuthApplication),
                ("products", Product),
            ):
                result = db.session.execute(
                    sa_update(model)
                    .where(model.campus_id.in_(other_ids))
                    .values(campus_id=keep_campus_id)
                )
                migrated_counts[model_name] = result.rowcount
            # 删除其余校区（迁移后无引用）
            for campus_id in other_ids:
                campus = db.session.get(Campus, campus_id)
                if campus is not None:
                    db.session.delete(campus)

    # 重算（关多校区 / 重开 false→true / 学校改名均触发；改名失败注入测试
    # 断言整体回滚）
    recalc_targets: list[User] = []
    if old_multi != new_multi or name_changed:
        recalc_targets = list(
            db.session.scalars(db.select(User).where(User.school_id == school.id))
        )
    elif renamed_campus_ids:
        # 校区改名：仅重算归属被改名校区的用户
        recalc_targets = list(
            db.session.scalars(
                db.select(User).where(User.campus_id.in_(renamed_campus_ids))
            )
        )
    for user in recalc_targets:
        _recalc_single_user(user, school)

    reason = None
    if migrated_counts:
        reason = (
            f"关多校区合并至校区 {keep_campus_id}："
            + "、".join(f"{name} {count} 行" for name, count in migrated_counts.items())
        )
    admin_log_service.record_admin_log(
        operator, "school", school.id, f"学校 {school.name}", "school_update",
        reason=reason,
    )
    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        if _is_school_name_conflict(exc):
            raise ApiError(ErrorCode.CONFLICT) from None
        raise
    return _school_manage_item(school)
