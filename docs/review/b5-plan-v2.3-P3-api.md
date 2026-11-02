# b5 计划 v2.3 · API 同源 P3 聚焦复核

- **对象**：`efb097063a0b0fdc2f50a30fa627f5a79e5118c6`；对照 [P2 API](b5-plan-v2.3-P2-api.md) 的对象 `7558c5d9350cbefd4becaea40fe043161b143de0`。本轮由 P1/P2 同一审查者执行，仅为聚焦复核，不冒充独立新审查。
- **范围**：逐项复核 P2 的 B1-续、N1、N2、S1、S2 及本轮修订带来的具体风险；对照[管理契约细则](../plan/05-管理域-管理契约细则.md)、[管理域总纲](../plan/05-管理域.md)、[前端任务卡](../plan/frontend/05-管理界面.md)、[订单设计](../plan/05-订单快照与隐私设计.md)、[需求 v1.4](../需求分析.md)和当前 [OpenAPI 0.5.0](../api/openapi.yaml)。不扩张为所有业务逻辑或实现的全量审查。
- **结论：0 阻断、1 建议。** B1 同根问题按 P1→P2→P3 的第三轮判定：本轮对具体 inline 候选和受影响示例未发现仍违反 OAS 3.0.3 的具体反例，也未发现必须保留的非空 shape 无法按计划复刻；故**原文档阻断在本轮关闭，不触发 H3 停止上报条件**。这不是将其另起编号或重置轮数，也不是宣称实际 OAS validator、生成类型或应用测试已通过。新出现的审查范围内内容未发现具体新阻断。

## P2 逐项回执

| P2 项 | P3 结论与依据 |
|---|---|
| **B1-续：可空引用与示例** | **文本层面已处理；第三轮未延续阻断。** [细则 §0.1](../plan/05-管理域-管理契约细则.md#L17-L112)不再把原 `nullable + allOf` 当作已能表达 null，明确属性本身 `type: object` + `nullable: true`、完整复制内部 `required/properties`，不再与非空 `$ref` 取 allOf 交集；保留父属性 optional/required 差别。具体复核与工具限制见下节。计划也明确 G0 后由 b5api 逐例实际验证；工具证据尚未产生不等于候选文本必然无解。 |
| **N1：前端展示名格式** | **已处理。** [前端实施条](../plan/frontend/05-管理界面.md#L212-L216)与[验收条](../plan/frontend/05-管理界面.md#L269)均改为 `昵称-学校(校区)`，与[需求 FR-USR-10](../需求分析.md#L108-L112)、[细则示例](../plan/05-管理域-管理契约细则.md#L1308-L1322)同一括号格式。approved+NULL 保持 `昵称-学校`、未认证三态仅昵称、banned 独立及原 ID/NULL 不回填仍保留；真实非 NULL 情形以隔离 fixture 验重算，不冒称已有用户选校区 UI/API。 |
| **N2：旧 OpenAPI 展示名说明替换** | **已纳入 b5api 清单，实际契约尚未更改。** [总纲](../plan/05-管理域.md#L418)明列 `UserSummary.display_name`、`UserProfile.campus`、`UserProfile.display_name` 及所有复用位置，覆盖 v1.4 历史 approved+NULL、新认证必选、未认证与封禁态；[细则](../plan/05-管理域-管理契约细则.md#L108-L110)进一步点名 `UserPublicProfile.display_name`、CHANGELOG 和生成类型。0.5.0 仍保留旧句是既有基线，不应误称已冻结 0.6.0。 |
| **S1：细则需求版本状态** | **已处理。** [细则](../plan/05-管理域-管理契约细则.md#L7)说明需求已按用户授权升至 v1.4，同时说明 G0、契约冻结、实施验证仍待完成。 |
| **S2：新建分类 1/1 示例** | **已处理。** [新建分类成功例](../plan/05-管理域-管理契约细则.md#L831-L845)改为 `product_count:0`、`on_sale_count:0`，不再需要假设创建响应前恰有并发商品写入。 |

## B1 第三轮的具体核查

1. **直接候选与递归层级。** [细则](../plan/05-管理域-管理契约细则.md#L21-L76)给 `UserSummary.avatar`、`ImageRef`、`SchoolRef`、`CampusRef` 的完整 inline 结构；每个可空 object 自身设置 `type: object`、`nullable: true`，非 null 对象的必需属性和类型/format 与旧组件对照。父级 optional 与 required+nullable 明确分开。`CertificationAdminItem.reviewer` 的[完整候选](../plan/05-管理域-管理契约细则.md#L76-L106)同样是自身可空 object，非空时保留 `UserSummary` 五个 required；其 optional `avatar` 再使用直接可空 ImageRef shape，而不是引用旧的 allOf 包装。`auth_status` 与 `role` 非空枚举仍指向原组件；`credit_score` 为本层 `type:number, nullable:true`。
2. **示例和 shape 的有限检查。** 使用现成 Ruby 标准库 Psych 解析细则的 **5 个 YAML 候选块**与现有 OpenAPI YAML；对照 `ImageRef`、`SchoolRef`、`CampusRef` 的 required、属性名与选定 type/format，以及 reviewer 的 `UserSummary` required、属性名、基本 type/format/nullable/ref，检查结果一致；审核了 reviewer 的嵌套 avatar 为 nullable inline 且无 allOf。另以 Python 标准库解析细则 **52 个 JSON 块**，全部为合法 JSON；从 18 个 operation 各取 HTTP 200 示例，对其中出现的 6 个 `UserSummary`、6 个 `SchoolRef`、4 个 `CampusRef`、4 个 `ImageRef` 做选定 required 键浅层检查，未见缺键。这些检查**不是** OAS 递归实例校验，也不证明每个业务分支或格式已验证。
3. **旧 nullable 组合全清单。** 对旧 OpenAPI `components.schemas` 作 Ruby YAML 树遍历，共找到 **16 处**带 `nullable:true` 的 `allOf/$ref/oneOf/anyOf` 组合：`UserSummary.avatar`；`ProductSummary.cover/category/campus`；`UserProfile.avatar/school/campus`；`AuthApplication.campus`；`OrderSummary.product`；`OrderDetail.payment/review`；`UserPublicProfile.avatar`；`OrderStatusLogItem.from_status`；`ChatMessagePreview.image`；`ConversationSummary.last_message`；`ChatMessage.image`。对照[细则全量审计条](../plan/05-管理域-管理契约细则.md#L108-L112)均被点名或按被替换的新订单形态处理；其中 `ProductSummary.seller` 的 allOf 本身没有 nullable，文中也明确不得擅自加 null。该条还要求扫描最终文件，区分沿用、整体改型替换和修复，不把本次列表假称最终穷尽。
4. **可空枚举。** [细则](../plan/05-管理域-管理契约细则.md#L110)对若仍保留的 `OrderStatusLogItem.from_status` 给同层 `type:string`、`nullable:true` 和包含 JSON null 的 enum 候选。Ruby 标准库解析后对照 [0.5.0 OrderStatus](../api/openapi.yaml#L5167-L5169)，候选五个非 null 字面量与原枚举一致，且确有 null；文中还要求审计所有 nullable enum 和组合子项，不只套 object 模板。
5. **范围与待验证项。** 上述候选从静态结构上解决 P2 具体 allOf/null 交集反例；尚未对最终新契约执行 OAS 3.0.3 schema validator 或类型生成。细则要求未来逐成功/错误 example 实际递归验证、正反例、兼容及工具版本/命令留证，工具不可用则停止并请用户批准安装（[细则](../plan/05-管理域-管理契约细则.md#L110-L112)）。本轮不存在最终 b5api 契约，不能把缺少未来执行证据当作候选本身无法表达，也不能据本报告预先打勾。

## 本轮新增变更核对

- **停服核验与恢复**：用户已选离线维护窗口，不将其误当未裁定。 [总纲](../plan/05-管理域.md#L59-L61)、[总纲 SID 恢复](../plan/05-管理域.md#L368-L370)和[订单设计](../plan/05-订单快照与隐私设计.md#L189-L193)明确停旧进程、排空旧 SID、维护脚本取得同一 inode 锁、核验/审计、释放后新进程新 SID 恢复及历史补偿，不声称旧 SID 跨停服存活，也不要求 IPC。进程内 lock lease 和 E1/真实并发测试仍是候选及待执行凭据；本次未发现仅因用户选择停服而引入的 API 契约阻断。
- **计数与契约边界**：标准库提取细则 **18 个 operation、16 个不同 path、18 个管理 schema 标题**；[总纲](../plan/05-管理域.md#L389)的订单封面另 1/1、订单及主页新增四 schema、历史消息 `can_write` inline 改型分账不变。若保持原组件数、保留旧 `ReviewItem`、无其他增删/重名及显式 HEAD，则 62/53/74 仍仅为条件估算；若另选新增 nullable component 或其他增删，按最终文件实数重算。自动 HEAD 不另算 OpenAPI operation。本文未实际生成新契约或全局重新验证其数量。
- **门禁与用户授权**：G0 的计划审查/用户批准与后续 b5api 契约审查、用户确认和单 SHA 冻结仍为不同步骤（[总纲](../plan/05-管理域.md#L7-L15)）；本报告只对本轮聚焦范围作判断，不能替代其他端报告、用户 G0 确认或 E1/真实联调。已批准的停服方案不因本次复核重新变成待用户选方案。

## 建议

**S1 · 复制 reviewer 的信誉分说明时保留完整业务语义。** [细则 reviewer 候选](../plan/05-管理域-管理契约细则.md#L97-L101)的 `credit_score` description 简写为“信誉分；无评价为 null”；原 [UserSummary.credit_score](../api/openapi.yaml#L4282-L4288)还说明来自收到评价评分的算术平均、两位小数。两者 type/nullable 未冲突，[细则](../plan/05-管理域-管理契约细则.md#L38-L39)也要求按实际语义保留/更新 description，故不判字段无法复刻；建议实施时将两项说明一并保留，避免复制模板时丢失语义。

## 执行与未执行说明

只读执行 Git 基线/状态、Python 标准库 JSON 和选定键检查、Ruby 标准库 YAML 语法及选定 shape/枚举比对、旧 nullable 组合树遍历。一次尝试用环境已有 PyYAML 读取旧契约时因其依赖不兼容 Python 3.12 的 `collections.Hashable` 报错；未改环境或安装包，随后使用现有 Ruby 标准库完成上述 YAML 语法/结构读取。另一次 Ruby 命令因当前 Ruby 不支持 `filter_map` 失败，改用 `map`/`compact` 后完成选定字段比较。

**未运行 OAS 3.0.3 递归 validator、类型生成、业务测试、构建、MySQL/Redis、浏览器/SW、文件系统并发、WS 或 E1 实验。** 环境中 `openapi_spec_validator` 和 `openapi_schema_validator` 模块未发现；未安装任何工具，不以 YAML/JSON 检查宣称 OAS 验证成功。未修改计划、契约、代码、既有报告，未启停服务、派代理、合并或提交；仅新建本报告。
