# b6 第 6 步后端 B3 同源复审

**❌ G2 后端未通过，剩余 1 项阻断。** 在 `integration/b6-release` 的 `c6480a84` 上，B2 指定的两种聊天时序均已修复，接缝 B01 和建议 S1 已核销。后端 B4 的冷缓存回填仍有一种可重复的交错：用户已经读至第 52 条，随后两次会话列表查询都回报 2 条未读，SQL 中为 0。

审查日期为 2026-11-26，基线为 `main@015346d4`。以下后端源码路径相对于 `.worktree/int6/campus_backend/`。

## ❌ B4 · 旧的 SQL 计数可以覆盖已完成的已读操作

| 同一会话中的请求时序 | 首页首条 | 会话 API 未读 | SQL 未读 | 判定 |
|---|---:|---:|---:|---|
| 标记已读至 50，第 51 条在 WATCH 与 EXEC 之间送达，清键后立即查询 | 51 | 1 | 1 | ✅ 通过 |
| 相同清键后，先发送 52 再查询 | 52 | 2 | 2 | ✅ 通过 |
| 在第二种时序的首次查询中，SQL 已统计出 2、Redis 还未回填时，另一请求成功标记已读至 52。待两个请求都完成后再查两次 | — | 2、2 | 0 | ❌ 阻断 |

前两行直接复用 B2 的 `test_boundary.py::test_chat`。发送遇到空 meta 时不再从零递增，后续读取从 SQL 重建（`src/services/conversation_service.py:184–197,937–954`）。B2 原探针（`/tmp/b6-batch-review/be-b2/test_boundary.py`） · B3 实测（`/tmp/b6-batch-review/be-b3/chat.log`）

第三行使用两个线程、独立 Flask 测试客户端和同一临时 SQLite WAL 数据库。屏障只控制第一个 GET 在 SQL 汇总之后、Redis 写入之前暂停。第二个请求正常调用已读接口，得到 HTTP 200 和未读 0，再放行 GET。移除先前的 SQL 会话后，两个新的列表 GET 仍读到 2。一次单线程确定性交错也给出相同结果。Redis 使用项目测试桩，SQL 的统计、提交和两个 HTTP 入口均走生产代码。双线程探针（`/tmp/b6-batch-review/be-b3/test_chat_read_threads.py`） · 双线程结果（`/tmp/b6-batch-review/be-b3/chat-threads.log`） · 单线程复验（`/tmp/b6-batch-review/be-b3/chat-rebuild.log`）

`conversation_service.py:186–197,219–234` 将 SQL 聚合结果和 `last_message_id` 写回 meta。并发标记已读时，`last_message_id` 仍是 52；冷键没有可更新的计数（同文件 788–791 行）。旧 GET 恢复后写入双方计数和水位 52，后续 GET 在 184–185 行采信这个水位。核销条件是上述两个请求完成后，再读列表得到 SQL 的 0，同时保留前两种时序的 1 和 2。

## ✅ B01 · 慢首包与慢滴响应均在前端截止前返回降级

保留 B2 的回环 HTTP 故障行为，只将旧探针的超预算断言改为修复后的预期。Chroma 上游接受请求后等待 16 秒再回 503，健康路由在 **3.018 秒**返回 degraded。OpenAI 上游每 2.05 秒发送一个响应片段，本地 Embedding 业务探活在 **3.010 秒**返回不可用。两次都确认上游收到了真实客户端请求。原探针复跑（`/tmp/b6-batch-review/be-b3/deadlines.py`） · 回执（`/tmp/b6-batch-review/be-b3/deadlines.log`）

另用相同故障分别访问三个 Flask 接口。从发出 GET 至读取 JSON 计时，六组均为 HTTP 200。推荐返回随机列表和降级原因，搜索返回标题匹配列表和降级原因，健康结果将故障依赖标为 down。Embedding 一列使用 auto 模式，云端、本地端点均慢滴。前端配置的 15 秒预算见 `campus_frontend/src/api/config.ts:16` 及同目录 `system.ts:15`、`recommendations.ts:17`、`products.ts:106`。独立接口探针（`/tmp/b6-batch-review/be-b3/test_routes.py`） · 六组耗时（`/tmp/b6-batch-review/be-b3/routes.log`）

| GET 接口 | Chroma 首包延迟 16 秒 | Embedding 每 2.05 秒慢滴 |
|---|---:|---:|
| /api/health | 3.002 秒 | 6.018 秒 |
| /api/recommendations/home | 3.012 秒 | 6.016 秒 |
| /api/products/search?q=keyboard | 3.015 秒 | 6.017 秒 |

墙钟等待和超时清理在 `src/common/deadline.py:34–57`，Chroma 的集合、count/query 与心跳见 `src/common/chroma_client.py:100–131,158–172`，推理请求的外层截止见 `src/common/embedding_client.py:112–131`。健康路由按同一起点并行汇总依赖（`src/services/system_service.py:279–309`）。测试使用临时回环端口和本地 SDK，计时范围为 Flask 请求至 JSON 读取。

## ✅ S1 · 文档默认值已对齐

`docs/plan/00-项目规范.md:140` 现列支付超时 **30 分钟**、订单扫描间隔 **60 秒**、评价窗口 **30 天**。三项均与 `.env.example:88,90,92` 及 `src/config.py:243,245,247` 的默认值一致。逐行对照（`/tmp/b6-batch-review/be-b3/static.log`）

## 范围、分层与动态回归

| 检查 | 判定 | 实际回执 |
|---|---|---|
| 提交范围 | ✅ 通过 | `baa02b21` 仅改 13 个后端文件，6 个运行时模块（含新增 `src/common/deadline.py`）、7 个测试或夹具文件。共 665 行新增、236 行删除。提交路径均在 `campus_backend/src/` 或 `campus_backend/tests/`。变更清单（`/tmp/b6-batch-review/be-b3/static.log`） |
| AST 分层复扫 | ✅ 通过 | 扫描 main.py、src、scripts、migrations 共 80 个 Python 文件。common 反向依赖、routes 导入 app、services 的 Flask 响应调用、model 内部项目导入以及 config 外直接读取环境变量等检查均为零命中。唯一 SQLAlchemy 实例在 `src/model.py:17`。扫描结果（`/tmp/b6-batch-review/be-b3/static.log`） |
| Ruff | ✅ 通过 | 指定 venv 执行 `RUFF_CACHE_DIR=/tmp/b6-batch-review/be-b3/ruff ruff check src tests scripts main.py`，退出 0。Ruff 日志（`/tmp/b6-batch-review/be-b3/ruff.log`） |
| 定向 pytest | ✅ 通过 | 指定的 8 个测试模块及本次也有变更的 test_seed_data.py，共 9 个模块，**242 passed in 120.91s**，退出 0。定向日志（`/tmp/b6-batch-review/be-b3/targeted.log`） |
| 全量 pytest | ✅ 通过 | 指定 venv、OPENPYXL_DEFUSEDXML=True 和独立 UPLOAD_DIR、basetemp，禁用字节码及 pytest 缓存。**1488 passed in 444.25s (0:07:24)**，退出 0，0 failed/errors/skipped，日志无 PyJWT 警告。上文两个复现未读错误的探针独立于仓内套件。全量日志（`/tmp/b6-batch-review/be-b3/pytest.log`） |
| 收尾 | ✅ 通过 | 工作树状态为空，全仓基线至 HEAD 的 diff --check 退出 0，后端 .env MD5 为 `c7f2eb8256a42f112352e623fe1a6a80`，报告末尾单个 LF。核验记录（`/tmp/b6-batch-review/be-b3/closing.log`） |
