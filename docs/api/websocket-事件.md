# 校园二手交易平台 · WebSocket 事件契约

_版本 v0.3.0（批次 5）· 基线：[需求分析](../需求分析.md) v1.5 · 配套：[openapi.yaml](openapi.yaml) 0.6.0 · [CHANGELOG](CHANGELOG.md)_

## 文档定位

Socket.IO 事件契约与 OpenAPI 同为契约源。修订须走独立契约任务及审查；本版沿用 v0.2.0 事件名和载荷，增加会话状态、逐 SID 投递和在线状态口径。聊天使用 Flask-SocketIO 与 socket.io-client 4.x；`typing` 是 P2 预留，不实现。

## 连接与鉴权

- 同源 `/socket.io`，默认 namespace `/`，websocket 优先、polling 兜底；客户端使用 `io('/', {auth: {token: '<JWT>'}})`，不得在 URL 放令牌。
- 按顺序短路：① JWT 无效/缺失 `1001`、过期 `1002`、已注销或 jti 黑名单 `1003`；② 同一次用户行当前读检查 `status=active`，否则 `2006`；③ 比较 JWT `tv` 与该行 `token_version`，不一致 `1003`；④ `role=student`，否则 `9003`；⑤ `auth_status=approved`，否则 `1004`。必须先 status 后 tv；封禁事务递增 tv，若反序则 2006 不可达。已登记黑名单 jti 仍在 status 前以 1003 拦截；Redis 未命中或故障时 status 后 tv 的检查仍生效。
- 失败以 `connect_error` 发送 `{code, message}`，不使用 HTTP 状态码。例：被封禁未命中黑名单 `{code:2006,message:'账号已被封禁'}`；黑名单或 tv 失效 `{code:1003,message:'登录已注销，请重新登录'}`；本人未认证为 `1004`。同一令牌相同失效原因 REST/WS 同码。
- Socket.IO 内置心跳；重连重新完整握手并对每个会话重新授权。服务端不推离线汇总，客户端以 `GET /api/conversations/{id}/messages` 和 `GET /api/conversations` 补偿历史、列表及未读。重连不保证收到在线状态快照；静默 join 不是 ACK。
- 对允许自动重连的断线，推荐 `reconnection: true`、`reconnectionDelay: 1000`、`reconnectionDelayMax: 10000`（退避从 1 秒至最多 10 秒）；身份或认证不允许时不得盲目重连。
- 服务端主动断开 `io server disconnect` 不自动重连：暂停聊天并以 `GET /api/users/me` 权威探测。`401/1003` 按令牌失效处理；`403/2006` 按封禁处理；200 且未认证时以完整 profile 更新持久状态并引导认证、保持断开；200 且账号正常、角色为 student、已认证才受控重连一次。网络错误、超时、5xx 或非法响应保持断开并提示可重试，不推断封禁、不清 token、不盲目重连；并发探测、旧回包和重复断连不得触发重复重连或覆盖新身份。
- Redis `chat:online:{user_id}` 按既有连接维护：连接写 `SET ... EX 60`、每 45 秒续期、断开删除或 TTL 过期。键维护与推送授权独立；键、单连接断开和多连接单次事件均不证明用户整体当前在线状态。

## 事件总表

载荷为 JSON 对象；`int64` 为 JSON number，`?` 可省略；`ImageRef` 与 REST 同形 `{id,url}`。不新增 presence 接口、事件或字段。

| 方向 | 事件 | 载荷 |
| --- | --- | --- |
| C → S | `connect` | `auth: {token}` |
| C → S | `conversation:join` | `{conversation_id}` |
| C → S | `message:send` | `{client_msg_id,conversation_id,content_type,content,image_id}` |
| S → C | `message:new` | `{conversation_id,message_id,sender_id,content_type,content,image,created_at}` |
| S → C | `message:ack` | `{client_msg_id,message_id,conversation_id,created_at}` |
| S → C | `message:error` | `{code,message,client_msg_id?,conversation_id?}` |
| C → S | `message:read` | `{conversation_id,last_message_id}` |
| S → C | `conversation:read` | `{conversation_id,reader_id,last_read_message_id,read_at}` |
| S → C | `presence:update` | `{user_id,online}` |
| C → S | `typing` | `{conversation_id}`，P2 不实现 |

## 字段与行为

### `conversation:join`（C → S）

`conversation_id` 必填 int64。可写有效会话重复 join 幂等；非成员、墓碑或对端视角 suspended 返回 `message:error 9002`，pending 返回 `9003`，均不 join。房间仅内部细节，不是授权或投递成功证明。

### `message:send`（C → S）

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `client_msg_id` | string | 必填，≤64 字符；ack/error 原样回带 |
| `conversation_id` | int64 | 必填，会话双方且当前可写 |
| `content_type` | `text` / `image` | 必填 |
| `content` | string / null | text 必填 1–2000 字符；image 必须 null |
| `image_id` | int64 / null | image 必填，须为本人 purpose=image_message 的合法图片；text 必须 null |

`client_msg_id` 由客户端生成（推荐 UUID），仅用于单条消息与 ack/error 的本地对账关联；不能仅凭它声称服务端幂等、去重保证或离线重放。

字段错误 `9001`；墓碑、非成员、对端视角 suspended `9002`；pending `9003`。入口即拒，不写库、不新授权推送对端。消息落库 commit 后才更新 Redis 与投递；Redis 失败仅日志，MySQL 权威。

pending 中发送的示例回执（仅发起 SID，对端不收到新授权 `message:new`）：

```json
{"client_msg_id":"msg-1","conversation_id":501,"code":9003,"message":"会话当前不可操作，请稍后刷新重试"}
```

对端视角的墓碑会话 join 返回 `message:error`，例如：

```json
{"conversation_id":501,"code":9002,"message":"会话不存在"}
```

### `message:read`（C → S）

`conversation_id`、`last_message_id` 必填；后者 int64 或 null，null 表示该会话最新消息。将对方发给本人、id 不大于截止值的未读消息置已读，与 REST `POST /api/conversations/{id}/read` 同义；成功后经门控向授权对端推 `conversation:read`。pending 拒绝 `9003`；墓碑或对端视角 suspended 拒绝 `9002`；不写已读。

### 服务端事件（S → C）

- `message:new`：`conversation_id/message_id/sender_id` 为 int64，`content_type` 为 text/image，`content` 文本或 null，`image` 为 ImageRef 或 null，`created_at` 为含 `+08:00` 偏移的 date-time。文本与图片的 content/image 分别为原文/null、null/ImageRef；仅向经会话门控授权的对端 SID 投递。
- `message:ack`：`client_msg_id` string、`message_id` 和 `conversation_id` int64、`created_at` date-time；只发起者 SID。
- `message:error`：`code` 整数、`message` 字符串，`client_msg_id` 与 `conversation_id` 可选，仅发起者本人 SID。`9001` 字段错误，`9002` 不存在/不可访问，`9003` 状态冲突或管理员无聊天能力；pending 的 `9003` 文案为「会话当前不可操作，请稍后刷新重试」，不暴露原因。已关闭或不具备接收条件的 SID 不因回执复活。
- `conversation:read`：`conversation_id`、`reader_id`、`last_read_message_id` 均 int64，`read_at` date-time；授权对端将自己发出的、id 不大于截止值的消息显示已读。
- `presence:update`：`user_id` int64，`online` boolean；分别表示收到上线或下线信号，并非当前状态快照或多连接实时聚合。仅按实际事件时机，逐会话、逐目标 SID 授权投递。

## 会话状态与下行门控

按顺序判定：① `invalidated_at` 非空为 invalidated，永久不可读写、列表不显示；② 任一方未 approved 为 suspended，仍 approved 的对端会话资源和 join/send/read 返回 `9002`，被撤销方本人在 REST 准入返回 `403/1004`、WS 握手 `1004`，同校重新认证后恢复，异校认证转永久墓碑；③ `history_audit_state=pending` 为只读，列表/历史可读，join/send/read 均返回 `9003`；④ 其余正常。invalidated、suspended 对已认证对端和 pending 的业务推送均不可新授权提交。pending 双方两个方向均不新授权提交 `message:new`、`conversation:read` 或 `presence:update`，无论上线/下线、连接/断开或多 SID。该限制不阻止发起者本人现有 `message:error` 回执，Redis 键维护继续，其他单独授权会话不受影响；不得借另一个会话绕过受限会话。

对每个会话从权威双方用户 ID 及单进程共享连接注册表枚举双方全部活跃 SID，按事件本来的受众筛选；每个目标独立当前读双方身份、成员、学校、状态及 SID，并核用户、会话和 SID 的不可回绕世代与连接状态后逐 SID 直投。异常、不明或世代不一致 fail closed 并告警。禁止裸 room broadcast，也不能以旧房间、join 清单、缓存或 `can_write` 替代授权。门控锁内不得等待 DB、join、disconnect 或可重入回调；检查到传输提交的安全性须经真实 threading E1 实验及生产同模块验证，无法证明即阻塞发布。

「零下行」指门控生效后不产生新的授权传输提交，不包括请求者本人错误回执。尚在服务端队列、未交传输层的旧世代项必须在最终提交前重验并拒绝；verified 期间已合法交传输层的帧可能在 pending 生效后晚到同一仍有效 SID，不可撤回，不把客户端收包时间当作服务端新授权。已失效身份、连接或旧 SID 回调不得复活。其他受限态同样适用此传输边界；E1 必须证明最终提交与关门/世代递增的原子排序。

人工核验 pending→verified 在停服维护窗口完成，排空旧 SID 后核验、重启并使用新 SID 完整握手和授权，补拉历史/能力及列表；不声称原 SID 跨停服存活。在线 suspended→同校重新认证恢复另按逐 SID 授权处理。不存在基于重连自动补发在线快照的承诺。

## 在线状态显示与迟到帧

当前无有效实时信息时显示「未知」，不凭无事件、超时或 Redis 键缺失推断离线。合法收到的 `presence:update` 仅可作为标明**客户端本机接收时间**的「最近观测」历史信号；该时间不是服务端发生时间、最后实际在线时间，不证明对端当时或当前状态、多标签聚合或授权资格。不能用其代替 `can_write`，也不能从 `can_write=false`、9003 或事件缺失推断 pending。未收到可信事件、断线、切号或来源失效时保持未知；重连、历史/列表补偿和离线核验后重启不保证初始在线快照或补发。

当前会话已由权威 REST 404/9002 确认不可读、本人 1004 或身份失效时，客户端关闭相应可读资格并清除消息、列表增量、历史 presence 和未读贡献；即使先前合法提交的帧晚到也不得复活展示或触发已读。尚未授权可读的会话事件最多触发鉴权重查，不直接插入或授权；只有新可读世代的权威历史 200 才恢复展示。pending 的 `can_write=false` 或通用 9003 不证明不可读。

## 失败、房间与时序

错误只发请求者，`message:send` 校验失败不落库、不新推对端；`join` 校验失败不进房。房间名可为 `conv:{conversation_id}`，但连接后仅在会话授权允许时参与内部房间；重复 join 不产生权限，所有下行仍逐 SID 门控。已读 commit 后经门控向对端同步，不向全部房间裸广播。

```mermaid
sequenceDiagram
    accTitle: 授权会话连接与消息投递
    accDescr: 握手五步后按会话与 SID 授权，在线键维护独立，消息和已读提交后逐 SID 投递。
    participant C as 客户端
    participant W as Socket.IO
    participant D as MySQL
    participant R as Redis
    participant P as 授权对端
    C->>W: connect token
    W->>W: JWT / status / tv / role / approved
    W->>R: 在线键维护
    W->>W: 会话与 SID 当前授权
    W-->>P: presence:update（仅实际触发且授权）
    C->>W: message:send
    W->>D: 校验并提交消息
    W->>W: 最终逐 SID 门控
    W-->>P: message:new
    W-->>C: message:ack
    P->>W: message:read
    W->>D: 提交已读
    W->>W: 最终逐 SID 门控
    W-->>C: conversation:read
```

批次 4 的事件字段、图片双字段和 REST 离线补偿保留；原 v0.2.0「自动加入全部会话房间」「向全部房间广播 presence」「超时判断对端离线」仅为历史口径，均被本版替代。契约修订与审查规则见[项目规范](../plan/00-项目规范.md)。
