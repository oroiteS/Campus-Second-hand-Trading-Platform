# b5 管理域 · 第 6 步接缝交叉审查（B 级 B1 · seam）

_审查实例声明：**B1 全新派发实例，未参与本批次任何开发、修复、联调**（未参与 E1 原型、b5be/b5be2/b5fe 开发、T1–T3/E1 审查、R1–R12 联调、P2 实测、任何修复提交）· 只审不修 · 审查对象：`integration/b5-admin` @ `75f0de347ac2`（树干净）相对 merge-base 基线 `72a7056bf652` 的**双端全部新增/改动 + 与既有模块的接缝** · 实测 181 提交 / 187 变更文件（后端 75 / 前端 79 / docs 33；docs 33 = 7 ASCII 名 + 26 中文名，中文名路径受 `core.quotepath` 影响曾被误计为 other，属工具假象非统计分叉）· 契约冻结 `164a60e4`（OpenAPI `0.6.0` / WS `0.3.0`，该提交仅改 `docs/api/` 三件）· 审查日 2026-11-13 · 参照先例 `docs/review/b4-seam-B1.md` 的结构与严谨度 · 工作树 `.worktree/int5`（三路并行，本树只由主 agent 写）_

> **只读纪律**：本审查全程零源码/测试/契约/配置改动，零 `git commit/add`、`reset/clean/stash`、零切分支、零依赖安装/升级、零 `uv`、零容器启停、零清库、零 `flush Redis`、零写库 DDL、零写 int5 工作树任何文件（报告只写 `/tmp/b5-B1-seam.md`）。动态取证仅：只读 git/grep/ls、只读运行时探活（MySQL/Redis/Mongo/Chroma/HTTP）、**完全隔离的桩级测试复跑**（`PYTHONDONTWRITEBYTECODE=1 -p no:cacheprovider --basetemp=/tmp/... TMPDIR=/tmp`，产物全落 /tmp）。复跑前后 `git status --porcelain=v1` 均为空，int5 树零漂移。凭据/JWT/敏感正文一律未进入回复或报告。
>
> **四类证据分账声明**（依 `docs/plan/backend/05-管理模块.md:539`「各阶段单独留证，未通过不得宣称安全」）：**E1 原型（脚本/日志）**＝`docs/review/b5-门控原型.md` + `campus_backend/scripts/b5_ws_gate_proto.py`；**SQLite + test_client 桩级用例**＝本审查独立复跑 `tests/test_snapshot_migration.py` 20/20、T3 任务级等价用例；**int5 真实 MySQL RR + 真实 Socket.IO threading + `threading.Barrier(2)` 并发**＝R1/R3/R4/R5/R11/R12 报告（本审查只读复核其存在、限定与勾选状态，**未新起 runner、未复跑真实并发**）；**真实浏览器目视**＝主仓看板补记六十一所载用户目视判定（本审查**未执行**）。**四类互不替代**：桩级用例不得与 int5 真实 threading + barrier 证据互替；Socket.IO `test_client` 桩级用例不得与真实 barrier 证据互替；任何单端/任务级「通过」不得代勾生产门控。

图例：✅ 通过 · ⚠️ 有观察/建议（不构成阻断）· ❌ 阻断 · ➖ 因授权限制未执行（如实标注，不假称通过）

---

## 一、清单 A 逐条回执（9 项）

### A1 跨模块接缝（鉴权装饰器 / `school_id` 作用域 / `scoped_query` / 缓存键 / Chroma `where` / Mongo 查询）—— ✅（含观察 O1/O2）

本批次改动 **14 个 services**（`admin_log/auth/category/certification/conversation/image/order/product/review/school_import/school/stats/upload/user_service`），其中大量为 b1–b4 旧模块，逐项核：

- **鉴权装饰器**：`admin_required` 在 `routes/admin.py:94–301` 逐 handler 全覆盖（router.py:46 记「admin_bp：15 operation / 13 route rule，全部 admin_required」）；`common/auth.py:104` 定义、`:146–168` 注入 `g.school_id`（学生）/`g.scope_all=True`（管理员）；`app.py:57` 每请求注入同校作用域上下文。四装饰器共享 `_load_current_user()` 权威层（`auth.py:39–56`：status 先于 tv、两条路径汇合后判定，R9/裁定 4 顺序钉死）。
- **`scoped_query` 落地一致**：`common/scope.py:13–25` 单一实现；`product_service.py:625/669`、`conversation_service.py:550` 经 `scoped_query` 取起点（`conversation_service.py:539` 叠加同校冗余条件，WS 无请求上下文由 `:593–594` 显式传 school_id，口径备案）；`order_service.py:744` **显式绕过 scoped_query**（订单读授权按参与者不按当前学校，注释登记）；管理端不走 scoped_query 在 `category_service.py:59`、`product_service.py:842`、`user_service.py:182–183`、`school_service.py:3/54`、`routes/admin.py:6–7` **逐文件显式注释**（管理员跨校为需求本职），无一处静默裸查。
- **缓存键**：商品/推荐/搜索域键显式前置 school_id —— `product_service.py:372` `scoped_key("product:detail", product.school_id, product.id)`、`recommendation_service.py:47` `scoped_key("product:home", g.school_id, user.id)`；`scoped_key` 本体 `auth.py:29–36` 仅拼键，school_id 由调用方前置（`:33–34` 登记「批次 2 起商品域的键在 parts 前置 g.school_id」）。
- **Chroma `where` 全量带 school_id**：`search_service.py:90` `_where_clause() = {"$and":[{"school_id": int(g.school_id)}, status_condition]}` → `:100` `query(where=_where_clause())`；`recommendation_service.py:99–101` `where = {"$and":[{"school_id": int(g.school_id)}, {"status":"on_sale"}]}` → `query(where=where)`。**两处查询全带，零裸 query**。
- **Mongo 查询**：`recommendation_service.py:91`、`vector_service.py:108/126/170/178/190`、`behavior_service.py:113/169/197/247/269` 的 `find_one/update_one/insert_one` 均按**全局唯一主键**（`user_id`/`product_id`）过滤，写入文档含 `school_id` 字段（b4 先例 C4 已验 metadata/权威副本六字段含 school_id）。这些 Mongo/Chroma 消费模块**本批次零改动**（不在 14 个改动 services 内），属 b2 既有隔离口径。

> **⚠️ 观察 O1**：若按「Mongo 查询是否**都**带 school_id」的**谓词字面**口径，答案是否 —— 过滤条件按全局唯一 id，不带 school_id；隔离靠「全局唯一 id + doc 内 school_id 字段 + Chroma where 单列过滤」三件套。因按全局唯一主键查询不会跨校串扰、且本批次零触碰，不构成缺陷；如实标注供主 agent 知悉。
> **⚠️ 观察 O2**：`rate:login`/`auth:blacklist`/`chat:conv`/`lock:product`/`product:category:all` 等键无 school 段 —— 限流/黑名单/全局 id/全局表语义，b4 先例 S-3（聊天键以会话 id 全局唯一替代）同族备案，非本批引入。

### A2 契约四方一致（openapi ↔ routes ↔ `src/api/` ↔ `src/api/mock/` / CHANGELOG / openapi-typescript）—— ✅（抽查级；重生成 ➖）

- **契约三件**：`docs/api/openapi.yaml:14` `version: 0.6.0`、`websocket-事件.md:3` v0.3.0、`CHANGELOG.md:21–36` 0.6.0 条目完整（操作人/变更摘要/双端影响三段；登记 18 op/16 path、18 schema、6001、1003/2006 同序、WS v0.2.0→v0.3.0 五步握手/四态/逐 SID 门控/晚到帧口径）。运行时 `GET /api/openapi.json` 实测 **0.6.0 / 53 paths**，与冻结一致。
- **四方抽查（admin 域）**：openapi `/admin/*` 16 path（`:4227–6263`）↔ `routes/admin.py` 18 个 handler（`:95–302`）↔ `src/api/admin.ts` 18 个导出函数（`:11–66`）↔ `src/api/mock/admin.ts` 同构；`listSchools(): Promise<SchoolManageItem[]>` 返回**数组非 Page**，与契约 `:5406`「无业务 query、全量含停用及校区、不分页」逐字一致（主仓看板补记五十三亦实证该轮契约/`src/api`/mock/后端/`package.json` 零改动）。逐字段全量比对属任务级 B1/T1 面（在案凭据「gen:api 幂等零 diff」），本审查为**抽查级复核，不代勾全量**。
- **gen:api 脚本**：`package.json` `"gen:api": "openapi-typescript ../docs/api/openapi.yaml -o src/api/types.ts"` 在位。
- **➖ 未执行重生成**：`openapi-typescript` 重生成会**写 `src/api/types.ts`**（int5 工作树文件），违反「不写 int5 任何文件」硬约束，故本审查未重跑，`types.ts` 与契约是否零 diff 依任务级 T1 凭据 + 静态抽查，**不假称通过、不代勾**。

### A3 分层与依赖方向（全仓扫描）—— ✅

| 检查项 | 实证 | 判定 |
| --- | --- | --- |
| `routes` import `app` | 全 src grep `from src import app` / `from src.app` / `import app` 零命中 | ✅ |
| `services` 返回 `Response` | `services/` grep 仅 `services/__init__.py:3`、`system_service.py:4` 的 docstring 声明「不返回 Flask Response」，零 `jsonify/make_response/Response` | ✅ |
| `db` 只在 `model.py` | `db = SQLAlchemy()` 仅 `model.py:15`；`system_service.py:20`/`app.py:20` 为合法 `from src.model import db` 引用 | ✅ |
| `model.py` 反向依赖 | `model.py` import 仅 `os`/`datetime`/`flask_sqlalchemy`（`:9–12`），零 services/routes/common 反向引用 | ✅ |
| 散落 `os.getenv` | 仅 `config.py`（配置集中，`:28/42/60/84/107/131/271`）+ `model.py:39` `table_prefix()`（`:29` 与 `config.py:3` 双重登记的唯一例外：模块加载期无 `app.config`） | ✅ |
| `common/` 被反向引用 | `common/` 内 grep `from src.services/routes` / `import app` 零命中；依赖方向 routes→services→common/model 单向 | ✅ |

### A4 隔离参数真实生效（看运行时实值，非仅 `.env`）—— ✅

以 `.venv/bin/python` 经 `src.config.Config` 建连（凭据不出对话）只读实查，及 `lsof`/`curl` 探活：

| 维度 | 运行时真实生效值 | 判定 |
| --- | --- | --- |
| MySQL 表前缀 | 实库 `campus_trading` 共 91 表；`int5-` **18 表**在册（含 `int5-alembic_version`），与 `b5be-`/`b5be2-`/`b5p2-`/`bvd4fd21-` 各 18 表并存、互不串扰 | ✅ |
| Redis 库号 | `REDIS_DB_BASE=12`；非零库 **{12:44, 13:2, 15:13}**，db14=0、**db0–11 全 0**（聊天/评价/商品/系统偏移 0/1/2/3 语义分配正确，无键误落主仓） | ✅ |
| Mongo 库 | `MONGO_DB=campus_market_int5` 实库存在，三集合 `user_profiles/product_vectors/user_behaviors` 在册 | ✅ |
| Chroma 集合 | 后缀 `int5`，唯一集合 **`product_vectorsint5`** 在册 | ✅ |
| 端口 | `lsof` 实见 5030（python 后端）/ **5180**（node 前端，`vite.config.ts:87/102` 显式绑定 127.0.0.1:5180）LISTEN | ✅ |
| 服务健康 | 5030 `/api/health` mysql/redis/mongo/chroma 全 `up`；`embedding=down` 故 `status=degraded`（**观察 O4**：如实记录，非本批次缺陷） | ✅ |

四容器 `campus-mysql/redis/mongo/chromadb` 均 `Up (healthy)`（只读 `docker ps`）。

### A5 桩与真实依赖一致性（b2 B-1 教训 / Socket.IO test_client 不得互替）—— ✅（含观察 O3）

- **桩签名**：`tests/conftest.py:116` `FakeRedis` 提供 `set/setex/delete/exists/expire/hset/hgetall/hincrby/hdel/keys/lpush/ltrim/lrange`（`:160–308`），含 b4 先例 Additive 五件与 redis-py 双签名 `hset(name,key,value,mapping)`；`keys()` 仅扫 string 空间为 b4 先例 S-4 在案备案。
- **桩级用例独立复跑**（本审查执行）：`tests/test_snapshot_migration.py` 20 用例覆盖三态拒绝/迁移守卫/空库重放桩级面，**20/20 passed**（0.31s，隔离锁目录）。首轮同命令 **19 passed / 1 failed**，失败为 `TestMigrationWindow::test_window_zero_starts_background_as_configured` 撞上**真实运行服务 5030 持有的 `uploads/.single-instance.lock`**（`file_coordination.py:355` `RuntimeError`），改用 `UPLOAD_DIR=/tmp/b5-B1-seam-uploads` 后 20/20 全绿 —— 纯环境冲突，非产品缺陷（**观察 O3**）。
- **四类分账**：该 20/20 为 **SQLite 桩级**证据，直接印证疑点 2 的代码面，但**不得**替代 int5 真实 MySQL 三段重放（见 A7）与真实 barrier 并发（见 A5/清单 B③）；`test_client` 桩级用例与 R4/R5/R11/R12 的 `threading.Barrier(2)` 真实 threading 证据互不替代，本审查不据桩级用例宣称并发安全。

### A6 配置与密钥 —— ✅

- `git check-ignore`：`.env`、`campus_backend/.env`、`campus_frontend/.env` 三处均被忽略；`git ls-files` 全库仅跟踪 3 个 `.env.example`；本批次 diff 中 env 相关**仅 `campus_backend/.env.example`**（+13 行）。
- 硬编码凭据：全 src Grep `(password|secret|api_key|SECRET_KEY)=<字面量>` **零命中**；连接串/JWT 未回显。
- **`.env.example` 同步**：新增 `OPENPYXL_DEFUSEDXML=True`（`:21`，注释「首次导入解析器前注入精确字面 True」）与 `MIGRATION_WINDOW=0`（注释「仅迁移窗口临时置 1」）。
- **MIGRATION_WINDOW**：`config.py:97–118` `_env_migration_window()` —— 默认 `0`、仅接受字面 `"0"/"1"`（先剥离行内注释）、其余（`yes`/`ture`/`on`/`2`）**`raise RuntimeError` fail-fast**；docstring 显式「**禁止改用 `_env_bool`**」（`_env_bool` 对未知值静默回退会把安全开关退化为流程约定）；`config.py:237` 装载。与规范 `:147`、看板口径一致。
- **OPENPYXL_DEFUSEDXML 为进程环境变量字面量**：`config.py:159` `_env_str` 读取；`common/xlsx_guard.py:88` 校验 `config.get(...) == "True"`（**字符串字面量**），`:54` 校验 `openpyxl.DEFUSEDXML is True` 且 `functions.iterparse is defusedxml.ElementTree.iterparse`、`:60–63` LXML/fromstring 安全路径，失败 `_reject` 拒启（fail-closed）；`scripts/b5_audit_conversations.py:10/14` 用法块固化 `OPENPYXL_DEFUSEDXML=True PYTHONPATH=. ...` 启动前提（独审 S4 已闭环）。R11/R12 preflight 均如实披露「环境未设、本轮不跑审计脚本」。

### A7 迁移可重放（空库三段重放 / b5 降级预检例外）—— ⚠️ 静态面通过 / ➖ 动态真实重放未执行

- **静态面（可执行）**：`scripts/b5_migration_precheck.py:26–80` 三态计数（`conversations.invalidated_at IS NOT NULL` / `history_audit_state='pending'` / `orders.snapshot_state='available'`，任一非零 `exit 1` 并提示台账处置）；迁移 `migrations/versions/d5f1a2b3c4e5_...py:83–98` `_assert_downgrade_allowed` 同口径、`:184` 在 `downgrade()` 内调用（**脚本 + 迁移本体双保险**）；`tests/test_snapshot_migration.py` 20 用例（本审查复跑 20/20）。
- **全零结构回退 ≠ 安全生产回滚**：脚本 `:16–18`、规范 `05-管理模块.md:116`/`:544` 均明写「三者全零仅允许隔离空库结构回放；旧库全订单 unavailable/null，结构降级只用于隔离空库，不是安全生产回滚；需前向修复/一致备份恢复」，口径无分叉。
- **➖ 真实三段重放（空库 `upgrade→downgrade→upgrade`）、真实 MySQL 三态拒绝生产级实测：本审查未执行**。原因：需写库 DDL / 建库 / 迁移，硬约束禁止「任何写库 DDL、清库、flush」；**如实标注「未执行，需主 agent 授权」，禁止假称通过**。在案凭据（仅引用，不代勾）：`b5-be-T1.md:16/218`「隔离真实 MySQL 独立复现 18→16→18 表、FK 无悬挂、head 回到 `d5f1a2b3c4e5`」、`b5-be-T2.md:203` 预检 exit 0、看板补记三「迁移三段重放实测 + 降级三态拒绝」。

### A8 前端集成面（真实后端四态 / 错误码兜底）—— ⚠️（浏览器目视 ➖）

- **错误码兜底**：`src/api/http.ts:25–32` `isEnvelope` 校验 `{code,message,data}`、`:119–138` `code!=0` 抛 `ApiError` 保留 code/message/data；专门分支 1001/1002/1003（`:33/156`）、2006（`:157/173`）、1004（`:158`）；新增接口码 6001/9003/1205/1213 等经 `ApiError` **通用兜底**传递给页面，无静默吞码。后端 `errors.py:11–50` 单表（9003/2006/1003/6001 等）与 `responses.py` envelope 同源。
- **四态行为与 mock 期一致**：任务级 B1/T1 报告在案（mock 同构终验、路由守卫四态）；本审查静态抽查 `src/api/` ↔ `src/api/mock/` 一一对应、分页/error envelope 同构。
- **➖ 真实浏览器目视未执行**：本审查无浏览器环境且禁写 int5；主仓看板**补记六十一**载「用户本机浏览器判定『全部过了』、12+3 项记账通过」，并**如实标注「该判定来自用户目视口径，无逐条截图、无独立自动化凭据，不得扩大表述为自动化测试覆盖或生产门控通过」**。本审查沿用该限定，不把用户目视判作独立自动化证据、不代勾。

### A9 横切一致性（分页 / 统一响应体 / 错误码表）—— ✅

- **分页**：后端 `common/pagination.py:10–12` `DEFAULT_PAGE=1 / DEFAULT_PAGE_SIZE=20 / MAX_PAGE_SIZE=100`；前端 `src/api/mock/paginate.ts:6/12–13` `page_size 收敛 [1,100]`、`page≥1` 收敛 —— 默认/上限前后端零分叉。
- **统一响应体**：`common/responses.py:13–32` `{code,message,data}`（success code=0 / failure `error.code+error.http_status`）；前端 `http.ts:25–32/119–138` 同 envelope 解析 —— 双向一致。
- **错误码表**：`common/errors.py` 单一 `ErrorCode` Enum（`:25` 9003、`:37` 2006、`:50` 6001、聊天域「无专属码全复用」注释 `:47–49`）；前端无第二张码表（仅消费 envelope code）—— 无分叉。

---

## 二、清单 B：R9/be-4 生产门控四处打勾逐项状态

> 依据 `05-管理模块.md:67`（四处打勾定义）、`:538`（验收项）、`:539`（各阶段单独留证）、`docs/plan/05-管理域.md` 实施顺序、main `docs/plan/b5-r5-义务汇总.md`（`43eb7c7f`，§2.2，见 W3）。**本报告只补第 4 项，不替前三项背书。**

### 2.1 四处逐项状态

| # | 义务项 | 状态 | 实证（本审查独立核对） |
| --- | --- | --- | --- |
| ① | **E1 报告** | **已落盘** | `docs/review/b5-门控原型.md`（213 行，三轮全链）：第 1 轮负例（`:3–37`）、第 2 轮 18 项判定表全 PASS（`:62–83`）+ ⓐ–ⓔ 五项全绿（`:104–110`）+ 未证明项 7 条（`:126–134`）、第 3 轮 S9/S10 → **20/20 PASS**（`:153/182–187`）。判定表 20 项 N1/N2/S1/S1b/S2/S3/S4/S4b/S5a/S5b/S5c/S6a/S6b/S6c/B1/B2/S7/S8/S9/S10 齐；6 场景原始日志摘要、允许·禁止调用清单（`:85–102` + `:197–200`）、ⓐ–ⓔ 全绿、钉死脚本路径均在。独立审查 `b5-be-E1.md` 有保留通过 + 第 3 轮复核通过。 |
| ② | **生产复用声明**（第 10 步 `feat(chat-ws)` 复用 E1 同一模块、不另写一套） | **已落盘（任务级）** | 提交 `465af3cd` 信息含「E1 Gate 同模型逐字复用（A1）」；`src/common/socketio.py:14–59` docstring 复用声明 + **11 条变更点逐条列出**；`git diff 4bfb178b..HEAD -- scripts/b5_ws_gate_proto.py` **为空（零漂移）**（`4bfb178b` 为 HEAD 祖先）；全项目唯一 `Gate`（`:213`）、唯一 `EmitGuard`（`:171`），未另写一套。T3（`dec8574c`）判定 11 条为「声明内等价变更，不触发重跑 E1」。 |
| ③ | **int5 真实并发记录**（真实 MySQL RR + 真实 Socket.IO threading + `threading.Barrier(2)` 复核场景⑥ + R4/R5/R3 等） | **主体证据已落盘，整项勾选未落** | 报告 `b5-联调-R1/-WS断连-R3/-屏障-R4/-权威读-R5/-P2恢复-R11/-R5③补验-R12` 全部在 `docs/review/`；R4 真实屏障两样本、R5 三样本（RR 旧快照×RC 权威读）、R3 断连顺序窗口、R12 commit 后迟到帧 45/45。主仓看板**补记五十四**「甲③/乙2 证据至此已齐，**落勾决定权在主 agent/用户（第 6 步后统一对账落勾）**」；**补记六十一**「四处打勾缺第 4 项」；`05-管理模块.md:538` 仍 `- [ ]`。按 r5 义务汇总原判「部分」→ R12 后证据补齐但**整项勾选未落**，如实保留。 |
| ④ | **第 6 步接缝交叉审查结论** | **即本报告（本项由本报告补）** | 本 B1 报告。缺 ①②③ 任一或本项未完成均不得判门控通过；本报告**只补第 4 项**。 |

**四处逐项状态汇总**：①已落盘 / ②已落盘（任务级，T3 通过仅覆盖第 10 步任务级交付面，不传递为生产门控通过）/ ③证据齐但整项未落勾 / ④本报告补齐。按 `05-管理模块.md:67`/`:538`、`b5-ws-对账方案.md:186`「缺一不得判生产门控通过」与 `:539`「各阶段单独留证，未通过不得宣称安全」——**生产门控整批不得判通过**（与 r5 义务汇总、R12、主仓看板补记六十一口径一致）。

### 2.2 B 组：生产 ↔ 原型逐要素对照

| 要素 | 原型（E1 @ `4bfb178b`） | 生产落点（`src/common/socketio.py`） | 等价性 |
| --- | --- | --- | --- |
| `Gate`（锁/epoch/世代/注册表） | `scripts/b5_ws_gate_proto.py` 内 `Gate` | `:213–299` `Gate`；`:227` 非重入 `Lock`、`:228` 全局 `epoch`、`:229 sessions`/`:230 dead_marks`/`:231 closed_users`/`:232 holder`/`:233 cs` | 逐字复用 + 变更点 3/4 并档（T3 A.2 逐行对照） |
| 阈值 | G5 `T_CS=500/T_LOCKWAIT=200/T_DB=1000/T_WAIT=3000ms` | `:118–121` 四常量**钉死不变**（注释「调整即偏离清单，重跑 E1」） | 逐字一致 |
| 传输提交点 | `engineio/socket.py:77` `queue.put(pkt)`（N-5 勘误后行号） | docstring `:96–98` 钉死 `:77`；`socketio.py` 无库文件改动 | 逐字一致（E1 第 3 轮 :202–204 勘误 :78→:77） |
| E1 脚本零漂移 | `4bfb178b` | `git diff 4bfb178b..HEAD` 空 | 零漂移（本审查独立复核） |
| 原型脚本钉死路径 | 规范 `05-管理模块.md:66/:491` `scripts/b5_ws_gate_proto.py`（相对 `campus_backend/`） | `campus_backend/scripts/b5_ws_gate_proto.py`（git ls-files 实值） | 见「四、疑点 1」：写法基准差异，产物一致 |
| `_recheck` 八步序 | generation→quarantine(前移,S9)→alive→dead_marks→closed_users→epoch→is_connected | `:423–446` 同序（`:430–431` 明注 quarantine 前移防世代洗白） | 逐字一致 |
| 三段投递 | `phase1_snapshot`/锁外权威读/`phase23_commit` | `:484–521`（phase①批）、`:529–629`（phase②③批，`:546` 锁外 auth_fn、`:592–599` 守卫 emit、`:600–612` post-emit fail-closed）、`:639–651` `deliver_batch` | 同模型 + 变更点 5/6（auth_fn 注入、事件级批投递） |
| 候选枚举/统计/reset | — | `:653–674 snapshot_candidates`、`:448–481` D4 统计、`:697–721 reset_for_tests`（仅 pytest，生产世代不回退） | 变更点 8/9/10 显式声明 |

### 2.3 C 组：允许·禁止调用清单**逐条对照表**（用户点名复查项）

> 合并版 = E1 第 2 轮 `b5-门控原型.md:85–102` + 第 3 轮更新 `:197–200` = 生产迁入版 `src/common/socketio.py:61–94`。逐条给「原型条目 ↔ 生产位置 ↔ 是否逐字一致 ↔ 判定」。**偏离按阻断处理**的口径下，先区分「未声明偏离」与「E1 第 3 轮要求 / docstring 显式声明的等价增补」。

**锁内允许 5 条**

| # | 原型条目 | 生产位置 | 逐字一致 | 判定 |
| --- | --- | --- | --- | --- |
| 1 | 门控自身内存结构读写 `sessions/epoch/dead_marks/closed_users/holder/cs`（`:89`） | `:66–68` | **否（增补）** | 主体逐字；生产附「与统计簿记（专用小锁，先例 = E1 实验仪 `SendLedger._lock` 同在临界区内使用）」。属**变更点 9（D4 统计）显式声明**的生产扩展；⚠️ 见 W1（与禁止项 1「其他锁等待」字面张力）。 |
| 2 | `socketio.Server.emit` 经守卫令牌（内部路径 packet→`get_participants`→`_send_eio_packet`→`eio.send_packet`→`Socket.send`→`check_ping_timeout`→`queue.put`，`:90`） | `:69–71` | **是** | 逐字一致 |
| 3 | 库在 send 内可能触发的 `Socket.close`→受控 disconnect handler（O(1) 无锁标记+入队，禁 emit/取锁/房间）→`send(CLOSE)`→`queue.put(None)`（`:91`） | `:72–74` | **是** | 逐字一致 |
| 4 | `manager.is_connected(sid)`（纯 dict 读）与 eio sockets 字典查找（`:92`） | `:75–77` | **否（增补）** | 主体逐字；生产附「`server.__dict__` 一次性读（测试 mock 传输形态判别，变更点 11）」。**任务书已把该生产扩展明确纳入锁内允许 5 条**；实现为 `:417` `"_send_eio_packet" in self.sio.server.__dict__`，纯 dict 读、无副作用、归入允许项 4 同类（纯内存读）。 |
| 5 | 标准库 logger（`:93`） | `:78` | **是** | 逐字一致 |

**锁内禁止 4 条**

| # | 原型条目 | 生产位置 | 逐字一致 | 判定 |
| --- | --- | --- | --- | --- |
| 1 | 门控锁重入或任何其他锁等待（`time.sleep`、DB/Redis/网络 IO）（`:97`） | `:82` | **是** | 逐字一致（⚠️ 与允许项 1 的统计小锁有字面张力，见 W1） |
| 2 | `socketio.Server.disconnect`、`manager.enter_room/leave_room/disconnect`、`flask_socketio.join_room/leave_room/disconnect/emit` 模块级函数（`:98`） | `:83–86` | **否（增补依据）** | 主体逐字；生产补「S10 实证锁内房间操作可执行但会变更共享房间状态，维持禁止」。**E1 第 3 轮 `:199` 明确要求「生产逐条对齐时以本节替代对应条目的裸引用」** → 属要求的对齐动作，非偏离。 |
| 3 | 用户回调内一切门控 API（`REJECTED_RECURSIVE`）（`:99`） | `:87` | **是** | 逐字一致（`:491–496` 实现） |
| 4 | 直调 `Socket.send`/`eio.send`/`_send_eio_packet` 下层库内部（守卫不覆盖）（`:100`） | `:88–89` | **是** | 逐字一致；本审查 grep 全 src 下层字样仅出现在 docstring/注释与 `:417` 字符串判别，**零直调**（见 2.4） |

**锁外允许/职责**

| 原型条目 | 生产位置 | 逐字一致 | 判定 |
| --- | --- | --- | --- |
| 独立 DB 权威当前读、Redis 在线键查询、`Server.disconnect`/房间清理（reaper）、关门 `close_gate`（持锁 bump，有界）、开门（`:102`）+ 第 3 轮 `:200` 补「清理失败收尾线程可调用 `mark_quarantined`」 | `:91–94` | **否（增补/收紧）** | 生产补「独立 DB 权威 **RC 当前读（services 层，禁 `FOR UPDATE`，D2）**」——**收紧**（D2 拍板）；补「`mark_quarantined`（收尾线程，锁内 O(1) 单向标记）」——**E1 第 3 轮 `:200` 明确要求补充**。二者均为要求/拍板内的对齐动作，非放宽。 |

**清单总判定**：
- **无任何未经声明的偏离**；无放宽禁止项、无新增锁内 IO/回调/房间/断连、无删减条目；5 允许 / 4 禁止 / 锁外职责**逐条对应、无遗漏**。
- 存在 **4 处字面增补**：允许项 1（统计小锁）、允许项 4（`server.__dict__`）、禁止项 2（S10 依据）、锁外职责（D2 禁 FOR UPDATE + `mark_quarantined`）。其中 2 处为 **E1 第 3 轮明文要求的对齐动作**，2 处为 docstring **显式声明的生产扩展**（变更点 9/11），且 `server.__dict__` 已由本任务书纳入允许清单。
- 按「**逐字一致**」严格字面：**否（有显式等价增补）**；按「**偏离即需重跑 E1**」的实质判定（是否改变门控并发语义）：**否** —— T3（`:54–68`/`:241–253`）判定 11 条为声明内等价变更、不触发重跑 E1，本审查独立复核支持该判定（增补均为纯内存读/收紧/依据补注）。**但该裁量权归主 agent/用户，本审查不代勾、不替开发解释实现**；W1 将统计小锁的字面张力单列交主 agent 明示裁定。

### 2.4 ④B1–B3 审计（附 grep 输出）+ 生产接线面

**grep 审计（本审查独立执行，`campus_backend/src/` 全量）**

```
emit 调用点： socketio.py:595 self.sio.emit(...)  ← 唯一 socketio 下行出口（门控 phase③ 内、经 guard.enter_internal）
             其余 .emit( 全为 services 层 events.emit（b2 域事件总线：product/favorite/order_service），非 Socket.IO 下行
join_room：   chat_ws.py:307/383/432（routes 层锁外：attach helper / 登记 join 串行窗口 / conversation:join）
socketio.server.disconnect： socketio.py:781（disconnect_user_sockets 收尾线程，commit 后扫描）
disconnect_user_sockets： user_service.py:331/411（管理事务 commit 后调用）
下层 Socket.send/eio.send/_send_eio_packet/send_packet/queue.put： 仅 docstring/注释文本 + :417 字符串 in __dict__ 判别 → 零直调
install_guard/wrap： socketio.py:188 EmitGuard.wrap / :264 install_guard / :269 self.guard.wrap(server)
                     / :730–748 _wrap_init_app() → :742 gate.install_guard()（init_app 唯一启动入口，按实例幂等 :267–270）
FOR UPDATE：  门控锁外权威读 conversation_service.py:350–369 _ws_rc_session() 显式 READ COMMITTED 且禁 FOR UPDATE；
             FOR UPDATE 仅见于握手(chat_ws.py:141–143)与下单/评价/封禁/认证等其他业务事务（D2 边界外，非门控权威读面）
```

- **④B1**：全量 emit 调用点仅在门控内部（`:595`）+ 受控测试；业务代码零裸 `sio.emit`（`events.emit` 为域事件总线，分账清楚）。✅
- **④B2**：`EmitGuard.wrap` 在应用启动**唯一入口**安装 —— 模块加载期 `_wrap_init_app()`（`:748`）装配 `init_app` 钩子 → 每次 `init_app` 后 `gate.install_guard()`（`:742`），按 server 实例 `_ws_gate_guarded` 幂等（`:267–270`）；`gate = Gate(socketio, EmitGuard())` 单例（`:727`）。✅（T3 微备注①「守卫安装点装配差异未单列变更点」由用户拍板不要求补记，看板补记十五④在案。）
- **④B3**：下层 `Socket.send`/`eio.send`/`_send_eio_packet` **零直调**。✅

**生产接线面**（与义务汇总 §2.2 C 行号逐一吻合）

| 接线 | 生产位置 | 核对 |
| --- | --- | --- |
| 握手五步链（status 先于 tv） | `chat_ws.py:115–155`（`:141–143` 用户行 FOR UPDATE 当前读、`:146` status、`:148` tv、`:150` role、`:153` auth_status） | ✅ |
| 登记 join 串行窗口 | `chat_ws.py:358–389`（`:377 register`、`:381 set_conversations`、`:383 join_room`、`:384 commit` 关窗） | ✅ |
| 断连 handler（受控 O(1) 标记） | `chat_ws.py:411–413` `gate.on_disconnected(...)` | ✅ |
| `conversation:join` 四态门控 | `chat_ws.py:417–435`（`:426 check_membership_gated(write=True)`、`:432 join_room`、`:435 append_conversation`） | ✅ |
| `_emit_conversation_event` 出站接线 | `chat_ws.py:179–204`（`:192 snapshot_candidates`、`:198 deliver_batch`、`:200 auth_fn=ws_conversation_authority`） | ✅ |
| 管理事务关门/开门 + commit 后扫描 | `user_service.py:279–341`（封禁）`/ :359–421`（撤证）：先锁用户行→`close_gate`→事务→commit/rollback→`open_gate`→`disconnect_user_sockets`（`:331/:411`）；提交 `f4bec53e` | ✅ |
| 权威读（D2） | `conversation_service.py:386–424 ws_conversation_authority` / `:427–444 ws_self_authority`，四态派生仅 `verified` 返回 active（pending → `REJECTED_STATE`） | ✅ |

### 2.5 D1–D4 拍板落实复核

| 拍板 | 生产代码 / 文档 | 判定 |
| --- | --- | --- |
| **D1** 保持全局 epoch（误拒 fail-closed 无损失 + 前端补偿闭环） | `socketio.py:228` 全局 `epoch`、`:282 register` 任何注册表变更都 bump 绝不回退、`:441 _recheck` epoch 比对；唯一回退点 `reset_for_tests`（`:697–721`）仅 pytest、`docstring :700` 明写「生产生命周期内世代绝不回退」；前端补偿 `refreshHistory/can_write` 由看板补记七 D1 拍板 + R5 C 样本（无关用户 ban 纯 epoch 保守误拒 `REJECTED_EPOCH` 实测）在案 | ✅ 一致（任务级 T3 C 表已验，接缝复核无分叉） |
| **D2** 权威读 = 独立短连接 READ COMMITTED 当前读、禁 `FOR UPDATE` | `conversation_service.py:350–369 _ws_rc_session`（独立 `Session`、`execution_options={"isolation_level":"READ COMMITTED"}`、`:354` 明注禁用 FOR UPDATE、RR 旧快照歧义由 `closed_users`+epoch 双防线兜底）；R5 `:60–72` 逐连接隔离级别取证 | ✅ 一致 |
| **D3** 取「拒绝」、单次尝试、结构上无补发 | `socketio.py:535–568`（超时/异常/非 active 一律 REJECTED_*）、`:643` `deliver_batch` docstring「单次尝试、无补发（ⓔ）」、`:614–624` 库内失败 fail-closed | ✅ 一致 |
| **D4** 监控触发 = `REJECTED_EPOCH` 率持续 >5% 或 >500 连接/进程 或 管理事务 >10/s 立项改粒度并重跑 E1 | `socketio.py:804–811 gate_stats()` docstring 声明三阈值判据；`:464–468` `REJECTED_EPOCH` 结构化 `logger.warning`；`:448–481` 分桶计数 + `stats_snapshot()` 暴露面 | ⚠️ **设计约定/部分实现，未实现触发逻辑**：仅计数暴露 + 单条告警 + docstring 判据，**无「率」计算、无「持续」窗口、无自动触发/立项联动**。但 D4 拍板原文即「**立项改粒度并重跑 E1**」属**未来决策**，本批「只记录不改粒度」与拍板及 T3 C 表 G5 行一致 → **不构成阻断**，列 W2 建议 G2 前主 agent/用户明示确认该口径已被接受。 |

### 2.6 ④D1–D3 逐条勾选记录（附 grep 审计输出）

- **④D1（锁内零 DB/Redis/网络/sleep/房间/断连/重入）**：grep `\.emit\(` 仅 `socketio.py:595`；`join_room|disconnect` 仅 `chat_ws.py:307/383/432`（锁外 routes）+ `socketio.py:781`（收尾线程）；`_send_eio_packet|Socket.send|eio.send` 零代码直调；`_recheck`（`:423–446`）纯内存 dict/set 读 + `manager.is_connected`；`:546` `auth_fn()` 在 phase② **锁外**。—— **勾选：通过（本审查独立 grep）**。
- **④D2（`EmitGuard.wrap` 唯一入口安装）**：`EmitGuard.wrap` 定义 `:188`、唯一调用 `:269`（`install_guard`）；`install_guard` 唯一调用 `:742`（`_wrap_init_app` 装配的 `init_app` 钩子）；无第二安装点。—— **勾选：通过**。
- **④D3（下层零直调 + 业务零裸 emit）**：见 2.4 grep。—— **勾选：通过**。
- **④D5 变更控制口径知悉**：「同模块复用 / 允许·禁止清单偏离即重跑 E1 / 四处打勾缺一不得判门控通过 / 各阶段单独留证」在 `socketio.py:14–20/61–62/96–98`、`05-管理模块.md:67/538/539`、主仓看板补记六十一一致在案；本审查知悉且不代勾。

---

## 三、清单 C：R5③ / R12 边界复查（五点逐条）

**① 该限定（R12 = revoke 认证撤销路径，与会话 `history_audit_state='pending'` 非同一 DB 列、非逐元素等价；R12 未直接验证会话 pending 数据列；9003 语义仅引用 R11 义务二 #2 分账不重跑）是否被如实保留** —— ✅
- R12 报告：`:13` 限定表「置位走 revoke 认证撤销路径（auth_status 派生 suspended），与会话 `history_audit_state='pending'` **非同一 DB 列**……不冒称逐字等价；9003 语义引用 R11 义务二 #2 分账不重跑」；`:16`「本通过 ≠ R5③ 整项自动落勾、≠ 第 5 步整批收口、≠ 合并授权」；`:63` 对照⑤「9003 语义由 R11 #2 分账覆盖、本轮未逐字复测」；`:118–125` 未覆盖面「与原型 S6a/S6b 非逐元素等价声明继续有效、revoke/suspended 与会话 pending 列亦非同一 DB 列、不代替第 6 步接缝审查、不外推」；`:160–167` 门禁提示 5 条。
- 主仓看板：**补记五十四**（L47）「未覆盖=……（revoke/suspended 与会话 pending 列非同一 DB 列）、第 6 步接缝审查未发生……甲③/乙2 证据至此已齐，落勾决定权在主 agent/用户」；**补记六十一**（L54）「边界保持（不得外推）①R12 的通过仅覆盖『commit 后历史帧迟到』样本，走 revoke/suspended 路径，与会话 pending **非同一 DB 列、非逐元素等价**，不冒称逐字等价、不据此给 R5③ 整项自动落勾」。
- main `docs/plan/b5-r5-义务汇总.md`（`43eb7c7f`，本审查只读全文）：判定表甲③/乙2「部分」、甲④/乙3「未证」，汇总判定「生产门控整批不得判通过」，边界声明「不将任何部分/未证项表述为通过」。
- 代码注释：`conversation_service.py:389–397`（四态派生、pending 只读不可新授权）、`chat_ws.py:14–44`（门控 docstring）、`chat_ws.py:211`（pending 业务推送不可新授权提交）—— 与限定一致。
- ⚠️ 观察（并入 W3/W4）：`docs/plan/b5-r5-义务汇总.md` 在 **int5 HEAD 未落盘**（`git ls-tree -r --name-only HEAD | grep -c` = 0；存在于 main `43eb7c7f` 与主仓工作区），R12 `:26` 与主仓看板引用的是**主仓**该文档；int5 树内 `docs/plan/进度看板.md` 为 v4.07（最后更新 2026-11-04）历史版，未同步 R12/四处打勾最新定性。二者均为主 agent 调度文档（非批次交付物），任务书已抄录 §2.2 全部内容、且 `05-管理模块.md` E1 节与门控原型报告覆盖同等内容，**不影响本审查独立判定**，但建议主 agent 决定是否入库/同步。

**② 有无任何文档把 R12 通过扩大表述为「R5③ 整项落勾 / 第 5 步整批收口 / 合并授权 / 生产门控通过」** —— ✅ **无扩大表述**
- 主仓看板补记六十一标题虽为「第 5 步验收正式收口」，但正文明确「**第 5 步验收收口（仅此一步）**」「本次收口由**用户判定**完成」「该判定来自用户目视口径，无逐条截图、无独立自动化凭据，**不得扩大表述为自动化测试覆盖或生产门控通过**」「**专项通过 ≠ 第 5 步整批通过 ≠ 第 6 步批次审查通过 ≠ G2/生产门控**」「四处打勾……**缺第 4 项，不得提前宣称门控通过**」。
- R12 `:16/:123–125/:162–164`、补记五十四「R5③ 整项**限定结论**落盘（限界文体）」（非「整项通过」）、r5 义务汇总「不自行宣布 R5③ 整项验收通过」—— 均无扩大。

**③ `05-管理模块.md:538` 甲组四处打勾与 `:539` 验收项当前勾选状态（只读核，未改）** —— ✅ **均为 `- [ ]` 未勾选**
- `:538`「E1 → 生产门控的四处衔接……四项缺一不得判整批生产门控通过」= `- [ ]`；`:539`「P2 恢复与脚本接缝……**E1 同模块/调用清单、int5 真实并发及第 6 步接缝各阶段单独留证，未通过不得宣称安全**」= `- [ ]`。
- 全验收清单 `:537–544`（E1 原型 / 四处衔接 / P2 / P1 / v2.3 / 迁移 / url_map / ruff / pytest…）**全部 `- [ ]`**，无任何报告或本审查擅自勾选。本审查只读、未改。

**④ 订单修复 R7/R9、统计导入 R10、P2 离线核验与在线恢复 R11 各有独立报告，不得相互替代或合并成整批通过** —— ✅
- 独立报告文件全部在 `docs/review/`：`b5-联调-订单交错-R7.md`、`b5-联调-订单修后复验-R9.md`（另有 `b5-be-订单修复-T1.md`）、`b5-联调-统计导入-R10.md`、`b5-联调-P2恢复-R11.md`、`b5-联调-R5③补验-R12.md`。
- 主仓看板补记六十一明写「此前联调专项 R1–R12（含订单修复 R7/R9、统计导入 R10、P2 离线核验 R11、R5③ 补验 R12）**各有独立报告与限定结论**」；R11 分账声明 4「R8/R9/R10 不属本轮范围，零触碰」；R12 未把自身通过并入任何整批结论。四类证据与各专项分账成立。

**⑤ R11 分账声明与 R12 分账声明是否一致、有无把离线脚本验排空当作「原 SID 在线跨 pending 核验」** —— ✅ **一致，未互替**
- R11 `:123–129` 分账声明 5 条：① P2-a 离线/lease 矩阵不重跑；② R3 已证面引用、本义务二撤证样本为 revoke 路径与 ban 互不替代；③ R4/R5 引用；④ R8/R9/R10 零触碰；⑤ **approve-unknown→pending 业务分支经在线业务不可构造，归审计脚本/历史数据场景分账；义务二 pending 样本改由停服窗口段 2 直造置位，如实声明**。
- R12 `:13`「与 **R11 分账声明 5 同型**」—— 二者均以「在线不可构造 → 替代路径/直造置位 + 如实声明非逐字等价」处理 pending 列，口径一致。
- **离线 ≠ 在线**：R11 义务一（`:30–43`）为**真实停服排空 + 离线审计脚本**（SIGTERM→帧静置→gate.quiet→脚本三分支落库→NOWAIT 探针）；义务二（`:44–57`，标题「在线恢复路径」，`:46`「同一服务生命周期内，全程不停服」、8 SID 真实握手）**#2「pending 零下行交叉」**（`:51`：会话 89 join/send/read 9003、REST read 409/9003、messages 200 `can_write=false`、业务下行 0）才是**在线跨 pending 核验**，二者是**两个独立义务的独立样本**，未把离线验排空当作在线核验。R12 的 9003 引用 R11 义务二 #2（**在线证据**）而非义务一（离线），分账正确。

---

## 四、疑点判定（主 agent 交判两处，独立结论，不替主 agent 下结论、不替开发解释实现）

### 疑点 1：E1 脚本钉死路径 `scripts/b5_ws_gate_proto.py` vs `git ls-files` = `campus_backend/scripts/b5_ws_gate_proto.py`

**判定：相对 `campus_backend/` 根的路径写法差异；产物表一致，非产物表不一致。分级：观察（无阻断、无需修复）。**

实证：
1. 规范 `05-管理模块.md:449` **明文声明**「① 代码白名单（下表，**路径相对 `campus_backend/`**）：`git diff --name-only -- campus_backend` 每个改动必须属于下表……`scripts/**` 虽非 Python 包，但属本卡代码产物，必须逐个列名」—— 即该 backend 模块文档的**全部**交付物路径（`src/routes/...`、`scripts/...`、`tests/...`、`.env.example`）统一以 `campus_backend/` 为基准。
2. 全文 `campus_backend/scripts` 前缀出现 **0 次**（`grep -c` = 0）：`:23`（`scripts/*`）、`:40`（`scripts/b5_audit_conversations.py`）、`:66`（钉死 `scripts/b5_ws_gate_proto.py`）、`:491`（产物表 `scripts/b5_migration_precheck.py`）、`:492`（产物表 `scripts/b5_ws_gate_proto.py`）写法**完全一致**，不存在产物表内部两种写法。
3. E1 报告 `b5-门控原型.md:12` 用 `campus_backend/scripts/b5_ws_gate_proto.py`（**仓库根**相对，报告位于 `docs/review/`），而命令（`:15/:58/:208`）在「工作目录为 `campus_backend`」下写 `scripts/b5_ws_gate_proto.py` —— 两种写法指向**同一文件**。
4. `git ls-files` 实值 `campus_backend/scripts/b5_ws_gate_proto.py`；本审查另核 `git ls-tree -r HEAD --name-only` 同值；`git diff 4bfb178b..HEAD -- <该脚本>` 为空（零漂移）。
5. 若以 `git ls-files -- 'scripts/b5_ws_gate_proto.py'`（仓库根前缀）执行，返回空 —— 与疑点 2 同根因。

结论：规范「钉死单一路径」的意图（取代 `tests/proto/` 二选一）已兑现，产物表与实现一致；差异仅为文档层级基准（backend 模块卡 vs 仓库根）。建议（非必须）：规范正文可补一句「本卡路径相对 `campus_backend/` 根」于卷首以免下游误读；本审查**不改任何文件**。

### 疑点 2：规范 v0.7.2/v0.7.3 降级预检 `scripts/b5_migration_precheck.py` 在 `git ls-files` 未找到 —— 改名/合并/缺失？规范例外是否可执行？

**判定：未改名、未合并、未缺失；与疑点 1 同根因（路径前缀）。规范例外（三态拒绝降级）在代码层可执行（脚本 + 迁移本体双保险 + 桩级用例）。分级：观察（脚本/接线无缺陷）+ A7 动态真实重放「未执行，需主 agent 授权」如实标注。**

实证：
1. `git ls-files -- 'scripts/b5_migration_precheck.py'`（仓库根前缀）为空；但 `git ls-files | grep b5_migration_precheck` **命中** `campus_backend/scripts/b5_migration_precheck.py`；`git ls-tree -r HEAD --name-only` 命中；工作树实体文件在（3236 字节，2026-11-06）；提交历史 `git log -- campus_backend/scripts/b5_migration_precheck.py` = `274940e0 feat(model): b5 管理域模型与迁移（……MIGRATION_WINDOW 严格解析……）`。`72a7056b..HEAD` diff 中该脚本为 **`A`（新增）**。→ **未缺失**。
2. 三脚本并列同路径基准：`b5_audit_conversations.py` / `b5_migration_precheck.py` / `b5_ws_gate_proto.py` 全在 `campus_backend/scripts/`；规范 `:491/:492/:66` 产物表均为 `scripts/...` 相对 backend 根写法（与疑点 1 同一基准），**无改名/合并证据**。
3. **规范例外可执行性（代码层）**：
   - 脚本 `campus_backend/scripts/b5_migration_precheck.py:26–80` 三态计数 = `conversations.invalidated_at IS NOT NULL`（墓碑）/ `conversations.history_audit_state='pending'` / `orders.snapshot_state='available'`，任一非零 `exit 1` + 台账处置提示（`:68–78`）；`:16–18` 明写「全零仅允许隔离空库结构回放；旧代码不是安全回滚」。
   - 迁移本体 `migrations/versions/d5f1a2b3c4e5_b5_admin_domain_tables.py:83–98` `_assert_downgrade_allowed` 同三态、`:184` 在 `downgrade()` 内调用（docstring `:26` 自称「同一口径的双保险」，属实）。
   - 测试 `tests/test_snapshot_migration.py:141/152/163/206` 逐态调用 `_assert_downgrade_allowed`、`:210–233` 校脚本与守卫同口径（退出码）；本审查独立复跑 **20/20 passed**（桩级 SQLite）。
   - T1/T2 报告在案：`b5-be-T1.md:218` 预检 exit 0、`b5-be-T2.md:203` 预检 exit 0（并如实注「不带 PYTHONPATH 直接调 `python scripts/…` 因 `src` 不在 sys.path 报 ModuleNotFoundError，运行方式依赖 cwd/PYTHONPATH」—— 与脚本 `:3–6` 声明「工作目录 campus_backend，PYTHONPATH=.」一致）。
   - 规范 v0.7.2/v0.7.3 登记：`05-管理模块.md:82/:116/:393/:491/:544` 均载三态例外与「available 例外已登记」「实施与验证待完成，不能本卡擅改规范」。
4. **但**：真实 MySQL 上「空库 `upgrade→downgrade→upgrade` 三段重放」与「墓碑/pending/available 三态在生产级实库拒绝」的**动态真实重放，本审查未执行**（硬约束禁止任何写库 DDL / 建库 / 清库），**如实标注「未执行，需主 agent 授权」，禁止假称通过**；全零结构回退不等于安全生产回滚（脚本 `:16–18`、规范 `:116/:544`、迁移 `:97` 三处一致声明）。桩级 20/20 按四类证据分账**不替代** int5 真实重放。

---

## 五、分级问题清单

### ❌ 阻断：**0 项**

清单 A 九项、清单 B 四处打勾 + 逐要素/清单逐条/D1–D4、清单 C 五点、两处疑点，均**未发现需阻断的跨端/跨模块问题、未发现未经声明的门控清单偏离、未发现 R12 边界被扩大表述**。

### ⚠️ 建议（交主 agent/用户裁定，本审查不改、不代勾、不替开发解释实现）

| # | 级别 | 条目 | 结论 + 实证 | 建议动作 |
| --- | --- | --- | --- | --- |
| **W1** | ⚠️ 建议（**需明示裁定，可升级为阻断候选**） | 允许·禁止清单「逐字一致」口径 | 生产 `:61–94` 相对 E1 合并版有 **4 处字面增补**（允许项 1 统计小锁、允许项 4 `server.__dict__`、禁止项 2 S10 依据、锁外职责 D2/mark_quarantined），其中 2 处为 E1 第 3 轮明文要求的对齐动作、2 处为 docstring 显式声明的生产扩展；**无未经声明偏离、无放宽禁止**。但 ①「统计小锁」在门控锁内 `with self._stats_lock:`（`:449–451` 经 `_tally_all` 于 phase① `:516`/phase③ `:613` 锁内调用）与禁止项 1「任何其他锁等待」**字面有张力**；本审查静态分析 `stats_snapshot`（`:474–481`）先取 `_stats_lock` 复制后释放、再取门控锁，**不嵌套持有**，且 `_stats_lock` 持有者不再取门控锁，无 ABBA 死锁面，先例为 E1 实验仪 `SendLedger._lock` 同在临界区内使用（docstring `:67–68` 声明）。 | 主 agent/用户在 G2 前**明示裁定**：这些增补按「声明内等价变更」接受（T3 判定），还是按「逐字一致 / 偏离即重跑 E1」口径要求补记变更点或重跑 E1。**若裁定为后者，则本项转为阻断并进入修复/复审循环**。本审查不代勾、不替开发解释实现。 |
| **W2** | ⚠️ 建议 | D4 监控触发 | `socketio.py:804–811` 仅 docstring 声明三阈值判据 + `:464–468` 计桶/告警，**无率计算、无持续窗口、无自动触发/立项联动** → 如实标「设计约定/部分实现（仅记录/暴露）」。因 D4 拍板原文「立项改粒度并重跑 E1」本属**未来决策**、T3 C 表 G5 已认「本轮仅记录不改粒度」，**不构成阻断**。 | G2 前请主 agent/用户确认「未实现触发逻辑」口径已被接受并留痕；若要求实现触发，则属新增范围、另派。 |
| **W3** | ⚠️ 建议 | `docs/plan/b5-r5-义务汇总.md` 未落盘 int5 | 该四处义务汇总导航文档自述「只读汇总、非验证凭据、生产门控不判通过、缺口 6 项」，由 `43eb7c7f` 建于 **main**、主仓工作区 untracked；**int5 HEAD 无此文件**（`ls-tree` grep = 0），而 R12 `:26` 与主仓看板均以主仓路径引用它。任务书已抄录其 §2.2 全部内容、`05-管理模块.md` E1 节与门控原型报告覆盖同等内容，故**不影响本审查判定**。 | 主 agent 决定是否随批次入库到 int5 `docs/plan/`，避免「审查对象」与「调度依据」分叉；本审查不入库、不改文件。 |
| **W4** | ⚠️ 建议 | int5 树内看板为历史版 | int5 `docs/plan/进度看板.md` 头部 v4.07「最后更新 2026-11-04」，仅含补记一~十五；R12（11-11）、四处打勾最新定性、第 6 步开工（11-13）均在**主仓**看板补记四十四/四十五/五十四/六十一。看板为主 agent 调度文档（b3/b4 先例亦在主仓），非批次交付物，**不影响判定**。 | 主 agent 决定是否同步/入库；本审查只读、未改。 |

### 观察（备案级，零代码动作）

| # | 内容 |
| --- | --- |
| **O1** | Mongo 查询谓词按全局唯一 `user_id/product_id`（doc 内带 school_id 字段），非「查询都带 school_id」；本批次 Mongo/Chroma 消费模块零改动，b2/b4 既有隔离口径（Chroma `where` 两处全带 school_id）。 |
| **O2** | 缓存键 `rate:login`/`auth:blacklist`/`chat:conv`/`lock:product`/`product:category:all` 无 school 段 —— 全局 id / 全局表语义，b4 先例 S-3 备案同族。 |
| **O3** | 桩级复跑首轮 19/1，唯一失败为 5030 真实服务单实例锁冲突（`file_coordination.py:355`），独立 `UPLOAD_DIR` 后 20/20；**印证「桩级用例与 int5 真实运行服务/真实 barrier 证据互不替代」**，非产品缺陷。 |
| **O4** | 5030 `/api/health` `status=degraded`（embedding `down`），mysql/redis/mongo/chroma 全 `up`；如实记录，非本批次缺陷（R11/R12 preflight 同样披露 8010 不可达）。 |
| **O5** | E1 报告与规范对同一脚本存在两种路径写法（`campus_backend/scripts/...` vs `scripts/...`），但均指向同一文件、各自基准明确（见疑点 1）。 |

---

## 六、复跑与只读取证记录（2026-11-13，命令与输出摘要）

```text
[场地/基线] git -C int5 rev-parse HEAD → 75f0de347ac2…；branch=integration/b5-admin；status --porcelain 空
            merge-base HEAD 72a7056b → 72a7056bf652…；rev-list --count 72a7056b..HEAD → 181
            diff --name-only | 187 文件（A94/M93）；契约冻结 164a60e4 = "feat(api): b5 管理域契约增量（0.6.0）"，祖先=YES
[契约]      openapi.yaml:14 version 0.6.0；websocket-事件.md:3 v0.3.0；CHANGELOG.md:21 0.6.0 条目完整
            curl /api/health → mysql/redis/mongo/chroma up, embedding down, status=degraded
            curl /api/openapi.json → version 0.6.0, 53 paths
            package.json gen:api = openapi-typescript ../docs/api/openapi.yaml -o src/api/types.ts（未重跑，见 A2）
[隔离运行时] MySQL 实库 campus_trading 91 表；int5-/b5be-/b5be2-/b5p2-/bvd4fd21- 各 18 表并存
            Redis REDIS_DB_BASE=12；非零库 {12:44, 13:2, 15:13}；db0–11 全 0
            Mongo campus_market_int5 三集合；Chroma 后缀 int5 → product_vectorsint5
            lsof → 5030(python)/5180(node) LISTEN；docker ps → 4 容器 Up(healthy)
[门控 grep] emit 仅 socketio.py:595（门控内）；events.emit 为 b2 域事件总线（分账）
            join_room chat_ws.py:307/383/432（锁外）；socketio.server.disconnect socketio.py:781（收尾线程）
            下层 Socket.send/eio.send/_send_eio_packet 零代码直调（仅 docstring + :417 字符串判别）
            install_guard :264 → :269 wrap；_wrap_init_app :730–748 → :742（init_app 唯一入口，幂等）
            FOR UPDATE 门控权威读侧零（_ws_rc_session READ COMMITTED）；仅握手/下单/评价/封禁/认证事务
[分层]      routes 零 import app；services 零 Response；db=SQLAlchemy() 仅 model.py:15；model.py 仅 os/datetime/flask_sqlalchemy
            os.getenv 仅 config.py + model.py:39 登记例外；common/ 零反向引用
[配置]      3 .env 全 check-ignore 命中；git ls-files 仅 3 .env.example；diff 仅 campus_backend/.env.example
            config.py:97–118 _env_migration_window 严格解析（默认0/仅"0""1"/非法 raise/禁 _env_bool）
            xlsx_guard.py:88 config=="True" + :54 openpyxl.DEFUSEDXML is True；.env.example:21 字面 True
            硬编码凭据 grep 零命中（凭据/JWT 未回显）
[疑点]      git ls-files -- 'scripts/b5_migration_precheck.py' 空；全库 grep → campus_backend/scripts/b5_migration_precheck.py
            HEAD tree/工作树/历史(274940e0) 均在；脚本 :26–80 三态；迁移 :83–98/:184 双保险
            05-管理模块.md:449「路径相对 campus_backend/」；全文 campus_backend/scripts 前缀 0 次
            git diff 4bfb178b..HEAD -- b5_ws_gate_proto.py 空（零漂移）；465af3cd 提交信息含 A1 声明
[勾选状态]  05-管理模块.md:538/:539 均 "- [ ]"；验收 :537–544 全 "- [ ]"（只读核，未改）
            主仓看板 补记四十四/四十五/四十七(R12)/五十四/六十一 全文核：边界如实保留、无扩大表述
            main:docs/plan/b5-r5-义务汇总.md (43eb7c7f) 全文：两已证/一部分/一未证，门控不判通过
[桩级复跑]  PYTHONDONTWRITEBYTECODE=1 TMPDIR=/tmp OPENPYXL_DEFUSEDXML=True UPLOAD_DIR=/tmp/... \
            PYTHONPATH=. .venv/bin/python -m pytest -q -p no:cacheprovider --basetemp=/tmp/b5-B1-seam-pytest2 \
            tests/test_snapshot_migration.py → 20 passed in 0.31s
            首轮（默认 UPLOAD_DIR）→ 19 passed / 1 failed（单实例锁被 5030 服务持有，环境冲突，非缺陷）
            复跑前后 git status --porcelain 均为空 → int5 树零漂移
```

**证据类型归属**：以上 `[场地/基线][契约][隔离运行时][门控 grep][分层][配置][疑点][勾选状态]` 为本审查**只读独立取证**；`[桩级复跑]` 为 **SQLite 桩级**证据（四类之二）；E1 原型日志、int5 真实 barrier（R4/R5/R3/R11/R12）、真实浏览器目视（补记六十一）均为**在案凭据只读复核，本审查未新产生这三类证据**。

---

## 七、边界与结论

1. **本报告只补四处打勾的第 4 项（第 6 步接缝交叉审查结论），不替前三项背书**。① E1 报告、② 生产复用声明（任务级）、③ int5 真实并发记录（主体证据齐、整项勾选未落）均由各自阶段独立留证，本审查仅只读复核其存在、限定与勾选状态；四类证据按 `:539`「各阶段单独留证，未通过不得宣称安全」互不替代。
2. **本 B1 不构成 G2 通过、不构成生产门控通过**。四处打勾现状：①已落盘 / ②已落盘（任务级，T3「通过」仅覆盖第 10 步任务级交付面，不传递为生产门控通过）/ ③证据齐但整项未落勾、`:538` 仍 `- [ ]` / ④本报告补齐。按 `05-管理模块.md:67`、`:538`、`b5-ws-对账方案.md:186`「缺一不得判门控通过」，且第 6 步批次审查另有后端/前端两路 B1 报告并行、G2 决定权在主 agent/用户 —— **本单一 B1 报告不宣告任何门禁通过**。
3. **允许·禁止调用清单**：逐条比对「无任何未经声明的偏离 / 无放宽禁止」；有 4 处**显式等价增补**（2 处 E1 第 3 轮要求、2 处 docstring 声明的生产扩展，其中 `server.__dict__` 已由任务书纳入允许清单）。按「逐字一致」严格字面为「否（有显式增补）」，按「偏离即重跑 E1」实质语义为「否（T3 判定声明内等价、本审查独立复核支持）」—— **W1 将统计小锁的字面张力交主 agent/用户明示裁定，本审查不代勾**。
4. **R12 边界被如实保留**：报告、主仓看板（补记五十四/六十一）、r5 义务汇总、计划验收勾选（`:538/:539` 全 `- [ ]`）、代码注释五处一致；无扩大表述；R11/R12 分账一致、离线停写与在线 pending 核验未互替。
5. **因授权/环境限制未验证（如实标注，不假称通过）**：
   - 真实 MySQL 空库 `upgrade→downgrade→upgrade` 三段重放 + 三态拒绝生产级实测 —— **未执行，需主 agent 授权**（禁止写库 DDL）；静态面与桩级 20/20 已核、在案 T1/T2 凭据仅引用不代勾。
   - 真实浏览器目视（路由四态/错误码在真机）—— **未执行**（无浏览器环境、禁写 int5）；依主仓看板补记六十一「用户目视口径、无独立自动化凭据」限定。
   - `openapi-typescript` 重生成 diff —— **未执行**（会写 `src/api/types.ts`，违反不写 int5 硬约束）；依任务级 T1 幂等凭据 + 静态抽查。
   - int5 真实 `threading.Barrier(2)` 并发复核 —— **本审查未新起 runner**（只读纪律、三路并行、int5 单一 owner）；R1/R3/R4/R5/R11/R12 报告只读复核在案。
6. **是否建议进入第 6 步修复/复审循环**：**本审查 0 阻断，建议暂不进入「修复循环」**。建议主 agent 先完成三步：① 对 **W1**（清单字面增补/统计小锁是否按「偏离即重跑 E1」处理）与 **W2**（D4「设计约定/未实现」口径）作**明示裁定并留痕**；② 对四处打勾第 ③ 项「整项证据落成」作统一对账与落勾决定（决定权在主 agent/用户，本报告不落勾）；③ 决定是否将 `b5-r5-义务汇总.md` 与最新看板同步入库 int5（W3/W4）。**若主 agent 将 W1 裁定为阻断（按逐字一致/偏离即重跑 E1 口径），则应转入修复 → 复审循环**；否则在四处打勾齐备且独立留痕、G2 申请条件满足前，维持「生产门控不判通过」现状，停在 G2 等用户确认。

---

_审查报告完 · B1 接缝交叉审查实例（全新、未参与本批次开发/修复/联调）· **未修改 int5 任何文件、未 commit、未 add、未 reset/clean/stash、未切分支、未装依赖、未启停容器、未清库、未写库 DDL** · 报告仅落 `/tmp/b5-B1-seam.md`，由主 agent 统一落盘 `docs/review/b5-seam-B1.md` 并提交 · 审查实例已结束_
