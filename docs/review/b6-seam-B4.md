# b6 第 6 步接缝 B4 同源复审

**✅ 0 阻断，满足 G2 接缝准入。** 在 `integration/b6-release@9b6e53ce` 上，B3 遗留的 B01 与 B06 均已核销。审查基线为 `main@015346d4`，对应修复提交为后端 `60e31407` 和前端 `9b6e53ce`。

## B01 ✅ 通过 · 暖缓存首页和搜索共享 10 秒依赖预算

复用 B3 原始组合探针，在当前 HEAD 的临时副本中分别对两个接口各跑两轮。保留 B3 的六步延迟配置：Mongo 画像读取 1.8 秒、云端 Embedding 阻塞至单步 3 秒截止、本地 Embedding 2.6 秒、Chroma 取集合 2.6 秒、count 2.7 秒、query 等待 16 秒。使用真实 SDK 连接随机回环端口的慢响应桩，并从 Flask 测试客户端发出请求起计时，直至读取响应。

| 接口 | 第一次 | 第二次 | 实际截止位置及响应 |
|---|---:|---:|---|
| 暖缓存首页 `GET /api/recommendations/home` | 10.032 秒 | 10.026 秒 | Mongo、云端、本地依次执行，Chroma 取集合耗尽剩余预算，后续 count 和 query 均未发出。两次均为 HTTP 200、code=0、degraded=true，返回非空随机商品列表。 |
| 搜索 `GET /api/products/search` | 10.011 秒 | 10.015 秒 | 搜索经云端、本地及 Chroma 取集合进入 query，以剩余预算截断 query。两次均为 HTTP 200、code=0、degraded=true，返回非空标题匹配列表。搜索路径本身不读 Mongo 画像、不调用 count。 |

四次响应均早于前端 15 秒超时。B3 同一首页反例耗时 15.794 秒，本轮首页最慢 10.032 秒。仓内的组合预算回归也独立通过，暖缓存首页耗时 10.012 秒。源码中首页与搜索分别在服务入口建立 10 秒绝对截止，每次受限依赖调用取单步时限与剩余时间的较小值。定位 `campus_backend/src/common/deadline.py:13–38,82–91`、`campus_backend/src/common/embedding_client.py:107–130`、`campus_backend/src/common/chroma_client.py:108–113,118–136`、`campus_backend/src/services/recommendation_service.py:94–100,122–130,151–170,190–195`、`campus_backend/src/services/search_service.py:75–89,117–137`、`campus_frontend/src/api/config.ts:16`、`campus_frontend/src/api/recommendations.ts:17`、`campus_frontend/src/api/products.ts:106`。

## B06 ✅ 通过 · 两个 mock 实例共享注销结果，提示与后端逐字一致

独立执行 `node tests/b6-page-states.mjs`，退出码 0。第二个实例从共享存储恢复同一令牌后成功登出，原实例持该令牌再次登出、调用 `mockGetMe`，两者均返回 **401/1003「登录已注销，请重新登录」**。游客及无效令牌登出均返回 **401/1001「未登录或令牌无效，请重新登录」**。两类错误的 data 均为 null。真实后端 TestLogout 用例复跑通过，路由实际回执的 HTTP 状态、业务码和文案与上述结果一致。

注销时同步写入同源 localStorage，鉴权时重新读取，原实例下一次请求即可识别。定位 `campus_frontend/src/api/mock/users.ts:30–72,114–127,182–188,263–272`、`campus_frontend/src/api/mock/auth.ts:315–323`、`campus_frontend/tests/b6-page-states.mjs:436–448`、`campus_backend/src/common/errors.py:15–17`、`campus_backend/src/app.py:176–186`、`campus_backend/tests/test_auth.py:254–266,286–288`。

## 冻结与收尾

- ✅ `docs/api/openapi.yaml`、`docs/api/websocket-事件.md`、`docs/api/CHANGELOG.md` 相对 `015346d4` 的差异均为空，`git diff --exit-code` 返回 0。
- ✅ `git -C .worktree/int6 status --short` 无输出，`git -C .worktree/int6 diff --check 015346d4..9b6e53ce` 返回 0。报告末尾为单个 LF。
- ✅ 后端定向运行共 9 项通过，前端页面状态脚本通过。临时源码副本使用内存 SQLite、存储桩与回环 HTTP 桩。独立探针和原始回执保存在 `/tmp/b6-batch-review/seam/b4-D0m699tD/campus_backend/tests/test_review_composed.py`、`/tmp/b6-batch-review/seam/b4-D0m699tD/backend.log` 和 `/tmp/b6-batch-review/seam/b4-D0m699tD/frontend.log`。
