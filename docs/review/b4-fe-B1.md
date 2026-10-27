# b4 前端批次审查报告（B 级 · B1）

_审查对象：integration/b4-chat @ e97cf11f 相对 main（ad9bb090f）的前端全部增量：campus_frontend 26 文件 +3516/−32 · 审查 agent：b4fe 任务级 T1–R5 同源审查者（未参与开发）· 日期：2026-10-27 · 交叉引用：[b4-fe-T1](b4-fe-T1.md)（任务级 T1 + R1–R5 五轮聚焦复审）、b4 联调 R1–R3 报告_

**定位**：单端任务级审查（T1–R5）已覆盖代码正确性；本轮只查「单端审查看不见」的集成面、契约四方一致、横切一致性与构建配置面。真实后端行为以联调 R1–R3 实测为准，本轮做代码层复核。

## 一、批次审查清单逐条回执（9 项）

### 1. 前端集成面 ✅

- 路由四态：`/chat`、`/chat/:id` 挂 `RequireStudent`（`router/index.tsx:66-67`）+ 页面内四态二次分支（`ConversationListPage.tsx:30-38`、`ChatWindowPage.tsx:64-72`）——与 mock 期同码同构，真实后端下守卫行为由联调 R1–R3 实测通过。
- mock 切换开关：`config.ts:10` `USE_MOCK = import.meta.env.VITE_USE_MOCK === 'true'`；int4 联调态 `.env` 为 `VITE_USE_MOCK=false`（见第 7 条），api 层 4 函数走 axios 实例（`conversations.ts:27-65`）、socket 走真实 socket.io-client（`socket.ts:150-155,171-177,193-195` 三分支）。
- 错误码兜底覆盖 4 新接口 + WS error 通道：4 接口经统一 axios 实例 → `http.ts` 拦截器 1001/1002/1003 → `handleTokenInvalid`（:47,:110）、1004 → `handleCertificationRequired`（:64,:114）自动覆盖；页面层 9002 → 404 态（`ChatWindowPage.tsx:156-157`）、9001/9003 → `errorMessage` 就地反馈；WS 侧 `connect_error` 1001–1003 → disconnect + 同一兜底链（`socket.ts:154-162`，与 REST 同链）、`message:error` → 对应气泡标红（ChatWindowPage ERROR handler，T1 B5）。联调 R1–R3 已实测负向路径（未认证/管理员/跨校）。

### 2. 契约四方一致 ✅

- `pnpm gen:api` 本轮再复跑零漂移：types.ts SHA-256 `ecf63ef3…3d45` 与 R1–R5 全部基线逐字一致（openapi.yaml 0.5.0 冻结版）。
- `api/conversations.ts` 4 函数路径/query/请求体与 openapi paths（:3552-3965）逐字对齐：`GET /conversations`（page/page_size）、`POST /conversations`（peer_id）、`GET /conversations/{id}/messages`、`POST /conversations/{id}/read`（last_message_id 缺省省略 body）——T1 C3 首核、R1 修复复核、本轮复读。
- `mock/conversations.ts` 字段级同构（`toSummary`/`toPreview`/`toChatMessage` 逐字段映射，9001 fields 结构对齐契约 example）——T1 B1。
- WS 侧：`WS_EVENTS` 八事件与 websocket-事件.md v0.2.0 事件总表逐字一致（`socket.ts:24-33`）；`WsServerPayloads`/`WsClientPayloads` 载荷映射与文档「事件字段级 schema」节逐字段对应（:39-108）——T1 B2。

### 3. 真实路径与 mock 同构终验 ✅

- 回环时序（ACK 300ms / NEW 800ms / READ_SYNC 1600ms）与真实 socket.io 路径同构——联调 R1 实测双账号互发、已读回执、presence 全链路到达一致；错误语义同码同文案（9001/9002/9003、message:error 仅 code+message+可选定位字段，无 fields 系契约 v0.2.0 定稿口径）——T1 B1/B2。
- 订阅基建对称性经 R3 走查实证：mock handlers Map 与真实路径 realHandlers 注册表行为对称（登记/解绑/跨连接恢复，5+5 场景 19 断言全绿，重打包产物与预构建逐字节一致）。
- 已知差异一处（记录，不构成漂移）：mock 不模拟 `connect_error` 拒连载荷（管理员/未认证直接不建立连接，`mock/socket.ts:129-133`），真实路径 `connect_error` 携带契约业务码——组件层不依赖 `connect_error` 做 UI（`socket.ts` 内部消化令牌失效，其余码由守卫前置拦截），后续批次不会被误导。

### 4. 横切一致性 ✅

- 分页：`PAGE_SIZE = 20` 全站 8 处一致（chat 两页 + b2/b3 六页，grep 实证）；「近似全量」拉取 `CONVERSATIONS_FULL_SCAN_PAGE_SIZE = 100` 恰在契约 PageSizeParam 上限内（mock paginate clamp 100 同界）。
- 错误码渲染：`errorMessage` util 消费面 12 页同源（chat 两页与 b1–b3 各页零分叉，grep 实证）；1004/9001/9002/9003 的用户可见出口模式（notice `role="alert"` / 404 Result / 表单 fields）与 b2/b3 先例一致。
- 四态视图：`StateView` 消费面 12 页（含 chat 两页），加载/错误/空/正常模式无分叉。
- tokens/可达性：两新页 + ChatBubble/OnlineDot 全走 tokens（T1 A5/A6/B9 全绿），44px 触控目标、role="log" aria-live、焦点样式、文本替代延续 b1 基线。

### 5. vite.config.ts 双修复整合面（F4+F7）✅

- 结构：两通道接管共存于单一 `takeoverWsProxyErrors`（`vite.config.ts:25-84`），共享 `isClientDisconnect` 谓词（:26-29）与 debuglog 静默通道（:12）；两个 `setImmediate` 各辖 emitter 级（:80-83，F4）与 socket 级（:57-74，F7），作用对象不同（proxy emitter vs 每连接 socket）互不干扰。
- 注释一致性：:14-24 总述（F4/F7 合并背景、vite 注册顺序、静默口径、仅 dev server）+ :49-56 F7 分述（触发时序、快照法理由、close 兜底）——统一无矛盾。
- 非断连错误可诊断性：三通道全保留输出——http（`console.error` + 502 兜底 :41-43）、ws emitter（`console.error` + `res.end()` :45-46）、socket（`console.error` :71）；输出通道由 vite `config.logger.error` 变为 `console.error`（无高亮/时间戳）系 R4 已记录的微小差异，内容等价。R4/R5 分别源码级核对（vite 8.3.4 node.js:19928-19950 + http-proxy stream :19556-19585），本轮整合面复读确认。

### 6. 既有模块回归面 ✅

- b1–b3 存量微改恰五处：ProductDetailPage（联系卖家入口）、UserProfilePage（发消息入口）、UserLayout（消息导航+角标+socket 生命周期）、OrderListPage（1 行 Select 类名）、order.css（遗留 #6/#7）——批次 diff 26 文件 = 任务级 T1 核验的 25 文件 + vite.config.ts，无额外越界（对照 `git diff --stat main...HEAD`）。
- mock uploads 扩展：R1 B-1 修复（`isOwnedUpload` 收窄 purpose=product）后商品图路径零回归——R2 复核（UPLOADS 空数组无种子、全部记录带 purpose、product 恒通过、消费方唯一 products.ts:467）；聊天图走 `isOwnedChatImage` 独立通道。

### 7. 配置与构建 ✅

- `.env` 三开关联调态语义正确：`VITE_USE_MOCK=false`（真实后端）、`VITE_API_BASE=`（空 → 同源 `/api` 走 vite 代理）、`VITE_PROXY_TARGET=http://127.0.0.1:5030`（int4 槽位后端）；`.env` 被 gitignore 不入库（`git check-ignore` 实证），仓库无环境态泄漏。
- 产物抽查（`pnpm build` 后）：**0 个 .map 文件**；`sourceMappingURL` 零引用；`Users/syn` / `worktree` / `campus_frontend` 字符串零命中（无 sourcemap、无本机/仓内路径泄漏）；dist 1.6MB / 87 chunks；build 196ms 零错误、lint 0/0（91 文件）。
- vite.config 不进产物（R4/R5 dist 分模式 grep 四标识符零命中，本轮复读）。

### 8. 遗留消化核验 ✅

- b3 遗留 #6：Select 内联 `minWidth` → `order-list__status-select` CSS 类（`OrderListPage.tsx:144`、`order.css:73-76`，同值迁移视觉零回归）；#7：`.order-card__counterpart` 补 `overflow-wrap: anywhere`（`order.css:167-168`）——T1 C9 首核。
- 与 b4 新 CSS 无冲突：类名双向 grep 零命中（chat.css/ChatBubble.css/OnlineDot.css/UserLayout.css 中无 order 系类名；order.css 中无 `chat-` 前缀类名，grep 实证）。

### 9. 性能基线 ✅

- 路由代码分割：chat 两页独立 chunk（`dist/assets/ChatWindowPage-*.js`、`ConversationListPage-*.js` + 共享 `chat-*.js`/`conversations-*.js`，build 产物实证）。
- 图片全 `loading="lazy"` + alt（会话头像/气泡图/peer 头像，T1 A7）。
- 依赖零新增：批次 diff 无 package.json/pnpm-lock 变更；socket.io-client 系项目规范既装清单（任务卡前置 2）。

## 二、阻断项汇总

无。

## 三、建议项汇总

无。（T1 S-1～S-4 已在 R3 全部落地合格；R4 记录的 console.error 通道微差不构成建议。）

## 四、动态验证记录

| 项 | 结果 | 关键数字 |
| --- | --- | --- |
| `git diff --stat main...HEAD -- campus_frontend` | ✅ 26 文件 | +3516/−32；与 T1 任务级 25 文件 + vite.config.ts 逐一对册 |
| `pnpm build` | ✅ 零错误 | ✓ built in 196ms |
| `pnpm lint` | ✅ 0/0 | 91 文件 · 116 规则 |
| `pnpm gen:api` 幂等 | ✅ 零漂移 | types.ts SHA-256 `ecf63ef3…3d45`，与 R1–R5 基线一致 |
| 产物泄漏抽查 | ✅ 零命中 | 0 个 .map；sourceMappingURL/Users-syn/worktree/campus_frontend 四模式 grep 全零（精确 exit code 复测，排除管道假象） |
| 类名冲突双向 grep | ✅ 零命中 | order 系 ↔ chat 系互不侵犯 |
| PAGE_SIZE / errorMessage / StateView 横切 grep | ✅ 一致 | 20 ×8 处；12 页同 util；12 页同组件 |
| .env 开关与 ignore 状态 | ✅ | USE_MOCK=false / API_BASE 空 / PROXY_TARGET 5030；.env ignored |

## 五、总结论

**9/9 项通过，零阻断、零建议。** b4 前端增量（26 文件）在集成面、契约四方一致、mock 同构、横切一致性、vite 双修复整合、存量回归、配置构建、遗留消化、性能基线九个维度全部合格；任务级 T1–R5 已裁定的四项阻断修复与四项建议修复在本轮增量中确认在位。**b4fe 前端批次审查通过，可汇入批次审查汇总（与后端/接缝审查并行结论合并后交 G2）。**
