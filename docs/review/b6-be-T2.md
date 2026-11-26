# b6be 后端任务级独立审查 · T2（换审 · 全量重跑）

> **换审声明**：本报告为全新独立审查子代理执行 **T2 换审 · 全量重跑** 产出。按 `docs/plan/00-项目规范.md`「复审同源与换审」规则，本轮不仅逐条核销原 T1 报告（`/tmp/b6be-review-t1/report.md`）所列 **B1–B5 与 S1–S2**，同时从头完整重跑全部 6 大项后端任务级审查清单、静态分层扫描、`ruff`、全量 `pytest` 与独立边界探针。

- **审查日期**：2026-11-26
- **被审对象**：`/Users/syn/my/projects/Campus-Second-hand-Trading-Platform/.worktree/b6be`（分支 `feat/be/b6-seed-hardening`）
- **基线与提交**：指定基线 / `merge-base main HEAD` = `bceafa1b9e68ce6c73d567cc32d149ca38ee4224`；被审 HEAD = `41c35775`（共 4 个提交：`571c8d2d`、`56bb9736`、`07fee2e3`、`41c35775`）
- **只读合规**：全程未修改 `.worktree/b6be` 任何文件、未 commit、未安装依赖、未触碰 Docker / 8010 侧车、未写入主库；所有临时缓存与报告均落盘于 `/tmp/b6be-review-t2-subagent/`；审查结束核验 `git status --short` 为空。
- **工具版本**：Python `3.12.13` · Ruff `0.17.1` · chromadb `1.5.9`（来自主仓 `campus_backend/.venv`）

## 总体结论

**✅ T2 审查通过：0 阻断、0 新增建议、3 项非阻断观察（沿用 T1 O1–O3）。**

- **原 T1 问题核销**：**B1–B5（5/5）全部清零，S1–S2（2/2）全部采纳落地**。
- **动态复跑结果**：
  - `ruff check src tests scripts`：`All checks passed!`，退出码 `0`。
  - 全量 `pytest`：**`1430 passed in 378.53s (0:06:18)`**，0 failed / 0 errors / 0 skipped，无 `warnings summary`，无 PyJWT `InsecureKeyLengthWarning`；含此前偶现关注的 `tests/test_chat_ws.py::TestGateConcurrency::test_disconnect_injected_out_of_lock_window`（`:1117`）一次通过。
  - 独立边界探针 `/tmp/b6be-review-t2-subagent/probe_t2.py`：全部 7 组探针（含 8 组干净子进程导入序、FK 检查、同文/同图/同名重跑、Redis 事务故障注入、Chroma 1.5.9 错误类型与故障中止、32 组生产工厂类/实例矩阵、提交回滚文件清理）**全部通过**。
- **准入判定**：**满足 `b6be` 端 G1 零阻断准入条件**。

---

## 第一部分：原 T1 问题逐条核销（B1–B5 / S1–S2）

下文源码与测试路径均相对于 `.worktree/b6be/campus_backend/`。

| 编号 | 原 T1 事项 | T2 判定 | 核验结果与文件行号定位 |
| --- | --- | --- | --- |
| **B1** | `src/model.py` 恢复零项目内依赖且无 `os.getenv`；前缀由组合入口注入，各导入序一致 | ✅ 通过 | `src/model.py:9-14,39` 仅导入标准库 `datetime` 与第三方 `flask_sqlalchemy`，AST 全文件遍历确认零 `src.*` 导入、零 `os.getenv`/`os.environ`；`_TABLE_PREFIX = globals().get("_TABLE_PREFIX", "")` 支持独立 `runpy` 默认空前缀。`src/__init__.py:8-23` 作为包入口先加载 `src.config.Config`，在执行 `src.model` 模块前注入 `model._TABLE_PREFIX = Config.DB_TABLE_PREFIX`，失败时安全回滚 `sys.modules`。独立子进程验证 4 种入口导入序（`src.model` / `src.app` / `src.config` / `migrations.versions.b7da4a2a0b72_b1_user_domain_tables`）× 2 种前缀（`""` / `"t2probe-"`）共 8 组场景，17 张 ORM 表名、所有外键目标表与显式 FK 约束名、迁移脚本 `prefix()` 与 `alembic_version` 均严格一致。对应回归见 `tests/test_common.py:96-144`，独立证据见 `probe_t2.log:2-10`。 |
| **B2** | 存在合法同文聊天消息与同卖家同名商品后重跑 `seed_data.py` 不抛 `MultipleResultsFound`、新增 0 行并保留业务记录 | ✅ 通过 | `scripts/seed_data.py:182-197` 在 `SeedRows.ensure()` 增加 `allow_duplicates=False` 分支，启用时按 `order_by(model.id).limit(1)` 复用最早匹配行；`_seed_product()`（`:269-275`）与 `_seed_chats()`（`:427-434`）均启用 `allow_duplicates=True`。复核其余 9 类 `ensure()` 调用均具备唯一约束或种子专属隔离键（`schools.name`、`categories.name`、`users.username`、`images.path` 含 `/seed/`、`auth_applications.student_card_image_id` 指向独立图、`product_images` 有 `uk_product_image`、`orders.order_no`、`order_covers.order_id` PK、`conversations` 有 `uk_user_pair`）。独立探针首轮播种后经真实服务注入同文消息、同图消息与同卖家同名商品，重跑 `seed(skip_vectors=True)` 零报错、15 张种子表新增均为 `0`、原业务记录与 `last_message_id` 完好保留。对应回归见 `tests/test_seed_data.py:174-210`，独立证据见 `probe_t2.log:18-19`。 |
| **B3** | 聊天 `recent` LIST 两条写路径纳入 Redis 事务，失败时清理 `recent` 不留永久键 | ✅ 通过 | `src/services/conversation_service.py:769-805`（`_clear_unread_cache` 已读重写：`DEL + RPUSH + EXPIRE 3600`）与 `:925-947`（`_cache_message` 首写/追加：`LPUSH + LTRIM + EXPIRE 3600`）均使用 `with client.pipeline(transaction=True) as pipe: ... pipe.execute()`，并以 `recent_pending` 标志追踪事务态；若 `EXEC` 内任一步（如 `EXPIRE` 抛 `ResponseError`）或连接失败，`except` 分支调用 `_invalidate_cache(key_recent)`（`:242-247`）尽力清除半写 LIST 并同步清理 `meta`，后续读取回源 MySQL；若 `recent` 事务成功后仅 `meta` 写入失败，则保留带 3600s TTL 的 `recent` 并仅作废 `meta`。对应测试与桩见 `tests/conftest.py:117-151,194-196`、`tests/test_chat_messages.py:464-498`，独立证据见 `probe_t2.log:21-22`。 |
| **B4** | `chroma_client.delete_collection()` 仅容忍 `NotFoundError`，其他删除异常上抛中止 `rebuild_all()` 与 CLI 且不清空 Mongo | ✅ 通过 | `src/common/chroma_client.py:64-78` 先调 `_ensure_client()` 完成冷启动建连，再调用 `client.delete_collection(...)`，仅 `except NotFoundError:` 记录 info 日志放行，其余异常直接上抛，并在 `finally` 中置 `_collection = None`。已直接核对 `.venv` 实装 `chromadb 1.5.9`（`chromadb/errors.py:99-107` 与 `chromadb/api/base_http_client.py:118-119`）：404 集合不存在确切映射为 `chromadb.errors.NotFoundError`。`src/services/vector_service.py:215-232` 先删 Chroma、再清 Mongo `product_vectors`、最后逐件同步；Chroma 删除失败时直接中止，Mongo 权威副本零损失、`attempt_sync` 不被调用、`scripts/seed_data.py:473,496` 直接上抛非零退出且不输出伪成功摘要。对应回归见 `tests/test_vector_service.py:212-262,314-350`、`tests/test_seed_data.py:238-256`，独立证据见 `probe_t2.log:14-16,24-25`。 |
| **B5** | `create_app` 与 `create_maintenance_app` 显式接收 `ProdConfig` 类与实例时均执行完整 CORS 与 `SECRET_KEY` 校验 | ✅ 通过 | `src/app.py:34-40,45,148` 抽出共享入口 `_configured_app(config_object)`，统一由 `create_app` 和 `create_maintenance_app` 调用，加载配置后立即执行 `validate_config(source, app.config)` 与 `initialize_import_runtime(app.config)`。`src/config.py:292-305` 通过 `config_class = config_object if isinstance(config_object, type) else type(config_object)` 将类与实例归一化后判定 `issubclass(config_class, ProdConfig)`，执行完整 CORS 白名单与 `SECRET_KEY` 校验。对应回归见 `tests/test_runtime_config.py:75-111`，独立 32 组合矩阵证据见 `probe_t2.log:27-28`。 |
| **S1** | 播种关系事务回滚时仅清理本轮独占新建 PNG，保留预置/共享文件 | ✅ 通过 | `src/common/uploads.py:91-110` 令 `save_exclusive()` 仅在 `O_CREAT \| O_EXCL` 独占新建成功时返回规范 `Path`，复用既有同哈希文件时返回 `None`；`scripts/seed_data.py:175,199-202,463-470` 仅收集本轮独占创建的路径至 `rows.created_files`，事务回滚时逐个 `unlink(missing_ok=True)`（单文件删除异常仅记日志不掩盖原始异常），事务提交成功后的向量阶段异常不回删已提交 PNG。独立探针预置 2 份同哈希 PNG（学生证 + 商品图）并注入 `commit()` 异常，验证 DB 全部回滚、330 份新建 PNG 全部清理、2 份预置文件字节原样保留，恢复重跑成功写入 1,150 行与 332 份 PNG。对应回归见 `tests/test_seed_data.py:213-235`，独立证据见 `probe_t2.log:30-31`。 |
| **S2** | 生产模式拒绝 `.env.example` 公开占位密钥 | ✅ 通过 | `src/config.py:302-303` 在生产校验中明确拦截 `secret == "replace-this-example-with-a-random-secret"`（与 `.env.example:17` 逐字一致），抛 `ValueError("生产环境 SECRET_KEY 不能使用 .env.example 中的示例值")`，同时覆盖 `create_app` / `create_maintenance_app` 及类 / 实例四种调用形态。对应回归见 `tests/test_runtime_config.py:75-111`，独立证据见 `probe_t2.log:27-28`。 |

---

## 第二部分：全量后端任务级审查清单重跑（6 大项）

| 审查项 | 判定 | 核验结果与文件行号定位 |
| --- | --- | --- |
| **1.1 变更范围、依赖与环境文件** | ✅ 通过 | 相对指定基线 `bceafa1b`（即 `merge-base main HEAD`）共改动 **22 个文件**，100% 位于 `campus_backend/` 内，无前端文件、无文档越界、无 `docs/api/` 契约改动、无 `pyproject.toml`/`uv.lock` 依赖变更；`git diff --check bceafa1b..HEAD` 零空白/格式问题。`git ls-files` 仅跟踪 `.env.example`，`git check-ignore -v campus_backend/.env` 命中 `.gitignore:16:.env`。本地 `main` 相比基线的纯看板更新说明见 O1。 |
| **1.2 分层与单向依赖（flask-backend 强制）** | ✅ 通过 | 全仓扫描确认：`main.py:8-10` → `src/app.py:45-74` → `src/router.py:7-68` → `routes` → `services` → `model` 单向无回环；`src/model.py` 零项目内导入且唯一创建 `db = SQLAlchemy()`（`:17`）；`os.getenv`/`os.environ` 在 `src/`、`scripts/`、`migrations/` 中仅出现在 `src/config.py:28,42,60,84,107,131`；`src/routes/` 零导入 `src.app`；`src/services/` 零导入 `src.routes` 且零返回 Flask Response；`src/common/` 零反向导入 `src.routes`/`src.services`。既有基线 WS 情况沿用 O2。 |
| **1.3 种子脚本执行边界** | ✅ 通过 | `scripts/seed_data.py:17-43,482-505` 支持直接执行与模块导入；独立子进程验证 `import scripts.seed_data` 零新增后台线程、不导入 `src.router` 或 `src.common.socketio`；CLI 入口解析参数后通过 `acquire_single_instance_lock` + `create_maintenance_app(lease, config)` 启动无路由无后台维护上下文，并强制经过 `OPENPYXL_DEFUSEDXML` 门禁（`src/app.py:39,148-154`）。`python scripts/seed_data.py --help` 正常退出 0 并列出 `--skip-vectors`。 |
| **2.1 种子数据体量与业务结构** | ✅ 通过 | 核对 `scripts/seed_data.py:45-128,216-441` 与独立内存库探针：① **3 校 5 校区**：星海理工大学（3 校区）、云杉师范大学（2 校区）、明德学院（单校区 0 校区记录）；② **6 启用分类**：数码电子/图书教材/生活用品/运动户外/服饰鞋包/其他闲置；③ **17 账号**：2 管理员（`admin01`/`admin02`）+ 15 学生（每校 3 `approved` 覆盖多校区 + 1 `pending` + 1 `rejected` 含驳回原因、审核人、学生证图）；④ **300 商品**：每校 91 件在售（≥60），覆盖全部 6×5×3 分类×成色×价格组合，且每校含 9 件（≥3）标题不含「机械键盘」但描述含客制化青轴/红轴/热插拔/PBT 键帽语义的召回样本；⑤ **30 历史订单**：21 `completed` / 3 `paid` / 3 `pending_payment` / 3 `cancelled` 分布于近 7 自然日，30 份完整快照（`snapshot_state='available'` + 真实 `order_covers` PNG），21 条评价对应完成单，9 位已认证卖家 `credit_score` 经独立 Decimal `ROUND_HALF_UP` 重算逐一吻合；⑥ **2 会话 20 消息**：同校双人会话，18 文本 + 2 图片（`purpose='image_message'`），且商品图/学生证/聊天图/订单封面均可经真实鉴权路由读回。 |
| **2.2 标准库 PNG 合法性与路径** | ✅ 通过 | `scripts/seed_data.py:131-167` 仅用 Python 标准库 `struct` + `zlib` 生成 240×144 8-bit RGB PNG（分类配色条纹 + 学生证固定 `CARD_MARK` 标识，符合已批准 D1），通过签名、IHDR/IDAT/IEND 块序、CRC32、解压字节数、filter=0 及 SHA-256 文件名校验（`tests/test_seed_data.py:45-67,153-160`）。308 条 `Image` + 30 条 `OrderCover` 对应 332 个物理 PNG，落盘目录为 `UPLOAD_DIR/{purpose\|order_cover}/seed/`。 |
| **2.3 种子幂等性、事务、外键、密码与向量开关** | ✅ 通过 | 首轮写入 15 张业务表共 1,150 行，SQLite 开启 `PRAGMA foreign_keys=ON` 后 `PRAGMA foreign_key_check` 零违规；17 份密码均由 `security.hash_password(DEMO_PASSWORD)` 生成各异 bcrypt 哈希；同会话按序 flush 后单事务提交，异常全量回滚并仅清理本轮新建 PNG（S1）；重跑及插入同文消息/同图消息/同名商品后重跑均零报错、新增 0 行（B2）；`--skip-vectors` 返回 `vectors=None`；向量同步单件失败时 CLI 返回非零（`:501`），集合清空失败直接上抛中止（B4）。真实 MySQL/Mongo/Chroma/8010 语义演练数据已只读核对开发方交付原始日志 `/tmp/b6be-dev/rehearsal-delivery.log:75-167`（两轮均 300/300/0，耗时 39.145s / 39.924s，AC-09 三校 top10 均命中 9 件，演练后隔离库已清零）。 |
| **3. `vector_service.rebuild_all()` 冷启动初始化与失败语义** | ✅ 通过 | 见 B4 核销：`src/common/chroma_client.py:29-78` 与 `src/services/vector_service.py:209-232` 冷启动必先建连再删集合（按 `connect → delete → create` 序消除旧向量残留），仅容忍 `NotFoundError`，其他异常直接上抛中止并保护 Mongo 权威副本；`tests/test_vector_service.py:212-262,314-350` 完整覆盖。 |
| **4. Redis 缓存 TTL 纪律（评价 stats + 聊天 recent）** | ✅ 通过 | ① 评价 stats HASH：`src/services/review_service.py:49,120-141,263-274` 写入 `hset` 后设 `REVIEW_STATS_TTL_SECONDS = 3600`，失败时尽力 `delete(key)` 并记 warning，下次读 miss 回源 DB 重算并重写 TTL（`tests/test_review_service.py:285,324-341`）；② 聊天 recent LIST：`src/services/conversation_service.py:98,769-805,925-947` 两条写路径均在 `pipeline(transaction=True)` 中写入并设 `CHAT_META_TTL_SECONDS = 3600`，失败时作废 `recent` 防永久键残留（B3，`tests/test_chat_messages.py:255-258,422,464-498`）。升级存量旧键边界沿用 O3。 |
| **5.1 D2 `CORS_ORIGINS`（REST/WS 同源与生产 fail-closed）** | ✅ 通过 | `src/config.py:146-169,283,296-300`：开发/测试默认 `["*"]`；生产默认 `[]` 且严格校验非空显式 HTTP(S) origin 列表（支持端口与 IPv6，拒绝 `*`、通配、路径、userinfo、非 http(s)、端口 0/越界、非法 IPv6）。`src/app.py:56-65` 对 REST 使用精确正则转义（避免 IPv6 方括号被 Flask-CORS 误解析），与 `socketio.init_app(app, cors_allowed_origins=origins)`（`src/common/socketio.py:112` 已移除 `"*"`）严格同源；`tests/test_runtime_config.py:34-62,114-150` 以真实 WSGI + Engine.IO polling 验证允许/拒绝响应头。 |
| **5.2 D3 `FLASK_ENV` 严格白名单** | ✅ 通过 | `src/config.py:308-315` 未设默认 `development`，仅接受 `development` / `production` / `testing`，空串、拼写错误、大小写错误及前后空白均抛 `ValueError` fail-closed 拒启（`tests/test_runtime_config.py:14-31`）。 |
| **5.3 D4 `SECRET_KEY` 长度防呆与占位拒启** | ✅ 通过 | `src/config.py:301-305` 生产校验 UTF-8 字节长度 ≥ 32 且拒绝 `.env.example` 占位密钥（S2）；双工厂类与实例全覆盖（B5）；`tests/conftest.py:64-65` 默认测试密钥 49 字节，全量 1,430 条 pytest 零 `InsecureKeyLengthWarning`（`tests/test_runtime_config.py:65-111`）。 |
| **5.4 `.env.example` 与聊天图孤儿清理策略注释** | ✅ 通过 | `campus_backend/.env.example:13-21` 完整标注 `FLASK_ENV`、`SECRET_KEY` 随机生成命令与 `CORS_ORIGINS` 开发/生产口径，与 `docs/plan/00-项目规范.md:131-142` 一致。聊天图（`purpose=image_message`）排除于商品图孤儿清理、随会话四态授权及未发送图由上传者预览的策略注释在 `src/common/uploads.py:36-38`、`src/services/upload_service.py:60-62`、`src/services/image_service.py:31-35,94-114` 三处清晰一致。 |
| **6.1 独立动态复跑（Ruff + 全量 pytest + 边界探针）** | ✅ 通过 | 均独立在 `/tmp/b6be-review-t2-subagent/` 执行，全部零失败退出（详表见下文）。 |
| **6.2 工作树洁净度** | ✅ 通过 | 全部检查结束后执行 `git status --short` 输出为空，零脏文件。 |
| **根 README 向量耗时说明** | ➖ 本任务不涉及 | 按 `docs/plan/06-集成收尾.md:17,56` 分工归属 `b6doc`（主 agent 文档任务）。 |

---

## 非阻断观察（沿用 T1 O1–O3，无新增阻断或建议）

- **O1（范围口径观察）**：当前主仓 `main` 领先指定基线 `bceafa1b`（仅主线更新 `docs/plan/进度看板.md`），故 `git merge-base main HEAD` 仍精确为 `bceafa1b`，`git diff --name-only bceafa1b..HEAD` 严格为 22 个 `campus_backend/` 文件，无任何越界提交。
- **O2（基线既有观察）**：`src/routes/chat_ws.py` 本任务零改动，其既有 WS 鉴权窗口内 DB 操作属先前批次备案范围，本轮未扩大例外。
- **O3（升级存量键观察）**：旧版环境中若残留无 TTL 的 `review:user:{id}:stats` 或 `chat:conv:{id}:recent`，纯读命中时不自动续期；仅在下次写/重写时赋予 3600s TTL（`src/services/review_service.py:263-274`、`src/services/conversation_service.py:595-611,659-671`）。集成/升级环境如复用旧 Redis 数据，按运维记录清缓存或等待重写即可。

---

## 独立复跑命令与原始证据索引

所有命令均在 `/Users/syn/my/projects/Campus-Second-hand-Trading-Platform/.worktree/b6be/campus_backend` 下执行，使用主仓 venv `/Users/syn/my/projects/Campus-Second-hand-Trading-Platform/campus_backend/.venv/bin`：

```sh
BIN=/Users/syn/my/projects/Campus-Second-hand-Trading-Platform/campus_backend/.venv/bin
REV=/tmp/b6be-review-t2-subagent

RUFF_CACHE_DIR="$REV/ruff" "$BIN/ruff" check src tests scripts

OPENPYXL_DEFUSEDXML=True UPLOAD_DIR="$REV/uploads" TMPDIR=/tmp PYTHONDONTWRITEBYTECODE=1 \
  "$BIN/python" -m pytest -q --basetemp="$REV/pytest" -p no:cacheprovider

OPENPYXL_DEFUSEDXML=True PYTHONDONTWRITEBYTECODE=1 TMPDIR=/tmp \
  "$BIN/python" "$REV/probe_t2.py"
```

| 验证项 | 实测结果 | 退出码 | 原始证据路径 |
| --- | --- | --- | --- |
| Ruff 静态检查 | `All checks passed!` | `0` | `/tmp/b6be-review-t2-subagent/ruff.log` |
| 全量 pytest | `1430 passed in 378.53s (0:06:18)`，0 failed / 0 errors / 0 skipped，零 warnings | `0` | `/tmp/b6be-review-t2-subagent/pytest.log` |
| 独立边界探针 | B1（8 组导入序+AST+CLI/import 隔离）、B2（FK+1150 行+同文/同图/同名重跑）、B3（recent 事务失败+review stats TTL）、B4（chromadb 1.5.9 NotFoundError+ConnectionError 中止护 Mongo）、B5+S2（32 组双工厂类/实例矩阵）、S1（提交回滚仅删 330 新建 PNG 保留 2 预置 PNG+恢复重跑）全部通过 | `0` | `/tmp/b6be-review-t2-subagent/probe_t2.py` · `/tmp/b6be-review-t2-subagent/probe_t2.log` |
| 工作树只读核验 | `git status --short` 输出为空；`git diff --check bceafa1b..HEAD` 输出为空 | `0` | 本报告执行记录 |
