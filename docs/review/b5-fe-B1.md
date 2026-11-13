# b5 管理域 · 第 6 步 · 前端增量批次审查（B1 / 前端增量）

## 抬头

| 项 | 内容 |
| --- | --- |
| 审查对象 | 工作树 `/Users/syn/my/projects/Campus-Second-hand-Trading-Platform/.worktree/int5`，分支 `integration/b5-admin`，HEAD `75f0de34`，`git status --short` 为空（树干净） |
| commit 范围 | `72a7056b`（`main` 与集成分支 merge-base，经 `git merge-base main HEAD` 实测一致）→ `75f0de34`；`campus_frontend` 侧 `git diff --name-status` 计 **79 文件**（`12880 insertions / 3548 deletions`） |
| 契约冻结 | `164a60e4`（`feat(api): b5 管理域契约增量（0.6.0）`），经 `git merge-base --is-ancestor 164a60e4 HEAD` 为真是 HEAD 祖先 |
| 审查 agent 身份 | **b5 第 6 步 · 前端增量批次审查员（B 级 B1）· 全新实例**。未参与 b5 前端开发 / 走查 5 轮修复 / 联调 / 任务级 T1·R1·R2 审查；**非同源复用**（任务级报告仅作交叉引用回执，不重复逐行重审）。第 8 步发布审查要求的「未参与本批次」口径本实例满足。 |
| 日期 | 2026-11-13 |
| 只读纪律声明 | 全程只读：未修改任何源码 / 测试 / 契约 / 配置 / 报告；未 `git commit`/`add`/`reset`/`clean`/`stash`/`switch`；未安装升级依赖、未用 `pnpm/npm/npx install`、`uv`；未启停容器、未清库、未 `flush Redis`；未改测试断言。类型重生成输出到 `/tmp`（`openapi-typescript ... --output /tmp/b5-B1-types-regen.ts`），`tsc -b` 产生的 `*.tsbuildinfo` 已被 `.gitignore:79` 忽略，**复跑后 `git status --short` 仍为空**，未写 int5 任何受版本控制文件。本报告仅写 `/tmp/b5-B1-fe.md`。 |
| 凭据纪律 | 未读取 / 未记录任何 JWT、`.env` 实际值、密钥或敏感正文；配置核对仅输出键名与布尔匹配结论。 |

### 证据类型分账（每条结论均标注，禁止混同）

| 标记 | 含义 |
| --- | --- |
| `[静态]` | 源码 / CSS / 契约文本 + git 只读命令（`diff`/`show`/`log`/`ls-files`），无运行时 |
| `[命令]` | 本机只读复跑（`tsc -b`/`oxlint`/`diff --check`/`openapi-typescript`/PyYAML 结构化提取） |
| `[mock]` | `VITE_USE_MOCK` 契约同构 mock 链路（含 `data:` URL 分叉） |
| `[jsdom]` | Node/jsdom DOM 探针（含 `/tmp` 临时脚本、未进 CI）；**jsdom 不实现布局 / 不加载 CSS** |
| `[真实 HTTP]` | 真实后端 HTTP 联调 — **本 B1 未产生此类证据**（硬约束禁连后端 / 禁启容器） |
| `[用户目视]` | 用户真实浏览器目视判定 — **无逐条截图、无独立自动化凭据** |

> 走查 12+3 项由用户目视判定「全部过了」，属**用户判定口径**。本 B1 不将其扩大为自动化测试覆盖、批次审查通过或生产门控通过。

---

## 一、清单逐条回执（9 项）

### 1. 跨模块接缝 — ➖（主体归后端 B1 / 接缝交叉审查）＋ ✅（前端可实证面）
- **➖ 归属**：鉴权装饰器 / `scoped_query` 在各 service 落地、缓存键、Chroma `where`、Mongo 查询是否都带 `school_id` 属后端运行时面，前端无法实证，由后端 B1 与接缝交叉审查覆盖。
- **✅ 前端可实证面** `[静态]`：`src/api/types.ts:1076-1079` 契约注释明确管理域「跨校查询，`school_id` 仅当前列 / 仅当前学校」；`UserManagePage.tsx:24`、`ProductDisposePage.tsx:28` 把 `school_id: school` 作为 query 参数经 `src/api/admin.ts` 传出；全 src 无 `fetch(` / `new XMLHttpRequest` 散落（见第 3 条），**前端无绕过作用域的旁路通道**，作用域判定完全交给后端。未发现跨校请求缺参或前端伪造 `school_id` 面。

### 2. 契约四方一致（前端主责）— ✅ 通过
- **types.ts 重生成零漂移** `[命令]`：`node_modules/.bin/openapi-typescript`（v7.13.0，与 `package.json:32` `^7.13.0` 一致）对 `docs/api/openapi.yaml` 重生成到 `/tmp`，`diff -q` 结果 **IDENTICAL**、`diff -u | wc -l` = **0**。`package.json:11` 生成脚本 `gen:api` 参数与仓库产物一致。
- **管理域 18 operation / 16 path 一一对应** `[命令+静态]`：PyYAML 结构化提取 `openapi.yaml` 得 `ADMIN_PATHS=16 ADMIN_OPS=18`；18 个 operationId 与 `src/utils/errors.ts:13-17` 的 `ADMIN_OPERATIONS` 集合**逐项相同**；`src/api/admin.ts:11-68` 18 个导出函数与 `src/api/mock/admin.ts` 18 个导出函数一一对应，且每个函数均为 `USE_MOCK ? mock.X(...) : http.<method>(path)` 双分支；16 条 `/admin/...` 路径在 `admin.ts` 中逐条命中（含 `PATCH /admin/users/{id}/status`、`POST /admin/schools/import`、`DELETE /admin/products/{id}` 带 `data` 等易错方法）。
- **错误码表 ↔ http.ts 映射** `[静态]`：`openapi.yaml` `info.description` 错误码表含 `1001–1007/2001–2006/3001–3002/4001/6001/9001–9007`；`http.ts:33-35` `isTokenInvalidCode(1001/1002/1003)`、`:156` 401 引导、`:157` `403/2006` 封禁、`:158-176` `403/1004` 认证探测引导、`errors.ts:36-45` `9003`/`1005`/管理员准入文案，`mock/admin.ts:36-39,464,495,502,506` 抛 `9002/9003/9001/1005/6001/9004`。前端出现的全部 `ApiError(code)` 码值（`-1` 为本地网络哨兵，不进 envelope）均落在契约表内，**无分叉码**。
- **CHANGELOG 登记** `[静态]`：`docs/api/CHANGELOG.md:21-36` `[0.6.0]` 条目逐条登记 18 op/16 path、`6001`、会话四态、`can_write`、订单快照与 WS v0.3.0；冻结后 `git log 164a60e4..HEAD -- docs/api/` **空**、`git diff --name-status 164a60e4..HEAD -- docs/api/` **空** → 契约冻结后零漂移。
- **路径/方法/状态码/响应结构/分页**：`admin.ts` 全部引用 `operations[...]` / `components['schemas']` 生成类型，`Paginated` 结构由契约同构；`mock/admin.ts:41-56` `pageOf` 默认 `page=1/page_size=20`、上限 100，与契约一致。

### 3. 分层与依赖方向（全仓扫描）— ✅（前端对应面）／ ➖（后端全仓扫描）
- **✅ 前端对应面** `[静态]`：全 `src` 仅 `src/api/http.ts:103` 一处 `axios.create`，**零** `fetch(` / `axios.get|post|...` / `new XMLHttpRequest` 散落 → 页面层无绕过 `src/api/` 直连。`import.meta.env.VITE_*` 实际读取**仅** `src/api/config.ts:10,13`（`USE_MOCK`/`API_BASE`）；`src/vite-env.d.ts:5-9` 是类型声明、`vite.config.ts:96` 是构建期 `loadEnv` 读取 `VITE_PROXY_TARGET`、其余命中均为注释文字 → **无散落 `VITE_*` 读取**。
- **➖ 归属**：`routes` import `app`、`services` 返回 Response、`db` 只在 `model.py`、`model.py` 反向依赖、散落 `os.getenv`、`common/` 反向引用属后端全仓扫描，由后端 B1 覆盖。

### 4. 隔离参数真实生效 — ✅（前端开关面）／ ➖（后端实际表/库/集合/db 号）
- **✅ 前端开关面** `[静态+命令]`：`vite.config.ts:102` `port: 5180`（与任务卡「本批走查服务前端 dev 端口实为 5180 而非规范模板 5200」一致；规范 `00-项目规范.md:504` 模板 5200 为集成槽位名义值）；`vite.config.ts:96` 代理目标由 `VITE_PROXY_TARGET` 覆盖，`.env` 布尔核对**与任务卡声明的集成后端 `5030` 一致**；`VITE_API_BASE` 未设置 → 留空走同源 `/api`（`config.ts:13`，符合规范 `:125/:506`）；`VITE_USE_MOCK` 当前非 `true`（真实后端链路态）。三者语义未混用。
- **➖ 归属**：实际表名前缀 / Mongo 库名 / Chroma 集合后缀 / Redis db 号由后端 B1 在运行时核验。

### 5. 桩与真实依赖一致性（b2 B-1 教训，重点）— ✅ 通过
- **mock 与真实后端返回结构** `[命令+静态]`：`mock/admin.ts` 全部返回类型标注为 `S[...]`/`Paginated<S[...]>` 生成类型；`b5-mock-contract.mjs` 覆盖 CSV/XLSX 首表·行号·部分成功·共享状态·1000/1001·坏文件·取消·超时与原因码点边界；错误分支桩覆盖 `9002/9003/9001/1005/6001/9004`（`mock/admin.ts:36-39,435-475,495-506`）与真实库会抛错的分支同构。
- **`isNewTabOpenableUrl()` 白名单分叉如实保留** `[静态]`：`ChatBubble.tsx:33-36` 仅放行 `http(s)://` 与站内绝对路径（排除 `//`），注释明确「mock 聊天图片正是 `data:image/svg+xml`…这类 URL 退回普通图片：不渲染链接、不显示放大提示」；`:59` `imageOpenable`、`:91-104` 三分支（可开 → `<a target="_blank">`，不可开 → 裸 `<img>`）确实保留。**分叉未被抹平**。
- **mock 下聊天图片不可放大如实记为未闭合项** `[静态]`：`docs/review/b5-fe-走查修复2-R1.md:186`「**'聊天图片可放大'这条走查项在 mock 环境仍未闭环**」、`:238`「**不因 B-1 关闭而视为该体验项已修复**」、`:248`「mock 图片不可放大（P2 条目待真实后端复核）」。**未表述为「已修复」**。

### 6. 配置与密钥 — ✅ 通过（仅键名 / 同步状态，不写值）
- `[命令+静态]` `git ls-files --error-unmatch campus_frontend/.env` 报「did not match any file(s) known to git」→ **`.env` 未入 git**；`.env.example` 已入 git。
- 键名同步：`.env` 含 `VITE_USE_MOCK`、`VITE_PROXY_TARGET`（`VITE_API_BASE` 留空故不写）；`.env.example` 登记 `VITE_USE_MOCK` / `VITE_API_BASE` / `VITE_PROXY_TARGET` 三个并附语义说明；`00-项目规范.md:125` 规范表登记同三开关。全 src 无硬编码凭据（见第 3 条，仅 `config.ts` 读环境变量，无其他地址来源）。

### 7. 迁移可重放 — ➖ 不适用（前端）
- 空库 `flask db upgrade` / `downgrade` / 手写 SQL / b5 降级预检例外全部属后端迁移面，由**后端 B1** 覆盖。前端无对应产物。

### 8. 前端集成面（前端主责）— ✅ 通过（前端可实证面）；真实后端四态一致性列入边界
- **管理端 7 页 + 守卫** `[静态]`：`src/router/index.tsx:100-118` `/admin` 挂 `RequireAdmin`，下含 7 个具名子路由（certifications/users/products/schools/categories/stats/logs）+ index `AdminDashboardPage`；四态守卫 `GuestOnly`/`RequireAuth`/`RequireVerified`/`RequireStudent`/`RequireAdmin` 齐备，页面层二次守卫（如 `ConversationListPage.tsx:31-40`）。
- **错误码兜底覆盖全部新接口** `[静态]`：`9002/9003` → `http.ts:120-141,179` 通用 envelope 解包抛 `ApiError` + 页面 `message`/`role="alert"` 展示；`1003` → `http.ts:156` + `socket.ts:245-247,193`；`1004` → `http.ts:158-176` + `socket.ts:251-255`；`2006` → `http.ts:157` + `socket.ts:248-250,194`；`6001` → `SchoolManagePage.tsx:86-87` 专门 `6001：${e.message}` 兜底；`1005`/管理员 `9003` → `errors.ts:40-45`。六码全覆盖 18 个新 operation。
- **`can_write` 能力失效 generation** `[静态]`：`ChatWindowPage.tsx:188,243` `writableRef.current = data.can_write === true && isSocketConnected()`，与 `generationRef`（`:124,133,155,231,287`）及 `identityVersion` 外壳 key（`:95`）联合失效；`b5-chat-capability.mjs` 覆盖 JOIN 9003 / 迟到帧 / 切号旧世代丢弃。
- **会话四态（pending/suspended/invalidated/normal）** `[jsdom]`：`mock/conversations.ts:413,452` 抛 `9002`/`9003`；`b5-chat-capability.mjs` 确定性交错通过。任务卡表述为「订单四态」，实为 WS 契约 `websocket-事件.md:82` 的**会话四态**，此处按会话口径回执。
- **presence 未误表述为实时在线态** `[静态]`：`socket.ts:39-44` `presenceLabel` 无有效观测恒返回「当前状态未知」，有观测返回「最近收到…信号：本机 <time>（历史观测，当前状态未知）」；`OnlineDot.tsx:10` 恒渲染该类文案、`ConversationListPage.tsx:137` 拼入 aria-label。UI 输出**无误表述**。注释层面残留见建议 S-2。
- **边界（不混同证据）**：「真实后端下路由四态行为与 mock 期一致」本 B1 **无真实 HTTP 凭据**（硬约束禁连后端 / 禁启容器），仅有 `[静态]` 代码级一致 + `[mock]`/`[jsdom]` 证据；该面归第 5 步联调与第 7 步发布级调试，不计入本 B1 通过面。

### 9. 横切一致性 — ✅ 通过
- **分页默认值/上限** `[静态]`：契约 `page/page_size` 默认 20 / 上限 100；`mock/admin.ts:41-55` `pageOf` 默认 `1/20`、`>100 → invalid`；全站 `PAGE_SIZE = 20`（`ProductListPage`/`SearchPage`/`MyProductsPage`/`OrderListPage`/`MyFavoritesPage`/`ConversationListPage`/`UserProfilePage`）、管理三页 `page_size: 20`，`showSizeChanger={false}` 全站统一 → **无分叉**。
- **统一响应体** `[静态]`：`http.ts:26-30` `isEnvelope` 校验 `{code,message,data}`，`:137-141` 解包，全部请求经唯一 `axios.create` 实例。
- **错误码表** `[静态]`：见第 2 条，前端所有码值均落契约表内，无自定义分叉码（`-1` 为本地网络哨兵，不经 envelope）。

---

## 二、b5 前端专项回执

### 2.1 契约冻结（同一提交 / 有无漂移）
- `[命令]` `git show --stat 164a60e4` = `feat(api): b5 管理域契约增量（0.6.0）`，单提交改动恰为 `docs/api/CHANGELOG.md`、`docs/api/openapi.yaml`、`docs/api/websocket-事件.md` **3 文件**。
- `[命令]` 该提交内三文件版本号同时定稿：`openapi.yaml:12` `version: 0.6.0`、`websocket-事件.md:3` `_版本 v0.3.0 …配套 openapi.yaml 0.6.0_`、`CHANGELOG.md:21` `## [0.6.0]`。
- `[命令]` `git log 164a60e4..HEAD -- docs/api/` 与 `git diff --name-status 164a60e4..HEAD -- docs/api/` **均空** → **冻结后零漂移**；`164a60e4` 是 HEAD 祖先。
- 拓扑补注：`72a7056b` 非 `164a60e4` 祖先（`merge-base --is-ancestor` 为否），系契约任务 `feat/api/*` 直入 main 例外分支线与集成分支的分叉关系；但两者均在 HEAD 历史内，且冻结后契约文件零改动，结论不受影响。
- `[命令]` `openapi-typescript` 重生成 `src/api/types.ts` → **diff 0 行**（见第 2 条）。**契约四方无漂移。**

### 2.2 走查 5 轮修复的批次级影响
- **三张分页页 pagination 外置等价性** `[静态]`：`UserManagePage.tsx:51-53`、`ProductDisposePage.tsx:71-73`、`AdminLogPage.tsx:36-38` 三处 `<Pagination current={page} pageSize={20} total={data?.total ?? 0} onChange={setPage} showSizeChanger={false} />` **四参数逐字一致**，且均外置于 `.admin-scroll-region`（`:43-50`/`:58-70`/`:26-35`）之外；三页 fetcher 均 `page, page_size: 20`，筛选变更均 `setPage(1)`。**current/pageSize=20/total/onChange 真等价**。`admin.css:60-63` `.admin-pagination { max-width:100%; overflow-x:auto }` 兜底外置后的窄屏横溢；`AdminLayout.tsx:24` `<nav aria-label="管理端导航">` 与三页 `nav aria-label` 齐备，role 不重复。
- **共用类跨页回归面** `[静态]`：`admin.css:27-32` `.admin-scroll-region`（`max-height: calc(100svh - 20rem)`、两轴 auto）、`:35-41` sticky 表头、`:44-46` 焦点环内收、`:53-54` `admin-table-1200/800` min-width、`:65-75` 窄屏导航横滚，均为共用规则；5 处使用方（3 分页页 + `CategoryManagePage.tsx:60` + `SchoolManagePage.tsx:114` + `StatsPage.tsx:63,69` 数值表）语义一致，未发现跨页冲突。`.chat-bubble` 的 `align-self`/`width: fit-content`（`ChatBubble.css:6-20`）仅 chat 两页共用，无外溢。
- **`filterSchools` 不截断 3231 条** `[静态+命令]`：`schoolFilter.ts:17-29` 空关键词直接 `return schools`（原数组引用），非空仅 `Array.prototype.filter` 全量扫描，**无 slice/limit/分页/排序**；`SchoolManagePage.tsx:34` `visibleSchools` → `:114` `visibleSchools.map(...)` 全量渲染无截断。`b5-admin-school-search.mjs` 覆盖空/空白、大小写、部分匹配、校区名、中文、无匹配、防御判空、不改动/不重复/不丢字段。
- **`role="status"` 计数与列表同源** `[静态]`：`SchoolManagePage.tsx:112` `共 {schools.length} 所学校，匹配 {visibleSchools.length} 所` 与 `:114` 渲染的 `visibleSchools`（`:34` 同一 `useMemo`）、`:114` 空态 `visibleSchools.length === 0` 同源；导入结果 `:108` 计数取自同一 `result`。
- **StatsPage antd token 图表配色** `[静态]`：`StatsPage.tsx:20` `theme.useToken()`，`:31` `palette=[colorPrimary,colorSuccess,colorWarning]`，`:37-44` `axisStyle` 用 `colorTextSecondary/Tertiary/Quaternary` 且四个不透明度压回 1，`:45` 图例 `itemLabelFill: colorText`，`:68` Line `stroke: token.colorPrimary`；图例限额 `:46-57` 前 10 + 「其他（N 类）」合并（剩 1 类不合并）。**全走 token，无硬编码色值**。

### 2.3 自动化覆盖真实性（禁止把 jsdom 绿说成视觉通过）
- **有自动化覆盖（仓库内 `tests/*.mjs`，Node 断言，可重复）** `[命令]`：`b5-admin-school-search.mjs`（`filterSchools` 纯函数）、`b5-mock-contract.mjs`、`b5-error-mapping.mjs`、`b5-order-checkout.mjs`、`b5-order-privacy.mjs`、`b5-text-roundtrip.mjs`、`b5-chat-capability.mjs` — 覆盖 **TS/JS 逻辑、契约结构、错误码映射、状态机、路由门禁、可访问属性、部分 jsdom DOM 结构**。七测试本次复跑 `exit=0`。
- **只有 jsdom DOM 探针（`/tmp` 临时脚本、未进 CI、一次性复现）** `[jsdom]`：`/tmp/b5-school-search-dom.mjs`（真实 `vite build.ssr` + jsdom + `React.act` 挂载真实 `SchoolManagePage.tsx`，验证搜索栏在滚动区外、`role="status"` 计数 5→1→0→5 联动）、管理端滚动/分页页 DOM 探针（真实 vite build + jsdom + 注入 `tokens.css`/`admin.css` 为 `<style>`、CSSOM 级联、`clientHeight/scrollHeight` 如实标桩）。**均非持续断言**（`docs/review/b5-fe-学校管理搜索-R1.md:129`、`b5-fe-管理端滚动-R1.md:210`）。
- **只有用户浏览器目视 / 零自动化** `[用户目视]`：布局四处（气泡 / 结算按钮 / 管理端容器与顶栏 / 登录头部）、图表深色观感与 top10 聚合、antd 弃用迁移、`20rem` 高度手感、375/320 窄屏不溢出、`focus-visible` 轮廓是否被裁、sticky 表头叠字。`b5-fe-走查修复2-R1.md:125` 明确 `StatsPage` 未被任何测试挂载、G2 走 canvas 且 jsdom 无 2D 上下文、top10 聚合与 `aria-label` **零断言**。
- **新增 `b5-admin-school-search.mjs` 真实性** `[命令+静态]`：`:19` `export { filterSchools } from <root>/src/pages/admin/schoolFilter.ts` + `vite build` lib 模式 → **确实加载真实 `schoolFilter.ts`，非复制逻辑**；`:86-102` 双向变异负控（退化实现 A「只按校名」/ B「只按校区名」），若真实实现退化则 `:94`/`:102` 断言翻红 → **负控可翻红**。本次复跑 `exit=0`。
- **六既有测试完全不加载 CSS** `[命令]`：Grep `\.css|stylesheet|styleSheets|readFile.*css` 于 `tests/` **零命中**；命中项仅为 `getComputedStyle`（jsdom 全局桩安装，用于让 React/antd 不崩），非加载样式表。`docs/review/b5-fe-走查布局修复-R1.md:101-102` 独立记录 `grep -rn "\.css" tests/*.mjs` 零命中并声明「六测全绿…**不是视觉通过**」。本 B1 复核一致。

### 2.4 专项不得扩大
- 走查 12+3 项「全部过了」为**用户目视判定口径**，无逐条截图、无独立自动化凭据。本 B1 **不**将其扩大为自动化测试覆盖、批次审查通过或生产门控通过；本报告所有「通过」仅指前述标注了证据类型的可实证面。

### 2.5 残余项如实保留（逐条核状态）
| 残余项 | 状态 | 实证 |
| --- | --- | --- |
| mock 下聊天图片不可放大 | **如实保留为未闭环** | `ChatBubble.tsx:33-36,91-104` 分叉在；`b5-fe-走查修复2-R1.md:186,238,248` 明确「未闭环 / 待真实后端或灯箱复核」 |
| `20rem` 预留对多筛选页偏紧 | **如实保留，本批未改** | `admin.css:28` `calc(100svh - 20rem)` 仍在；`b5-fe-管理端分页页滚动-R1.md:219,226,302`、`b5-fe-管理端滚动-R1.md:65` 登记为 S-3 残余（实现者 T1 `:430` 声明 S-3 不动） |
| 极低视口（375px 高）滚动区仅 55px | **如实保留，仅静态推导** | `375 - 20×16 = 55px`；`b5-fe-管理端滚动-R1.md:162`、`b5-fe-管理端分页页滚动-R1.md:204` 明确「无真实布局测量」 |
| DOM 探针未沉淀为 CI 常驻回归 | **如实保留** | `b5-fe-学校管理搜索-R1.md:129`、`b5-fe-管理端滚动-R1.md:210`、`b5-fe-管理端分页页滚动-R1.md:219` |
| `lineStroke` 死键 | **本批已清干净** | `[命令]` `git diff 75f0de34^1 75f0de34 -- StatsPage.tsx` 显示 `lineStroke`/`lineStrokeOpacity` 两行被删除、注释更正；当前 `axisStyle`（`:37-44`）仅剩 `labelFill/labelOpacity/tickStroke/tickOpacity/gridStroke/gridStrokeOpacity`，`grep -n lineStroke` 仅命中解释性注释 `:36`，**无配置键** |
| `title` 复读 | **本批已清干净** | 同一 diff 显示 `title={imageLinkLabel}` → `title="在新标签打开"`；当前 `ChatBubble.tsx:97-98` `title="在新标签打开"` 与 `aria-label="查看我/对方发送的图片原图（在新标签打开）"` **不同文**，复读消除 |
| 契约 / 走查期 mock 目视 | 边界，见第五节 | — |

---

## 三、分级问题清单

### ❌ 阻断 B-n
**0 条。** 契约四方零漂移、`types.ts` 重生成零 diff、18 op/16 path 一一对应、错误码兜底全覆盖、分层/隔离/横切无分叉、`presence` 口径正确、S-4/S-5 真清干净、残余项如实登记、七测试与静态检查全绿；未发现可导致错误、契约不符、隔离违规或测试缺失的批次级问题。

### ⚠️ 建议 S-n
- **S-1（文档同步，非功能）**：`src/api/socket.ts:16` 注释「`websocket-事件.md v0.2.0` 唯一事实源」、`:24`「与 … v0.2.0 事件总表逐字一致」仍引用 **v0.2.0**，而本批冻结契约为 **v0.3.0**（`CHANGELOG.md:30` 明确 v0.2.0→v0.3.0）。`websocket-事件.md:7` 说明 v0.3.0「沿用 v0.2.0 事件名和载荷」，故 `WS_EVENTS` 与事件表功能零漂移，但事实源版本号引用陈旧，易误导后续维护者核对旧版。建议后续文档整理时同步为 v0.3.0。**证据** `[静态]`。**建议动作**：文档注释订正，不涉及代码行为、不改契约。
- **S-2（口径订正，非功能）**：`src/pages/chat/ConversationListPage.tsx:21` 注释「在线点（`presence:update` **实时**，null 未知灰「?」）」与 `socket.ts:39-44` `presenceLabel`（恒「当前状态未知」、标「历史观测 / 本机接收时间」）口径不一致。UI 实际输出无误表述（`:137` 拼入 `presenceLabel`），但「实时」措辞可能被误读为实时在线态，与 WS 契约 `:92`「不作为当前状态或授权依据」相左。**证据** `[静态]`。**建议动作**：注释改为「历史观测信号」类措辞，防止后续把该点扩成实时在线态。

### 观察 O-n
- **O-1**：走查 12+3 项「全部过了」属 `[用户目视]` 用户判定口径，无逐条截图、无独立自动化凭据；本 B1 不扩大为自动化覆盖 / 批次审查通过 / 生产门控通过。
- **O-2**：本批 CSS/DOM/视觉改动（布局四处、图表深色、antd 迁移、共用 `.admin-scroll-region`、`.chat-bubble` 对齐、pagination 外置）**零自动化覆盖**；六既有测试 `\.css` 零命中、jsdom 不实现布局，仅有 `[jsdom]` DOM 结构探针与 `[用户目视]`。**不得把 jsdom 绿说成视觉通过**。
- **O-3**：全部 DOM/CSSOM 探针为 `/tmp` 临时脚本、**未提交、不进 CI**，属一次性复现而非持续回归断言；`b5-admin-school-search.mjs` 是唯一新增的仓库内常驻测试且只覆盖纯函数 `filterSchools`。
- **O-4**：mock 图片不可放大、`20rem` 偏紧、375px 高 55px 三项残余**均只有静态推导 / 用户目视**，既有报告已如实登记，本批未改变、未宣称修复。
- **O-5**：「真实后端下路由四态一致性」与 `StatsPage` 图表深色 / top10 观感，本 B1 **无真实 HTTP、无真实浏览器凭据**；`[真实 HTTP]` 证据本次为零，不得由 `[mock]`/`[jsdom]` 顶替。
- **O-6**：`.env` 当前 `VITE_USE_MOCK` 非 `true`（真实后端链路态），但 `ChatBubble` 的 `data:` 白名单分叉按 mock 演示保留；「聊天图片可放大」体验项仍待真实后端或后续灯箱方案复核，与当前 `.env` 取值无关。

---

## 四、复跑记录

工作目录 `campus_frontend/`，测试统一 `env -u NODE_OPTIONS node tests/<f>.mjs`；静态检查用 int5 自带 `node_modules/.bin/`。全部为只读复跑，未改测试断言。

| 命令 | 结果 | 输出摘要 |
| --- | --- | --- |
| `env -u NODE_OPTIONS node tests/b5-chat-capability.mjs` | **exit=0** | 5c 组窗口页+布局联动、四分支断连造场、JOIN 9003 / 迟到帧交错、全局禁网护栏负控通过 |
| `env -u NODE_OPTIONS node tests/b5-error-mapping.mjs` | **exit=0** | 五订单入口、角色/状态/文案反例及管理员权限映射通过 |
| `env -u NODE_OPTIONS node tests/b5-mock-contract.mjs` | **exit=0** | CSV/XLSX mock 首表/行号/部分成功/坏文件/取消/超时、原因码点边界通过（自述不验真实浏览器/ZIP 炸弹） |
| `env -u NODE_OPTIONS node tests/b5-order-checkout.mjs` | **exit=0** | 真实 React/jsdom 确认页乱序、unknown、切号 9001、502 伪身份码通过（自述不声称服务端幂等） |
| `env -u NODE_OPTIONS node tests/b5-order-privacy.mjs` | **exit=0** | 资源前序负例矩阵、零写断言、**两个变异负控按预期翻红**、匿名快照/跨校防探测通过 |
| `env -u NODE_OPTIONS node tests/b5-text-roundtrip.mjs` | **exit=0** | validator/mock 边界及原文通过（自述页面仅静态检查） |
| `env -u NODE_OPTIONS node tests/b5-admin-school-search.mjs`（新增） | **exit=0** | 空/空白、校名大小写/空格/部分、校区名、中文、无匹配、防御判空、不改动/不重复/不丢字段、**双向变异负控**通过；真实 `schoolFilter.ts` 经 vite build 加载 |
| `node_modules/.bin/tsc -b` | **exit=0** | 无错误输出 |
| `node_modules/.bin/oxlint src` | **exit=0** | `Found 0 warnings and 0 errors. Finished in 117ms on 103 files with 116 rules using 10 threads.` |
| `git diff --check`（`72a7056b..HEAD -- campus_frontend`，及全树） | **干净** | 无空白 / 冲突标记错误 |
| `openapi-typescript ... --output /tmp/b5-B1-types-regen.ts` + `diff -q` 对比 `src/api/types.ts` | **IDENTICAL / diff 0 行** | v7.13.0 |
| 复跑后 `git status --short` | **空** | `*.tsbuildinfo` 被 `.gitignore:79` 忽略，未写 int5 任何受版本控制文件 |

---

## 五、边界与并入建议

1. **本 B1 是单端（前端增量）批次审查报告**：按规范 `00-项目规范.md:208/238/622`，第 6 步出口需「批次审查某轮零阻断 **+ 用户确认（G2）**」，且需后端增量 B1 与接缝交叉审查三份报告齐备、联调报告通过。**本 B1 单端报告不构成 G2 通过，不构成批次审查整轮通过，更不构成生产门控通过**。三级凭据（T / B / R）互不替代。
2. **本 B1 未产生 `[真实 HTTP]` 证据**：硬约束禁止连真实后端 / 启容器，故「真实后端下路由四态行为」「错误码在真实响应下的兜底」「mock ↔ 真实返回结构一致」只有 `[静态]`/`[mock]`/`[jsdom]` 面，归第 5 步联调与第 7 步发布级调试。
3. **只有用户目视证据的项**：走查 12+3 项、布局四处视觉、图表深色 / top10 观感、375/320 窄屏不溢出、极低视口 55px、焦点轮廓是否被裁、sticky 表头叠字、`focus-visible` 与读屏播报体验。这些**不得**由七测试全绿或 jsdom DOM 探针顶替为「已验证」。
4. **自动化覆盖真实性结论**：本批前端改动中，**有**仓库内自动化覆盖的仅 `filterSchools` 纯函数与既有 JS 逻辑/契约结构/错误码/状态机；CSS、布局、深色配色、图表、滚动手感**零自动化覆盖**；DOM 层级 / 计数联动 / 搜索栏位置只有 `/tmp` 未进 CI 的 jsdom 探针；视觉只有用户目视。「测试全绿」不等于「视觉通过」。
5. **并入建议**：本 B1 前端增量面 **0 阻断 / 2 建议 / 6 观察**，建议主 agent 与后端 B1、接缝交叉审查报告一并提交 G2 裁决；S-1/S-2 为文档注释订正，可在后续文档整理顺手处理，不影响功能与契约，不构成本轮阻断；O-1～O-6 应随批次汇报如实转述，不得在汇报中压缩为「全部通过」。

---

**声明：未修改 int5 任何文件、未 commit、审查实例已结束。**
