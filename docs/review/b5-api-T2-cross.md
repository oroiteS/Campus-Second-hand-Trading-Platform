# b5api 跨域 T1 同源聚焦复审

- 审查代理：`285661bf-75f2-4ab6-a6b3-6e1ad2b2a970`；主 agent 根据其完整消息整理归档。
- 复审对象 `3e3ddd9552e062d4729a1f680b3323a09656b672`，对比原审对象 `253d1d612875213a3f19aed49e052de77f9bb304`；两者均以 `34befa3da296e55143e69e24cafd1b39734deb06` 为父，不是父子关系。
- 结论：**原 B1/B2 定点问题已消除，但新增 1 项阻断 B3**；本轮不可冻结或合 main。此为静态契约审查，不声称真实服务泄露或发生故障。

## 原问题复核

1. **原 B1 已消除（静态）**：pay-status OpenAPI 第 3088–3092、3102–3109 行声明成功响应 private,no-store、代理/CDN 旁路及 SW/旧客户端门禁；普通图片第 1055–1057、1067–1074 行声明成功图片 no-store、每次授权后处理 Range/条件请求，206/304 同权或禁用、HEAD 同权和代理/SW 门禁。未将封面专属的所有错误状态 no-store、忽略 Range 或禁 304 扩展到普通图；普通图及支付错误响应不一律 no-store，不作为本轮未消除。
2. **原 B2 已消除（针对禁止敏感顶层字段）**：AdminUserItem 第 6618–6620 行新增 `additionalProperties:false`。原成功例、school/campus null、role=admin、status=banned、模型字段长度边界通过；添加 email、phone、last_approved_school_id、school_history_state 分别被拒。闭合保护解决原机器验证缺口，但产生新阻断。

## 新阻断 B3 · 降级元信息被新增闭合约束拒绝

OpenAPI 总则第 98–102 行及 SuccessEnvelope 第 7205 行附近规定：依赖故障但业务仍可用时，200 的 `data` 可携带 `degraded:true` 与 `degraded_reason:string`。PATCH `/admin/users/{id}/status` 第 4638–4651 行、POST `/admin/users/{id}/certification/revoke` 第 4753–4769 行的成功 `data` 均直接引用 AdminUserItem。

对两接口的完整 200 示例在 `data` 中加 `degraded:true`、`degraded_reason:'Redis 暂不可用'` 后，按实际 operation 响应 schema 使用 OAS nullable 转换后的 Draft4 校验：原候选 `253d1d6` 均接受，修复候选 `3e3ddd9` 均因 `additionalProperties` 拒绝。GET `/admin/users` 列表降级字段位于分页 `data` 容器而非 `items[]`，新旧均通过，不能误称也受影响。

此为确定的静态回归；总则的可选元信息不意味着每次 Redis 故障都必须返回，也不证明管理服务已有实现或运行异常。修复须兼顾敏感字段拒绝和两个直接 `data` 的可选公共元信息，明确列表 item/data 作用域；不能仅在已封闭组件外用 `allOf` 叠字段（交集仍拒绝）。建议补两接口完整 envelope 正控、列表 data 正控、敏感字段与元信息类型负控。

## 保留建议与验证边界

- S1 未处理：订单列表不同订单 ID 的示例仍使用相同 order_no（第 2750、2762 行），非本轮阻断。
- 独立复跑 Redocly 五规则 0 项、非法类型/嵌套缺 role/断引用三项负控命中；递归示例 320 容器+37 schema 共 357、0 错，nullable/enum/快照/价格/条件输入负控通过；生成临时 TypeScript 并通过 tsc。
- 聚焦修复差异，未补完原 T1 未覆盖的管理字段及旧 YAML 全量语义审计。未安装包、修改工作树、启动服务或运行 MySQL、Redis、Socket.IO/E1、浏览器。修复后需同源复审。
