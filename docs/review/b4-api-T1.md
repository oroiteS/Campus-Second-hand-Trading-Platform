# b4api 契约审查报告 · 任务级 T1

_版本 v1.0 · 2026-10-26 · 审查对象：`feat/api/b4-chat-domain` @ `b93618df`（基线 `main` @ `4eb4385d`）· 审查依据：[04-聊天域](../plan/04-聊天域.md)「契约增量全案」§1–§7 +「⚠️ 决策点与风险」15 项定稿结论 +「🧹 跨批次遗留消化清单」#2/#8_

> **独立性声明**：本审查 agent 未参与 b4api 契约增量任务的开发（未编写、未修改被审提交中的任何文件），与本批次双端（b4be/b4fe）亦无交集；本报告为只读审查产物，唯一写盘为本报告自身。全部判定均给出文件与行号定位及验证证据。

---

## 一、12 项审查清单逐条回执

### 1. 范围核验 —— ✅ 通过

- `git diff 4eb4385d..b93618df --numstat`：`docs/api/CHANGELOG.md +17/−0`、`docs/api/openapi.yaml +590/−16`、`docs/api/websocket-事件.md +171/−40`，合计 **恰三文件 +778/−56**，与上报完全一致。
- `git rev-list 4eb4385d..b93618df --count` = **1**（单提交 `b93618dfa0b1…`）。
- 提交信息逐字核对 = `feat(api): b4 聊天域契约增量（0.5.0 + ws v0.2.0）` ✅。
- `git status --porcelain` = 空（审查前工作区干净）✅。

### 2. 接口逐字段（4 path / 4 operation 对照规格 §3.1）—— ✅ 通过

| 接口 | 行号 | 逐字段核对 |
| --- | --- | --- |
| `GET /conversations` | openapi.yaml:3552-3652 | query `PageParam`/`PageSizeParam` 复用既有 components（L3577-3578）；排序描述「`last_message_at DESC, id DESC` + NULL 空会话恒排最后（`ORDER BY last_message_at IS NULL ASC, last_message_at DESC`）」（L3557-3562）与规格 §3.1 逐字一致；`unread_count` 口径（Redis `chat:conv:{id}:meta` 优先、回源 MySQL `COUNT(read_at IS NULL AND receiver_id = 我)`）L3563-3566；200 → `PaginatedData` allOf + `items: ConversationSummary`（L3586-3600）；错误 401/403/409(9003)/422(9001) ✅ |
| `POST /conversations` | openapi.yaml:3654-3765 | 校验链四步「管理员 9003 → 对端 404/9002（跨校/不存在/管理员/未认证统一防探测）→ 与自己 422/9001（`data.fields.peer_id`）→ `user_a_id < user_b_id` 规范化查 `uk_user_pair`」（L3662-3666）与规格顺序逐字一致；幂等复用「已存在**直接复用返回 200**（FR-CHT-03）」（L3667-3669）；新建冗余 `school_id`（L3669-3670）；200 → `ConversationSummary`，`last_message: null`/`unread_count: 0`（examples `created` 例 L3723-3737）✅ |
| `GET /conversations/{id}/messages` | openapi.yaml:3767-3875 | path 参数 id int64（L3785-3791）+ 分页复用；排序 `created_at DESC, id DESC`（第一页最新，前端反转渲染）L3777-3779；Redis `chat:conv:{id}:recent` 加速为「实现裁量」标注（L3781-3783，与决策点 12/b4be 卡归属一致）；非双方/不存在 404/9002 防探测、无跨校分支（L3775-3776）；200 → `items: ChatMessage`（L3800-3815）✅ |
| `POST /conversations/{id}/read` | openapi.yaml:3877-3973 | body `MarkReadInput`、`requestBody.required: false`（缺省 = 最新，独立断言证实）；行为描述「对方发给我且 `id ≤ last_message_id` 且 `read_at IS NULL` 置 `read_at = now`（**单事务**）→ Redis meta 清零（失败仅日志，MySQL 权威）→ **commit 后** emit `conversation:read`」L3886-3892 与规格 §3.1 逐字一致；200 → `MarkReadData{conversation_id, unread_count: 0, last_read_message_id}`（L3920-3937）✅ |

4 接口 `tags: ['conversations']`、security 继承全局 bearerAuth（脚本断言证实），响应 schema 引用全部正确。

### 3. 管理员 9003 全覆盖（开发上报事项 1 独立复核）—— ✅ 通过

- 证据：4 接口 responses 均含 `'409'` 且 example `code: 9003`——listConversations openapi.yaml:3631-3640（「不能查看会话列表」）、createConversation L3745-3753（「不能发起会话」）、messages L3855-3863（「不能查看聊天记录」）、read L3945-3953（「不能上报已读」）；`message` 语义与 b2/b3「管理员无交易能力」同族（b2 收藏 9003 L2353、b3 决策点 19 ③）。
- 规格依据：§2 表「管理员调用**任何**会话接口 / 管理员握手 / 管理员上传聊天图 → 409/9003」；§3 开头「管理员一律 9003」；联调冒烟清单「管理员 4 接口 / WS 握手 / 上传聊天图 → 9003（三处口径一致）」。
- **独立判定：符合规格，且该裁量（GET 列表/历史类接口也补 409/9003 文档）有 b3 决策点 19 ③ 直接先例**——b3 已裁定「GET 订单两接口补 409/9003 文档」采纳（03-交易域.md:328 行 ③）。本批照此先例执行，**采纳开发上报**。

### 4. §3.0 字段校验对照表逐字段 —— ✅ 通过

| 字段 | 规格 §3.0 | yaml 落点 | 判定 |
| --- | --- | --- | --- |
| `peer_id` | 必填 / 存在、本校、`approved`、非本人 / 跨校/不存在/管理员/未认证对端统一 9002 / int64 | `ConversationCreateInput.required: [peer_id]`（L5004）；description 完整复述四重准入 + 统一 9002 防探测 + int64（L5007-5010） | ✅ 逐字一致 |
| `last_message_id` | 可选 / 会话内已存在消息 id / 缺省 = 最新 / int64 | `MarkReadInput` 无 required（L5106-5113）；description「`id ≤` 本值且未读一并置已读；缺省 = 该会话最新消息 id」（L5111-5113）；接口层 `requestBody.required: false`（L3901） | ✅ 一致 |
| `page`/`page_size` | 既有 PageParam（1 起/默认 20/上限 100） | 两接口均 `$ref PageParam/PageSizeParam`（L3577-3578、L3792-3793）；422 example「每页条数不得超过 100」（L3646-3648） | ✅ 一致 |

WS 侧同源约束（`client_msg_id` ≤64、文本 1–2000、`content_type ∈ ChatContentType`）见第 9 项。

### 5. §1 六项文档级修订逐行 —— ✅ 通过

1. **错误码表 50xx 行**：openapi.yaml:64 由「批次 4 定义（会话/消息）」改为「**无专属码**（批次 4 · v0.5.0）：复用 1004/9001/9002/9003（含各语义括注）」✅；分段说明 L40-44 同步：「已定义 10xx/20xx/30xx/40xx/90xx 五段……；**50xx 聊天域段定性无专属码**……60xx 管理域段已预留」——不再含「50xx 已预留待补全」表述 ✅（规格原文「六段」系笔误，实际五段，开发按意图正确处置）。
2. **tags 段**：L164-165 新增 `conversations`（「会话创建、列表、历史消息与已读上报（批次 4 建立）」）✅。
3. **标签规划行**：L123-127「`uploads`(批次2 新增通用 tag；`image_message` 聊天图用途批次 4 扩展)」「`conversations`(批次4 已建立聊天域部分)」✅。
4. **uploads 兑现**：purpose `enum: [product, image_message]`（L2162，独立断言证实）；description「0.3.0 预留，**批次 4 已兑现**……上传返回的图片 id 即 WS `message:send` 的 `image_id`」（L2145-2149）；409 改 `examples` 双例 `product`/`image_message`（管理员无交易能力，不能上传商品图片/聊天图片，L2190-2210）✅。
5. **Forbidden description**：L4009-4015 语境中立化（「鉴权通过后的准入校验未通过……以各接口 `description` 为准，本共享组件不绑定单一语境」）；`git diff -U3` 逐行核实该 hunk **仅 description 变更**（−1 行 +4 行），content/schema/example 均未动，未触碰任何接口错误矩阵 ✅（遗留 #8 兑现）。
6. **UserSummary**：diff 中无该 schema 变更（仅核对）；description 现含「会话对象」字样（脚本输出证实）✅ 未动，符合「仅核对」。

### 6. schema 名单与结构 —— ✅ 通过

- 6 新增齐备：`ConversationCreateInput`(L5001)、`ChatMessagePreview`(L5014)、`ConversationSummary`(L5043)、`ChatMessage`(L5067)、`MarkReadInput`(L5106)、`MarkReadData`(L5117)。
- required 列表与规格 §4 逐字段比对（脚本断言）：

| schema | yaml required | 规格 §4 | 判定 |
| --- | --- | --- | --- |
| ConversationCreateInput | `[peer_id]` | `[peer_id]` | ✅ |
| ChatMessagePreview | `[message_id, sender_id, content_type, content, created_at]` | 同 | ✅ |
| ConversationSummary | `[id, peer, unread_count, created_at]` | 同 | ✅ |
| ChatMessage | `[id, conversation_id, sender_id, content_type, created_at]` | 同 | ✅ |
| MarkReadInput | 无 required | 无（整体可省略） | ✅ |
| MarkReadData | `[conversation_id, unread_count, last_read_message_id]` | 同 | ✅ |

- `ChatContentType`(L5180) **无 diff 变更**（grep 证实），enum `['text','image']` 沿用 ✅。
- `$ref`+nullable 全部 allOf 包装：全文递归扫描 305 处 `$ref`，**无一处与 nullable 同级**（`image`/`last_message`/`read_at` 均按 allOf 包装或原生 nullable 标量写法）✅（延续 b3 决策点 19 ③ 先例）。

### 7. 引用完整性 —— ✅ 通过

- `yaml.safe_load` 解析通过（Python 3 + pyyaml）。
- 全文档递归收集 `$ref` 共 **305 处**，逐一比对 components 定义，**悬空引用：NONE**。
- `operationId` 新旧合计 **43 个，全部唯一**（dup = []），4 个新 operationId 为 `listConversations`/`createConversation`/`listConversationMessages`/`markConversationRead`。

### 8. example 覆盖与一致性 —— ✅ 通过

- 成功 example：4 接口各 ≥1；`POST /conversations` 200 为 **`reused` + `created` 双例**（L3698-3737），覆盖幂等复用与新建空会话两形态。
- 关键错误 example：`9001` 与自己会话（createConversation 422，`data.fields.peer_id: 不能与自己发起会话`）、`1004`（共享 Forbidden 组件 example `code: 1004`，4 接口均 `$ref` 覆盖）、`9002` 跨校对端（createConversation 404「对方不存在或不可发起会话」）、`9003` 管理员（4 接口 409，见第 3 项）——**至少各一处，齐备**。
- 一致性：自写递归校验脚本（解 `$ref`/`allOf` 合成有效 schema 后逐 example 校验必填、枚举、int、minimum、date-time `\d{4}-…+08:00` 格式），全文件 **111 个 example 全部通过，0 错误**。成功例数据间自洽（会话 501 的 `ChatMessagePreview.message_id: 9003` ↔ messages 例 `id: 9003`；列表例排序 501 有消息在前、502 空会话殿后，符合排序口径）。

### 9. websocket-事件.md v0.2.0 六项定稿逐项 —— ✅ 通过

| 定稿项 | 落点（websocket-事件.md） | 判定 |
| --- | --- | --- |
| ① 事件字段级 schema 全表 | L94-181：C→S 四事件 + `typing`（L129-131）、S→C 五事件全部字段表；总表 L77-86 同步「v0.2.0 已定稿」 | ✅ |
| ② `message:error` 失败语义 | L158-165 载荷 `{code, message, client_msg_id?, conversation_id?}`、码复用 REST 段；L185-190 失败语义节（逐字一致/不落库不推送/无部分成功/WS 不适用 HTTP 状态码） | ✅ |
| ③ 房间模型 | L194-200：房间名 `conv:{id}`、**connect 自动 join 全部会话房间**（L197）、`conversation:join` **幂等 no-op** + 仅双方（L198） | ✅ |
| ④ 图片消息双字段 | L118：上行 `image_id`（content 必须 null）/下行 `content`(null)+`image`(ImageRef)/DB 仅 content 列存 image_id 十进制串（决策点 5 同口径） | ✅ |
| ⑤ 重连 REST 补偿 | L40-44「不做离线汇总推送」+ REST 补偿路径；L29 重连行同步 | ✅ |
| ⑥ 新增 `conversation:read` | L84（总表标注批次 4 新增）、L167-174 字段表、L199 emit 时机、L236 定稿结论（决策点 6） | ✅ |

- **握手校验链五负向码顺序**：L26 总表行与 L31-38 校验链条目均为 `1001/1002/1003 → 2006 → 9003 → 1004`，与规格 §5.1 顺序逐字一致 ✅。
- **`typing` P2 红线**：全文仅 3 处提及（L86 总表「❌ P2 不实现」、L88 说明、L129-131 字段节「双端不得实现或依赖」），**无任何实现性注册描述**；openapi.yaml 全文件 0 处 `typing` ✅。
- **批次 4 定稿清单**：L238-247 六项全部 `~~划线~~` + `▸ 定稿结论 + 落点节标注` ✅；头部版本行 L3 = v0.2.0（批次 4 已定稿，配套 openapi 0.5.0）✅；时序图同步更新为定稿载荷（L204-232）✅。

### 10. 双契约交叉一致性 —— ✅ 通过

- `message:new` 载荷 `{conversation_id, message_id, sender_id, content, content_type, image, created_at}`（L80、L137-145）↔ `ChatMessagePreview`（L5014，差集仅 `conversation_id`）↔ `ChatMessage`（L5067，另有 `id` ↔ `message_id`、`read_at`）——文档 L140/L147 显式标注映射关系，**逐字段对齐无矛盾**。
- 已读三口径互洽：`message:read`（WS，`last_message_id: int64|null`，null = 最新，L124-125）↔ `MarkReadInput`（REST，可选缺省最新）↔ `MarkReadData`（REST 响应 `{conversation_id, unread_count: 0, last_read_message_id}`）↔ `conversation:read`（WS 下行，多 `reader_id`/`read_at`——因推送对象是对端，字段差异是方向性差异而非矛盾，L127 注明双入口同一语义）。
- REST 4 接口 description 与 WS 文档互相引用一致：messages/read 接口注明「离线补偿 REST 路径（服务端不做离线汇总推送）」（openapi.yaml:3783-3784、L3893-3894）↔ WS L42-43；WS 头部「配套 openapi.yaml 0.5.0」↔ openapi version 0.5.0。
- `conversation:join`/`message:send`/`message:read` 载荷与批次计划 §5.2 表（04-聊天域.md L229-237）逐字段一致；亦与 b4fe 任务卡事件常量表（frontend/04-聊天界面.md:35-37）及 ChatWindowPage 行为描述（同文件 L53：UUID `client_msg_id`、`conversation:read` 勾选态、ImageRef.url 渲染）吻合。

### 11. CHANGELOG 0.5.0 —— ✅ 通过

- 条目（CHANGELOG.md:23-38）头部 `[0.5.0] - 2026-10-26 · 批次 4 · both`，含操作人/变更摘要/影响说明三段，影响说明含**双端共同（冻结声明：本版本即 b4 双端开发基线……不得私改）**、前端、后端——与 0.4.0 先例（L40-58）七要素逐项对齐 ✅。
- 含 websocket v0.2.0 独立摘要行（六项定稿逐条列出）✅。
- `git diff` 核实：0.4.0 及更早条目**零改动**（唯一 hunk `@@ -18,6 +18,23 @@` 为头部插入）✅。

### 12. 独立复跑 —— ✅ 通过

- **类型生成**：`pnpm exec openapi-typescript ../.worktree/b4api/docs/api/openapi.yaml -o /tmp/b4api-t1-types.ts` → **exit 0**（openapi-typescript 7.13.0）；产物含 `operations["listConversations"|"createConversation"|"listConversationMessages"|"markConversationRead"]`（L993/1013/1042/1075）与 `ConversationCreateInput`(L1681)/`ChatMessagePreview`(L1694)/`ConversationSummary`(L1711)/`ChatMessage`(L1730)/`MarkReadInput`(L1757)/`MarkReadData`(L1766)，全部新类型名在证。
- **YAML 结构独立抽查（12 项，≥10 达标）**：① `info.version` = 0.5.0；② `openapi` = 3.0.3；③ paths 计 36、conversation 恰 3 path 4 operation；④ 6 新 schema 全 PRESENT；⑤ `ChatContentType.enum` = `['text','image']` 未动；⑥ operationId 43 全唯一；⑦ tags 13 个含 `conversations`；⑧ uploads `purpose.enum` = `[product, image_message]`；⑨ `$ref` 305 处零悬空；⑩ 无裸 `$ref`+nullable 同级；⑪ 4 接口 requestBody required = `(无)/True/(无)/False` 与规格一致；⑫ `yaml.safe_load` 解析通过。
- **typing 红线 grep**：openapi.yaml 0 处；websocket-事件.md 仅 P2 不实现语义 3 处，无实现性注册描述 ✅。

---

## 二、阻断 / 建议汇总表

| 级别 | 编号 | 位置 | 摘要 | 判定依据 |
| --- | --- | --- | --- | --- |
| ❌ 阻断 | — | — | 无 | 12 项全过，未发现契约不符 / 规格偏离 / 结构错误 / 悬空引用 / 范围越界 |
| ⚠️ 建议 | S-1 | openapi.yaml:3562 | `GET /conversations` 排序括号 SQL `ORDER BY last_message_at IS NULL ASC, last_message_at DESC` 未带第三键 `, id DESC`（完整三键口径由前句 `last_message_at DESC, id DESC`（L3558-3560）合并补全） | 与规格 §3.1 原文逐字一致，属规格既有措辞而非开发偏离；语义经两句合并不产生歧义。建议 b4be 实现按 `last_message_at IS NULL ASC, last_message_at DESC, id DESC` 三键完整排序，勿仅凭括号句实现两键；后续契约修订时可顺手把括号句补全 |
| ⚠️ 建议 | S-2 | openapi.yaml:161 | tags 段 uploads description 仍为「b4 聊天图复用扩展」——预留时态表述，本批已兑现 | 规格 §1 表对该行的要求仅为「tags 段新增 conversations」，未授权改 uploads 行，未动属**正确守界**；但兑现后该行措辞已过时。建议归入后续契约修订顺手清账（同 b3 遗留处理模式），不必为它单开批次或 bump 版本 |

---

## 三、对开发 agent 两条上报事项的独立判定

1. **上报事项 1（管理员 9003 全覆盖 4 接口，含 GET）**：**采纳（独立复核通过）**。规格 §2/§3 明文「管理员调用任何会话接口 → 409/9003」「管理员一律 9003」；联调冒烟清单把「管理员 4 接口 / WS 握手 / 上传聊天图 → 9003」列为一组三处口径一致的用例；且 GET 接口补 409/9003 文档有 b3 决策点 19 ③ 裁量采纳的直接先例（b3 即对 GET 订单两接口如此处置）。message 文案与 b2/b3「管理员无交易能力」同族（「管理员无聊天能力，不能……」）。
2. **上报事项 2（websocket v0.2.0 六项定稿全部落入正文与定稿清单）**：**采纳（独立复核通过）**。六项逐项落点见本报告第 9 项回执表，`typing` P2 红线全文核验无违例，头部版本行与 CHANGELOG 同步登记。

---

## 四、结论

**零阻断 · 2 建议（S-1/S-2 均为措辞级，不要求本批返工）。**

b93618df 与规格「契约增量全案」§1–§7 及 15 项定稿决策点逐条相符：范围恰三文件单提交、4 接口逐字段合规、6 schema required 零漂移、305 处 `$ref` 零悬空、111 个 example 与 schema 全量自洽、双契约交叉一致、`typing` P2 红线干净、类型生成可复现。**本报告零阻断，可按流程汇报用户（G1）。** 建议两项移交主 agent 记录，供后续契约修订顺手清账。

---

## 五、聚焦复审 R2（S-1/S-2 建议修复 · 追加于 2026-10-26）

_审查对象：修复提交 `b2cac9ca`（`fix(api): b4api T1 建议修复（S-1 排序三键补全 + S-2 uploads tag 时态兑现）`，父提交 `c87f81d4` 即本报告 T1 提交）· 聚焦理由：两处措辞级微改、无行为语义，T1 全量重跑于同日完成，本次仅做定点核验 + 全量快检（引用/operationId/类型生成）。_

### R2-1 范围核验 —— ✅ 通过

- 修复提交本身（`git show b2cac9ca --numstat`，父 `c87f81d4`）：**恰两文件 +4/−2**——`docs/api/openapi.yaml +2/−2`、`docs/api/CHANGELOG.md +2/−0`，与上报一致。
- 口径澄清：`b93618df..b2cac9ca` 区间 numstat 多出 `docs/review/b4-api-T1.md +140`，系区间内含本报告的 T1 提交 `c87f81d4`（审查链正常组成），**非修复提交越界**；websocket-事件.md 在区间内逐提交核验**零触碰**（`git diff b93618df..b2cac9ca -- "docs/api/websocket-事件.md"` 空输出）；批次计划 `docs/plan/04-聊天域.md` 同样零触碰。
- 未 rebase/amend：`git merge-base --is-ancestor b93618df b2cac9ca` 成立，`b93618df` tree hash 未变（`dfedc1111fe7…`），工作区干净。

### R2-2 [S-1] 排序括号注三键补全 —— ✅ 通过

- openapi.yaml:3562 现为完整三键：`（ORDER BY last_message_at IS NULL ASC, last_message_at DESC, id DESC）`（diff 单 hunk 单行，`@@ -3559,7 +3559,7 @@`，行号未漂移）。
- 前句「按 `last_message_at DESC, id DESC` 排序」与 `unread_count` 行为描述零改动（diff 上下文逐行核实，sed L3555-3564 在证）；YAML 断言脚本证实 description 含三键串。

### R2-3 [S-2] uploads tag 时态兑现 —— ✅ 通过

- openapi.yaml:161 现为「通用图片上传（商品图用途批次 2 建立；聊天图用途批次 4 扩展）」——已兑现时态，无「b4 聊天图复用」预留字样（YAML 断言在证）。
- 与同段时态风格一致：orders 行「（批次 3 建立）」、conversations 行「（批次 4 建立）」（L162-165）；与 `POST /uploads` description「0.3.0 预留，批次 4 已兑现」表述无矛盾；未引入新用途/新承诺（purpose enum 仍 `[product, image_message]`，diff 未触）。

### R2-4 CHANGELOG 恰补两行 —— ✅ 通过

- L30/L31 恰两行，分别标注「T1 建议 S-1，用户裁定返工」「T1 建议 S-2，用户裁定本批顺手修」，内容与实际 diff 逐字对应。
- 版本不 bump：`info.version` 仍 0.5.0（L14，diff 0 处 version 变更），条目头仍 `[0.5.0] - 2026-10-26 · 批次 4 · both`；hunk `@@ -27,6 +27,8 @@` 落在 0.5.0 条目内，**0.4.0 及更早条目零触碰**。

### R2-5 复跑 —— ✅ 通过

- `python3 yaml.safe_load` 解析通过，version 0.5.0；快检 operationId 43 全唯一。
- 主仓 `pnpm exec openapi-typescript ../.worktree/b4api/docs/api/openapi.yaml -o /tmp/b4api-t1-r2-types.ts` → **exit 0**（7.13.0），产物含全部新类型名。

### R2 独立表态：修复后契约与批次计划 §3.1 的字面偏差

开发备注属实：批次计划 §3.1（04-聊天域.md:133）括号注本身即两键 `（ORDER BY last_message_at IS NULL ASC, last_message_at DESC）`，完整三键在同句前半「按 `last_message_at DESC`、`id DESC` 排序」。**我的判定：本修复属「规格措辞收严」，偏差可接受，且不需要主 agent 修订批次计划原文（可选加一行勘误注记）。** 理由：① 计划原文同句前半已含第三键口径，括号注只是该句的 SQL 示意——契约修复是把同句既有口径显式并入括号注，语义零变化，且使契约单句自洽（T1 的 S-1 正是指出照抄会带来两处皆不完整的实现歧义风险）；② 计划「并发要点」明定**冻结后的契约是双端唯一事实源**，计划文档是编写期工件，冻结版契约的措辞收严不构成契约-规格冲突；③ 流程合法：用户裁定 + CHANGELOG 双行留痕 + T1/R2 双审留痕，可追溯。若主 agent 愿意消除字面差异，建议以看板/计划文档**一行勘误注记**（「§3.1 括号注两键系省写，完整三键以 0.5.0 契约 L3562 为准，见 b2cac9ca」）替代修订原文——成本更低且不重开已定稿文档；不加亦可，R2 本节即留痕。

### R2 结论

**零阻断 · 0 新建议。** S-1/S-2 修复与上报完全一致、范围恰两文件 +4/−2、CHANGELOG 留痕合规、复跑全绿；R2 后本报告累计结论不变：**零阻断，可汇报用户（G1）**。
