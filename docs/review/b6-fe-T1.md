# b6fe 前端任务级独立审查 T1

2026-11-26 · `feat/fe/b6-polish-degrade` · 审查提交 `54284dfb` · 指定基线及实际分叉点 `bceafa1b`

**T1 未通过。共 5 项阻断、2 项建议、2 项观察。** AC-17 主流程通过。浏览器在降级搜索中修改价格条件后仍能浏览商品，并在同一构建中从降级结果进入详情、提交模拟订单、到达订单详情。管理端空态、只读聊天引导、空态链接触控尺寸及 320px 商品列表布局需要修复。

源码定位以审查工作树为准，以下 `src/`、`tests/` 均相对 `campus_frontend/`。审查只读。以 Git 归档创建独立副本，核对锁文件后复制已批准的 b5 依赖，没有安装依赖。临时副本、类型、构建、测试和日志均在 `/tmp/b6fe-review-t1/`；本次复跑日志专用子目录为 `t1-run/logs/`。浏览器使用生产产物和同源测试 HTTP 服务，测试账号及订单均为夹具，真实后端停侧车属于集成验收范围。

## 分级问题与复验条件

| 编号 | 现场证据及定位 | 最小修复与复验 |
|---|---|---|
| B1 ❌ 阻断 | 管理员列表请求尚未返回时，用户、商品、日志、分类四个表格已提示没有数据。独立延迟 Promise 实测四页均出现 `spin=true` 和非空空态文案，浏览器用户管理页同时出现加载指示及“没有符合条件的用户”。见 `src/pages/admin/UserManagePage.tsx:60`、`ProductDisposePage.tsx:59`、`AdminLogPage.tsx:27`、`CategoryManagePage.tsx:60`。 | 加载中显式将 `locale.emptyText` 设为 `null`，仅在本次读取成功且确实为空时展示中文空态。分别验证待定、成功空结果、有结果与失败。 |
| B2 ❌ 阻断 | 学校与分类首次读取失败后，点击错误条关闭按钮，两页均出现“暂无学校/分类”并移除“重试加载”。未发起第二次读取。错误可见性与读取结果共用 `error`，初始列表为 `[]`。见 `src/pages/admin/SchoolManagePage.tsx:38,103,114–115`、`CategoryManagePage.tsx:18,59–60,67`。临时探针两页均得到 `falseEmptyAfter=true, retry=false`。 | 读取失败状态保留到重试完成。最小做法是让加载错误条保持可见并保留重试按钮，操作错误可单独关闭。复跑“首次失败→关闭或重试→成功返回空/非空”序列。 |
| B3 ❌ 阻断 | 空聊天记录无条件显示“可以先打个招呼”。浏览器以 `can_write=false` 打开空会话，同时看到“可以先打个招呼”和“当前暂不可发送”，发送入口不可用。见 `src/pages/chat/ChatWindowPage.tsx:601,634,666,705`。 | 只在 `writable && connected` 时邀请发送，其余状态显示中性空态，保留原有连接或权限引导。分别断言可写已连接、只读、断连。 |
| B4 ❌ 阻断 | 新空态 CTA 为普通行内链接。三个视口均测得订单“去逛逛”48×18、我的商品“发布第一件”80×18、会话“浏览商品并联系卖家”144×18 CSS px，低于任务明确要求的 44×44。首页和卖出订单同样使用这一结构。见 `src/pages/order/OrderListPage.tsx:165–166`、`src/pages/product/MyProductsPage.tsx:149`、`src/pages/chat/ConversationListPage.tsx:120`、`src/pages/home/HomePage.tsx:170`、`src/components/StateView.css:21`。 | 在共享空态内给行动链接使用 inline-flex 和两轴最小尺寸 `var(--touch-target)`，保持文本及键盘焦点可见。逐个量取真实链接边界。 |
| B5 ❌ 阻断 | 320px 下商品列表的末个排序选项“价格从高到低”右缘到 x=325。页面 `clientWidth=320, scrollWidth=325`；768/1024px 时两宽相等。见 `src/pages/product/ProductListPage.tsx:403`、`src/components/FilterBar.tsx:248–263`、`src/components/FilterBar.css:22,38`。排序结构早于本次提交，按本任务明列的商品列表与 320px 全站验收项登记。 | 在窄屏允许排序项换行或纵排，保持可聚焦。复测 320px 下三个选项均在页内、可选择，同时检查另两个断点。 |
| S1 ⚠️ 建议 | 管理员降级自动化目前只测一次撤销认证带原因的成功响应。见 `tests/b6-page-states.mjs:267–276`。 | 在同一挂载中先返回缺省原因的降级，再返回正常结果，断言旧条消失。封禁、解封复用该矩阵。 |
| S2 ⚠️ 建议 | 本次触及的认证页仍在 pending/approved/rejected/管理员分支传旧 `Alert.message`，商品发布页在禁止编辑分支也保留旧写法。antd 当前开发构建为此属性发弃用告警。见 `src/pages/account/CertificationPage.tsx:108,117,134,165`、`src/pages/product/ProductPublishPage.tsx:415`。这几行来自基线，删除商品 Modal 的专项复跑通过。 | 将这五处迁到 `title`，用开发构建挂载相应分支并检查控制台。 |
| O1 观察 | 当前 `main` 已为 `4c0feb89`。字面执行 `git diff --name-only main..HEAD` 得 26 个文件，多出 `docs/plan/进度看板.md`；此差异来自 main 侧补记七十三。指定基线与 `main...HEAD` 各得 25 个，全部为前端。见看板 main 侧第 77 行及 `t1-run/logs/current-main.txt`、`base.txt`。 | 后续复审保留固定基线或分叉点，不需要修改看板。 |
| O2 观察 | 全量 oxlint 保留旧测试的两个精度告警（`tests/b5-order-privacy.mjs:333–334`）。构建保留统计页 chunk 大于 500 kB 的提示，`StatsPage` 约 1467 kB，gzip 约 430 kB（`src/pages/admin/StatsPage.tsx:3`，延迟入口 `src/router/lazyPages.ts:31`）。pnpm 另有现存依赖设置差异提示。 | 本次生产源码 lint 输出干净，依赖和锁文件未变。以本次日志区分已有告警。 |

## 全量审查清单回执

| 项 | 结论 | 核验范围与定位 |
|---|---|---|
| 1a 变更范围、依赖 | ✅ 通过（指定基线）；字面两点比较见 O1 | 一个业务提交，25 个文件均在前端；`campus_frontend/package.json:13–36`、锁文件、后端与契约相对基线零差异。 |
| 1b 字段、类型、请求与状态 | ✅ 通过 | 新增页面逻辑透过 `src/api/admin.ts:20–24`、`src/api/auth.ts:30`、`src/pages/product/SearchPage.tsx:196` 等已有 API 函数请求。新增源码无 `any`、类型断言、直接传输或新全局存储。降级复用 `src/types/index.ts:87`，局部操作态位于 `UserManagePage.tsx:24,30`，登出沿用认证 store 与 `src/App.tsx:20` 应用级消息上下文。 |
| 1c 独立重生成 | ✅ 通过 | `docs/api/openapi.yaml:14` 为 0.6.0。用 openapi-typescript 7.13.0 生成指定 `types.ts`，diff 为 0；两文件 SHA-256 均为 `2de5cf1cb020a6567668e7d995aefe9d180e2355f940c76c35583f6240cdedf0`。 |
| 2a 四态与入口 | ✅ 通过 | 真实路由中游客访问首页到登录、未认证学生访问搜索到认证页、已认证学生访问管理页为 403、管理员打开发布页为 403 且可进入用户管理。见 `src/router/guards.tsx:6,15,25,42,58`、`src/router/index.tsx:51,60,102`。 |
| 2b 首页、搜索与 AC-17 | ✅ 通过 | `src/pages/home/HomePage.tsx:103–107,179`、`src/pages/product/SearchPage.tsx:315–325`、`src/components/DegradedBanner.tsx:12–20`。true 展示原因，空白/缺省回退，false/省略隐藏。浏览器降级时输入最低价 12 后 URL 与实际 API 请求均含 `price_min=12`，仍显示提示和详情链接。另从降级结果经真实路由进入详情、结算，提交模拟订单后导航到 `/orders/71`。 |
| 2c 登出及管理降级 | ✅ 通过 | `src/pages/account/ProfilePage.tsx:411–428`、`src/App.tsx:20` 在路由跳转后保留提示；`src/pages/admin/UserManagePage.tsx:30–45,58,64,70` 处理封禁/解封/撤销响应并刷新列表。正常响应清除旧提示；有原因优先，空白回退。测试定位 `tests/b6-page-states.mjs:257–276`，自动化边界见 S1。 |
| 2d 其余入口 | ➖ 本任务不涉及 | 普通商品列表调用列表接口，见 `src/pages/product/ProductListPage.tsx:300`；健康接口以 `data.status` 表示依赖状态，见 `docs/api/openapi.yaml:222`，没有相应前端降级条入口。 |
| 3a 业务错误反馈、白屏、占位文案 | ✅ 通过（已测入口）；状态混淆见 B1/B2 | `src/api/http.ts:119–141,146–179` 抛结构化错误；`src/components/StateView.tsx:26,34,48` 提供骨架、错误重试及空态。搜索失败可见 alert、点击重试可恢复。`tests/b6-page-states.mjs:145–175,247–255` 对已挂载页面检查意外请求、控制台及文本中的 undefined/null。 |
| 3b 前台空态 | ❌ 阻断 B3 | 首页按学生/管理员分别引导发布或解释缺少个性化推荐（`HomePage.tsx:162`）；列表和搜索建议调整条件（`ProductListPage.tsx:424`、`SearchPage.tsx:326`）；我的商品、收藏、订单、会话分别引导发布或浏览（`MyProductsPage.tsx:147`、`MyFavoritesPage.tsx:99`、`OrderListPage.tsx:161`、`ConversationListPage.tsx:120`）。只有聊天记录在不可发送时仍邀请发送；用户主页评价为空见 `UserProfilePage.tsx:232`。 |
| 3c 管理端空态 | ❌ 阻断 B1/B2 | 认证队列待审核与其他状态区分正确（`CertificationQueuePage.tsx:37`）；学校区分未建校与关键词无匹配，统计区分分类和趋势无数据（`SchoolManagePage.tsx:114`、`StatsPage.tsx:63,68`）。用户/商品/日志/分类在最终成功且为空时文案正确，待定及错误关闭时的表现见阻断表。 |
| 3d 其余变更页与指定回归 | ✅ 通过（Modal 专项）；⚠️ 建议 S2 | 登录、注册、找回密码、个人资料、认证、发布的表单级反馈见 `LoginPage.tsx:87`、`RegisterPage.tsx:130`、`ForgotPasswordPage.tsx:113`、`ProfilePage.tsx:292`、`CertificationPage.tsx:98,181`、`ProductPublishPage.tsx:408`。2004 见下项。删除商品 Modal 使用 `focusable.focusTriggerAfterClose`（`MyProductsPage.tsx:225`）；打开及取消通过，挂载期间无警报（`tests/b6-page-states.mjs:173,242–246`）。 |
| 4 mock 对齐 | ✅ 通过 | 唯一 mock 改动 `src/api/mock/auth.ts:356`。错凭证与未知账号均得到 HTTP 422 / 2004 / “重置凭证不匹配” / null，与 `docs/api/openapi.yaml:58,559–568` 一致。首页、搜索 mock 降级触发与登出正常形态均有动态断言（`tests/b6-page-states.mjs:282–305`）。 |
| 5a 语义、键盘、表单、对比度 | ✅ 通过（已测组件） | `DegradedBanner.tsx:13–19` 状态区及隐藏装饰图标；`StateView.tsx:28,36,49` 状态/告警；`styles/global.css:82` 键盘焦点环；`HomePage.tsx:112–125`、`FilterBar.tsx:125,185,209`、`UserManagePage.tsx:51–54` 表单标签。jsdom 验证搜索控件和商品链接可聚焦并导航。浅/深色提示文字与背景按主题令牌计算分别为 4.84:1 和 9.81:1，满足普通文本 4.5:1。 |
| 5b 触控目标 | ❌ 阻断 B4 | `styles/tokens.css:95` 定义 44px；三个真实控件边界见 B4 和浏览器日志。 |
| 6a 三个视口 | ❌ 阻断 B5 | 22 个路由场景分别实测 320、768、1024px 页面滚动宽度。首页和搜索在含 120 个连续 ASCII 字符的原因下，提示左右边界分别为 16/304、32/736、48/976。商品列表在 320px 横溢 5px，其余采样页面的根滚动宽度均等于视口。 |
| 6b 设计令牌 | ✅ 通过 | 仅改动样式文件 `src/components/DegradedBanner.css:23–24`，增加允许 flex 子项收缩、长词换行的规则。颜色、间距、字体和圆角沿用 `styles/tokens.css:34–40,50–67`，新增规则无颜色或间距字面量。 |
| 7a 分包、图片、依赖 | ✅ 通过 | 路由延迟加载见 `src/router/lazyPages.ts:5–77`；商品图延迟加载见 `src/components/ProductCard.tsx:48`。前端包清单/锁文件均无改动，未新增大包。既有告警见 O2。 |
| 7b 调试残留 | ✅ 通过 | 全量扫描 src 只有 R1 保留的 `src/utils/errors.ts:37` 与 `src/api/mock/socket.ts:134` 两处 console.warn。debugger、TODO、FIXME、XXX、HACK 均为零。 |
| 7c 新测试 | ✅ 通过；⚠️ 建议 S1 | `tests/b6-page-states.mjs:116,145,181–205,207–235,237–275` 实际构建挂载 React 页面，断言降级正/反/字段缺省、焦点导航、16 个页面的空态、异常到重试、登出后提示和管理操作。测试替换 Axios adapter，并在第 131 行用占位详情页，独立浏览器补测了真实前端路由。当前仓库测试均可通过，同时 B1–B5 可独立复现。 |

## 动态复跑

| 命令或检查 | 结果 |
|---|---|
| `pnpm lint` | exit 0；0 errors，2 个既有测试告警，见 O2。 |
| `pnpm lint src` | exit 0；生产源码 0 errors / 0 warnings。 |
| `pnpm build --outDir /tmp/b6fe-review-t1/dist --emptyOutDir` | exit 0；tsc 与 Vite 都成功。逐文件扫描 141 个产物，0 个 .map，内联 sourcemap 标记及被检本机绝对路径前缀命中均为 0。 |
| `openapi-typescript ../docs/api/openapi.yaml -o /tmp/b6fe-review-t1/types.ts` 与 `diff -u` | 各 exit 0，diff 0 字节。 |
| `node tests/b5-admin-school-search.mjs` | exit 0 |
| `node tests/b5-chat-capability.mjs` | exit 0 |
| `node tests/b5-error-mapping.mjs` | exit 0 |
| `node tests/b5-mock-contract.mjs` | exit 0 |
| `node tests/b5-order-checkout.mjs` | exit 0 |
| `node tests/b5-order-privacy.mjs` | exit 0 |
| `node tests/b5-text-roundtrip.mjs` | exit 0 |
| `node tests/b6-page-states.mjs` | exit 0；共 8/8，按要求跳过预加载器 `_env.mjs`。 |
| 独立 jsdom 延迟及错误关闭实验 | 四个待定请求、两次失败后关闭，分别复现 B1、B2。见 `t1-run/logs/extra-state.log`。 |
| Orca 浏览器 | 详情、结算、订单详情及权限实测见 `t1-run/logs/browser.ndjson`；筛选请求与其他页面见 `other-pages.ndjson`；溢出元素见 `overflow.ndjson`。 |
| 原工作树 `git status --short` | 初始、结束均无输出。未修改工作树文件，未提交。 |
