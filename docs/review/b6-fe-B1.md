# b6 前端批次审查 B1

**本端未通过，共 2 项阻断、1 项 G1 已批准暂缓的建议、3 项观察。** 被审分支 `integration/b6-release`，范围 `015346d4..f3ad5a5c`，日期 2026-11-26。下文 `src/`、`tests/` 相对 int6 的 `campus_frontend/`，`fe/` 指本报告旁的证据目录。

## 阻断

### B1-F1　首页重试时重新播报上一次的降级原因

首页成功收到降级商品后，点击「换一批」并让请求失败，错误页会收起降级条。再点击「重试」，在响应仍待定时，页面只呈现骨架屏，却又用 `role="status"` 宣告旧的降级原因。独立 React/jsdom 探针记录到 `busy=true`、商品链接 0 个、提示「旧推荐已降级」。返回普通成功后提示才消失。探针输出第 17 行（`/tmp/b6-batch-review/fe/probe.log#L17`）

`src/pages/home/HomePage.tsx:58–72` 保留前次成功的 feed，重试时设置 loading 并清除 error。`:103–107` 的降级条只判断 error 和旧 feed，商品区在 `:162–166` 进入 loading。判定依据为任务清单第 3 项「无状态误报」及前端任务卡第 11–16 行。最小修复是在全量加载、错误任一状态下收起提示，只对实际展示的推荐结果渲染降级原因。补测「降级成功 → 刷新失败 → 重试待定 → 正常成功」并验证待定时无旧提示，普通换批时仍可保留当前可见商品的提示。

### B1-F2　学校与分类管理的启用开关触控高度仅为 24px

使用本轮生产构建、真实路由和合成管理数据，在 Orca 浏览器测量实际可操作的 `button[role=switch]`。320、768、1024 CSS px 三种视口下，「示例大学启用状态」和「书籍启用状态」全为 **48 × 24 CSS px**，高度低于项目规定的 44px。两个开关都有可访问名称。来源为 `src/pages/admin/SchoolManagePage.tsx:125`、`src/pages/admin/CategoryManagePage.tsx:90`。六次浏览器测量（`/tmp/b6-batch-review/fe/browser.log#L1`）

`src/styles/theme.ts:19–24` 设置通用 controlHeight=44，`src/pages/admin/admin.css:1–6` 的最小高度规则未覆盖 Switch。安装版 Ant Design 6.6.6 的 `es/switch/style/index.js:243,286–293` 单独计算开关高度，明暗主题下都是 24px。判定依据为任务清单第 4 项及 `docs/plan/00-项目规范.md:87`。这两个开关在基线已存在，本轮审查中命中管理页的明确触控要求。最小修复是给这两个开关的实际点击区域设置至少 44 × 44px，同时保持单一可聚焦控件、名称和切换行为。复验时测按钮自身，并在视觉轨道上下边缘验证一次触控切换。主题令牌读数（`/tmp/b6-batch-review/fe/switch-token.log`）

## 八项逐条回执

| # | 判定 | 证据与范围 |
|---|---|---|
| 1　范围与依赖 | ✅ 通过（前端范围） | `git -C .worktree/int6 diff --name-only 015346d4..f3ad5a5c -- campus_frontend` 为 29 文件，27 个源码、2 个测试，共 +570/−72。涉及状态组件、路由根上下文、消费页、2004 mock 文案及回归测试，符合 `docs/plan/frontend/06-演示与降级.md:9–22,26–29`。包清单、锁文件、契约路径无差异。前端范围两点 `diff --check` 和工作树 `git diff --check` 均 exit 0，全仓两点结果见 O1。文件清单（`/tmp/b6-batch-review/fe/range.txt`） |
| 2　契约类型 | ✅ 通过 | 从 `fe/` 用 int6 的 `node_modules/.bin/openapi-typescript` 7.13.0 对 int6 的 `docs/api/openapi.yaml` 生成临时 `types.ts`，生成及 `diff -u` 均 exit 0，差异 0 字节。两文件 SHA-256 同为 `2de5cf1cb020a6567668e7d995aefe9d180e2355f940c76c35583f6240cdedf0`。生成日志（`/tmp/b6-batch-review/fe/openapi.log`） |
| 3　守卫、16 页、降级消费 | ❌ 阻断 B1-F1 | 五种守卫 × 四类身份 20/20，16 页首读待定与失败均未冒出业务空态，失败均提供错误提示和重试。已定位首页后续重试独有的误报，细节见上。其他三个降级消费入口和真实后端记录见下。守卫结果（`/tmp/b6-batch-review/fe/guards.log`） · 页面探针（`/tmp/b6-batch-review/fe/probe.log`） |
| 4　可达性、响应式、令牌 | ❌ 阻断 B1-F2 | 本轮实测首页空态链接 64×44、排序三项 54×44 / 118×44 / 118×44，三视口根节点 clientWidth 与 scrollWidth 相等。管理开关尺寸未达标。新 CSS 差异未命中十六进制、RGB、HSL 色值。`DegradedBanner.tsx:14–19` 使用 status、装饰图标对读屏隐藏，`DegradedBanner.css:7–9,20–25` 使用主题令牌并允许长原因折行。`StateView.tsx:26–50` 区分 busy / alert / status。`StateView.css:28–35`、`FilterBar.css:50–65` 使用触控令牌，`styles/global.css:82–86` 提供键盘焦点环。开发模式断言在认证、发布禁编及管理页等被测分支得到 0 条 Ant Design 废弃属性告警，见 `tests/b6-page-states.mjs:142–145,175,316–328`。同源码 T2 的实际 Tab 焦点环为 3px，排序支持方向键，见 `docs/review/b6-fe-T2.md:14–17,21–35`。本轮浏览器测量（`/tmp/b6-batch-review/fe/browser.log`） |
| 5　调试、lint、构建产物 | ✅ 通过 | `rg -n 'debugger\|console\.log\|TODO\|FIXME\|XXX\|HACK' src` 的等价扩展正则扫描 0 命中；仅另见既有 `console.warn` 两处（`src/utils/errors.ts:37`、`src/api/mock/socket.ts:134`）。`pnpm lint src` exit 0，0 错误 / 0 警告。`pnpm lint` exit 0，0 错误 / 2 警告。最终 `pnpm build --outDir /tmp/b6-batch-review/fe/dist --emptyOutDir` exit 0，141 个文件、0 张 .map，内联 sourcemap、开发机绝对路径模式、VITE_PROXY_TARGET 名称、.env 配置的代理地址和默认代理地址均 0 命中。源码 lint（`/tmp/b6-batch-review/fe/lint-src.log`） · 全量 lint（`/tmp/b6-batch-review/fe/lint.log`） · 最终构建（`/tmp/b6-batch-review/fe/build-final.log`） · 产物扫描（`/tmp/b6-batch-review/fe/bundle.json`） |
| 6　全量测试 | ✅ 通过 | int6/campus_frontend 实际运行 8 个独立 Node 进程，8/8 exit 0。跳过独立执行预加载器 `tests/_env.mjs`。逐份脚本与计数见下。原始退出码（`/tmp/b6-batch-review/fe/test-exits.tsv`） |
| 7　T2-S1 | ⚠️ 建议（沿用） | `tests/b6-page-states.mjs:335–352` 的封禁、解封、撤证矩阵仍校验缺省原因及恢复。`:341` 未设置自定义 degraded_reason，管理端服务端原因优先的持久化断言依然暂缓。`src/pages/admin/UserManagePage.tsx:58` 和 `src/components/DegradedBanner.tsx:19` 保留优先逻辑。`docs/review/b6-fe-T2.md:44` 记录原建议，`docs/plan/进度看板.md:83` 记录 G1 批准暂缓。 |
| 8　收尾洁净 | ✅ 通过 | `git -C .worktree/int6 status --short` 输出 0 字节。前端 .env 在审查前后的 MD5 均为 `fd13a5e4732bfaa8988b1b92b273f2dd`。分支和 HEAD 在收尾时保持指定值。工作树状态（`/tmp/b6-batch-review/fe/git-final.txt`） · 环境校验（`/tmp/b6-batch-review/fe/env-final.md5`） |

### 守卫与降级的证据边界

- `src/App.tsx:13–22` 将 Ant Design 消息上下文置于 RouterProvider 外。四态由 `stores/authStore.ts:43–46` 派生，`router/index.tsx:51–95,101–114` 集中注册。独立探针执行真实的 `router/guards.tsx:6–70`，游客去登录，未认证访问商品去认证，已认证学生获准浏览与交易、访问管理显示 403，管理员可看商品及后台、访问交易显示 403。mock 与真实 HTTP 共用守卫。路径增量扫描仅命中测试 jsdom 的 localhost，生产 API 入口为 `src/api/config.ts:10–13` 的同源默认值。
- 16 个空态覆盖首页、商品列表、搜索、我的商品、收藏、订单、会话列表、聊天窗口、用户评价及七个管理页。仓内 `tests/b6-page-states.mjs:209–241` 断言成功空结果，独立探针在同一批页面延迟响应后分别注入读取失败，16/16 均正确区分空态与错误。五个管理列表还覆盖失败后重试、成功空及成功有数据，见同测试 `:275–313`。
- `src/pages/product/SearchPage.tsx:315–338` 根据 degraded 展示可浏览的标题匹配结果，`account/ProfilePage.tsx:415–428` 在本地登出和导航前发布状态消息，`admin/UserManagePage.tsx:30–44,58` 在操作开始清旧状态，成功后消费降级字段。对应契约见 `docs/api/openapi.yaml:491–507,1449–1451,2410–2413,4736–4742,4945–4951`。mock 2004 与真实后端的状态、代码和中文消息相同，见 `src/api/mock/auth.ts:356`、`campus_backend/src/common/errors.py:35`。无新增端点，HTTP 异常兜底见 `src/api/http.ts:179–188`。
- 本轮运行真实 HTTP 客户端分支（`VITE_USE_MOCK=false`），jsdom 使用 Axios adapter，浏览器使用本机 HTTP 夹具。真实后端证据取自同一集成线 R1 的游客/未认证拒绝、已认证读、管理员审核、搜索与登出降级（`docs/review/b6-联调-R1.md:46–50,73–75`），以及 R3 的三种后端故障首屏提示、可点击商品和恢复后正常首屏（`docs/review/b6-联调-R3.md:9–17,29`）。本轮未再次启动业务后端或修改数据库。T2 至被审 HEAD 前端树的 `git diff --exit-code ed1ca0e0..f3ad5a5c -- campus_frontend` 为 0。

### 逐份测试

每份原始脚本是顺序执行断言的一个程序，未输出独立用例计数。下表「脚本通过」按原脚本出口计。「通过断言调用」来自另一次使用只在进程内计数的 `node:assert/strict` 预加载器执行；计数包含循环、负控中按预期拒绝的调用，不等同于独立业务用例。计数轮也全部 exit 0。原始退出码（`/tmp/b6-batch-review/fe/test-exits.tsv`） · 计数实现（`/tmp/b6-batch-review/fe/count.cjs`）

| `node tests/…` | 原始退出码 | 脚本通过 | 通过断言调用 |
|---|---:|---:|---:|
| b5-admin-school-search.mjs | 0 | 1/1 | 29 |
| b5-chat-capability.mjs | 0 | 1/1 | 695 |
| b5-error-mapping.mjs | 0 | 1/1 | 46 |
| b5-mock-contract.mjs | 0 | 1/1 | 89 |
| b5-order-checkout.mjs | 0 | 1/1 | 303 |
| b5-order-privacy.mjs | 0 | 1/1 | 528 |
| b5-text-roundtrip.mjs | 0 | 1/1 | 416 |
| b6-page-states.mjs | 0 | 1/1 | 373 |

## 观察

1. **O1　全仓两点空白检查 exit 2。** `git diff --check 015346d4..f3ad5a5c` 唯一诊断为 `docs/review/b6-联调-R2.md:73: new blank line at EOF`，供协调端处理。前端限定范围 exit 0。全仓原始输出（`/tmp/b6-batch-review/fe/diff-check-all.log`）
2. **O2　全量 lint 有两条既有精度警告。** 两条均位于 `tests/b5-order-privacy.mjs:333–334`，规则为 `eslint(no-loss-of-precision)`。该文件在审查区间零差异。lint 原文（`/tmp/b6-batch-review/fe/lint.log`）
3. **O3　统计路由存在既有体积提示。** StatsPage 压缩前 1,467.03 kB、gzip 429.64 kB，Vite 的提示阈值为 500 kB。T2 已记录同样提示（`docs/review/b6-fe-T2.md:53`）。构建日志（`/tmp/b6-batch-review/fe/build-final.log`）

构建使用临时副本，因为 `tsconfig.app.json:3`、`tsconfig.node.json:3` 把增量缓存写入共享依赖目录。第一次临时构建触发 pnpm 自动校验并尝试从 registry 获取依赖，网络限制使该尝试失败。随后修正临时依赖副本中指回 int6 的相对链接，禁用 pnpm 的构建前自动安装并启用离线模式，使用现存依赖完整执行原项目脚本。最终 lint 和测试仍取自 int6 原目录，构建和补充探针仅使用临时目录。
