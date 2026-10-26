# 校园二手交易平台 · WebSocket 事件契约

_版本 v0.2.0（批次 0：连接规范与事件总表；**批次 4 已定稿**：事件字段级 schema、失败语义与房间模型）· 基线：[需求分析](../需求分析.md) v1.1 · 配套：[openapi.yaml](openapi.yaml) 0.5.0 · [CHANGELOG](CHANGELOG.md)_

---

## 📋 文档定位

OpenAPI 无法表达 WebSocket 语义，Socket.IO 事件契约单独成文（见[项目规范](../plan/00-项目规范.md)「API 契约规范」）。本文与 `openapi.yaml` 同为前后端并行开发的唯一事实源，修改规则相同：开发 agent 不得直接改文，修订走 `feat/api/b<批次>-<主题>` 分支 + 审查，并登记 CHANGELOG。

**批次 0 固定**：连接与鉴权方式、事件命名规范、错误语义、重连约定、事件总表。
**批次 4 已定稿（本版 v0.2.0）**：各事件字段级 schema（类型/必填/约束）、失败回执 `message:error` 完整格式、房间模型（connect 自动 join）、图片消息双字段、已读同步事件 `conversation:read`（新增）、重连 REST 补偿——双端实现以本版为唯一事实源。

聊天功能自批次 4 落地（`flask-socketio` ↔ `socket.io-client` 4.x）；此前批次的前端不得依赖本文任何 `C → S` 事件。

---

## 🔌 连接规范

| 项 | 约定 |
| --- | --- |
| 端点 | 同源 `/socket.io`（开发期由 Vite 代理转发至后端，与 `/api` 代理同规则；代理需 `ws: true` 支持 WebSocket 升级） |
| 命名空间 | 默认命名空间 `/`，不使用自定义 namespace |
| 传输 | Socket.IO 默认（`websocket` 优先，`polling` 兜底升级） |
| 握手鉴权 | `io(url, { auth: { token: "<JWT>" } })`；令牌与 REST 接口同一套签发（批次 1） |
| 鉴权失败 | 服务端拒绝连接，客户端收到 `connect_error`，载荷 `{ code, message }`——WS 不适用 HTTP 状态码，仅携带业务码；负向码复用 REST 错误码：`1001` / `1002` / `1003`（令牌缺失或无效 / 已过期 / 已注销）、`2006`（账号已被封禁）、`9003`（管理员无聊天能力）、`1004`（未通过校园认证），判定顺序见下方校验链 |
| 心跳 | Socket.IO 内置 ping/pong；应用层不另发心跳事件 |
| 在线状态 | 服务端以 Redis 在线键 `chat:online:{user_id}`（`SET … "1" EX 60`）维护：连接级后台任务每 45 秒 `EXPIRE` 续期，`disconnect` 时 `DEL`，键过期即离线；对端经 `presence:update` 感知（或前端对在线标记超时判定）；契约层面前端不自行维护在线表 |
| 断线重连 | 客户端 `reconnection: true`（默认退避 1s → 10s）；重连成功后服务端**重新执行完整握手校验链 + 重新自动 join**（见「房间模型」）；离线期间漏收消息一律经 REST 补偿（见下文） |

### 握手校验链（v0.2.0 定稿，顺序判定）

连接建立时服务端按以下顺序校验，任一步失败即拒绝连接（客户端收到 `connect_error`，载荷 `{ code, message }`）：

1. **JWT 有效**：无效 / 过期 / 已注销（`jti` 黑名单）→ `code: 1001` / `1002` / `1003`；
2. **账号状态 `users.status = active`**：封禁账号 → `code: 2006`；
3. **角色 `role = student`**：管理员无聊天能力 → `code: 9003`（与 REST 会话接口「管理员一律 9003」同族口径）；
4. **认证状态 `auth_status = approved`**：未通过校园认证 → `code: 1004`（AC-02 最硬准入线，聊天与商品域同口径，不存在「已登录未认证可用」的中间态）。

### 断线重连与离线补偿（v0.2.0 定稿）

- 服务端**不做离线汇总推送**（不缓存离线消息队列、无「离线未读汇总」事件）；
- 重连成功后前端以 REST 补偿拉齐状态：`GET /api/conversations/{id}/messages` 补拉各会话历史 + `GET /api/conversations` 刷新会话列表与未读数；
- `client_msg_id` 去重标识（见 `message:send`）仅保证单条消息的 ack / error 对账，不提供离线重放。

握手最小示例（前端）：

```ts
const socket = io('/', {
  auth: { token: authStore.token },
  reconnection: true,
  reconnectionDelay: 1000,
  reconnectionDelayMax: 10_000,
});
socket.on('connect_error', (err) => {
  // err.data 形如 { code: 1004, message: '请先完成校园认证' }
});
```

---

## 📛 事件命名规范

- 命名 `<域>:<动作>`，全小写，单词间下划线；与需求分析事件表一致，新增事件不得与之冲突（批次 4 新增的 `conversation:read` 遵循此规则）。
- 方向约定：`C → S` 为请求/上报类，`S → C` 为推送/回执类；服务端不发起 `C → S` 命名的事件。
- 需要确认的 `C → S` 事件，服务端以对应回执事件应答（`message:send` → `message:ack`）；校验失败以 `message:error` 回执（v0.2.0 定稿，见「失败语义」）。
- 载荷一律为 JSON 对象（非数组、非原始类型），字段名 snake_case，与 REST 契约同风格。

---

## 🧾 事件总表

基线来自需求分析「接口契约」章节；**载荷为 v0.2.0 定稿**，字段级 schema 见下节。

| 方向 | 事件 | 载荷（定稿） | 状态 |
| --- | --- | --- | --- |
| C → S | `connect`（握手内置） | `auth: { token }` | v0.2.0 已定稿 |
| C → S | `conversation:join` | `{ conversation_id }` | v0.2.0 已定稿（幂等 no-op） |
| C → S | `message:send` | `client_msg_id`、`conversation_id`、`content`、`content_type`、`image_id` | v0.2.0 已定稿 |
| S → C | `message:new` | `conversation_id`、`message_id`、`sender_id`、`content`、`content_type`、`image`、`created_at` | v0.2.0 已定稿 |
| S → C | `message:ack` | `client_msg_id`、`message_id`、`conversation_id`、`created_at` | v0.2.0 已定稿 |
| S → C | `message:error` | `code`、`message`、`client_msg_id?`、`conversation_id?` | v0.2.0 已定稿（失败回执） |
| C → S | `message:read` | `conversation_id`、`last_message_id`（null = 最新） | v0.2.0 已定稿 |
| S → C | `conversation:read` | `conversation_id`、`reader_id`、`last_read_message_id`、`read_at` | v0.2.0 已定稿（**批次 4 新增事件**） |
| S → C | `presence:update` | `user_id`、`online` | v0.2.0 已定稿 |
| C → S | `typing` | `conversation_id` | ❌ **P2 不实现**（FR-CHT-08），仅预留命名 |

关于 `typing`：需求基线明确 P2 本期不实现、功能点从界面移除。任何一端不得实现或依赖该事件；预留命名仅为避免未来复用相近名称造成歧义。

会话与消息的业务约束（REST 侧配套）：会话为用户对维度（`user_a_id < user_b_id` 唯一），同一对用户全局一条会话线；历史消息分页经 `GET /api/conversations/{id}/messages` 拉取（批次 4 已落地），断线期间漏收的消息以该 REST 接口补偿，不依赖 WebSocket 重放。

---

## 📐 事件字段级 schema（v0.2.0 定稿）

`int64` 为 JSON number（与 REST 同口径）；`?` 后缀表示可选字段；`ImageRef` 即 REST 契约 `components/schemas/ImageRef`（`{ id, url }`，`url` 经图片 Cookie 通道 `<img>` 直接可渲染）。

### C → S

#### `conversation:join`

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `conversation_id` | int64 | ✅ | 会话 id；仅会话双方可进房，失败 emit `message:error`（code 9002）；重复 join 幂等无害（见「房间模型」） |

#### `message:send`

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `client_msg_id` | string（≤64 字符） | ✅ | 客户端生成的去重标识（推荐 UUID）；`message:ack` / `message:error` 原样回带，用于本地对账 |
| `conversation_id` | int64 | ✅ | 目标会话 id；须为会话双方，否则 `message:error`（code 9002） |
| `content_type` | `"text"` \| `"image"` | ✅ | 消息类型（REST `ChatContentType` 枚举，0.1.0 沿用） |
| `content` | string \| null | 条件 | `content_type=text` 时**必填，1–2000 字符**；`=image` 时**必须为 null** |
| `image_id` | int64 \| null | 条件 | `content_type=image` 时**必填**：本人 `purpose=image_message` 上传（`POST /api/uploads`）返回的图片 id；`=text` 时须为 null |

校验失败 → `message:error`（code 9001 / 9002 / 9003），**不落库、不推送对端**。

> 🖼 **图片消息载荷定稿**：WS 与 REST 统一 `content` + `image` 双字段——上行只带 `image_id`（`content` 必须为 null），下行 `content` 为 `null`、`image` 携带 `ImageRef`（`<img>` 经图片 Cookie 通道直接渲染）。DB 沿 ER 图仅 `content` 一列，图片消息存 `image_id` 十进制字符串，服务端序列化时组装 `ImageRef`（与 b3「与 ER 图一致，不增冗余列」先例同口径）。

#### `message:read`

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `conversation_id` | int64 | ✅ | 会话 id；仅会话双方 |
| `last_message_id` | int64 \| null | ✅ | 已读截止消息 id；**null = 该会话最新消息**。服务端把「对方发给我」且 `id ≤ last_message_id` 且未读的消息置已读（与 REST `POST /api/conversations/{id}/read` 同语义，单事务） |

> `message:read`（WS）与 `POST /api/conversations/{id}/read`（REST）为同一已读语义的两个入口，前端进入会话窗口用其一即可；处理完成后均向会话房间 emit `conversation:read`。

#### `typing`

❌ P2 不实现：双端不得实现或依赖；基线载荷 `conversation_id` 仅为命名预留记录。

### S → C

#### `message:new`（推送给会话房间内对端）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `conversation_id` | int64 | 所属会话 |
| `message_id` | int64 | 服务端落库后的消息 id（对应 REST `ChatMessage.id` / `ChatMessagePreview.message_id`） |
| `sender_id` | int64 | 发送者用户 id |
| `content_type` | `"text"` \| `"image"` | 消息类型 |
| `content` | string \| null | 文本消息为原文（1–2000 字符）；图片消息为 null |
| `image` | ImageRef \| null | 图片消息为图片引用（Cookie 通道可渲染）；文本消息为 null |
| `created_at` | date-time | 服务端落库时间（ISO 8601，+08:00） |

> 字段与 REST `ChatMessagePreview` / `ChatMessage` **逐一对齐**（`message_id` ↔ `id`，其余同名同义）；前端可同一套渲染逻辑复用于实时消息与历史消息。

#### `message:ack`（仅回发给发送者本人）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `client_msg_id` | string | 原样回带 |
| `message_id` | int64 | 服务端落库后的消息 id |
| `conversation_id` | int64 | 所属会话 |
| `created_at` | date-time | 服务端落库时间（ISO 8601，+08:00） |

#### `message:error`（失败回执，仅发给触发者本人）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `code` | int | 业务错误码，**复用 REST 错误码**：`9002` 非会话双方 / 会话不存在、`9001` 字段校验（含消息体校验）、`9003` 管理员；语义见 `openapi.yaml` 错误码表 |
| `message` | string | 面向用户的中文提示（与 REST 同码同文案口径） |
| `client_msg_id` | string（可选） | `message:send` 失败时原样回带，用于定位是哪一条消息失败 |
| `conversation_id` | int64（可选） | 可定位会话时携带 |

#### `conversation:read`（批次 4 新增；推送给会话房间内对端）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `conversation_id` | int64 | 所属会话 |
| `reader_id` | int64 | 执行已读上报的用户 id（即消息接收方） |
| `last_read_message_id` | int64 | 已读截止消息 id；对端把 `message_id ≤ last_read_message_id` 且**自己发送**的消息渲染为已读 |
| `read_at` | date-time | 上报时间（ISO 8601，+08:00） |

#### `presence:update`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `user_id` | int64 | 状态变化用户 id |
| `online` | boolean | 上线 true / 离线 false；推送范围 = 该用户**全部会话房间**（connect / disconnect 各一次；在线键过期即离线，对端亦可前端超时判定） |

---

## ❗ 失败语义（v0.2.0 定稿）

- 任何 `C → S` 事件校验失败，服务端向**发送者本人** emit `message:error`，`code` / `message` 与 REST 错误矩阵**逐字一致**（`9002` 非会话双方 / 会话不存在、`9001` 字段校验、`9003` 管理员）；
- `message:send` 校验失败**不落库、不推送对端**；`conversation:join` 校验失败不进房；
- WS 事件**不存在部分成功**：MySQL 落库成功后才更新 Redis 缓存与 emit；Redis 失败降级仅日志（消息已持久化，MySQL 权威）；
- HTTP 状态码不适用于 WS：`message:error` 与 `connect_error` 载荷仅携带 `code` + `message`（及可选定位字段）。

---

## 🚪 房间模型（v0.2.0 定稿）

- 房间名 `conv:{conversation_id}`（Socket.IO room，默认命名空间内，会话 id 即数据库会话 id）；
- **connect 成功时服务端自动把该连接 join 其全部会话房间**（一次查询）——前端任意页面可实时收 `message:new` / `conversation:read` / `presence:update`（会话列表角标实时性依赖此设计）；
- `conversation:join` 事件保留且**幂等 no-op**：重复 join / 重复连接 join 同房均无害；权限校验仅会话双方，失败 emit `message:error`（code 9002）；
- 未读数清零通知：`message:read` 处理完成后向**会话房间**（即对端）emit `conversation:read`，对端把 `message_id ≤ last_read_message_id` 且自己发送的消息标为已读；
- `presence:update` 推送范围 = 该用户全部会话房间（connect / disconnect 各一次）。

---

## 🔄 连接与收发时序（v0.2.0 定稿载荷）

```mermaid
sequenceDiagram
    accTitle: WebSocket 连接与消息收发定稿时序（v0.2.0）
    accDescr: 客户端握手携带 JWT 经四步校验链接入并自动加入全部会话房间，随后演示文本消息发送、对端实时推送、发送回执与已读上报经 conversation:read 同步对端的完整链路。

    participant C as 💬 发送方客户端
    participant W as 🌐 Socket.IO 服务
    participant P as 👤 对端客户端
    participant D as 💾 MySQL
    participant R as ⚡ Redis

    C->>W: connect（auth: { token }）
    W->>W: 四步握手校验链（JWT → active → student → approved）
    W-->>C: connect 确认（失败 → connect_error { code, message }）
    W->>R: SET chat:online:{user_id} "1" EX 60（每 45 秒 EXPIRE 续期）
    W->>W: 自动 join 该用户全部会话房间
    W-->>P: presence:update（user_id, online = true）
    C->>W: message:send（client_msg_id, conversation_id, content, content_type, image_id）
    W->>W: 校验失败 → message:error { code, message, client_msg_id }（不落库、不推送）
    W->>D: 消息落库 MySQL
    W->>R: 更新 recent / meta 缓存（失败仅日志，MySQL 权威）
    W-->>P: message:new（conversation_id, message_id, sender_id, content, content_type, image, created_at）
    W-->>C: message:ack（client_msg_id, message_id, conversation_id, created_at）
    P->>W: message:read（conversation_id, last_message_id）
    W->>D: read_at 批量落库（单事务）+ meta 未读清零
    W-->>C: conversation:read（conversation_id, reader_id, last_read_message_id, read_at）
```

> 上图中 `D`（MySQL）与 `R`（Redis）为服务端内部依赖，仅用于说明持久化与缓存归属，不属于事件契约。

---

## 📐 批次 4 定稿清单（v0.2.0 已全部定稿）

以下事项已在 v0.2.0 敲定；保留本清单作历史记录（~~划线~~为原始待定问题，▸ 后为定稿结论与落点）：

1. ~~各事件字段级 schema：类型、必填、约束（如文本长度上限）、示例与反例。~~ ▸ 已定稿：见「事件字段级 schema」节——文本 `content` 1–2000 字符、`client_msg_id` UUID ≤64 字符、`image_id` 仅 image 态必填等。
2. ~~失败回执：`message:error`（拟名）的载荷格式与错误码取值（复用 REST 错误码段）。~~ ▸ 已定稿：拟名转正 `message:error`，载荷 `{ code, message, client_msg_id?, conversation_id? }`，码与 REST 错误矩阵逐字一致；见「失败语义」节。
3. ~~房间模型：`conversation:join` 的权限校验（仅会话双方）、重复 join 的幂等语义。~~ ▸ 已定稿：connect 自动 join 该用户全部会话房间；`conversation:join` 保留且幂等 no-op；权限校验仅会话双方（失败 `message:error` 9002）；见「房间模型」节。
4. ~~未读数同步：`message:read` 后对端与本人的通知事件形态。~~ ▸ 已定稿：**新增 S→C `conversation:read` 事件**（对端已读态渲染；需求事件表无对应事件，按 `<域>:<动作>` 命名补全）；本人侧以 REST `POST /api/conversations/{id}/read` 响应体 `{ unread_count: 0, … }` 确认。
5. ~~图片消息：`content_type = image` 时 `content` 携带 `ImageRef`（REST 契约已定义）还是 image_id。~~ ▸ 已定稿：双字段——上行 `message:send` 传 `image_id`（`content` 必须为 null），下行 `message:new` 与 REST 统一 `content`(null) + `image`(ImageRef)；DB 仅 `content` 一列存 `image_id` 十进制字符串，序列化组装 `ImageRef`；见「图片消息载荷定稿」。
6. ~~重连后状态恢复：是否需要服务端推送离线期间的未读汇总。~~ ▸ 已定稿：**不做离线汇总推送**，一律 REST 补偿——`GET /api/conversations/{id}/messages` 拉历史 + `GET /api/conversations` 刷新未读数；见「断线重连与离线补偿」节。

---

## 🔄 变更规则

- 与 `openapi.yaml` 同步演进：任何修订走 `feat/api/b<批次>-<主题>` 分支 + 审查循环，合并后在 [CHANGELOG](CHANGELOG.md) 登记（版本、日期、批次、影响端、摘要）。
- 前端 `socket.io-client` 封装位于 `src/api/`（与 REST 客户端同层），事件名以本文为源，不得硬编码散落各组件。
