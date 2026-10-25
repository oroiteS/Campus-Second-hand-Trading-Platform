# b3 前端交付 · 任务级审查报告（T 级）

- **审查对象**：b3 交易域前端（任务代号 `b3fe`）· worktree `.worktree/b3fe`
- **分支**：`feat/fe/b3-order-ui` @ `b6d344bd`（基线 main @ `c43babec`，14 提交）
- **审查依据**：任务卡 [frontend/03-交易界面](../plan/frontend/03-交易界面.md)（含审查重点 8 条）、批次计划 [03-交易域](../plan/03-交易域.md)「契约增量全案」§2/§3.0/§4 与「跨批次遗留消化清单」#1/#2/#4/#5/#6/#7、契约 [openapi.yaml](../api/openapi.yaml) 0.4.0（唯一事实源）、骨架约束 [frontend/00-骨架与契约](../plan/frontend/00-骨架与契约.md)
- **审查清单版本**：任务派发单 A–H 共 28 项（本报告「逐条回执」节）
- **审查性质**：只读审查 + 质量命令复跑；未改动被审分支任何文件（gen:api 幂等复跑后 `git status` 为空）

---

## 一、逐条回执表

图例：✅ 通过 · ❌ 阻断 · ⚠️ 建议 · ➖ 不涉及

### A. DoD 硬项

| # | 项 | 判定 | 定位与说明 |
| --- | --- | --- | --- |
| 1 | `pnpm build` 零错误复跑 | ✅ | exit 0；tsc -b + vite 通过，六张新页均有独立 chunk（OrderPayPage 23.17kB / OrderDetailPage 45.87kB / orders 12.10kB / users 61.27kB） |
| 2 | `pnpm lint` 0/0 复跑 | ✅ | `Found 0 warnings and 0 errors`（81 files / 116 rules） |
| 3 | `pnpm gen:api` 幂等复跑 | ✅ | 复跑后 `git status --short` 与 `git diff` 均为空，types.ts 零漂移 |
| 4 | 请求仅出自 `src/api/` | ✅ | grep 组件/页面/hooks 层 `fetch(`/`axios` 零命中（唯一命中为 vite-env.d.ts 注释）；六页与三组件均经 `api/orders.ts` / `api/users.ts` 取数 |
| 5 | 类型来自契约生成 | ✅ | 新增文件 grep `any`/`as any` 零命中；`types/index.ts` 全部为生成物 re-export（含 `OrderListQuery` 取自 `operations['listOrders']`）；无手写契约结构、无私改字段 |
| 6 | 新增依赖仅 qrcode.react | ✅ | `git diff main...HEAD -- package.json pnpm-lock.yaml` 均为空——分支零依赖改动，`qrcode.react@^4.2.0` 已在基线 main（任务卡前置「由用户预装」已兑现） |

### B. mock 同构（审查重点 1）

| # | 项 | 判定 | 定位与说明 |
| --- | --- | --- | --- |
| 7 | 生成类型逐字段比对 mock | ✅ | `OrderDetail` allOf 展开：`toOrderDetail`（mock/orders.ts:168-185）覆盖 OrderSummary 全字段 + deal_place/buyer_remark/pay_deadline/timeline/payment/review，字段名与生成类型（types.ts:1403-1429）一一对应；`product: null` 分支（:159-160，deleted → null，列表页「商品信息已删除」消费一致）；`review_stats.distribution` 键：生成类型为数字字面量 `1?..5?`（types.ts:1520-1524），mock 以 `'1'..'5'` 字符串键构造（mock/users.ts:368）——JS 运行时同一属性、TS 结构类型通过，tsc 零错误即为证；`UserPublicProfile` mock（mock/users.ts:418-426）七字段齐备且 avatar 两分支均带键 |
| 8 | 10 接口全有 mock 路径；四件全装配 | ✅ | orders 8（orders.ts:32-97 ↔ mock/orders.ts:459-710）+ users 2（users.ts:57-78 ↔ mock/users.ts:404-446）；timeline/payment/review/pay_deadline 种子全装配（:294-378），12 种子单覆盖五状态 × 买卖两视角 |
| 9 | 错误路径 9003/3001/4001/9002/9001 全有且文案合矩阵 | ✅ | 9003 自家「不能购买自己发布的商品」（:477）、状态冲突若干（:540-544/:602-612/:673/:676）；3001 按 trading/sold/off_sale 区分三态 message（:467-475，对齐复用矩阵「message 区分三种状态」）；4001「评价期已过」（:681）；9002「订单不存在」防探测（:410/:419）；9001 `data.fields` 字段级（:434/:448）。顺序偏差见建议 S-1 |
| 10 | qr_content 固定文案逐字一致 | ✅ | grep 三处（契约 example 两处 + mock/orders.ts:54 `QR_CONTENT`）逐字节一致：`校园二手交易平台模拟支付：本二维码不具备真实支付能力` |

### C. 轮询卫生（审查重点 2）

| # | 项 | 判定 | 定位与说明 |
| --- | --- | --- | --- |
| 11 | unmount 清理（轮询 + 成功动画 delay 都要清） | ❌ | 轮询定时器已清（usePayPolling.ts:46-56）；但成功动画 `delay(PAY_SUCCESS_ANIM_MS)`（OrderPayPage.tsx:150）的 setTimeout 无取消句柄、不入 ref——`utils/delay.ts:2-6` 为裸 setTimeout Promise。卸载后悬挂 + 可触发强制导航，详见「阻断 B-1」 |
| 12 | 耗尽态 / 重复点击防抖 / 9003 中断 | ✅ | 耗尽：`attempts >= maxAttempts` reject → `exhausted` 态 + 重试按钮（usePayPolling.ts:94-98、QrPayPanel.tsx:106-114、OrderPayPage.tsx:168）；重复点击：`pollingRef` 复用同一 Promise（:60-62）+ `handleConfirm` phase guard（:148）；9003：catch 分支 `pollingRef=false` 中断调度 + `resolveTerminal` 终态（OrderPayPage.tsx:160-167） |
| 13 | PAY_SUCCESS_ANIM_MS=1500 并行计时 | ✅ | 常量导出（QrPayPanel.tsx:13）；实现为 `animation = delay(1500)` 与 `startPolling()` 同时启动、then 链等待两者（OrderPayPage.tsx:150-153）——总时长 = max(轮询, 1.5s)，语义等同 `Promise.all`，无阻塞 sleep、不拖慢后端节奏 |

### D. 页面与动作矩阵（审查重点 3）

| # | 项 | 判定 | 定位与说明 |
| --- | --- | --- | --- |
| 14 | role×status 九宫格逐一正确；review 内嵌隐藏入口 | ✅ | OrderDetailPage.tsx:156-160：买家×pending_payment→去支付+取消订单；×paid→确认完成+协商取消（文案区分 :232）；×completed×review==null→去评价；review 内嵌即隐藏（`order.review == null` 条件）；×cancelled/closed→无操作。卖家五状态全只读 + 等待态文案（:162-173）；非双方 9002→404。评价页侧 `reviewBlockReason` 三态拦截一致（OrderReviewPage.tsx:52-63） |
| 15 | pay_deadline 过期呈现；四码错误消费、成功不复用错误样式 | ✅ | 详情页 `PayDeadlineCountdown`（:378-419）过期提示「可能已被自动关闭」；支付页过期 role="alert" + 按钮 disabled（QrPayPanel.tsx:94-98/:123）。3001→checkout 表单错误 role="alert"；9003→详情 actionError / 支付终态 Result / 评价 formError；4001→评价页专用文案（OrderReviewPage.tsx:131-133）；9002→四页 404 语义防探测；9001→字段级内联。成功回执 `form-field__success` + `role="status"`（OrderDetailPage.tsx:204-208），与错误样式/角色完全分离（b2fe S-3 教训落实） |
| 16 | 校验口径 50/200/500/1–5；9001 字段级内联 | ✅ | validators.ts:250-271（deal_place≤50 / buyer_remark≤200 / content≤500）+ 评价页 rating 1–5 必填预检（:106-109）；mock 复验同源（mock/orders.ts:425-450）；checkout/review 两页 fields 逐字段内联 + aria 关联（OrderCheckoutPage.tsx:156-157、OrderReviewPage.tsx:127-130） |

### E. URL 与筛选（审查重点 4/5）

| # | 项 | 判定 | 定位与说明 |
| --- | --- | --- | --- |
| 17 | role/status/筛选 replace:true 同步、回退不残留、debounce 竞态 | ✅ | 订单列表 role/status/page 全走 `setSearchParams(params, { replace: true })`（OrderListPage.tsx:106），URL 唯一真值、刷新取值一致；商品列表/搜索校区走「草稿即时反馈 → useDebouncedValue 300ms → 写 URL(replace)」，URL 签名变化即弃草稿（渲染期修正，ProductListPage.tsx:242-265、SearchPage.tsx:172-196），防抖与 URL 无循环导航、快速改选后刷新与 URL 一致 |
| 18 | 校区选项仅本校；单校区不渲染；管理员不渲染 | ✅ | FilterBar.tsx:82-96：选项取 `schools` 中当前用户学校 campuses；`showCampusFilter = campusOptions.length > 1`（单校区不渲染）；管理员无 school → options 空 → 不渲染； schools 加载失败有 role="alert" + 重试 |

### F. 存量微改范围核验（审查重点 8）

| # | 项 | 判定 | 定位与说明 |
| --- | --- | --- | --- |
| 19 | 授权文件外 b2 存量零触碰 | ✅ | `git diff main...HEAD --stat` 33 文件逐一核对：ProductDetailPage（showBuy 仅 `on_sale 且非本人且非管理员`（:203-204）、卖家卡改 Link `/users/:id` + focus-visible（:339-343）、credit_score 消费）；MyFavoritesPage（trading linkable、sold/off_sale ariaDisabled+disabledTip（:116-126））；FilterBar/ProductListPage/SearchPage（任务卡 §5 明确授权两页接线）；ProductCard/Product.css 为上述微改的必要配套（props 扩展 + 焦点样式），属授权范围合理延伸。HomePage/ProfilePage/auth/admin/layouts 等其余 b2 存量零触碰 |
| 20 | 遗留 #2：keyword trim 口径 + mock 尾随空格用例 | ✅ | validateKeywordOptional trim 后判长（validators.ts:235-244，与 validateSearchQ 同源）；mock 复验改用同函数（mock/products.ts validateFilterParams）并以注释记录三条复验用例（纯空格放行 / 101 含尾随空格放行 / 101 无空格拦截）。项目无测试框架（规范决策 4），注释记录为当前可行形式 |
| 21 | 遗留 #5/#6 销账与代码现状一致 | ✅ | `paginate` 单文件唯一实现（mock/paginate.ts:9），products/favorites/orders/users 四模块均 import 复用，users mock 初版手写切片已收敛（提交 ebf81133）；`mockListMyFavorites` 首行 `requireVerifiedStudentFor` 防御在位（mock/favorites.ts）；核验结论完整记录于提交 73c85fcc 提交信息，与现状一致 |

### G. 可达性与设计基线

| # | 项 | 判定 | 定位与说明 |
| --- | --- | --- | --- |
| 22 | 语义标签/键盘/focus-visible/44px/aria-label | ✅ | section+aria-label、dl/dt/dd、ul/li、h2/h3 语义齐；交互全原生控件；`:focus-visible` 覆盖 order-card/product-link/卖家卡/静态卡（order.css:96-99/205-208、product.css:135-143、ProductCard.css）；主动作按钮 min-height `var(--touch-target)`=44px（order.css:288-290、QrPayPanel.css:87-90）；QR `role="img"`+aria-label（QrPayPanel.tsx:82）、Rate aria-label（UserProfilePage.tsx:133/:201）。次级 antd 控件（Select/Segmented/分页）为组件默认尺寸，与 b2 同口径 |
| 23 | label/id、aria-invalid/describedby、aria-busy、role="alert"/"status" | ✅ | checkout/review 表单 label htmlFor↔控件 id、aria-invalid/aria-describedby/status 三联齐（OrderCheckoutPage.tsx:194-248、OrderReviewPage.tsx:208-261）；Rate 以 span id + aria-labelledby 关联（:210-216）；StateView loading=role="status"+aria-busy、error=role="alert"；成功态 role="status"（QrPayPanel.tsx:100-104、OrderDetailPage.tsx:205） |
| 24 | 无硬编码色值/魔法间距；Timeline 语义列表；Rate 键盘；sold 置灰可聚焦 | ✅ | 三个新 CSS 全令牌（grep 色值零命中；spacing 全 `--space-*`）；OrderStatusTag/OrderTimeline 用 antd 预设语义色无自定义色；antd Timeline items 模式渲染 ul>li；Rate 原生方向键可达；sold 条目 `aria-disabled` + `tabIndex={0}` 可聚焦 + title/aria-label 说明 + focus-visible（ProductCard.tsx:94-101） |
| 25 | 320px 起响应式；lazy 覆盖六新页 | ⚠️ | 布局全流式（flex-wrap/min-width:0/auto-fit/相对单位），320px 无横向滚动、可用；但三个新 CSS 零 @media 断点，与 b2「768/1024 渐进增强」风格不一致（如 order-card 窄屏可堆叠增强），见建议 S-2。lazy：六页全部经 router/lazyPages.ts React.lazy，build chunk 为证 |

### H. 架构纪律

| # | 项 | 判定 | 定位与说明 |
| --- | --- | --- | --- |
| 26 | 路由守卫四态与权限矩阵一致 | ✅ | 五条 orders 路由挂 `RequireStudent`（游客→登录 / 未认证→认证页 / 管理员→403，guards.tsx:58-71）；`/users/:id` 挂 `RequireVerified`（管理员放行，契约 verified 语义）；六页均有页面入口二次守卫（双层拦截）。两层管理员反馈形态不一致见建议 S-3 |
| 27 | OrderStatus 中文映射入 utils 单文件 | ✅ | `ORDER_STATUS_TEXT`/`PAYMENT_CHANNEL_TEXT`/`PAYMENT_STATUS_TEXT` 入 utils/statusText.ts:53-72；页面状态展示一律经映射（OrderStatusTag/OrderTimeline/OrderListPage/mock 错误文案）；页面内出现的「已支付」等均为业务语句（回执/提示），非枚举映射散落 |
| 28 | 组件不含请求逻辑；zustand 纪律 | ✅ | QrPayPanel/OrderTimeline/OrderStatusTag 纯 props 驱动零请求；`useAuthStore` 仅页面与 mock 会话恢复（api 层 getState，b2 既有机制）消费；无接口缓存散落 store |

---

## 二、阻断项详情

### B-1（对应清单 C-11 · ❌）支付成功动画 delay 定时器未随卸载清理，可在离开页面后强制导航

- **现象**：`OrderPayPage.tsx:150` `const animation = delay(PAY_SUCCESS_ANIM_MS)`。`utils/delay.ts:2-6` 的 `delay()` 内部是裸 `setTimeout`，不返回取消句柄。页面卸载清理（:134-141）只覆盖 `redirectTimerRef`；`usePayPolling` 的清理（usePayPolling.ts:46-56）只覆盖轮询定时器 `timerRef`。成功动画的 1500ms 定时器**三方都不清理**。
- **触发路径**（mock 下必现窗口约 1.3s）：点击「已完成支付」→ mock 轮询 200ms 即 resolve → then 链推进至等待 `animation` → 用户在 1500ms 内离开支付页（返回/侧栏导航，组件卸载，清理 effect 已执行）→ 1500ms 定时器无人取消照常 fire → then 链在已卸载组件上继续执行（OrderPayPage.tsx:153-158）：`setPanelPhase('success')`（no-op）后 **`redirectTimerRef.current = setTimeout(navigate, 900)` 在清理 effect 运行之后才被赋值**，该 900ms 定时器成为永久悬挂定时器，到期执行 `navigate('/orders/:id', { replace: true })`——用户离开支付页最多 2.4s 后被强制拉回订单详情，打断其后续操作。
- **判定依据**：任务卡验收标准明确「卸载/重复点击不产生悬挂定时器（**轮询与成功动画定时器均随 unmount 清理**）」；审查清单 C-11 同项。当前实现仅清了轮询一半，属验收项缺失，且产生用户可见的错误行为（非纯理论），按审查口径计阻断。
- **最小修复方向**：让动画 delay 可取消并纳入卸载清理——最小改法（二选一即可，无需引入新依赖）：
  1. 页面侧改用带句柄的等待：`redirectTimerRef` 同款模式新增 `animTimerRef`，`window.setTimeout` 存 ref、卸载统一 clear，`animation` 由该 ref 驱动；或在 then 链首行补 `mountedRef` 类守卫（hook 内已失能，可在页面用 `useEffect` 挂载标记）拦截卸载后的续链与二次赋值；
  2. 或扩展 `utils/delay.ts` 返回 `{ promise, cancel }`（现有 mock 调用点不受影响的增量重载），页面卸载时 `cancel()`。

## 三、建议项详情（⚠️）

| # | 事项 | 定位 | 说明与方向 |
| --- | --- | --- | --- |
| S-1 | mockCreateOrder 校验链顺序与契约 §3.1 不一致 | mock/orders.ts:459-478 vs 批次计划 §3.1「创建订单」 | 契约顺序：管理员 9003 → 商品存在/本校 9002 → 非 on_sale 3001 → 自家 9003 → **字段 9001（最后）**；mock 实际为 9003 → 9001 → 9002 → 3001 → 9003。仅当请求**同时**违反字段上限与商品状态/归属时返回码不同（mock 9001，契约 3001/9002）。前端预检已拦字段错误，冒烟单反例不受影响；且与 b2 mock「准入→字段→业务」延续口径一致，故计建议。方向：int3 联调对齐真实后端时把 `validateOrderInput` 调用移到状态/归属校验之后（一行挪动），或在 mock 注释标注已知顺序偏差 |
| S-2 | 三个新 CSS 无增强断点 | order.css / QrPayPanel.css / OrderTimeline.css | 320px 起流式可用（判定 ✅ 的部分不变），但 b2 同类样式均有 768/1024 渐进增强（product.css:26/:233、ProductCard.css 等），风格不齐。方向：后续小改补 `@media (min-width: 768px)`（如 order-card 窄屏堆叠、详情双列栅格） |
| S-3 | 管理员访问交易域：路由层 403 页 vs 页面层重定向首页 | guards.tsx:67-69 vs 各订单页入口守卫 | 双层都正确拦截，但反馈不一致（`ForbiddenPage` vs `Navigate to="/"`)。方向：统一为其中一种（建议路由层为准 403，页面层改对齐），或注释声明刻意分层 |
| S-4 | 种子按商品标题字符串互指 + 评价人硬编码 | mock/products.ts `SEED_TRADING_BUYER_TITLES`、mock/users.ts:303-310 `reviewerOf1002` | `findProductByTitle` 使 mock/orders 与 mock/products 的 SEEDS 以标题强耦合；`reviewerOf1002` 复制了 auth 账号的展示名（有注释说明加载顺序原因）。当前一致且注释互指清晰；但改种子标题/账号展示名需双处同步，漏改即静默漂移。方向：后续收敛为单一种子源导出（如 mock/seed.ts）或按 id 定位 |
| S-5 | 用户端布局未加「我的订单」全局导航入口 | layouts/（本分支零触碰） | 六页可达目前依赖：URL 直达、商品详情「立即购买」动线、支付/评价页互跳；订单列表无全局入口（任务卡交付物清单确实未含 UserLayout，属授权内裁量不计问题）。方向：b4/b5 或收尾批次在 UserLayout 导航补「我的订单」，否则验收「六页可达」长期依赖直达记忆 |
| S-6 | 慢响应下 usePayPolling 可能并发重复查询 | usePayPolling.ts:92-105 | `scheduleNext` 按固定间隔触发，不等待在途请求；单次请求耗时 >1s 时会出现两个在途 payStatus。payStatus 幂等（恒 paid/一次推进）无副作用风险，mock delay 200ms 不触发。方向：scheduleNext 挪入请求 settle 后再排程（串行轮询），语义更严谨 |

## 四、裁量项评价（按派发单口径，不计问题）

| 裁量 | 评价 |
| --- | --- |
| MOCK_SELLERS 由 mock/products 迁往 mock/users | **合理且有益**：商品域卖家卡与用户主页共用同一资料源，credit_score 随评价重算联动，消除两处漂移；products 侧留注释指路（mock/products.ts diff） |
| tradingBuyers 收敛于 mock/products 并种子即时声明 | **合理**：买方可见映射归商品池所有者，users←products 单向注入 `registerOnSaleCountLookup` 避免循环依赖；种子在模块加载即声明，保证「未进订单页前收藏 trading 条目可点入」（遗留 #7 演示前提）。耦合代价见 S-4 |
| statusText 落位 utils/statusText.ts | **符合任务卡前置 5**：交易域三映射与既有枚举映射同文件，页面零散落（清单 27 ✅） |
| UserLayout 未加导航 | 授权内裁量（交付清单未含 layouts），代价见 S-5 |
| 订单列表 role=bought 显式写回 URL | 合理：缺省值显式化，书签/分享语义明确（OrderListPage.tsx:88-90） |
| 「Promise.all 并行计时」实现为 then 链等价形式 | 语义满足（max(轮询, 1.5s)、不 sleep 后端），未照抄字面 Promise.all，不构成偏差 |
| 遗留 #2 mock 用例以注释记录 | 项目无测试框架（规范决策 4）下的最佳可行形式，三条用例口径与 validators 一致 |

## 五、越界核验结论

- `git log --oneline c43babec..HEAD`：恰 14 提交，与开发自述提交粒度一致（api → 五页 → 存量接入 → filter → validators → 销账记录 → 三笔修正）。
- `git diff main...HEAD --stat`：33 个文件**全部**位于 `campus_frontend/` 内；`docs/`、后端、契约三件零触碰（qr_content 等契约内容均为只读引用）。
- 被审工作区在审查全程保持干净（gen:api 幂等复跑后 `git status` 为空），审查未改动分支文件。

## 六、复跑证据（命令与结果摘要）

| 命令 | 结果 |
| --- | --- |
| `pnpm lint`（campus_frontend/） | `Found 0 warnings and 0 errors. Finished in 45ms on 81 files with 116 rules` |
| `pnpm gen:api` + `git status --short` + `git diff --stat` | 生成成功（openapi-typescript 7.13.0）；两命令输出均为空 → 幂等零漂移 |
| `pnpm build` | exit 0（tsc -b + vite，built in 203ms）；交易域 chunk：orders 12.10kB / OrderPayPage 23.17kB / OrderDetailPage 45.87kB / users 61.27kB |
| `grep qr_content 固定文案`（契约 + mock） | 契约 2 处、mock 1 处逐字一致 |
| `git diff main...HEAD -- package.json pnpm-lock.yaml` | 空（零依赖改动；qrcode.react 在基线） |
| `git diff main...HEAD --stat` | 33 文件全部 `campus_frontend/` 内 |
| `grep -rn "fetch(\|axios" src`（排除 src/api） | 仅 vite-env.d.ts 注释 1 处，代码零命中 |
| `grep any/as any`（本批新文件） | 零命中 |

## 七、结论

**有阻断 1 项**（B-1：支付成功动画定时器未随卸载清理，可在离开支付页后强制导航——违反任务卡验收「成功动画定时器随 unmount 清理」，修复面小、范围局部）；另有建议 6 项（S-1~S-6）、裁量 7 项均不构成问题。

除 B-1 外，DoD 硬项、mock 同构、动作矩阵、URL/筛选、遗留消化、可达性与架构纪律全部通过；越界核验干净。**建议驳回回开发 agent 修复 B-1 后复审该项即可（单点回归：支付页点击后 1.5s 内离开，验证无强制导航），其余无需返工。**

---

# R2 · 同源复审（T 级第 2 轮）

- **复审对象**：修复提交 `e230adee`——`fix(order): 支付成功动画定时器随卸载清理 + then 链卸载守卫（T1 B-1）`（仅 `campus_frontend/src/pages/order/OrderPayPage.tsx`，+22/-3）
- **复审日期**：2026-10-24 · 复审人：同 T1 审查 agent（只读，未改动被审分支；验证脚本落 /tmp）

## R2-1 逐条回执

### 1. B-1 是否真消除 —— ✅ 消除（静态推演 + 可运行验证双路径）

**静态推演**（OrderPayPage.tsx 修复后 :136-189）：

- 卸载清理 effect（:137-150）：`mountedRef.current = false` → `clearTimeout(animTimerRef)` → `clearTimeout(redirectTimerRef)`。动画 setTimeout 被清 → `animation` promise 永不 settle → then 链 `.then(() => animation.then())` 断链，**不再续行**。
- 双保险第二层：即使假设续行（防御性），`alive()`（:167/:171/:180）为 false 直接 return——`setPanelPhase` 与 `redirectTimerRef` 赋值均不可达，强制 navigate 无路径。
- 时序穷举：<200ms 卸载（轮询在途，hook 内守卫拦截）｜200ms~1.5s 卸载（animation 被清，断链）｜success 后跳转前卸载（redirect 句柄被清）｜正常流——四支均无卸载后 navigate。
- StrictMode 细节：`mountedRef.current = true` 在 effect 体内复位（:138），双挂载下不失效。

**可运行验证**（Node 虚拟时钟模拟修复后代码结构，8/8 断言通过；脚本 `/tmp/b3fe-r2-verify-v2.mjs`）：

| 断言 | 结果 |
| --- | --- |
| A：轮询 200ms 成功、t=300ms（1.5s 窗口内）卸载 → navigate 0 次 | ✅ |
| A2：该场景卸载后存活 setTimeout = 0（无悬挂） | ✅ |
| B：正常流 navigate 恰 1 次、url `/orders/:id`、replace=true | ✅ |
| B2：navigate 时刻 = max(200, 1500) + 900 = 2400ms | ✅ |
| B3：正常流进入 success 态（role="status" 前置） | ✅ |
| C：慢轮询 2000ms 下 navigate = 2900ms（非 2400，证明非固定 sleep） | ✅ |
| D：success 后跳转前卸载 → navigate 0 次、存活定时器 0 | ✅ |
| D2：同上无悬挂 | ✅ |

**B-1 单点回归结论**：修复有效——1.5s 窗口内卸载后确定无强制导航、无悬挂定时器；正常链路行为与 R1 记录语义一致。

### 2. 是否引入新问题 —— ✅ 未引入（5 点逐核）

| 核查点 | 结论 |
| --- | --- |
| ① 成功态总时长 | 仍为 **max(轮询, 1500ms)**：animation 与 startPolling 同时启动、成功路径等两者就绪；场景 C 证明慢轮询下未退化为固定 sleep（2900ms ≠ 2400ms），非串行相加、不 sleep 后端 |
| ② 失败/9003 语义 | catch 分支 `animation.then` 首行 alive 守卫后，9003 → `resolveTerminal` 终态、其余 → `exhausted` 重试——与 R1 记录完全一致；卸载时 animation 不 settle 双保险不触发任何状态 |
| ③ 卸载后 Promise 未 settle | 可接受：animation 的 timer 已 clear（无事件源），未 settle 的 promise 与其 then 链闭包在组件卸载后不可达、可被 GC 回收，无泄漏、无副作用 |
| ④ mountedRef 重复/冲突 | 页面 `mountedRef` 与 usePayPolling 内部同名 ref 为两个独立引用：前者守卫页面 then 链（redirectTimerRef 赋值前置），后者守卫 hook 内 payStatus 回调与轮询调度——职责分层、互不读写，无冲突（命名重复不计问题） |
| ⑤ role="status" + 900ms navigate(replace) | 保持：success 态播报 → `SUCCESS_REDIRECT_DELAY_MS`=900ms → `navigate(replace: true)`，场景 B 逐项断言通过 |

### 3. 范围核验 —— ✅

- `git show e230adee --name-only`：仅 `OrderPayPage.tsx`；
- `git diff main...HEAD --name-only | wc -l` = **33**（与 R1 一致）；
- `utils/delay.ts` 本批零触碰（grep 计数 0）——40+ 既存调用方零影响的决策成立（改公共工具确实会扩大回归面，方向 1 是合理取舍）。

### 4. 建议项状态 —— ✅ S-1~S-6 全部未被触碰

修复 diff 不含 mock/validators/FilterBar/layouts/usePayPolling 等任何建议项关联文件；6 条建议原样保留（阻断 0 · 建议 6）。

### 5. 三件复跑 —— ✅

| 命令 | 结果 |
| --- | --- |
| `pnpm lint` | 0 warnings / 0 errors（81 files / 116 rules） |
| `pnpm gen:api` | 复跑后 `git status --short` 为空 → 幂等零漂移 |
| `pnpm build` | exit 0（tsc -b + vite，built in 210ms） |

## R2-2 复审结论

**零阻断，可汇报。**（阻断 0 项 · 建议 6 项维持 R1 清单 S-1~S-6，均不构成阻断）

B-1 修复经静态推演（四时序穷举 + StrictMode 细节）与 Node 时序模拟（8/8 断言）双重验证确认消除；未引入新问题（并行计时语义、失败路径、可达性播报、跳转语义全部保持）；范围收敛于单文件，S 项与 b2 存量零触碰；质量三件复跑全绿。b3fe 前端交付达到「零阻断」出口条件，可进入 G1 汇报门禁。

---

# b3fe · 前端交易界面 · T1 复审（R3 · 换审）——G1 建议修复覆盖

_审查 agent：zai-coding-cn/glm-5.3 · 被审 HEAD 6763b6cc（新增 f264d018/8b12a8e6/6763b6cc）· 换审全量重跑_

- **审查性质**：换审（非 R1/R2 原 agent），全量清单重跑 + G1 建议修复覆盖。只读：未改动 worktree 与主仓任何文件；复演脚本与编译产物一律落 `/tmp/b3fe-r3/`（verify-s1.mjs / verify-s6.mjs / js-new / js-old）。
- **被审增量**：`git diff e230adee..HEAD` 恰 3 提交、3 文件 +19/−2（orders.ts / UserLayout.tsx / usePayPolling.ts），与开发自述一致；`git rev-list --count c43babec..HEAD` = 18（累计口径吻合）；审查全程工作区保持干净（gen:api 幂等复跑后 `git status` 为空）。
- **审查依据**：任务卡 frontend/03-交易界面（审查重点 8 条）、契约 openapi.yaml 0.4.0 `createOrder` description（校验链唯一事实源）、后端 `order_service.py` `create` 真实校验链、00-项目规范前端设计规范基线。

## 一、动态验证记录

| 命令（campus_frontend/） | 结果 |
| --- | --- |
| `pnpm lint` | `Found 0 warnings and 0 errors. Finished in 31ms on 81 files with 116 rules` ✅ |
| `pnpm build` | exit 0（tsc -b + vite，built in 189ms）✅；六新页 chunk 齐全：OrderCheckoutPage 5.62kB / OrderListPage 4.33kB / OrderDetailPage 45.87kB / OrderPayPage 23.46kB / orders 12.10kB / users 61.27kB |
| `pnpm gen:api` ×2 | 两次均成功（openapi-typescript 7.13.0）；每次后 `git status --porcelain` 为空 → 幂等零漂移 ✅ |
| 复演脚本（/tmp，不依赖 vitest） | FE-S1：tsc 编译 worktree 两版 mock 子图（新/旧唯一差异即 validateOrderInput 位置）真实文件级复演 **16/16 PASS**；FE-S6：虚拟时钟（fire 后 flush 微任务）1:1 复刻调度结构 **18/18 PASS** |

## 二、FE-S1/S-5/S-6 逐行复核（含独立复演）

### FE-S1（f264d018 · mock/orders.ts）——✅ 通过

**静态逐行比对**（mock/orders.ts:459-480 vs 后端 order_service.py:271-293）：新链为 管理员 9003（`requireTrader('下单')` → products.ts「管理员无交易能力，不能下单」，与后端 `admin_rejected("下单")` 逐字一致）→ 不存在/跨校/deleted 9002「商品不存在」→ 非 on_sale 3001 三态 message（trading/sold/off_sale）→ 自家 9003「不能购买自己发布的商品」→ **字段 9001 归位链尾**（`validateOrderInput(body)`，原先越位紧随准入之后）。与契约 `createOrder` description 校验链、后端链逐项一致。`validateReviewInput` 未动。

**独立复演**（verify-s1.mjs，编译产物核对了新旧两版 validateOrderInput 位置）16/16 PASS：

| 场景（新链） | 期望=后端 | 实际 |
| --- | --- | --- |
| 管理员下单 | 9003 管理员无交易能力，不能下单 | ✅ 逐字一致 |
| 不存在商品 + 超长 deal_place | 9002 商品不存在 | ✅ |
| 跨校学生 + 在售商品 | 9002 商品不存在（防探测不区分） | ✅ |
| trading/sold/off_sale 商品 + 超长备注 | 3001 三态 message | ✅ |
| 自家 on_sale + 超长备注 | 9003 不能购买自己发布的商品 | ✅ |
| 自家 trading（3001 与 9003 的相对序） | 3001 先于自家 9003 | ✅ |
| 他人 on_sale + 51/201 字字段 | 9001 `data.fields` 字段级 | ✅ 归位链尾 |
| 正常下单 | 成功 pending_payment | ✅ |
| **旧链对照**（e230adee）同边界输入 | — | 均错走 9001 ✅（4 场景实证此前确有偏离） |

- 📝 备注观察（不计建议、不计阻断）：后端对 `product_id` 非整数输入先抛 9001（order_service.py:184-185），mock 的 `findProduct` 对任意非匹配输入走 9002。该差异在本批修复范围之外、R1 S-1 判建议时即已存在的边缘口径，且 `OrderCreateInput.product_id: number` 类型层 + 表单来源已封死该输入空间，前端不可达。
- 复演方法论说明：种子商品状态以 `initOrders()` 联动后为准（部分商品被种子订单回架/置 trading），首轮脚本误用种子原始状态导致 5 例误报，修正选品后全绿——该坑本身印证 mock 状态联动实现与注释声明一致。

### FE-S5（8b12a8e6 · UserLayout.tsx）——✅ 通过

- **「学生独占」判定与交易域准入一致**：入口 `{isStudent && <NavLink to="/orders">我的订单</NavLink>}`（UserLayout.tsx:59-63），`isStudent = phase === 'student'`——仅认证学生可见；管理员（phase==='admin'）不渲染，与其「9003 无交易能力」一致；unverified 不渲染，不暴露死入口。与路由层 `RequireStudent` + 页面层守卫双层口径完全一致，注释同步更新。
- **可达性**：`nav aria-label="主导航"` + ul/li 语义结构；NavLink 激活时自动输出 `aria-current="page"`；`:focus-visible` 由全局规则覆盖；触控目标 `.user-layout__nav a { min-height: var(--touch-target) }`，`--touch-target: 2.75rem`=44px ✅。
- **令牌零硬编码**：本次 diff 仅 6 行 JSX，取色/间距全部沿用既有令牌（UserLayout.css 全文无色值字面量）✅。
- **顺序与风格一致性**：插在「我的商品」之后、「收藏」之前，与发布/我的商品/收藏的学生区连续排列一致；结构与既有七项逐字同构。
- **窄屏 767px**：`@media (max-width: 767px)` 下 header-inner `flex-wrap: wrap`、nav 全宽换行——新增一项后自动折行，无固定宽度依赖 ✅。`to="/orders"` 无 `end`，`/orders/:id` 等子页正确高亮「我的订单」。

### FE-S6（6763b6cc · usePayPolling.ts）——✅ 通过

- **返回签名零变化**：`PayPolling` 接口与 `return { startPolling, attemptsLeft, result }` 在 diff 中未触碰（git diff 证实）。
- **防重实现**：`inFlightRef`；触发轮先 `attempts += 1 → setAttemptsLeft` 再 `if (inFlightRef.current) return`——**跳过轮仍消耗 attempt 计数**，保持「每间隔一轮、最多 maxAttempts 轮」的时间上界；`inFlightRef.current = true` 在发起前；**then/catch 首行无条件复位**（先于 mountedRef 守卫——卸载后复位也无害）。
- **卸载清理不回归（B-1 教训核对）**：卸载 effect 本次零触碰；页面侧 `animTimerRef` 清理与 then 链 `alive()` 守卫所在文件本批未触碰（git diff 名单无 OrderPayPage）——B-1 修复原样保持。
- **独立复演**（verify-s6.mjs，虚拟时钟 1:1 复刻调度结构）18/18 PASS：

| 断言组 | 结果 |
| --- | --- |
| A 慢响应 1500ms>1s：t=1000 触发轮跳过（在途不叠加，requestCount 恒 1）· 跳过轮 attemptsLeft 8 · t=1500 resolve · 成功后无新请求 · inFlight 复位 | ✅ 5/5 |
| B 响应悬挂：t=9000 按时超时 reject（文案一致，不因等待响应延长）· 全程 1 个在途 · attemptsLeft 归零 | ✅ 4/4 |
| C 快响应 200ms：resolve 时刻与旧版一致 · 残留 interval 定时器空转完毕无悬挂 · result 装配 | ✅ 3/3 |
| D 慢响应在途时卸载：interval 类定时器全清 · 卸载后 promise 不 settle · 无新请求 · then 首行复位无害 | ✅ 4/4 |
| E 旧结构对照（e230adee 无防重）：同场景 t=1000 已叠加第 2 个在途请求（实证此前确有并发叠加） | ✅ 2/2 |

## 三、FE-S2 走查结论独立复核——✅ 结论成立（无 320px 溢出实据）

对走查五类证据独立抽查（非复述，逐条重算/重查）：

1. **cover 定宽配收缩位**：三处全部核实——checkout cover `flex:0 0 auto; width:6rem` + 兄弟 `product-info min-width:0`；列表卡 cover 4.5rem + `info min-width:0; flex:1` + 金额 `flex:0 0 auto`；详情 cover 5rem + `product-info min-width:0`。最小内容宽远小于 320px ✅。
2. **qr 链宽度独立核算**：320 视口 → page-container 内容 288 → `.qr-pay` 内容盒 238（−border 2−padding 24×2；**走查所记 246 系按 space-5=20px 误读，中间值有出入但方向一致**）→ `.qr-pay__qr` 内容盒 212 ≥ QRCodeSVG 定宽 184——**按更保守的真实令牌核算仍富余 28px，不溢出** ✅。
3. **横向 flex 行**：head/head-row/actions/distribution/review-head 均 `flex-wrap:wrap`；`order-card__body` 虽无 wrap，但三子项为「定宽 cover + min-width:0 收缩位 + 定宽短文本金额」，最小内容和 < 320px ✅。
4. **长文本兜底**：title/product-title/name/review-content 均 `overflow-wrap:break-word`；mono 单号 `word-break:break-all` ✅。
5. **antd Modal 自带 max-width**：antd 6.6.6 Modal 默认样式 `maxWidth: calc(100vw - margin×2)` 核实存在，详情页两处确认弹窗无自定义 width 覆盖 ✅。

**独立发现（不推翻走查结论，无实据）**：`user-profile__head`（order.css:326-330）无 wrap 且信息列 div 无 `min-width:0`——纯西文连续长词昵称（注册口径 1-32 字符内合法）经 `overflow-wrap:break-word` 不参与 min-content 计算，理论上可撑破 176px 可用宽。mock 演示昵称全中文不触发、**无实据**，故不计阻断，计建议 R3-1。另 `order-card__no` 无 break 兜底，但 head 已 wrap 且 21 字符 mono 12px≈151px 不溢出，不计。

## 四、全量清单逐条回执（任务级 5 + 审查重点 8）

图例：✅ 通过 · ❌ 阻断 · ⚠️ 建议 · ➖ 不涉及。换审口径：全部在 HEAD 6763b6cc 重新取证；本批未触碰项标注「增量零变化 + R1 结论复核」。

### 任务级（5 组）

| # | 项 | 判定 | 定位与说明 |
| --- | --- | --- | --- |
| 1 | 类型纪律：无契约外私改 / any 滥用 / 组件零请求 | ✅ | 本批 3 文件 grep `any`/`as any` 零命中；diff 不含 types.ts（gen:api ×2 幂等零漂移）；组件/页面/hooks 层 `fetch(`/`axios` 零命中 |
| 2 | 权限四态路由与页面入口 | ✅ | 五条 orders 路由挂 `RequireStudent`、`/users/:id` 挂 `RequireVerified` 未触碰；FE-S5 新导航 isStudent 判定与守卫一致；页面层二次守卫保持 |
| 3 | 错误处理：code!=0 用户可见反馈、加载空态 | ✅ | 本批 diff 未触碰任何页面；R1 逐页四类码消费结论增量复核保持；FE-S1 修复使 9001 消费路径与真实后端码序一致 |
| 4 | mock 与契约同构 | ✅ | FE-S1 复演 16/16（含管理员 9003 message 逐字、3001 三态、9001 data.fields）；qr_content 固定文案契约 2 处/mock 1 处逐字一致复验；validateReviewInput 未动 |
| 5 | 可达性 / 响应式与令牌 / 性能（lazy） | ✅ | 可达性基线：FE-S5 逐项核；响应式：FE-S2 五类证据独立核算无 320px 溢出；三 CSS 全令牌零硬编码色值；lazy：build 产物六新页独立 chunk 为证 |

### 审查重点（8 条）

| # | 项 | 判定 | 定位与说明 |
| --- | --- | --- | --- |
| 1 | mock 同构（types.ts 逐字段） | ✅ | R1 逐字段比对结论增量零变化（本批仅挪 validateOrderInput 一行，不涉字段）；qr_content/错误路径复验同上 |
| 2 | 轮询卫生（卸载清理、防重、转圈实现） | ✅ | FE-S6 复演 18/18：防重生效且时间上界保持；卸载清理 effect 与页面动画清理均未触碰——B-1 修复保持；转圈实现未触碰 |
| 3 | 动作矩阵 role×status | ✅ | OrderDetailPage 未触碰，逐行复核保持；R1 全九宫格结论维持 |
| 4 | URL 同步 replace | ✅ | OrderListPage 等未触碰；R1 结论维持 |
| 5 | 校区筛选数据源 | ✅ | FilterBar 未触碰；R1 结论维持 |
| 6 | 错误消费四类码 | ✅ | 未触碰；FE-S1 归位后 mock 边界返回码与真实后端逐项一致，前端消费文案语义不变 |
| 7 | 可达性（Rate 键盘、aria-busy、aria-disabled） | ✅ | 未触碰；R1 结论维持 |
| 8 | 范围核验（存量页面零触碰） | ✅ | `git diff e230adee..HEAD --stat`：恰 3 文件 +19/−2；不含 FE-S3、FE-S4、docs/api/、types.ts、其他页面/组件/全局样式——G1 未采纳两项确未夹带 ✅ |

## 五、结论

**零阻断（阻断 0 · 建议 1）**，G1 建议修复覆盖完成，b3fe 维持 R2 零阻断出口状态。

| 分级 | 项 | 定位 | 说明与方向 |
| --- | --- | --- | --- |
| ⚠️ R3-1 | `user-profile__head` 信息列缺 `min-width:0` | order.css:326-330、UserProfilePage.tsx:106-137 | 纯西文连续长词昵称（≤32 字符合法输入）下 `overflow-wrap:break-word` 不参与 min-content 计算，理论上可横向撑破 320px；mock 中文昵称不触发、无实据，故建议级。方向：信息列 div 补 `min-width:0`（或 head 加 wrap），与 b2 `ProductCard` 同类结构先例对齐 |

- **FE-S1/S-5/S-6 三项修复全部核实有效**：S-1 校验链与后端逐项一致（独立复演 16/16，旧链偏离实证）；S-5 导航入口与交易域准入/守卫一致、可达性与令牌基线全过；S-6 防重生效且签名/时间上界/卸载清理零回归（复演 18/18，旧结构并发叠加实证）。
- **FE-S2 走查结论成立**：「无 320px 溢出实据、不改码」经独立核算维持（qr 链中间值系对 space-5 的取值误读，按真实令牌核算结论不变且更保守）；R1 S-2「无增强断点」风格项随用户取舍关闭。
- **R1 建议 6 项去向核验**：S-1/S-5/S-6 已修复并覆盖审查、S-2 走查不改码、S-3/S-4 用户未采纳且确认未夹带实现——全部销账口径与 G1 取舍一致。
- 建议项 R3-1 不构成合入障碍，可随 b4/b5 或收尾批次消化。**b3fe T1 审查循环（R1→R2→R3）至此闭环，可进入后续批次闸门。**

---

# b3fe · 前端交易界面 · T1 复审（R4 · 聚焦）——R3-1 修复覆盖

_复审 agent：zai-coding-cn/glm-5.3 · 被审 HEAD 3b7bfa63 · 聚焦理由：单行防御性 CSS 无行为语义，R3 刚完成全量重跑_

## 一、动态验证记录

| 验证项 | 结果 | 明细 |
|---|---|---|
| git 范围核验 | ✅ | `6763b6cc..HEAD` 恰 1 提交 `3b7bfa63`，diff 恰 2 文件：`order.css +5`、`UserProfilePage.tsx +1/−1`；`git status --porcelain` 空，工作区干净；不触碰 docs/api/、types.ts、其他页面/组件 |
| `pnpm lint` | ✅ | oxlint：0 warnings / 0 errors（81 文件、116 规则，16ms） |
| `pnpm build` | ✅ | `tsc -b && vite build` 零错误，✓ built in 175ms |
| `pnpm gen:api` ×2 幂等 | ✅ | 两次生成后 `git status --porcelain` 均为空——生成输出与提交版本逐字节一致，types.ts 未被本次修复扰动 |

## 二、修复正确性与回归核验

**1. 类名落点正确 ✅**
- UserProfilePage.tsx:120：`<div className="user-profile__info">` 恰为 R3-1 指认的信息列——包裹 `__name`（display_name）/`__sub`（昵称）/`__credit`（信誉分）三行，位于 `.user-profile__head` 内、avatar 之后的第二个 flex 子项。

**2. min-width:0 真正参与 flex 收缩 ✅**
- order.css:326-330：`.user-profile__head` 确为 `display: flex; gap; align-items: center`；
- order.css:337-338：avatar 为 `flex: 0 0 auto`（不收缩），故空间不足时收缩责任完全落在信息列；flex 子项默认 `min-width: auto`（取 min-content），而 `__name` 的 `overflow-wrap: break-word`（:361）对不可断行的纯西文长词不降低 min-content——新增 `min-width: 0`（:333-335）恰好解除该下限，使信息列可被压缩、`break-word` 在压缩后生效。机理完整，修复对症。

**3. 与 b2 先例同构 ✅**
- product.css:145-150：`.product-detail__seller-info { display:flex; flex-direction:column; gap; min-width:0 }`——同为「flex 行内信息列 + min-width:0」防御模式，本次仅因该 div 无既有规则而走独立类名块 + 补 className，语义等价；仓内 UserLayout.css:71、ProductCard.css:28 等亦为此成熟先例。

**4. 无视觉回归 ✅**
- 新增规则唯一声明为 `min-width: 0`，不含尺寸/间距/颜色/排版属性；正常中文昵称路径下（宽度充裕）flex 项目不会被压缩至 min-content 以下，渲染结果零变化，仅窄视口/超长西文词场景下收缩行为被解锁。注释亦准确说明了动机与先例出处。

**5. 类名冲突排查 ✅**
- 全仓 grep：`.user-profile__info` 仅 2 处——order.css:333（本次定义）+ UserProfilePage.tsx:120（本次使用），无既有定义冲突；`user-profile__head` 仅 UserProfilePage.tsx:106 一处使用（`__heading` 为独立类，无串扰）。

## 三、结论（阻断 0 / 建议 0；R3-1 关闭）

- ❌ 阻断：无
- ⚠️ 建议：无
- ✅ 通过：修复正确性（类名落点、flex 收缩机理、b2 同构）、无视觉回归、lint/build/gen:api×2 幂等、范围核验，全部通过
- ➖ 不涉及：23 项全量重跑（聚焦理由成立：增量为一行级防御性 CSS，无行为语义，且 R3 已在基线 6763b6cc 完成全量）

**R3-1 已修复关闭**：`.user-profile__info { min-width: 0 }`（order.css:333-335）+ 信息列裸 div 补 className（UserProfilePage.tsx:120）精准消除指认缺陷，验证全绿，本轮无新增发现，建议级遗留清零。T1 可进入收官归档。
