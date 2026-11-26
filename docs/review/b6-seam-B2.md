# b6 第 6 步接缝 B2 同源复审

**❌ G2 接缝准入未通过。** 原 13 项阻断中 9 项核销，B01、B02、B06、B10 共 4 项仍阻断。原建议 S01 已核销。本轮抽核未另列新的独立阻断。零阻断门槛见 `docs/plan/00-项目规范.md:561,590–599`。

审查对象为 `integration/b6-release@9df85462`，基线为 `main@015346d4`。以 `docs/review/b6-seam-B1.md:11–27` 为核销依据，核对修复提交 `15cae36b`、`e78947a5`、`97982d3a`、`9df85462`。下文路径相对 `.worktree/int6/`，`BE/` 指 `campus_backend/src/`，`FE/` 指 `campus_frontend/src/`，`BT/` 指 `campus_backend/tests/`，`FT/` 指 `campus_frontend/tests/`。

## 仍阻断的四项

### B01 ❌ 阻断 · 首页、搜索和健康读请求的总耗时仍可超过 15 秒

三处前端请求均已用 15 秒。Embedding 探活和搜索单次请求均为 3 秒，交互搜索关闭重试，auto 最多尝试云端及本地两个端点。首页仍同步等待 Chroma 的 count 或 query，搜索等待 query 返回才有机会降至 LIKE。健康接口顺序等待各探针。所用 chromadb-client 1.5.9 的同步 HTTP 客户端显式设置 `timeout=None`，identity、count 和 query 调用没有覆盖该设置。健康代码第 91 行所述「默认 5s」与安装版本的实现不符。定位 `FE/api/config.ts:16`、`FE/api/recommendations.ts:14–18`、`FE/api/products.ts:102–107`、`FE/api/system.ts:15`、`BE/common/embedding_client.py:27–31,116–123,162–172,198–202`、`BE/common/chroma_client.py:29–43,54–61`、`BE/services/recommendation_service.py:101–106,120–128,149–169`、`BE/services/search_service.py:74–93,128–135`、`BE/services/system_service.py:89–97,349–359`。依赖定位为主仓 `campus_backend/.venv/lib/python3.12/site-packages/chromadb/api/fastapi.py:86–92,119–131,225–226,491–508,731–769`。

**离线观测。** 在 Flask 应用上下文中向生产 `check_health` 注入四个立即返回的探针和单个延迟 15.2 秒才返回 down 的 Chroma 探针。服务层到 **15.210 秒**才返回 `status=degraded`。这是隔离的服务层计时，没有连接真实 Chroma。现有前端测试的 adapter 立即返回 200，后端测试只验证传入的 3 秒参数。核销需给真实读链路设置可执行的剩余时间预算，并为随机列表、LIKE 或健康回执留出返回时间。定位 `BT/test_embedding_dual_mode.py:999–1032`、`FT/b6-page-states.mjs:402–409`。

### B02 ❌ 阻断 · 向量补偿线程仍可记录原始 Embedding 异常链

健康、推荐探活、搜索、画像补算及向量同步或重建的主路径已改用异常类型和合法 HTTP 状态码。带虚构敏感标记的既有回归覆盖了这些入口并通过。定位 `BE/common/embedding_client.py:36–40,140–145,165–172,198–206`、`BE/services/system_service.py:40–42,211–227`、`BE/services/search_service.py:132–135`、`BE/services/behavior_service.py:129–134`、`BE/services/vector_service.py:154–162,188–192,234–238`、`BT/test_embedding_dual_mode.py:975–995,1018–1044`。

**剩余路径由源码确认。** 默认启用的向量补偿线程调用严格版 `attempt_sync`，可以收到原始 SDK 异常。在处理这一异常的 `except` 内，如 Redis 回队写入也失败，Python 会把第一个异常保存在第二个异常的上下文中。线程最外层的 `logger.exception` 会输出整条 traceback，包括原始 SDK 异常文本。核销需让线程终端日志也只输出允许的摘要，并覆盖双故障时的日志回执。本轮未观察到真实凭据泄露。定位 `BE/app.py:88–98`、`BE/services/vector_service.py:119–125`、`BE/services/vector_retry_worker.py:43–53,100–111,125–131`。

### B06 ❌ 阻断 · 重复登出的 HTTP 状态已修正，业务码和文案仍不一致

游客和重复登出在 mock 中均返回 `401 / 1001 / 未登录或令牌无效`。真实后端对游客返回 `401 / 1001 / 令牌缺失或无效`，对已登出令牌返回 `401 / 1003 / 登录已注销，请重新登录`。mock 内其他需要会话的路径也明确区分 1003。前端断言把游客与重复登出绑定到同一预期对象，真实后端测试则分别断言 1001、1003，两套测试均通过。核销需分别对齐两种结果及对应断言。定位 `docs/api/openapi.yaml:49–51,480–513`、`BE/app.py:176–186`、`BE/common/auth.py:171–179`、`BE/routes/auth.py:75–86`、`FE/api/mock/auth.ts:319–323`、`FE/api/mock/users.ts:72–84,105–108,138–144`、`FT/b6-page-states.mjs:411–415,486–487`、`BT/test_auth.py:254–266,286–288`。

其余子项已核销。搜索非法 q、自聊、不可用同伴、非法已读 ID 和跨校评价等分支补有 422/404/409。verified 门禁允许 active admin，健康 mock 的 checked_at 使用固定 +08:00。定位 `FE/api/mock/products.ts:821–827`、`FE/api/mock/conversations.ts:159–164,399–405,452–456`、`FE/api/mock/users.ts:134–148,189–195,553–565`、`FE/api/mock/system.ts:12–17`、`BE/common/auth.py:87–100`、`FT/b6-page-states.mjs:461–467,489–503`。

### B10 ❌ 阻断 · 数据库文档中三个新增字段定义仍有误

| 字段 | 文档 | ORM 与实际迁移定义 |
|---|---|---|
| `users.token_version` | BIGINT | Integer，MySQL INT，默认 0 |
| `users.school_history_state` | 默认 known，只列 known / unknown | 默认 never_approved，值域为 never_approved / known / unknown |
| `images.preview_state` | 默认 active，值域 active / disabled | 默认 unknown，值域为 unused / consumed / unknown |

直接依据为 `docs/数据库表结构.md:68–70,93–94`、`BE/model.py:223–226,276–287`、`campus_backend/migrations/versions/d5f1a2b3c4e5_b5_admin_domain_tables.py:12–20,103–122,140–146`。修订上述三行的类型、默认值和值域即可再核。

其余子项已核销。静态提取迁移 upgrade 的建表名，与文档 17 个业务表标题集合完全相同，另列版本表，共 18 表。`last_approved_school_id` 的外键、图片用途 image_message、Chroma 的 model、仅封禁递增 token_version，以及 Redis recent 的事务写入、meta 的散列更新后续期、评价 stats 的 3600 秒事务写入均有对应。定位 `docs/数据库表结构.md:10–13,70,93,307–318,382–398`、`BE/services/vector_service.py:128–150`、`BE/services/user_service.py:320–327,396–412`、`BE/services/conversation_service.py:925–935`、`BE/services/review_service.py:48–49,125–137`。

## 已核销的九项阻断与一项建议

| 编号 | 核销依据 |
|---|---|
| B03 ✅ 通过 | 暖缓存命中后批量回读同校、在售的商品，并排除本人商品。任何缓存 ID 失效就重算。用例先预热 40 件，再经管理端撤证，验证下一次普通请求中的撤证商品交集为空、缓存已更新。见 `BE/services/recommendation_service.py:174–185`、`BE/services/product_service.py:1132–1152`、`BT/test_recommendation_service.py:714–736`。 |
| B04 ✅ 通过 | 共享分页默认 1/20，非法整数、下界和每页 100 上限返回 422/9001 并标出字段。合法越界保留请求页和实际 pages，items 为空。商品、搜索、订单、收藏、会话、消息、评价及四个管理列表均调用共享函数。见 `BE/common/pagination.py:27–43,55–70`、`FE/api/mock/paginate.ts:4–38`、`FE/api/mock/products.ts:628,806,852`、`FE/api/mock/orders.ts:637`、`FE/api/mock/favorites.ts:89`、`FE/api/mock/conversations.ts:379,440`、`FE/api/mock/users.ts:565`、`FE/api/mock/admin.ts:88,131,172,531`、`FT/b6-page-states.mjs:433–459`。 |
| B05 ✅ 通过 | 评价列表读写键含用户、page、page_size，已有无尺寸键不会被命中。写评价后按该用户的 page:* 清理所有尺寸。用例覆盖 1→20 和 20→1，两种顺序均检查条数和两键清除。见 `BE/services/review_service.py:61–70,146–153,295–305,324–328`、`BT/test_review_service.py:380–413`。 |
| B07 ✅ 通过 | 封禁事务提交后分别读取 Redis 黑名单更新与 WS 断开的失败标记。撤证读取 WS 清理结果。真实调用抛错回传 degraded 与原因，正常、空 SID 和解封保留普通成功。页面读取同名字段。见 `BE/common/token_store.py:72–95`、`BE/common/socketio.py:766–796`、`BE/services/user_service.py:327–352,412–426`、`FE/pages/admin/UserManagePage.tsx:30–45,58`、`BT/test_admin_users.py:260–275,498–537`。 |
| B08 ✅ 通过 | 真实搜索从 90 个候选回读、按业务精筛、截前 60，再计算分页。前端 mock 顺序相同。LIKE 单独查询全部匹配项，后端用例保留至少 62 条，前端用例保留 65 条。见 `docs/api/openapi.yaml:1441–1451`、`BE/services/search_service.py:20–22,74–93,116–135`、`FE/api/mock/products.ts:832–852`、`BT/test_search_service.py:597–620`、`FT/b6-page-states.mjs:469–484`。 |
| B09 ✅ 通过 | README 的默认前端及健康代理入口均为 127.0.0.1:5180，符合 Vite 的固定端口。Node 范围与 vite@8.3.4 一致。见 `README.md:31,105–110`、`campus_frontend/vite.config.ts:100–105`、`campus_frontend/pnpm-lock.yaml:1669–1674`。 |
| B11 ✅ 通过 | 自测先切到侧车目录，随后用主解释器运行 test_server.py，启动命令和 FAQ 也指向同一解释器。本机检查该路径可执行。见 `tools/local_embedding/README.md:12,24,35,257–262,312–316`、`README.md:73–79`。 |
| B12 ✅ 通过 | 第 5 步在首次播种后点 2–3 件未浏览的本校他人商品，再点「换一批」。第 6 步说明 24 小时去重窗口，并再次强刷。点击处理传 refresh=true，后端绕过暖缓存。见 `README.md:146–147`、`FE/pages/home/HomePage.tsx:58–65,149–157`、`BE/services/recommendation_service.py:188–192`、`BE/services/behavior_service.py:230–250`。 |
| B13 ✅ 通过 | R1/R2/R3 仓内相对链接出现数分别为 1/1/2，全部可解析。三份归档的临时绝对路径分别出现 174/44/34 次，本机逐一核对均存在。R3 已区分配置 local 和回执 mode=null、status=down，与原始 JSON 相符。见 `docs/review/b6-联调-R1.md:155–165`、`docs/review/b6-联调-R2.md:36–41`、`docs/review/b6-联调-R3.md:3,13–17`、`/tmp/b6-int6-r3/http503.json:8–12`。 |
| S01 ✅ 通过 | 首播总耗时/向量耗时从 47.646/41.184 秒取两位小数为 47.65/41.18，重播 44.052/40.581 秒为 44.05/40.58。与 README 四个值逐一相符。见 `README.md:93–96`、`docs/review/b6-联调-R1.md:27–34`。 |

## 冻结、回归与洁净核验

- **✅ 契约冻结。** `git diff --exit-code 015346d4 9df85462 -- docs/api/openapi.yaml docs/api/websocket-事件.md docs/api/CHANGELOG.md` 返回 0。OpenAPI 0.6.0 与 WebSocket v0.3.0 的版本定位为 `docs/api/openapi.yaml:14`、`docs/api/websocket-事件.md:3`、`docs/api/CHANGELOG.md:21,30`。
- **✅ 生成类型。** 使用本地 openapi-typescript 7.13.0 从本次 HEAD 的 OpenAPI 生成临时 types.ts，与 `campus_frontend/src/api/types.ts` 逐字节相同。SHA-256 为 `2de5cf1cb020a6567668e7d995aefe9d180e2355f940c76c35583f6240cdedf0`。生成入口见 `campus_frontend/package.json:11`。
- **✅ 离线回归执行。** 在 HEAD 的临时源代码副本中，推荐、Embedding 双模、搜索、评价和管理用户五个测试文件共 184 项通过，另运行 TestLogout 的 3 项，全部通过。前端 `node tests/b6-page-states.mjs` 返回 0。后端使用内存 SQLite 和依赖桩，前端使用模拟 adapter；未启动 Docker、8010 或连接真实四库。B01 的慢探针、B02 的静态异常链及 B06 的前后端相异断言分别记录于上文。运行记录在 `/tmp/b6-batch-review/seam/b2-AD97nYYg/` 下的 `pytest.log`、`logout.log`、`frontend.log`、`delayed-health.log` 和 `links-schema.log`。
- **✅ 工作树与文件格式。** `git -C .worktree/int6 status --short` 输出为空，`git -C .worktree/int6 diff --check 015346d4..9df85462` 返回 0。报告仅以一个 LF 结尾，审查产物均在指定临时目录。
