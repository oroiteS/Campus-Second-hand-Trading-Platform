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
