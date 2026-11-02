# b5api 跨域 T1 同源第二次复审

- 审查代理：`285661bf-75f2-4ab6-a6b3-6e1ad2b2a970`；主 agent 根据其完整消息整理归档。
- 对象：`d6f16ea8bab237eb0e276ef0c1de34364a8fda21`，对比 `3e3ddd9552e062d4729a1f680b3323a09656b672`；均以 `34befa3da296e55143e69e24cafd1b39734deb06` 为父。
- 结论：原新阻断 B3 已消除，本轮对该阻断及修复差异 **0 阻断**；不将原 T1 未覆盖的全量清单自动升级为通过。

## B3 逐项核对

- PATCH `/admin/users/{id}/status` 第 4645–4743 行和 POST `/admin/users/{id}/certification/revoke` 第 4854–4952 行的直接 data 为闭合内联业务投影，新增 optional `degraded:boolean`、`degraded_reason:string`，未增命名 schema。
- 独立实际校验两接口完整 200 envelope：原成功例与合法降级值均通过；`degraded='true'`、`degraded_reason=123`、email、phone、school_history_state、last_approved_school_id 均分别拒绝。列表分页 data 降级正例通过；item 内上述四个敏感字段与两个降级字段均被拒。正常不带标志的例子通过，不意味着每次故障必带标志。
- 两处内联对象与 `AdminUserItem` 的业务 properties 原始 YAML 结构（包括 type、format、description、nullable、引用与枚举）及 required 序列逐项相同；两个元字段可选，两个对象均为 `additionalProperties:false`。没有通过外层 allOf 冒充扩展。
- 两候选树间只有 OpenAPI 与 CHANGELOG 改变，WS 未变；把 OpenAPI 的两个操作描述和响应 data 恢复为旧值后其余解析树相等。全量 53 path/62 operation/74 schema，管理 16 path/18 operation，operationId 唯一，三契约仍为相对共同父提交的单一提交。

## 验证与遗留

- 独立 Redocly 结构、引用及三个示例规则 0，三负控命中；递归示例 320 容器+41 schema 共 361、0 错，nullable、required/enum、快照、decimal、条件必填正负控通过。
- openapi-typescript 7.13.0 输出至 `/tmp`，tsc 成功；使用临时生成类型验证两个响应降级正负控。TS 结构类型不替代运行时额外字段校验。
- 原建议 S1 未处理：不同订单示例使用相同 order_no（第 2750、2762 行）。原 T1 未独立穷尽的管理细则、旧 YAML 重序列化语义及真实后端/浏览器/Redis/E1 仍待验；缓存修复仅静态。
- 不安装包、不修改工作树、不启服务。整体放行仍须汇合其他审查并取得用户确认。
