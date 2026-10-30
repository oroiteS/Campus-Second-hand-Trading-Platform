# b5 计划审查 R8 · 前端与统计导入（计划文档复审）

_2026-10-29 · 审查对象：plan5 四件套 v1.9（未提交工作区版本）+ 需求 v1.3 + 规范 v0.7.1 · 审查 agent：独立实例（只读）· 方式：静态审查 + 源码事实核对_

> 核对口径：本报告的"契约事实"以工作区实际 `docs/api/openapi.yaml` 0.5.0 为准（实测 36 paths / 52 schemas，**无任何 `/admin/*` 路径**，version 见 `openapi.yaml:15`）。0.6.0 尚不存在，因此凡涉及新增 schema 的条目只能对 v1.9 的**规格文本**（`05-管理域.md §3/§4`）作一致性判定，不能对生成物作逐字段验证。

## 阻断

1. **mock 造不出「服务端主动断开」，R6 四分支断连验收不可执行**：计划要求 `io server disconnect` 后暂停聊天 → `GET /users/me` → 四分支（401/1003、403/2006、200 未认证、200 正常受控重连一次）（`frontend/05-管理界面.md:15-16`、`05-管理域.md:26`），并验收"mock 主动断连和真实路径共用逻辑"（`frontend/05-管理界面.md:93`）→ 源码事实：`src/api/socket.ts:154-162` 只监听 `connect_error`，全仓无 `socket.on('disconnect')`；mock 对端的 S→C 事件表固定 5 个（`src/api/socket.ts:95-101`），无断连通道，连接态只是进程内布尔（`src/api/mock/socket.ts:108`）；mock 建连要求当前用户为 `approved` 学生（`src/api/mock/socket.ts:130-133`），**管理员根本不会建立 socket**；`initSocketLifecycle()` 只在 `UserLayout` 挂载（`src/layouts/UserLayout.tsx:36`，`src/layouts/AdminLayout.tsx:10-50` 无调用）→ 判定依据：单浏览器内"管理员在 `/admin` 封禁/撤证 → 该学生的连接被服务端断开"在结构上无法被观察到（要看学生连接就必须以学生身份登录，此时没有管理员可操作），该验收项无造场手段，属**无法验收**。→ 最小修复：`socket.ts` 增加 `disconnect` 监听（`reason === 'io server disconnect'`）与 `onSocketDisconnect()`；mock 侧新增同名通道 + `simulateServerDisconnect(userId)`，由 mock 的 ban/revoke 调用；并在任务卡里钉死一个**可复现触发入口**（mock 专用开关/开发态控件/显式控制台函数），否则只能靠切号重登，观察不到断连。

2. **跨模块 mock 状态共享未定义，且相关文件不在任何白名单，联动验收不可达**：计划要求 mock 共享学校、分类、认证与用户状态（`frontend/05-管理界面.md:45`），并验收"学生提交 → 驳回 → 重提 → 通过"闭环（:95）、关多校区后"校区 Tags 与绑定用户归属 mock 态联动更新"（:91）、处置后"mock 状态自洽"（:88）→ 源码事实：mock 是分模块常量且为 C 端唯一数据源——`src/api/mock/schools.ts:10-28` 只有 2 所学校，类型 `SchoolWithCampuses`（`openapi.yaml:4572-4583`）**无 `status` 字段**；`src/api/mock/categories.ts:12-19` 是 6 个 `CategoryRef`（仅 id/name，无 `sort_order/status/product_count`）；API 客户端在 `USE_MOCK` 时**直连 mock 函数**（`src/api/certification.ts:24-26`）→ 判定依据：管理端 CRUD 若不改这四个文件，C 端读不到变更（联动项无法通过）；要改则必须落入白名单，而 R6 扩编只点名 `mock/auth.ts`、`users.ts`、聊天/订单 mock 与"mock socket 实际实现文件"（`frontend/05-管理界面.md:18`），**`mock/schools.ts`、`mock/categories.ts`、`mock/certification.ts`、`mock/products.ts` 全部缺席**；同时 :38"mock 两件"与 :18"实际文件"两种表述并存，没有确定清单。→ 最小修复：交付物清单逐个点名四个共享 mock，并明确"学校/分类种子的单一事实源"（谁持有、其余模块只读引用）；`SchoolWithCampuses` 缺 `status` 需在 b5api 侧或前端扩展类型二选一并写死。

3. **白名单缺三项，R1 同类阻断在 v1.9 复现**：`§交付物清单`自称"精确文件"（`frontend/05-管理界面.md:38-68`），但下列**必然被改动**的文件一项未列——(a) `src/types/index.ts`：文件头声明"仅 re-export 契约生成类型，禁止手写契约结构"（`src/types/index.ts:1-2`），每个批次都在此追加段落（`:11-19`、`:28-34`、`:47-58`、`:67-76`），且 **`ModerationStatus` 目前只在 `src/api/types.ts:1805`，未在本文件导出**，而商品处置页的复核态筛选（`frontend/05-管理界面.md:53`）必须用它；(b) `src/utils/statusText.ts`：现有映射仅 6 个枚举（`:1-80`），无 `moderation_status`、无 `UserAccountStatus`、无日志 `target_type`，而验收要求枚举展示不散落硬编码（:96）；(c) `src/assets/`：`find src -type f` 无此目录，而 :54 已指定 `src/assets/school-import-template.csv`（且该静态文件本身也未列入交付物）→ 判定依据：规范任务级审查把"范围核验/白名单一致"列为必查（`00-项目规范.md:611-613`），R1 已因"要求改但不在白名单"判阻断，本轮未收敛。→ 最小修复：白名单补 `src/types/index.ts`、`src/utils/statusText.ts`、`src/assets/school-import-template.csv`（含新建目录与 Vite `?url` 导入方式）。

4. **审核队列的"申请学校"契约给成可空，与既有申请 schema 冲突，页面可能无学校可显示**：前端卡要求审核卡展示"申请人展示名 + 学校/校区"（`frontend/05-管理界面.md:51`），总纲 §4 却把 `CertificationAdminItem.school: SchoolRef|null`、`campus: CampusRef|null`（`05-管理域.md:290-292`）→ 契约事实：既有 `AuthApplication.school` 是 **required**（`openapi.yaml:4539-4545`，申请快照必带学校）；而用户侧 `UserProfile.school` 认证通过前为 `null`（`openapi.yaml:4494-4498`）→ 判定依据：若 b5api 照 §4 落地可空，`pending` 申请人行的 `school` 为 null，页面拿不到"该生申请的是哪所学校"这一审核核心信息；实现者只能回落到用户当前态（必为 null）或自造数据，属**契约不符 + 无法验收**。→ 最小修复：§4 明确 `school/campus` 取自 `auth_applications` 快照并改非空（`approved/rejected` 后同样保留快照），或另立 `applied_school` 字段名；前端卡同步字段名。

5. **"`aria-current` 由 antd Menu 自带"是与事实不符的论断，可达性验收必然失败或回退现状**：计划要求导航改成 `Menu` 并断言"`aria-current` 语义由 Menu 自带"（`frontend/05-管理界面.md:63`），验收又要求"导航当前项 `aria-current` 实际渲染断言"（:94）→ 源码事实：现实现用 `NavLink`（`src/layouts/AdminLayout.tsx:26-29`），react-router 自动输出 `aria-current="page"`；`antd@6.6.6`（`node_modules/antd/package.json` version 6.6.6）的 `es/menu/*` 与 rc-menu 全量检索 `aria-current` **零命中** → 判定依据：换 `Menu` 会丢掉现有基线并让 :94 断言失败；若开发按"自带"跳过补写，则产生可达性回归。→ 最小修复：保留 `NavLink` 结构只补 7 项（最小 diff，`aria-current` 由 react-router 保证）；若确要 `Menu`，须删除"自带"表述并写明显式补 `aria-current` 的落点与实测证据。

6. **图表的 `aria-label` 无可命名载体，可达性验收会"属性通过、读屏不可读"**：计划要求"每图配 `aria-label` 摘要 + 可折叠数值表"（`frontend/05-管理界面.md:56`），验收"图表 `aria-label` 摘要与数值表数据一致"（:90、:94）→ 事实：`@ant-design/charts@2.6.7`（`package.json:13`，`node_modules/@ant-design/charts/package.json` version 2.6.7）基于 G2 渲染 canvas；普通 `<div>` 上的 `aria-label` 无可命名 role，对 AT 无效；规范要求"语义化 HTML + `aria-*` 正确使用"（`00-项目规范.md:87`）→ 判定依据：DOM 断言能过、屏幕阅读器读不到，属可达性伪合规（WCAG 1.1.1 / 4.1.2）。→ 最小修复：验收条目写死形态——canvas 容器 `role="img" aria-label="…"`（或 `<figure>+<figcaption>` + visually-hidden 摘要），canvas 本身 `aria-hidden="true"`，数值表用 `<caption>` + `th[scope]`；补一条"读屏走查记录"证据要求。

## 建议

7. **模板文件的交付内容未钉死（只有文件名，没有列序/编码/第二份格式）**：:54 只写 `src/assets/school-import-template.csv`；决策点 14 要求"示例 csv/xlsx 两份"（`05-管理域.md:430`），后端表头固定 `学校名称,是否多校区,校区名称`（`05-管理域.md:162`、`backend/05-统计与导入.md:90`）→ 建议钉死：CSV 表头字面、UTF-8 BOM、示例行（含多校区分号两种分隔 `；`/`;`）、是否补 xlsx 模板；否则用户下载到与后端解析不一致的模板，导入必然部分失败。

8. **导入区缺"限制条件"常驻提示**：:54 只在 `beforeUpload` 拦 2MB，超 1000 行只能等后端 `6001`（`05-管理域.md:133`）→ 建议上传区常驻说明"≤1000 行 / ≤2MB / 三列表头 / 一行一校（多校区分号分隔）"，减少反复试错；`6001` 与 `9001(fields.file)` 的 UI 分流计划已区分（:54、:107），方向正确。

9. **统计口径与指标标签有误读面**：`trend` 是"创建日归属 + 当前状态快照"，历史日 gmv 会随订单状态回溯变化（`05-管理域.md:276`、`backend/05-统计与导入.md:63`），但统计页（`frontend/05-管理界面.md:56`）无任何口径说明；`pending_review_count` 取自认证申请（`05-管理域.md:270`）却与商品的"待复核"（`moderation_status=pending_review`，同一文件 :205）共用"待审核/待复核"字面 → 建议：趋势图加一句"按创建日归属，金额随订单当前状态统计"；卡片改标签"认证待审核"，避免答辩时被追问两个"待审"不是一回事。

10. **契约有、页面未消费的关键字段**（`05-管理域.md:290-293`、`:298-307`、`:319-328`）：`CertificationAdminItem.reject_reason / reviewer / reviewed_at` —— 审核页只有状态筛选与申请时间（`frontend/05-管理界面.md:51`），`rejected` tab 看不到"谁以什么理由驳回"，管理员无法复核或避免与用户口径打架，建议补列；`AdminUserItem.role` 未展示（:52 列定义无 role），封禁判 404 的语义无法自解释；`AdminProductItem.favorite_count`、`SchoolManageItem.campuses[].status`、`CategoryManageItem.created_at` 均无处消费。另 `AdminLogItem.action` 在 §4 是自由字符串（`05-管理域.md:327`），而日志页要展示"动作"中文（:57）→ 建议 b5api 钉死 action 取值枚举，否则前端映射只能自造、无法与后端对账。

11. **日志页"操作人"筛选没有可用输入源**：:57 列了"操作人"筛选，契约只有 `operator_id`（`05-管理域.md:282`），而 `AdminLogItem.operator`（:327）是 `UserSummary`（`openapi.yaml:4260-4293`，无 `username`、无学校）→ 管理员无法知道某人的 id，只能盲填数字。建议：行内展示 `operator.id` 并支持"按此操作人筛选"（点击行内值回填），或 b5api 增 operator 关键字查询。

12. **撤销认证的警示无法量化，且 `trading` 商品行为未交代**：:52 警示"其名下在售商品将全部下架"，但 `AdminUserItem` 只有 `product_count`（未删除总数，`05-管理域.md:300`），没有在售数 → 不可撤销的破坏性操作前无法预览影响面；同时决策点 9 只写 `on_sale` 批量下架（`05-管理域.md:425`），而 int5 用例含 `trading` 商品（:395）→ 建议：文案明确"在售（含交易中）商品将被下架/冻结"，若要显示数量需 b5api 补 `on_sale_product_count`。

13. **分类停用 Switch 与 PUT 全量语义不匹配**：`CategoryUpsertInput` 的 `name` 必填（`05-管理域.md:318`），`PUT /admin/categories/{id}` 是编辑/排序/停用同一入口（:254）；页面（`frontend/05-管理界面.md:55`）只写"停用 Switch"→ 建议写明 Switch 提交时必须回传 `name/sort_order`（全量覆盖），否则后端 `9001`；同时按 §2 矩阵"停用已停用分类 → 9003"（`05-管理域.md:142`），Switch 置为当前态时不得发请求。

14. **"StrictMode 双挂载不产生重复请求"用既有取数方式无法达成**：审查重点要求该条（`frontend/05-管理界面.md:109`），事实：`main.tsx:11` 启用了 `StrictMode`，`useAsyncData` 的 effect 直接 `fetcher()`（`src/hooks/useAsyncData.ts:29-45`），双挂载必然发两次读请求，仅靠 `cancelled` 丢弃结果 → 建议改写为"不产生重复写与非幂等副作用，读请求最多重复一次且结果不串扰"，或明确引入请求去重（属新增机制，需另评估）。

15. **探测的"由调用方处理身份错误"选项只覆盖 axios，mock 直连路径仍会整页跳转**：:15 要求拦截器提供该选项，但 `USE_MOCK` 时 API 客户端直连 mock（`src/api/certification.ts:24-26`），mock 内部自行调用 `handleTokenInvalid()`（`src/api/mock/users.ts:58-62`，`handleTokenInvalid` 为整页 `window.location.assign('/login')`，`src/api/http.ts:47-52`）→ 建议把"是否由调用方处理身份错误"作为 mock 与真实共用的入参（或统一的 `dispatchAuthFailure(kind, source)`），否则 mock 制下探测仍会整页跳转，"禁止重复跳转"无法走查。

16. **可达性验收仍缺四类可勾选条目**：验收（`frontend/05-管理界面.md:94`）已含语义表头/表单关联/触控/对比度/键盘走查，但缺——(a) Modal 焦点管理（开聚焦、关还原，规范 `00-项目规范.md:90` 强制）在"驳回原因""撤销认证""强下架""删除"四处二次确认中未列为验收项；(b) 加载态 `aria-busy`（规范 :87）未列；(c) 320px 下 7 个 Table 的横向滚动容器需 `tabindex="0"` + 可访问名称才能键盘滚动，计划未提（`src/layouts/AdminLayout.css:96-122` 只处理布局，表格自身未涉及）；(d) 批量/危险操作的确认弹窗若后续加入批量处置，需补焦点陷阱断言（当前计划无批量操作，仅此处留口）。

17. **任务卡内 R7 订单页交付无归属、无验收、无提交步骤，与"不做"自相矛盾**：:7-11 定义了 C 端订单页中性文案、9003 通用提示、mock 双账号验收与 7 个文件的"未来交付白名单"；但 `🎯 目标与范围`写"管理后台 7 页 + Dashboard"且"不做管理员 C 端能力"（:22、:24），实施顺序 9 步（:70-80）无一涉及订单页，验收清单（:82-98）无一条对应 R7 → 要么承诺被忽略（违反 R6/R7 裁定），要么临时插入无验收的改动。建议：把 R7 订单页改动单列一节，写清触发条件（仅在遗留 #1 文案统一命中订单页时）、验收项与提交步骤，或明确"本轮不动订单页，仅登记为白名单"。

18. **图表依赖体积与规范"不引入未使用的大体积依赖"存在张力**：`@ant-design/charts@2.6.7` 依赖 `@ant-design/graphs`（G6）与 `@ant-design/plots`（`package.json:22-26` in `node_modules/@ant-design/charts`）→ 统计页只用到柱/线图，从 `@ant-design/charts` 总入口导入可能把图分析包打进 chunk；规范要求性能基线（`00-项目规范.md:91`）。建议：从 `@ant-design/plots` 具名导入并在验收里给出 StatsPage chunk 体积记录（决策点 16 不改，仅收敛导入面）。

## 未判断

- **0.6.0 不存在**：工作区 `openapi.yaml` 为 0.5.0（:15），36 paths / 52 schemas，无 `/admin/*`，因此"18 operation / 18 schema 与页面逐字段对齐"只能对 v1.9 规格文本判定；`fields` 级错误、`SchoolImportResult.failures`、`CategoryManageItem.on_sale_count` 等最终字段名须待 b5api 冻结后复核（`frontend/05-管理界面.md:32` 称"已冻结"与 :3"仍需审查确认与冻结"表述冲突，本身也待定）。
- 用户对 `@ant-design/charts` 安装（`42df5b5a`，:33）、隐私字段口径（`05-管理域.md:360`）、决策点 11/13/16 的外部批准记录未核实（工作区无该证据）。
- 未运行 `pnpm build`/`oxlint`/浏览器/axe；`:44`"认证申请 4 条（pending/approved/rejected 各态）"的三态四种状态与 int5 造数一致性未核（属 b5be2/int5）。
- 隐私面经静态核对**未发现联系方式泄露路径**：`AdminUserItem` 定义无 `email/phone`（`05-管理域.md:298-303`）、`UserSummary` 本身不含联系方式（`openapi.yaml:4260-4293`）、审核队列申请人用 `UserSummary`、日志操作人用 `UserSummary`、无导出功能、错误回显走统一 `role="alert"` 文案（:88）——该硬约束在计划层面成立（实现期仍需按 :86 的 grep 复核 mock 种子）。

## 总体结论

**建议修订后再审。** v1.9 在业务口径上已明显收敛（导入 `9001/6001` 分流、恢复上架三分支、封禁 `2006`+`token_version`、关多校区三表迁移、隐私列零联系方式均与后端卡一致，可直接沿用），但仍有 6 项阻断：其中 #1/#2 属"mock 架构无法承载验收"（新增的两大 R6/R3 联动验收在现有回环 mock 与单浏览器下单人会话下无造场手段，#2 还牵出 4 个未白名单的共享 mock），#3 是 R1 同型白名单缺项复现（`types/index.ts`、`statusText.ts`、`assets/`），#4 是会在冻结前把审核队列核心字段做成空的契约缺陷，#5/#6 是两处会"通过断言但不达标"的可达性伪合规。这六项都不需要重写架构：补齐 mock 断连通道与共享清单、补白名单、把 `CertificationAdminItem.school` 改快照非空、导航保留 `NavLink`、图表补 `role="img"` 即可，建议按此修一轮（v2.0）后再判冻结。

---

## R9 复审（2026-10-29，同源）

_审查对象：plan5 四件套 v2.0（`08f89b26` + `dd0179e8`，工作区干净）+ 需求 v1.3 + 规范 v0.7.1 · 同一审查 agent（只读）· 方式：静态审查 + 源码/契约事实核对_

> 契约基线不变：`openapi.yaml` 仍为 0.5.0（:15），36 paths / 52 schemas，0.6.0 未生成，因此新增 schema 仍只能对 v2.0 规格文本判定。R9 只做"R8 阻断是否真消除 + 新引入的冲突"，不重挑旧建议。

### 一、R8 六项阻断逐条复核

| R8 编号 | 判定 | 定位 | 说明 |
| --- | --- | --- | --- |
| 1 · mock 造不出服务端主动断开 | **部分消除** | `frontend/05-管理界面.md:9-32`、`:167`；总纲 `:58` | `serverDisconnect(reason)`、`disconnect` 监听、`onSocketDisconnect`、四分支脚本与"探测仅 1 次 / 仅重连一次 / 不重复跳转"断言均已写实（较 R8 明显可执行）。但"由 mock 的 ban/revoke 调用即可复现学生断开"仍建立在错误的连接模型上，且未给出控制台可触达的入口——见新阻断 1、新建议 2。 |
| 2 · 跨模块 mock 共享态缺失 | **消除** | `frontend:46-49`、`:61`、`:115` | 四个共享 mock 逐个进白名单，并新增"只允许单向引用、禁止在 `mock/admin.ts` 另存副本、否则 C 端读不到变更"规则，验收 `:173` 有 grep 校验。与 `mock/schools.ts:10`、`mock/categories.ts:12` 的现有结构冲突另列新建议 8。 |
| 3 · 白名单缺 types/statusText/assets | **部分消除** | `frontend:50-52`、`:116-117` | 三项已补（含"新建 `src/assets/`、`?url` 导入"）。但同一类缺陷在 v2.0 中以新形态复现：`src/api/types.ts` 必被 `gen:api` 改写却不在表内、遗留 #1 的目标文件与 `src/api/orders.ts` 双缺——见新阻断 3。另外导出写法 `export type { ModerationStatus }` 与生成物结构不符（新建议 1）。 |
| 4 · `CertificationAdminItem.school` 可空 | **消除** | 总纲 `:354-364`、`:431` | 已改 `school: SchoolRef` 必填并注明"取自 `auth_applications` 快照、approved/rejected 后保留"。事实核对成立：后端提交强制 `school_id`（`campus_backend/src/services/certification_service.py:57` `required=True`），`AuthApplication.school` 亦为 required（`openapi.yaml:4539-4545`）⇒ `pending` 审核行必有学校，页面可渲染。 |
| 5 · `aria-current` 事实错误 | **消除** | `frontend:136`、`:170` | 删除"Menu 自带"论断，改为"保留既有 `NavLink` 只补 7 项"，`aria-current="page"` 由 react-router 输出；验收保留"实际渲染断言"。与 `src/layouts/AdminLayout.tsx:26-29` 现状一致。 |
| 6 · 图表 `aria-label` 无可命名载体 | **消除** | `frontend:129`、`:164`、`:183` | 形态钉死为"容器 `role="img"` + `aria-label`、canvas `aria-hidden="true"`、数值表 `<caption>` + `th[scope]`"，审查重点同步写死，可直接勾选。 |

**消除 4 / 6（66.7%），部分消除 2 / 6，未消除 0。** 但两项"部分消除"的残留各自演化成了新的阻断（见下）。

### 二、新发现 · 阻断

1. **mock 的连接模型不支持"按用户断开"，`serverDisconnect()` 只能断掉当前登录者，"管理员操作 → 学生连接被断开"仍不可复现**：`frontend/05-管理界面.md:20` 要求"由 mock 的 ban/revoke 动作在成功后调用（`mock/admin.ts` → `serverDisconnect()`），使「管理员操作 → 学生连接被断开」在单浏览器内可复现"，验收 `:167` 亦据此要求"由 `mock/admin.ts` 的 ban/revoke 联动"→ 源码事实：mock 只有**一个全局连接布尔**（`src/api/mock/socket.ts:108` `let connected = false`），`connectMockSocket` 把连接绑到 `requireMockCurrentUser()`（`:123-133`），既无 `user_id → 连接` 的登记表，也无按用户投递/断开的能力；mock 的登录态是模块级单例 `currentUser`（`src/api/mock/users.ts:28`）→ 判定依据：管理员在 `/admin` 执行 ban 时，该 JS 上下文里唯一的连接属于**管理员自己**，`serverDisconnect()` 断的必然是管理员；被处置学生的连接在此上下文中从未存在。四分支脚本的第 ② 支（`GET /users/me` 返回 2006）要求"当前上下文身份是被封禁的学生"，与"管理员在 `/admin` 触发"互斥，脚本无法在同一时刻成立。→ 最小修复：把口径改成可执行的因果——**以学生身份登录 → 造场桥把该学生置为被 ban / 令牌拉黑 → `serverDisconnect('io server disconnect')` → 观察探测分支**（管理员操作与断连解耦，管理员页只做"写入状态"）；若坚持"管理员操作即断连"，则 mock 必须引入"按 `user_id` 登记的连接集合 + 目标用户连接枚举"，并说明单上下文下如何存在第二个用户连接（当前架构下不存在，需先改架构）。

2. **AdminLayout 挂"管理员探测器"与总纲 §3.9-5 的 WS 握手链冲突：真实后端对管理员一律 `9003` 拒绝，会退化为持续重连风暴，且 mock 为管理员开探测分支即与真实语义分叉**：`frontend:21` 要求"在 `layouts/AdminLayout.tsx` 挂载探测器——优先复用前台 hook（`initSocketLifecycle()` + `onSocketDisconnect`），并为管理员身份提供 `connectMockSocket` 的 admin 分支（mock 侧允许 `role=admin` 建立「仅探测用」连接）"→ 契约/源码事实：总纲 `§3.9-5` 握手五步第 ④ 步明确"`role=student`，管理员 → `9003`"（`05-管理域.md:334`），即**真实后端不会为管理员建立连接**；`src/api/socket.ts:140-162` 在 `reconnection: true`（:144）下只处理 `1001/1002/1003`，对 `9003` 不 disconnect、不停止重连（注释 `:161` 明写"其余拒连码（2006 / 9003 管理员 / 1004）由页面守卫负责"），socket.io 会按 1–10s 无限重试 → 判定依据：管理员停在任何 `/admin` 页面都会持续产生被拒握手；而 mock 一旦放行 admin 建连，mock 与真实在"管理员能否建连"上直接相反，违反 DoD"mock 与真实同构"（`00-项目规范.md:546`）。计划也未写"管理员只探测不订阅 / 真实模式下管理员不建连 / 收到 9003 终止重连"中任何一条。→ 最小修复：**默认管理员不建立 WS 连接**（保持现状 `src/layouts/AdminLayout.tsx:10-50` 无 socket），断连造场改用阻断 1 的"学生身份 + 造场桥"；若必须保留探测器，则须同时满足三条并写入验收：①仅在 `VITE_USE_MOCK` 下建连（真实模式 `if (USE_MOCK)` 直接跳过，写明理由=§3.9-5）；②mock 的"admin 探测分支"需在卡里声明为**与真实不同构的测试专供**并给出不可进入真实构建的证据；③`connect_error` 收到 `9003` 时 `disconnectSocket()` 并禁用重连。**最省事的做法仍是①+删除探测挂载**。

3. **"唯一口径"白名单与计划自身要求互斥，且遗留 #1 缺"仅管理员身份"作用域，会覆盖 §3.9-3 的逐字文案**：验收 `frontend:173` 规定"`git diff --name-only` 与「§2 可改文件白名单（唯一口径）」逐文件一致（多一个或少一个均阻断）"，但该表（`:38-59`）漏了三类**必然出现在 diff 里**的文件——(a) `src/api/types.ts`：`:112` 明写"`pnpm gen:api` 重生成 `types.ts`（0.6.0）"，0.6.0 新增 18 schema 后该文件必然改写，却不在表内；(b) 遗留 #1（`:141`）要求"新增/收敛 `components/` 或 `utils/errors.ts`"并"替换 b2/b3 存量散落处"，而 `src/utils/` 下无 `errors.ts`（现仅 `apiError.ts/format.ts/statusText.ts/delay.ts/routeState.ts/validators.ts`），表内也没有 `src/utils/errors.ts`、`src/utils/apiError.ts` 及实际消费点 `src/pages/product/ProductDetailPage.tsx:129`、`src/hooks/usePayPolling.ts:28`、`src/pages/account/CertificationPage.tsx:343`；(c) 自身 R7 节 `:81` 列入的 `src/api/orders.ts` 与 `order.css` 未进"唯一口径"表（表内只有 `src/pages/order/*` 与 `mock/orders.ts`）→ 判定依据：按字面执行，遗留 #1 与 `gen:api` 都会触发"多一个即阻断"，任务不可交付；R1 已因同类问题判阻断，v2.0 换了个位置复现。附带语义风险：`:141` 要求把 9003 统一映射为「管理员账号无该操作权限」但**未限定"当前用户为 admin"**，而 9003 同时是商品锁定/订单状态冲突/自家商品/收藏重复的业务码，且 §3.9-3 已把订单五入口的 9003 文案**逐字钉死**为「订单当前不可操作，请稍后刷新重试」（`05-管理域.md:332`）——无条件映射会让学生的状态冲突提示变成"管理员无权限"，与契约冲突。→ 最小修复：白名单补 `src/api/types.ts`（注明"仅 `gen:api` 生成，禁止手改"）、`src/utils/errors.ts`、被替换的消费点文件（逐一点名）、`src/api/orders.ts`、`src/pages/order/order.css`；验收把"逐文件一致"改写为"新增/改动文件 ⊆ 白名单，且 `types.ts` 仅允许生成器改写"；遗留 #1 明确"映射仅在 `role===admin` 时生效，非管理员一律透传后端 message"。

> **为何 R8 未发现**：阻断 1/2 源于 R8 自己提出的修复方向（"在 AdminLayout 挂探测器 + mock 用 ban/revoke 触发断连"）——R8 只核到"管理员不建 socket + 无断连通道"为止，没有反向核对**修复方案**是否与 §3.9-5 的握手拒绝语义、以及 mock 单连接模型相容（R8 当时该节尚未定稿为五步链，`role=student→9003` 是 v2.0 新增的钉死项）。阻断 3 属 R8 阻断 3 同型缺陷的新落点：R8 只把"页面需要的新文件"与清单做了差集，没有把"计划自己要求改动的既有文件（`gen:api` 产物、遗留 #1 替换面、R7 引用清单）"与"唯一口径"做交集核验。

### 三、新发现 · 建议

1. **导出写法照抄会编译失败**：`frontend:50`、`:116` 写 `export type { ModerationStatus }`，但 `src/api/types.ts` 无顶层导出——`ModerationStatus` 位于 `components.schemas` 命名空间（`src/api/types.ts:1805`），按现有约定应写 `export type ModerationStatus = components['schemas']['ModerationStatus']`（对照 `src/types/index.ts:31`、`:99-101`）。照抄 `export type { … }` 会 `Cannot find name`，虽被 tsc 兜住，但会浪费一轮修复。
2. **四分支"造场步骤"仍缺可执行入口，分支 ① 无状态载体**：`:23` 只写"（控制台或开发态控件）"，但前端无任何 `window`/`globalThis` 暴露（`src` 全量无 `window.__`/`globalThis.` 绑定），ESM 导出无法从 DevTools 直接访问，脚本 ①②③ 的"让 `GET /users/me` 此刻返回 1003 / 2006 / 未认证"没有可操作的开关；且 mock 令牌是静态字符串 `mock-token-${id}`（`src/api/mock/auth.ts:190`），**没有 jti/黑名单概念**，分支 ① 的"模拟黑名单命中"无载体。建议在卡里钉死一个开发态桥（如 `window.__b5mock = { ban(userId), unban, setAuthStatus, blocklistCurrentToken, serverDisconnect }`，`import.meta.env.DEV` 门控），并在白名单点名其宿主文件；否则"逐条可复现"仍停留在文字上。
3. **`active_order_count` 的 mock 来源未要求派生**：`:114` 只要求"含该字段且 >0 种子 ≥1"，而该字段语义是"该商品 `pending_payment/paid` 订单数"（总纲 `:376-377`）。若种子写字面量，演示"取消订单后该商品可删"时列表计数不会变，与后端口径脱节。建议明确"由 `mock/orders.ts` 状态实时计算，禁止硬编码"（与 `:61` 共享源规则同源）。
4. **撤销认证仍不可量化、警示文案未更新**：`frontend:125` 的警示"其名下在售商品将全部下架"未随 R8 建议 12 修订，`AdminUserItem` 仍只有 `product_count`（总纲 `:371`），破坏性操作前无法预览影响面。可维持"不新增字段"，但应把文案改为可自洽的表述（如"其名下所有在售商品将下架，且需重新认证后才能再次上架"）。
5. **`suspended`（撤销期暂停）在 b5fe 无任何验收项，且现有 404 页文案会把"可恢复暂停"呈现为"不存在"**：总纲 `:22-23` 新增第三态与四态派生顺序，但 `frontend:169` 只验 `pending` 与 `invalidated`，白名单表 `:58` 对 `mock/conversations.ts` 的用途也只写"pending 只读、墓碑、跨校写"。源码事实：会话详情 404 的文案是硬编码「会话不存在或无权访问」（`src/pages/chat/ChatWindowPage.tsx:83`、`:463`），suspended 会话在窗口打开态被暂停时用户会看到"会话不存在"，而实际是重新认证可恢复——与需求 v1.3"暂停"语义不符（虽防探测要求不能说明原因）。建议：`mock/conversations.ts` 用途补 `suspended` 造场、`:169` 增一条断言（暂停期列表不出现 + 窗口内 WS 拒绝为 `9002`）；若允许改文案，加一句中性引导（如"若近期认证状态有变更，请先完成校园认证后重试"）并把该页纳入白名单；不允许改则至少在建卡时明确"沿用 b4 文案，不承诺解释原因"。
6. **可达性仍有两条原则未落成勾选项**（R8 建议 16 的 a/b 未采纳）：`frontend:184` 审查重点仍保留"Modal 焦点管理（开聚焦/关还原）"，但验收 `:162-170` 没有对应条目；规范 `00-项目规范.md:87` 强制的加载态 `aria-busy` 亦未进验收。另决策点 16（`:521`）称"图表仍须文本替代与**数值标注**"，v2.0 只钉了文本替代/数值表形态，未说明"数值标注"是否等同数值表，也未要求图上 `label`——建议在 `:164` 明确一句，避免审查时口径争执。
7. **`3002` 在管理端属误引用**：`frontend:126` 写"`9003/3002` 语义就地提示"，但管理端恢复/删除的拒绝码是 `409/9003`（总纲 `:249-251`、`:265`），`3002` 是 C 端"仅管理员可恢复"的买家侧码，管理员页面不会收到——建议改为 `9003/9002`（404 与状态冲突），避免实现者按错码写分支。
8. **`mock/schools.ts` 加 `status` 与现有类型不兼容，需先定结构**：白名单 `:46` 要求该文件成为"学校/校区 CRUD 态（含 `status` 字段）"，但现状是 `export const MOCK_SCHOOLS: SchoolWithCampuses[]`（`src/api/mock/schools.ts:10`），而 `SchoolWithCampuses`（`openapi.yaml:4572-4583`）与 `SchoolRef`（`:4230-4243`）**都没有 `status`**，对象字面量多属性会触发 TS 多余属性检查；同时 C 端 `GET /schools` 只返回启用项（`:31-37`）。建议明确"`schools.ts` 内部持有管理态结构（`SchoolManageItem` 形态）+ 导出 C 端投影 `mockListSchools()` 仅启用"，否则实现时要么改契约类型（不允许）要么临时 `as` 绕过（类型纪律）。

### 四、未判断

- 0.6.0 仍未生成（`openapi.yaml:15` = 0.5.0，36 paths / 52 schemas），`student_card_image`（总纲 `:357`）与既有 `AuthApplication.student_card`（`openapi.yaml:4554`）、`AdminProductItem.cover_image`（`:378`）与 `ProductSummary.cover`（`openapi.yaml:4321`）的**命名分叉**本轮仍未收敛；v2.0 未改，R8 也未提（R8 只做了"页面↔契约"的差集，未做"新 schema ↔ 既有同类 schema"的命名横向比对）——建议 b5api 冻结前二选一（复用 `student_card`/`cover` 或明确新名为刻意区分并写入 CHANGELOG）。
- `suspended` 对 b4 既有聊天代码（`ChatWindowPage` 的 9002 分支、未读 store）的连锁影响未核：这些页面不在 b5fe 白名单内，无法在本卡内闭合。
- 未运行 `pnpm build` / 浏览器 / 四分支造场脚本；`08f89b26` 只改文档，未产生代码事实。

### 五、总体结论

**建议再修订（不建议现在冻结）。** R8 六项中 4 项彻底消除（B2 共享态、B4 `school` 必填、B5 `aria-current`、B6 图表可达性形态，均可直接勾选验收），2 项部分消除但**各自以更具体的形式残留**，且新增 3 项阻断：#1 mock 只有单连接、`serverDisconnect` 断不到"目标学生"，`:20`/`:167` 的因果链在现有架构下不成立；#2 管理员探测连接与 §3.9-5"管理员 → 9003"直接冲突，真实后端会无限重连、mock 放行则与真实不同构；#3 "唯一口径"白名单与 `gen:api` 产物、遗留 #1 替换面、R7 自身清单互斥，且遗留 #1 无条件映射会覆盖 §3.9-3 逐字文案。三项都不需要改架构之外的返工：#1 改为"学生身份 + 开发态造场桥"（并删掉"管理员操作即断连"的因果）、#2 默认管理员不建 WS（探测器仅在 `USE_MOCK` 下存在或直接删）、#3 补 4 个文件与一条作用域条件，即可进入冻结评审。整体判断：v2.0 的方向是对的（契约条目、裁决落地、白名单趋于收敛），但"造场可执行性"与"白名单自洽"这两类 R1 起就反复出现的问题仍未闭环，建议 v2.1 小修一轮后**再判冻结**。

---

## R10 复审（2026-10-29，同源·聚焦）

_审查对象：plan5 四件套 v2.1（`d6564b34`，工作区干净）+ 需求 v1.3 + 规范 v0.7.2 · 同一审查 agent（只读）· 方式：静态审查 + 源码/契约事实核对（只核 R9 三项 + 文案表 + 新口径 + 回归）_

> v2.1 已把"文案唯一来源"落到 `05-管理域.md:339`（1003 = `ErrorCode.TOKEN_REVOKED`「登录已注销，请重新登录」、9002 会话类 = `conversation_not_found()`「会话不存在」），并与后端现值逐一核对无误：`campus_backend/src/common/errors.py:17/18/37`、`src/services/conversation_service.py:115-117`。以下判定均以该节为准。

### 一、R9 三项逐条复核

| R9 编号 | 判定 | 定位 | 说明 |
| --- | --- | --- | --- |
| fe-1 · mock 连接模型 | **消除** | `frontend/05-管理界面.md:20-24`、`:33-40`、`:65-66`、`:201` | 改为 `Map<number, MockConnection>` + `serverDisconnect(userId, reason): boolean`，并把造场因果从"管理员操作即断连"改为"学生身份 + DEV 桥"，与 `src/api/mock/users.ts:28`（模块级 `currentUser` 单例）、`src/api/mock/socket.ts:123-133`（建连时 `requireMockCurrentUser()` 已给出 `me.id`）事实上相容：`userId` 只能从当前会话取，而四个分支全部用 `me.id`，自洽。四分支断言已具体到"仅 1 次探测 / 仅重连一次 / 未登记返回 false / `disconnect` 回调被触发"，可执行。残留三处实现前提见建议 1–3。 |
| fe-2 · 管理员不建 WS | **消除** | `frontend:15`、`:19`、`:78`、`:220` | `AdminLayout` 探测器、`useAdminSocketProbe.ts`、mock admin 探测分支三处全部删除并同步白名单；`src/router/index.tsx:93-102` 证实 `/admin` 是**独立顶层路由**，不复用 `UserLayout`，故"管理员路由不会因布局复用建连"成立；管理员 9003 走 HTTP 分支的口径写在 `:19`（"只读 HTTP" + §4 文案）。C 端页面的反向残留见建议 4。 |
| fe-3 · 白名单互斥 | **消除** | `frontend:56-60`、`:62-84`、`:207`、`:220` | 规则 A/B/C 分账：A = diff ⊆ 表（允许少于表），B = `src/api/types.ts` 为生成物单列并"只允许生成器改写 + 零漂移"，C = 资源按行核。`utils/errors.ts`（新）、`api/orders.ts`、`pages/order/order.css`、三个遗留 #1 消费点、`mock/devBridge.ts` 均已入表；遗留 #1 限定 `role===admin` 且码 ∈ {1005,9003}，并写明"冲突以 §3.9-3 为准"。逐文件复查未再发现"要改不在表"。 |

**结论：3 / 3 消除。**

### 二、新发现 · 阻断

1. **被撤销方的 `1004` 落在"永远刷新不了认证态"的页面上——「撤销 → 引导认证 → 同校重认证 → 会话恢复」端到端走不通**：`frontend:48` 把 `403/1004` 定为"认证引导分支 → 更新 store（有完整 profile 时）→ 引导认证"，验收 `:203` 进一步断言"学生被撤销认证后其会话端点 `1004` → 前端走「引导认证」…同校重认证后会话重新出现在列表"→ 源码事实：① `403/1004` 的响应体不含 profile（`ErrorCode.CAMPUS_VERIFICATION_REQUIRED` 只有 (码,HTTP,文案) 三元组，`campus_backend/src/common/errors.py:18`），"有完整 profile 时"这一前提在该分支永不成立；② `handleCertificationRequired()` 只做 `window.location.assign('/certification?from=…')`，**不清态不取数**（`src/api/http.ts:64-73`）；③ 全仓 `setUser` 仅一处调用（`src/pages/account/CertificationPage.tsx:148`，提交成功后置 `pending`），`getMe()` 只被个人中心页用于本页渲染（`src/pages/account/ProfilePage.tsx:60`），**没有任何引导路径会在 1004 后刷新 store**；④ `CertificationPage` 直接以 `useAuthStore` 的 `user.auth_status` 渲染（`:45`、`:66`），`RequireVerified` 也只看 store（`src/router/guards.tsx:42-52`）→ 判定：被撤销的学生被送回 `/certification` 时 store 仍是 `approved`，页面按"已认证"渲染、看不到重提表单；用户回到 C 端又会再次 1004 被弹回，形成**可用性死循环**，AC-20 的"同校重新认证后恢复"在 mock 与真实两条链都完不成。唯一能自愈的是 R6 的 WS 探测（`setUser`），但它要求先有断连事件，而 `:203` 的 suspended 造场步骤没有 `serverDisconnect`，v2.1 又明确"管理端 ban/revoke 只写状态、不直接断连"（`frontend:115`）→ 按 203 字面走必死在认证页。→ 最小修复（推荐 a）：(a) 在 `src/api/http.ts` 的 1004 分支做一次性权威探测——`getMe()` → `setUser(profile)` → 再 `handleCertificationRequired()`，探测失败才直接引导（`getMe` 已存在，`http.ts` 已在白名单，零新增文件）；并在 `:203` 补断言"被撤销方进认证页能看到重提表单（`auth_status=unverified`）"；(b) 或退一步，在 `:203` 写明 suspended 造场必须先 `serverDisconnect(me.id)` 触发探测刷新，且注明"WS 未连接时该路径不可用"。

> **为何 R9 未发现**：v2.0 的 suspended 是"双方一律 `404/9002`"（R9 复审时读到的是该版本），被撤销方根本不会收到 `1004`；"被撤销方按自身准入线得 `403/1004`"是 v2.1（R9/be-2 按角色分码）**才产生**的前端分支，R9 没有任何 1004 落地路径可查。此外 R9 只核了"文档可执行性"，未做"前端落点页是否具备刷新能力"的代码核验。

### 三、新发现 · 建议

1. **DEV 桥没有安装点，"生产零引用"与静态 import 字面冲突**：`:25-29` 只描述 `devBridge.ts` 自身与 `import.meta.env.DEV` 守卫，全文未写**由哪个模块 import 并调用**；而 `:66` 又要求"生产零引用"（验收 `:207⑦` 要求产物 grep `__b5mock` 零命中）。静态 `import './devBridge'` 本身就是一次引用，且 mock 模块在 `USE_MOCK=false` 时仍被打包（`src/api/socket.ts:6-11` 为静态 import）。建议钉死为"在 `connectMockSocket()` 内 `if (import.meta.env.DEV) void import('./devBridge').then(m => m.install())`"（动态 import + 静态 `DEV` 常量，构建期整段不可达），并把"零引用"改为"DEV 分支不可达且产物零命中"，否则开发者按字面实现即自造一条必然失败的验收。
2. **`ban/unban/setAuthStatus` 必须让 mock 的 `GET /users/me` 读账号注册表，而不是会话拷贝**：`:38-39` 的 ②③ 分支依赖"改完状态后 me 返回 2006 / 200+unverified"，但 mock 的会话是内存克隆——`getMockCurrentUser()` 优先返回 `currentUser`，且刷新后由 `authStore` 的持久化用户惰性恢复（`src/api/mock/users.ts:28`、`:48-50`），`cloneProfile` 只是深拷贝（`:58-64`）。若 me 走会话拷贝，`ban(me.id)` 后 me 仍返回 `status=active` → ②③ 静默退化为 200（分支④），三个分支断言全部失真。建议在卡里写明"`mockGetMe` 以 `MOCK_ACCOUNTS`/用户注册表中的权威记录为准，`currentUser` 仅作会话凭据"，并把它列入 `:70` 该行的用途说明。
3. **`Map<userId, connection>` 的注销语义要写死，否则断言 ②的 `false` 分支测不到**：现有 `connectMockSocket` 是"已连接先 `disconnectMockSocket()` 再建"（`src/api/mock/socket.ts:123-133`），若注销按当时的 `currentUser` 取 key，切换账号（`src/api/socket.ts:249-257` token 变化即重连）时会删错条目、留下死连接；之后 `serverDisconnect(旧 id)` 返回 `true`，使"未登记返回 false"的断言失去意义。建议明确"`disconnectMockSocket()` 注销**本上下文登记的全部条目**（单上下文至多一条）"，并在 `:201` 增一条断言"切换账号后 `serverDisconnect(旧 id)` 返回 `false`"。
4. **管理员访问 C 端页面仍会建连（`/admin` 之外的反向残留）**：`:19` 把"管理员不建立 WebSocket"写成"钉死、无例外"，但 `src/layouts/UserLayout.tsx:36` 对所有身份调用 `initSocketLifecycle()`，`src/api/socket.ts:240-259` 无角色判断，而管理员可正常访问 `/`、`/products`、`/products/:id`、`/users/:id`、`/profile`（`src/router/guards.tsx:42-52` 仅拦 guest/unverified）→ 每次进入都按握手第④步被 `9003` 拒，`:144` 的 `reconnection: true` 与 `:154-162`（不处理 9003）使其**无限重试**；验收 `:220` 只 grep `AdminLayout`/`pages/admin`，看不到这条路径。建议在 `initSocketLifecycle()` 首行 `if (useAuthStore.getState().user?.role === 'admin') return`（`socket.ts` 已在白名单，2 行），并把验收改为"任何布局对管理员零建连"；若判定属 b4 遗留不修，则把 `:19` 的"无例外"降为"管理后台页面不建连"并登记遗留。
5. **`1003` 的文案在 UI 层没有载体，验收口径需改**：`handleTokenInvalid()` 清态后直接 `window.location.assign('/login')`（`src/api/http.ts:47-52`），无 toast、无 reason 参数，登录页（`src/pages/auth/LoginPage.tsx`）不在白名单 → `:46` 文案表里的「登录已注销，请重新登录」只能从响应 `message` 核对。建议给该列加注"契约/响应层文案（网络面板断言），UI 不承诺展示"，避免审查按 UI 逐字比对时误判为未实现。
6. **会话 `9002` 的 UI 措辞与"文案唯一来源"必然并存**：契约侧已收窄为「会话不存在」（`05-管理域.md:339`、`:350`），而聊天详情页硬编码「会话不存在或无权访问」（`src/pages/chat/ChatWindowPage.tsx:83`、`:463`），且该页不在白名单 → 两条措辞会同时出现。建议明确"文案唯一来源只约束接口与契约 example，UI 可自定措辞"，或把 `ChatWindowPage.tsx` 纳入白名单统一；否则下一轮接缝审查会把它记成"文案漂移"。
7. **对端"会话凭空消失"缺少明确定性的处理**：`:203` 只写"对端会话从列表消失、详情 `9002`、不得据 404 推断原因"，未定义列表页收到 9002 后就地移除条目、也未说明"撤证无推送、列表需手动刷新才消失"。建议二选一并写入审查口径：接受"静默消失、不加解释"（写明这是防探测的有意设计），或补一条"列表项点入 404 → 移除该项并留在列表页"的前端行为，避免后续被判为体验缺陷而反复。

### 四、回归扫描（+78/−44）

- **可达性验收条目未受影响**：`frontend:204` 与 v2.0 逐字一致（`aria-current` 实际断言、数值表折叠键盘可达、图表 `role="img"`/canvas `aria-hidden`、320px 表格 `tabindex="0"` 全在）；审查重点 `:217` 的图表形态仍以 R8/fe-6 为准。
- **统计口径未变**：`frontend:198` 仍要求"按创建日归属，金额随订单当前状态统计"常驻 + 金额两位小数；与 `05-管理域.md:314` 的快照口径一致。
- **导入模板钉死项未变**：`frontend:89-100`（表头逐字/列序/UTF-8 BOM/两种分号/两份模板/`?url`）未被本轮改动触碰，验收 `:197` 与 `:207⑥` 仍与之对应。
- **白名单规则自洽**：`types.ts` 走规则 B 后，"多一个即阻断"与 `gen:api` 不再互斥；`src/assets/` 归规则 C；`pnpm-lock/package.json` 无新增依赖（`package.json:13` 已含 `@ant-design/charts`），不会产生表外 diff。

### 五、总体结论

**建议再修订（1 项阻断，小修一轮即可冻结）。** R9 的三项阻断全部消除（3/3），且消除得干净：mock 连接模型改按用户登记并把造场因果解耦、管理员侧彻底不建连并同步删了三处白名单、白名单改为 diff ⊆ 表 + 生成物单列——这三处都是"结构上修好"，不是打补丁；文案表也与 `ErrorCode` 现值逐字对齐（`登录已注销` / `账号已被封禁` / `请先完成校园认证`），未再出现旧措辞「登录状态已失效」。

唯一阻断是新口径带出来的：suspended 按角色分码后，被撤销方第一次有了 `1004` 前端路径，而这条路落在一个**读不到服务端认证态**的页面上（`setUser` 全仓仅一处、`getMe` 仅个人中心用、`http.ts` 1004 分支不取数），使 AC-20 的"重新认证恢复"端到端不可完成——验收 `:203` 的文字却可以通过。修复面很小（`http.ts` 一个分支 + 一条断言），改造后即可判冻结；另有 7 条建议中，第 1/2 条决定"四分支是否真能跑通"，第 4 条决定"管理员不建 WS"这条不变量是否成立，建议一并收进 v2.2。

---

## R11 点核（同源）

_审查对象：`docs/plan/frontend/05-管理界面.md` v2.2（`f41a0e9f`，工作区干净）· 只核 R10 三项阻断/建议的落地 · 只读_

### 1. 「1004 必须刷新 store」条 —— **通过**

定位：`frontend/05-管理界面.md:115`（R6 节新增条目，标注「R10/fe-N1，阻断级」）。

- 要求完整：`src/api/http.ts` 的 1004 分支「**不得只跳转**」→ 必须调用 `GET /users/me`（复用 `src/api/users.ts:21` 的 `getMe`）→ `setUser()` 写持久态 → 使认证页按真实 `auth_status`（`unverified`/`rejected`）渲染并显示重提表单；取数失败才退回「清会话 + 跳登录」。
- 正/反向断言齐备：「进入认证页可见**提交材料表单**（非「已认证」）、提交后可再次进入待审核」+「反向断言 store **不得停留在 `approved`**」，两条都可勾选，不再依赖"有完整 profile 时"这类模糊条件。
- 可行性核对：`getMe` 走 `login_required`（无 `verified_required`），不会二次触发 1004，无递归风险；`src/api/http.ts`、`src/api/users.ts` 均已在 §2 白名单（后者只复用不需改），零新增文件。
- 附注（不影响判定）：文案表 `:48` 的动作列仍写「更新 store（**有完整 profile 时**）→ 引导认证」，与 `:115` 的"必须 getMe"存在措辞张力，建议落地时顺手改为「getMe 后 setUser → 引导认证」。

### 2. 「连接 hook 内先判 `role === 'admin'` 直接 return」—— **通过**

定位：`frontend:19`（§1 钉死第 1 条，已补入并注明依据「R10/fe-建议4：C 端页面由管理员访问时仍经 `UserLayout` 挂载」）。

- 补的正是缺口：`src/layouts/UserLayout.tsx:36` 对所有身份调用 `initSocketLifecycle()`，`src/api/socket.ts:240-259` 原先无角色判断，管理员访问 `/`、`/products`、`/users/:id`、`/profile`（`src/router/guards.tsx:42-52` 放行 admin）会持续 9003 拒连 + 无限重试；该条现在把判断放到"连接 hook 内"，覆盖 `AdminLayout` 之外的全部入口，不变量「管理员不建立 WS（无例外）」由此可成立。
- 实现提示（非缺陷）：判断应落在 `connectSocket()` 入口，而非仅 `initSocketLifecycle()` 首屏分支——`src/api/socket.ts:249-257` 的 `authStore.subscribe` 在 token 变化时也会走 `connectSocket`，两处共用同一入口才能保证「无例外」。

### 3. 文案表与新口径一致 + suspended 页面行为 —— **通过（附注 2 处）**

定位：`frontend:44-49`（四分支文案表）、`:204`（会话三态 + 第四态验收）、`:114`（R6 探测分支）。

- 文案逐字与后端现值一致，无旧措辞残留：`401/1003` =「登录已注销，请重新登录」（对应 `campus_backend/src/common/errors.py:17` `TOKEN_REVOKED`）；`403/2006` =「账号已被封禁」（`errors.py:37` `ACCOUNT_BANNED`）；`403/1004` =「请先完成校园认证」（`errors.py:18`）。全卡检索无「登录状态已失效」字样。
- 顺序口径自洽：文案表 1003 行写「`status=active` 但 tv 落后」、2006 行写「后端在判 tv 之前先判 status」，与总纲 §3.9-4/§3.9-5（`05-管理域.md:346`、`:347`）的 status 先于 tv 一致，未出现两端不同码的表述。
- suspended 的页面行为已写：`:204` 明确「学生被撤销认证后其会话端点 `1004` → 前端走「引导认证」而非「会话不存在」文案；对端会话从列表消失、详情 `9002`（**不得据 404 推断原因**）；同校重认证后会话重新出现在列表」，`:116` 同步「被撤销方 `1004` / 对端 `9002` 且列表消失」。
- 附注 ①（沿用 R10 建议 7，未采纳）：`:204` 只定义了"消失 + 不得推断原因"，仍未就"对端是否给中性提示、列表项在收到 9002 时是否就地移除"定性——不影响功能与契约，但实现期与后续接缝审查容易各按各的理解办，建议在交付说明里一句"静默消失系防探测的有意设计"留痕即可。
- 附注 ②（沿用 R10 建议 5，未采纳）：`:46` 的 1003 文案在 UI 层仍无载体（`handleTokenInvalid()` 清态后整页 `assign('/login')`，`src/api/http.ts:47-52`），验收时应按"响应 `message` / 网络面板"核对，不按 UI 逐字比对。

### 结论

三项点核：**通过 / 通过 / 通过**（两处附注为措辞与留痕建议，不构成阻断）。

**判定：可冻结。**

---

## R12 终核（同源·冻结前）

_审查对象：plan5 v2.2 收口提交 `afd47dcb` + `929fc758`（工作区干净）· 只核 R11 之后两处改动 + 版本/白名单 · 只读_

### 1. 文案表 `403/1004` 行与 R10/fe-N1 口径一致 —— **通过**

定位：`frontend/05-管理界面.md:48` ↔ `:115`。

- `:48` 现为「**必须** `getMe` → `setUser` 写持久态（R10/fe-N1），使认证页按真实 `auth_status` 渲染并显示重提表单；**取数失败才**清会话跳登录；保持断开」——与 `:115` 的"不得只跳转 / 取数失败才退回清会话跳登录"逐步对应，动作、失败兜底、断言指向同一处，无二义。
- 全卡检索「有完整 profile」**零命中**（旧的条件式措辞已清除），"一处必须、一处有时"的未闭环形态不存在。

### 2. 订单写四结果的 9003 统一文案 —— **通过**

定位：总纲 `05-管理域.md` §3.9-3 触发③（本轮新增）+ `frontend:107-109`。

- 总纲 §3.9-3 已把订单写入口钉成四结果：①本人未认证 `403/1004`（`@verified_required` 先于业务校验，`routes/orders.py:65/73/85/93/101`）；②对端未认证/异校 `409/9003`；③**本人已 approved 但已迁校 → `409/9003`，"本人视角不与对端区分，文案同上，不泄露'你已迁校'"**；④状态冲突 `409/9003`——9003 场景逐字同一句「订单当前不可操作，请稍后刷新重试」。
- 前端视角核对：`frontend:107` 把该文案以"逐字，已定稿于总纲 §3.9-3"绑定进本卡（含"不得借 9003 区分其隐私"）；`:108` 规定"写操作遇**任何**通用 9003 → 停止支付轮询，显示**通用状态冲突及刷新动作**"（不是终态文案）；`:109` 验收明列"**各种原因 9003 通用提示不误归因**"且 mock 覆盖"异校/回校"场景。三条合起来恰好压住既有代码的风险点——`OrderPayPage.tsx:79-111` 现按本地状态把 9003 渲染成"已取消/已关闭"终态提示，本人迁校的 9003 若落入该分支即成虚假陈述；计划以"任何 9003 → 通用冲突 + 刷新"覆盖之，且"你已迁校"类提示的禁止写在总纲 §3.9-3 ③并由 `:107` 逐字引用收敛。未写清的情形不成立，不判阻断。
- 本人未认证分支与 `:48`/`:115` 的 1004 引导链路衔接（订单页 1004 → getMe+setUser → 认证页），四结果在前端均有落点。

### 3. 版本头与白名单 —— **通过**

- 版本头：`frontend:3` 为 **v2.2**；总纲「任务计划索引」四卡版本引用已统一 v2.2（`05-管理域.md` 末节）。
- 白名单：`afd47dcb` 对本卡仅改 `:48` 一行，未引入新文件需求——订单四结果涉及的面（`src/api/orders.ts`、`src/pages/order/*`、`order.css`、`src/utils/errors.ts`）均已在 §2 表内；"git diff ⊆ 表 + `types.ts` 生成物单列（规则 B）"的核验口径不受影响，无新增遗漏。

### 结论

三项点核：**通过 / 通过 / 通过**。

**判定：可冻结。**
