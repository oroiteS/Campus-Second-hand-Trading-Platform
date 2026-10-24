# b3api 契约审查报告 · 任务级第 1 轮（T1）

_审查 agent：独立实例（与开发不同源，全程只读）· 2026-10-24 · 对象：`feat/api/b3-order-domain` @ `270120f4` 对照 `main`（worktree `.worktree/b3api`）· 规格：[03-交易域](../plan/03-交易域.md)「契约增量全案」+ 决策点 19 裁定口径 · **总判定：零阻断（0 阻断 / 1 建议），建议通过**_

---

## ① 总判定

**零阻断（0 阻断 / 1 建议）——建议通过。**

## ② 12 条清单逐条回执

| # | 清单项 | 判定 | 定位与依据 |
|---|--------|------|-----------|
| 1 | 越界核验 | ✅ | diff 恰两文件：`openapi.yaml` +1538/−12、`CHANGELOG.md` +16（`git diff main...HEAD --stat` 复跑一致）。`info.version: 0.4.0`（openapi.yaml:11）。全部 11 个 hunk 逐一对账：既有 users 4 接口与 b1 `UserProfile` schema（openapi.yaml:4022 起，位于 schemas 新增 hunk 之前）零改动；b2 商品 14 接口仅 `GET /products/{id}` description 有改动，且为规格 §1 表第 5 行明确要求的修订，非越界；12 行删除行全部对应规格 §1 六项修订 + 版本号，无夹带 |
| 2 | 接口一致性 | ✅ | 10 新 path 全部在位且方法/路径一致（脚本枚举 33 paths 复核）：8 个订单接口 description 均含 verified 学生标注与「管理员触发一律 409/9003」语义（程序化校验 8/8 ✓）；主页两接口 verified（学生或管理员均可查看）；请求体 `OrderCreateInput`/`PayIntentInput(required:false)`/`ReviewCreateInput(required:true)`；响应 data 依次 `OrderDetail`/`PaginatedData(OrderSummary[])`/`OrderDetail`/`PayIntentData`/`PayStatusData`/`OrderDetail`/`OrderDetail`/`ReviewItem`/`UserPublicProfile`/`PaginatedData(ReviewItem[])`；分页仅列表两接口挂 `PageParam`/`PageSizeParam`（default 20/max 100）；错误响应清单与 §2 复用矩阵逐接口一致 |
| 3 | 字段校验对照表 | ✅ | `deal_place` maxLength 50、`buyer_remark` maxLength 200（openapi.yaml:4252 起）；评价 `content` maxLength 500、`rating` minimum 1/maximum 5（4417 起）；`amount` multipleOf 0.01（OrderSummary/PayIntentData）；`channel` enum wechat/alipay + `default: wechat`（4359 起）；`role` enum bought/sold + `required:false` + `default: bought`（决策点 19 裁量）；`qr_content` 固定文案两处逐字一致（schema example openapi.yaml:4389 与 pay-intent 接口 example :2810，程序化比对 `==` True） |
| 4 | 错误码 | ✅ | 40xx 段仅 4001 且 HTTP 409（openapi.yaml:62）；9003 行补注「交易域状态冲突主要复用本码」（:67）；info.description 分段说明同步为五段并标注「40xx 交易域段为批次 3 · v0.4.0 新增」（:40-42）；全部新接口错误响应 $ref 复用 `ErrorEnvelope`/`Unauthorized`/`Forbidden` 既有组件（程序化统计 401/403 引用 20 处） |
| 5 | schemas | ✅ | 名单 14 个全部在位（脚本核验 OK）：`OrderStatus`(:4593) enum `[pending_payment,paid,completed,cancelled,closed]`、`PaymentStatus`(:4601) enum `[pending,paid,refunded]` 与规格一致；`UserPublicProfile`(:4503) 与规格 §4 逐字段一致（required 六字段、avatar allOf+nullable、credit_score multipleOf 0.01+nullable、review_stats $ref、on_sale_count min 0）；`OrderDetail`(:4305) 为 allOf(OrderSummary+扩展) 且扩展 required=[timeline]；`ReviewStats.distribution` 键 "1"–"5"（:4469）；`OrderStatusLogItem.from_status` allOf 包装+nullable（:4538） |
| 6 | $ref 完整性 | ✅ | 独立复跑：文本级 264 / 结构级 264 / 去重目标 52 / **悬空 0**（与开发自报 264 一致但系独立取证）；`$ref`+nullable 兄弟同级违规 **0** 处，allOf([$ref])+nullable 合法包装 12 处（OpenAPI 3.0 合法性通过） |
| 7 | 文档级修订 | ✅ | §1 表 6 行逐行落实：40xx 行(:62)、9003 补注(:67)、orders tag(:160-161，描述含规格一句话)、标签规划行(:124「批次3 已建立交易域部分」)、`UserSummary.credit_score` 投产说明(:3842-3848，与规格文案逐字一致)、products 可见性括注(:1530-1531「以订单为准…sold 仍不可见」)、favorites 备案(:2013-2014「置灰不可点（遗留 C-W-2 缓解备案）」) |
| 8 | example 合规性 | ✅ | 10 个新接口 200 成功 example 全覆盖（单数 `example` 关键字，OpenAPI 3.0 合法）；程序化 example↔schema 一致性校验（required 集合/类型/枚举递归比对）**0 错误**；关键错误码覆盖：9001×10、1004（Forbidden 共享组件，全体新接口 $ref 引用）、3001×7、9003×22、4001×1（review 接口 window_expired）、9002×11，全部 ≥1 |
| 9 | operationId 与 tags | ✅ | 39 个 operationId 程序化查重 0 重复；8 个订单操作 tag=orders、`/users/{id}` 两接口 tag=users；`/users/me` 系列与 `/users/{id}` 并存（脚本枚举确认），`/users/{id}` description 亦载明路由登记注意（me 先注册 + int converter） |
| 10 | CHANGELOG | ✅ | 0.4.0 条目（CHANGELOG.md:21-33）符合头部模板三要素（操作人/变更摘要/影响说明）；日期 2026-10-24；内容覆盖规格 §5 全部要点；`UserPublicProfile` 命名缘由与两枚举沿用 0.1.0 如实记载（:27）；冻结声明在位（:31「契约冻结为 0.4.0」）；影响端 both 与双端适配说明齐备 |
| 11 | 独立复跑 | ✅ | ① YAML 解析：`campus_backend/.venv/bin/python -c "...yaml.safe_load...json.dumps..."` → `YAML_OK openapi=3.0.3 version=0.4.0`；② TS 生成：`campus_frontend && pnpm exec openapi-typescript .worktree/b3api/docs/api/openapi.yaml -o /tmp/b3-review-types.ts` → openapi-typescript 7.13.0 exit 0（40.8ms），产物 L1532 `UserPublicProfile`、L1403 `OrderDetail`、L1439 `PayIntentData`、L1513 `ReviewStats` 均在 |
| 12 | 裁定复核 | ✅ 成立 | ① `UserProfile` 确被 **5 处** `$ref` 占用（:302/556/617/739/4094），改名破坏面属实；② `git show main:docs/api/openapi.yaml` 实测两枚举值域与规格 §4 完全一致，且 HEAD 侧 diff 对两 schema **零改动**（沿用而非重写）；③ 五项裁量逐一落实并验证合理：GET 订单两接口 409/9003 文档+example 在位、role required:false+default、`OrderSummary.product` allOf+nullable（deleted→null 行为兑现）、$ref+nullable 全部 allOf 包装（12 处 0 违规）、pay-intent requestBody `required: false`。**三项裁定均成立** |

## ③ 阻断/建议明细

**阻断：无。**

**建议（1 条，不影响通过）：**

- ⚠️ 共享组件 `Forbidden` 的 description 为「未通过校园认证或无管理员权限（code 1004 / 1005）」（openapi.yaml components.responses 段），交易域 8 接口 403 均直接 $ref 它；而交易域语境下管理员触发实际走 409/9003（各接口 description 已明确），组件文案的「无管理员权限」在交易域页面渲染时略有歧义。属 0.1.0 既有共享文案，规格 §1 未要求修订，本批无需处置——仅登记备知，若后续批次有文档级清账机会可一并斟酌。

## ④ 独立复跑证据（关键命令与输出摘要）

1. `git diff main...feat/api/b3-order-domain --stat` → 2 files changed, 1554 insertions(+), 12 deletions(-)（openapi.yaml 1550=+1538/−12，CHANGELOG.md +16）
2. `campus_backend/.venv/bin/python -c "import yaml,json;json.dumps(yaml.safe_load(open('.worktree/b3api/docs/api/openapi.yaml')))"` → `YAML_OK openapi=3.0.3 version=0.4.0`
3. $ref 脚本：文本级 264 = 结构级 264，悬空 0；allOf 包装 12 处、$ref+nullable 违规 0
4. example↔schema 一致性递归校验（required/类型/枚举）：10 接口 0 错误；qr_content 两处 `==` True
5. `git show main:docs/api/openapi.yaml | grep -A8 "OrderStatus:\|PaymentStatus:"` → enum 值域与规格一致且 HEAD diff 零改动
6. `grep -c "schemas/UserProfile'"` → 5 处引用（裁定 ① 证据）
7. `pnpm exec openapi-typescript` → 7.13.0，exit 0，关键类型在产物 /tmp/b3-review-types.ts

**结论：`feat/api/b3-order-domain` @ 270120f4 契约增量与规格全案（含决策点 19 裁定口径）完全相符，零阻断，建议冻结 0.4.0 为 b3 双端开发基线。**
