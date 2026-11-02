# b5 计划 v2.3 · API 同源 P4 差异核查

- **核查对象**：`2ffa929d7e71c2208e9eef9d6da7c6c3aacad117`；P3 对象 `efb097063a0b0fdc2f50a30fa627f5a79e5118c6`，P3 报告归档提交 `42a54646`。本轮与 [P3 API 报告](b5-plan-v2.3-P3-api.md)同源，范围仅为 P3 之后的 JWT/SID 点修及其必要契约接缝。
- **结论：0 阻断、0 新建议。** 在限定范围内，撤证不吊销 JWT、有效原 JWT 在同校重认证后建立新 SID 的计划文本，与当前 REST/WS 基线及拟议 status/tv、会话四态和 `can_write` 没有发现新的契约冲突。该结论不代表代码、契约或 E1 已实施或通过，也不代表项目整体通过。
- **变更范围**：`git diff` 表明从 P3 对象到本对象，计划/契约/应用范围内只改了 [后端卡](../plan/backend/05-管理模块.md#L43-L44)两处在线恢复说明与验收；中间的 P3 报告归档不是应用或契约修改。未改变 [OpenAPI 0.5.0](../api/openapi.yaml) 或 [WS 0.2.0](../api/websocket-事件.md)。

## 逐项回执

| 核查项 | 静态结论与依据 |
|---|---|
| 撤证与封禁/注销的边界 | [后端点修](../plan/backend/05-管理模块.md#L43-L44)明确撤销校园认证本身不清 token、不递增 `token_version`，不等同封禁或注销；原卡 [ban 逻辑](../plan/backend/05-管理模块.md#L259-L280)只在 ban 时自增版本，撤证变更认证态/学校、处理商品并主动断开 WS。此为后续计划，不称已实施。 |
| 撤证期间本人准入 | 对满足签名有效、未过期/注销、未命中黑名单、账号 active 且 tv 一致的学生令牌，未认证期间本人访问认证保护的会话 REST 为 `403/1004`、WS 握手为 `1004`；其他认证失败先按各自既有顺序返回。现有 [WS 0.2.0](../api/websocket-事件.md#L31-L38)已要求 approved；会话 [REST 路由](../../campus_backend/src/routes/conversations.py#L33-L68)现挂 `verified_required`，其[守卫](../../campus_backend/src/common/auth.py#L64-L76)对未认证学生返回 1004。该 1004 不意味着所有需登录接口都拒绝：`GET /users/me` 是登录后可读资料（[现行 OpenAPI](../api/openapi.yaml#L539-L548)），认证申请本身也以登录为前提并允许 unverified/rejected（[现行 OpenAPI](../api/openapi.yaml#L770-L781)、[路由](../../campus_backend/src/routes/certification.py#L13-L23)）。 |
| 同校重新认证后的原 JWT 与新 SID | [后端点修](../plan/backend/05-管理模块.md#L43)对原 JWT 明确附带签名、期限、注销/黑名单、active、tv 和 student/approved 条件；这些条件成立时可以完整握手建立新 SID，不要求仅因撤证而重新登录。仍需按会话成员、墓碑、派生状态及 E1 独立鉴权；同校恢复不能复活永久墓碑，pending 仍按原规则只读。旧 SID/旧 generation 不复活，即便 SID 字面值被重用也须以新 generation 区分。[前端](../plan/frontend/05-管理界面.md#L155-L157)同样写撤证不清令牌、重认证后刷新 store 并受控重连。 |
| 顺序和负例 | 既有 WS 0.2.0 为 JWT→账号状态→角色→认证态的四步链（[WS](../api/websocket-事件.md#L31-L38)）；b5 **拟议且尚未冻结**的版本在 status 后加入 tv，完整顺序为 JWT/黑名单→status→tv→student→approved（[总纲](../plan/05-管理域.md#L39-L46)）。点修没有把未来五步链错说成当前已实现。过期 1002、注销/黑名单 1003、active 时 tv 不符 1003、无效 1001、封禁时黑名单先行 1003 或 status 先于 tv 的 2006 均在[点修验收](../plan/backend/05-管理模块.md#L43-L44)中区分；不把账号封禁等同签名失效。无 tv 的迁移前令牌不满足 tv 一致条件，原卡也明确此类旧令牌需重登（[后端卡](../plan/backend/05-管理模块.md#L190-L195)）。 |
| `can_write` 与逐 SID 出站 | [后端卡](../plan/backend/05-管理模块.md#L29-L33)只在已授权历史 200 返回无原因 `can_write`，它是 UI 快照而不是授权凭据；[点修](../plan/backend/05-管理模块.md#L43-L45)保留每次写及逐 SID 出站的权威复核、失效 generation 和旧回包丢弃。本人未认证 403/1004 与不可见 404 不含能力字段；不能凭 JOIN 静默或任意 9003 推断授权或状态。 |
| 在线同校恢复与停服核验 | 在线 suspended→同校重认证和已获用户批准的 pending 离线停服核验是不同路径。[后端卡](../plan/backend/05-管理模块.md#L36-L44)保留旧 SID 排空、维护锁、新进程及新 SID 的离线流程；在线对端可保留仍有效 SID，被撤证方重新握手取得新 SID。两者均不要求新增 IPC 或 JOIN 成功 ACK，E1、真实并发和接缝证据仍独立待验。 |
| P3 API 既有结论与建议 | [P3](b5-plan-v2.3-P3-api.md#L3-L5)已在计划文本层面关闭 nullable 同根问题，本轮无相关计划变更，不重置轮数或重复列阻断；其 `credit_score` 文案 S1 继续按建议留待用户/正常流程取舍，不因建议未修改判阻断。真实 OAS 递归校验和生成类型仍待 b5api。 |

## 验证边界

本轮仅只读核查 Git 对象、差异及相关文档/代码；未运行 OAS 校验、类型生成、业务测试、MySQL/Redis、浏览器、真实 WS 或 E1 实验。未安装包、启停容器或服务、修改计划/契约/应用/其他报告、合并或提交；仅新建本报告。所有验收路径及权限安全均仍须在获批实施后按计划留证。
