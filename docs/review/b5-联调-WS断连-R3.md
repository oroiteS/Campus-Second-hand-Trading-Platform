# b5 联调 WS 断连 R3

_2026-11-08 · 静默多连接断连回归员（联调，只报不修）· integration/b5-admin · 起始 HEAD 94ea0c957378c503011b3174459ed67baf342380；受验业务代码 85805c91a806a86b8aa5dac058009e5d969ada47_

---

## 📋 结论与历史纠正

**限定断连顺序矩阵通过**：真实单进程 threading 服务、真实 WebSocket 传输下，HTTP ban B 后两个已登记 SID（含一个全程不发业务事件的静默 SID）均被主动隔离并断开；两个已登记旧令牌重连拒绝 1003；非目标 A/C 原 SID 仍能双向收发；本次顺序窗口内 B 的封禁后业务物理 put 为零。此结论不扩大为全部 WS/封禁业务合规通过；另有一项**规格澄清候选**见后文。

本轮仅新增本报告；无生产代码、tests、依赖、契约、计划或看板修改。未跑全量测试、R5 barrier/S6a/S6c/RR 旧快照、1205/1213、迁移、浏览器、失败清理注入，不宣布 R5③整项或第 5 步通过。

对[历史 R1 §6:402–435](<b5-联调-R1.md#L402-L435>)作明确纠正（历史文件保持只读）：

- :412/:415/:434 的“周期 sweeper 未到点”“同因拖累”是**未经实证的根因解释，应撤回**。本树实际 [admin_set_status:314–334](<../../campus_backend/src/services/user_service.py#L314-L334>)为 `close_gate → commit → open_gate → revoke_all → disconnect_user_sockets`，不是等待周期清扫线程。
- 旧报告 `connected=True`/复合断言失败不能靠增加 sleep 解释，也不能先归为业务代码缺陷；旧执行具体为何失败，本轮没有重跑或重建其环境，**根因仍未确证**。
- :429 的“R5③通过（真实服务面）”及 :431–434 的整体完成口径不能由本轮追认。此次只补多 SID 静默断开和顺序零目标下行证据，不替代[对账方案 D1–4 与真实面义务](<../plan/b5-ws-对账方案.md#L115-L188>)、[T3 移交清单](<b5-be-T3.md#L232-L237>)。B1 PUT、[HTTP R2](<b5-联调-修复回归-R2.md>)也不计作 WS 证据。

## 🔍 前置、隔离与真实面

已加载 `flask-backend`、`markdown-mermaid-writing`，阅读[角色/流程规范](<../plan/00-项目规范.md#L195-L238>)、[隔离规范](<../plan/00-项目规范.md#L477-L504>)、[封禁多 SID 规则](<../plan/backend/05-管理模块.md#L181-L231>)、[验收条目](<../plan/backend/05-管理模块.md#L536-L558>)、[T3 全文](<b5-be-T3.md>)、上述 R1/R2 及实际服务、握手、门控、presence、令牌源码。

| 项 | 实际执行及边界 |
| --- | --- |
| 起点 | 指定 int5，HEAD 精确匹配，git 干净；5030 无监听、原上传锁无持有者；用户已确认旧服务和 owner 释放 |
| 隔离 | 仅 `int5-` 18 表、Redis 12–15、5030；没有访问 b5be2 的 5020/Redis 8–11，也不改其工作树 |
| 配置 | [本树环境文件](<../../campus_backend/.env>)只安全读取隔离白名单与连接配置，不输出全文/凭据/连接串；运行时 ORM 表名前缀、Redis 客户端实际 db 号均核对 |
| Docker | 只读现有容器状态：MySQL/Redis/Mongo healthy，Chroma running、无 healthcheck；未启停、重建或改全局设置 |
| 上传及锁 | 新上传目录 `/tmp/int5-r3.gbOCKd3X/uploads`；以只读 FD 对[原锁](<../../campus_backend/uploads/.single-instance.lock>)持排他 flock 至 runner 收尾，工厂同时实际持有[新锁](</tmp/int5-r3.gbOCKd3X/uploads/.single-instance.lock>)，未绕过单实例守卫 |
| 实际服务 | `create_app(Config)`、`TESTING=False`、`DEBUG=False`；Werkzeug `make_server(threaded=True)` 承载真实 Flask-SocketIO，单进程 PID 5171，async_mode=threading；实际 MySQL 默认 REPEATABLE-READ，但未构造旧快照实验 |
| 真实客户端 | 既有 websocket-client 1.9.2，以 RFC6455 WebSocket 连接 `/socket.io/?EIO=4&transport=websocket`，实现 Engine.IO v4/Socket.IO v5 必要线协议（40 鉴权、42 事件、41 断开、44 拒连、2/3 心跳）；不是 SocketIOTestClient/fakeWS，也不是浏览器/socket.io-client 验收 |
| 开关 | `MIGRATION_WINDOW=1`，另置 VECTOR_RETRY_WORKER/ORDER_TIMEOUT_SWEEPER=0；周期后台不在范围。Gate reaper/watchdog、连接 presence 收尾仍真实运行；本次 ban 直接同步扫描不依赖周期线程 |
| 工具纪律 | 全部 Python 直调本树[解释器](<../../campus_backend/.venv/bin/python>)的 `-m`；未安装包、uv run、monkeypatch.undo、ps、reset/clean/删树/清库 |

[预检摘要](</tmp/int5-r3.gbOCKd3X/preflight.json>)记录 Python 3.12.13、Flask-SocketIO 5.7.0、python-socketio 5.17.0、python-engineio 4.14.0、simple-websocket 1.1.0。既有[HTTP runner](</tmp/int5-r2.MLJoG6HB/run_http.py>)先 read，仅借安全结构，未 import/执行其 fixture；全部历史 `/tmp` 证据保持只读。

## 🧪 仪表方法与替换完整清单

执行新[runner](</tmp/int5-r3.gbOCKd3X/run_ws.py>)，SHA-256 `002dcfe61e722bc31c0edfd2ea6635fc11fa8acd77233749c34184df0399b2d1`。命令（唯一服务/矩阵执行一次）：

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/tmp/int5-r3.gbOCKd3X \
  campus_backend/.venv/bin/python -m run_ws
```

普通文本 `send_message` 经 MySQL/Redis，不触商品事件；先设计外围隔离后再启动。全部进程内外围替换如下，生产文件未改：

| 替换函数 | 实际影响 |
| --- | --- |
| `events_subscribers.ensure_indexes` | 返回 True，记录一次跳过；不初始化 Mongo 索引 |
| `mongo_client.get_db` | 拒绝并计数，禁止意外 Mongo 出口 |
| `chroma_client.get_collection` | 拒绝并计数 |
| `chroma_client.delete_collection` | 拒绝并计数 |
| `embedding_client.embed_texts` | 拒绝并计数 |

附加 socket 审计仅允许 loopback MySQL/Redis/5030；HTTP 显式禁环境代理。拒绝型外围调用数与网络拒绝数均为 0。服务日志仅投影等级/来源/异常类型，不格式化异常、SQL 参数、token 或用户正文。因此是**外围隔离的真实 MySQL/Redis/WS 回归**，不是完整外部服务链生产验收。

以下均为原函数优先、原返回值原异常原控制流程的观测包装，不改变鉴权/判定或门控锁获取释放位置，不注入 barrier、sleep 或失败；只有不可避免的观测开销：

| 包装点（完整列表） | 记录与影响 |
| --- | --- |
| `engineio.base_socket.BaseSocket.__init__`、其创建的每个 `queue.put` | 原构造后安装实例 put 包装；原 put 成功返回后仅将单调时间、EIO SID、packet 引用 append 到内存列表；保留真实队列与 enqueue |
| `Gate.close_gate`、`Gate.open_gate` | 原调用返回后记录 epoch/closed_users/原返回时间；仅仪表 TLS 识别 ban 事务 |
| `sqlalchemy.orm.Session.commit` | 原 commit 返回后，若处于上述 ban TLS 窗口，记录成功返回时刻；不提前确认、不拦截事务 |
| `Gate.mark_quarantined`、`Gate.on_disconnected` | 原操作后记录 SID 与隔离/handler 回执；不更改单向标记或 reaper 队列 |
| `socketio.server.disconnect`、`ws_common.disconnect_user_sockets` | 原操作后记录 manager 连接态、成功数；没有替代断连 |
| `token_store.revoke_all`、`presence_service.on_disconnect` | 原业务结束后记录撤销数/在线键清理函数返回 |
| `Gate.snapshot_candidates`、`Gate.deliver_batch` | 原候选/投递结束后记录 SID 与终态；保留真实 authority 回调，不补投不改受众 |
| `chat_ws._emit_conversation_event` | 原投递返回后记录事件/会话/受众/投递数；不写载荷正文 |

锁内可能触达的 put/断连 handler 观测只有 O(1) 时钟与内存 append，无额外锁等待、磁盘、网络、睡眠、用户回调或门控重入；packet 解码/分类及文件输出在阶段主线程/收尾中完成。没有包装 `_send_eio_packet`，生产 `_post_emit_ok` 仍走真实 EIO socket 分支。生产依据为[Gate 投递/重验](<../../campus_backend/src/common/socketio.py#L403-L651>)、[直接断连扫描](<../../campus_backend/src/common/socketio.py#L761-L791>)、[握手五步链](<../../campus_backend/src/routes/chat_ws.py#L115-L155>)与[登记/断连 handler](<../../campus_backend/src/routes/chat_ws.py#L356-L413>)。

**时间戳口径**：`physical_put_after` 是原 queue.put **返回后的采样**，不是不可见内部插入瞬间；commit、关开门、disconnect 的时间也为原函数返回后采样。不能把这些后置读数作为纳秒级原子排序证明或并发赢家证据。本次在已收完正常业务回执之后才顺序 ban，没有人为构造在途，故只报告顺序窗口。`client_event`/`client_disconnect` 是客户端接收处理时间，单独记账；关门前合法 put 的迟到帧仍属历史信号，不能仅凭 recv 时间宣称违规。

## ✅ 最小矩阵与实证回执

唯一标记 `r3cbc25a04`。直接 ORM fixture 仅新学校 13、校区 15、admin16、学生 A17/B18/C19（active/approved/同校）；这些认证态为夹具，不声称复验认证流程。5 次真实 HTTP 登录签发 admin/A/B/C 和 B 第二设备令牌；真实 POST 创建 A–B 会话 5、A–C 会话 6。JWT/password 只驻内存。

| 项 | 实际结果 | 证据 |
| --- | --- | --- |
| 真连接与正控 | A1、B1、B2_silent、C1 共 4 个成功握手 SID；A→B 两 SID 均收 message16，B1→A message17，A→C message18；逐一观察到真实业务 put | [事件 18–83](</tmp/int5-r3.gbOCKd3X/events.jsonl#L18-L83>)、[物理 18–24](</tmp/int5-r3.gbOCKd3X/physical.jsonl#L18-L24>) |
| 静默条件 | B2 从握手成功至被动断开，全程业务发送次数 0（允许协议握手/心跳）；静默不是不接收，封禁前已收 message16 | [事件 59/83/159](</tmp/int5-r3.gbOCKd3X/events.jsonl#L59-L159>) |
| HTTP ban 与 DB | PATCH `/api/admin/users/18/status` 200/0；commit 原函数成功返回，后续独立 app context 查得 status=banned、token_version=1 | [事件 84–113](</tmp/int5-r3.gbOCKd3X/events.jsonl#L84-L113>) |
| 两 SID 直接清扫 | close epoch5/closed_users=[18]，open epoch6/空集合；revoke_all=2；逐 SID 先 quarantine 再真实 disconnect；扫描返回 succeeded=2 | [事件 85–99](</tmp/int5-r3.gbOCKd3X/events.jsonl#L85-L99>) |
| 最终隔离 | B1/B2 均 generation=2、alive=false、quarantined=true、manager connected=false；客户端收到 server DISCONNECT 后主动关闭其底层 WebSocket | [事件 96–124](</tmp/int5-r3.gbOCKd3X/events.jsonl#L96-L124>) |
| 在线键 | ban 前 A/B/C 均存在；reaper 原清理执行两次，后 B=0、A=C=1；不是“用户整体在线聚合”验证 | [事件 81–82](</tmp/int5-r3.gbOCKd3X/events.jsonl#L81-L82>)、[100–120](</tmp/int5-r3.gbOCKd3X/events.jsonl#L100-L120>) |
| 真实拒连链 | B 两枚 jti 原已登记=2，ban 后均实际黑名单存在、采样 TTL=86400；两令牌 WS connect_error=1003、REST 401/1003，新 Socket.IO SID 均未建立 | [事件 117–136](</tmp/int5-r3.gbOCKd3X/events.jsonl#L117-L136>) |
| post-ban 投递尝试 | A→B message19 得 A 本人 ack，B候选=[]、new delivered=0；B两个物理队列 post-close/post-commit 业务 put 均为0。仅证明本次断连后零目标下行，写入含义见下一节 | [事件 137–142](</tmp/int5-r3.gbOCKd3X/events.jsonl#L137-L142>)、[物理 39](</tmp/int5-r3.gbOCKd3X/physical.jsonl#L39>) |
| 隔离正控继续可用 | A/C 没有重连，原 SID 上 A→C message20、C→A message21，各有 new/ack；非目标连接和观测仍可用 | [事件 143–158](</tmp/int5-r3.gbOCKd3X/events.jsonl#L143-L158>)、[物理 40–43](</tmp/int5-r3.gbOCKd3X/physical.jsonl#L40-L43>) |

按[离线复核](</tmp/int5-r3.gbOCKd3X/verification.json>)：B1 封禁前业务 put 4，B2 为 2；封禁后各 0。各有 1 条必需的 Socket.IO DISCONNECT 控制包，不能计为业务泄漏。矩阵结束 43 次物理 put，其中业务 21；含正常收尾共 48 次＝业务22、Socket.IO控制8、Engine.IO控制/队列sentinel18。10 次 HTTP、45 条显式断言全部通过，另 18 表旧行比较；不是 45 个独立业务场景。

### 返回后采样时间线

相对 ban commit 成功返回后采样（t=0），毫秒四舍五入；完整数值见[时间线](</tmp/int5-r3.gbOCKd3X/verification.json#L30-L90>)。不把采样差值当作生产 SLA 或内部精确提交耗时。

| 观测点 | 相对毫秒 |
| --- | ---: |
| close 返回，epoch5 | -4.749 |
| DB commit 返回 | 0.000 |
| open 返回，epoch6 | 1.148 |
| revoke_all 返回=2 | 4.005 |
| B1 quarantine / DISCONNECT put后 / server.disconnect返回 | 4.014 / 4.055 / 4.243 |
| B2 quarantine / DISCONNECT put后 / server.disconnect返回 | 4.247 / 4.260 / 4.330 |
| disconnect_user_sockets 返回=2 | 4.336 |
| B1 / B2 客户端收到 disconnect | 5.470 / 5.557 |

```mermaid
sequenceDiagram
    accTitle: Ban Multi SID Sequential Evidence
    accDescr: 本轮先完成正常消息正控，再真实HTTP封禁，同步隔离两个SID并发送断连控制包；随后验证旧令牌拒连与非目标会话继续可用，不含并发屏障。
    participant admin as HTTP 管理员
    participant service as 生产服务与 Gate
    participant storage as MySQL 与 Redis
    participant target as B1 与静默 B2
    participant control as A1 与 C1
    admin->>service: ban B
    service->>service: close gate epoch5
    service->>storage: status及tv commit
    service->>service: open gate epoch6
    service->>storage: revoke_all 两令牌
    loop 两个已登记 SID
        service->>service: quarantine
        service-->>target: 真实 queue.put DISCONNECT
    end
    target->>target: 收到断连并关闭传输
    target->>service: 旧令牌重新完整握手
    service-->>target: connect_error 1003
    control->>service: A向B再次发送
    service->>service: B候选为空，零目标业务put
    control->>service: 原SID A与C双向消息
    service-->>control: 正常 new 与 ack
```

两次 B 断开后的 presence 尝试对 A 候选得到 `REJECTED_STATE`（[事件 100–111](</tmp/int5-r3.gbOCKd3X/events.jsonl#L100-L111>)）。但 message19 的路径是**候选为空直接返回**，没有调用该次 `ws_conversation_authority`，不能说该次实验“因权威读 banned 被拒”；也未证明清理失败存活 SID 的 quarantine 拒投分支。

## ⚠️ 规格澄清候选及未验范围

### O1：封禁对端仍被写入消息，需产品/契约归属核验

A17 在 B18 被 ban、断连和黑名单拒连验证后，发送 message19（会话5），实际落库并给 A ack，B 无业务下行。这是**观察，不是已证代码缺陷，也不是本轮批准的业务语义**。

- 冻结 [WS契约:47–54](<../api/websocket-事件.md#L47-L54>)要求“会话双方且当前可写”，列明墓碑/非成员/suspended/pending 的入口拒写；[四态:82](<../api/websocket-事件.md#L80-L86>)以 auth_status 定义 suspended，未单列 status=banned。[管理卡:83–87](<../plan/backend/05-管理模块.md#L83-L87>)要求双方校验、逐 SID 出站，并明确撤销/迁校后零新写；[封禁条款](<../plan/backend/05-管理模块.md#L198-L231>)定义本人拒绝及主动断连，未给出“封禁对端接收存储消息/解封历史可见”的专项产品取舍。
- 当前 [derive_conversation_state:283–299](<../../campus_backend/src/services/conversation_service.py#L283-L299>)不检查 status；ban 只改 status/tv、不改 auth_status。因此 [send_message:832–849](<../../campus_backend/src/services/conversation_service.py#L832-L849>)仍判 verified，[888–900](<../../campus_backend/src/services/conversation_service.py#L888-L900>)插入并提交。[chat_ws:192–204](<../../campus_backend/src/routes/chat_ws.py#L192-L204>)此时无 B 候选即返回0，[481–491](<../../campus_backend/src/routes/chat_ws.py#L481-L491>)另给 active A 自回执；[权威读:410–412](<../../campus_backend/src/services/conversation_service.py#L410-L412>)的 banned 拒投在源码中存在，但不是 message19 实际走到的拒绝点。
- 字面四态规则可解释现行为，却不能替代用户对封禁接收存储消息的产品确认；如将来要禁止该写入，应独立做契约取舍、开发与审查，不在本块扩修。未解封、未验证 B 后续是否可补拉 message19。已向主 agent 移交，保留样本，不以此否定或扩大本轮断连证据。

### 独立留账

1. 本次拒连只验**已登记黑名单 1003**链；未登记/Redis故障的 2006、active旧tv、过期1002、无效1001、未认证1004、解封后旧令牌等均未在此块复验，不能合并为“全部封禁码已验”。
2. 没有 barrier、S6a/S6c、RR旧快照×RC当前读、握手×ban交错、在途延迟帧、同字面SID复用、双失败quarantine、revoke、在线重认证恢复、pending四态/presence全方向矩阵或多worker。本次A一个SID、B两个SID、C一个SID，不冒充A/B各多SID全矩阵。
3. 未跑1205/1213、P2离线互斥/恢复、迁移/空库重放、浏览器及跨端能力世代；不补勾R5③/④，不宣布生产门控全部通过或第5步完成。

## 📦 留存、收尾与提交边界

- 新数据全部保留：学校+1、校区+1、用户+4、会话+2、消息+6（16–21）、admin log+1；B保持banned/tv1。无产品/订单/认证申请/图片新增，无fixture清理。新上传目录及证据留存。
- MySQL比较窗口为同一runner内**fixture写入前→全部客户端关闭与服务停止后**：18张int5表共219条旧行，以实际主键逐行对所有列计算内存哈希，结束重读全部一致（[事件186–204](</tmp/int5-r3.gbOCKd3X/events.jsonl#L186-L204>)）。未持久化旧行正文/逐行哈希；只能证明这两个采样点相等，不能排除中途改后复原或保证以后不变。
- Redis原键数12–15为 `2/1/0/4`，结束 `6/1/0/9`；原7键DUMP均相等，变化/意外消失/到期消失计数均0。比较仪表同时在内存采PTTL及单调时钟，允许与已流逝TTL一致的自然消失单独归账；本次未遇到该分支。**DUMP不包含TTL，不承诺TTL未变**，未保存原键名/值/token。业务仅删除本轮新令牌登记集合/本轮在线键；成功登录前核共享rate键不存在，未flush或删除任何旧键。
- 服务job `bash-cdff213ee5ac493b`、离线证据复核job `bash-4362b6d0df2d44e3` 均退出0并已 `job_output` 收集，见[job台账](</tmp/int5-r3.gbOCKd3X/jobs.json>)。runner正常close客户端、shutdown/server_close/join服务，reaper/watchdog均停止，客户端线程存活列表为空；仅停止自有进程，不凭interrupt推定退出。
- 同一回归员的另一个[离线脚本](</tmp/int5-r3.gbOCKd3X/verify_evidence.py>)复核通过（非第三方独立审查）：[verification.json](</tmp/int5-r3.gbOCKd3X/verification.json>)确认PID5171不存在，原/新锁均可用只读FD排他取锁后释放；[监听复核](</tmp/int5-r3.gbOCKd3X/final-check.log>)5030无监听、两锁无持有者。[阶段日志](</tmp/int5-r3.gbOCKd3X/stages.log>)、[runner输出](</tmp/int5-r3.gbOCKd3X/runner.log>)均留存。
- 唯一仓库交付为本报告，单独提交；最终精确提交SHA、提交后git干净及owner释放回执由本轮最终交接给出。完成后不继续下一块，不写主仓看板，不修改历史报告。
