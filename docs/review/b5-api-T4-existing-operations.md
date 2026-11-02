# b5api 跨接口封面示例修订 · 同源复审

- 审查代理：`5c8bfd2f-dc2c-48ae-b67b-69f7ae08b10a`；主 agent 根据其完整消息整理归档。
- 复审对象：`164a60e4e2e51870d3485cb58e28f053c5df217d`，对比 `7b019a3082712c3f8ec1fd2c952d7f7ecfa5097a`；两者均以 `34befa3da296e55143e69e24cafd1b39734deb06` 为单父。
- 结论：上轮提出的跨示例清晰性建议已处理，本轮范围内 **0 新增阻断**。

## 逐项核对

1. 独立 PyYAML 全树递归比较：OpenAPI 恰有一个差异，即 `/images/order-covers/{order_id}` GET 的 200 description URL 从 `/12` 改为 `/1001`；其他 schema、security、请求、响应等不变。WS 相对上轮字节一致。
2. 目标 OpenAPI 第 6407–6411 行保留「获授权后」及「若该单原图为 PNG」，属于条件示例，不断言存在真实 PNG。第 2749–2760 行 id=1001 为 available 且封面 URL 为 `/1001`；第 2761–2771 行 id=12 仍为 unavailable，title/condition/cover 均 null。
3. 第 6396–6398 行的 Bearer 优先、status→tv、student/approved/参与者、对端状态独立、HEAD/Range/条件请求、no-store 及 404 规则原样保留；不推断独立示例共享真实 fixture 或服务已实现鉴权。
4. CHANGELOG 第 298–300 行将前候选的旧全树等价脚本标明为历史证据，新候选使用第 345–370 行对照。独立模拟旧断言在当前树因封面 description 差异拒绝，历史标注准确；新命令比较前候选到当前树，允许唯一 description 更新并验证 available/unavailable 和 WS 不变。正控与旧 URL、缺 PNG 条件、cover URL 不匹配三个负控均符合预期。
5. 候选相对共同父仅三个契约文件且为单提交，无代码变更；相对上轮仅 OpenAPI 和 CHANGELOG 变化。计数为 62 operation/53 path/74 schema，`git diff --check` 通过。

## 验证边界

本次未独立复跑 Redocly、全部示例递归及 TypeScript 正负控，未启动服务、验证实际 MIME/图片、HTTP HEAD/Range、WS、数据库或浏览器。结论仅覆盖该增量静态复审，不代表全契约或真实运行验收。
