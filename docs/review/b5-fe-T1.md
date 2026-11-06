# b5 前端任务级审查 T1

## R1 · 局部审查，未通过

- 审查对象：`feat/fe/b5-admin-ui`，`1c7233d4e8f6a38786bb41794379dff3cca2c197` 相对 `51abf839`。
- 独立审查代理：`63aeefdc-4dc7-4e88-a540-4fe3826008c7`。审查只读，调用 `frontend-designer`；未修改文件、安装依赖或绕过浏览器沙箱。
- 结论：**至少 4 项阻断；本轮未完成全量审查，不能作为完整 T1 通过凭据。** 未完成全部 diff、需求、契约、任务卡、设计及测试逐条审阅；修复后原审查者须补全全量清单并复审。

### 阻断

1. **确认页切换商品沿用旧确认对象。** `OrderCheckoutPage.tsx:58–66,97–112,119–129,184–210` 依赖 `useQueryList.ts:30–31,44–48,78–83`；参数变化时旧 data 保留、`loading=false` 而 `fetching=true`，可能在 B 的 fresh 请求未返回前提交旧商品 A 与旧确认价。依据任务卡 151–152，商品/请求变化须清资格、隔离旧响应。修复应防旧数据渲染及提交、对齐 URL id 并增确定性交错测试。此为静态时序，未做浏览器复现。
2. **未读增量被旧全量结果覆盖。** `UserLayout.tsx:57–67` 使用 revision 判过期，但 `chatUnreadStore.ts:30,42–57` 的 `addOne`/`clearOne` 不递增 revision。Node 加载真实 store 复现 `addOne` 后旧空结果抹掉未读，以及 `clearOne` 后旧结果恢复已读；需统一版本或可靠合并并测两种交错。依据任务卡 122–123、291；非浏览器实测。
3. **管理端普通图片缺 SW 隐私读取门禁。** `router/index.tsx:100–116` 使用独立 `AdminLayout.tsx:49–52`；`ProductDisposePage.tsx:55–57` 渲染普通封面，而 `UserLayout.tsx:39–42,209–217` 的门禁不覆盖管理布局。依据任务卡 157–161 的普通图片读取前核验；需按权限与实际读取入口补门禁和 controller 变化处理。静态路径证据，不称已泄露，真实浏览器待验。
4. **管理横滚表缺可聚焦具名的实际滚动元素。** 原先分类、统计表之外，同源审查核对 `@rc-component/table@1.11.1` 的 Table.js 并用 ReactDOMServer 实测：用户、商品、日志、分类及学校导入结果共五张 Ant 表的实际横滚层是缺 tabindex/名称的内层 `.ant-table-content`；外层 region 是否本身可滚无法仅从属性保证。统计页两张实际 `.admin-stats__table` 同样缺明确属性。依据任务卡 299，应使真实滚动元素可聚焦并具可访问名称，或使具名外层成为唯一实际滚动层。此为 SSR/源码证据，浏览器可能具备自动聚焦，但不代替任务卡明确要求；320px Tab/方向键仍待实测。

### 后续补充阻断与待核事项

5. **管理 mock 错误字段及消息不符。** `mock/admin.ts:38–44,94–98,216–237,321–325` 的字段消息及校区索引键与冻结契约 `docs/api/openapi.yaml:174–205` 不一致，例如驳回 reason；测试原只断 code，未核完整 envelope。
6. **学校 PUT 校验顺序不符。** 契约 `openapi.yaml:5590–5595` 要求字段校验 422 先于重名 409；`mock/admin.ts:221–237` 先查重名。存在学校、重名且多校区空集合的组合应按约定先 422 并零写。
7. **用户管理缺角色列。** 需求 FR-ADM-02 `docs/需求分析.md:11,164–165` 要求展示角色；`UserManagePage.tsx:42–47` 的列未显示，权限按钮差异不代替角色展示。
8. **订单详情重试状态错误。** `OrderDetailPage.tsx:79–112,189–195` 初次失败后重试成功未清旧 error；刷新失败静默并可能保留旧详情。需请求/身份世代隔离及失败可见。
9. **上传 mock 丢 HTTP 状态。** `mock/uploads.ts:84–102` 部分管理拒绝和字段错误构造 `ApiError` 未传 status，与上传契约的 409/9003、422/9001 不符，需完整错误体断言。
10. **订单评价页重试状态错误。** `OrderReviewPage.tsx:84–99,174–179` 初始失败后重试成功未清 error，`StateView.tsx:34–44` 仍显示旧错误。
11. **支付页缺常驻中性说明。** `OrderPayPage.tsx:228–250` 未见任务卡第 144 行要求的详情/支付/评价中性说明，正常、终态及异常态须核。

**用户已裁定的订单封面项：** mock API 须遵守订单封面路径 pattern；data URI 仅可用于 mock 展示映射，不豁免 API schema。目标 `aa9c22ea` 尚未满足，已另派独立修复代理；不等于真实图片已泄露。独立只读核对确认：管理日志非法 `target_type` 的外层状态 422/9001 和 message「参数校验失败」已定义，但对应 fields 键及其逐字文案未明确；学校手工 CRUD 的重复校区名称规则未明确，不能把导入的逐行失败规则直接外推。暂不擅自裁定或修改；用户已授权先修不依赖歧义的确定部分。

### 任务级清单回执（补充审查进行中）

| 条目 | 结果 | 核实范围与缺口 |
| --- | --- | --- |
| 类型纪律 | ⚠️ 未完成 | `api/admin.ts:1–9,11–68` 使用生成类型及 18 个客户端；未穷举字段、类型断言和全部 mock；未独立运行生成对比。 |
| 权限四态 | ⚠️ 未完成 | `authStore.ts:6–13,43–47`、`router/index.tsx:50–75,100–116` 与聊天入口有静态证据；未完成浏览器双账号验收。 |
| 错误/加载/空态 | ❌ | 阻断 1、2；`http.ts:119–140,143–190`、认证页有局部证据，未证明所有调用链。 |
| mock 契约 | ⚠️ 未完成 | 未逐字段核完 18 操作和错误顺序；用户批准的 XLSX Worker 仅可信样例，不能证明真实服务安全。 |
| 可达性 | ❌ | 阻断 4；键盘、对比度、触控和读屏未完成浏览器验证。 |
| 响应式/令牌 | ❌ | 阻断 4；320/768/1024 视觉未测。 |
| 性能 | ⚠️ 未完成 | 路由懒加载及部分图片 alt/lazy 有静态证据；统计 chunk 约 1.47 MB 为开发报告、非本审查独立构建。 |

### 未覆盖与证据边界

审查后续补充：五个仓内 Node 测试已独立运行退出 0，直接 tsc app/node 与 oxlint 通过，临时生成类型与仓库逐字一致，mock=false 的临时 Vite 构建退出 0；StatsPage chunk 实测 1,465,993 bytes、gzip 429.23 kB。测试判别力仅覆盖 mock、Node/adapter 等局部行为，未覆盖真实 React 路由切换、页面/角标交错或真实后端。管理七页、危险操作、共享状态、聊天页面级/多 SID/迟到帧、订单快照/图片授权及全部契约仍有未动态验证项，不得以局部测试通过推断全部验收通过。真实浏览器、Service Worker、后端、数据库事务及 Socket.IO/E1 均未验证；浏览器先前因沙箱拒绝失败，不得绕过。非 mock 包含 `mock-token-` 字面只表明模拟代码字面残留，不等于真实令牌泄露；可达性待核。

用户已批准 `read-excel-file@9.3.14`、前端 `package.json`/锁文件和 `schoolImport.worker.ts` 白名单例外；页面 mock 提示仅可信样例。Worker 超时不保证内存隔离、ZIP 炸弹或 XML 安全，真实后端必须独立验收。

## R2 · 同源复审，未通过（进行中）

- 对象 `aa9c22ead842fb70851430dcaf79e3bf72c190ee`；原审查者 `63aeefdc-4dc7-4e88-a540-4fe3826008c7`。
- 已独立复跑五项 Node 测试、tsc app/node、oxlint、生成类型比对及 mock true/false Vite 构建，均成功；统计 chunk 1,466,171 bytes，有大包警告。不能据此声称真实浏览器、后端或 WS 验收通过。
- R1 原问题：1 旧商品静态路径已修，React 实际交错未验；2 旧未读快照覆盖在 store 层修复但引入下述新阻断；3 管理封面静态加门控，真实 SW 未验；4 五 Ant 表和两统计表已加属性或 effect，真实键盘走查未验；5 已修具体 mock 文案/字段但未穷尽 18 操作；6 指定 PUT 校验次序已修且 Node 测试通过；7 角色列已补，浏览器未验；8 订单详情加载逻辑已修，未挂真实 React；9 指定上传错误状态已修，mock 测试通过；10 评价重试 reducer 已修，真实 React 未验；11 支付说明已置外层并做 SSR，客户端各态未验。以上不是最终全量清零结论。
- **R2 新阻断：revision 职责耦合。** `chatUnreadStore.ts:53–65` 将每次 addOne/clearOne 的计数修订与 `ConversationListPage.tsx:26–43` 的组件 key 共用，消息使列表重挂、重置分页与历史 presence；同一 revision 也使未知会话 A 的权威历史重查被另一个会话 B 的计数变化误判过期，ticket 清除后没有重查。审查者用真实 store 的 Node 交错实证 A 保持 unknown 且未刷新；非真实浏览器证据。修复须分离计数快照版本与可读/身份/连接世代，同时保留旧全量保护及 deny/suspend/切号失效。

## R3 · 同源复审，未通过（进行中）

- 对象 `a54c1242c61df8c5a1afbab951f7a100eab8b46a`；原审查者 `63aeefdc`。五项 Node 测试、tsc、oxlint、临时类型比对与 mock 两种构建独立复跑通过；不代表真实浏览器或后端通过。
- R2 计数变化触发列表重挂、计数变化误失效未知会话重查的**具体触发**在 store/SSR 范围已修，订单 mock 封面 API pattern 在已测试范围对齐用户裁定；真实 React、图片源站和 SW 尚未验证。
- **R2 列表全局 key 耦合同根残留：** B 会话 authorize/deny 仍改变全局 `readableRevision`，`ConversationListPage.tsx:26–47,64–65` 整页重挂并清除无关 A 的分页/presence。真实 store 的 Node 结果证实 B 授权/拒绝分别改变 key；React 挂载与浏览器未实测。已派 `6a622432` 在独立 R3 分支按会话粒度修复。原审查者判定这是该全局 key 阻断在 R2/R3 连续两轮；R1 的旧快照覆盖是不同阻断，不得直接合算三轮。若下一轮该同根阻断仍未清，H3 要求停止并上报用户。
- **封面加载状态新问题：** mock 异步解析前 hook 返回 null，列表/详情立即显示「历史封面不可用」，混淆加载与缺失。已派 `7439babe` 修复并补授权反例，不能称真实浏览器已验。
- 已知非阻断/未验证事项：订单卡 `aria-label` 对角色和缺失占位的可访问名称覆盖待核；统计 chunk 1,466,171 bytes 大包警告；浏览器 320px/键盘/读屏、真实 SW/源站/后端与双 SID E1 未验。未运行的任务卡验收不应勾选通过。

## R4 · 同源复审，代码问题未复现但验收证据不足

- 对象 `5a40d315078767da6d00440f843403940c5bcd09`，相对 R3 八文件范围核查；原审查代理 `63aeefdc`。独立复跑五测试、tsc app/node、oxlint、临时生成类型对比和 mock true/false 构建通过；构建 StatsPage 1,466,171 bytes，有大包警告。
- **结果：本次已证实代码缺陷阻断 0，但至少三组任务级验收证据阻断，不能宣布 T1 通过。** 缺证不是断言代码必然损坏，也不等于真实浏览器、后端和 WS 已通过。
- R3 的全局列表 key 耦合在现有源码、store 交错和注入 SSR 覆盖范围已消除，H3 不触发；真实挂载时 effect/订阅仍未验证。封面 loading、角色与占位名称的原静态问题已修；真实图片与读屏未验。
- **R4 后续补测新增代码阻断：** 独立补测及原审查者复核确认 `mock/orders.ts:550–566` 将 `product_id=0/-1` 提前作为字段错误 422，而冻结 `OrderCreateInput` 为 integer/int64、无 minimum，创建订单规定类型校验后资源不存在返回 404/9002，且先于缺确认价等字段错误。需对合法整数不存在商品走资源检查并保证零写；非整数仍 422。mock 与历史后端的 body/product_id 字段逐字文案虽不同，但冻结订单契约未指定，不能仅以此判阻断。此发现晚于上述 R4 初始“已证代码缺陷 0”的时间点，独立修复待验。
- **任务级证据 1：** 聊天 mock 的真实 React 消费者 H1/JOIN/发送/已读 9003、会话/身份代际和四分支恢复，现有 store/手接 subscription/SSR 不执行页面 effect，不能替代。
- **任务级证据 2：** 320/768/1024 响应式、Tab/焦点/横滚、modal、触控、AA 对比及读屏走查没有真实浏览器或人工记录。先前浏览器受沙箱拒绝，不绕过；允许的环境须完成。
- **任务级证据 3：** mock 创建订单经 JSON 边界的完整负例与前序组合、完整 envelope 和零写；商品标题固定空白/50–51 码点/孤立 surrogate 的 create/update 与 UI 往返、实际确认页路由/变价交错尚未完整覆盖。
- int5/真实环境独立门禁包括真实 Socket.IO 双 SID/E1/停服核验、真实图片 Cookie/源站与代理 no-store/SW 旧缓存、数据库/文件锁和 MySQL Unicode；mock 及 Node 不可替代。演示浏览器与 SW 无法确认时须停止演示。

## R5 · 同源复审，证据门禁仍未通过

- 对象 `582353d3562599f20d4e649d09c6c8c7e3382cf2`，相对 `5a40d315` 三个增量文件；审查代理 `63aeefdc`。
- 原 mock `product_id=0/-1` 的 422/404 契约阻断在代码与覆盖的 Node 测试范围已消；未发现新的已证实代码缺陷。六项 Node 测试、tsc app/node、oxlint 0/0、临时类型对比及双模式构建独立通过。标题测试中的一个旁路变异负控按预期失败，不证明所有变异或真实 UI/后端均已验证。
- **任务级仍未通过：**聊天真实 React 消费者与四分支/能力竞态无实际挂载证据；320/768/1024、Tab/焦点/横滚/modal、触控、AA 及读屏走查无实际记录；订单 mock/Unicode 矩阵虽补强，仍缺部分资源前序组合、全部关联状态零写、交易/评价文字及真实确认页交错。
- int5/演示独立门禁不变：真实后端/DB/文件锁、raw HTTP、MySQL Unicode、Socket.IO/E1、Cookie/代理/SW 与双 SID/停服核验。缺证不等于已证功能故障，也不能称通过。

### 用户手工走查（进行中，2026-11-03）

用户在隔离浏览器确认 `USE_MOCK=true`、无当前 SW controller 且无注册。桌面用户管理页截图可见角色列及学生角色；用户报告可用 Tab 在操作按钮间移动并用左右键横向滚动，后续截图设备模拟器显示视口宽度 320px，按钮焦点可见。用户随后提供 768px 和 1024px 截图并报告筛选项符合条件；截图中的筛选项未见明显重叠，但窄表头/角色文字出现逐字换行，作为可读性观察。另用户报告商品处置「强制下架」弹窗自动聚焦原因框，Tab 在原因/取消/确认间移动，Esc 关闭后焦点回到触发按钮；截图可见原因框焦点。此结果只限该弹窗和用户观察到的焦点移动，不单独证明完整焦点循环。该记录不证明真实滚动元素自身获得焦点，不覆盖其他表、其他 modal、屏幕阅读器、对比度或真实后端。浏览器用户当前仍在走查；不得切换或合并其使用的工作树。

### 后续交易文本分项预核（非最终 R6）

独立分支 `b0d34e963d7b2c7129d3647de20ce5885d1efba9` 修复 mock/validator 码点长度与非字符串评价问题，原审查者只读预核：六测试、tsc、零告警 lint 通过；三个构建期变异（标题完全绕过、评价 trim、sold 先序被移除）均被各自测试捕获。未验证真实 React 输入/提交、浏览器、HTTP、数据库及全部不可观察状态；`null` schema 与描述的歧义未裁定。该隔离分支随后已在用户停止服务后汇合至前端任务分支 `3a50f560`；用户所见手工结果对应汇合前的 `582353d3`，不能推断新版本其他页面已实测。

## R6 · 同源复审，未通过

- 对象 `3a50f560ecdfa7d2ad123d5b5c1711b9bfa71f6e`，原审查者 `63aeefdc`；六项测试、tsc app/node、oxlint、临时类型比对、双模式构建及三个变异负控独立执行符合预期。
- 三组**既有、此前漏报的代码阻断**：① `OrderCheckoutPage.tsx:240–251,289–345` 与 `OrderReviewPage.tsx:160–165` 收到 9001 且 fields 缺失/为空/只含页面未绑定键时无可见反馈，与规范 code!=0 用户可见要求冲突；② `mock/orders.ts:530–534,789–799` 的 `mockReviewOrder` 对整个 body 为 null/undefined 抛 TypeError 而非 required object 的 422/9001；③ `mock/users.ts:96–98` 的 sessionMissing 构造 1001 未携带冻结契约要求的 HTTP 401，受保护 mock API 可到达，本批卡第152行要求 mock 保留状态。整个 body 的 object 约束与 `content:null` 的未裁定歧义不同；③静态及隔离入口证据不能等同普通 UI 已复现，mockGetMe 的独立分支已有401。三项分别派代理 `a73b7c86`、`ac77fd85`、`2d48c0cd` 修复，未认定为 Unicode 补丁引入。
- 用户已提供的用户管理 320/768/1024 与单个强下架弹窗局部走查按前节记账，但其他表、C 端、读屏、AA 和触控等仍缺任务级证据；聊天真实 React 消费者交错、订单 UI/完整 mock 矩阵也仍待验证。真实后端、MySQL、Socket.IO/E1、源站/SW/代理仍为独立 int5/演示门禁。

## R7 · 同源复审，证据门禁仍未通过

- 对象 `39a3228fd932929d74265b4eee66c7ec71eb8278`，相对 R6 `3a50f560` 的七文件；原审查者 `63aeefdc`。工作树干净，六项测试、三个各自命中目标的变异负控、tsc app/node、oxlint、临时类型对比和两种 Vite 构建独立执行通过。
- R6 三组已证代码阻断在当前源码与对应 Node/helper 测试覆盖范围内消除：9001 无可见反馈、mock 评价非对象 body 的 TypeError、mock 未登录 1001 缺 HTTP 401；本次增量未发现新的已证代码阻断。不等同真实 React、浏览器或后端验收通过。
- **任务级仍未通过**：聊天真实组件/四分支与竞态、其余页面和表格的键盘/焦点/横滚及读屏/AA/触控/视口走查、订单实际确认交互/文本安全展示与完整可观察状态测试证据仍缺。用户手工结果仅按前节限定范围记账。
- 独立 int5/演示门禁包括真实后端数据库/文件锁/raw HTTP、WS/E1/多 SID、Cookie/SW/代理；不能以 Node/SSR 替代。StatsPage 1,466,171 字节大包保留性能建议，模拟令牌前缀字面不是实际凭据泄露证据。

### 用户暂停前：两个隔离测试分项预核（非统一 R8）

- 用户亲自安装并批准 `jsdom@30.1.3`，前端依赖提交 `d23feb01`。订单测试分支 `ac70bbf77695f329a6bf06787b67795e7fe0a691`、聊天测试分支 `f5c5d34410a417e53a2bcadcce9fdea549e11331` 均尚未合入前端 feat；用户要求完成当前测试后暂停，不得自行继续修复或后续批次。
- 原审查者 `63aeefdc` 在隔离依赖副本与进程级禁网下独立实跑：订单真实 React/jsdom 与假 Axios 通过，去除 checkout key 的变异被「B 未决时不得提交旧 A」行为断言捕获。未覆盖全部身份错误/Unicode UI/真实浏览器/SW/HTTP/DB。
- 聊天最终测试在 `TMPDIR=/tmp`、无私有 loader 的隔离副本及禁网 guard 下普通 Node 实跑通过；真实 `ChatWindowPage` 与 socket wrapper，fake Socket.IO 传输和 Axios，覆盖 JOIN/SEND 9003 及部分断线/切号。READ、H2 失败/畸形、上传中撤权、完整列表/布局和四分支仍未覆盖；旧提交 `06e2acb` 常规 Node 因 dayjs 子路径失败，非通过证据，最终 `f5c5d344` 已修复测试构建解析。
- 上述均为分项测试，不是统一最终 SHA 的 R8，不构成任务级 T1 通过；真实浏览器、真实 Socket.IO、后端及源站验收仍独立未完成。

## R8 · 换审全量重跑，未通过（已证代码阻断 0；范围核验 1 项阻断；证据门禁未齐）

### 换审声明

- R1–R7 由原审查实例 `63aeefdc-4dc7-4e88-a540-4fe3826008c7` 执行；该实例属前一对话，已不存在，无法同源续审。按项目规范「复审 agent 更换时必须重跑全量清单并在报告中注明换审」执行本轮（R8）。本轮为全新独立审查代理，未继承前轮上下文，全部结论由本轮独立取证：必读材料全文重读、`d23feb01..849c1c18` 增量逐 commit 核验、两新测试文件逐行审读、隔离副本全量复跑、变异负控独立重做、R1–R7 阻断在当前源码逐条重新定位（不轻信前轮结论，前轮报告仅作为定位索引）。
- 报告追加于主仓未跟踪文件 `docs/review/b5-fe-T1.md`（延续既有惯例只写盘不提交）；R1–R7 既有内容未改动。

### 审查对象与基线

- 被审分支 `feat/fe/b5-admin-ui` @ `849c1c187c0853c77faf48db3fb9e5e7b1938088`，worktree `.worktree/b5fe`，全程 `git status --porcelain` 为空、HEAD 未变；本轮零文件改动、零安装（未运行 pnpm install/add/update）。
- 基线 `51abf8398e5f7e87a9bb56dc888a5c20b054863a`（与 R1 同款）；冻结契约 `164a60e4`（`docs/api/openapi.yaml` 与 `websocket-事件.md` 在 `164a60e4..849c1c18` 零差异，实测确认）。
- 手段边界：测试/构建在隔离副本 `/tmp/b5fe-r8-review/campus_frontend`（`cp -R` 含 node_modules，439MB；抽查+前 500 文件 inode 全部不与原目录共享；1014 个符号链接全部解析在副本内、零悬空、零外链；结束已核对绝对路径删除副本及临时文件）。全程注入 `HTTP(S)_PROXY`/`ALL_PROXY`（含小写）→ `http://127.0.0.1:1`、`NO_PROXY`/`no_proxy` 清空；pnpm 未实际调用（直接使用 `node_modules/.bin` 可执行文件，零下载路径）。未做真实浏览器自动化；报告不输出任何凭据。

### A · 增量审查（`d23feb01..849c1c18`）

- **汇合结构**：`66b94f78`（merge `ac70bbf7` 订单测试分支，第一父 `d23feb01`）→ `9e8429a2`（merge `f5c5d344` 聊天测试分支，第一父 `66b94f78`）→ `849c1c18`（修复提交）。两次 merge 对第一父的 diff 均恰为对应单个测试文件，无夹带；`git diff ac70bbf7 849c1c18 -- tests/b5-order-checkout.mjs` 为空（逐字一致），`git diff f5c5d344 849c1c18 -- tests/b5-chat-capability.mjs` 恰为 2 行（`_env.mjs` import + 注释）。总 diff 恰为 `tests/_env.mjs`（新增 2 行）+ 聊天测试 2 行 + 订单测试文件。`d23feb01` 的 jsdom 依赖提交（用户亲自安装批准）在基线之外、本轮范围核验按用户 R7 记账处理。
- **订单测试逐行审读**（`tests/b5-order-checkout.mjs`，398 行）：断言均为具体行为断言（POST body 逐字 JSON、按钮 disabled、文本出现/不出现、请求计数、store 状态），无恒真/恒假；`take()` 断言请求必须存在（L257-261）；source 护栏（L17-19）+ SSR（L96-99）+ reducer/scope 交错（L100-160）+ 真实 React/jsdom 七组场景（L286-392）。时序全部用 deferred+act+setImmediate 确定性构造；`finally` 清理完整（临时目录前缀守卫删除 L396-397、JSDOM close/router dispose/globals 还原 L276-282、`net.Socket.prototype.connect` 还原 L249/277）。内建变异钩子 `B5_MUTATE_CHECKOUT_KEY`（L48-52）先断言变异目标命中（L50）再替换。
- **聊天测试逐行审读**（`tests/b5-chat-capability.mjs`，824 行）：store/协调器交错（L32-302）、禁网护栏自负控（L345-348，fetch/socket/XHR 各断言触发）、两隔离构建上下文模拟双 SID（L467-482，非单 Map 覆盖）、presence 两阶段提交前拒绝/提交后迟到帧可交付（L491-534）、真实 `ChatWindowPage` JOIN 9003/H1 迟到/H2 true-false（L588-666）、SEND 9003 五场景含 timeline 顺序断言（L670-805）。fake 传输只实现 `src/api/socket.ts` 实际使用的 socket.io-client 表面（on/off/emit/removeAllListeners/disconnect），Axios 走真实拦截链仅替换 adapter——与真实边界签名一致（两测试全绿佐证表面覆盖充分）。timeline 断言（L789-792）为强顺序断言；卸载后监听清空断言（L658、L796）与全局禁网计数断言（L809）防泄漏。清理完整（`finally` 嵌套还原全部全局与传输、临时目录前缀守卫删除 L811-823）。时序假设：除 L550 一处真实时间 `setTimeout(350ms)` 等待 mock socket 错误回调外均为确定性构造（见建议 4）。
- **`_env.mjs` 修复正当性**：`process.env.NODE_ENV ??= 'development'` 位于聊天测试首个 import（L4），先于 vite/react-dom/antd 加载。`??=` 语义独立实证：未设置/null 时补 `development`；**显式 `NODE_ENV=production` 不被覆盖**（node -e 实证）。修复背景（vite@8.3.4 build() 在 NODE_ENV 未预设时改写 'production' 且不恢复）与实测行为自洽：裸环境与 `NODE_ENV=development` 双跑 rc=0 且输出逐行一致。副作用实证：显式 `NODE_ENV=production` 调用方下测试 **fail-fast rc=1**（`TypeError: act is not a function`——React 19 的 `act` 仅存在于开发构建，顶层 import 的 production React 无 `act`），不产生假绿；但测试 L3 注释「使测试不依赖调用方环境」对显式 production 场景属过度声称（见建议 1）。订单测试不 import `_env.mjs`、自行 save/restore（L41,60-61），裸环境实测 rc=0，两测试处理方式不对称（见建议 4）。

### B · 独立复跑记录（隔离副本，禁网护栏）

| # | 项目 | 命令要点 | rc | 关键输出 |
| --- | --- | --- | --- | --- |
| 1 | `b5-mock-contract.mjs` | `node tests/…`（禁网 env） | 0 | CSV/XLSX mock：首表/行号/部分成功/共享状态/1000-1001/坏文件/取消/超时/原因码点通过 |
| 2 | `b5-error-mapping.mjs` | 同上 | 0 | 五订单入口、角色/状态/文案反例及管理员权限映射通过 |
| 3 | `b5-order-privacy.mjs` | 同上 | 0 | 订单冲突/确认价/匿名快照、普通图三态/重绑/跨资源、切号与跨校防探测通过 |
| 4 | `b5-text-roundtrip.mjs` | 同上 | 0 | 标题/交易文本 validator/mock 边界及原文通过 |
| 5 | `b5-order-checkout.mjs` | `env -u NODE_ENV node tests/…` | 0 | 确认页路由乱序、手动重确认、unknown、切号与 9001；502 伪身份码、支付 in-flight 通过 |
| 6a | `b5-chat-capability.mjs` | `env -u NODE_ENV node tests/…` | 0 | 资格交错、双 SID presence 双阶段、JOIN/SEND 9003 交错、禁网护栏负控通过 |
| 6b | `b5-chat-capability.mjs` | `NODE_ENV=development node tests/…` | 0 | **与 6a 输出逐行一致（diff 为空）**，符合既定运行口径 |
| 7 | `tsc -p tsconfig.app.json --noEmit` | `node_modules/.bin/tsc` | 0 | — |
| 8 | `tsc -p tsconfig.node.json --noEmit` | 同上 | 0 | — |
| 9 | `oxlint` | `node_modules/.bin/oxlint` | 0 | 0 warnings and 0 errors（110 文件） |
| 10 | `gen:api` 零漂移 | 副本内 `openapi-typescript ../docs/api/openapi.yaml -o src/api/types.ts`（契约副本取自被审工作树，与 `164a60e4` 零差异） | 0 | 重生成 8425 行与交付版本**逐字一致（diff 为空）**；首次因副本无 `../docs` 失败属环境问题，补契约副本后重跑确认 |
| 11 | `vite build`（`VITE_USE_MOCK=false`） | `node_modules/.bin/vite build` | 0 | StatsPage `1,466,171` bytes（gzip 429.28 kB）；大包警告（>500 kB）保留 |
| 12 | `vite build`（`VITE_USE_MOCK=true`） | 同上 | 0 | StatsPage `1,466,171` bytes（gzip 429.27 kB）；同警告 |
| 13 | 生产产物 `__b5mock` grep | `grep -rl __b5mock dist/` | — | **两种模式产物均零命中**（验收标准⑦通过） |
| 14 | 范围核验 | `git diff --name-only 51abf839 849c1c18 -- campus_frontend` | — | 见 A–⑦/审查重点 10：**1 项表外（阻断）**，详见清单 |

### 变异负控记录（全部仅在隔离副本内，做完还原，不留在任何分支）

| # | 对象 | 变异内容 | 结果 |
| --- | --- | --- | --- |
| M1 | 订单测试 | `B5_MUTATE_CHECKOUT_KEY=1`：构建期把 `<OrderCheckout key={identityVersion:productId} />` 替换为 `<OrderCheckout />`（移除关键 key，制造「B 未决时沿用旧 A」路径；变异目标先经 L50 断言命中） | **翻红**：`AssertionError: B 未决时不得提交旧 A`（`tests/b5-order-checkout.mjs:295`，actual 1 expected 0），rc=1 |
| M2 | 聊天测试·变异A | 副本内 `ChatWindowPage.tsx:133` 移除 `invalidateWrite()` 的 `generationRef.current += 1`（能力世代不递增） | 不假绿但**未获干净断言**：首个翻红断言 L641「旧 H1 已回包但没有恢复可写页面」在 `act()` 内抛出后 React act 队列挂死，进程被 SIGKILL（rc=137，复现 2 次，输出止于第一行成功日志）。判读：行为判别力存在（无世代递增时旧 H1 恢复可写页），但「断言被捕获」以 M3 为准 |
| M3 | 聊天测试·变异B | 副本内 `ChatWindowPage.tsx:338` 将 `if (needReadableHistory) refreshHistory()` 改为 `if (false && …)`（移除 JOIN 9003 的资格清空+世代重拉链，`invalidateWrite` 随之不再被该路径调用） | **翻红**：`AssertionError: 匹配的 JOIN 错误已处理并触发 H2`（`tests/b5-chat-capability.mjs:633`，actual 1 expected 2），rc=1 |
| M4 | 还原闭环 | 每次变异后以备份还原，`diff` 被审工作树同名文件为空；聊天测试还原后复跑 rc=0 且输出与基线逐行一致 | 通过 |

### C · 任务级清单逐条回执（前端节）

| 条目 | 结果 | 定位与核实范围 |
| --- | --- | --- |
| ①类型纪律 | ✅（静态） | 全仓 `any` 仅 1 处注释内说明（`src/api/socket.ts:310`）；pages/components/layouts 零 `fetch(`/`axios` 直调；7 个管理页请求全部出自 `src/api/admin.ts`（grep 命中 7 处 import；Dashboard 仅导航）；生成类型零手改（B-10 零漂移佐证）。未穷举每个字段调用点。 |
| ②权限四态 | ✅（静态）/⚠️（动态） | `/admin` 全部位于 `RequireAdmin` 分支内（`src/router/index.tsx:101-102`）；聊天/订单页入口双层守卫（`ChatWindowPage.tsx:75-83`、`OrderCheckoutPage.tsx:46-54`、`ConversationListPage.tsx:32-40`）；`connectSocket` 入口仅放行 `role==='student' && approved`（`src/api/socket.ts` connectSocket L1-6），管理员任何布局零建连（`AdminLayout.tsx`/`pages/admin/` grep 零连接调用，`useAdminSocketProbe` 已不存在）。双账号浏览器走查仍缺（R5/R6 记账范围外）。 |
| ③错误/加载/空态 | ✅（静态+测试）/⚠️ | `StateView` 统一三态；管理页 alert/重试齐全（`UserManagePage.tsx:50-51`、Table loading L53；七页 grep 命中）；9001/9003/unknown/断连均有可见反馈（见 D 项）；聊天窗口 `role="status"`/`role="alert"`（`ChatWindowPage.tsx:666,670`）。全调用链浏览器实测仍缺。 |
| ④mock 契约同构 | ✅（测试覆盖范围） | `b5-mock-contract.mjs` rc=0；mock 以生成 schema 类型书写（`mock/admin.ts:66` `S['AdminUserItem']` 投影零 email/phone 键，L66-71 实读）；6001 仅文件级、行级走 failures（`mock/admin.ts:464,495-506` + UI 区分 `SchoolManagePage.tsx:79,92-93`）。未逐字段穷举 18 operation 全部组合，由契约测试代理。 |
| ⑤可达性 | ⚠️ | 静态形态齐备：图表容器 `role="img"`+`aria-label`、canvas 外层 `aria-hidden`、数值表 `<caption>`/`th[scope]`（`StatsPage.tsx:37,42-43`）；表格实际滚动元素 effect 注入 `tabIndex=0`+`aria-label`+`role="region"`（`UserManagePage.tsx:25-27`、`ProductDisposePage.tsx:27-29`、`AdminLogPage.tsx:16-18`、`CategoryManagePage.tsx:23-25`）；`aria-current` 由保留的 NavLink 提供；学生证预览 `alt`（`CertificationQueuePage.tsx:44`）。浏览器 320/768/1024、Tab/焦点循环/触控/AA/读屏走查仍缺（用户手工记账仅 R5/R6 范围，见 E）。 |
| ⑥响应式与令牌 | ⚠️ | 新增 CSS 零硬编码色值（六份 css grep 空）；间距/字号走 tokens；320px 起响应式的实机核验仍缺（同 E）。 |
| ⑦性能 | ⚠️ | 路由级 lazy 覆盖新页（`router/lazyPages.ts` + `router/index.tsx`）；图片 `loading="lazy"`+`alt`（订单/聊天/管理页多处实测 grep 命中）；StatsPage chunk 独立构建实测 **1,466,171 bytes / gzip 429.28 kB**，与 R1-R7 记录一致，大包警告保留为性能建议。 |

### 审查重点 10 条回执（任务卡 §审查重点）

| 条目 | 结果 | 定位 |
| --- | --- | --- |
| ①mock 同构 | ✅（测试覆盖范围） | 同任务级④；`SchoolImportResult.failures`/`category_distribution`/分页包装经 b5-mock-contract rc=0。 |
| ②契约硬约束 mock 侧钉死 | ✅ | `AdminUserItem` 投影零 email/phone（`mock/admin.ts:66-71`）；6001 与 9001 UI 文案区分（`SchoolManagePage.tsx:79`「9001：文件超过 2MB 限制」/`:92-93`「6001：…」，常驻限制说明 L110）。 |
| ③敏感词待复核闭环 | ✅（静态+mock 测试） | 待复核 tab（`ProductDisposePage.tsx:57`）→「误报放行」仅 `pending_review` 行（L74，`action:'dismiss'`）；force_off/restore/delete 路径齐全；`handled` 字面与契约枚举一致（b5-mock-contract 覆盖）。 |
| ④危险操作防误触 | ✅（静态） | 撤销认证警示含「其名下在售商品将全部下架」（`UserManagePage.tsx:60`）；封禁/解封、强下架/删除（Modal 必填原因）、误报放行全部 Popconfirm/Modal 二次确认（`CertificationQueuePage.tsx:46,50`、`ProductDisposePage.tsx:74-80`、`UserManagePage.tsx:57`）；提交中 `confirmLoading`/`disabled={busy}` 防重。浏览器焦点还原走查仍缺。 |
| ⑤表单校验同源 | ✅ | `checkSchool` 全部 422 字段校验先于重名 409（`mock/admin.ts:231-253` 校验链、L254 `conflict('学校名称已存在')` 置尾）——R1-6 顺序修复实证；名称 ≤50（L235）、校区名 ≤64（L243）、关多校区必选保留校区且在提交集合内（L251-253）；reason 1–200 与 validator 同源（`utils/validators.ts`，订单/评价/管理复用；b5-text-roundtrip rc=0）。 |
| ⑥导入交互 | ✅（静态+mock 测试） | beforeUpload 2MB 9001 与解析 6001 区分（`SchoolManagePage.tsx:79,92-93`）；模板 CSV/XLSX 双链接；结果面板失败行表格；`b5-mock-contract` 覆盖 1000/1001 行、坏文件、部分成功。 |
| ⑦统计图表形态 | ✅（静态） | 两图容器 `role="img"`+摘要 `aria-label`、绘图层 `aria-hidden`、数值表 `<caption>`+`th[scope="col"/"row"]`+折叠 `<details>`+滚动容器 `tabIndex=0`（`StatsPage.tsx:37,42-43`）；主题色走 `token.colorPrimary`/palette（L37,42）；趋势天数 1–30 校验（L38）。图表实例由声明式组件管理，无手写实例泄漏面；mock 慢响应加载态与空数据态静态齐备（`暂无分类分布数据`），浏览器重渲染泄漏未实测。 |
| ⑧组件卸载卫生/StrictMode | ✅（静态+测试） | 防抖定时器卸载清理（`UserManagePage.tsx:32` `clearTimeout`）；聊天页全部订阅卸载解绑且有测试断言（`b5-chat-capability.mjs:658,796`）；Modal `destroyOnHidden`（`CertificationQueuePage.tsx:50`、`ProductDisposePage.tsx:80`）。StrictMode 双挂载行为无真实浏览器证据（E 项）。 |
| ⑨权限一致性 | ✅ | 七页全在 `RequireAdmin` 内且页内零重复角色判断（grep 空）；C 端页入口守卫为路由外第二层（与「单层守卫」不冲突——管理页未重复判断）。 |
| ⑩范围核验 | ❌（1 项表外） | `git diff --name-only 51abf839 849c1c18 -- campus_frontend` 排除 `src/api/types.ts`（规则 B 零漂移通过）后共 69 项：68 项映射 §2 白名单（`package.json`/`pnpm-lock.yaml`/`schoolImport.worker.ts`/`read-excel-file` 为 R1/R7 已记账用户批准例外）；**`tests/_env.mjs` 不在 §2 白名单 tests 行的六文件枚举内，按规则 A「表外即阻断」计阻断**（见新增问题 1）。未跟踪文件：worktree 无；`docs/review/b5-fe-T1.md` 为主仓报告文件按规则 C 分账。生产产物 `__b5mock` 零命中（两种模式实测）。 |

### D · 前序阻断消除状态复核（当前源码独立重定位，不轻信前轮）

| 前序项 | 状态 | 本轮独立证据 |
| --- | --- | --- |
| R1-1 确认页切商品沿用旧确认对象 | 已消除（源码+行为测试） | 页面级 key `identityVersion:productId`（`OrderCheckoutPage.tsx:57`）+ 表单级 key（L121）+ `result.id !== productId` 守卫（L73）；变异 M1 被行为断言捕获（测试 L295），「A 加载切仍加载 B」交错为真实 React/jsdom 挂载。 |
| R1-2 未读增量被旧全量覆盖 | 已消除 | `addOne`/`clearOne` 递增 `revision`（`chatUnreadStore.ts:65-76`）；`UserLayout.tsx:59-65` 捕获 revision+`applySnapshot` 失败重拉；测试覆盖 addOne/clearOne 两交错（`b5-chat-capability.mjs:125-168`）。 |
| R1-3 管理端普通图片缺 SW 门禁 | 已消除（静态） | `ProductDisposePage.tsx:14,66,69` 以 `usePrivacyReadAllowed` 门禁封面渲染与提示。真实 SW/controller 场景仍属浏览器/int5 门禁。 |
| R1-4 横滚表缺可聚焦具名滚动元素 | 已消除（静态注入）/⚠️（实测缺） | 四张 Ant 表 effect 向实际滚动层注入 `tabIndex=0`+`aria-label`+`role="region"`（定位见⑤/⑩行）；统计表原生 `tabIndex=0`+`aria-label`（`StatsPage.tsx:37,43`）。真实滚动元素键盘焦点浏览器走查仍缺（用户记账范围不覆盖此项）。 |
| R1-5 管理 mock 错误字段/消息 | 已消除（覆盖范围） | mock 全量改用生成 schema 类型与契约字段（`mock/admin.ts` 通篇 `S['…']`）；b5-mock-contract rc=0。未逐字穷举 18 operation 全 envelope。 |
| R1-6 学校 PUT 校验顺序 | 已消除 | 422 校验链先于 409 重名（`mock/admin.ts:231-254`），重名+空集合组合先 422 零写。 |
| R1-7 用户管理缺角色列 | 已消除 | `UserManagePage.tsx:55` 角色列 `ROLE_TEXT`（L10 定义 student/admin）。 |
| R1-8 订单详情重试状态 | 已消除 | `createOrderDetailLoader` 世代/invalidate 测试（`b5-order-checkout.mjs:148-160`：失败可见、成功清错、旧回包/卸载丢弃）。 |
| R1-9 上传 mock 丢 HTTP 状态 | 已消除 | `mock/uploads.ts:45,48,55,92,95,101` 全部携带 404/409/422 status。 |
| R1-10 评价页重试状态 | 已消除 | `reviewLoadReducer` 成功清 error/notFound（`b5-order-checkout.mjs:100-116`）；页面 9001 分支 `OrderReviewPage.tsx:169-182`。 |
| R1-11 支付页缺常驻中性说明 | 已消除 | `OrderPayPage.tsx:30` 常驻渲染于状态分支外；SSR 断言（`b5-order-checkout.mjs:96-99`）。 |
| R2 revision 职责耦合（列表重挂/误失效重查） | 已消除 | 列表 key 只用 `identityVersion-lifecycleEpoch`（`ConversationListPage.tsx:42`），计数变化仅递增 `revision` 不再影响 key；`readableRevision` 独立（`chatUnreadStore.ts:21,41,53`）；A 未知重查不被 B 计数丢弃（测试 L179-196）。 |
| R3 全局列表 key 耦合（B 授权/拒绝重挂整页） | 已消除 | B 的 authorize/deny 只递增 per-conversation epoch 与 `readableRevision`，不触 key（`chatUnreadStore.ts:40-55`）；真实 React key 断言 deny 后不变（`b5-chat-capability.mjs:429-435`）。 |
| R3 封面 loading 混淆 | 已消除 | 列表/详情封面 `status==='loading'` 显示「封面加载中…」（`OrderListPage.tsx:210-211`、`OrderDetailPage.tsx:275-276`），区分加载与缺失。 |
| R4 mock `product_id=0/-1` 提前 422 | 已消除 | `mock/orders.ts:561` 实际 stringify/parse 边界 → L566-568 仅非整数 422 → L569-570 合法整数走资源检查 404/9002，先于字段校验（L597）。 |
| R6-①9001 无可见反馈 | 已消除 | `needsCheckoutValidationNotice`/`needsReviewValidationNotice` 空集/未绑定键/空文案必提示（`OrderCheckoutPage.tsx:25-30,256-260`、`OrderReviewPage.tsx:19,169-173`），`role="alert"`；7 组 fields 组合行为测试（`b5-order-checkout.mjs:348-356,380-392`）。 |
| R6-② mock 评价非对象 TypeError | 已消除 | `validateReviewInput` 对 null/非对象/数组返回 `422/9001 fields.body`（`mock/orders.ts:530-533`）。 |
| R6-③ mock 1001 缺 HTTP 401 | 已消除 | `sessionMissing` 抛 `ApiError(1001,'令牌缺失或无效',null,401)`（`mock/users.ts:96-98`，另 L214 同型）。 |
| R7 三项（同上①②③） | 已消除（确认） | R7 消除结论经本轮源码重定位与六测试/双变异负控复跑后维持；本轮增量未发现新的已证代码行为缺陷。 |

### 新增问题

**阻断**

1. **范围核验：`tests/_env.mjs` 为白名单表外文件。** 现象：`849c1c18` 新增 `campus_frontend/tests/_env.mjs`（2 行），任务卡 §2 白名单 tests 行仅枚举六个 `b5-*.mjs` 文件（`docs/plan/frontend/05-管理界面.md:97`），规则 A 明文「表外即阻断」（`:59`）。依据条目：任务卡规则 A + 审查重点 10。性质区分：文件内容本身无缺陷、其修复动机经本轮实证正当（A 节），这是**范围口径违规而非已证代码行为缺陷**。最小修复方向：由卡片所有者裁定——将 `tests/_env.mjs` 增补进 §2 tests 行（注明用途「测试预置 NODE_ENV」），或将两行内联进聊天测试首部后删除该文件；裁定后按范围规则复审确认即可，无需重跑全量。

**建议**

1. **聊天测试对「不依赖调用方环境」的声称过宽。** `tests/b5-chat-capability.mjs:3` 注释称首个 import「使测试不依赖调用方环境」，但 `??=` 语义（本轮 node -e 实证）不覆盖显式 `NODE_ENV=production`；该场景测试 fail-fast `TypeError: act is not a function`（rc=1，React 19 `act` 仅 dev 构建）。无假绿风险，但注释宜改为「未设置时固定默认值」，或由用户裁定改为无条件赋值以真正环境无关。
2. **`src/utils/errors.ts:37` 的 `console.warn`（订单冲突文案与冻结契约不一致告警）会保留进生产包。** 发布级闸门（规范第 8 步）有 console 遗留检查，届时需裁定保留（契约哨兵）或移除；任务级不阻断。
3. **订单测试与聊天测试对 NODE_ENV 处理不对称。** 订单测试自行 save/restore（`b5-order-checkout.mjs:41,60-61`）且裸环境实测 rc=0，聊天测试走 `_env.mjs` 预置；两者均通过但机制不同，后续维护宜统一口径。
4. **聊天测试 L550 一处真实时间 `setTimeout(350)` 等待 mock socket 错误回调**，高负载环境下有理论超时风险（本轮两次实跑均通过）；可改为与传输交付挂钩的确定性等待。

### E · 证据缺口清单更新（未验证 ≠ 已损坏；判定核心）

任务级验收仍缺的证据（在 R4/R5/R7 记账基础上，本轮独立确认仍未覆盖）：

1. **聊天真实消费者余项**：READ 9003、H2 失败/畸形响应分支、上传中能力撤回（现测试仅覆盖 JOIN/SEND 9003 + 部分断线/切号 + `can_write` true/false）；完整 `ConversationListPage`/`UserLayout` 挂载联动（现测试为 SSR 取元素/key 与 store/协调器交错，不执行页面 effect）；四分支断连造场（`__b5mock` 四分支脚本与断言记录）仍无执行证据。
2. **浏览器验收**：320/768/1024 实机、Tab/焦点循环/横滚（真实滚动元素焦点）、modal 焦点循环（用户走查仅单弹窗局部）、触控 ≥44px、AA 对比、读屏——用户手工记账仅限 R5/R6 已记录范围（用户管理页桌面/320/768/1024 截图 + 强下架弹窗局部焦点），其余页面与条目无记录；StrictMode 双挂载无真实浏览器证据。
3. **订单余项**：实际确认交互在真实浏览器中的表现（现测试为 jsdom+假 Axios 边界）、完整 mock 负例矩阵余项（资源前序组合、全部关联状态零写、交易/评价文字边界浏览器往返）。
4. **int5/真实环境独立门禁**：真实后端/DB/文件锁、raw HTTP 超精度、MySQL Unicode、真实 Socket.IO（双 SID/E1/停服核验）、Cookie/源站/代理 no-store/SW 旧缓存——mock 与 Node 不可替代，全部未开始。
5. **本轮新增缺口处置**：新增问题 1（白名单表外）须卡片所有者裁定后方可闭环；除此之外，本轮六测试/tsc/lint/gen:api/双构建/`__b5mock` 全部独立复跑通过，R1–R7 已证代码阻断经逐条重定位在当前源码范围内消除。

### 最终判定

**T1 未通过。** 措辞分账：**已证代码阻断 0**（R1–R7 全部代码阻断经本轮独立复核在 `849c1c18` 源码与测试覆盖范围内消除；本轮增量测试与修复经负控验证具判别力）；**范围核验阻断 1**（`tests/_env.mjs` 表外，待卡片所有者裁定）；**证据缺口维持**（上节 4 组，未验证不等于已损坏，但不能以局部测试通过推断任务级验收通过）。剩余路径：①卡片所有者裁定 `_env.mjs` 白名单口径；②补齐或显式移交浏览器走查与 int5 门禁计划；③上述完成后再行同源或换审复审确认 T1 通过。

### R8-1 · 聚焦复审（范围裁定落地，同源）

- **复审对象**：`feat/fe/b5-admin-ui` @ `0d61aa34df0e189d400102cfa51c0cc7121a5fc1`（基于 `849c1c18`，R8 审查代理同源续审）。worktree 全程 `git status --porcelain` 为空、HEAD 未动；本轮零改动被审分支文件、零安装。
- **范围裁定落地核验**：主仓 `docs/plan/frontend/05-管理界面.md` §2 tests 行（L97）已增补 `tests/_env.mjs`（注明「R8 范围裁定增补 2026-11-03，用户批准：测试预置 NODE_ENV 的 2 行 preload，须为聊天测试首个 import」），实读确认。重跑范围核验：`git diff --name-only 51abf839 0d61aa34 -- campus_frontend` 共 70 项，精确排除 `src/api/types.ts` 后 69 项——68 项维持 R8 结论（白名单映射及 R1/R7 已记账用户批准例外：`package.json`/`pnpm-lock.yaml`/`schoolImport.worker.ts`/`read-excel-file`），`tests/_env.mjs` 命中修订后白名单。**表外数 0，R8 阻断 1 闭环。**
- **注释措辞修复核验**：`git diff 849c1c18 0d61aa34` 恰 1 文件 1 行（`tests/b5-chat-capability.mjs:3` 注释改为「未设置 NODE_ENV 时固定为 development；显式设置仍被尊重」），与 `_env.mjs` 的 `??=` 实证语义一致，无任何逻辑/断言变化；`849c1c18..0d61aa34` 无其他变化（提交仅此一处，父提交为 `849c1c18`）。**R8 建议 1 关闭。**
- **隔离副本复跑**（`/tmp/b5fe-r81`，`cp -R` 含 node_modules，inode 零共享抽查、1014 符号链接全内链零悬空；全程注入 `HTTP(S)_PROXY`/`ALL_PROXY` 含小写 → `http://127.0.0.1:1`、`NO_PROXY` 清空；结束核对绝对路径删除）：聊天测试裸环境（`env -u NODE_ENV`）rc=0、`NODE_ENV=development` 预设 rc=0，输出逐行一致（diff 为空，3 行成功日志与 R8 基线相同）。
- **遗留维持**：R8 建议 2（`errors.ts:37` console.warn 哨兵，发布级闸门裁定）、建议 3（两测试 NODE_ENV 机制不对称）、建议 4（聊天测试 L350ms 真实时间等待）与 E 节 4 组证据缺口（聊天 READ 9003/H2 失败畸形/上传中撤权/完整列表布局联动/四分支断连、浏览器 320/768/1024/键盘/读屏/AA/触控、订单实际确认交互与完整 mock 负例矩阵余项、int5 真实环境门禁）**全部不变**；R8 其余结论（含全部回执表与前序阻断消除状态）继续有效。
- **R8-1 结论**：范围核验阻断已闭环（表外 0），建议 1 已关闭；`0d61aa34` 未引入新的已证代码阻断；**T1 判定维持「未通过」，唯一剩余原因为此前已记账的证据缺口（未验证 ≠ 已损坏）**，待浏览器走查与 int5 门禁补齐或显式移交后复审确认。

## R8-2 · 增量复审（聊天余项测试扩展，同源）

- **复审对象**：`feat/fe/b5-admin-ui` @ `8170dd89e9515ae7fdd6d388219e7fbade827430`（父 `0d61aa34`，单提交，R8/R8-1 审查代理同源续审）。worktree 全程 status 干净、HEAD 未动；零改动被审分支文件、零安装。
- **①提交范围与白名单**：`git diff --name-status 0d61aa34 8170dd89` 恰 1 文件（`tests/b5-chat-capability.mjs`，+802/-1，824→1625 行），src 零改动、零新增文件——该文件已在 §2 白名单内，**白名单合规**。
- **②逐行审读（新增 ~802 行）**：
  - **断言有效性**：新增断言均为具体可失效断言，无恒真/恒假——计数断言（探测 `__b5ProbeCount===1`、`transports.length`、`convFetches` 次数与页容量 100/20 分布）、文本正负断言（含 L987-989 六个禁用推断词「待核验/封禁/注销/对端/离线/认证」的负断言）、状态断言（send disabled、`.state-view--error` 有无）、`deepEqual` 精确列表（alerts/bridgeAssigns/disconnectReasons）、新 `client_msg_id !== 旧` 断言（L1003）。五组声称与实际断言逐项对应（对账见⑥）。
  - **fake 边界一致性**：`makeSocket` 与既有 transport 同表面（on/off/emit/removeAllListeners/disconnect/deliver）；adapter 与真实 axios 签名一致且部分断言经真实拦截链（`consumed.includes(config)`）；第 4 组用真实 mock 模块构建（`define DEV=true` 仅测试构建），探测计数经 transform 注入 `mockGetMe` 精确签名（`mock/users.ts:204` 签名实存），不触碰 src 本体；引用导出全部实存（`blocklistMockCurrentToken`/`setMockAccountStatus`/`setMockAuthStatus`/`serverDisconnect`/`canRetrySocketIdentity`）。
  - **时序确定性**：新用例以 act+`nextTurn`+`waitForInAct`（act 内 10ms 轮询、上限 300 次、条件即返）构造，非固定延迟；仅第 4 组 `waitFor`（5s 上限轮询）与两处 400ms/一处 50ms 观察窗为有界真实时间——与既有 L550 先例同类，量级放宽且有条件早退，可接受（并入 R8 建议 4 观察项）。
  - **清理完整性**：全部新块 `finally` 嵌套——unmount+监听清空断言（每场景）、`disconnectSocket`、`restoreWindowIO`、`dom.window.close`；第 4 组还原 `window` 描述符；全局 `blockedIO` 深比对（L1610）收口不变；模块隔离设计合理（layout/window 独立产物目录防共享 chunk 单例跨场景存活，L606-607 注释与实现一致）。
- **③变异负控独立抽查（/tmp 副本内，做完还原并与工作树 diff 核零）**：
  - **M1（组 1 路径）**：移除 `ChatWindowPage.tsx:162` reportRead 捕获 9003 时的 `invalidateWrite()` → **翻红** `AssertionError: 拒绝到达即递增能力世代并清写资格`（`tests/b5-chat-capability.mjs:977`），rc=1，断言位于 act 外、干净退出。
  - **M2（组 4 路径）**：移除 `mock/socket.ts` `serverDisconnect` 内 `disconnectListener?.(reason)`（去真实断连分发）→ **翻红** `AssertionError: socket 断连真实分发(非布尔翻转),reason 与真实路径一致`（`tests/b5-chat-capability.mjs:1548`），rc=1。
  - 两变异还原后复跑 rc=0 且输出与基线逐行一致。
- **④独立复跑**：隔离副本 `/tmp/b5fe-r82`（`cp -R` 含 node_modules，inode 零共享抽查、1014 符号链接全内链零悬空；`HTTP(S)_PROXY`/`ALL_PROXY` 含小写 → `http://127.0.0.1:1`、`NO_PROXY` 清空；结束核对绝对路径删除）：六测试全 rc=0；聊天测试裸环境与 `NODE_ENV=development` 双跑输出逐行一致，裸环境第二跑亦逐行一致（稳定性）。
- **⑤开发侧「行为观察」（Skeleton 停留）判定**：非缺陷，fail-closed 语义成立——断连后旧世代历史响应 resolve 被 generation gate 同时拦截状态更新与 `setLoading(false)`（`ChatWindowPage.tsx:196-201`），不展示旧数据、不恢复资格、不假同步；布局层仍有「未读待更新」反馈（`UserLayout.tsx:72,167`）；窗口层断连文案「连接已中断，正在等待恢复」在非 loading 态可见并被 5c 断言（L1434）。**列建议级（R8-2 建议 1）**：断连恰逢请求在途时页面停留 Skeleton 直至新世代落地，期间断连文案不可见（StateView loading 态不含 composer notice）；可考虑在 loading 态透出断连提示或断连时显式结束 loading——不影响正确性，属可见性优化。
- **⑥E 节证据缺口更新（第 1 组，Node 测试口径逐项对账）**：`can_write` true/false（既有 L588-666）✓；READ 9003 交错（组 1：拒绝先到递增世代清资格、旧 H1 整体丢弃、无推断文案、仅新世代权威 true 启用）✓；SEND 9003（既有五场景）✓；H2 失败/畸形（组 2：HTTP 500/网络错/缺 data/缺 can_write/非 boolean 五模式 + 多次拒绝与两在途乱序组合 + io server disconnect 探测 1 次/受控重连一次）✓；上传中能力撤回（组 3：9003/断线/切号，上传完成不自动发送、入口禁用、旧乐观不重发）✓；四分支断连造场（组 4：未登记返回 false 不触发分发、真实分发 reason 一致、①②③探测各 1 次文案逐字对应且保持断开、④仅重连一次且观察窗无重复）✓；完整 ConversationListPage+UserLayout 真实挂载联动（组 5a/5b/5c：断连漏帧丢弃、重连 HTTP 全量补偿、重挂载、visibilitychange、未知会话权威重查、跨会话未读隔离、切号清理与旧世代丢弃）✓。**第 1 组在 Node 测试口径下关闭**（jsdom+假传输/假 adapter 边界，不冒充浏览器）；浏览器走查、订单余项、int5 三组**维持移交不变**。
- **新问题**：阻断 0；建议 1（⑤所述 Skeleton 期间断连文案不可见，最小方向：loading 态透出断连提示或断连时显式结束 loading，`StateView`/`ChatWindowPage.tsx:199-210`）。
- **R8-2 结论**：`8170dd89` 未引入新的已证代码阻断，新增测试具判别力（2/2 独立变异翻红）；E 节第 1 组缺口在 Node 测试口径下关闭；R8/R8-1 其余结论与遗留（建议 2/3/4 及 E 节其余三组缺口）不变；**T1 判定维持「未通过」，剩余原因为浏览器走查、订单余项、int5 三组证据缺口（未验证 ≠ 已损坏）**。

## R8-3 · 增量复审（订单 mock 矩阵 Node 余项，同源）

- **复审对象**：`feat/fe/b5-admin-ui` @ `ba6b8b890765ff72af7f18a429cebf7e59bd395d`（父 `8170dd89`，单提交，R8–R8-2 审查代理同源续审）。worktree 全程 status 干净、HEAD 未动；零改动被审分支文件、零安装。期间一次工具调用中断跨环境重置导致隔离副本被清理，已重建副本完成全部取证；变异仅存在于副本、被审工作树从未触碰。
- **①范围核验**：`git diff --name-status 8170dd89 ba6b8b89` 恰 1 文件（`tests/b5-order-privacy.mjs`，+230/-2，364→594 行），src 零改动、零新增文件——白名单合规，无夹带。
- **②逐行审读（新增 ~230 行）**：
  - **35 条组合期望值对照契约**：7 会话准入（401/1001×2 含合法 body 先于一切、401/1003、管理员 409/9003「管理员无交易能力，不能下单」×2、403/1004、403/2006）+ 24 订单创建（product_id 非整数→422 单键形状、合法整数不存在/deleted/异校→404/9002 且先于缺价/价类型错/变价比对、trading/sold/off_sale 三分支 3001 逐字文案、本人 trading 先于自购、自购 9003 先于字段与变价、Decimal 形态 1.000/1.23e0→变价 9003、NaN→JSON null→expected_price 逐字 422、字符串/false→422、deal_place 51 码点/非字符串与 buyer_remark 201 码点→422 单键形状）+ 4 评价入口（取消/关闭/pending 状态先于字段、卖家视角防探测先于 body）——逐条对照 `mock/orders.ts` 校验链（鉴权→body/product_id 类型→资源→非在售→自购→字段→变价，R8 已核）与冻结契约 0.6.0 文案表一致；契约未逐字冻结的字段文案（product_id/deal_place/buyer_remark）以「9001+单键形状」断言处理并在注释声明（L308-309、L65），expected_price 逐字断言（L356）——分账处理合理。
  - **零写快照 8 采集域**：products/orders/reviews/accounts/sellers/tradingBuyers/favorites/upload fixture（L220-231）。对照 mock 可变状态域逐一核对：trading 买方映射与收藏是商品对象外独立存储已单独投影；订单封面副本映射仅成功路径可达（负例不可达，省略合理）；评价信誉底值（accounts/sellers credit_score）经 accounts/sellers 覆盖。**「全部关联状态」在负例可达路径上无漏采。**
  - **造场结构可靠性**：sessionMatrix 造场全部先于 `before=wideSnapshot()` 快照窗口、finally 无条件恢复基线会话（L267-298）；orderMatrix/reviewMatrix 循环体仅传 body 无造场写；`setTradingBuyer(own.id, null)` 基线重置（L243-244，带健全性断言）修复了测试自身快照基线污染缺口——结构可靠。
- **③变异负控独立抽查**：磁盘副本内将 `validateOrderInput(body)` 前移至 `findProduct` 之前（字段校验前移变异）→ **翻红** `AssertionError: 资源前序组合矩阵 envelope/零写（含会话、评价入口）`（`tests/b5-order-privacy.mjs:381`），rc=1，与开发侧设计断言位置逐字一致；还原后与被审工作树 `diff` 逐字一致、复跑转绿且输出与基线逐行一致。开发侧内建双层结构（构建期探测×2 于 L413-435 + :381 矩阵断言前置不被探测段遮蔽）经实读核可。
- **④独立复跑**：隔离副本 `/tmp/b5fe-r83`（`cp -R` 含 node_modules，inode 零共享、1014 符号链接全内链零悬空；`HTTP(S)_PROXY`/`ALL_PROXY` 含小写 → `http://127.0.0.1:1`、`NO_PROXY` 清空；结束核对绝对路径删除）：六测试全 rc=0，订单测试裸环境 rc=0（新增矩阵与变异论证段输出在位）。
- **⑤开发侧两条边界声明核验**：(a) raw token 不可观测——JS 实证 `1.0000000000000001 === 1`、`0.0100000000000000001 === 0.01`、JSON 往返为 `1`，mock 输入面为 number，字面量解析即舍入、早于 mock 的 stringify/parse 边界——**声明属实**，按实际行为断言变价 9003 并注释标明非整数分拒绝为真实后端 raw HTTP 权威口径移交（L329-334），合理；(b) fresh 归属——R8 报告 E 节第 3 组原文（本文件 L226）措辞为「资源前序组合、全部关联状态零写、交易/评价文字边界浏览器往返」，**无 fresh 要求**；fresh 参数属商品详情域（`GET /products/{id}?fresh=true`），checkout jsdom 测试已断言 fresh 请求（`b5-order-checkout.mjs:284`）——声明与既有记账一致。
- **⑥E 节第 3 组更新**：Node 可补部分关闭——「资源前序组合」35 条 ×「完整 ErrorEnvelope」×「8 域全关联零写深比较」已覆盖（含 R4 记账的合法整数不存在→404/9002 分岔与 resource-before-field 先序）；剩余移交项措辞更新为：**真实浏览器实际确认交互、交易/评价文字边界浏览器往返、raw JSON token 非整数分拒绝的真实后端 raw HTTP 口径**（新增，源自⑤a 声明）。
- **新问题**：阻断 0；建议 0（矩阵未引入新问题；既有 R8 建议 2/3/4 与 R8-2 建议 1 维持）。
- **R8-3 结论与口径判定建议**：`ba6b8b89` 未引入新的已证代码阻断，矩阵具判别力（独立变异 1/1 翻红于设计断言位）；E 节第 3 组 Node 可补部分关闭。**前端任务级验收可按「Node/mock 口径验收闭环 + 移交清单」记待汇合**：当前 SHA 六测试/tsc/lint/gen:api/双构建独立通过、已证代码阻断 0、范围合规、E 节第 1/3 组 Node 部分均已关闭；移交清单（汇合/int5 门禁，不冒充已验证）＝①浏览器走查（320/768/1024、Tab/焦点/横滚、modal 焦点循环、触控、AA、读屏、StrictMode 双挂载）②订单实际确认交互与交易/评价文字边界浏览器往返③raw token 真实后端口径④int5 全门禁（真实后端/DB/文件锁、MySQL Unicode、Socket.IO/E1/多 SID/停服核验、Cookie/SW/代理 no-store）。**T1 判定维持「未通过」（证据缺口性质）**，待移交项完成或用户显式记账后按口径确认。
