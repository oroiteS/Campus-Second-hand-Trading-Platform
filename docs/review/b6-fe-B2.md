# b6 第 6 步前端 B2 同源复审

**未达到 G2 前端准入，当前有 2 项阻断。** 原 B1-F1、B1-F2 的复现场景及历史建议 T2-S1 均已核销。本轮发现 1 项首页回归，接缝 B06 仍有 1 项业务码偏差。另有 1 项测试夹具建议。

复审日期 2026-11-26。分支 `integration/b6-release`，HEAD 为 `9df85462e28921237710c8545c5f4be83d40f23b`，全批基线为 `015346d4`。本报告沿用 B1 审查实例。源码路径中 `FE/` 为 `campus_frontend/`，`BE/` 为 `campus_backend/`。原始证据位于 `/tmp/b6-batch-review/fe-b2/`。

## 阻断

### B2-F1　当前推荐成功降级且结果为空时，首页漏报降级原因

在已认证学生首页重放当次 HTTP 200 的数据 `{items: [], degraded: true, degraded_reason: "本次画像存储不可用"}`，独立 React/jsdom 探针读到「本校暂无推荐商品，发布商品」，加载已结束、无错误，降级条为 null。后端 `BE/src/services/recommendation_service.py:60–61,110–117` 从同校在售商品中排除本人发布的记录，符合条件的商品可以为零，降级响应仍携带 true 和原因。前端任务卡 `docs/plan/frontend/06-演示与降级.md:11–14` 要求收到 true 时展示非阻塞提示。复现输出第 6 行（`/tmp/b6-batch-review/fe-b2/probe.log`）

本轮在 `FE/src/pages/home/HomePage.tsx:97,103` 增加了 `!isEmpty`，将当前响应的空结果一起屏蔽。最小修复为保留 loading、error 与 degraded 判断，移除对商品数量的限制。补测当次成功空结果有降级标记时同时显示空态和原因，普通成功空结果只显示空态。

### B2-F2　同一令牌重复登出，mock 错报 401/1001（接缝 B06）

独立探针以有效 mock 学生会话首次登出成功，保留同一令牌再次调用，得到 HTTP 401、code 1001。独立复跑后端 Flask 路由的对应两个测试，均通过。真实路由对同一条已注销令牌返回 **401/1003**，无令牌才返回 **401/1001**。契约区分见 `docs/api/openapi.yaml:49–51`，后端回调见 `BE/src/app.py:180–186`，同路径同令牌断言见 `BE/tests/test_auth.py:255–266,286–289`。本轮后端复跑使用隔离测试客户端及内存依赖。mock 读数第 7 行（`/tmp/b6-batch-review/fe-b2/probe.log`） · 后端复跑（`/tmp/b6-batch-review/fe-b2/logout-contract.log`）

`FE/src/api/mock/users.ts:73–82` 将缺令牌和已在黑名单合并为 1001，`FE/tests/b6-page-states.mjs:411–413,486–487` 将两种情况写成同一预期。最小修复为在已注销分支返回 401/1003 和「登录已注销，请重新登录」，保留游客的 401/1001，并为两种状态分别断言。

## 原审查项与接缝逐条回执

| 项目 | 结论 | 本轮独立证据 |
|---|---|---|
| B1-F1 首页重试期间显示旧原因 | ✅ 通过 | 用 B1 的 jsdom 页面夹具独立控制两次 Promise。原降级成功与普通换批待定时均有 1 张可见商品和旧原因。刷新失败后提示收起，重试时 busy=true、0 张商品、0 条降级提示，普通成功后恢复 1 张商品。新发现的成功空结果见 B2-F1。状态序列第 1–5 行（`/tmp/b6-batch-review/fe-b2/probe.log`） |
| B1-F2 管理开关触控 | ✅ 通过 | 本轮生产构建在 Chromium 151.0.7922.34 上实测。学校、分类各在 320、768、1024 CSS px 下检查按钮自身，6 次 `getBoundingClientRect()` 全为 **44×44**，视觉轨道高 24。每次按轨道上缘、下缘、按钮上缘、下缘四个坐标发送真实鼠标点击，共 24 次，均命中并依序完成停用、启用、停用、启用；HTTP 夹具收到相应状态更新。两页各有 1 个具名 switch，tabIndex=0，焦点可到按钮，无嵌套聚焦控件。定位 `FE/src/pages/admin/SchoolManagePage.tsx:125`、`CategoryManagePage.tsx:90`、`admin.css:13–46`。Chromium 全部读数（`/tmp/b6-batch-review/fe-b2/chromium.log`） |
| T2-S1 管理端原因优先 | ✅ 通过 | `FE/tests/b6-page-states.mjs:376–395` 现在持久化验证撤证场景的服务端自定义原因，比较提示正文完全相等；同一挂载还验证缺省原因、普通成功清除旧提示。脚本 exit 0。测试原始输出（`/tmp/b6-batch-review/fe-b2/b6-page-states.log`） |
| seam-B01 慢响应前端预算 | ✅ 通过（前端） | 推荐、搜索、健康分别在 `FE/src/api/recommendations.ts:17`、`products.ts:106`、`system.ts:15` 显式使用 `config.ts:16` 的 15 秒预算；普通请求仍为 `http.ts:103–106` 的 10 秒。将三个实际客户端入口编入独立浏览器探针，由本机 HTTP 夹具同时延迟 11 秒返回各自的契约降级体，Chromium 均约 11.005 秒成功读回。此实测验证浏览器传输与客户端截止时间。慢响应读数（`/tmp/b6-batch-review/fe-b2/slow.log`） |
| seam-B04 分页 | ✅ 通过 | `FE/src/api/mock/paginate.ts:8–37` 在切片前校验 page/page_size，越界末页保留请求页；管理列表复用同一实现。对照 `BE/src/common/pagination.py:27–43,55–66`。仓内 `FE/tests/b6-page-states.mjs:433–460` 对搜索、会话列表、历史、评价覆盖合法末页、越界空页及非法页码/页大小。 |
| seam-B06 身份、错误与时间 | ❌ 阻断 B2-F2 | 已通过未认证 active 管理员浏览、聊天能力限制、非法搜索与已读 ID、自聊/对方不可用、跨校评价、健康时间 +08:00 及游客登出等用例。定位 `FE/src/api/mock/users.ts:133–149,189–195`、`system.ts:14–17`、`FE/tests/b6-page-states.mjs:462–468,489–500`。重复登出仍与契约分叉。 |
| seam-B08 搜索正常路径上限 | ✅ 通过 | `FE/src/api/mock/products.ts:830–856` 在精筛后将普通路径限定为 60 件，再做分页。LIKE 独立分页。仓内 `FE/tests/b6-page-states.mjs:469–484` 用 65 件匹配结果验证正常 total=60、pages=3 及末页实际 ID 顺序，降级 total=65。 |
| seam-B07 管理降级消费端 | ✅ 通过（前端） | `FE/src/pages/admin/UserManagePage.tsx:30–40,58` 按响应处理可选降级字段，原因兜底、自定义原因优先和普通成功恢复的组件断言均通过。服务端故障传播由跨端审查另行判定。 |

## 全量复跑与收尾

| 项目 | 结论 | 结果 |
|---|---|---|
| 修复范围与依赖 | ✅ 通过 | `git show --name-only 9df85462` 为 16 项，全部在前端目录，含 15 个生产文件和 1 个测试文件。对全批基线核对 package.json、pnpm-lock.yaml、OpenAPI、生成类型，均无差异。16 文件清单（`/tmp/b6-batch-review/fe-b2/scope.txt`） |
| OpenAPI 重生成 | ✅ 通过 | 从当前 int6 契约独立生成 types.ts，`diff -u` exit 0、0 字节。两份 SHA-256 均为 `2de5cf1cb020a6567668e7d995aefe9d180e2355f940c76c35583f6240cdedf0`。生成日志（`/tmp/b6-batch-review/fe-b2/openapi.log`） |
| 调试遗留与 lint | ✅ 通过 | `campus_frontend/src` 全量扫描 debugger、console.log、TODO、FIXME、XXX、HACK，0 命中。`pnpm lint src` exit 0，0 errors / 0 warnings；`pnpm lint` exit 0，0 errors / 2 warnings，均为 `tests/b5-order-privacy.mjs:333–334` 的既有精度警告。源码 lint（`/tmp/b6-batch-review/fe-b2/lint-src.log`） · 全量 lint（`/tmp/b6-batch-review/fe-b2/lint.log`） |
| 生产构建与产物 | ✅ 通过 | 使用新导出的当前前端文件与本机已有依赖的临时副本，原脚本 `pnpm build --outDir /tmp/b6-batch-review/fe-b2/dist --emptyOutDir` exit 0。141 个文件、0 个 .map，内联 sourcemap、本机绝对路径、VITE_PROXY_TARGET 名称、配置值及默认代理地址均 0 命中。StatsPage 既有体积提示为 1,467.03 kB。构建日志（`/tmp/b6-batch-review/fe-b2/build.log`） · 产物扫描（`/tmp/b6-batch-review/fe-b2/bundle.json`） |
| 全部 8 份测试 | ✅ 通过 | 在 int6 前端目录分别执行 `node tests/<脚本>.mjs`，跳过预加载器。b5-admin-school-search、b5-chat-capability、b5-error-mapping、b5-mock-contract、b5-order-checkout、b5-order-privacy、b5-text-roundtrip、b6-page-states 逐份 exit 0，合计 8/8。逐份退出码（`/tmp/b6-batch-review/fe-b2/test-exits.tsv`） |
| 全仓空白与工作树 | ✅ 通过 | `git -C .worktree/int6 diff --check 015346d4..9df85462` exit 0，B1 的 R2 文档末尾空行已清。收尾 `git status --short` 输出 0 字节，前端 .env 的 MD5 审查前后均为 `fd13a5e4732bfaa8988b1b92b273f2dd`。报告保留单个终止换行。全仓检查（`/tmp/b6-batch-review/fe-b2/diff-check.log`） · 收尾校验（`/tmp/b6-batch-review/fe-b2/env-final.md5`） |

**⚠️ 建议 B2-S1。** `FE/tests/b6-page-states.mjs:402–408` 给三个接口统一注入 `{degraded:true}`。其中健康接口在契约中使用 `data.status="degraded"`，还包含 services、embedding 和 checked_at。可让仓内预算测试按各自响应结构造数，保留 timeout 断言。本轮独立慢响应验证已使用对应的健康结构。
