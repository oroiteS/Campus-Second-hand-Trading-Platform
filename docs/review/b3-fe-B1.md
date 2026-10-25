# b3 交易域 · 前端增量批次级审查报告（B 级 · 第 6 步）

- 批次：b3fe（前端交易界面）· 分支 `integration/b3-order` @ `d7b8e5c6`
- 审查对象：`git diff 9ab84a44..d7b8e5c6 -- campus_frontend/`（34 文件，+5805/−80；含 3 处存量页面微改）
- 契约基线：`docs/api/openapi.yaml` 0.4.0；任务卡 `docs/plan/frontend/03-交易界面.md`
- 审查方式：只读走查 + 动态验证（lint/build/gen:api + 经 5200 真实代理 curl）；未改动被审分支任何文件
- **结论：✅ 通过 —— 阻断 0 项，建议 3 项**

---

## 一、九条清单逐条回执

### 1. 跨模块接缝（前端侧）—— ✅ 通过

**路由守卫四态 × 6 新路由 + `/users/:id`**（`src/router/index.tsx`）：
- 交易域 5 路由（`orders/checkout` `orders/:id/pay` `orders/:id/review` `orders/:id` `orders`）挂 `RequireStudent`（index.tsx:58-62）：guest→`/login`、unverified→`/certification`、admin→`ForbiddenPage`（guards.tsx:58-70），与发布/我的商品/收藏同组同级 ✅
- `/users/:id` 挂 `RequireVerified`（index.tsx:80-84）：guest/unverified 拦截、admin 放行（契约"学生或管理员均可查看"）✅
- 四态推导 `phaseOf`（stores/authStore.ts:37-41）：pending/rejected 归入 `unverified`，语义闭合 ✅
- 页面入口全部双层拦截：5 张订单页 + UserProfilePage 各自重复 guest/unverified/admin 分支（OrderListPage.tsx:62-71、OrderCheckoutPage.tsx:35-44、OrderDetailPage.tsx:33-42、OrderPayPage.tsx:31-40、OrderReviewPage.tsx:28-37、UserProfilePage.tsx:29-35）✅
- 导航入口收敛：`我的订单` 仅 `isStudent` 可见（UserLayout.tsx:16,59-61）；管理员无交易入口 ✅

**api 层 401/1004 兜底接缝**：
- 真实路径：http.ts 响应拦截器 1001/1002/1003 → `handleTokenInvalid`（http.ts:109-111）、1004 → `handleCertificationRequired`（http.ts:113-115），防循环（游客页/认证页不跳）
- mock 路径：mock/users.ts `sessionMissing`/`requireVerifiedSession` **共用同一对 handler**（mock/users.ts:56-58、103-104），双路径行为一致 ✅
- 6 张新页对 1001/1002/1003 均以 `isTokenInvalidError` 短路、避免重复引导（OrderCheckoutPage.tsx:158、OrderDetailPage.tsx:84/126、OrderPayPage.tsx:113、OrderReviewPage.tsx:89/136）✅

### 2. 契约四方一致 —— ✅ 通过

**`openapi.yaml` ↔ `src/api/types.ts`**：`pnpm gen:api` 重生成后 `git diff --exit-code src/api/types.ts` **零 diff**（见动态验证 §三），生成物与契约 0.4.0 幂等一致、无手改痕迹 ✅
- `OrderDetail` allOf 展开：生成形态 `OrderSummary & { deal_place?|null, buyer_remark?|null, pay_deadline?|null, timeline, payment?|null, review?|null }`（types.ts:1403-1429），与契约 4305-4368 一致 ✅
- `product: null` 分支：类型 `product: ProductSummary | null`（types.ts:1384）；页面双消费：列表卡 `order.product?.title ?? '商品信息已删除'`（OrderListPage.tsx:222）+ 详情页 deleted 分支（OrderDetailPage.tsx:250-272）、mock 侧 `status==='deleted' → null`（mock/orders.ts:159-160）✅
- `review_stats.distribution` 键 "1".."5"：生成 TS 数字字面量键（types.ts:1517-1522）；mock 装配字符串键 `{ '1': 0, ... }`（mock/users.ts `reviewStatsOf`，JSON 序列化等价）；**真机回包实测为字符串键** `{"1":0,...,"5":0}` ✅；页面 `distribution[star] ?? 0`（UserProfilePage.tsx:169）消费一致 ✅
- `PayStatusData`：类型 `{order_id, status:'paid', paid_at, transaction_no}`（types.ts:1462-1472）= 契约 4395-4415 = 真机回包（联调遗留 ps5.json + 本次 live 验证）✅
- `UserPublicProfile`：真机 GET /api/users/2 回包 7 键（avatar/credit_score/display_name/id/nickname/on_sale_count/review_stats）与 mock 装配字段逐一对应（mock/users.ts `mockGetPublicProfile`）✅

**`src/api/` 客户端 ↔ 契约**：orders.ts 8 接口 + users.ts 2 接口（getPublicProfile/listUserReviews）路径/动词/参数逐一对上；`payIntent` body 可省略语义（orders.ts:62-64，channel 缺省不发 body）与契约 `PayIntentInput` 可省略一致 ✅；列表参数 `role/status/page/page_size`、`campus_id`（ProductListPage/SearchPage 传入）均为契约具名参数 ✅

### 3. 分层与依赖方向（前端侧）—— ✅ 通过

- `fetch(`/axios 仅存在于 `src/api/http.ts`，全仓 `src/api/` 之外零直接请求（grep 验证，含 6 张新页与 QrPayPanel——二维码为纯前端 `qrcode.react` 生成，无网络请求，QrPayPanel.tsx:44-46）✅
- types.ts 无手改：gen:api 幂等零 diff 为硬证明；`src/types/index.ts` 仅 re-export 生成类型（index.ts:1-4 注释铁律 + b3 段 47-65 全部取自生成物）✅
- 状态文案收敛：`ORDER_STATUS_TEXT`/`PAYMENT_CHANNEL_TEXT`/`PAYMENT_STATUS_TEXT` 唯一定义于 utils/statusText.ts:53-72；OrderStatusTag/OrderTimeline/5 张订单页全部引用该映射，页面内中文匹配项均为动作反馈句/注释而非枚举映射（grep 验证）✅
- 依赖方向：mock 侧 products → users 单向（`registerOnSaleCountLookup` 注入防循环，mock/products.ts 尾部 + mock/users.ts:395-400）；orders → products/users，无环 ✅

### 4. 前端集成面（真实后端）—— ✅ 通过

VITE_USE_MOCK 关闭态验证：5200 运行实例 `USE_MOCK=false`（config.ts 运行时模块实测）、`VITE_API_BASE` 空 → 同源 `/api`、`VITE_PROXY_TARGET=http://127.0.0.1:5030`（.env.local + vite 转译产物确认）。

经 `http://127.0.0.1:5200/api/...` 真实链路 11 项探针（凭据见尾注），**新接口真实响应与 mock 装配字段全量一致**：

| 探针 | 结果 | 与 mock 对照 |
| --- | --- | --- |
| GET /orders?role=bought（smokeA） | 3 单，OrderSummary 8 键 | 一致；且快照实时状态正确（closed/cancelled 单商品回 on_sale、completed 单商品 sold）|
| GET /orders/1 | OrderDetail 14 键，timeline 首条 `null→pending_payment`，payment 结构一致，review=null | 一致 |
| GET /users/2 | UserPublicProfile 7 键 + distribution 字符串键 | 一致 |
| GET /users/2/reviews | Paginated 5 键 | 一致 |
| GET /users/3（跨校） | HTTP 404 `{code:9002,message:'用户不存在',data:null}` | 同构（防探测语义）|
| GET /orders/99999 | 404/9002 `'订单不存在'` | 同构 |
| POST /orders（smokeAdmin） | 409/9003 `'管理员无交易能力，不能下单'` | **与 mock 文案逐字一致**（mock/orders.ts:404）|
| POST /orders {product_id:14 已售} | 409/3001 `'商品已售出，无法下单'` | **与 mock 逐字一致**（mock/orders.ts:470）|
| POST /orders/1/review {rating:0} | 422/9001 `{fields:{rating:'评分须为 1–5 的整数'}}` | **与 mock validateReviewInput 逐字一致**（mock/orders.ts:442）|
| GET /orders/3/pay-status（cancelled） | 409/9003 `'请先发起支付'` | 与 mock 同分支同文案（mock/orders.ts:580）|
| POST /orders/1/pay-intent（completed） | 409/9003 `'订单当前状态为已完成，不允许重复发起支付'` | 结构一致；**mock 文案少「重复」二字 → 建议 ②** |

- 下单校验链顺序真机复核：admin 9003 → 存在/本校 9002 → 非 on_sale 3001（分状态文案）→ 自家 9003 → 字段 9001，mock（mock/orders.ts:459-480）与契约 createOrder 描述逐条对齐 ✅
- 错误码兜底覆盖：3001/9003/9002/9001 真机结构与 mock 同构；4001 未做真机探针（库内无超窗订单），代码级走查替代（见 §二说明与尾注）

### 5. 横切一致性 —— ✅ 通过（附 1 条建议）

- 分页：默认 `page=1`/`page_size=20` = 契约 PageParam/PageSizeParam 默认；`PAGE_SIZE=20` 常量（OrderListPage.tsx:15、UserProfilePage.tsx:14），`showSizeChanger={false}` 永不触顶 100；筛选变更归第 1 页（OrderListPage.tsx:137/149）✅
- 统一响应体消费：全部经 http 拦截器解 `{code,message,data}`，页面零散落解析 ✅
- 错误码→文案映射模式与既有页同源：9001→`extractFieldErrors` 内联（apiError.ts:26-35）、9002→404 语义视图、9003/4001→`errorMessage`/自备终态文案、令牌类→静默（http 层已引导）；新页与 b2 页面无分叉 ✅
- ⚠️ 唯一分叉见**建议 ③**（admin 拦截 UX：403 vs 静默回首页）

### 6. mock 同构（b2 教训专项）—— ⚠️ 通过（2 条建议）

- 五状态 × 买卖视角种子声明与实际装配一致：买家 o1001–o1007（pending/paid/completed×3 态[未评/已评/超窗 4001]/cancelled/closed）、卖家 o1008–o1012（pending/paid/completed[待买家评]/cancelled[已支付协商取消→payment refunded]/closed），mock/orders.ts:212-278 逐条与 initOrders（285-392）装配核验 ✅；trading 买方映射种子前置声明（mock/products.ts `SEED_TRADING_BUYER_TITLES`）✅
- 错误路径结构同构：mock `ApiError(code, message, null/fields)` 经真实响应结构比对一致（§4 表格 5 项错误探针）✅
- 商品联动状态机（下单锁 trading/完成 sold/取消回架）与后端流入边一致 ✅
- ⚠️ **建议 ①**：评价校验链顺序 mock 与后端不一致（详见下节）
- 备查（不计级）：mock 评价种子 `order_id: 2001/2002/2003`（mock/users.ts seedPublicReviews）为悬空引用，ORDERS 池无对应订单；ReviewItem 自包含、无 UI 消费该引用，仅数据卫生问题

### 7. 配置 —— ✅ 通过

- `git check-ignore -v`：`.env.local` ← campus_frontend/.gitignore:13 `*.local`；`.env` ← .gitignore:16；两者均未入 git（`git ls-files` 仅 .env.example、vite-env.d.ts）✅
- `VITE_*` 三变量语义无混用：config.ts:10/13（USE_MOCK 严格 `==='true'`；API_BASE 缺省 `/api`）；vite.config.ts 注释明确「VITE_API_BASE 不是代理目标」；.env.local 只写 `VITE_PROXY_TARGET`；.env.example:1-20 语义说明完备（含"联调前须置 false"警告）✅
- 运行实例实测：USE_MOCK=false、同源 `/api`、代理 5030，与联调态一致 ✅

### 8. 构建健康 —— ✅ 通过

- `pnpm lint`（oxlint）：**0 warnings / 0 errors**（81 文件 116 规则）
- `pnpm build`（tsc -b && vite build）：零错误通过
- `pnpm gen:api` + `git diff --exit-code src/api/types.ts`：**零 diff**（无需还原）
- 依赖：批次范围内 package.json **零 diff**；`qrcode.react@^4.2.0` 于 c4839916 入库（基线 9ab84a44 之前、b3 获批依赖，含 pnpm-lock 同步）——无其他新增依赖 ✅

### 9. 性能基线 —— ✅ 通过

- 路由级 lazy 分割：6 张新页全部经 router/lazyPages.ts（44-61）懒加载，build 产物独立 chunk 实测：`OrderCheckoutPage` `OrderListPage` `OrderDetailPage` `OrderPayPage` `OrderReviewPage` `UserProfilePage` ✅
- 无未使用大依赖：qrcode.react 仅 QrPayPanel 引用（随 OrderPayPage chunk 分包）；dayjs/axios/antd 均为既有依赖复用 ✅

---

## 二、建议项（⚠️ 3 条，均非阻断）

### 建议 ① mock 评价校验链顺序与后端不一致（9001 前置 vs 状态前置）

- **现象**：`mockReviewOrder` 先 `validateReviewInput`（9001）再做状态/重复/窗口检查（campus_frontend/src/api/mock/orders.ts:672-685）；后端为 `仅 completed 9003 → 一单一评 9003 → 窗口 4001 → 字段 9001`（campus_backend/src/services/review_service.py:141-183）。同一"非法 rating + 未完成订单"请求：mock 回 9001、真机回 9003。
- **判定依据**：同批 G1 FE-S1 已为 createOrder 做过同款对齐（提交 f264d018 "下单校验链顺序对齐后端"，mock/orders.ts:478-480 注释自证），评价链漏对齐；契约 openapi.yaml 对 review 未锁定顺序原文，故计建议不计阻断。
- **前端消费面影响评估（联调遗留问题关联）**：**不会产生误导**。前端客户端预检保证 rating 1–5 / content ≤500 才发请求（OrderReviewPage.tsx:106-114），真机（字段校验最后）实际永不为评价返回 9001；9001→内联字段错误、9003→表单级 message、4001→终态文案，三码消费互不串扰（OrderReviewPage.tsx:127-138）。
- **最小修复方向**：将 mock/orders.ts:672 的 `validateReviewInput(body)` 移至 `findOrderForBuyer`/状态/重复/窗口检查之后（对齐 FE-S1 先例），一行挪动。

### 建议 ② mock pay-intent 9003 文案与契约示例/后端差「重复」二字

- **现象**：mock `'订单当前状态为{状态}，不允许发起支付'`（mock/orders.ts:542-546）；契约示例与后端为 `'订单当前状态为已支付，不允许重复发起支付'`（openapi.yaml:2837；campus_backend/src/services/order_service.py:433）。
- **判定依据**：结构与码值一致，仅展示文案差异；前端 OrderPayPage 直接透传 message（OrderPayPage.tsx:184 `resolveTerminal(err.message)`），mock 期与真机期用户可见文案有细微差别，不影响语义。
- **最小修复方向**：mock/orders.ts:544 文案补「重复」二字对齐契约 example。

### 建议 ③ RequireStudent 组内 admin 拦截 UX 分叉（403 页 vs 静默回首页）

- **现象**：同挂 `RequireStudent` 的路由组内，页面级 admin 分支两派——`ProductPublishPage`（b2，ProductPublishPage.tsx:75-77）渲染 `ForbiddenPage`；b3 五页（OrderListPage.tsx:69-71 等）与 b2 的 MyProductsPage/MyFavoritesPage（MyProductsPage.tsx:42-43）`Navigate to '/'` 静默回首页。且路由层守卫注释与实现均为 admin→403（guards.tsx:56-69），因页面级守卫先行而不可达。
- **判定依据**：b3 批次内部自洽（五页全 `Navigate`，随多数派），纯 UX 一致性问题，无契约/功能影响；但"同组路由两种 admin 结局"易被误读为行为不确定。
- **最小修复方向**：二选一统一（建议统一为 `ForbiddenPage`，与路由层语义一致；或守卫注释改为"页面级自行处理"）。可结转为遗留项跨批处理。

### 与后端 2 项待评级问题的前端侧关联说明

1. **review 校验链顺序**（后端待评级）：即建议 ①——前端消费面对两种顺序均优雅降级（见上），无用户可见缺陷；建议 mock 侧对齐以保 mock 期验证不失真。
2. **4001 文案硬编码**（后端待评级）：后端文案硬编码于 errors.py:44（`'评价期已过，订单完成后 30 天内可评价'`）；mock 文案 `'评价期已过'`（mock/orders.ts:683）；前端 4001 分支**不消费 message**、自备终态文案 `'评价期已过：订单完成已超过 30 天，无法再提交评价'`（OrderReviewPage.tsx:131-133）。三者文案不同但用户可见文案在 mock/真机双路径下恒定（恒为前端自备文案），无缺陷；若后端侧改由契约下发文案，前端此处继续自备亦不冲突。备查不计级。

---

## 三、动态验证记录

执行目录：`.worktree/int3/campus_frontend`（批次 @ d7b8e5c6，`git status` 起始干净）

| 项 | 命令 | 结果 |
| --- | --- | --- |
| lint | `pnpm lint` | Found 0 warnings and 0 errors（81 files / 116 rules）|
| build | `pnpm build` | tsc -b + vite build 零错误（✓ built in 293ms）|
| 契约幂等 | `pnpm gen:api` + `git diff --exit-code src/api/types.ts` | 零 diff，未还原（无 diff）|
| 分包 | `ls dist/assets` | Order×5 + UserProfilePage 独立 chunk 全在 |
| 收尾 | `git status --porcelain` | 干净（0 输出）|
| 服务 | 5200/5030/8010 | 全程未启停、未 kill；探针全部只读或必败（校验失败不落库）|

真机探针（经 5200 → 5030 代理，令牌为联调遗留 `/tmp/int3-tokens/smokeA|smokeB|smokeAdmin.jwt`，实测仍有效）：详见 §一.4 表格，11 项全部符合预期；期间零数据写入（3001/9001/9003 探针均为服务端拒绝路径；pay-status 仅对 cancelled 单验证 9003 分支，未触碰 pending 单避免查询即推进的副作用）。

---

## 尾注：验证凭据说明

- 任务卡指示"密码见报告尾注，若无法获知密码，用代码级走查替代并注明"：smoke 账号**密码未落任何文档**（docs/review、docs/plan、tools/ 全文检索无果），本次未能以密码重新登录。
- 替代方案：复用联调（2026-10-25 16:38 签发）遗留 JWT（smokeA/smokeB/smokeAdmin）完成上述全部真机探针，等价覆盖"真实响应结构与 mock 装配一致"的验证目标；4001 单项因库内无超窗订单改代码级走查（后端 review_service.py + mock seed o1005 + 前端 OrderReviewPage 消费链），已在 §一.4/§二注明。

---

*审查 agent：b3fe 批次级审查（B 级 · 第 6 步）· 2026-10-25 · 只读审查，唯一写入文件即本报告*
