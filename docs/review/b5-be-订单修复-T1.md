# b5 后端订单定点修复任务级独立审查 T1

_审查对象：feat/be/b5-admin-core，基线 17709c949bcbe752bf79c968050835db96da2fb1，修复单提交 793d877a94105a31c5b6ffc80357f262485b3ab7（恰四文件）。本报告为**换审**：审查者是全新独立实例，未参与该修复的实现（原实现者代理 35b3cef4 已不可用），已重跑完整适用清单（范围核对、四批准项逐条判定、不变量保留、测试质量、独立复跑全树 pytest 与 ruff、四处变异负控），非仅抽点复核。_

## 📌 结论与分级

- **阻断 0 项。** 四项批准修复逐条落地且未越批准边界；两项 R7 实证违约（R7-01 强下后仍推进支付、R7-02 强下后取消错误回滚并泄漏非固定 9003 文案）与一项 ORM 承接缺口（R7-03 管理侧锁读 identity map 旧值）均有针对性修复与配对回归，另有用户额外授权的 complete 商品 UPDATE 0 行文案修复。
- **建议 2 项**：
  - **S1（不可达性备注）**：cancel 新增的"商品与订单同校"校验（[order_service.py:1004-1007](../../campus_backend/src/services/order_service.py#L1004-L1007)）在正常数据流**不可达**——订单 `school_id` 创建时落自商品学校（[order_service.py:444](../../campus_backend/src/services/order_service.py#L444)）、商品 `school_id` 落自发布者学校（[product_service.py:266](../../campus_backend/src/services/product_service.py#L266)），两列此后均无写点（全仓 grep 证实），故恒等。判定其**属授权语义内**：总纲回架分支职责矩阵规定 on_sale 分支条件为"卖家 approved 且**同商品校**"（[05-管理域.md:L282](../plan/05-管理域.md#L282)），而五入口共享锁定只核同**订单**校（[order_service.py:856-863](../../campus_backend/src/services/order_service.py#L856-L863)），该校验是矩阵条件在 cancel 路径的必要承接，异常数据下兜底整批回滚，与"其他异常组合仍整批回滚"一致。保留无害；建议后续维护者勿将其误读为可达业务分支，是否保留由用户裁量。
  - **S2（证据归档迁移）**：指定证据根目录 `Campus-Second-hand-Trading-Platform-evidence/` 位于本次会话沙箱（workspace-write）之外，目录创建被拒且审批通道禁用；本轮证据已完整暂存于 `/tmp/b5be-order-review-20261109.587d82/`（13 文件 + manifest.json 逐文件 source/archive 双 SHA256）。需由父代理或用户迁往正式位置并按 manifest 核验哈希。
- **通过 ≠ 合并授权：独审通过后仍需用户确认才可合入 int5。** 本审不包含真实 MySQL 修后交错复验（须待用户合入确认后在 int5 进行）；SQLite `FOR UPDATE` 为 no-op，本轮全部并发结论限于锁后当前读语义层面。
- 未发现新增生产代码错误；业务代码保持 793d877a 逐字节不变（负控恢复后 SHA256 与 HEAD blob 核验一致，见下）。

## 🔍 身份、范围与证据边界

开始执行 `git status --short; git branch --show-current; git rev-parse HEAD`：工作树 `.worktree/b5be`，分支 `feat/be/b5-admin-core`，HEAD=793d877a，工作树干净；`git merge-base --is-ancestor 17709c94 793d877a` 确认基线为祖先。

`git diff 17709c94..793d877a --numstat`：**恰四文件**——`campus_backend/src/services/order_service.py`（33+/18−）、`campus_backend/src/services/product_service.py`（1+/0−）、`campus_backend/tests/test_order_service.py`（255+/0−）、`campus_backend/tests/test_admin_products.py`（74+/0−），合计 363+/18−。两测试文件**零删除**（原 1031 行与 587 行逐字前缀保留、仅追加）；docs/api 与冻结契约零触碰（diff 对 docs/、api/、*.yaml、*.json 输出为空）；`git diff --check HEAD` 退出 0。本审查者独立提取的 four-files.patch 与开发自检存档同名文件 **SHA256 逐字节一致**（`d20924f2330a9f3c…`，22616 字节），交叉佐证双方对同一增量无分歧。

开发自检存档（`…/evidence/b5/order-fix-20261109.sW0FUbFB/` 的 result.json、run-ledger.json 及各日志）已通读，仅作对照基线，不作为本轮结论依据；全部关键数字由本轮独立复跑与独立推演重建。

冻结依据：[R7 联调报告](../../../int5/docs/review/b5-联调-订单交错-R7.md)（R7-01/02/03 及 C2 实际错误体）、总纲处置冻结与回架矩阵（[05-管理域.md:L276-L284](../plan/05-管理域.md#L276-L284)）、核心卡处置×订单状态机两链（[05-管理模块.md:L553-L554](../plan/backend/05-管理模块.md#L553-L554)）、五入口固定 9003 逐字文案（[05-管理模块.md:L31](../plan/backend/05-管理模块.md#L31)）、事件总线契约（[events.py:12](../../campus_backend/src/services/events.py#L12)：`PRODUCT_STATUS_CHANGED (product, old_status)`）。

## 🧪 独立复跑记录（禁 uv，全部 campus_backend/.venv/bin/python）

| 证据 | 命令 / 结果 | 与存档对照 |
| --- | --- | --- |
| 全树 pytest | `TMPDIR=/tmp .venv/bin/python -m pytest -q --basetemp=/tmp/b5be-order-review-T1/pytest-temp`：**1129 passed in 309.88s，0 skip/0 fail/xfail，exit 0**（日志 full.log） | 与存档 full.log 1129 passed/0 skip/325.06s **一致**（时长为机器负载正常波动） |
| ruff | `.venv/bin/python -m ruff check .`：`All checks passed!`，exit 0 | 与存档 ruff-final.log 一致 |
| 红绿自洽推演 | 独立按用例逐条推演基线/修复后行为：26 红 = 支付冻结 3 + 取消豁免 forced_off 2 + 其他异常状态 12 + 商品同校防线 1 + 管理侧 fresh 4 + complete 文案 4；15 绿 = paid 幂等 1 + 正常回架 2 + 鉴权不放宽 12；41 = 37（test_order_service）+ 4（test_admin_products） | 与存档 red2.log 26 failed/15 passed、green.log 41 passed **完全吻合** |
| 变异负控 ×4 | 每处先 `cp` 业务文件到 /tmp 备份，精确还原单个修复 hunk 为旧行为，跑对应用例应翻红，再从备份恢复并核对 SHA256 与 HEAD blob 一致、`git status` 回干净。全程无 git reset/clean/stash | A：pay_status 冻结移除 → **1 failed / 3 passed**（强下后支付 200，R7-01 复现）；B：mark_sold 文案还原 → **4 failed**（message 精确不符）；C：populate_existing 移除 → **4 failed**（DID NOT RAISE，R7-03 复现）；D：cancel 豁免还原 → **2 failed / 2 passed**（409≠200，C2 复现） |
| 负控终态核验 | 恢复后 `sha256sum` 与 `git show HEAD:<path> \| shasum -a 256` 一致（order_service `76e49ff7…`、product_service `bee4fa03…`），工作树干净、`git diff --check` exit 0 | 业务代码保持 793d877a 不变 |
| 真实 MySQL 交错复验 | **未执行**（本审边界，须待用户合入确认后在 int5 进行） | 与存档边界声明一致 |

## ✅ 批准项逐条判定

| # | 审查项 | 判定 | 文件:行号证据与理由 |
| --- | --- | --- | --- |
| 0 | 范围核对 | 通过 | numstat 恰四文件且行数与批准一致；两测试零删除；docs/api/契约零触碰；独立 patch 与存档 SHA256 相同 |
| 1a | pay_intent 冻结 | 通过 | [order_service.py:875](../../campus_backend/src/services/order_service.py#L875) 经 `_locked_order_for_action` 取锁后当前读 product；[L886](../../campus_backend/src/services/order_service.py#L886) `order.status != "pending_payment" or product.forced_off` 判定发生在行锁后、Payment 创建/复用（L889-900）**之前**；[L887-888](../../campus_backend/src/services/order_service.py#L887-L888) rollback 先于 raise；错误为 `_order_action_unavailable()` = 五入口固定 `409/9003`「订单当前不可操作，请稍后刷新重试」（[L92](../../campus_backend/src/services/order_service.py#L92)、[L220-222](../../campus_backend/src/services/order_service.py#L220-L222)，契约 0.6.0 逐字）。channel 字段校验先序（L883-885）未被移动 |
| 1b | pay_status 冻结 + paid 幂等先序 | 通过 | [order_service.py:940-942](../../campus_backend/src/services/order_service.py#L940-L942) 已 paid 零写幂等分支**保持原序**在冻结判定之前；[L944-946](../../campus_backend/src/services/order_service.py#L944-L946) 仅 pending 推进消费锁后 `forced_off`，rollback 先于 raise、固定 9003。强下期间 paid 轮询零写幂等符合批准明文 |
| 2a | cancel 豁免条件恰为 off_sale+forced_off | 通过 | [order_service.py:997-1002](../../campus_backend/src/services/order_service.py#L997-L1002)：`old_status = product.status`（锁后当前读）→ `forced_off` 且 `old_status != "off_sale"` → rollback + 固定 9003 **不吞异常组合**；恰 `off_sale` 时豁免，`note += "商品保持下架"`。[L1012-1013](../../campus_backend/src/services/order_service.py#L1012-L1013) 豁免分支**不调用** `_restore_product_on_sale` |
| 2b | 其他异常组合仍整批回滚 | 通过 | 非 forced_off 分支 [L1004-1008](../../campus_backend/src/services/order_service.py#L1004-L1008) 同校校验（见 S1）后走条件回架；回架 0 行 → [L643-645](../../campus_backend/src/services/order_service.py#L643-L645) rollback + 固定 9003（含已 flush 订单/退款/流水整批回滚）。回归 [test_order_service.py:1236-1257](../../campus_backend/tests/test_order_service.py#L1236-L1257) 六状态 × paid 共 12 例 + 同校 1 例全断言零写入零事件 |
| 2c | note 与真实旧/新状态一致 | 通过 | note 按真实分叉拼接（[L991](../../campus_backend/src/services/order_service.py#L991)/[L993](../../campus_backend/src/services/order_service.py#L993) + 豁免/回架后缀，四组合与基线正常文案逐字兼容）；`_transition`（[L606-612](../../campus_backend/src/services/order_service.py#L606-L612)）以 `from_status = order.status` 记录真实旧态，未被修改。测试 [1181-1196](../../campus_backend/tests/test_order_service.py#L1181-L1196) 精确断言 `(from_status, to_status)` 与四组合 note 全文 |
| 2d | 事件签名与订阅方语义 | 通过 | [L1016](../../campus_backend/src/services/order_service.py#L1016) `events.emit(PRODUCT_STATUS_CHANGED, product, old_status)`：事件名与两参签名不变（[events.py:12](../../campus_backend/src/services/events.py#L12)、[L31](../../campus_backend/src/services/events.py#L31)），第三参语义 = **变更前状态**；较基线字面 `"trading"` 更真实（正常分支值相同，豁免分支为 `"off_sale"`）。既有消费方 [events_subscribers.py:110-112](../../campus_backend/src/services/events_subscribers.py#L110-L112) **不消费 old_status**（载荷保留 `_ = old_status`），仅以 product 当前态做 metadata 幂等同步——off_sale→off_sale 同步无害，语义不被破坏。仍为 commit 后恰一次 emit（测试断言 `len(commits)+1` 时点） |
| 2e | 退款仅 paid 分支 | 通过 | [L1009-1010](../../campus_backend/src/services/order_service.py#L1009-L1010) `if order.status == "paid" and order.payment is not None` 条件未移动；pending 分支 Payment 保持 pending |
| 2f | "商品与订单同校"新增校验必要性 | 通过（附 S1） | 属总纲回架矩阵 on_sale 分支"卖家同商品校"条件在 cancel 路径的必要承接（五入口只核同订单校）；异常数据兜底回滚在"其他异常组合仍整批回滚"授权内。正常数据流两列恒等不可达（S1 备注），保留无害 |
| 3 | populate_existing 位置与语义 | 通过 | [product_service.py:1016-1019](../../campus_backend/src/services/product_service.py#L1016-L1019)：锁定 SELECT（`WHERE id=… .with_for_update()`）之后链 `.execution_options(populate_existing=True)`——SQLAlchemy 2.x 该选项强制用查询结果重新填充 identity map 已有对象，承接 R7-03 缺口（提示读 L1010 留下的旧态被覆盖）。该查询其余语义（where/with_for_update/scalar_one）零改动（diff 仅一行）；与订单侧基线既有 `_lock_row`（[order_service.py:315-329](../../campus_backend/src/services/order_service.py#L315-L329)）同手法。`old_status`（[L1023](../../campus_backend/src/services/product_service.py#L1023)）与状态域复核从此消费 SQL 当前值；事件仍仅在实际变更时 emit（[L1079-1080](../../campus_backend/src/services/product_service.py#L1079-L1080)） |
| 4 | _mark_product_sold 0行→固定9003；complete 零改动 | 通过 | [order_service.py:655-657](../../campus_backend/src/services/order_service.py#L655-L657) 0 行 → rollback + `_order_action_unavailable()`（diff 核对仅替换错误构造行）；complete 状态机（[L958-976](../../campus_backend/src/services/order_service.py#L958-L976)）锁序/判定/`_transition`/事件（[L975](../../campus_backend/src/services/order_service.py#L975) 仍 `(order.product, "trading")`）逐行未动（diff 8 hunk 中无 complete hunk） |
| 5 | 不变量保留 | 通过 | `_locked_order_for_action`（[L814-864](../../campus_backend/src/services/order_service.py#L814-L864)）、`_lock_row`/`_lock_party_rows`（[L315-337](../../campus_backend/src/services/order_service.py#L315-L337)）、锁序（用户 id 升序逐主键→商品→订单）零改动（不在 diff hunk 内）→ 取消在处置态仍可达；鉴权 1004 先序（L856-857）与成员 404 先序（L835-852）未动；`_close_single`/`_restock_after_timeout`/sweeper（[L1055-1107](../../campus_backend/src/services/order_service.py#L1055-L1107)）零改动；快照/封面/`get_buyer_order` 非锁读面零改动；review_service 五入口共享锁定未受影响。新增分支无新 SQL 锁、无锁序反转、无重试 |
| 6 | 测试质量 | 通过 | 41 例逐条映射四批准项：批准项1→`test_r7_force_off_freezes…`（3）+`test_r7_paid_poll_stays_idempotent…`（1）；批准项2→`test_r7_cancel_restock_or_disposition_exemption`（4）+`test_r7_cancel_other_product_states_rollback`（12）+`test_r7_cancel_product_school_mismatch…`（1）；批准项3→`test_r7_takedown_consumes_fresh_locked_identity`（4）；批准项4→`test_r7_complete_product_update_conflict_fixed_message`（4）；不变量→`test_r7_disposition_does_not_relax_authorization`（12）。断言具体非恒真：完整错误体精确比对（`_r7_unavailable` 三键全等）、六表全列快照零写入、事件四元组（名/id/old/最终态）+commit 计数时点、identity map 旧值与 SQL 新值双向核验（"不是仅断言 populate_existing 参数"）。fixture 依赖（`wired_events`/`_verified`/`AdminStub`/`_seed_pending_order`）均基线既有，公共 conftest 未改 |
| 7 | 独立复跑 | 通过 | 1129 passed / 0 skip / exit 0；ruff 全绿；数字与存档一致（见上表） |
| 8 | 变异负控 | 通过 | 4 处覆盖全部四批准项，恰红恰绿（负控 D 同时证明豁免分支存在性、负控 A/B/C 证明三处修复的行为承载），恢复后哈希与工作树核验通过 |
| 9 | 边界 | 通过（如实声明） | 真实 MySQL 修后交错复验不在本审范围；SQLite 不能证明 FOR UPDATE 排他与 RR 交错；通过≠合并授权 |

## 🗂️ 证据归档

暂存目录 `/tmp/b5be-order-review-20261109.587d82/`（因 S2 沙箱限制待迁移）：`full.log`（全树 pytest）、`ruff-all.log`、`scope-audit.txt`（范围核对+SHA256 核验）、`four-files.patch`（与存档同哈希）、`mut-{a,b,c,d}.patch/.log`（四处负控）、`mut-ledger.json`（负控台账与恢复核验）、`manifest.json`（逐文件 source/archive 双 SHA256 + 字节数 + 来源路径；不含 .env/凭据/venv/缓存/数据库正文）。未删除任何既有证据与 /tmp 原件。

## ✍️ 声明

- **换审声明**：本审查者为全新独立实例，未参与 793d877a 修复实现；适用清单全部重跑，非抽点复核。
- **owner 释放**：本审查者对 b5be 树的写入已结束——树内仅新增本报告并单独提交；业务代码/tests/docs 其余/看板零改动，提交后 `git status` 干净，业务代码保持 793d877a。
- **通过 ≠ 合并授权**：独审通过后仍需用户确认才可合入 int5；真实 MySQL 修后交错复验在 int5 授权后进行。
