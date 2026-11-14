# b5be2 统计与导入 · 完整任务级审查报告（T1 首审）

**结论：通过（0 阻断 / 0 建议）；真实 MySQL 项与 EXPLAIN/P95 分账归 int5。本通过≠合入 int5 授权，不等于批次/G1/G2/G3 放行。**

- 审查日期：2026-11-09（Asia/Shanghai）。
- **首审声明：本报告是 b5be2 卡的第一份完整任务级审查，全新独立实例，未参与本卡任何块的实现，也不是任何先前审查的同源复审。** 与既有凭据的关系仅为引用——guard 第 0 块独审（[b5-be2-guard-T1.md](b5-be2-guard-T1.md) T1 阻断 + R2 同源复审通过）按零漂移证据沿用（见 §B7），不重做已审面；统计、CSV/XLSX 业务、三路由接线与全部例外边界为本审新增独立实证。
- 被审对象：`.worktree/b5be2`，分支 `feat/be/b5-admin-stats` @ `3f5443b3a2a0a145799fe3ffbc82aabb8636601a`（审查起止工作树干净）。
- 累计范围：自集成检出点 `85805c91a806a86b8aa5dac058009e5d969ada47`（merge-base 实证）→ HEAD；开发提交恰 7 个（`a39383c8`/`8c24f562`/`e72ccddb`/`d7ac520d`/`1db8ec03`/`ef9a33d5`/`3f5443b3`），另有 2 个 docs/review 报告提交（`2b2ad328`/`33017ce5`）不计入开发面。
- 对照依据：主仓[任务卡 05-统计与导入](../../docs/plan/backend/05-统计与导入.md)（176 行 v2.3 全文，含 R8/R7/R6、§链.1/2/3、交付物清单、审查重点 0–8、末尾五段用户裁定补记）；冻结契约 OpenAPI 0.6.0 / WS 0.3.0（git 单 SHA `164a60e4`，三文件实测零 diff）；主仓[批次计划 05-管理域](../../docs/plan/05-管理域.md) §2/§3.6/§3.7；本树项目规范与后端总纲。
- 审查方式：只读审查（唯一仓库写入为本报告）；测试独立复跑与源码变异负控在本树 `.venv/bin/python` 直调执行，未 uv run/install/sync，未启停服务/容器，未触碰 b5be/int5/b5fe 树与主仓工作树（主仓 docs/plan 只读），未使用 ps/reset/clean/stash。

---

## A. 范围核验 — ✅

1. **`git diff --name-status 85805c91..HEAD -- campus_backend` 恰 15 文件**，逐一归属交付物清单 ∪ 已批准例外，**无多一个、无少一个**：
   - 交付物：`src/services/stats_service.py`（新 126 行）、`src/services/school_import_service.py`（新 306 行）、`src/routes/admin.py`（尾追加 +52/-0）、`src/common/xlsx_guard.py`（新 109 行）、`tests/test_admin_stats.py`（新 506 行）、`tests/test_school_import.py`（新 1611 行）、`tests/test_admin_logs.py`（+9/-0）；
   - 卡内允许：`src/app.py`（+8 行级 guard 段）、`src/config.py`（+4 仅开关）；
   - 六项用户例外：`main.py`、`.env.example`、`README.md`、`src/common/errors.py`、`tests/test_admin_routes.py`、`tests/test_system.py`（逐文件边界见 §E）。
   - `pyproject.toml` / `uv.lock` / `migrations/` / `docs/api/**` / `docs/plan/**` 均零 diff——零新增依赖、零新增迁移、零契约触碰由范围面直接成立。
2. **开发提交逐一对账**：7 提交与卡「实施顺序」0–5 粒度一致；`8c24f562` 恰 main/app/启动测试三文件（B1 修复），`e72ccddb` 恰 .env.example/README 两文件（S2），`3f5443b3` 恰 6 文件（接线块）。
3. **`docs/review/b5-be2-guard-T1.md` 为唯一非 campus_backend 新增文件**（既有分项报告），属报告提交产物，不在业务白名单核验面。

## B. 适用清单逐项判定（10 项全过，无阻断）

| # | 清单项 | 判定 | 核心证据（文件:行） |
| --- | --- | --- | --- |
| 1 | 范围核验 | ✅ 通过 | §A 全表；15 文件逐一对账；`.env` 不入 git（`git ls-files` 空） |
| 2 | app.py 分段边界（R8/B2） | ✅ 通过 | 见 §C2 |
| 3 | 契约对齐 | ✅ 通过 | 见 §C3 |
| 4 | 统计口径与性能 | ✅ 通过（EXPLAIN/P95 分账） | 见 §C4 |
| 5 | CSV 导入事务（R1+R3/B10+R5核验1） | ✅ 通过 | 见 §C5 |
| 6 | XLSX 安全（R4统一+R5核验3） | ✅ 通过 | 见 §C6 |
| 7 | guard 零漂移复核 | ✅ 通过 | 见 §C7 |
| 8 | 例外执行边界（①–⑦） | ✅ 通过（不扩大） | 见 §E |
| 9 | 测试质量与独立复跑 | ✅ 通过 | 见 §D/§F |
| 10 | 数据隔离 | ✅ 通过 | 见 §H |

## C. 分项详证

### C2. app.py 分段边界（R8/B2） — ✅

- 真实顺序（审计 import 链与工厂体）：[app.py:39-41](../../campus_backend/src/app.py#L39-L41) 创建 Flask → 加载实际 `app.config` → `initialize_import_runtime(app.config)`；[app.py:43-44](../../campus_backend/src/app.py#L43-L44) Socket.IO 模块与 router **改为工厂内后置局部导入**（顶层 import 已移除，diff 证实）；扩展/`socketio.init_app`（:50-55）、`register_routes`（:63）、`_register_error_handlers`（:64）全部在 guard 之后；后台 worker/同步任务段（:65-103）原样保持且后置。
- **errorhandler 段零改动**：[app.py:139-204](../../campus_backend/src/app.py#L139-L204)（含 OperationalError 1213/1205 五入口映射）在 `git diff 85805c91..HEAD` 中无任何 hunk 触及。
- [main.py:8-14](../../campus_backend/main.py#L8-L14)：仅把自己的 Socket.IO import 从模块级移入 `main()` 内——恰 3 行 diff，仅导入时序。
- [config.py:159](../../campus_backend/src/config.py#L159)：仅追加 `OPENPYXL_DEFUSEDXML = _env_str("OPENPYXL_DEFUSEDXML")` 及 2 行注释（diff +4/-0）；**`MIGRATION_WINDOW` 相关行零触碰**（基线存在的 `_env_migration_window` 与 `Config.MIGRATION_WINDOW` 在 HEAD 原样在位）。
- [errors.py:48-50](../../campus_backend/src/common/errors.py#L48-L50)：仅新增 `IMPORT_PARSE_ERROR = (6001, 422, "导入文件无法解析")` 与注释改写；无其他码/ApiError/映射改动。
- guard 三要求核验：`config` 由工厂传入且 [config.py:159](../../campus_backend/src/config.py#L159) 为唯一读取点（无散落 getenv）；[xlsx_guard.py:49-51](../../campus_backend/src/common/xlsx_guard.py#L49-L51) openpyxl/defusedxml 为函数内延迟导入（模块顶层零第三方解析器 import，[school_import_service.py:162-163](../../campus_backend/src/services/school_import_service.py#L162-L163) 同为调用期导入）；`!= "True"` 精确字面（[xlsx_guard.py:88-89](../../campus_backend/src/common/xlsx_guard.py#L88-L89)）。

### C3. 契约对齐 — ✅

- **三契约文件自 `164a60e4` 零 diff**（`git diff 164a60e4..HEAD -- docs/api/` 为空），HEAD 版本行实测 `version: 0.6.0`、WS 0.3.0。
- **运行时 ↔ 契约集合全等（本审独立程序化比对，非仅引用测试断言）**：解析 openapi.yaml 全部 `/admin` path+method 集合 vs `create_app().url_map`（路径参数/方法大小写归一）→ **16 path / 18 op 双侧一致、集合全等 True**；证据 [contract-route-equivalence.txt](/tmp/b5be2-review-ev.t1x9k/contract-route-equivalence.txt)。b5be 既有 13 path / 15 op 零回归另由测试独立钉死（[test_admin_routes.py:231-256](../../campus_backend/tests/test_admin_routes.py#L231-L256)）。
- 三新 op 逐条：`POST /admin/schools/import`（[admin.py:300-313](../../campus_backend/src/routes/admin.py#L300-L313)，multipart `request.files.get("file")`）、`GET /admin/stats/overview`（:282-288）、`GET /admin/stats/trend`（:291-297）——与契约 operationId/path/method/`admin_required`（403/1005、封禁 2006、匿名 401）一致。
- `SchoolImportResult` 字段名/类型逐字段全等：`total_rows/success_count/failure_count/failures[].row/reason`（[school_import_service.py:273-276](../../campus_backend/src/services/school_import_service.py#L273-L276)）；契约 `row minimum 2`（结束物理行号，表头=1）与实现一致；`total_rows minimum 1` 与「空数据 → 6001」自洽（[school_import_service.py:86-87](../../campus_backend/src/services/school_import_service.py#L86-L87)）。
- `days` 校验：缺省 7（[admin.py:268-280](../../campus_backend/src/routes/admin.py#L268-L280) `raw in (None, "")` → 7）、非整数 → 9001 `fields.days`、区间 1–30 在 service（[stats_service.py:90-94](../../campus_backend/src/services/stats_service.py#L90-L94)，`type(days) is not int` 连 bool/浮点/字符串一并拒绝且 SQL 计数断言证明拒绝发生在任何查询之前）。
- 错误码语义与 HTTP 映射：9001/422 `fields.file`（请求级）、6001/422 `data:null`（文件级）、9005/500（未知完整性）、403/1005——与契约三 op 的 422/403/409/500 响应样例逐条对上；`ErrorCode` 常量实测（[errors.py:50](../../campus_backend/src/common/errors.py#L50)、[errors.py:23/27](../../campus_backend/src/common/errors.py#L23-L27)）。
- [admin.py](../../campus_backend/src/routes/admin.py) 既有行零 diff（单一 hunk `@@ -259,3 +259,55 @@` 纯尾追加）；`router.py` 零触碰（diff 空）。

### C4. 统计口径与性能 — ✅（EXPLAIN/P95 分账）

- **固定 4 条聚合单趟**：overview 恰 4 条语句（users 计数+approved 同语句 :34-39、pending 取申请表 :40-42、orders 计数+GMV 同语句 :43-45、商品按分类分组一趟产出 product/on_sale/sold 三计数 :46-59）；SQL 事件监听断言 `len(overview_calls) == 4` 且商品语句恰 1 条、含 3 个 count/1 个 join、无相关子查询、identity_map 为空（[test_admin_stats.py:354-455](../../campus_backend/tests/test_admin_stats.py#L354-L455)，0→1→40 行/1→7→30 日均固定 4/3 条）——无 N×全表扫描。
- **gmv 口径**：`_GMV_STATUSES = ("paid","completed")`（[stats_service.py:15](../../campus_backend/src/services/stats_service.py#L15)），CASE SUM + coalesce（:18-24）；cancelled/closed 排除由状态迁移断言钉死（[test_admin_stats.py:301-330](../../campus_backend/tests/test_admin_stats.py#L301-L330)：同一订单 paid→completed→cancelled→closed 四态 gmv 88.53→88.53→0→0）。
- **快照语义**：注释（[stats_service.py:87-88](../../campus_backend/src/services/stats_service.py#L87-L88)「订单 GMV 归创建日、取当前状态快照」）+ 断言（D1 创建 D2 支付 → new_orders 恒计 D1、gmv 计 D1 且随状态变化；商品软删不回溯 new_products，:321）双证在位。
- **pending_review_count 取申请表**：[stats_service.py:40-42](../../campus_backend/src/services/stats_service.py#L40-L42) `AuthApplication.status == "pending"`；用户 pending ≠ 申请 pending 的区分用例在位（[test_admin_stats.py:182-185](../../campus_backend/tests/test_admin_stats.py#L182-L185)）。
- **trend**：东八区 `cst_now()`（:95，复用 b1 iso8 口径 [model.py:106-114](../../campus_backend/src/model.py#L106-L114)）、半开窗口 `[当日00:00, 明日00:00)`（:96-99）、`DATE(created_at)` 创建日归属（:110-119）、聚合后补零升序（:100-109）；边界实测含 `first-1μs`（排除）、`first`（含入）、今日 00:00/07:59/23:59（抓 ±8h 偏移）、`end`（排除）×days 1/7/30（[test_admin_stats.py:263-298](../../campus_backend/tests/test_admin_stats.py#L263-L298)）+ 手写 SQL DATE 对账（:290-298）。
- 金额 Decimal→float 两位走既有 `money()` 封装（[stats_service.py:68](../../campus_backend/src/services/stats_service.py#L68)、[model.py:153-155](../../campus_backend/src/model.py#L153-L155)）；手写 SQL 对账（含金额 `123.82` 分账）在 [test_admin_stats.py:216-246](../../campus_backend/tests/test_admin_stats.py#L216-L246)。
- **EXPLAIN 访问路径记录与 P95（预热 2 + 正式 10，P95=第 10 序次）缺席**——卡与批次计划明钉归 int5 真实数据实测，本审不含（§G 分账，不阻断）。

### C5. CSV 导入事务（R1+R3/B10+R5核验1） — ✅

- **2MiB+1 有界读取**：[school_import_service.py:58](../../campus_backend/src/services/school_import_service.py#L58) `read(MAX_FILE_BYTES + 1)`；观察流断言真实读取调用恰 `[2097153]`、Content-Length 谎报无效（[test_school_import.py:746-771](../../campus_backend/tests/test_school_import.py#L746-L771)）。
- **先整文件校验再逐行 SAVEPOINT**：`_read_upload` → `_read_csv/_read_xlsx`（表头/单元格/行数上限全文件级，:69-88）全部完成后 `_import_rows` 才逐行 `begin_nested()`（:259-264）；「不提前写入合法前缀」由 9001/6001 路径 `assert_empty` 全表零行断言（:598-616）。
- **唯一约束判别双方言精确匹配**：[school_import_service.py:212-225](../../campus_backend/src/services/school_import_service.py#L212-L225)——MySQL 仅认 `args[0]==1062`（int 严格类型）+ 消息 `Duplicate entry '` 开头 + 尾段正则 `' for key '([^']+)'\Z`，键与 `{name, School.__tablename__ + ".name"}` 精确比较；`School.__tablename__ = prefix("schools")`（[model.py:161](../../campus_backend/src/model.py#L161)、[model.py:25-45](../../campus_backend/src/model.py#L25-L45)）运行时即带前缀（如 `b5be2-schools.name`），**带/不带表限定两形态同命中、值段不参与判别**；SQLite `str(orig) == "UNIQUE constraint failed: <前缀>schools.name"` 精确全等。17 形态样本电池（含 `b5be2-`/`int5-`/空前缀、值内 `for key` 引号逗号诱饵、尾缀垃圾、字符串 "1062"、1452、多列 UNIQUE、FK 错误）独立断言（[test_school_import.py:1008-1041](../../campus_backend/tests/test_school_import.py#L1008-L1041)）；真实 INSERT 后注入 pymysql 1062 双形态用例（:961-990）证明 SAVEPOINT 回滚后合法行继续。**真实 MySQL 驱动/版本形态实测归 int5（代码注释如实声明 :215-216，不伪称实测）**。
- **其他完整性/未知异常整批 9005**：非匹配 IntegrityError 原样 re-raise → `except Exception` rollback → `ApiError(INTERNAL_ERROR)`（[school_import_service.py:267-269](../../campus_backend/src/services/school_import_service.py#L267-L269)、:295-297）；七类注入（FK/他唯一键/未知 RuntimeError/日志 FK/日志后异常/before_commit/ApiError 原样穿透）断言 `BEGIN` 真实发出、`RELEASE SAVEPOINT` 在场、三表零残留、admin 仍在册（[test_school_import.py:855-934](../../campus_backend/tests/test_school_import.py#L855-L934)）。
- **1213/1205 rollback 后原样上抛**（:287-292，交既有 app handler 映射系统忙）；**1062/2013 → 9005** 且「提交中 2013 的 rollback 仅作清理、不断言未提交」（:293-294 注释+用例 :936-959 注入明确发生在 commit 前）。
- **成功业务与 import 日志同一 commit**：`record_admin_log`（[admin_log_service.py:14-26](../../campus_backend/src/services/admin_log_service.py#L14-L26)，签名与 §链.2 消费面一致）在 :277-280，唯一 `db.session.commit()` 在 :282；commit 包装断言提交前 School/Campus/Log 同时就位且恰一次 commit（[test_school_import.py:623-638](../../campus_backend/tests/test_school_import.py#L623-L638)）。
- **名称空白裁定落实**：仅 `strip()` 判空（:191、:205），长度按原始码点 `len(name)`/`len(part)` 计（学校 50 / 校区 64），原文入库（含首尾空白、内嵌换行、emoji、组合字符全量读回断言，[test_school_import.py:668-714](../../campus_backend/tests/test_school_import.py#L668-L714)）；重名按数据库实际比较不用 casefold（:238-240 注释+[test_school_import.py:812-826](../../campus_backend/tests/test_school_import.py#L812-L826)）。
- **布尔冻结枚举**：忽略大小写 `flag.lower()`、不 trim 非空未知值（`" true "`/`" "` → failure，:193-199 + 用例 :678）；未知值 → 行 failure 不静默导入。
- **行号 = 记录结束物理行号**：`yield reader.line_num` 于记录消费后（:99-102）；引号内换行 `"坏\n大学"` 报结束行 7（[test_school_import.py:652-666](../../campus_backend/tests/test_school_import.py#L652-L666)）。
- **全空行跳过不计 total_rows**：空行/全空格行 `continue` 于预算累计之后（:77-85），`total_rows = len(rows)`（:274）不含空行，但空行单元格仍消耗 10000 资源预算（裁定「全空记录跳过仍按文件资源预算计数」，用例 :733-744、:792-801）。
- 其余矩阵逐字对齐批次计划 §2/§3.6：请求级 9001 三态、文件级 6001（损坏/空/表头错/1001 行/解码错/未闭合引号/损坏引号/表头尾空格）13 参数化用例（:717-731）；131072/131073 大字段行级 failure 且请求路径只读校验全局 limit（:773-790）；csv 注入内容按纯文本入库（:681）；失败原因固定短语不回显原文（`len(reason) < 80` 断言 :693）。

### C6. XLSX 安全（R4统一+R5核验3） — ✅

- **ZIP 四闸前置于 `load_workbook`**：[school_import_service.py:165](../../campus_backend/src/services/school_import_service.py#L165) `_scan_xlsx_zip(data)` 先行，:168 才 `load_workbook`；四闸常量 :30-33（成员≤50 / 单成员≤20MiB / 累计≤50MiB / 压缩比≥200）。
- **分块实际解压不信任元数据**：`zf.open(member)` + 256KiB 分块累计 consumed（:129-135），超限中断读取——单成员 20MiB+1（高压缩、文件<2MiB）、累计 50MiB 途中越过、成员数 54>50 三闸均以现场构造字节包实测（[test_school_import.py:1454-1486](../../campus_backend/tests/test_school_import.py#L1454-L1486)）。
- **除零/谎报/目录成员**：`compress_size <= 0` 时 consumed>0 即拒（谎报零压缩尺寸），比值计算仅在 else 分支防除零（:136-140）；目录成员 `is_dir()` 跳过（:126-127，仍计入成员数预算，偏保守）。
- **read_only/data_only + 仅首工作表**（:168-169，零工作表 IndexError 收敛 6001）；**1000 数据行 / 10000 单元格**共用 `_collect_rows` 预算（含无 dimension 部件不补宽的 10001 空单元格用例 :1400-1413）；**行值与 CSV 共用 `_validate_row` 校验路径**、行号=工作表物理行号（enumerate start=1，稀疏前导行保号，:1335-1384）。
- **负测全部真实字节包现场构造**（`zipfile`/`openpyxl.Workbook.save`/手工部件表，零手工文件依赖）：损坏（截 EOCD/压缩流翻转 :1422-1432）、加密成员（补写加密旗标 + 干净对照组 :1434-1452）、巨型 sharedStrings（20MiB+1 :1496-1501）、**XXE 外部实体（工作表/sharedStrings 两位置）/嵌套实体爆炸 billion laughs → 6001 且 `socket` 全家禁用断言零网络**（:1503-1512），并附「除实体外逐字节同构对照组可正常导入」归因证明；进程不崩由断言流程本身与后续用例继续执行证明。
- **请求路径不改全局 csv/XML 配置**：请求侧以只读包装断言零 setter（:779-784、:1101-1110）；篡改后 `assert_import_runtime_ready` 保持 fail-closed 且不修复全局值（子进程用例 :1044-1062）。
- **guard.ImportRuntimeError 不被吞**：`_XLSX_PARSE_ERRORS` 刻意不含 RuntimeError（:37-40 注释）；`_scan_xlsx_zip` 虽捕 RuntimeError 但该段零 guard 调用（:117 注释）；解析异常路径先重验 guard 再收敛 6001（:177-180）；`_import_rows` 对 `(ApiError, ImportRuntimeError)` rollback 后原样上抛（:284-286）。
- **openpyxl 延迟导入不早于 guard**：service 顶层零 openpyxl import，`import openpyxl` 在函数内（:162-163）；运行环境正控断言 `DEFUSEDXML is True` 且 iterparse/fromstring 为 defusedxml 实现（[test_school_import.py:1272-1281](../../campus_backend/tests/test_school_import.py#L1272-L1281)）。

### C7. guard 零漂移复核 — ✅（不重做已审面）

- `git diff e72ccddb（R2 审点）..HEAD` 对 guard 四件：**`xlsx_guard.py` / `config.py` / `app.py` 三文件 diff 为空**（逐字节零漂移）；`tests/test_school_import.py` 恰单一 hunk `@@ -552,3 +552,1060` 纯尾部追加 1057 行、**零删除零修改**（[guard-zero-drift.txt](/tmp/b5be2-review-ev.t1x9k/guard-zero-drift.txt)）——前 552 行启动安全测试与 R2 报告对象逐字节一致。
- 后续 1db8ec03/ef9a33d5/3f5443b3 均未触碰 guard 段（逐提交文件清单复核）；`ImportRuntimeError`/`initialize_import_runtime`/`assert_import_runtime_ready` 语义与已审报告记载完全一致。已审结论（B1 关闭、S1 限制接受、S2 已同步）据此沿用，本审不推翻不重验。

## D. 例外执行边界逐项核（§B8） — ✅ 全部不扩大

| 例外 | 判定 | 证据 |
| --- | --- | --- |
| ① main.py 仅导入时序 | ✅ | diff 恰 3 行（import 移入 `main()`），[main.py:8-14](../../campus_backend/main.py#L8-L14)；Socket.IO run 参数与既有行为未动（R2 测试零漂移覆盖） |
| ② .env.example / README 仅 OPENPYXL 说明 | ✅ | .env.example +5（注释+精确字面）；README 两 hunk 均为启动前提/测试/迁移命令的开关说明，[README.md:37-44](../../campus_backend/README.md#L37-L44)、:150-169；不放宽 fail-closed、不扩大为任意文档 |
| ③ errors.py 仅 6001 | ✅ | [errors.py:48-50](../../campus_backend/src/common/errors.py#L48-L50) 恰一枚举+注释；这是第 0 块 6001 枚举白名单补记的唯一兑现点 |
| ④ test_admin_routes.py 仅三端点适配 | ✅ | docstring 同步 + `_ADMIN_ENDPOINTS` 追加 3 行 + 16/18 精确断言（:227-229）+ **新增** `test_b5be_existing_paths_zero_regression` 独立 13/15 回归（:231-256）+ 挂账用例改为在位断言（:259-268）；无 skip/无弱化/无动态忽略，其余测试未动 |
| ⑤ test_system.py 三处编辑恰如披露 | ✅ | docstring 同步 / `_PENDING` 定义删除 / 排除引用移除（[test_system.py:180-199](../../campus_backend/tests/test_system.py#L180-L199)）；独立 13/15 回归由④新增用例承担，全树回归由 §D 复跑承担 |
| ⑥ test_admin_logs.py 仅补 import 可见性行 | ✅ | 恰 9 行追加于既有筛选用例内（[test_admin_logs.py:118-126](../../campus_backend/tests/test_admin_logs.py#L118-L126)）：记录 import 日志 → `list_logs("import",…)` 命中断言；其余断言零改动 |
| ⑦ 名称空白/布尔枚举裁定落实 | ✅ | §C5 两款逐条；前后空白、50/51、64/65、原文读回、多行记录用例齐（:668-714） |
| 不 skip 不弱化不恒真 | ✅ | 4 个核心测试文件 grep 零 `pytest.mark.skip`/`xfail`/`pytest.skip`（唯一命中为用例名 `blank_rows_skip`）；负向断言全部绑定具体 code/fields/message（如 :605-616、:1301-1307、[test_admin_stats.py:332-339](../../campus_backend/tests/test_admin_stats.py#L332-L339)） |

## E. 独立复跑对照（本审查实例自跑，非引用开发证据）

| 项 | 本审查结果 | 对照 |
| --- | --- | --- |
| pytest 全量（`OPENPYXL_DEFUSEDXML=True TMPDIR=/tmp .venv/bin/python -m pytest -q --basetemp=/tmp/b5be2-t1-rev.zk42/pytest`） | **1244 passed / 0 failed / 0 skipped（623.50s，exit 0）** | 任务卡预期 1244/0/0 ✅；开发自检 1244/633.16s（routes 块 manifest）数字一致，耗时相当 |
| ruff（`.venv/bin/python -m ruff check .`） | **All checks passed!（exit 0）** | 一致 ✅ |
| 四核心文件用例清点（--collect-only） | school_import 123 + admin_stats 32 + admin_routes 14 + admin_logs 10 = **179** | 与开发自检 179 一致；较 guard-R2 面（45+13+9=67）净增 112 业务用例，远超卡「新增预期 ≥25」 |
| 契约↔运行时路由集合 | 16 path / 18 op 集合全等 True | 与契约计数口径（R8/B3：3+15=18 op、13+3=16 path）一致 |
| 迁移 | `migrations/` 自基点零 diff、7 个版本文件、`flask db heads` = `d5f1a2b3c4e5` | 与基线一致，零新增迁移 ✅ |

## F. 变异负控（判别力独立复现）

- 靶点：`school_import_service.py:33` `_MAX_ZIP_RATIO = 200`（ZIP 压缩比闸）。
- 流程（禁 git reset/clean/stash，cp 备份 + SHA256 恢复法）：备份并记录 `backup_sha256 = 991ab540…3f1cd8` → 单行变异 `200 → 10**9`（等效拆除压缩比闸）→ 复跑 `TestXLSXImport::test_xlsx_zip_ratio_gate` **恰红**：`FAILED … DID NOT RAISE ApiError`（1 failed，仅此一例，归因精确）→ `cp` 恢复，`restored_sha256` 与备份逐字一致、`git diff` 空（工作树零留痕）→ 同用例复跑**恰绿**（1 passed）。
- 结论：该负测对压缩比闸具有真实判别力，非恒真；证据链 [mutation-0..3](/tmp/b5be2-review-ev.t1x9k/manifest.json)。

## G. 分账声明

- **真实 MySQL 项归 int5**：唯一键 1062 真实驱动/版本消息形态（带/不带表限定、连字符前缀、值含引号、collation）、1213/1205 真实双事务交错、EXPLAIN 访问路径记录、P95（预热 2 + 正式 10，P95=第 10 序次）——本审以 SQLite/fake 桩 + 方言编译验证为界，代码与测试均已如实标注「不是 MySQL 实测」（[school_import_service.py:215-216](../../campus_backend/src/services/school_import_service.py#L215-L216)、[test_admin_stats.py:3-4](../../campus_backend/tests/test_admin_stats.py#L3-L4)），不冒称覆盖。
- **本审通过 ≠ 合入 int5 授权**：独审通过后由主 agent 向用户申请合并确认；b5be2 完整导入交付判定以本审通过为前置，G2/G3 不在本卡范围。
- guard 第 0 块结论（含 B1 关闭、S1/S2 处置）沿用 R2，不在本审重开。

## H. 数据隔离 — ✅

- 测试体系全量走 fake 桩 + 内存 SQLite + `tmp_path` 真实临时文件（[conftest.py:61/68/77](../../campus_backend/tests/conftest.py#L61-L77)、`fake_redis` autouse 内存桩 :393-400，真实 Redis/MySQL/Mongo/Chroma 零接触）；guard 子进程启动用例沿用 R2 已审的 env 白名单隔离（零漂移证明见 §C7）。
- 复跑全程未启动常驻服务、未连接任何真实存储、未写 Redis db8–11 与 `b5be2-` 前缀库；审查临时目录 `/tmp/b5be2-t1-rev.zk42`、`/tmp/b5be2-review-ev.t1x9k` 均为本审新建；`.env` 未读未录、凭据零出现在本报告与证据。

## 新问题（分级）

### 阻断：无

### 建议：无

备注（不计级、不影响判定，均为偏严方向且与冻结文本不冲突）：
1. 单元格 10000 预算自首记录（表头 3 格）起累计，且全空行单元格亦消耗预算——契约仅对「1000 数据行（不含表头）」显式排除表头，对单元格未明示；实现取更严格口径并有注释与用例（[test_school_import.py:792-801](../../campus_backend/tests/test_school_import.py#L792-L801)）。
2. XLSX 数值单元格经 `str()` 纯文本化后进入与 CSV 相同的布尔枚举严格匹配（如浮点形态 `1.0` 会按「其他任何值」行 failure）——与「不静默导入」裁定同向；契约未定义数值单元格布尔，属实现自由度内的从严收敛。

## 复核声明

- 本审查实例未参与 b5be2 任何实现；唯一仓库写入为本报告文件；提交后核 `git diff 3f5443b3..HEAD` 仅含本文件、工作树干净。
- 审查证据（16 文件 + manifest.json，逐文件双 SHA256 + 字节数 + 脱敏声明）：`/tmp/b5be2-review-ev.t1x9k/`（待父代理迁往 evidence 根目录；目录内 manifest 标注 archive PENDING COPY）。
- 独立复跑与变异负控脚本化过程可由 manifest 各文件 SHA 追溯；原始 /tmp 全部保留未删。

---

## R2 · 同源聚焦复审（R10 §L-1213 修复，2026-11-10）

**角色：T1 原审阅员同源聚焦复审。结论：通过，新增阻断 0，新增建议 0。仅核本次修复增量与接缝，不重开 T1/R10 已审面；真实 MySQL 复验归 R10 执行者另行进行，本复审通过≠合并授权。**

### 1. 被审增量与范围 — ✅

- 被审 HEAD：`cfd55fc2`（单提交），基线 = 本报告 T1 提交 `5e84c58f`（merge-base 实证），工作树干净。
- **恰两文件**：[school_import_service.py](../../campus_backend/src/services/school_import_service.py) 28 行段（+24/−4）、[test_school_import.py](../../campus_backend/tests/test_school_import.py) +103/−0 纯尾部追加（实际删除行数=0，单一 hunk 追加于文件尾）。契约三文件自 `164a60e4` 零 diff 且 SHA256 与 T1 记录逐字节一致（94fb6d71…/b2b49dc2…/4c61a6f5…）；`errors.py`/`app.py`/`conftest.py`/`admin.py`/`config.py`/`xlsx_guard.py` 零改动（逐文件 diff 行数=0 留证）。
- 缺陷对照（[R10 报告 §L-1213](../../int5/docs/review/b5-联调-统计导入-R10.md)，只读）：真实 MySQL 1213 牺牲方 → InnoDB 整事务隐式回滚使 SAVEPOINT 消亡 → `begin_nested` 退出重发 `ROLLBACK TO SAVEPOINT` 抛 1305 替换原 errno → 旧判别不命中 → 500/9005（期望 409/9003）。修复方向与 R10 候选之一（保留原 errno 元数据再判别）一致。

### 2. 修复正确性逐项 — ✅

| 核验点 | 判定 | 证据（文件:行） |
| --- | --- | --- |
| 链遍历防环 | ✅ | [school_import_service.py:268-270](../../campus_backend/src/services/school_import_service.py#L268-L270) `seen: set[int]` 按 `id(exc)` 去重，自引用/成环链有界终止 |
| 只认精确 int errno | ✅ | :271-273 `type(args[0]) is int`（排除 bool/str/float）且 `args[0] in {1213, 1205}`；`orig` 缺失经 `getattr` 默认空元组安全跳过 |
| 不误吞其他类型 | ✅ | :271 `isinstance(exc, OperationalError)`——链上 IntegrityError/普通异常跳过不返回；函数仅返回 OperationalError 或 None，外层分派结构未变 |
| `raise busy from exc` 保原对象与链语义 | ✅ | :312 上抛的是链上命中的**原异常对象**（非副本），app handler 读 `busy.orig.args[0]`→1213/1205→409/9003 不变；合并态 `__cause__`=1305 保留诊断链 |
| 直接命中行为等价 | ✅ | 命中首个即 `exc` 本身（busy is exc）；本审独立实测 `raise E from E` 对象身份不变、Python 3.12 `format_exception`/`TracebackException` 对自引用 cause 无 RecursionError；旧用例 `caught.value is injected`（[test_school_import.py:956](../../campus_backend/tests/test_school_import.py#L956)，原行号区段零改动）仍绿 |
| 1305-only 不越界 | ✅ | 链无 busy errno → None → :314-315 维持 9005 兜底；新用例 :1674-1713 以 2013+1305 双故障钉死 |
| rollback 一次语义 | ✅ | `db.session.rollback()` 仍在分派前单次执行（:306）；「尤其提交中 2013：回滚仅作清理，不能证明数据库没有提交」注释原样保留（:313） |

**机制独立核验（本审自建最小复现，[mechanism-chain-check.py](/tmp/b5be2-review-r2.a7q3/mechanism-chain-check.py)）**：① `with` 体抛异常后 `__exit__` 期间抛新异常，新异常 `__context__` **is** 体异常（CPython 隐式链成立——begin_nested 退出清理恒发生在体异常在飞期，故沿 `__context__` 遍历对该机制充分）；② 将修复算法逐字复刻运行于自建 sqlalchemy 链（busy 1213 + 1305），归并结果 **is busy**（原对象）。补充观察（不计级）：遍历仅沿 `__context__` 不沿 `__cause__`——对 R10 记录的隐式替换机制充分（R10 events 链 + 本审复现 + 新用例三方一致）；真实 MySQL 复验由 R10 执行者确认最终形态。

### 3. 行为保持 — ✅

- 1205 现有行为、行级唯一→failure（IntegrityError 内层分派 :286-290 零改动）、其他完整性→整批 9005（:316-317 零改动）、成功 commit+日志（:296-302 零改动）——范围 diff 直接证明（恰两文件、其余九个关键面文件零 diff）。
- 旧直接命中用例（1213/1205/1062/2013 参数化）原样在位并通过；R10 缺陷报告所述「三表零残留、无半批入库」在新用例以 `expire_all` 后三表零行断言保持（:1662-1663）。

### 4. 新测试质量 — ✅

- 3 用例（[test_school_import.py:1619-1713](../../campus_backend/tests/test_school_import.py#L1619-L1713)）：`before_cursor_execute` 钩子在 schools INSERT 抛 busy（1213/1205 真实消息串）、在 `ROLLBACK TO SAVEPOINT` 抛 1305——**双故障序列真实经过 SAVEPOINT 路径**，且以 `statements` 含 `SAVEPOINT` 与 `ROLLBACK TO SAVEPOINT` 语句在场断言钉死（:1658-1660，非恒真：无保存点机制即双双失败）。
- 断言判别力：`caught.value is busy`（原 errno 原对象上抛，:1656）；`rollbacks == [True]`（服务级整事务回滚恰一次，:1657，零次/两次皆红）；9005 用例断言 code/http_status/data 三元组 + 回滚一次 + 三表零残留（:1705-1713）。
- **SQLite/SQLAlchemy 2.x 连接状态机约束成立**：钩子注入的 1305 不破坏外层 rollback 收尾——同批 126 用例全部通过、会话可复用（用例内 expire 后查询正常）、全树 1247 无连带失败；事件监听 `finally` 移除 + `monkeypatch.context` 自动还原（:1653-1655），无残留钩子。

### 5. 独立复跑与变异负控（本审实例自跑） — ✅

| 项 | 结果 |
| --- | --- |
| `pytest tests/test_school_import.py` | **126 passed（33.83s，exit 0）**=开发上报一致 |
| 全树 `pytest -q`（唯一 basetemp） | **1247 passed / 0 failed / 0 skipped（331.41s，exit 0）**=开发上报一致（T1 1244 + 新 3） |
| ruff | All checks passed!（exit 0） |
| 变异负控 | `busy = _busy_operational_error(exc)` → `busy = None`（单行移除链归并，cp 备份 SHA `3b883411…d89bd`）→ **busy 两用例恰红：`ApiError: 服务开小差了`（:314）= R10 §L-1213 缺陷形态逐字复现**；非 busy 9005 用例仍绿（2 failed / 1 passed，归因精确）→ cp 恢复 SHA256 逐字一致、`git diff` 空零留痕（未用 git reset/clean/stash）→ 恢复后同三用例 **3 passed** |

### 6. 边界声明

- 真实 MySQL 的 1213→1305 双故障终态复验由 R10 执行者另行进行，不在本复审；本审以 R10 事件链记录 + SQLite 事件注入 + 自建最小复现三方互证。
- 本复审通过≠合并授权：由主 agent 向用户申请合并确认；G2/G3 不在范围。
- 证据：`/tmp/b5be2-review-r2.a7q3/`（13 文件 + manifest.json，逐文件双 SHA256；archive PENDING COPY 待父代理迁移）。
