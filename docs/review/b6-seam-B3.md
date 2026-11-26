# b6 第 6 步接缝 B3 同源复审

**G2 接缝准入未通过。** 在 `integration/b6-release@c6480a84`，B02 与 B10 已核销，B01 与 B06 仍阻断。两项剩余问题分别是暖缓存首页在串行慢响应下超出 15 秒，以及同一令牌在两个 mock 实例中可重复登出成功。

基线为 `main@015346d4`。本轮核对了 `2a74f105`、`baa02b21`、`c6480a84` 三项提交。所有测试均在指定 HEAD 的临时源码副本中运行。回环 HTTP 桩使用随机端口，关系数据使用内存 SQLite，其余存储使用测试桩。未访问 Docker、8010 或真实四库。下文 `BE/`、`FE/` 分别指 `campus_backend/src/`、`campus_frontend/src/`。

## B01 ❌ 阻断 · 单个依赖有硬截止，暖缓存首页仍可超过 15 秒

三处前端读请求均配置 15 秒。后端使用单调时钟计时，在独立线程执行阻塞调用，截止后异步清理客户端。Chroma 建连及获取集合共用 3 秒，count、query 每次各有 3 秒。Embedding 的探活和交互搜索按端点各限 3 秒，关闭 SDK 重试。健康接口并行启动四库及 Embedding 探针，auto 给两次端点尝试预留 6.5 秒。定位 `FE/api/config.ts:16`、`FE/api/system.ts:15`、`FE/api/recommendations.ts:14–18`、`FE/api/products.ts:102–107`、`BE/common/deadline.py:33–57`、`BE/common/chroma_client.py:16,98–136,161–172`、`BE/common/embedding_client.py:28–32,107–134,178–188,213–226`、`BE/services/system_service.py:279–309`。

独立复跑仓内探针，以下均从 Flask 测试客户端发起请求开始计时，到收到降级响应为止。各次 HTTP 状态均为 200，健康返回 status=degraded，推荐和搜索返回 degraded=true。

| 上游情形 | 健康 | 首页推荐 | 搜索 |
|---|---:|---:|---:|
| Chroma 首包推迟 16 秒，分别覆盖 identity、heartbeat、count、query | 3.003–3.011 秒 | 3.008 / 3.032 秒 | 3.036 秒 |
| Embedding 每片间隔 2.05 秒，auto 依次尝试云端、本地 | 6.017 秒 | 6.012 秒 | 6.017 秒 |
| Embedding 同样慢滴，仅本地 | 3.011 秒 | — | — |

五项健康探针同时阻塞时，健康接口在 3.510 秒返回，各依赖均为 down。原始用例见 `campus_backend/tests/test_dependency_deadlines.py:71–129,132–181,184–208`。

**端到端反例。** 对已有 Redis 首页缓存、已有本地模型画像、应用进程尚未建立 Chroma 集合连接的用户，调用正常首页 GET。画像库桩 1.8 秒读成功，云端探活在 3 秒截止，本地探活在 2.6 秒成功，Chroma 取集合在 2.6 秒成功、count 在 2.7 秒成功，随后 query 遇到 16 秒慢响应并触发 3 秒截止。复跑使用真实 Embedding 与 Chroma SDK 连接回环桩。首页在 **15.794 秒**才返回 HTTP 200、degraded=true，超出前端预算 **0.794 秒**。这条路径先探活、再 count、再按画像 query，后续调用各自重新取得完整时限。核销需让这些阶段消耗同一份请求剩余预算，并为随机推荐与响应返回留出时间。定位 `BE/services/recommendation_service.py:93–106,120–128,135–145,149–169,188–192`、`BE/common/chroma_client.py:108–113,118–136`。

## B02 ✅ 通过 · 双故障日志已脱敏

独立复跑在向量同步抛出带哨兵的 SDK 异常后令 Redis 回队失败。用例确认第二个异常仍关联原 SDK 异常，回队层与线程最外层日志均只记录 ConnectionError，全部日志记录的 exc_info 为空，哨兵未进入输出。补偿线程已通过 _run_round 收口，全模块无 logger.exception。定位 `BE/services/vector_retry_worker.py:53–58,105–117,128–141`、`BE/common/embedding_client.py:37–41`、`campus_backend/tests/test_vector_retry_worker.py:18–49`。

## B06 ❌ 阻断 · 单实例重复登出已修复，两个实例仍能对同一令牌各成功一次

**已通过的分支。** 游客返回 401/1001。同一 mock 实例内第一次有效登出成功，第二次返回 401/1003，文案「登录已注销，请重新登录」与真实后端相同。前端脚本与后端路由用例均已独立运行。定位 `FE/api/mock/auth.ts:315–323`、`FE/api/mock/users.ts:79–93`、`campus_backend/tests/test_auth.py:254–266,286–288`、`campus_frontend/tests/b6-page-states.mjs:436–445,516–519`。

**剩余行为在仓内前端测试中已出现。** 测试第 441–445 行登录并把同一枚令牌恢复到第二个模块实例，断言第二个实例登出返回空对象。第 516 行原实例仍对这枚令牌登出，再次返回空对象；第 517 行才在原实例自己的下次调用收到 1003。本轮前端脚本通过。原因是每个实例自有内存黑名单，初始化仅恢复令牌归属，登出也仅在本实例记录注销。契约要求正常登出后将 jti 拉黑至过期，真实服务端对该令牌的第二次请求返回 401/1003。定位 `FE/api/mock/users.ts:30–41,80–93`、`docs/api/openapi.yaml:49–51,485–492`、`BE/common/auth.py:171–179`、`BE/app.py:180–186`。核销应覆盖这条已经支持的持久化会话恢复路径。

**B2 文案订正。** B2 第 23 行把错误码表中的「令牌缺失或无效」写成了真实游客响应。B3 从真实 Flask 路由回读得到「未登录或令牌无效，请重新登录」，与后端默认文案一致。当前 mock 和前端断言使用「未登录或令牌无效」，少了「，请重新登录」。定位 `BE/common/errors.py:15–17`、`BE/common/responses.py:26–32`、`FE/api/mock/users.ts:82–86`、`campus_frontend/tests/b6-page-states.mjs:436–440`。

## B10 ✅ 通过 · 三个数据库字段的类型、默认值和值域一致

| 字段 | 本次核对结果 |
|---|---|
| users.token_version | MySQL INT，非空，默认 0。ORM 为 db.Integer，迁移为 sa.Integer。 |
| users.school_history_state | VARCHAR(16)，非空，默认 never_approved，三态为 never_approved / known / unknown。 |
| images.preview_state | VARCHAR(16)，非空，默认 unknown，三态为 unused / consumed / unknown。 |

文档定位为 `docs/数据库表结构.md:68–69,94`，ORM 定位为 `BE/model.py:223–226,276–285`，迁移定位为 `campus_backend/migrations/versions/d5f1a2b3c4e5_b5_admin_domain_tables.py:12–20,103–113,140–146`。

## 契约与收尾

- ✅ 三份冻结契约 `docs/api/openapi.yaml`、`docs/api/websocket-事件.md`、`docs/api/CHANGELOG.md` 相对 `015346d4` 的 Git diff 为空，退出码 0。
- ✅ 仓内慢依赖、补偿哨兵及真实登出定向测试共 12 项通过，前端页面状态脚本退出 0。另有 1 项临时组合探针成功复现 B01，判定依据为计时已越过 15 秒。
- ✅ `git -C .worktree/int6 status --short` 无输出，`git diff --check 015346d4..c6480a84` 退出 0。报告以单个 LF 结尾。

本轮证据目录为 `/tmp/b6-batch-review/seam/b3-Qgo5Qg0z/`。逐请求计时和真实登出响应在 `backend.log`，前端运行回执在 `frontend.log`，暖缓存组合探针和回执在 `campus_backend/tests/test_review_composed.py` 与 `composed.log`。
