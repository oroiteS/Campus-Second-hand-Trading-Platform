# b6 第 6 步后端 B2 同源复审

**❌ G2 后端未通过。** 2026-11-26 在 `integration/b6-release` 的 `9df85462` 复审，基线为 `015346d4`。原后端 5 项阻断核销 4 项，原接缝后端 6 项阻断核销 5 项。剩余 **2 项阻断**为聊天未读数与慢依赖降级时限。原 3 项建议中，S2、S3 已核销，S1 还差两个默认值。

以下后端路径相对于 `.worktree/int6/campus_backend/`。探针和日志在本报告同级的 `be-b2/`。

## 阻断与复验条件

1. **后端 B4 · 已读冲突后，下一次发送会使未读数少一条。** 接收方标记已读至 50，另一方在 LRANGE 与 EXEC 之间发送 51。WATCH 冲突正确清掉 recent 和 meta。此时立即查询，消息首页首条为 51，API 与 SQL 的未读数都是 1。若先发 52 再查询，首页首条为 52，SQL 有两条未读，会话列表却返回 1。冲突清键在 `src/services/conversation_service.py:795–801`，冷 meta 上的 HINCRBY 从零起算，随后写入最新消息 ID（同文件 932–935 行），读路径因水位匹配采信计数（178–185 行）。原 `chat_case.py` 预期冲突后仍可索引缓存首项，因此以 IndexError 退出。独立探针改从 Flask 消息与会话接口读结果，与 SQLite 未读行数逐项核对。修复需保证冷 meta 上继续发送仍保留此前未读，并使两种读取时序都通过。原探针回执（`/tmp/b6-batch-review/be-b2/chat-original.log`） · 独立探针（`/tmp/b6-batch-review/be-b2/test_boundary.py`） · 实际断言（`/tmp/b6-batch-review/be-b2/boundary.log`）
2. **接缝 B01 · 依赖迟缓时，健康或推荐降级结果可晚于浏览器截止时间。** 前端三个读取接口均采用 15 秒（`campus_frontend/src/api/config.ts:16`，同目录 `system.ts:15`、`recommendations.ts:17`、`products.ts:106`）。独立回环探针使用已安装的 Chroma 与 OpenAI 客户端。其余健康项立即成功，Chroma 迟延 16 秒后回 503，Flask `GET /api/health` 用 **16.396 秒**才返回 degraded。另一个上游每 2.05 秒发送一个响应片段，业务 Embedding 探活用 **16.962 秒**才判定不可用。三秒的单次读等待和禁用交互重试能缩短常规故障等待，但不会限制持续有数据时的总耗时。健康探针的 Chroma 调用及串行汇总见 `src/services/system_service.py:89–98,349–358`，业务推理与探活见 `src/common/embedding_client.py:30–31,118–123,163–172,198–202`。这里实测了健康路由和推荐使用的业务探针，并以代码核对浏览器预算。复验应覆盖慢首包、持续慢响应，确认完整降级响应能在前端截止前送达。隔离探针（`/tmp/b6-batch-review/be-b2/deadlines.py`） · 耗时（`/tmp/b6-batch-review/be-b2/deadlines.log`）

## 原后端 B1 逐项核销

| 编号 | 判定 | 证据 |
|---|---|---|
| B1 跨模型 Chroma 召回 | ✅ 通过 | 以两个同为二维的模型调用实际同步、搜索和首页逻辑，随机补位固定为空以辨认向量命中。云端只召回商品 1。切换至本地、尚无本地索引时显式降级。补入本地向量后只召回 2。云端恢复后，本地画像降级，云画像恢复召回 1。Chroma 元数据与 Mongo 均保留模型名。见 `src/services/vector_service.py:128–150`、`search_service.py:74–93`、`recommendation_service.py:93–107,149–185`。探针（`/tmp/b6-batch-review/be-b2/models.py`） · 双向结果（`/tmp/b6-batch-review/be-b2/models.log`） |
| B2 种子提交回执丢失 | ✅ 通过 | 提交前故障后，两类 SQL 引用均 0，磁盘只保留预置文件。另一次先实际提交 SQLite，再抛连接异常，逐行校验 308 条图片、30 条订单封面的文件内容与 SHA-256，全部匹配。见 `scripts/seed_data.py:462–480`。探针与断言（`/tmp/b6-batch-review/be-b2/test_boundary.py`） · 结果（`/tmp/b6-batch-review/be-b2/boundary.log`） |
| B3 独占写盘 | ✅ 通过 | 注入写入两字节后 ENOSPC，检查目标和临时文件均无残留，恢复后可完整写入。已有文件在故障和正常独占重试后均保留原内容。见 `src/common/file_coordination.py:121–138`。探针与断言（`/tmp/b6-batch-review/be-b2/test_boundary.py`） · 结果（`/tmp/b6-batch-review/be-b2/boundary.log`） |
| B4 聊天 WATCH | ❌ 阻断 | 第 51 条可见。再发第 52 条后会话 API 显示 1 条未读，SQL 有 2 条。仓内回归覆盖立即读取（`tests/test_chat_messages.py:551`）。见上文阻断 1。两种时序（`/tmp/b6-batch-review/be-b2/boundary.log`） |
| B5 评价统计 TTL | ✅ 通过 | `src/services/review_service.py:126–140` 在同一事务内排入 HSET 和 EXPIRE。原 `ttl_case.py` 在 FakeRedis 的 Python 执行循环内、两条命令之间模拟客户端断连，仍显示无 TTL 的 HASH（`tests/conftest.py:162–179`）。另用真实 redis-py 编码业务调用，捕获一次发送的 MULTI、HSET、EXPIRE 3600、EXEC，并让补偿 DEL 持续失败。服务端收到 EXEC 后执行整组命令，客户端丢回执不能打断其中两条命令。仓内 `tests/test_review_service.py:345` 覆盖 EXEC 前失败和回执丢失两侧，分别断言无键或 TTL 3600。此结论依据事务协议和回归，未向留存 Redis 写测试键。原桩结果（`/tmp/b6-batch-review/be-b2/ttl-original.log`） · 真实客户端命令（`/tmp/b6-batch-review/be-b2/ttl_wire.log`） · 定向回归（`/tmp/b6-batch-review/be-b2/targeted.log`） |
| S1 变量表 | ⚠️ 建议 | 12/12 个历史键已列入 `docs/plan/00-项目规范.md:138–141`。第 140 行仍写支付超时 15 分钟、评价窗口 7 天，模板 `.env.example:88,92` 与 `src/config.py:243,247` 均为 30 分钟、30 天。建议同步规范默认值。键集和模板对照（`/tmp/b6-batch-review/be-b2/static.log`） |
| S2 桩签名及校验器 | ✅ 通过 | 以关键字 `find_one(filter=...)` 正确取到 ID 2。Redis 桩拒绝跨类型操作并记录 SET EX。用安装的 Chroma 接口核对 upsert、query、count、update 形参名及顺序，桩拒绝重复 ID 与非法多条件 where。本项核销限于原 B1 指明的操作和差异。独立断言（`/tmp/b6-batch-review/be-b2/static.py`） · 结果（`/tmp/b6-batch-review/be-b2/static.log`） |
| S3 全仓空白检查 | ✅ 通过 | 仓根执行 `git diff --check 015346d4..9df85462`，退出 0、输出为空。收尾核验（`/tmp/b6-batch-review/be-b2/closing.log`） |

## 原接缝 B1 的六项后端回执

| 编号 | 判定 | 复核结果 |
|---|---|---|
| B01 端到端时限 | ❌ 阻断 | 真实客户端两个独立慢依赖场景分别耗时 16.396、16.962 秒，超过 15 秒读取预算。见上文阻断 2。耗时（`/tmp/b6-batch-review/be-b2/deadlines.log`） |
| B02 Embedding 异常脱敏 | ✅ 通过 | 真实 SDK 异常类型的合成故障样本覆盖健康、搜索、画像及同步等消费端。摘要保留异常类别和必要状态，不回显上游响应正文。见 `src/common/embedding_client.py:36–40`、`src/services/system_service.py:40–44`、`tests/test_embedding_dual_mode.py:975`。定向回归（`/tmp/b6-batch-review/be-b2/targeted.log`） |
| B03 首页暖缓存下架 | ✅ 通过 | 命中时重新检查同校在售商品与卖家，撤证后首次普通读取不再展示已下架商品。见 `src/services/recommendation_service.py:174–184`、`tests/test_recommendation_service.py:714`。定向回归（`/tmp/b6-batch-review/be-b2/targeted.log`） |
| B05 评价分页缓存 | ✅ 通过 | 版本化键包含页码与页大小，按用户的失效前缀覆盖各尺寸。相同页码先小后大、先大后小均通过。见 `src/services/review_service.py:61–65,147–150,295`、`tests/test_review_service.py:381`。定向回归（`/tmp/b6-batch-review/be-b2/targeted.log`） |
| B07 管理操作降级 | ✅ 通过 | 封禁与撤证向成功回执传播 Redis 或 WS 清理失败，正常空集合及解封保留成功语义。见 `src/services/user_service.py:331–352,416–426`、`src/common/token_store.py:66–94`、`src/common/socketio.py:778–796`、`tests/test_admin_users.py:260,498`。定向回归（`/tmp/b6-batch-review/be-b2/targeted.log`） |
| B08 语义搜索结果数 | ✅ 通过 | 90 个候选先过滤，截取 60 个后计算总量并分页，LIKE 回退保留自身总量。见 `src/services/search_service.py:83–93,103–121`、`tests/test_search_service.py:597`。定向回归（`/tmp/b6-batch-review/be-b2/targeted.log`） |

## 范围、动态复跑与收尾

| 检查 | 判定 | 独立执行结果 |
|---|---|---|
| 修复提交范围 | ✅ 通过 | `git show --shortstat 97982d3a` 为 27 文件、933 行新增、355 行删除，逐路径均属后端实现与测试。该提交未修改前端、契约、依赖或环境文件。整个批次基线到 HEAD 的后端依赖清单、锁文件零差异，Git 未跟踪 .env。文件清单（`/tmp/b6-batch-review/be-b2/static.log`） |
| 分层与依赖方向 | ✅ 通过 | AST 扫描 src、scripts、migrations 和 main.py 共 79 文件。routes 导入 app、services 返回 Flask Response、model 导入项目模块、common 反向依赖、config 外直接读取环境变量等检查均零命中，唯一 SQLAlchemy 实例位于 `src/model.py:17`。扫描结果（`/tmp/b6-batch-review/be-b2/static.log`） |
| Ruff | ✅ 通过 | 指定 venv，`RUFF_CACHE_DIR=/tmp/b6-batch-review/be-b2/ruff ruff check src tests scripts main.py` 退出 0，输出 All checks passed。Ruff 日志（`/tmp/b6-batch-review/be-b2/ruff.log`） |
| 仓内 pytest | ✅ 通过 | 指定 venv 执行 `OPENPYXL_DEFUSEDXML=True UPLOAD_DIR=/tmp/b6-batch-review/be-b2/uploads TMPDIR=/tmp PYTHONDONTWRITEBYTECODE=1 python -m pytest -q --basetemp=/tmp/b6-batch-review/be-b2/pytest -p no:cacheprovider`，退出 0。**1478 passed in 401.05s**，0 failed、0 errors、0 skipped，日志中无 PyJWT 警告。专题定向测试 13 项通过；另附的审查者边界测试为 4 项通过、1 项失败，失败项即聊天 B4。全量（`/tmp/b6-batch-review/be-b2/pytest.log`） · 定向（`/tmp/b6-batch-review/be-b2/targeted.log`） · 独立边界测试（`/tmp/b6-batch-review/be-b2/boundary.log`） |
| 工作区与报告 | ✅ 通过 | 工作树 `git status --short` 输出为空，后端 `.env` MD5 为 `c7f2eb8256a42f112352e623fe1a6a80`。报告存放在 /tmp，文件末尾为一个换行。收尾记录（`/tmp/b6-batch-review/be-b2/closing.log`） |
