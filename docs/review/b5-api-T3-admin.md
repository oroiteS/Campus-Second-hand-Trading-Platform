# b5api 管理域 T1 同源第二次复审

- 审查代理：`78d9f274-4894-4f4c-9c10-52e793dfb9e0`；主 agent 根据其完整消息整理归档。
- 对象：`d6f16ea8bab237eb0e276ef0c1de34364a8fda21`，对比 `3e3ddd9552e062d4729a1f680b3323a09656b672`；均以 `34befa3da296e55143e69e24cafd1b39734deb06` 为父。
- 结论：本视角修复目标通过，**0 新阻断**；真实服务和其他审查不由此通过。

## 逐项核对

1. 两个直接成功 data 的内联投影（OpenAPI 第 4650–4742、4859–4951 行）与 AdminUserItem 第 6800–6886 行的 13 个业务 properties 逐键深度相等，required 序列相等，均 `additionalProperties:false`；仅新增 optional 非 null boolean `degraded` 和 string `degraded_reason`，未新增组件。
2. 独立 Redocly 正控：两个端点各测试正常、仅 degraded、仅 reason、两者都有均接受；注入 email/phone/school_history_state、错误降级类型或删除必填 school 均拒绝；列表 item 增 degraded 或 phone 均拒绝。列表路径与原组件相对上轮未变。
3. 原 B1 无回归：CertificationReviewInput 第 6629–6665 行与上轮相同。独立 openapi-typescript 和 tsc 对 approve、approve+reason、reject+reason 正例通过，reject 缺 reason 的负例 TS2322 被拒。
4. 原 B2 无回归：admin 字段错误说明、共享 ValidationError 与上轮逐值相同；脚本逐操作比较 18 管理 operation 的 422，14 个有声明及 4 个无声明均未变。
5. 全量 53 path/62 operation/74 schema；管理 16 path/18 operation，schema 相对上轮零增删，引用闭合、operationId 唯一。两候选仅 OpenAPI 和 CHANGELOG 有差异，WS 未变；候选相对 main 三文件单提交。
6. 原非阻断建议 S1 未处理：订单列表示例不同 ID 仍使用相同订单号。

## 边界

Redocly 结构、引用、媒体/schema/参数示例规则全文件 0 告警。没有启动或测试真实 REST、Redis、MySQL、WS、E1、浏览器；未安装包，临时类型测试仅写 `/tmp`。静态正负控不代替业务降级、隐私和权限运行测试。
