# b5 unknown / 待核会话 · 运维清理台账（上线后 30 日填写期）

> **性质与边界（R8/裁定 1、2 + R9/be-6）**：`school_history_state=unknown`
> 用户**不阻断**任何业务（可认证、可审核、可发布、可交易、可建会话）——本
> 台账是上线后 30 日内的运维清理工具，**未清理不阻断上线**，完成度不属
> b5be 交付门禁。`history_audit_state=pending` 会话为**只读**（读放行、写
> `409/9003`），核验处置走受控离线脚本 `scripts/b5_audit_conversations.py`
> （第 10 步交付，停服排空后持单实例锁执行）；本台账登记其处置留痕。
> **处置原则**：仅有证据可证明无迁校时 pending → verified；发现迁校则
> 同事务写永久墓碑（`invalidated_at`）并留审计；不能证明则保持 pending
> 并记录原因，不猜测修复、不清旧墓碑。

## 一、unknown 用户清单（判定 + 处置）

| user_id | username | 判定（unknown/known/never_approved） | 既有会话数 | 处置动作 | 处置人 | 处置时间 | 证据 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| （示例）21 | lin01 | unknown（多校 approved 无法定序） | 3 | 会话转 verified ×2 / 墓碑 ×1 | ops-张 | 2026-12-01 10:00 | audit-20261201-01 |
| | | | | | | | |

**字段口径**：
- `判定`：以 `auth_applications` 中 `status=approved` 行按 `(reviewed_at, id)`
  取最新一条回填的结论；无法定序/证据缺失 → unknown。
- `既有会话数`：`conversations` 中该用户参与（user_a/user_b 任一）且
  `invalidated_at IS NULL` 的会话数（含 pending）。
- `处置动作`：仅限 `verified`（核验无迁校）/ 墓碑（证实迁校）/ 维持 pending
  （证据不足，写明缺口）；**不得**清除既有墓碑、不得猜测修复。
- `证据`：脚本审计落点编号/备份文件名/SQL 快照等可追溯凭证编号。

## 二、pending 会话清单（核验处置记录）

| conversation_id | 双方 user_id | audit_state 现值 | 核验结论 | 处置动作 | 处置人 | 处置时间 | 证据/备份 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| （示例）7 | 21 / 22 | pending | 无迁校证据但同校重认证 | verified | ops-张 | 2026-12-02 09:30 | audit-20261202-01 |
| | | | | | | | |

**执行前置（P2 硬约束）**：停服排空旧 SID → 脚本持**同一规范路径单实例
锁**（取锁失败即停，不替换锁文件）→ 用户行 → 会话行（conversation id
升序）锁序执行 → commit 与审计落点确认后退出 → 释放锁后才允许启动新进程。
提交/审计结果未知时保持关流并上报，禁止自动重试。

## 三、30 日完成度勾稽

- [ ] 全部 unknown 用户已登记判定与处置（或明确「维持现状」的理由）
- [ ] 全部 pending 会话经脚本核验处置（或明确证据缺口）
- [ ] 墓碑会话零复活确认（`invalidated_at` 不可清除，仅核对未被绕过）
- [ ] 本表与 `scripts/b5_audit_conversations.py` 审计落点逐条对得上

> 台账为运维留痕文件（任务卡 §6 ②文档产物：`docs/ops/b5-unknown-台账.md`），
> 交付时随交模板；不进代码 diff 全等核验，完成度不属任何门禁。
