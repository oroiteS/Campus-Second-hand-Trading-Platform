# b6 第 6 步前端 B3 同源复审

**0 项阻断，满足 G2 前端准入。** B2-F1、B2-F2 两项阻断及 B2-S1 建议均已核销。审查日期为 2026-11-26，分支为 `integration/b6-release`，被审 HEAD 为 `c6480a84`，批次基线为 `015346d4`。

## B2 残余项核销

| 项目 | 结论 | 复核证据 |
|---|---|---|
| B2-F1 首页空结果与降级提示 | ✅ 通过 | 独立 React/jsdom 探针经 HTTP 测试适配器注入当前响应。降级空数组同时呈现“本校暂无推荐商品”和服务端传入的完整原因。普通空数组，以及明确传 false 同时带有原因的空数组，均只呈现空态。商品数在三个用例中均为 0。见 `campus_frontend/src/pages/home/HomePage.tsx:103–108,162–166`。探针读数第 6–8 行（`/tmp/b6-batch-review/fe-b3/probe.log:6`） |
| B1-F1 连带回归 | ✅ 通过 | 探针控制刷新、重试两个 Promise。普通换批待定时仍显示当前商品和对应原因，刷新失败后提示消失。重试待定时骨架屏出现、商品数为 0、降级条为空，整个页面也无旧原因。普通成功返回后恢复 1 张商品卡。状态序列第 1–5 行（`/tmp/b6-batch-review/fe-b3/probe.log:1`） |
| B2-F2 重复登出 | ✅ 通过 | 直接调用 mock，游客得到 401/1001、data 为 null，有效会话首次登出得到空对象，保留同一令牌再次调用得到 401/1003、data 为 null，文案为“登录已注销，请重新登录”。另以 Flask 测试客户端观察同一路由，三种场景的状态与数据形态匹配，1003 文案逐字相同。定位为 `campus_frontend/src/api/mock/users.ts:79–93`、`campus_backend/src/app.py:180–186`、`docs/api/openapi.yaml:49–51,480–513`。mock 探针（`/tmp/b6-batch-review/fe-b3/probe.log:9`） · Flask 路由响应与测试结果（`/tmp/b6-batch-review/fe-b3/logout-observe.log`） |
| B2-S1 健康预算夹具 | ✅ 通过 | `campus_frontend/tests/b6-page-states.mjs:409–434` 的健康响应含 status、带时区的 checked_at、四种 services 和 embedding。每种服务含 status、latency_ms、error，embedding 含 mode、model、dim、status，符合 `docs/api/openapi.yaml:7450–7542`。推荐、搜索、健康三个实际客户端入口逐请求断言 timeout 为 15000 ms，健康返回值与完整夹具做深比较。页面状态脚本输出（`/tmp/b6-batch-review/fe-b3/b6-page-states.log`） |

**文案观察。** 游客登出的 mock 文案为“未登录或令牌无效”，Flask 文案为“未登录或令牌无效，请重新登录”。OpenAPI 对 1001 规定了缺失或无效令牌的语义和 401 状态，对 1003 另行明确指定文案。本次以该契约为准，游客文案差异列为观察。见 `docs/api/openapi.yaml:49–51,6554–6563`、`campus_backend/src/common/errors.py:15–17`。双端实测对照（`/tmp/b6-batch-review/fe-b3/logout-observe.log`）

## 静态检查、构建与测试

| 检查 | 结论 | 实测结果 |
|---|---|---|
| 修复范围 | ✅ 通过 | `git show --name-only c6480a84` 恰有 4 个前端文件，分别为 HomePage.tsx、mock/auth.ts、mock/users.ts、b6-page-states.mjs。提交清单（`/tmp/b6-batch-review/fe-b3/scope.txt`） |
| 类型生成 | ✅ 通过 | 从本次工作树的 OpenAPI 以 openapi-typescript 7.13.0 独立生成 types.ts，与仓内版本执行 diff -u，退出 0、输出 0 字节。两份 SHA-256 均为 `2de5cf1cb020a6567668e7d995aefe9d180e2355f940c76c35583f6240cdedf0`。生成日志（`/tmp/b6-batch-review/fe-b3/openapi.log`） |
| lint | ✅ 通过 | `pnpm lint src` 退出 0，0 errors / 0 warnings。`pnpm lint` 退出 0，0 errors / 2 warnings，均为既有 `tests/b5-order-privacy.mjs:333–334` 数字字面量精度告警。源码 lint（`/tmp/b6-batch-review/fe-b3/lint-src.log`） · 全量 lint（`/tmp/b6-batch-review/fe-b3/lint.log`） |
| 生产构建与产物 | ✅ 通过 | 使用当前前端和已有依赖的临时副本，执行 `pnpm build --outDir /tmp/b6-batch-review/fe-b3/dist --emptyOutDir`，退出 0。扫描全部 141 个文件，.map、内联 sourcemap、本机路径、代理变量名、配置代理值及默认代理地址均为 0 命中。StatsPage 仍有既有的 1,467.03 kB 分块体积提示。构建日志（`/tmp/b6-batch-review/fe-b3/build.log`） · 产物扫描（`/tmp/b6-batch-review/fe-b3/bundle.json`） |
| Node/jsdom 全量测试 | ✅ 通过 | 在 int6 前端逐份运行 `node tests/<脚本>.mjs`，跳过预加载器 _env.mjs。b5-admin-school-search、b5-chat-capability、b5-error-mapping、b5-mock-contract、b5-order-checkout、b5-order-privacy、b5-text-roundtrip、b6-page-states 均退出 0，合计 8/8。逐份退出码（`/tmp/b6-batch-review/fe-b3/test-exits.tsv`） |
| 全仓空白、工作树与报告格式 | ✅ 通过 | `git diff --check 015346d4..c6480a84` 退出 0。收尾 HEAD 为 c6480a84，`git status --short` 输出为空。前端 .env 的 MD5 为 `fd13a5e4732bfaa8988b1b92b273f2dd`，与审查前一致。报告以单个 LF 结束。收尾校验（`/tmp/b6-batch-review/fe-b3/final.txt`） |
