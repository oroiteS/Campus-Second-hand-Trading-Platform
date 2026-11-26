# b6 批次审查 B1 · 后端

**结论：❌ 阻断，G2 后端未通过。** 审查对象为 `.worktree/int6` 的 `integration/b6-release`，范围 `015346d4..f3ad5a5c`。共 5 项可独立复现的阻断，涉及跨模型召回、两种种子文件故障和两种 Redis 缓存一致性故障。真实四库隔离、MySQL 迁移重放及清理通过。

审查日期 2026-11-26。下文代码路径相对 `.worktree/int6/campus_backend`，`docs/` 相对该工作树根。日志均在本报告同目录的 `be/` 下。真实四库只读抽查与合成故障注入分别标明。

## 阻断

| 编号 | 条件与影响 | 定位、独立证据及复审条件 |
| --- | --- | --- |
| B1 | `auto` 在云端与本地使用不同的同维模型时，会把不同坐标空间的商品向量写入同一 Chroma 集合。推荐丢弃画像模型名，搜索也只按学校、状态过滤，可把跨模型余弦分数作为正常召回结果。 | `docs/需求分析.md:438` 要求索引模型与维度一致。`src/common/embedding_client.py:143–161` 只保证一次调用内同模型；`src/services/vector_service.py:70–83,126–147` 只把模型名写入 Mongo；`src/services/recommendation_service.py:89–102` 和 `src/services/search_service.py:85–101` 无模型边界。隔离探针用两个同维模型、两件同校商品驱动真实回退和同步代码，云端画像召回了两个模型的商品。[结果](be/cases.log#L6) · [探针](be/cases.py)。复审核对故障与恢复两个方向，要求同一召回只比较同模型向量，无相容索引时显式降级。 |
| B2 | 种子事务已在数据库提交，但客户端丢失 COMMIT 回执时，异常分支会删除已提交记录引用的文件。新建用户、商品和订单仍在，图片和历史封面无法读回。 | `scripts/seed_data.py:460–470` 把提交异常与提交前失败共用清理。`src/services/order_service.py:22–25` 已定义项目中的结果未知语义。SQLite 实际完成提交，再注入连接异常，308 条图片记录、30 条封面记录各自全部缺文件。[结果](be/cases.log#L3) · [探针](be/cases.py)。复审分别覆盖明确回滚和提交结果未知，后者应保留仍可能被引用的文件。 |
| B3 | 独占创建最终 PNG 后写入/刷盘失败，会留下半文件。种子尚未登记该路径，回滚漏清，磁盘恢复后同一数据重跑仍被哈希校验拒绝。 | `src/common/file_coordination.py:120–132` 在最终路径创建文件，异常只关闭 FD；`src/common/uploads.py:98–110` 仅成功才返回路径；`scripts/seed_data.py:199–202` 据此登记。注入写入 2 字节后 ENOSPC，文件残留 2 字节、跟踪集合为空，恢复写盘后的下一次调用抛 `ApiError`。[结果](be/cases.log#L4) · [探针](be/cases.py)。复审应覆盖首次写入中断、已存在文件保护及恢复重跑。 |
| B4 | 已读请求读出 recent 后、提交 Redis 重写事务前，另一请求若成功发送新消息，已读事务会用旧列表覆盖新消息，且把新增未读计数清零。缓存数量足够时，历史第一页持续读出旧内容。 | `src/services/conversation_service.py:658–671,748–750,774–796,893–896,930–939`。用生产的两条缓存写路径，确定性交错第 51 条发送与前 50 条已读；最终 Redis 桩留 50 条、首条 ID 为 50、ID 51 缺失、未读为 0、TTL 3600。SQL 消息本身保留。基线已有读改写竞争，本次新增事务包住写入段，未覆盖读取。[结果](be/chat_case.log) · [探针](be/chat_case.py)。复审应验证该交错下新消息在首页可见，未读与 SQL 一致。 |
| B5 | 对新评价统计键执行 HSET 成功后，如果连接持续中断，随后的 EXPIRE 和补偿 DEL 都失败。恢复后旧 HASH 被命中，无 TTL，也不会从 SQL 重建；停写时可以一直保留。 | `src/services/review_service.py:120–141,263–274`。隔离探针让 HSET 成功、后续连接持续不可用，恢复读取见键存在、未赋 TTL、未查库。正常 int6 留存键有 TTL，与此故障窗口分开验证。[结果](be/ttl_case.log) · [探针](be/ttl_case.py)。复审覆盖网络持续故障及第一条命令执行后进程退出，新键的内容和过期时间须一同落地。 |

## 建议

- **S1 · 规范变量表补齐历史项。** `.env.example` 和代码的 40 个键完全匹配，b6 新键 `CORS_ORIGINS` 已登记。规范配置表还缺 12 个旧键：`EMBEDDING_MODE`、`EMBEDDING_LOCAL_BASE_URL`、`EMBEDDING_LOCAL_MODEL`、`EMBEDDING_LOCAL_ENABLED`、`EMBEDDING_QUERY_PREFIX`、`VECTOR_RETRY_WORKER`、`ORDER_TIMEOUT_SWEEPER`、`PAY_TIMEOUT_MINUTES`、`ORDER_SWEEP_INTERVAL_SECONDS`、`REVIEW_WINDOW_DAYS`，以及 `CHAT_ONLINE_TTL_SECONDS`、`CHAT_ONLINE_RENEW_INTERVAL_SECONDS`。详见 `.env.example:58–98`、`docs/plan/00-项目规范.md:127–142` 和 [键集核验](be/inventory.log#L45)。
- **S2 · 桩应对已支持操作的错误语义给出与客户端一致的结果。** PyMongo 的 `find_one(filter=...)` 会过滤，桩的 `filter_` 参数让真实关键字落入 `**kwargs` 被静默忽略，查 ID 2 返回了 ID 1。Redis 桩的分类型字典容许同一键同时存字符串和列表，真实服务器应报 WRONGTYPE；`SET ex=` 在桩中也未登记 TTL。Chroma 的 `upsert` 把第 3、4 个位置参数写成与真实库相反的顺序，`query` 的位置参数与真实 API 也不同。当前生产调用以关键字传 Chroma 参数、以位置传 Mongo 过滤器。独立对照还发现真实 Chroma 校验器拒绝重复 ID 与裸多条件 where，桩两者均接受（见 [校验结果](be/chroma_validation.log)）。建议用已安装包的签名/校验器约束这些接口，用独立用例验证错误路径。`tests/conftest.py:182–217,816–845,936–957`。[签名及差异复现](be/inventory.log#L55)
- **S3 · 修整批次报告末尾空行。** 后端路径的 `git diff --check 015346d4..f3ad5a5c -- campus_backend` 为 0；全仓同一提交区间退出 2，唯一输出为 `docs/review/b6-联调-R2.md:73: new blank line at EOF`。无功能影响。[原始输出](be/inventory.log#L34)

## 第 6 步逐条回执

| 项 | 判定 | 核验结果 |
| --- | --- | --- |
| 1. 变更范围与依赖纪律 | ⚠️ 建议 | 指定提交区间后端 30 文件，2,002 行新增、277 行删除。种子、两次联调修复、TTL、配置、启动/模型前缀和对应测试能追至 `docs/plan/backend/06-集成与种子.md:19–61`、`da397b0f`、`c040255d`。两个提交均为 HEAD 祖先。依赖清单与锁文件零 diff，全仓没有跟踪名为 `.env` 的文件；后端 `.env` 命中 ignore。后端 diff --check 通过，全仓差异见 S3。[文件清单与 Git 回执](be/inventory.log#L1) |
| 2. 分层与依赖方向 | ✅ 通过 | AST 遍历 `src/`、`scripts/`、`migrations/` 与 `main.py` 共 79 个 Python 文件，并查服务响应构造与响应助手。routes 未引入 app，services 未发现返回 Flask Response，common 未反向引入 routes/services。唯一实例在 `src/model.py:17`，该文件仅在 9、11 行导入标准库/第三方。前缀由 `src/__init__.py:12–23` 注入。环境读取仅位于 `src/config.py`。[扫描](be/inventory.py) · [结果](be/inventory.log#L42) |
| 3. 四库实际隔离 | ✅ 通过 | 真实 MySQL 有 17 张业务表加版本表，均带 `int6-`，版本 `d5f1a2b3c4e5`；39 条外键均指向同前缀表，关联查询发现 0 条孤儿。比对 information_schema 中无前缀的等名表，只存在 `alembic_version` 元数据表，17 张同名无前缀业务表均不存在。Mongo `campus_market_int6` 留存向量 317、行为 49、画像 5；Chroma `product_vectorsint6` 有 317 条。经生产连接器执行 Redis CLIENT INFO 返回 DB 12/13/14/15，同次 DBSIZE 为 3/1/4/17。此项为审查时快照。[四库原始读数](be/retained.log) |
| 4. 桩与真实依赖一致性 | ⚠️ 建议 | 用指定 venv 的 `inspect.signature` 比对 chromadb-client 1.5.9、redis 8.1.0、pymongo 4.19.0。Chroma `count(read_level=ReadLevel.INDEX_AND_WAL)` 和 `update` 对齐；真实查询/计数故障由推荐降级处理，冷删区分真实库 NotFoundError 与其他故障（`tests/test_vector_service.py:270,358`）。Redis `pipeline(transaction=True)` 与无参 `execute()` 均为真实合法调用；桩捕获命令级 ResponseError 后继续执行其余命令，最后抛首错（`tests/conftest.py:140–152`）；未实现非事务、shard_hint、可选 raise_on_error。Mongo 返回对象覆盖生产使用的计数字段，create_index 只记录参数，不执行唯一约束（`tests/conftest.py:831–862`）。FakeEmbedding 为本地业务包装层的函数替身，输入文本列表并返回等长向量列表，失败时嵌入抛错、探活返回 (False, reason)，固定模型名（`tests/conftest.py:1048–1068`）；真实 SDK 调用边界另由双模测试覆盖。已证差异见 S2。[版本及实际签名](be/inventory.log#L51) |
| 5. 配置与安全 | ⚠️ 建议 | 两工厂均经 `src/app.py:34–45,148` 校验。REST 对源逐字转义、WS 消费同一名单（`src/app.py:56–65`），生产拒空、通配及非法 origin；生产密钥按 UTF-8 字节数 ≥32 并拒模板占位，未知环境值拒启（`src/config.py:146–159,280–315`）。`src/common/xlsx_guard.py:49–63,88–90` 同查精确 True 和实际解析器；`main.py:22–28` 显式禁 reloader。全套单测含双工厂及 REST/WS 实际请求（`tests/test_runtime_config.py:27–45,77–138`）。后端受控文件未命中当前配置中的 5 类真实凭据值；种子公开演示口令是任务卡明确要求（`docs/plan/backend/06-集成与种子.md:26`），以 bcrypt 写库（`scripts/seed_data.py:216–225`）。变量表历史差额见 S1。[密钥扫描仅输出键名与匹配路径数](be/inventory.log#L45) |
| 6a. 种子 | ❌ 阻断 | 自然键复用、重复内容有序取最早记录（`scripts/seed_data.py:182–197,269–279,427–440`）。PNG 由 struct/zlib 生成，`tests/test_seed_data.py:43–76` 校验 CRC、解压尺寸和结构；常规重放、关系、提交前失败清理由同文件 70–236 行覆盖。真实 int6 外键完整性见第 3 项。普通保存路径之外，B2、B3 的两个故障注入分别导致已提交文件被删与半文件阻止重跑。 |
| 6b. Embedding、推荐、行为与向量 | ❌ 阻断 | `src/common/embedding_client.py:73–95,121–161,178–197` 按模式筛选，auto 失败以本地重算整批、记录实际成功模型，探活调用真实 embeddings.create。暖命中按 Mongo → Embedding → Chroma 检查后才返回缓存，降级不覆盖暖键（`src/services/recommendation_service.py:128–156,193–211`）。画像更新使用实际商品模型（`src/services/behavior_service.py:104–115,154–205`）。Mongo 权威副本匹配时仍可重送 Chroma；冷 rebuild 首先初始化客户端、只容忍集合不存在，删除失败不会先清 Mongo（`src/common/chroma_client.py:64–78`、`src/services/vector_service.py:95–147,215–232`）。两次联调修复的上述路径成立，跨请求模型一致性见 B1。`tests/test_embedding_dual_mode.py:63–170`、`tests/test_recommendation_service.py:291–440`、`tests/test_vector_service.py:233–303`。 |
| 6c. Redis TTL 与失败清理 | ❌ 阻断 | 常规 recent 写入/重写在 MULTI/EXEC 中设 3600 秒，命令错误后尝试删除 recent/meta；评价正常写入同设 3600 秒，错误后尝试 DEL。真实抽查 recent 余 804 秒、meta 余 804/797 秒、stats 余 792 秒。B4 在命令全部成功时暴露读改写竞争；B5 在连续网络失败时留下无过期 HASH。`tests/test_chat_messages.py:465–498` 注入单次 EXEC 内错误，`tests/test_review_service.py:324–341` 注入单次 EXPIRE 错误。[实际 TTL](be/redis_snapshot.log) |
| 7. 迁移可重放与预检 | ✅ 通过 | 使用 `DB_TABLE_PREFIX=b6mig-`、`MIGRATION_WINDOW=1`、独立上传目录和真实 MySQL。执行前核对 0 表，`flask --app src.app:create_app db upgrade` 得 18 表；预检全零退出 0；`downgrade base` 后仅空版本表，再 upgrade 回到 18 表和相同 head。然后分别在临时表建立独立墓碑、pending、available 条件，预检逐次退出 1 并指出各自计数 1。`scripts/b5_migration_precheck.py:41–60,66–79`。最后校验外部引用为 0、只删除 ORM 允许清单内的本轮临时表，复查 0 残留。[完整回放](be/migration.log) · [执行脚本](be/migration.py) |
| 8. 独立动态复跑 | ✅ 通过 | 指定 venv，`RUFF_CACHE_DIR=/tmp/b6-batch-review/be/ruff ruff check src tests scripts main.py` 退出 0。全量 `OPENPYXL_DEFUSEDXML=True UPLOAD_DIR=/tmp/b6-batch-review/be/uploads TMPDIR=/tmp PYTHONDONTWRITEBYTECODE=1 python -m pytest -q --basetemp=/tmp/b6-batch-review/be/pytest -p no:cacheprovider` 首次 1457 passed / 1 error，唯一错误为沙箱拦截 `tests/test_redis_client.py:123` 的本机临时端口 bind。获准开放该本机操作后，同一 HEAD、同一环境与选项、独立 `--basetemp=/tmp/b6-batch-review/be/pytest-retry` 重跑全套：**1458 passed in 395.72s**，退出 0，0 failed / 0 errors / 0 skipped，日志无警告摘要或 PyJWT 警告。[Ruff](be/ruff.log) · [首轮](be/pytest.log) · [完整复跑](be/pytest-retry.log) |
| 9. 收尾洁净 | ✅ 通过 | 全量重跑结束后独立执行 `git status --short` 返回空，后端 `.env` MD5 为 `c7f2eb8256a42f112352e623fe1a6a80`，再次查询真实 MySQL information_schema 确认 `b6mig-` 表为 0，后端限定范围 diff --check 返回 0。[最终读数](be/closing.log) |

## 观察

- 首页缓存与 Chroma 召回分别按学校和用户、学校和在售状态过滤。Mongo 用户画像按全局唯一 user_id 建模，未引入 school_id 字段；推荐最终回 MySQL 复核学校和商品可见性。见 `docs/需求分析.md:829`、`src/services/recommendation_service.py:45–47,89–114`。B1 涉及模型维度以外的来源一致性。
- 此次后端增量未改变 REST 路由、分页响应或 WS 事件契约。四方契约及前端集成面属于另派接缝/前端报告的覆盖范围。归档的 B 级验证点见 `docs/plan/00-项目规范.md:586–599`。

