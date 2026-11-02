# b5 计划 v2.3 · API 同源 P2 只读复核

- 对象：`7558c5d9350cbefd4becaea40fe043161b143de0`；P1 对象为 `aa2cb4b04a45cd881868ea637152260d1725e4a4`，原报告 [P1 API](b5-plan-v2.3-P1-api.md)。本轮与 P1 为**同一审查者的同源复核**，不冒充独立第二审查。
- 对照：[总纲](../plan/05-管理域.md)、[管理契约细则](../plan/05-管理域-管理契约细则.md)、[后端核心卡](../plan/backend/05-管理模块.md)、[前端卡](../plan/frontend/05-管理界面.md)、[统计卡](../plan/backend/05-统计与导入.md)、[订单设计](../plan/05-订单快照与隐私设计.md)、[需求 v1.4](../需求分析.md)、[规范 v0.7.3](../plan/00-项目规范.md)、[OpenAPI 0.5.0](../api/openapi.yaml)和 [WS 0.2.0](../api/websocket-事件.md)。
- 结论：**3 阻断、2 建议**。P1 的 B1 为部分未关闭，处于同一问题**第二轮**，未达到 H3 连续三轮；B2–B7 文本层面的原具体缺口已处理，执行/冻结证据依然待后续阶段产生。新发现 N1、N2 为本轮新阻断。未因用户尚未选择的生产强化而增加阻断。
- 判定边界：计划及契约**尚未实现、尚未冻结**；下述问题是静态审查中的规格、示例和验收矛盾，不宣称系统已发生运行时故障。

## P1 各项回执

| P1 项 | P2 回执及依据 |
|---|---|
| **B1 管理契约字段与逐路径示例** | **部分处理，未关闭，第二轮。** 新[细则 §3](../plan/05-管理域-管理契约细则.md#L116-L124)列出 18 operation 的输入、状态、响应和独立完整成功示例，[§4](../plan/05-管理域-管理契约细则.md#L1227-L1432)列出 18 schema 字段类型、required/nullable、枚举和约束，并区分待 G0 的候选。手工/标准库浅层核对见下表；但其中复用的 nullable 引用无法按现有 OAS 3.0.3 约束满足多个成功示例，见 **B1-续**。这不是否认大量字段已补，也不把候选未获 G0 批准本身当阻断。 |
| **B2 创建会话墓碑 404 预言机** | **文本层面已处理，待契约和实现验证。** [总纲](../plan/05-管理域.md#L350-L354)将 `POST /conversations` 对端不存在、不可发起、异校和墓碑统一为完整 `404/9002`、同 message 和 `data:null`；按会话 ID 访问的其他端点保留自己的「会话不存在」。[验收](../plan/05-管理域.md#L413)要求同身份、同前置比较完整体并断言零创建/复用。不据旧 helper 现状声称新行为已实现。 |
| **B3 敏感读取的旧 SW/旧 bundle** | **文本层面已处理，待真实浏览器验证。** [总纲](../plan/05-管理域.md#L413-L415)和[前端卡](../plan/frontend/05-管理界面.md#L141-L145)覆盖订单、主页评价、封面/普通图及页面和 bundle；要求无 controller 或可信相关路径 network-only、关闭旧页重开、切号/撤证/旧响应负例，不能以 unregister 或 no-store 单独充当证明。 |
| **B4 撤证与取消/本人 1004 的联调用例** | **已改写。** [总纲](../plan/05-管理域.md#L562-L564)分撤证先提交后的本人 1004、对端 9003、系统超时，以及取消先提交后的效果保留；[批次验收](../plan/05-管理域.md#L576)按本人认证状态与订单所属学校分码。五入口所有 9003 包含 1213/1205 的新用户裁定见[总纲](../plan/05-管理域.md#L7-L9)、[订单设计](../plan/05-订单快照与隐私设计.md#L38)；创建变价和其他接口锁冲突仍是不同文案。 |
| **B5 G0 计划批准前置** | **流程已明确，凭据尚待未来实际产生。** [总纲](../plan/05-管理域.md#L7-L15)规定整合审查清零→汇报即停→用户批准计划 SHA/范围→派 b5api；契约审查、再次用户确认、三文件同提交和 ff-only 单 SHA 是后续独立门禁。本轮发现阻断，不能把条文存在当作 G0 已通过。 |
| **B6 `openpyxl.functions` 属性** | **已改正文本。** [统计卡](../plan/backend/05-统计与导入.md#L7-L9)、[细则](../plan/05-管理域-管理契约细则.md#L1434-L1438)均指向 `openpyxl.xml.functions.iterparse`；真实 worker 的 defusedxml、LXML/XXE 与 fail-closed 验收仍待执行。 |
| **B7 旧权限/缓存 description 和缺价请求例** | **P1 三处已纳入明确替换清单。** [总纲](../plan/05-管理域.md#L413)点名普通图旧“登录即可读”、主页评价旧 JSON/投影、创建订单请求 `expected_price`、409/422 及全响应示例；0.5.0 未被提前修改。需求 v1.4 新增的展示名旧 description 遗漏是另一具体问题，见 **N2**。 |
| **S1 规范登记与代际** | **原两项已处理。** [后端卡](../plan/backend/05-管理模块.md#L96-L97)已称 available 例外已登记；[总纲头](../plan/05-管理域.md#L3)已区分双端同步与整合审查。新细则自己的需求版本提示过时见 **S1**。 |
| **S2 会话列表 200 与 404** | **已处理。** [总纲 §3.9-8](../plan/05-管理域.md#L361)明确列表 200 过滤、其他相关资源按各自规则 404。 |
| **S3 同步启动任务误称线程** | **关键执行说明已处理。** [总纲](../plan/05-管理域.md#L56-L57)现在核验两个后台 worker 未启动、同步 `run_startup_tasks()` 未调用并排空旧任务/unlink；不等于实测。 |

## 阻断详情

### B1-续 · 成功示例引用的 `UserSummary.avatar:null` 与 OAS 3.0.3 组合约束不相容

**证据与可复现输入。** 细则明确原样复用现有 `UserSummary`，并称 `avatar:null` 为既有允许值（[细则](../plan/05-管理域-管理契约细则.md#L11-L15)）。例如 `GET /admin/certifications` 的 200 示例 `data.items[0].applicant.avatar` 为 JSON `null`（[细则](../plan/05-管理域-管理契约细则.md#L126-L165)）。但 [OpenAPI 0.5.0](../api/openapi.yaml#L10) 为 OAS **3.0.3**；`UserSummary.avatar` 是无同层 `type` 的 `allOf: [ImageRef]` 加 `nullable:true`（[现行契约](../api/openapi.yaml#L4260-L4284)），而 [`ImageRef`](../api/openapi.yaml#L4202-L4215) 自身要求 `type: object`。OAS 3.0 的 `nullable` 不会在没有同一 schema 对象中显式 `type` 时赋予 null 类型，且 `allOf` 每个子项均须满足；仅在外层加 `type: object` 和 `nullable:true`，也不会使子项 `ImageRef` 接受 null。故按规范作静态推演，`null` 不能满足该引用；`credit_score:null` 是同层 `type:number, nullable:true`，不能混同。

**可复核影响范围。** 成功示例中 `UserSummary` 的 `applicant`、审核 `reviewer`、商品 `seller` 和日志 `operator` 等均出现 `avatar:null`，如[细则](../plan/05-管理域-管理契约细则.md#L190-L235)、[细则](../plan/05-管理域-管理契约细则.md#L402-L439)、[细则](../plan/05-管理域-管理契约细则.md#L921-L946)。同类既有包装还存在于 `UserProfile.avatar/school/campus`（[契约](../api/openapi.yaml#L4490-L4503)）、`AuthApplication.campus`（[契约](../api/openapi.yaml#L4544-L4551)）；`SchoolRef`/`CampusRef` 自身是非空 object（[契约](../api/openapi.yaml#L4230-L4258)）。新细则中的 `CertificationAdminItem.campus/reviewer`、`AdminUserItem.school/campus`、`AdminProductItem.cover_image` 明确为 required+null（[细则](../plan/05-管理域-管理契约细则.md#L1238-L1253)、[细则](../plan/05-管理域-管理契约细则.md#L1263-L1299)）：它们尚未写成 OAS，**若**照旧 allOf 包装则有同一问题，不应误称这些新 schema 已存在于 0.5。静态扫描还定位 `ProductSummary.cover/category/seller/campus`、`OrderSummary.product`、`UserPublicProfile.avatar`、`OrderStatusLogItem.from_status`、`ChatMessagePreview.image`、`ConversationSummary.last_message`、`ChatMessage.image` 的同型包装；最终 b5api 应核对哪些沿用、改型或须修复，而非机械删除原组件。

**影响。** 对同一个计划输入，实际返回 `avatar:null` 是细则允许的常见情况，但严格示例递归校验和生成类型可能与之不一致；不能同时保证“原组件不改”和“所有示例递归有效”。这延续 P1 B1 对类型、nullable 与合法例子闭合的同一阻断，是第二轮。

**最小修复方向。** 在 b5api 清单中列出受影响组件与新字段，确认应保留 null 的用户体验；可审查的**不新增 component** 候选是在可空属性处直接内联 `type: object`、`nullable: true`、与 `ImageRef` 等完全一致的 `required/properties`，不再对非空对象 `$ref` 使用 allOf 交集。其他可空引用亦需按各自 shape 处理，枚举需检查 nullable 与 enum 的交集；避免仅补外层 type。若选新增可空组件或其他编码，重新实算 components；任何公共组件修改须评估所有既有引用、生成类型、响应兼容及 CHANGELOG。G0 后由 b5api 用实际 OAS 3.0.3 工具逐例递归验证并审查类型差异。本轮没有运行 OpenAPI validator；此结论是规范与文件结构的静态推演，非工具验证结果。

### N1 · 前端多校区展示名与需求/后端真实格式不一致

**证据与可复现例。** [需求 FR-USR-10](../需求分析.md#L108-L112)和 [AC-04](../需求分析.md#L1128)明确已认证、本人有有效校区时 `昵称-学校(校区)`；[总纲](../plan/05-管理域.md#L301-L305)及[细则示例](../plan/05-管理域-管理契约细则.md#L1211-L1223)一致。但[前端卡实施条](../plan/frontend/05-管理界面.md#L210-L212)及[验收](../plan/frontend/05-管理界面.md#L265-L266)两处写 `昵称-学校-校区`。例如昵称“小林”、学校“示例大学”、校区“东校区”，后端应提供 `小林-示例大学(东校区)`，前端验收却期待 `小林-示例大学-东校区`。

**影响。** 对同一个已批准成功态，mock/UI 验收与真实 API 字符串不能同时满足，可能诱导修改现有展示名语义或错误判失败；与是否存在历史 NULL 例外无关。

**最小修复方向。** 前端卡两处改为 `昵称-学校(校区)` 并按服务端返回值断言；保留 approved+NULL 的 `昵称-学校`、未认证三态仅昵称、banned 与认证态独立、原 campus ID/NULL 不回填的已授权规则。

### N2 · 需求 v1.4 的历史 NULL 例外未纳入旧 OpenAPI 展示名描述替换清单

**证据。** 用户已授权的[需求 v1.4](../需求分析.md#L1-L5)及 [FR-USR-10](../需求分析.md#L108-L112)明确重开多校区后 approved、原 campus=NULL 保持认证和 NULL，展示 `昵称-学校`；新认证仍选真实校区。但现行 [UserSummary.display_name](../api/openapi.yaml#L4270-L4275) 写“多校区学校为昵称-学校(校区)”而无该例外，[UserProfile.campus](../api/openapi.yaml#L4499-L4503)也只举多校区认证展示及未认证/单校区 null。[总纲已点名的替换清单](../plan/05-管理域.md#L413)不含这些位置，细则又要求复用现有组件（[细则](../plan/05-管理域-管理契约细则.md#L13-L15)）。

**影响。** 若 b5api 按已有逐落点清单只替换图、评价和订单描述而原样复用用户组件，则新 0.6.0 契约继续断言多校区认证均有校区后缀，与用户已授权需求及历史 NULL 的成功响应冲突。此处不是说 0.5.0 已经被新需求升级，也不要求新认证放松条件。

**最小修复方向。** b5api 逐位置更新 `UserSummary.display_name`、`UserProfile.campus` 和其他复用该规则的 description/example，明示历史 approved+NULL、新认证必选、未认证三态及 status 独立；核对其余使用共享描述的位置、CHANGELOG 和生成类型。仅说明性改型不必新增 path/operation/component；如与 B1 的 nullable 方案合并实施，以实际最终文件重新统计。

## 建议

1. **S1 · 需求版本状态残留。** [细则](../plan/05-管理域-管理契约细则.md#L7)仍称工作树需求为 v1.3、v1.4 待主代理同步；当前 [需求头](../需求分析.md#L1-L5)已是经授权 v1.4，且[总纲](../plan/05-管理域.md#L3)已引用 v1.4。建议改为“已同步需求，G0/契约/实施验证待完成”，避免重复请求已经给出的授权。其他标注历史 v1.3 的事实留痕不必一律删除。
2. **S2 · 创建分类示例建议展示零计数。** [细则](../plan/05-管理域-管理契约细则.md#L719-L748)中新增分类的成功例 `product_count=1,on_sale_count=1`；同一事务新建的分类在提交前不能已有合法 FK 商品，但若响应序列化前已有并发请求提交新商品，理论上可出现非零。文档未给该并发前提，容易误导读者以为单次新建自然产生商品。建议将普通示例改为 0/0，或明确“提交后并发创建商品并重新聚合”的前提；不把缺少该前提视作证明值绝不可能。

## 管理契约逐项回执与静态检查

审查按各 operation 输入、成功数据、关键错误、认证/分页共约及 §4 schema 对照；没有把“存在 18 条标题”当作递归通过。标准库读取全文后，解析 **52 个 JSON 代码块**均无 JSON 语法错误；逐条取 **18 条 operation 的 HTTP 200 示例**，按人工列出的顶层数据所需键和涉及的 `UserSummary` 必需键做浅层存在性检查，无缺键；提取 **16 个不同 path、18 个 schema 标题**。这不是 OpenAPI/YAML 解析、递归 schema 验证、实际 HTTP 测试，也没有验证条件分支覆盖率。代码块均为独立虚构上下文，不把跨例数据差异自动判错。

| 范围 | 逐项核对及状态 |
|---|---|
| 认证两 operation | [GET certifications 与 POST review](../plan/05-管理域-管理契约细则.md#L120-L252)：分页状态筛选、审核次序、approve/reject 请求及 200、缺原因 422 均列出；`CertificationReviewInput` 的 action/reason、`CertificationAdminItem` 全字段含 school 与可空 campus/reviewer/reason/time 在 [§4.1–4.2](../plan/05-管理域-管理契约细则.md#L1231-L1255)。已复用 `UserSummary.avatar` 的 null 示例受 B1-续影响。 |
| 用户三 operation | [GET users、PATCH status、POST revoke](../plan/05-管理域-管理契约细则.md#L254-L394)：完整成功例、封禁自操作 409 与撤证非 student 包含自己 404 的不同次序；[§4.3–4.4](../plan/05-管理域-管理契约细则.md#L1257-L1281)明确角色、认证/账号状态和 nullable 学校校区。`order_count` 为买/卖并集、所有身份及所有状态按订单去重；keyword 按用户选定字面规则，实际 SQL 与 mock 待测。 |
| 商品三 operation | [GET products、POST takedown、DELETE product](../plan/05-管理域-管理契约细则.md#L396-L548)，包括默认排除 deleted、动作条件、活跃订单删除冲突及成功例；[§4.5–4.7](../plan/05-管理域-管理契约细则.md#L1283-L1312)列原 ProductCondition/ProductStatus/ModerationStatus、强下、活跃数和封面；卖家复用 `UserSummary.avatar` 仍受 B1-续影响。 |
| 学校三 operation | [GET/POST schools、PUT school/id](../plan/05-管理域-管理契约细则.md#L550-L691)以及[转换例](../plan/05-管理域-管理契约细则.md#L1113-L1225)覆盖创建单校区拒非空集合、false→false 保留、false→true 保留原 ID/原 NULL、true→false 保留所选校区及迁移引用；[§4.8–4.10](../plan/05-管理域-管理契约细则.md#L1314-L1345)列学校输入及管理输出的 required/null 和候选 1–64 名称。重算细则与 v1.4 认证态/历史 NULL 基线一致，但前端字面冲突见 N1。真实 FK、旧数据及事务回滚未执行。 |
| 分类三 operation | [GET/POST categories、PUT category/id](../plan/05-管理域-管理契约细则.md#L693-L783)：创建默认、编辑可选项省略保留、停用态改其他字段与无变化重复停用冲突均列；[§4.12–4.13](../plan/05-管理域-管理契约细则.md#L1358-L1376)给字段和枚举。普通创建示例的非零计数叙事见 S2。 |
| 导入一 operation | [POST schools/import](../plan/05-管理域-管理契约细则.md#L785-L833)、[§4.11](../plan/05-管理域-管理契约细则.md#L1347-L1356)和[§5](../plan/05-管理域-管理契约细则.md#L1434-L1438)：请求级 9001、文件级 6001、行级 200 部分成功，1000 数据行不含表头、ZIP/XXE；真实解析和资源限制均未跑。 |
| 统计两 operation | [GET overview/trend](../plan/05-管理域-管理契约细则.md#L835-L912)、[§4.14–4.16](../plan/05-管理域-管理契约细则.md#L1378-L1410)给聚合字段、GMV 当前状态、创建日归属、days 1–30 默认 7 含当日及升序补零。1–30 是用户已选但待 G0/契约审议的计划选择，不冒称需求明文。 |
| 日志一 operation | [GET logs](../plan/05-管理域-管理契约细则.md#L915-L954)与[§4.17](../plan/05-管理域-管理契约细则.md#L1412-L1425)给筛选、完整示例、target/action 值域、目标标签快照及当前 operator 引用；operator 的 null avatar 受 B1-续影响。 |
| 删除结果 schema | [§4.18](../plan/05-管理域-管理契约细则.md#L1427-L1432)为 `id`、`deleted=true`，与删除成功例字段一致。 |
| 通用约束 | [细则 §0](../plan/05-管理域-管理契约细则.md#L9-L15)列 401/403 的 JWT/黑名单→status→tv→admin 顺序、分页、完整 envelope 与错误体；无效 path 不一定经过认证守卫的候选也有明示。未知字段和重复 query 留 G0 确认，不将无害工程候选冒充既有用户裁定。各 200 例的 enum、嵌套结构、可空引用须最终递归验证，B1-续不能由上述浅层检查替代。 |

## 横域、计数与门禁复核

- **契约计数**：[总纲](../plan/05-管理域.md#L380-L384)管理独立 18 operation / 16 path / 18 schema，订单封面另 1/1，订单/主页新增四 schema；历史消息的 [inline `can_write`](../plan/05-管理域.md#L363-L365)为既有 operation 改型，不加 path、operation 或 component。62/53/74 只在基线 43/36/52、保留旧 `ReviewItem`、恰好上述增量、无其他增删及无显式 HEAD 的条件下成立；B1 若选新增可空组件，则全量 schema 条件失效并重算。自动 HEAD 不算新增 OpenAPI operation。
- **用户授权的会话能力**：仅授权参与者的可见历史 200 在分页 `data` 增 required 非 null boolean `can_write`，不返回原因；pending false、可发 verified true，404/403 不附字段；不得作为授权令牌，各次写和 WS 出站仍独立校验。前端按身份/会话/连接代际处理并能重新获取，不能凭任意 9003 认定 pending（[总纲](../plan/05-管理域.md#L363-L365)、[前端卡](../plan/frontend/05-管理界面.md#L116-L122)）。本轮仅审查方案文本，不证明竞态或门控已实现。
- **表数量**：用 Python 标准库 AST 提取 [model.py](../../campus_backend/src/model.py) 中真实类的 `__tablename__` 调用为 15 个（排除 docstring 中的示例），与[总纲](../plan/05-管理域.md#L384)静态基线一致；b5 加两业务表预期 17 业务表，另加 Alembic 版本表共 18。隔离库实际迁移、前缀和 FK 尚未执行。
- **价格、缓存与隐私**：[订单设计](../plan/05-订单快照与隐私设计.md#L30-L54)保留 raw-token/Decimal、锁内比价、fresh 授权优先/权威读/浏览及事件；[总纲](../plan/05-管理域.md#L403-L415)另处理所有五入口 9003 文案、旧 SW 和 0.5 description 替换。用户已选保留自由文字与原封面并提示风险，不以此放松结构化隔离。均是待实际契约与集成验证。
- **流程及规范**：G0 是整合计划的审查清零和用户批准，不等于后续 b5api 的独立用户确认；契约三文件同提交、ff-only、单 SHA 冻结后双端并行，G1 双端清零和用户确认后并入、b5be2 接力，之后 int5、G2、release、G3（[总纲](../plan/05-管理域.md#L7-L15)、[编排](../plan/05-管理域.md#L145-L159)）。E1 原型、生产模块复用及真实并发/接缝证据不得合并（[后端卡](../plan/backend/05-管理模块.md#L29-L41)）。[规范](../plan/00-项目规范.md#L594-L595)已登记墓碑/pending/available 任一存在拒降级及空库三段重放；尚无本轮执行凭据。

## 未执行验证和操作边界

本轮运行只读 Git HEAD/状态、标准库 JSON 语法和人工浅层键检查、AST 静态表声明统计及纯文本定位；**未运行 OpenAPI/YAML 结构或递归校验、代码生成、业务测试、构建、MySQL/Redis、浏览器/SW、文件、XXE、WS 或 E1 实验**。B1-续是 OAS 3.0.3 语义静态推演，不冒充 validator 实测。未安装包、启停容器、修改被审计划/契约/应用或旧报告、派代理、合并或提交；仅新建本报告。
