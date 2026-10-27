# b4fe T1 审查报告（第 1 轮）

_审查对象：feat/fe/b4-chat-ui @ 8a86dae3（基点 168aaa09，9 提交）· 审查 agent：独立实例（未参与开发）· 日期：2026-10-26_

**范围核验**：`git diff --stat 168aaa09..HEAD` = 25 文件 / +3362 −30，与任务卡交付物清单（api 一新一扩 + mock 三件 + 类型再生、pages/chat 两页三件、ChatBubble/OnlineDot 四件、chatUnreadStore、三处入口 + OrderListPage 一行 + order.css、router 两件、uploads 扩展）逐一对应，无范围外文件；b1–b3 其余存量零触碰（未对照 main，规避镜像效应）。9 提交均在册（第 9 个 refine 见 D2-8）。

## 一、清单逐条回执（A1–A7 / B1–B11 / C1–C10 / D1–D2）

### A. 项目规范·前端任务级

- **A1 类型纪律 ✅** — 聊天域类型全部引用生成物（`types/index.ts:67-75`：ChatContentType/ChatMessagePreview/ConversationSummary/ChatMessage/MarkReadData/MarkReadInput 均出自 `components['schemas']`，零手写契约结构）；`api/socket.ts:179` 唯一一处 cast 走 `as (...args: unknown[])` 过库类型边界且有注释说明，无 `any` 标注（grep 证实）；组件层零请求逻辑（请求全部经 `api/conversations.ts`/`api/uploads.ts`）；全局未读态集中 `stores/chatUnreadStore.ts`（41 行单一职责）。
- **A2 权限四态 ✅** — 路由层 `/chat`、`/chat/:id` 挂 `RequireStudent`（`router/index.tsx:66-67`，与 orders 同分支）；页面层双拦截：guest→/login、unverified→/certification、admin→ForbiddenPage（`ConversationListPage.tsx:30-38`、`ChatWindowPage.tsx:64-72`）；入口按钮口径见 B8。
- **A3 错误处理 ✅** — `code!=0` 全部有用户可见出口：窗口主加载 error+重试（`ChatWindowPage.tsx:483-507` StateView）、9002→404 态（:156-157、496-497）、入口 9002 就地「无法与该用户发起会话」（`ProductDetailPage.tsx:180-183`、`UserProfilePage.tsx:70-73`）、上传/已读失败 notice `role="alert"`（`ChatWindowPage.tsx:540-544`）；加载态 Skeleton、空态两页齐备（列表"暂无会话，去商品页联系卖家吧" `ConversationListPage.tsx:137`；窗口"还没有聊天记录" :507）。
- **A4 mock 契约同构 ❌ → B-1** — `mock/uploads.ts:86-88` `isOwnedUpload` 未随 `purpose` 扩展收窄：聊天图（image_message）id 可通过商品发布 `image_ids` 归属校验（消费方 `mock/products.ts:467`），违反契约 `openapi.yaml:1170-1171`「须本人 `purpose=product` 上传」；b2 单一 purpose 时代天然成立，b4 引入新维度后未同步收窄，属本批变更引发的 mock 契约回归（详见二、B-1）。
- **A5 可达性 ✅** — 语义结构：`ol role="log" aria-live="polite" aria-label`（`ChatWindowPage.tsx:517-523`）、列表 `ul aria-label="会话列表"`（`ConversationListPage.tsx:145`）；label 关联 `htmlFor="chat-window-input"`（:546-548）+ `aria-describedby` 计数器（:560）；触控 ≥44px：`--touch-target`=2.75rem=44px 应用于发送/图片按钮与输入框（`chat.css:229,253-255`，tokens.css:95）；`role="alert"` 于错误态/失败气泡/notice（`ChatBubble.tsx:82`、StateView.tsx:36）；焦点样式 `:focus-visible` + `var(--focus-outline)`（`chat.css:240-243`）；OnlineDot `role="img" aria-label` 三态文本替代（`OnlineDot.tsx:13-23`）。
- **A6 响应式与令牌 ✅** — 新增 4 个 CSS（chat.css/ChatBubble.css/OnlineDot.css/UserLayout.css 增量）grep 零硬编码色值（#hex/rgb 均无命中），色彩/间距/圆角/字号全走 tokens；320px：卡片 name/summary ellipsis + `min-width:0`（chat.css:70-91）、气泡 `max-width:min(78%,34rem)` + `overflow-wrap:anywhere`（ChatBubble.css:7,22,46）、输入区 <768px 换行（chat.css:275-287）。
- **A7 性能 ✅** — 路由 lazy 分割产物实证：`dist/assets/ChatWindowPage-*.js`、`ConversationListPage-*.js`、共享 `conversations-*.js` 独立 chunk；图片全部 `loading="lazy"`+alt（头像 `ConversationListPage.tsx:158-164`、气泡图 `ChatBubble.tsx:61-70`）；新增依赖为零（package.json 零变更，socket.io-client 系预装）。

### B. 任务卡审查重点（11 条）

- **B1 mock 同构 ✅** — `ConversationSummary.last_message` nullable（`mock/conversations.ts:248` `last ? toPreview(last) : null`）；`ChatMessage.read_at` null 语义（:225 `read_at: message.readAt`，未读种子 readAt:null :122,132）；`image` ImageRef 展开为独立 `{id,url}` 拷贝（:211,223）；9001 fields 结构（:357 `{fields:{peer_id:'不能与自己发起会话'}}`、:402 last_message_id，与契约 openapi.yaml:3763-3765、3964-3965 逐字对齐）；`ChatMessagePreview` required 五字段齐备（:205-214）。
- **B2 事件载荷双源一致性 ✅** — `WS_EVENTS` 八事件与 websocket-事件.md v0.2.0 事件总表（75-86 行）逐字一致（socket.ts:24-33：join/send/new/ack/error/read/read_sync=conversation:read/presence）；mock 回环 ACK 回传 `client_msg_id`（mock/socket.ts:251-256）、ERROR 按契约仅 code+message+可选定位字段（:94-99，与文档 §失败语义「无 fields」一致）；`message:new` 七字段（:265-273）、`conversation:read` 四字段（:286-291）、`presence:update` 两字段（:114）；`message:send` 条件必填校验同构（text 时 image_id 须 null / image 时 content 须 null，:222-240，对齐文档 106-116 行）。
- **B3 连接生命周期 ✅** — `initSocketLifecycle`（socket.ts:207-226）：持久化恢复（挂载即 `getState().token` 存在则 connect）+ `authStore.subscribe` token 无→有 connect / 有→无 disconnect；令牌失效双入口：http 层 `handleTokenInvalid` 清 token 触发 subscribe → disconnect，真实路径 `connect_error` code∈{1001,1002,1003} → disconnect + 兜底链（:135-143）；重复 connect 幂等：mock 先 disconnect 清旧态（mock/socket.ts:126-128，定时器/在线集全清）、real teardown 重建（:127-128）；UserLayout 挂载即 init（UserLayout.tsx:32-34），`lifecycleStarted` 防 StrictMode 重复。
- **B4 组件卸载卫生 ✅** — 5 个订阅解绑函数全部循环执行（`ChatWindowPage.tsx:286-290`）；列表页 2 个订阅解绑（`ConversationListPage.tsx:122-125`）；Layout 1 个（UserLayout.tsx:76-78）；滚动监听 `removeEventListener`（ChatWindowPage.tsx:304-306）；乐观占位无自有定时器（靠 ACK/ERROR 回执落定）；mock 延迟回调集中于 `timers` Set、disconnect 全清（mock/socket.ts:61-69,171-174）且未连接时回调自守卫（:261,277）；StrictMode 双挂载：订阅 Set add/remove 对称、initialMarkReadDoneRef 防重复上报（首次 then 因 cancelled 提前 return 未置位，第二次 effect 正常置位，恰好只上报一次）。
- **B5 发送竞态 ✅** — `client_msg_id = crypto.randomUUID()` 每次唯一（`ChatWindowPage.tsx:354,383`）；占位 `key=local-${clientMsgId}` 一一对应（:333）；ACK 按 `clientMsgId+pending` 双条件匹配落定（:198-206）、ERROR 同款只标红对应一条（:219-225，且要求 conversation_id 相同）；路由内切换会话 `key={conversationId}` 整组件重挂载（:84），乐观状态零残留不串会话。
- **B6 分页方向 ❌ → B-3** — 首页反转渲染正确（:145 `data.items.slice().reverse()`，最新在底）；`read_at` 更新经 READ_SYNC setMessages 重渲染（:263-272）；但「向上翻页不重不漏」在**窗口期间有新消息到达**时被破坏：`loadEarlier` 按页号 page+1 拉取（:412），新消息使后端 total 增大 → 倒序分页边界右移 → page+1 与已加载头部重叠 → 重复消息 + `key=server-{id}` 冲突（mock 种子仅 4 条 pages=1 不暴露，int4 联调 >20 条会话 + 双账号互发必现，详见二、B-3）。
- **B7 未读数口径 ❌ → B-4** — 列表页增量：sender 维度过滤（`ConversationListPage.tsx:78-81`）+ 未读 +1 + 置顶 + last_message 装配（:101-116），未知会话 retry() 全量兜底（:82-87），`live.source===data` 引用回落全量（:67）两路最终一致 ✅；导航角标同款 sender 过滤（`UserLayout.tsx:70-73`）+ 全量聚合（:43-55）+ 读完 clearOne ✅；但**空会话进窗 → 我方发首条 → 对端回复**场景：`initialMarkReadDoneRef` 因 `data.items.length===0` 未置位（`ChatWindowPage.tsx:146-150`），NEW 到达时条件上报被拦（:250-253）→ 窗口内已看消息不上报已读 → 角标 +1 永不清零（UserLayout.tsx:69-75 无窗口过滤）、列表 unread 虚高（详见二、B-4）。
- **B8 入口守卫一致性 ✅** — 商品详情：`on_sale`+非本人+非管理员+seller 存在（`ProductDetailPage.tsx:232-238`）；用户主页：student+非本人（`UserProfilePage.tsx:177`）；导航消息项 isStudent（UserLayout.tsx:131）；跨校/不可发起对端按钮仍可见，点击后 9002 统一文案「无法与该用户发起会话」（ProductDetailPage.tsx:180-181 / UserProfilePage.tsx:71-72），与后端矩阵同构且不泄露他校存在性（mock 端 9002 消息「对方不存在或不可发起会话」对跨校/不存在/管理员/未认证统一，`mock/conversations.ts:346-354`）；unverified 点入口由 `requireVerifiedSession` 引导认证页（mock/users.ts:100-107）。
- **B9 可达性与令牌 ✅** — 气泡方向色 mine=`--color-primary/on-primary`、peer=`--color-surface-variant`（ChatBubble.css:16-31）；在线点 `--color-success`/`--color-text-disabled`/未知灰底问号（OnlineDot.css）；角标 `--color-primary` 底 + `--color-on-primary` 字（chat.css:107-119、UserLayout.css 增量）——全 tokens；新消息播报 `ol role="log" aria-live="polite"`（可打断不打扰，ChatWindowPage.tsx:520-521）。
- **B10 渲染安全与长文本 ✅** — 气泡纯文本 `<p>{content}</p>` React 默认转义，全仓 grep 无 `dangerouslySetInnerHTML` 实际使用（仅 ProductDetailPage.tsx:425 注释说明不使用）；`overflow-wrap:anywhere` 双层（body ChatBubble.css:22 + text :46）+ `min-width:0`（.chat-bubble :8、__body :23）+ `white-space:pre-wrap`（:45），2000 字 320px 结构性保证不溢出。
- **B11 范围核验 ✅** — 25 文件全部在册（见报告头范围核验）；`git diff 168aaa09..HEAD` 无 b1–b3 其余存量触碰；`types.ts` 生成物 hash 与 `pnpm gen:api` 重跑一致（零手改）。

### C. 任务卡验收标准（10 条，含独立复跑）

- **C1 ✅** — 独立复跑：`pnpm build` 零错误（✓ built in 297ms）；`pnpm lint` 0 warnings 0 errors（91 文件 116 规则）；`pnpm gen:api` 幂等：types.ts SHA-256 前后均 `ecf63ef3…3d45`，`git status` 干净零漂移。
- **C2 ✅** — package.json/pnpm-lock 零变更（diff --stat 无）；请求全出自 `src/api/`（pages/components/layouts 零 http/fetch 导入，代码走读确认）；组件层事件名字面量 grep 零命中（`'(message:|conversation:|presence:)[a-z_]+'` 于 pages/components/layouts/stores/hooks，exit 1），事件名全部出自 `WS_EVENTS`。
- **C3 ❌ → B-1** — 4 REST 函数 + 全部 WS 事件载荷逐字段比对通过（见 B1/B2），9002/9003 路径齐备；但 9001 路径存在缺口：商品发布 `image_ids` 校验未拒绝 `purpose=image_message` 图片（契约 openapi.yaml:1170 要求 purpose=product），mock 与契约不同构（详见二、B-1）。
- **C4 ❌ → B-4** — 回环链路本体成立：发送→占位（pending 态）→300ms ACK 落定→800ms 对端回复 NEW→1.6s READ_SYNC 已读勾选（mock/socket.ts:250-292）；`message:error` 就地标红 ✅（超长文本/图片引用无效等 9001 路径可演示，mock/socket.ts:218-240）；但「未读角标」环节在**空会话链路**（商品详情联系卖家→新建会话→首条往来）下角标 +1 不清零，闭环语义破损（详见二、B-4）。
- **C5 ✅** — `RequireStudent` 路由守卫生效（router/index.tsx:53-68 分支结构核实，guards.tsx 管理员→ForbiddenPage 403）；页面内四态二次拦截（B 条目已列）；游客跳 /login 携 from state。
- **C6 ✅** — mock uploads 扩展 `purpose=image_message`（mock/uploads.ts diff：五件套同套校验 + 管理员 9003 按用途分文案，与契约 409 example 逐字一致）；发送经 `uploadImage(file,'image_message')` → SEND `image_id` → mock 归属校验（本人+purpose）→ `imageRefOf` 装配 ImageRef → ChatBubble 渲染 `loading="lazy"` + alt + onError 失败占位（ChatBubble.tsx:56-70）。
- **C7 ❌ → B-2** — 新消息自动滚动 ✅（stick 初始 true，messages effect 滚底 :317-321）；翻更早保持位置 ✅（prevHeight/prevTop 锚定 + rAF 恢复 :420-426）；卸载无悬挂 ✅（B4）；但「**上翻暂停**」失效：滚动监听 effect 依赖 `[]`（:294-307），首挂载时 StateView loading 态不渲染 children（StateView.tsx:26-31 Skeleton 提前 return）→ `listRef.current===null` 直接返回且不再重试 → scroll 监听永不挂载 → `stickToBottomRef` 恒 true → 任意消息状态更新（ACK 300ms/NEW 800ms/READ_SYNC 1.6ms 波次）均强制跳底。mock 演示 100% 可复现：发送一条后立即上翻，1.6s 内三波更新连续拉底（详见二、B-2）。
- **C8 ✅** — 证据链同 A5（语义结构/label 关联/44px/role="alert"/焦点样式/OnlineDot 文本替代）；另：会话卡片 aria-label 含未读数（ConversationListPage.tsx:151-154）、角标数字 aria-hidden 防重复播报（:181）。
- **C9 ✅** — 遗留 #6：Select 内联 `style={{minWidth:'10rem'}}` → `className="order-list__status-select"` + order.css 类（OrderListPage.tsx:144、order.css:73-76，同值迁移视觉零回归）；遗留 #7：`.order-card__counterpart` 补 `overflow-wrap:anywhere`（order.css:167-168）；独立 `fix(order-css)` 提交（7be527a1）便于聚焦复审 ✅。
- **C10 ✅** — 全仓（campus_frontend/src，ts/tsx/css）grep "typing" 仅 2 处命中：`ProductListPage.tsx:161`、`SearchPage.tsx:117`，均为 b2 存量**中文注释**（「用户键入」语境的英文词形），非 WS `typing` 事件引用、非实现、非依赖；b4 新增代码零出现。P2 红线判定见 D1。

### D. 开发上报事项独立判定

- **D1 typing grep 命中 2 处 b2 存量注释 — 结论：不构成 P2 红线违规，处置正确 ✅** — 红线原文（任务卡 §11 / websocket-事件.md:86-88）禁的是「实现或依赖 `typing` 事件」；两处命中为变量命名注释语境的英文词（「与 typing 发生时的 URL 文本签名绑定」指用户键入草稿），与 WS 事件命名空间无关。开发不触碰 b2 存量是正确处置——B11 要求 b1–b3 存量零触碰，为消 grep 命中反而会违反范围纪律；若要清零应由主 agent 决定是否单独立项改注释。
- **D2 开发观察项 8 条逐条评级**：
  1. **回环已读时机裁量（1.6s 自动已读）— 认可裁量**。任务卡/决策点 14 只定 ACK 300ms / NEW 800ms，「已读回执随后」为开放项；1.6s 演示节奏合理（mock/socket.ts:31）。
  2. **WS error 无 fields — 认可（且非裁量，是契约同构）**。websocket-事件.md:190「`message:error` 与 `connect_error` 载荷仅携带 code+message（及可选定位字段）」，mock 实现（mock/socket.ts:94-99）正确。
  3. **窗口内增量 markRead 失败静默 — 认可裁量**。initial 失败有 notice（ChatWindowPage.tsx:124-126），增量失败静默避免聊天流打扰、下次进入自愈，权衡合理。
  4. **peer 摘要 / 角标全量 >100 会话降级 — 建议级（S-1）**。两处 `listConversations(1,100)`（ChatWindowPage.tsx:169、UserLayout.tsx:43）；批次计划风险②已按课程量级（<100 会话/人）定边界，联调不触发，登记备查即可。
  5. **ACK 跨会话竞态丢弃 — 认可裁量**。`key={conversationId}` 重挂载设计下，切窗后旧占位 UI 已销毁，ACK 无处落定；mock 池消息已落库（appendMockMessage 先于调度），重进窗口拉历史自愈，最终一致。
  6. **角标瞬时 +1−1 — 认可裁量（附条件）**。Layout addOne 与窗口 markRead→clearOne 的竞态在 mock 延迟（250ms）下表现为瞬时闪烁，最终一致；**条件**：B-4 修复前，「空会话窗口内到达」场景会退化为 +1 永不清零，修复 B-4 后本裁量才完整成立。
  7. **9002 演示路径需造数 — 认可**。mock 种子卖家池（MOCK_SELLERS 3001–3004）全部 A 校；跨校 9002 需注册 B 校学生后发起会话（b2 造数惯例），路径可达非缺陷，属演示准备事项。
  8. **第 9 个 refine 提交 — 不超范围 ✅**。任务卡「实施顺序」8 步为**建议**提交粒度（原文「建议提交粒度」），非上限约束；refine 提交（8a86dae3）单行去除 generic `<span>` 上的 `aria-label` 反模式（数字可见文本并入 NavLink 可读名），属质量收尾而非新范围；B11 范围核验以文件集为准（通过），提交数不构成违规。

## 二、阻断项汇总

### B-1 mock uploads `isOwnedUpload` 未随 purpose 扩展收窄（A4 / C3）

- **现象**：上传 `purpose=image_message` 聊天图后，将该图片 id 提交商品发布 `image_ids`，mock 归属校验通过（不抛 9001）；真实后端按契约会拒绝。
- **判定依据**：契约 `openapi.yaml:1170-1171`「`image_ids` 归属（须本人 `purpose=product` 上传）」；mock 实现 `mock/uploads.ts:86-88` `isOwnedUpload` 仅校验 `id+ownerId` 无 purpose 条件（消费方 `mock/products.ts:467`）。b2 单一 purpose 时代该函数天然满足契约，b4 引入 `image_message` 维度后未同步收窄——属本批变更引发的存量契约回归，破坏 A4「mock 与契约一致（联调前置保障）」：联调时前端行为与后端 9001 分歧。
- **最小修复方向**：`isOwnedUpload` 增加 `item.purpose === 'product'` 条件（`isOwnedChatImage` 已有同款先例，mock/uploads.ts:94-97）。

### B-2 聊天窗口滚动监听永不挂载，「上翻暂停自动滚动」失效（C7 / 任务卡交付物 2）

- **现象**：进入聊天窗口后向上翻阅历史，任何消息状态更新（自己发送的 ACK 落定 300ms、对端回复 NEW 800ms、READ_SYNC 已读勾选 1.6s）都会把视口强制拉回底部。
- **判定依据**：`ChatWindowPage.tsx:294-307` 滚动监听 effect 依赖 `[]`，首次运行时 `loading=true` → StateView 渲染 Skeleton 不渲染 children（`StateView.tsx:26-31`）→ `listRef.current===null` → 直接 return 且无清理函数，此后不再重试；`stickToBottomRef` 初始 true（:109）永远无人翻转 → `:317-321` messages effect 每次更新均 `scrollToBottom()`。任务卡交付物 2 明确要求「`NEW` 到达自动滚动到底部（用户上翻时暂停，`scrollTop` 阈值判定）」，验收 C7「上翻暂停」未达成；mock 演示链路（发送→回环三波更新）100% 可复现。
- **最小修复方向**：滚动监听 effect 依赖改为 `[loading]`（loading 翻 false 后重挂一次即取得 listRef），或依赖 `[messages === null]`；挂载后先同步一次贴底判定。

### B-3 「加载更早消息」页码翻页在并发新消息下重复（B6）

- **现象**：会话 >20 条时，窗口停留期间收到新消息后再点「加载更早消息」，prepend 的页与已加载头部出现重叠 id → 消息重复渲染 + React duplicate key（`server-{id}`）警告。
- **判定依据**：`ChatWindowPage.tsx:412` `listMessages(conversationId, page + 1)` 按页号拉取；新消息使后端倒序分页 total 增大、页边界右移，page+1 首元素与已加载最旧元素重叠（例：初始 page1=[25..6]，期间到达 id26，此时 page2=[6..1]，id 6 重复）；` :416-419` 直接 prepend 无去重。任务卡审查重点 B6 原文「向上翻页不重不漏」。mock 种子仅 4 条（pages=1）不暴露，int4 联调「历史消息分页 >20 条 + 双账号互发」用例下必现。
- **最小修复方向**：prepend 前按服务端 id 过滤已存在项（`data.items.filter(m => !prevIds.has(m.id))`）；根治可改 before-id 游标翻页（超出本卡范围，联调阶段再议）。

### B-4 空会话首条对端回复不触发增量已读上报，未读角标虚高不清零（B7 / C4 / FR-CHT-05）

- **现象**：商品详情「联系卖家」→ 新建空会话 → 我方发首条 → mock 对端 800ms 自动回复：消息已在窗口内可见，但导航角标 +1 且不再清零；返回会话列表该会话显示 1 条未读（刚看过）；mock 池 `readAt` 保持 null，下次全量拉取仍未读。
- **判定依据**：`ChatWindowPage.tsx:146-150` 仅 `data.items.length > 0` 时置 `initialMarkReadDoneRef=true` 并上报（空会话跳过）；`:250-253` NEW 到达的增量上报被 `if (initialMarkReadDoneRef.current)` 拦截 → 空会话场景恒不触发；`UserLayout.tsx:69-75` 角标增量无窗口内过滤（依赖窗口 markRead 清零，而清零未发生）。违反 FR-CHT-05「进入会话上报已读，未读数实时清零」语义与 C4「未读角标闭环」、B7「增量与全量最终一致」（在窗口打开场景下两路一致的值均错误）。C4 演示链路（空会话分支）可复现。
- **最小修复方向**：NEW handler 去除 `initialMarkReadDoneRef` 条件、无条件 `reportRead(false)`（markRead 缺省上报最新消息，幂等无害）；或进窗时无条件置 `initialMarkReadDoneRef=true`（空会话首次 NEW 即走增量路径）。

## 三、建议项汇总

- **S-1 会话全量拉取上限 100 条的降级口径登记**（ChatWindowPage.tsx:169 peer 摘要、UserLayout.tsx:43 角标聚合）：>100 会话时 peer 摘要降级「会话」、角标遗漏——课程量级不触发（批次计划风险②），建议代码注释或看板登记边界，联调/演示前无需改。
- **S-2 消息区 aria-live 播报粒度可细化**（ChatWindowPage.tsx:520-521）：`role="log"` + `aria-live="polite"` 达标，但 prepend 历史与 ACK 状态更新也可能触发播报；可加 `aria-relevant="additions"` 收窄为新增播报（可选）。
- **S-3 ACK 落定更换 key 引起气泡 DOM 重建**（ChatWindowPage.tsx:202 `key: server-${message_id}`）：图片消息乐观占位→落定会重挂 `<img>` 闪一次重载；可保留 `local-${clientMsgId}` 为稳定 key（可选）。
- **S-4 真实路径 socket 重建丢弃既有订阅**（socket.ts:120-125 `removeAllListeners`；:174-176 `socket===null` 时订阅返回 noop）：当前生命周期时序（Layout 先 init 后页面订阅）与 mock 模式不受影响，但 token 变更触发幂等重建时旧监听静默丢失——int4 联调注意，必要时改为订阅表桥接（登记备查）。

## 四、动态验证记录

| 命令（campus_frontend/，pnpm） | 结果 | 关键数字 |
| --- | --- | --- |
| `pnpm build`（tsc + vite） | ✅ 零错误 | ✓ built in 297ms；ChatWindowPage/ConversationListPage/conversations 独立 chunk 证实路由分割 |
| `pnpm lint`（oxlint） | ✅ 0/0 | 91 文件 · 116 规则 · 46ms |
| `pnpm gen:api` 幂等 | ✅ 零漂移 | types.ts SHA-256 前后一致 `ecf63ef3…3d45`；`git status --porcelain src/api/types.ts` 空 |
| grep `typing`（src 全仓 ts/tsx/css） | ✅ 无事件引用 | 仅 2 处 b2 存量中文注释（ProductListPage.tsx:161 / SearchPage.tsx:117） |
| grep 事件名字面量（pages/components/layouts/stores/hooks） | ✅ 零命中 | `'(message:\|conversation:\|presence:)[a-z_]+'` exit 1 |
| grep `dangerouslySetInnerHTML` | ✅ 无实际使用 | 仅 1 处注释说明不使用 |
| grep 硬编码色值（4 个新增/改动 CSS） | ✅ 零命中 | #hex / rgb( 均无 |
| grep `: any \| as any`（b4 新增 9 个 ts/tsx） | ✅ 零命中 | socket.ts:177 为注释 |
| `git diff --stat 168aaa09..HEAD` | ✅ 范围内 | 25 文件 +3362 −30，逐文件对册无越界 |
| `git show 8a86dae3` | ✅ 单行 refine | UserLayout.tsx 1 insertion 1 deletion |

## 五、总结论

**本轮 4 阻断 / 4 建议。**

整体质量高：api/socket 封装与 WS_EVENTS 双源一致、mock 回环时序同构、卸载卫生与发送竞态处理扎实、可达性与令牌纪律全绿、动态验证四件套零瑕疵。四处阻断均为局部确定性缺陷：B-1（mock 契约回归，一行修复）、B-2（effect 依赖一行级修复，mock 100% 可复现）、B-3（prepend 去重一行级修复，联调必现）、B-4（条件移除一行级修复，演示链路可复现）——均为最小修复方向明确的小改动，不涉及架构返工。

**结论：不可进入复审**，待开发 agent 修复 B-1～B-4 后提交第 2 轮聚焦复审（建议聚焦复验四项 + 回归 C1 三件套）；建议项 S-1～S-4 可由开发自行裁量或随复审一并处理（均不阻断）。

---

# R2 复审（聚焦复审，同源审查者）

_审查对象：feat/fe/b4-chat-ui `1efa0198..95c403ca`（恰 2 提交：22c94f95 B-1 / 95c403ca B-2+B-3+B-4；恰 2 文件 +25/−12，工作区干净）· 复审 agent：R1 阻断判定者同源实例 · 日期：2026-10-26 · R1 原文不动，本节为追加_

## R2-1 阻断逐条复核（读 diff + 源码上下文，不依赖修复方自述）

- **B-1 ✅ 已消除** — `mock/uploads.ts:89-94`：`isOwnedUpload` 增加 `item.purpose === 'product'` 条件，与 R1 指认点和最小修复方向一致，与 `isOwnedChatImage`（:96-99）口径对齐。缺陷路径封死验证：`purpose=image_message` 上传记录不再通过商品发布 `image_ids` 归属校验（消费方唯一：`mock/products.ts:467` 发布/编辑路径 → 9001 复演恢复，与契约 openapi.yaml:1170 同构）。
- **B-2 ✅ 已消除** — `ChatWindowPage.tsx:296-310`：`listEmpty = messages == null || messages.length === 0`，滚动监听 deps `[]` → `[loading, listEmpty]`。挂载路径逐态推演：loading 态（children 不渲染，listRef null，提前 return）→ 非空加载成功（loading true→false 触发重跑，ol 已渲染，挂监听 ✅）；**空会话 → 发首条**（listEmpty true→false 触发重跑，恰为 B-4 链路 ✅）；error 态 → 重试成功路径同覆盖 ✅。上翻暂停恢复：scroll 事件实时翻转 `stickToBottomRef`，消息更新仅在贴底时滚底。
- **B-3 ✅ 已消除** — `ChatWindowPage.tsx:420-430`：prepend 前构建 `prevIds`（`filter((id): id is number => id != null)` 类型谓词，乐观占位 id=null 天然排除），`data.items.filter(m => !prevIds.has(m.id))` 去重后反转 prepend。边界右移 k 条时恰好过滤 k 条重叠，无重无漏（多页推演至最旧端覆盖完整）。
- **B-4 ✅ 已消除** — `ChatWindowPage.tsx:250-252`：NEW handler 去除闸门，无条件 `reportRead(false)`；初始加载路径不动（ref 仍防 StrictMode 重复首报）。链路闭环验证：空会话 → 我方发首条（B-2 修复保证此时滚动监听已挂）→ 对端回复 NEW → 无条件 markRead（缺省=最新）→ 成功后 `clearUnread` 清导航角标、mock 池 `readAt` 置位（全量口径同步归零）——R1 指认的「角标 +1 永不清零」路径封死。

## R2-2 修复引入新问题核查

- **B-2 重挂载副作用：无** — React effect 语义先 cleanup（上一次闭包 `removeEventListener`）后 setup；上次 `listRef` 为 null 的运行无监听也无 cleanup；挂上后 deps 再变（仅 error→重试的 loading 翻转，`listEmpty` 非空后单调 false）均对称换绑，无重复绑定、无泄漏。
- **B-3 去重对合法边界：无误伤** — 翻页自身无重叠时（无并发新消息）filter 不删任何项（服务端分页天然不重复）；乐观占位转正后 id 虽入 prevIds，但 loadEarlier 拉取的是更早页、不含最新端消息，无冲突；全部重叠时 earlier 为空数组、prepend 无变化，锚定恢复 `scrollTop = scrollHeight − prevHeight + prevTop` 中高度差为 0，视口不动，无害。
- **B-4 无条件上报对高频 NEW：行为可接受** — 每条到达消息触发一次 markRead（幂等、缺省=最新，真实后端单事务幂等置已读）；请求量与消息条数线性，聊天量级下无正确性问题，不做批量合并（YAGNI）；markRead 成功方 clearUnread，失败静默下次自愈（R1 已认可的裁量 3）。READ_SYNC 回环 reader_id=me 被 ChatWindowPage:258 过滤，不误更新自己的已读勾选。
- **B-1 收窄对既有路径：零回归** — `UPLOADS` 为空数组初始化（`mock/uploads.ts:31`），无预置种子记录；全部记录经 `mockUploadImage` 写入且带 purpose 字段（:79），product 上传记录恒满足新条件；消费方仅 products.ts:467 一处，聊天侧走 `isOwnedChatImage` 不受影响。

## R2-3 裁量偏离判定（2 处）

- **偏离 1（B-2 deps 补 `listEmpty`）：合理完备化，采纳 ✅** — R1 方案 `[loading]` 确实不完备：StateView 的 **empty 分支**（`StateView.tsx:47-53` Empty 提前 return）同样不渲染 children，空会话在 loading 结束后 listRef 仍为 null——而「空会话 → 发首条」恰是 B-4 修复链路。修复方补 `listEmpty` 封住该缺口，且不引入新风险（见 R2-2）。此偏离优于 R1 原方案。
- **偏离 2（不采纳「挂载后先同步一次贴底判定」）：论证成立，采纳 ✅** — 该建议在 R1 即为可选括号项；修复方论证正确：滚动监听 effect 声明先于自动滚动 effect，挂载即同步 onScroll 会以 `scrollTop=0`（编程滚底前）计算，历史消息 `scrollHeight − clientHeight ≥ 80` 时误判 stick=false，破坏「初始加载后首次到底」；`stickToBottomRef` 初始 true（:109）已覆盖首滚需求。不采纳无副作用。

## R2-4 回归复跑记录

| 项 | 结果 | 关键数字 |
| --- | --- | --- |
| 范围核验 `git diff 1efa0198..HEAD --stat` | ✅ 恰 2 文件 | uploads.ts +4/−2 · ChatWindowPage.tsx +21/−10，合计 +25/−12；工作区干净 |
| `pnpm build` | ✅ 零错误 | ✓ built in 197ms |
| `pnpm lint` | ✅ 0/0 | 91 文件 · 116 规则 |
| `pnpm gen:api` 幂等 | ✅ 零漂移 | types.ts SHA-256 `ecf63ef3…3d45`，与 R1 基线逐字一致；`git status --porcelain` 空 |
| 注释措辞核查 | ✅ | B-4 注释无 `initialMarkReadDoneRef` 字样；B-1/B-4 注释仅措辞更新，同 hunk 无逻辑变化 |

## R2-5 结论

**R1 四项阻断（B-1/B-2/B-3/B-4）全部消除，零新增阻断、零新增建议**（S-1～S-4 维持 R1 原状，不阻断、可裁量）。两处裁量偏离均判定为合理（偏离 1 优于 R1 原方案）。回归三件套全绿、契约类型零漂移、范围恰 2 文件无越界。

**b4fe 端可判「零阻断待汇合」。**

---

# R3 复审（G1 建议修复聚焦复审，同源审查者）

_审查对象：feat/fe/b4-chat-ui `8c5ae100..1c2a24f0`（恰 3 提交：78d75f9b S-1 / c951b7d8 S-2+S-3 / 1c2a24f0 S-4；恰 4 文件 +70/−14，工作区干净）· 复审 agent：R1/R2 判定者同源实例 · 日期：2026-10-27 · R1/R2 原文不动，本节为追加_

## R3-1 建议项逐条复核（读 diff + 源码 + 走查脚本独立复跑，不依赖修复方自述）

- **S-1 ✅ 落地合格** — 常量 `CONVERSATIONS_FULL_SCAN_PAGE_SIZE = 100` 定义于 `api/conversations.ts:22-30`（api 层单一事实源），注释完整登记降级语义（契约无会话详情单接口、>100 时 peer 摘要退化「会话」/第 101+ 未读不进全量基线、message:new 增量补齐、课程量级依据批次计划风险②）；消费恰两处：`ChatWindowPage.tsx:175`（peer 摘要）与 `UserLayout.tsx:46`（角标聚合）——与 R1 S-1 指认的两处逐点对应；魔法数 `listConversations(1, 100)` 全涉案文件零残留（静态断言 + 复审者独立 grep 交叉一致）；参数仍 (1,100)，行为零变化。
- **S-2 ✅ 落地合格** — `ChatWindowPage.tsx:537-541`：`aria-relevant="additions"` 与 `aria-live="polite"` 同挂于消息列表 `<ol role="log">`。语义正确：ARIA 隐式 relevant 含 "text"，显式收窄为 "additions" 后仅新增节点播报——NEW 追加播报保留，ACK 落定/READ_SYNC 勾选/prepend 引发的既有节点文本变更不再播报，与 R1 S-2 方向一致（「收窄为新增播报」原文兑现）。
- **S-3 ✅ 落地合格** — ACK 归约块（`ChatWindowPage.tsx:203-213`）**零 `key:` 写入**（grep 全文件 key 赋值恰 3 处：:344 占位 `local-${clientMsgId}` / :245 NEW `server-${message_id}` / :616 历史 `server-${message.id}`，归属正确，与修复方静态断言一致）。前缀互斥论证复审成立：自己消息全生命周期恒 `local-`（占位建立→落定仅更新 id/createdAt/status），对端与历史恒 `server-`；NEW handler 过滤 `sender_id === meId` 保证同挂载内无同消息双 key；UUID 唯一性保证连续发送不冲突。已读勾选（READ_SYNC）与失败标红（ERROR）归约均不触碰 key，经 props 变化驱动 ChatBubble 组件复用重渲染——无副作用。
- **S-4 ✅ 落地合格** — `api/socket.ts:114-125,148-153,196-215` 注册表逻辑逐行推演完备：①登记先于实例绑定（断连期间 socket=null 时订阅入表、重连后生效）；②重挂在 `teardownRealSocket`（removeAllListeners+disconnect）之后执行，新实例零监听起步，无双份；③解绑 `set.delete` + 模块级 `socket?.off` 对称——重挂后 off 命中当前实例、断连期间 off 为 no-op 且表已删（重连不复活）、重复调用幂等；④StrictMode 双挂载为不同函数引用、双 Set 条目对称消长；⑤mock 路径不经本表（USE_MOCK 分支提前 return）；⑥与既有幂等连接语义无冲突，connect_error 令牌失效链（disconnect → 表保留 → 重登重挂）语义正确。**运行时实证（复审者独立执行）**：以当前 HEAD 源码重新打包（rolldown v1.2.14）产物与修复方预构建产物 SHA-256 **逐字节一致**（out-real `8b57b11c…`/out-mock `b999cc98…`），证明走查结果即当前 HEAD 行为；复跑真实路径 5 场景 **13 断言全绿**（幂等重建重挂/断连期间订阅/解绑幂等对称/双订阅无双份/emit 转发；场景 1、2 含修复前「订阅静默丢失」「noop 解绑」对照）+ mock 断连重连 5 场景 **6 断言全绿**（基线/重连恢复/跨重连解绑/双订阅双解绑对称/幂等 connect 单次投递）。

## R3-2 修复引入新问题核查：无

- 注册表与幂等连接语义：teardown 先行保证重挂不叠加；`RealEventHandler`（payload: never）逆变与 mock/socket.ts:57 同款先例，无新 cast 面。
- 解绑时序三窗口（挂旧实例→重建→卸载 / 断连期间订阅→断连期间卸载 / 重复 unsub）推演均无泄漏、无双份。
- key 稳定化：组件复用下图片不闪重载（S-3 目标达成路径成立），勾选/标红经 props 重渲染不受影响。
- S-1 常量化纯重命名，行为零变化（lint/build/grep 三重验证）。

## R3-3 裁量判定（3 项均采纳）

- **S-1 范围扩展（+conversations.ts、UserLayout.tsx 两文件）：合理闭环 ✅** — R1 S-1 原文即指认「两处 `listConversations(1,100)`」（ChatWindowPage peer 摘要 + UserLayout 角标聚合），消除魔法数必然触及两个消费文件；两文件均在 b4 交付物集内（非 b1–b3 存量），不违 B11。常量置于 api/conversations.ts 与「请求只出自 src/api/」同层，位置恰当。
- **S-2 语义注记（role="log" 隐式 relevant 为 additions text）：准确 ✅** — 与 ARIA 规范一致，显式收窄即 R1 原方案。
- **S-3 验证手段降级（静态断言 + React 协调语义论证，DOM 断言移交 int4）：可接受 ✅** — 项目无测试框架，引入即违反「新增依赖为零」验收红线（C2）；静态断言已经复审者独立 grep 交叉验证一致；key 唯一性前提下「key 不变 → 组件实例复用」的协调语义论证成立；DOM 级稳定性与 S-4 真实 socket.io 行为同场移交 int4（联调已有「WS 代理升级 + 双账号互发」用例天然覆盖），登记合理。

## R3-4 回归复跑记录

| 项 | 结果 | 关键数字 |
| --- | --- | --- |
| 范围核验 `git diff 8c5ae100..HEAD --stat` | ✅ 恰 4 文件 | conversations.ts +9 · socket.ts +49/−8 · UserLayout.tsx +9/−2 · ChatWindowPage.tsx +17/−4，合计 +70/−14；工作区干净 |
| `pnpm build` | ✅ 零错误 | ✓ built in 175ms |
| `pnpm lint` | ✅ 0/0 | 91 文件 · 116 规则 |
| `pnpm gen:api` 幂等 | ✅ 零漂移 | types.ts SHA-256 `ecf63ef3…3d45`，与 R1/R2 基线逐字一致；`git status --porcelain` 空 |
| 组件层事件名字面量 grep | ✅ 零命中 | pages/components/layouts/stores/hooks，exit 1 |
| static-assert.mjs（S-1/S-2/S-3） | ✅ 16/16 | 魔法数零残留、属性在位、key 写入恰 3 处、前缀互斥 |
| 走查产物一致性 | ✅ 逐字节一致 | 当前 HEAD 重打包（rolldown 1.2.14）= 预构建产物（SHA-256 双双相同） |
| out-real.mjs 复跑（S-4 真实路径） | ✅ 13 ok / 0 FAIL | 5 场景含修复前行为对照断言 |
| out-mock.mjs 复跑（mock 断连重连） | ✅ 6 ok / 0 FAIL | 5 场景（重连恢复/解绑对称/幂等单投递） |

## R3-5 结论

**G1 建议修复 S-1～S-4 全部落地合格，零新增阻断、零新增建议。** 三项裁量（S-1 范围扩展、S-2 语义注记、S-3 验证降级移交 int4）均判定采纳。回归三件套全绿、契约类型零漂移（与 R1 基线一致）、范围恰 4 文件无越界、走查凭据经复审者以当前 HEAD 独立重打包复跑确认。

**b4fe 端维持「零阻断待汇合」。**（遗留移交 int4 一项：S-3 DOM 稳定性与 S-4 真实 socket.io 行为的真实浏览器复核，联调用例已天然覆盖，无需单独立项）

---

# R4 复审（联调分诊 F4 聚焦复审，同源审查者）

_审查对象：integration/b4-chat @ a51fbdc0 内提交 `743d001f`（campus_frontend/vite.config.ts 单文件 +52/−0，仅 /socket.io 代理项；/api 原样）· 复审 agent：R1–R3 判定者同源实例 · 日期：2026-10-27 · R1–R3 原文不动，本节为追加 · 复审场所：`.worktree/int4`（b4fe worktree 已随并入清理）_

## R4-1 逻辑正确性（vite 8 源码级独立核对）

- **`removeAllListeners('error')` 时序论证：成立 ✅（独立核对，非采信自述）** — int4 `node_modules/vite/dist/node/chunks/node.js:19928-19943`（vite 8.3.4，rolldown 打包产物）源码顺序：`createProxyServer(opts)` → `if (opts.configure) opts.configure(proxy, opts)` → `proxy.on("error", …vite 自带监听…)`。configure 确在 vite 自带 error 监听注册**之前**同步调用——configure 内同步 removeAllListeners 摘不到尚未注册的 vite 监听，`setImmediate` 推迟到下一轮事件循环（proxyMiddleware 同步初始化含 vite 监听注册已全部完成）后摘除再接管，时序正确。dev server 从启动到首个代理请求必然跨越多轮事件循环（HTTP listen 异步），无竞态窗口；摘除与重挂为同一同步块，中间无 IO 事件可插入。
- **非断连类错误仍可见可诊断：是 ✅** — 接管版 onError 仅对 `code === 'ECONNRESET' || code === 'EPIPE'` 走 debuglog 静默并 return；其余错误按 vite 原版两分支输出：HTTP（`'req' in res`）`http proxy error: ${url}\n${err.stack}` + `!headersSent && !writableEnded` → 502 text/plain end；ws `ws proxy error:\n${err.stack}` + `res.end()`——兜底行为与 vite 默认**逐分支同构**（源码对照）。
- **502 / socket.end 兜底与 vite 默认一致：是 ✅** — 守卫条件（`!res.headersSent && !res.writableEnded`）与响应写法（`writeHead(502, {'Content-Type':'text/plain'}).end()` / `res.end()`）逐字对齐 vite node.js:19933-19940。
- **附带确认**：`removeAllListeners('error')` 仅摘 error 事件——vite 另挂的 `proxyReqWs` 内 socket error 监听（`ws proxy socket error:` 输出）不受影响，目标后端 socket 层错误仍按 vite 原样报告；摘除与重挂之间不存在「error 无监听即 EventEmitter 抛出」的窗口（重挂同步完成，此前窗口内 vite 监听在场）。
- **debuglog 开关实测 ✅** — 复审者以 `node -e` 实测：`debuglog('vite-ws-proxy')` 命名空间合法不抛错、默认静默；`NODE_DEBUG=vite-ws-proxy` 时输出 `VITE-WS-PROXY <pid>: …`。注释「console.debug 实为 console.log 无法静默，故用 debuglog」的选型理由成立。
- **记录一处微小差异（不构成问题）**：接管后非断连错误的输出通道由 vite 的 `config.logger.error`（红色高亮 + timestamp）变为 `console.error`（无高亮无时间戳），url/stack 内容等价、可诊断性保留——dev-only 噪声治理的合理代价，注释「同款输出」按内容语义成立。

## R4-2 影响面

- **仅 /socket.io 项 ✅** — diff 确认 `configure: takeoverWsProxyErrors` 只挂在 `/socket.io` 代理项，`/api` 项零改动；`HttpProxy` 为 type-only import（`import type`），不引入运行时依赖。
- **build 产物零引用 ✅（独立 grep）** — dist 分模式精确核验：`takeoverWsProxyErrors` / `vite-ws-proxy` / `node:util` 三模式 grep 全部零命中（exit 1）；`removeAllListeners` 在 dist/assets/index-*.js 的出现系 socket.io-client Emitter 原型与本仓 api/socket.ts teardownRealSocket 的合法运行时代码，与 vite.config 无关。
- **回归复跑 ✅** — `pnpm build` 零错误（187ms）；`pnpm lint` 0/0（91 文件）；`pnpm gen:api` 幂等（types.ts SHA-256 `ecf63ef3…3d45`，与 R1/R2/R3 基线**完全一致**——int4 契约同一冻结 0.5.0）；工作区干净。

## R4-3 可维护性与授权范围

- **注释充分 ✅** — 覆盖噪声背景（客户端 disconnect 刷 15 次 ECONNRESET/EPIPE、功能零影响）、debuglog 选型理由（console.debug 无法静默）、setImmediate 摘除的原因（vite 注册顺序 + 固定 logger.error 无法按类别抑制）、授权依据（用户裁定、仅限本文件本代理项）、「仅 dev server 不进产物」边界；`econnreset` 专用事件监听（vite 未挂、本无输出）亦有语义注释。后人可据此理解为何摘除 vite 自带监听。
- **未越出授权范围 ✅** — 提交 743d001f 单文件 +52 行、仅 /socket.io 代理项一个 configure 挂载点；b0fe「/socket.io 代理（ws: true）零改动」约束经用户裁定解除仅限本项，`ws: true`、target、changeOrigin 等原有配置逐字未动。

## R4-4 结论

**F4 修复合格：逻辑正确（vite 8 源码级独立核对成立）、影响面受控（仅 /socket.io、产物零引用）、可维护性充分（注释完整）、未越授权范围。零新增阻断、零新增建议。** b4fe 侧其余部分（R1–R3 已裁定的全部内容）不受影响；运行期噪声消除的最终确认按修复方声明由联调重启 dev server 后复测（复审者静态与构建层已独立验证）。

---

# R5 复审（联调 R2 分诊续补 F7 聚焦复审，同源审查者）

_审查对象：integration/b4-chat @ e4187a5d 内提交 `26017069`（campus_frontend/vite.config.ts 单文件 +40/−9，仅 /socket.io 代理项）· 复审 agent：R1–R4 判定者同源实例 · 日期：2026-10-27 · R1–R4 原文不动，本节为追加_

## R5-1 源码级独立核对（方法同 R4，非采信自述）

- **挂载点确认 ✅** — vite 8.3.4 产物 `node.js:19945-19950`：vite 在 `proxy.on("proxyReqWs", …)` 钩子内对**客户端 socket** 另挂独立 error 监听（`config.logger.error("ws proxy socket error:…")`），与 F4 接管的 proxy `'error'` 事件（:19930）为**两个独立通道**——F4 不覆盖该通道，F7 补此缺口，定位准确。
- **触发时序逐点确认 ✅（http-proxy ws stream 函数，node.js:19556-19585）** — 关键顺序：`:19559-19561` `socket.on("close", …cleanUp…)` → `:19562` `socket.on("error", cleanUpProxySockets)`（**http-proxy 功能清理监听**）→ `:19585` `server.emit("proxyReqWs", …)`。emit 后监听按注册顺序同步触发：本方钩子（configure 时注册、先）快照 `socket.listeners('error')` → vite 钩子（proxyMiddleware 注册、后）挂日志监听；`setImmediate` 回调运行时全部监听就位，仅摘「快照之后新增」= vite 日志监听，`cleanUpProxySockets` 按身份保留。修复方声称的时序链**逐行核实成立**。
- **「快照 + 仅摘新增」与 F4 `removeAllListeners` 手法差异的必要性：成立 ✅** — proxy emitter 的 error 通道上仅 vite 一个日志监听（F4 全摘安全）；客户端 socket 上除 vite 日志监听外还有 http-proxy 功能清理监听（及可能的 node 内部监听），全摘会破坏清理路径——快照按身份摘除是必要且保守正确的（快照时刻之前的一切监听一律保留，只可能多保留、不可能误摘功能监听；vite 监听与本方监听同一次 emit 同步块内注册完毕，setImmediate 必在其后，无漏摘窗口）。
- **「error 后必跟 close、清理另有 close 兜底」论证确认 ✅** — `cleanUpProxySockets` 同时挂于 close（:19559）与 error（:19562）双事件，Node 流语义 error 后必触发 close——即便极端情况下 error 侧监听异常，close 侧清理兜底仍在；本修复实际未触碰该监听，双保险完备。

## R5-2 正确性核查

- **非断连错误仍可见 ✅** — 接管版 socket error 监听仅对 ECONNRESET/EPIPE 走 debuglog 静默，其余 `console.error("ws proxy socket error:\n${err.stack}")`——与 vite 原行为同款输出（该通道 vite 原本仅日志、无其他兜底动作，接管版如实复刻，无兜底丢失）。
- **close 兜底路径不受影响 ✅** — 摘除仅限 error 事件上的 vite 日志监听，`socket.on("close", …)` 清理链原样保留（源码 :19559-19561）。
- **与 F4 通道无双重静默/遗漏 ✅** — 两通道事件源不同：客户端 socket error 不经 `onOutgoingError` 冒泡到 proxy `'error'`（该冒泡仅 proxyReq/proxySocket outgoing 路径，:19601-19605），socket 通道由 F7 接管、emitter 通道由 F4 接管，互不重叠；vite 对 ws 的日志监听恰两处（:19930 与 :19945），F4+F7 全覆盖无遗漏。`isClientDisconnect` 谓词提取为共享函数，两通道静默口径一致。
- **每连接隔离 ✅** — 每次 ws 升级一个新 socket，快照/摘除/挂静默各自独立，无跨连接监听累积。

## R5-3 影响面与回归

| 项 | 结果 | 关键数字 |
| --- | --- | --- |
| 范围 | ✅ 仅 /socket.io 项 | vite.config.ts 单文件 +40/−9；/api 项与 F4 已接管内容外的配置零改动；工作区干净 |
| `pnpm build` | ✅ 零错误 | ✓ built in 204ms |
| `pnpm lint` | ✅ 0/0 | 91 文件 · 116 规则 |
| `pnpm gen:api` 幂等 | ✅ 零漂移 | types.ts SHA-256 `ecf63ef3…3d45`，与 R1–R4 基线完全一致 |
| dist 零引用 grep | ✅ 四模式零命中 | takeoverWsProxyErrors / vite-ws-proxy / node:util / proxyReqWs 均 exit 1 |

## R5-4 结论

**F7 修复合格：vite 8 源码级独立核对成立（挂载点、触发时序、功能监听保留论证逐行核实）、两通道接管无交叉无遗漏、影响面受控（单文件、产物零引用）、回归全绿。零新增阻断、零新增建议。** `type ErrorListener` cast 仅过 node 类型边界（listeners() 返回 Function[]），与既有先例同风格，不构成问题；运行期 `ws proxy socket error` 噪声消除由联调复测最终确认（复审者已完成源码与构建层独立验证）。
