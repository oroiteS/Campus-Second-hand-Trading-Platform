# b5api 管理域 T1 同源复审

- 审查代理：`78d9f274-4894-4f4c-9c10-52e793dfb9e0`；主 agent 根据其完整消息整理归档。
- 复审对象 `3e3ddd9552e062d4729a1f680b3323a09656b672`，对比原审对象 `253d1d612875213a3f19aed49e052de77f9bb304`；两个候选均以 `34befa3da296e55143e69e24cafd1b39734deb06` 为唯一父提交。
- 结论：原管理域 B1/B2 均消除，本复审范围内 **0 新阻断**；原建议 S1 未处理。仅为静态契约和类型工具复验，不代表真实服务或跨域全量通过。

## 原问题复核

1. **B1 消除**：细则第 1328–1333 行要求 reject reason 必填；候选 OpenAPI 第 6447–6483 行的 reject oneOf 分支明确 `reason` 字符串、1–200 字且 required。独立以 openapi-typescript 7.13.0 生成临时类型，approve、approve+reason、reject+reason 正控通过；reject 缺 reason 单独编译以 TS2322 拒绝。Redocly 拒绝缺原因、空串、201 字及非法 action，接受合法请求；结构和示例 lint 0。
2. **B2 消除**：候选 OpenAPI 第 171–205 行 admin 标签对照细则第 184–211 行列全管理字段中文、条件和分页消息；旧共享 ValidationError 未改。18 operation 中 14 个声明 422，示例各映射实际字段：认证列表 status、review reason、用户列表 school_id、用户状态 action、商品列表 moderation_status、takedown action、删除 reason、学校创建 name、学校更新 merge_campus_id、分类创建 sort_order、分类更新 status、导入 file/6001、趋势 days、日志 operator_id；revoke、学校列表、分类列表、overview 无对应 422。运行实现和错误先序仍待测试。
3. **跨域兼容抽查**：普通图第 1053–1105 行有成功响应 no-store、403/2006、Range/条件请求先授权或禁用与 HEAD 同权；支付状态第 3088–3123 行有成功响应 no-store。具体其他状态和浏览器实测由跨域审查及实施验收判断。AdminUserItem 第 6618–6620 行新增 `additionalProperties:false`，独立在成功示例注入 email、phone、school_history_state 均被拒。跨域审查另发现公共降级元信息回归，见同轮跨域报告。
4. **建议 S1 未消除**：订单列表第 2749–2762 行不同 ID 仍使用相同 order_no；模型对订单号有唯一约束，留用户/主代理取舍。

## 验证边界

复跑 OAS 结构、引用及示例规则无告警；53 path/62 operation/74 schema，管理 16 path/18 operation，operationId 无重复或悬空引用。未执行真实 API、MySQL、Redis、Socket.IO、E1、浏览器/SW、文件导入/XXE；不装包、不写被审树，类型与负控仅写隔离临时目录。本定点复审不代替前次未独立覆盖的跨域验收。
