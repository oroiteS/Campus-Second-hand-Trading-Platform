# b5api 既有契约语义补审

> 主 agent 根据独立审查代理 `5c8bfd2f-dc2c-48ae-b67b-69f7ae08b10a` 的完整消息整理归档。基线 `34befa3da296e55143e69e24cafd1b39734deb06`；对象 `d6f16ea8bab237eb0e276ef0c1de34364a8fda21`。本轮只读静态审查，不代表实际服务或全例运行验证。

## 结论

计划规定的 response 级落点存在 **3 类阻断**；另有示例质量和旧契约兼容性提示。不能因 YAML 重排或数量一致就判全绿。

### B1 · POST /orders 的 409 response description 未同步

管理域总纲第 426 行要求替换 POST /orders 受影响的 409 descriptions 和 examples。对象 OpenAPI 第 2608–2609 行的 409 description 仍仅列商品状态、自购和管理员，遗漏变价和 1213/1205 繁忙。operation 第 2496–2502 行及 examples 第 2645–2655 行已有正确内容；问题是响应级 description 未闭合，既有 3001 应保留。

### B2 · 五订单写入口的 409 response descriptions 未同步

总纲第 357 行要求五入口 409 description + example 覆盖角色/状态冲突及统一文案，第 9、416 行补 1213/1205。对象 OpenAPI 的 pay-intent :3051、pay-status :3142、complete :3296、cancel :3452、review :3584 的 409 descriptions 均保留旧文本，漏本人迁校/对端条件与死锁超时。operation 总说明及 `9003` 示例正确；review 的 `4001` 应保留。这是指定响应级落点未闭合，不是五入口功能或示例全部未定义。

### B3 · 历史消息与已读的 404 response descriptions 未同步

总纲第 362 行明确要求历史消息 GET 与已读 POST 的 404 description 体现 suspended；对象 OpenAPI 第 4115–4116、4194–4195 行仍只写不存在/非双方，漏 suspended 和墓碑。operation 本体第 4036–4037、4154 行已有准确说明，统一错误体仍为会话不存在；POST conversations 的 404 第 3997–4006 行已满足。本人未认证 403/1004 的先序应保持。

## 建议及兼容提示

- N1：GET /orders 200 第 2749–2764 行示例中的不同订单 ID 1001 与 12 共用一个 order_no，需求中的订单号唯一键不允许；建议修正示例，不代表运行时数据库问题。
- N2：WS 重写删除旧文「client_msg_id 仅保证单条 ack/error 对账，不提供离线重放」；新文仍有 REST 补偿和原样回带，但未明确非重放边界，建议恢复以免误读。旧重连退避 1s→10s 文字亦删，是否仍必需待明确；不把它当运行故障。
- N3：旧 ErrorEnvelope required 为 code/message，新第 7408–7425 行加 data，旧 OAS 机器接受范围收紧，生成类型随之必填；但旧总则已要求 `{code,message,data}`，现有 failure 也恒输出 data，属原 schema 与总则统一，需兼容记录但不足以单独判未授权功能漂移。EmbeddingHealth.mode enum 增 null 是与旧 nullable 说明一致的交集修复。

## 43 个既有 operation 分类

U：operation 及可达组件无机器结构差异（可能受全局说明影响）；S：operation 不变但引用公共组件有变化；E：计划授权功能或模型增量；F：上述指定落点未闭合。行号指被审对象 OpenAPI。

1. POST /auth/login :391 S，UserProfile 可空内联、显示名及错误 envelope。
2. POST /auth/logout :483 S，错误 envelope。
3. POST /auth/password/reset :518 S，原 nullable 200 data 新增 type:object，保留 null。
4. POST /auth/register :310 S，UserProfile 与错误 envelope。
5. GET /categories :2238 S，Forbidden 增 2006 文案及 envelope。
6. POST /certification/applications :853 S，AuthApplication.campus 可空内联。
7. GET /certification/applications/mine :943 S，同上。
8. GET /conversations :3844 E，过滤墓碑/暂停、pending 可读；列表排序仍在 :3846/:3852；共享 UserSummary 和 last_message 可空内联。
9. POST /conversations :3932 E，统一不可发起 404、永久墓碑、pending 可见；原 peer/self 校验顺序在 operation 明文缩为先序不变，self 的 422 示例仍在 :4017–4028，属可读性/优先级补强建议，不认定顺序已变。
10. GET /conversations/{id}/messages :4034 E+F(B3)，can_write required、pending false；排序仍在 200 :4050，含 true/false 例。
11. POST /conversations/{id}/read :4152 E+F(B3)，pending 409 及逐 SID 门控，MarkReadInput :8840–8850 保留截止及缺省语义。
12. GET /docs :289 U。
13. GET /favorites/mine :2157 S，ProductSummary/UserSummary 与错误响应共享变化。
14. GET /health :215 S，EmbeddingHealth.mode null enum 修复。
15. GET /images/{id} :1053 E，用途/关联/三态授权、Bearer 优先及 Cookie 合法通道、缓存与 HEAD；security 增 Cookie 与既有描述对齐。
16. GET /openapi.json :271 U。
17. GET /orders :2700 E+N1，快照、成员跨校只读、role bought/sold、no-store；倒序仍在 :2727。
18. POST /orders :2494 E+F(B1)，expected_price、精确比较、快照/失败码及 examples。
19. GET /orders/{id} :2853 E，匿名 OrderDetail 和历史成员读取。
20. POST /orders/{id}/cancel :3325 E+F(B2)，快照、回架条件、统一 9003。
21. POST /orders/{id}/complete :3171 E+F(B2)，匿名快照、统一 9003。
22. POST /orders/{id}/pay-intent :2992 E+F(B2)，forced_off 及统一 9003，支付 schema 其他保持。
23. GET /orders/{id}/pay-status :3086 E+F(B2)，会推进状态、forced_off/统一 9003、无缓存。
24. POST /orders/{id}/review :3481 E+F(B2)，OrderReview、隐私及 9003，4001 保留。
25. GET /products :1114 S，ProductSummary/UserSummary 内联及错误组件。
26. POST /products :1252 E，敏感词 pending_review、共享 title 验证。
27. GET /products/mine :1362 S，商品与用户共享。
28. GET /products/search :1439 S，商品与用户共享。
29. DELETE /products/{id} :1883 E，商品锁内活跃订单保护，原 success-null 模型加 type。
30. GET /products/{id} :1619 E，fresh 取值/鉴权优先、原详情与可见性、条件缓存。
31. PUT /products/{id} :1772 E，标题原文/Unicode 与共享输入。
32. DELETE /products/{id}/favorite :2114 S，错误公共组件。
33. POST /products/{id}/favorite :2040 S，错误公共组件。
34. PATCH /products/{id}/status :1934 S，商品及用户共享。
35. GET /recommendations/home :2371 S，商品及用户共享。
36. GET /schools :1006 U。
37. POST /uploads :2278 S，错误公共组件。
38. GET /users/me :584 E，status 优先 tv + 黑名单两链及 403，UserProfile 共享修订。
39. PUT /users/me :666 S，UserProfile 共享。
40. POST /users/me/avatar :788 S，同上。
41. PUT /users/me/password :736 S，200 原 nullable data 加 object 类型、错误共享。
42. GET /users/{id} :3642 S，UserPublicProfile.avatar 可空内联、display_name 更新。
43. GET /users/{id}/reviews :3715 E，PublicReviewItem 匿名、排序分页与 no-store，旧身份商品字段移除。

## WS 与方法边界

WS 静态对照：五步握手、四态、逐 SID、pending 双向禁新授权业务推送、在途例外、本人回执、presence 未知/历史观测均有落点；旧自动 join 全部房间、向全部房间广播、无事件超时判离线已明确废止。图片上下行、回执载荷与 REST 历史补偿总体保留；对账/非重放及退避细节见 N2。不能以文档证明 E1 原子性或多 SID 权限。

审查者以内存 PyYAML 解析 `git show` 的旧新 OAS，逐 operation 递归比较及计算内部 `$ref` 传递闭包，覆盖参数、security、body、responses、headers、schema、required/enum/null/default/examples/description，归一化 required/enum/tags 次序；旧 36 paths/43 operation，目标 53 paths/62 operation。对旧可空引用的内联字段也逐项核对。未运行 OAS validator、类型生成、完整例子实例校验、服务、WS 或数据库；管理域新增 18 operation 不属此次旧 operation 全量覆盖。历史消息和订单排序虽然从 operation description 移出，但仍在对应 200 response description，未丢失。
