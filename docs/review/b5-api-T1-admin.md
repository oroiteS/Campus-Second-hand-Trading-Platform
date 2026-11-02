# b5api T1 独立审查报告 · 管理域

> 主 agent 根据审查代理 `78d9f274-4894-4f4c-9c10-52e793dfb9e0` 的完整消息整理归档；未改动被审工作树。原始审查对象 `253d1d612875213a3f19aed49e052de77f9bb304`，基线 `34befa3da296e55143e69e24cafd1b39734deb06`。

## 结论

本视角发现 **2 项管理域阻断**，另有一项普通图片缓存跨域阻断线索，合并至另一审查报告去重；尚不能冻结或合入 main。审查未写被审树，审前审后状态干净；生成产物仅写 `/tmp`。

### B1 · 认证驳回生成类型允许缺少必填原因

管理契约细则第 1328–1333 行固定 `action=reject` 时 `reason` 必填 1–200 字。被审 OpenAPI 第 6292–6324 行的运行时 schema 能拒绝该请求，但 reject 的 `oneOf` 分支未在其自身 `properties` 定义 `reason`；独立运行 `openapi-typescript 7.13.0` 后生成类型仍接受 `{ action: 'reject' }`，实际 TypeScript 编译退出码为 0。对照第 6616–6653 行 `TakedownInput` 相应分支定义了 `reason`，生成类型可正确表达必填。修复后须同时复验 OAS 和 TypeScript 的条件必填，不能仅以生成成功或 OAS 校验器绿灯替代。

### B2 · 管理字段错误文案未完整落地且引用密码示例

已批准管理契约细则第 184–211 行给出按字段返回的 `422/9001` 中文消息；被审 YAML 全文未找到 action、name、multi_campus、campuses[index].id/name/status、keyword、school_id、operator_id、sort_order 等对应精确候选消息。例如 GET /admin/users 第 4511–4512 行引用共享 ValidationError，而其第 6247–6258 行唯一示例是该接口没有的 `fields.password`。GET certifications 第 4260–4261 行、PATCH user status 第 4641–4642 行、GET products 第 4852–4853 行、takedown 第 4997–4998 行、DELETE product 第 5089–5090 行、POST schools 第 5262–5263 行、POST categories 第 5541–5542 行、PUT categories 第 5631–5632 行、GET logs 第 6015–6016 行同类引用。建议保留旧共享组件语义，为管理 operation 提供实际可能的字段错误和批准文案。

### 跨域线索及建议

- **跨域阻断线索**：普通图片 GET 第 1016–1055 行仅笼统说明禁止缓存重放，未明确源站 `no-store`；管理计划第 432 行及订单设计第 126 行将普通图纳入敏感读取。具体错误响应范围按批准条款核定，与跨域报告去重。
- **建议 S1**：订单列表第 2700–2719 行两个不同订单 ID 使用同一 `order_no`；模型第 609–610 行对订单号有唯一约束。可更换示例订单号；schema 递归校验无法发现该业务矛盾。

## 逐 operation 回执

以下行号指被审提交中的 `docs/api/openapi.yaml`。除统一 B2 外，已核结构及条件，不把未落地中文字段全项视为通过。

1. GET certifications :4172：status 三态默认 pending、分页/ASC、CertificationAdminItem；422=B2。
2. POST review :4289：字段→不存在→非 pending，approve/reject，条件原因=B1。
3. GET users :4428：school/auth/status/keyword/分页、字面匹配、倒序；422=B2。
4. PATCH users/{id}/status :4553：字段→不存在→自操作409→非student404→状态冲突；422=B2。
5. POST revoke :4661：非student含自身404优先，非approved409；成功无隐私属性。
6. GET products :4763：筛选四状态排除 deleted、keyword 字面；422=B2。
7. POST takedown :4899：force_off/restore/dismiss 状态、原因及恢复说明；422=B2。
8. DELETE products :5018：reason、活跃订单/软删冲突顺序；422=B2。
9. GET schools :5109：全量含停用及校区。
10. POST schools :5183：不允许已有 id 或 merge，单校区创建非空 campuses 拒绝；422=B2。
11. PUT schools/{id} :5277：先 404 后结构和冲突、四转换及 NULL 不迁；422 有 merge 例。
12. GET categories :5396：全量排序。
13. POST categories :5466：默认、唯一冲突；422=B2。
14. PUT categories :5553：可选字段省略保留、仅无变化重复停用409；422=B2。
15. POST import :5652：三层错误、1000 行/表头、四 ZIP 阈值、fields.file/6001 例；真实解析和 XXE 测试待实施。
16. GET overview :5758：聚合项。
17. GET trend :5836：days 1–30/default7、按创建日 GMV、days 错误例。
18. GET logs :5936：target/operator 分页，快照区别；422=B2。

管理所有接口均有 200 示例；操作作用域及 admin JWT 继承见 :174–176、:4178–4183 等。schema 核对索引：CertificationReviewInput :6292（B1）、CertificationAdminItem :6325、UserStatusInput :6449、AdminUserItem :6459、AdminProductItem :6545、TakedownInput :6616、AdminProductDeleteInput :6654、SchoolUpsertInput :6663、CampusItem :6745、SchoolManageItem :6765、SchoolImportResult :6792、CategoryUpsertInput :6824、CategoryManageItem :6843、StatsOverview :6878、StatsTrend :6934、TrendPoint :6949、AdminLogItem :6975、AdminDeletedResult :7032。已通读主要结构、字段、required/null/enum 和常见边界；跨字段及数据库条件待实施验收。

## 17 项验收回执

1. ⚠️ 独立 PyYAML 解析、Redocly 结构/引用/示例规则 0；TS 7.13.0 生成和编译成功，但存在 B1。
2. ⚠️ 三文件单提交和临时类型审阅已核；B1 未闭合。
3. ✅ 管理 18 operation/16 path 均继承 Bearer，全局 62 operationId 无重复、引用无悬空。
4. ✅ 新增 22 schema = 管理 18 + 订单/评价 4；全局 74，保留 ReviewItem。
5. ❌ G0 明细/约束及示例存在 B1/B2。
6. ⚠️ 抽核订单匿名、价格和普通图；普通图跨域问题见上，全部旧描述和重序列化语义需另一审查者。
7. ✅ 静态 `can_write` 必填 boolean 和会话创建防探测完整 404；运行防探测零写待实施。
8. ➖ 五入口 1213/1205 后端真实行为待实库注入；静态契约可见对应文字。
9. ✅ 静态 WS 已覆盖双向禁新授权 presence、本人错误回执、在途界线及旧文替换；E1/Redis/多 SID 实测待执行。
10. ⚠️ §3.9 八条已有主要落点，跨域全量需另一审查者。
11. ✅ 静态错误码段、3002、2006 和 status/tv 顺序有落点；真实分支待实施。
12. ✅ CertificationAdminItem.school 必填非空、campus 必填可空。
13. ✅ AdminUserItem 未定义 email/phone 字段；其是否允许额外字段由跨域审查另核。
14. ⚠️ 独立 Redocly 示例规则无告警；删除嵌套 applicant.role、非法 school.status、缺 campus.name、reject 缺 reason 的负控均被拒。未独立用第二转换器逐例复现 344 计数，语义问题仍见 B2/S1。
15. ✅ CHANGELOG 含版本、操作人、变更和双端影响，不代表已冻结。
16. ✅ 唯一提交的父提交为基线，差异恰三个契约文件，提交信息符合计划。
17. ⚠️ 基线为被审提交祖先；须 T1 清零、用户另行明确确认后才可 `--ff-only`。未合并。

## 验证边界

独立使用主仓现有 openapi-typescript 生成 `/tmp/b5api-t1-independent-types.ts` 并以 tsc `--noEmit --skipLibCheck --ignoreConfig` 验证；在内存中使用 Redocly 结构、引用及三个示例规则与负控；Python/PyYAML 内存遍历计数。未安装依赖、未启停容器，未运行数据库、导入安全、并发、真实 WS、浏览器、服务工作线程或后端行为。YAML 大幅重序列化，不可仅凭文本 diff 排除旧契约隐性变化。
