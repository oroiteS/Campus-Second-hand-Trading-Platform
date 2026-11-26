# b6 第 6 步后端 B4 同源聚焦复审

**✅ 0 项阻断，满足 G2 后端准入。** 2026-11-26 在 `integration/b6-release@9b6e53ce` 复核了后端修复 `60e31407`。B3 中用户标记已读后、旧查询把未读数写回为 2 的问题已核销。两次后续会话列表读取均返回 0，与 SQL 一致。

## 聊天并发回执

最初的已读截止点均为第 50 条。第 51 条在 WATCH 与 EXEC 之间送达，触发冲突清键。前两种时序沿用 B2/B3 的原探针。第三种沿用 B3 的双线程、独立 Flask 请求和临时 SQLite WAL 数据库，按修复后的回填函数签名传递观测值。Redis 采用项目测试桩。原时序探针（`/tmp/b6-batch-review/be-b2/test_boundary.py`） · 双线程探针（`/tmp/b6-batch-review/be-b4/test_chat_threads.py`）

| 时序 | 实际观察 | 判定 |
|---|---|---|
| ① 清键后立即查询 | 消息首页首条为 51，会话 API 和 SQL 均为 1 条未读 | ✅ 通过 |
| ② 清键后再发 52，然后查询 | 消息首页首条为 52，会话 API 和 SQL 均为 2 条未读 | ✅ 通过 |
| ③ SQL 汇总出 2 后暂停旧 GET，另一请求标记已读至 52，随后放行旧 GET | 已读请求返回 200、未读 0。纪元从 53 升至 54，旧 GET 放行后 meta 仍为空。两个请求完成后连续两次 GET 均为 0，独立 SQL 查询为 0 | ✅ 通过 |
| ③ 的另一停点：旧 GET 已 WATCH 并完成比对，在 EXEC 前标记已读至 52 | 纪元同样从 53 升至 54，实际捕获 WatchError。旧值未写入，两次后续 GET 和 SQL 均为 0 | ✅ 通过 |

四个独立探针全部通过。冷查先采样纪元，再通过新连接在同一条 SQL 中读双方计数和消息水位；回填监视 meta 与纪元，重新比对后才提交。已读、发送及冲突作废也在 Redis 事务中推进纪元。前后两个停点分别验证了版本比对及 WATCH 冲突保护。见 `campus_backend/src/services/conversation_service.py:183–216,257–276,281–293,818–825,996–1000`。独立探针结果（`/tmp/b6-batch-review/be-b4/chat.log`）

## 范围、共享预算与动态回归

| 检查 | 回执 |
|---|---|
| ✅ 修复范围与分层 | `git show --name-only 60e31407` 恰为 8 个后端文件，5 个运行时模块、3 个测试或夹具文件。AST 扫描 main.py、src、scripts、migrations 共 80 个 Python 文件，分层违规 0，SQLAlchemy 仅在 `src/model.py:17` 实例化。范围及扫描结果（`/tmp/b6-batch-review/be-b4/static.log`） |
| ✅ 接缝 B01 共享预算 | 推荐和搜索向量路径均进入 10 秒共享预算，每个受控依赖调用取单步时限与剩余时间的较小值。定向用例覆盖预算嵌套恢复、到期后终止后续调用，以及暖缓存推荐串联慢 Mongo、云端与本地 Embedding、Chroma 的场景；该推荐用例断言 HTTP 200、降级且总耗时低于 12 秒。见 `src/common/deadline.py:13–37,82–89`、`src/services/recommendation_service.py:94–98,194–195`、`src/services/search_service.py:130–131`、`tests/test_dependency_deadlines.py:211,230`（相对于 campus_backend）。定向回归（`/tmp/b6-batch-review/be-b4/target.log`） |
| ✅ Ruff | 指定 venv 执行 `RUFF_CACHE_DIR=/tmp/b6-batch-review/be-b4/ruff ruff check src tests scripts main.py`，退出 0。Ruff 日志（`/tmp/b6-batch-review/be-b4/ruff.log`） |
| ✅ 五模块定向 pytest | 独立运行 test_chat_messages、test_dependency_deadlines、test_recommendation_service、test_search_service、test_embedding_dual_mode，**193 passed in 102.63s**，退出 0，0 failed/errors/skipped，日志无 PyJWT 警告。另核对修复交付时的全量记录 **1492 passed in 449.96s**。本轮独立执行范围为五模块和上述聊天探针。本轮定向日志（`/tmp/b6-batch-review/be-b4/target.log`） · 交付全量日志（`/tmp/b6-b3-fix-be/pytest.log`） |
| ✅ 收尾洁净 | `git status --short` 输出为空，`git diff --check 015346d4..9b6e53ce` 退出 0 且输出为空。后端 .env 的 MD5 为 `c7f2eb8256a42f112352e623fe1a6a80`。报告末尾为单个 LF。收尾记录（`/tmp/b6-batch-review/be-b4/closing.log`） |
