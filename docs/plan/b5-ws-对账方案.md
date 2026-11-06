# b5 WS 生产门控 · E1 对账方案(R4/N-3 量化评估 + 开放项对账)

- 文档性质:**对账评估方案,供用户决策**。经用户确认后方可指导第 10 步 `feat(chat-ws)` 生产实现;**确认前不得开工 WS 生产实现**。
- **拍板记录(2026-11-05,用户确认)**:**D1 保持全局 epoch**（误拒 fail-closed 无损失+前端补偿闭环,改粒度须重跑 E1）/ **D2 权威读=独立短连接 READ COMMITTED 当前读,禁 FOR UPDATE**（RR 旧快照由 closed_users+epoch 双防线兜底,不构成偏离不重跑 E1）/ **D3 取「拒绝」**（与 ⓔ 单次尝试一致）/ **D4 监控触发=REJECTED_EPOCH 率持续>5% 或 >500 连接/进程 或 管理事务>10/s 即立项改粒度并重跑 E1**。本方案自本记录起生效,第 10 步实施须逐条对齐 ④节 13 条生产纪律清单与 R5 四处打勾计划。
- 评估对象:E1 出站门控原型(第 2 轮 `f7d05059`、第 3 轮 `4bfb178b`)及独立审查(`51928305`,判定「有保留通过」)与第 3 轮复核(`f45ec51d`,通过)登记的保留项 R1/R4/R5 与新问题 N-1~N-5。
- 评估方式:**只读 + /tmp 隔离副本实验**。基线:`/tmp/b5_ws_recon/b5_ws_gate_proto.py` 与 b5be@`6e2c2298` 的 `campus_backend/scripts/b5_ws_gate_proto.py` 逐字节一致(diff 核验),副本全量回归 **20/20 PASS、退出码 0**(主仓 venv,版本 flask-socketio 5.7.0 / python-socketio 5.17.0 / python-engineio 4.14.0 / websocket-client 1.9.2,与第 2 轮报告版本清单一致),运行前后 Redis db4 键数 `0→0`。**未修改 b5be 分支任何文件**(评估期间工作树出现的 3 个并行改动文件 `order_service.py`/`orders.py`/`uploads.py` 属并行实现工作,非本评估产生,未触碰);未装包;未 git reset/clean;实验服务用后关闭(5010 复核无监听)。
- 环境核验收尾:Redis db4 键数 = 0;5010 无监听;无残留实验进程。

---

## ① 背景与对账项清单

### 1.1 E1 现状

三轮实验(负例 → 门控模型 → R2/R3 补齐)18+2 项检查全 PASS;独立审查「有保留通过」,第 3 轮复核通过。Gate 模型(证据:`campus_backend/scripts/b5_ws_gate_proto.py` @ `4bfb178b`):

- **G1** 单非重入门控锁串行化「phase① 快照 → 锁外权威读 → phase②③ 重验+物理提交」;传输提交点 = engineio `socket.py:77` `queue.put(pkt)`(N-5 勘误后行号);
- **G2** 断连回调无锁化(O(1) 标记 + 入队)+ reaper 持锁转世代;
- **G3** post-emit fail-closed 检查;
- **G4** 应用层 `Server.emit` 守卫(`GateBypassError`);
- **G5** 阈值钉死 T_CS=500ms / T_LOCKWAIT=200ms / T_DB=1000ms / T_WAIT=3000ms。

### 1.2 对账项总表

| 项 | 内容 | 状态 | 归属 |
| --- | --- | --- | --- |
| R2 | 清理失败→quarantine 转换路径 | **已出账**(第 3 轮 S9 真实链路端到端,`f45ec51d` 复核通过;生产仍须按 S9 模式落地并配失败注入测试) | 第 10 步实现 |
| R3 | 门控锁内 join_room 注入验证 | **已出账**(第 3 轮 S10 五维断言,`f45ec51d` 复核通过;锁内房间操作维持禁止) | 第 10 步纪律 |
| N-1 | 场景① join_room 锁内注入缺口 | **已出账**(随 R3/S10 关闭) | — |
| N-2 | 场景③ quarantine 转换布置问题 | **已出账**(随 R2/S9 关闭) | — |
| N-5 | `:78`→`:77` 行号勘误、T_WAIT 无断言引用 | **已出账**(勘误经复核确认;T_WAIT 一致性瑕疵不阻断,生产钉死阈值时顺带修正) | — |
| **R4** | 全局 epoch 误拒率与重试策略评估 | **本文档 ② 出账**,粒度决策留用户 | 决策点 D1 |
| **N-3** | 全局 epoch 保守误拒面(与 R4 同源) | **本文档 ② 出账**(实验完成) | 决策点 D1 |
| **N-4** | 模拟权威源→真实 DB 衔接 | **本文档 ③ 出账**(方案定稿,int5 验证) | 第 10 步 + int5 |
| **R1** | ⓐ 受控面边界的生产承诺 | **本文档 ④ 出账**(纪律清单) | 第 10 步验收 |
| **R5** | 四处打勾 | **本文档 ⑤ 出账**(落实计划) | 第 10 步 + int5 + 第 6 步 |
| R9/be-4 四处衔接 | 同模块复用 / 清单对齐 / int5 barrier / 接缝审查 | 义务不变,展开为 ⑤ | 各阶段 |

---

## ② R4/N-3:全局 epoch 误拒率量化评估与粒度决策

### 2.1 机理分析:bump 触发源全清单

epoch 为**进程级全局单调计数器**,`_recheck` 在 phase③ 比较 `self.epoch != snap_epoch` 即拒(脚本 :543-545)。bump 源共 **4 处**(全部持门控锁,永不回退):

| 触发点 | 源码行号 | 业务语义 | 频率特征 |
| --- | --- | --- | --- |
| `register` | :449 | 每个 WS 连接/重连注册 | 与在线用户 churn 同量级,随用户数线性 |
| `unregister_generation` | :458 | **断连 reaper 持锁转世代**——注意:reaper bump 的是**全局 epoch**(:458 `self.epoch += 1`),世代 `generation` 才是 per-SID(:457) | 与断连率同量级,随用户 churn 线性 |
| `close_gate` | :465 | 管理事务关门:审核转 pending / 撤证 / 封禁 / 会话核验(R7 规则 3、P2.4:先锁用户行→关门→事务→开门) | 管理事务频率,1 次/事务 |
| `open_gate` | :472 | commit/rollback 后开门(R7:开门须再次递增,防 ABA) | 管理事务频率,1 次/事务 |

**保守误拒机理**:任一投递的 epoch 快照(锁外权威读窗口期间)失效即 `REJECTED_EPOCH`——包括完全无关用户的注册/断连/关门。投递窗口 W ≈ 锁外权威读耗时 + 两次锁获取与临界区 ≈ **权威读耗时主导**(实测见 2.3)。理论近似:`误拒率 ≈ W × 全局 bump 速率 B`;实测约为该式的 0.7 倍(bump 时刻聚集与锁竞争节流所致),量纲一致。

S6c(提交先赢)不受影响:关门与提交持同一把锁全序互斥,持锁 emit 期间的 bump 只能排在提交后,已 put 帧按 B2 接受为历史信号。

### 2.2 实验设计

- **探针**:`/tmp/b5_ws_recon/probe_epoch_reject.py`(模型级,stub sio 无网络/无端口)import /tmp 副本的 `Gate`/`Rec`/`Delivery` **原类**,不改副本;对照变体 `GatePerUser` 为探针内子类(**仅 epoch 比较改为该投递目标用户的 per-user epoch**,generation/quarantine/alive/dead_marks/closed_users/锁序/post-emit 全部不变)。误拒归因:投递被 `REJECTED_EPOCH` 时查 `[t_snap, 拒绝]` 窗口内 bump 台账,台账用户集合不含投递目标用户 ⇒ 保守误拒;含 ⇒ 真拒。
- **形态**:N 个在线用户各 1 投递线程(间隔 30ms±30%) + 管理事务线程(随机目标用户,close → 20ms 事务窗口 → open)+ churn(真实无锁标记 → reaper 转世代 → 客户端重连注册)。
- **校准**:`/tmp/b5_ws_recon/probe_real_calib.py` 用副本原 `Fixture` 起真实 flask-socketio threading 服务器(127.0.0.1:5010)+ 真实 WebSocket 客户端,在真实 emit 调用链(`SocketIO.emit → Server.emit → manager → eio → queue.put`)下复核模型级数据。
- 权威读延迟 D 模拟真实 MySQL 当前读典型耗时;`emit_ms=0.5ms` 对齐 E1 实测临界区 <2ms。

### 2.3 数据表

**模型级(每配置 20s,PYTHONHASHSEED=0,完整日志 `/tmp/b5_ws_recon/probe_full_run.log`)**:

| 配置 | 全局 epoch | 每用户 epoch | 投递窗口 W 均值 | 实测全局 bump 速率 |
| --- | --- | --- | --- | --- |
| 基线 N=8, D=5ms, fa=1/s, fc=1/s | **86/3986 = 2.16%** | 0/3990 = **0%** | 6.8ms | 4.5/s |
| D=20ms | **211/2791 = 7.56%** | 0/2807 = **0%** | 24.0ms | 4.6/s |
| fa=2/s(管理事务×2) | **109/4012 = 2.72%** | 0/4005 = **0%** | 6.7ms | 6.1/s |
| fc=2/s(连接 churn×2) | **107/3984 = 2.69%** | 0/4006 = **0%** | 6.8ms | 6.5/s |
| N=4 | **25/1998 = 1.25%** | 0/1998 = **0%** | 6.7ms | 4.3/s |
| N=16 | **180/7984 = 2.26%** | 0/7966 = **0%** | 6.9ms | 4.9/s |
| 压力复合 D=20ms, fa=2, fc=2 | **413/2807 = 14.7%** | 0/2808 = **0%** | 23.7ms | 8.5/s |

正确拒绝两变体同量级(关门窗口 `REJECTED_GATE_CLOSED`、churn 世代拒绝均在):**每用户粒度只消除误拒,不削弱任何真拒防线**。

**真实 WS 路径校准(真实服务器+真实 WebSocket 客户端)**:

| 配置 | 全局 epoch 误拒率 | 窗口 W 均值 |
| --- | --- | --- |
| 4 客户端, D=5ms, fa=1/s, churn=0.25/s | 12/1198 = **1.00%** | 6.11ms |
| 4 客户端, D=20ms, fa=2/s, churn=0.5/s | 66/906 = **7.29%** | 23.27ms |

真实路径与模型级同量级(基线 2.2% ↔ 校准 1.0–1.9%,D=20ms 7.6% ↔ 7.3%),**stub 外推成立**;窗口 W 与权威读耗时线性(5ms→6.2ms、20ms→23.3ms),证实「窗口=权威读主导」。

### 2.4 误拒的实际影响:为什么不丢消息

- 聊天消息为**双通道**:REST 落库 + 分页历史(权威),WS 仅增量推送。误拒一条增量帧 ⇒ 该客户端经既有补偿机制补齐:`refreshHistory()`(重连、`visibilitychange` 回可见时自动触发,`ChatWindowPage.tsx:202-215`)、`listMessages` 分页(服务端 id 去重,`ChatWindowPage.tsx:561`)。
- `can_write` 从不被客户端当作授权,仅来自 REST 权威响应(`ChatWindowPage.tsx:188`),翻页时 `can_write !== true` 即 `invalidateWrite()`(`:546`)——「服务端拒投 → 客户端新世代权威重拉」的补偿链路**前端已存在**,与 E1 ⓔ「单次尝试、无补发」语义闭环:拒投不补发,数据经 REST 补偿。
- 已读回执 / presence 属瞬态信号:误拒 ⇒ 该次信号延迟,由下一次事件/重拉覆盖,无一致性风险。

### 2.5 粒度决策对比与推荐

| 维度 | 保持全局 epoch(已审模型) | 改每用户 epoch |
| --- | --- | --- |
| 常规误拒率(N=8, D=5ms, fa=1, fc=1) | 2.16% | **0%** |
| 高权威读延迟(D=20ms) | 7.56% | **0%** |
| 压力复合 | 14.7% | **0%** |
| 安全性 | fail-closed,R7「允许全局单调 epoch」语义 | 同样 fail-closed;每用户失效面与 R7「先锁用户行再关门」的用户维度语义匹配 |
| **代价** | 误拒率≈W×B,随规模/管理频率线性上升 | **偏离已审 Gate 模型 = 须重跑 E1 六场景 + 变异判别力验证 + 独立审查**;`_recheck`/快照逻辑改动引入新的审查面 |
| 规模依据 | P2 节明示课程量级 <100 连接/进程 | 收益在当前规模下不显著(误拒不丢消息,见 2.4) |

**推荐:保持全局 epoch(已审模型)不改动**,理由:

1. 误拒方向 fail-closed,上层补偿机制既有(2.4),常规形态 2.2% 的实际影响=个别增量帧延迟到客户端下次重拉,无数据损失、无安全风险;
2. 改粒度的确定性代价(重跑 E1 + 独立审查)与收益(当前规模下消除一个无数据损失的延迟信号)不成比例;
3. 设置**触发条件**(决策点 D4):第 10 步上线后监控 `REJECTED_EPOCH` 占投递比率,若**持续 >5%**(压力形态水平)或在线规模/管理事务频率超实验形态一个量级(如 >500 连接/进程或审核事务 >10/s),再立项「每用户 epoch」并按 R9/be-4 义务重跑 E1。

---

## ③ N-4:模拟权威源 → 真实 DB 的衔接方案

### 3.1 问题

E1 权威查询为进程内模拟存储(`Authority.read`,脚本 :347-353,恒返回当前值),S6b 依赖「T1 锁外当前读必见 T2 已提交的 banned」(脚本 :1338-1347)。真实 MySQL 默认 RR 下,若 T1 权威读的一致性读快照早于 T2 commit 建立,则读到旧值 `active` → S6b 的「权威可见先拒」路径不可达,防线后移。

### 3.2 生产防线推演(结论:零误投递不依赖权威读新鲜度)

R7 规则 3 / P2.4 规定管理事务顺序:**先锁用户行 → close_gate bump → 业务事务 → commit → open_gate bump**。在该顺序下任一 T1 时序:

| T1 phase① 快照时点 | 权威读(RR 旧快照情形) | phase③ 重验结果 |
| --- | --- | --- |
| 关门 bump 前 | 读不到 banned(旧值) | epoch 已被关门 bump ⇒ `REJECTED_EPOCH`(**S6a 已钉住**);或 `closed_users` 命中 ⇒ `REJECTED_GATE_CLOSED`(检查先于 epoch,脚本 :541-542) |
| 关门 bump 后(关门窗口内) | 读不到 banned | phase① 的 `_recheck` 即命中 `closed_users` ⇒ **phase① 直接拒绝**(脚本 :551-573 内 :565 调用) |
| 开门 bump 后 | 读到新值(快照晚于 commit) | 权威读拒 ⇒ `REJECTED_STATE`(S6b 路径) |

即:**RR 旧快照情形被「closed_users + epoch」双防线兜住,权威读读旧值最多把拒绝从 phase② 后移到 phase③,不产生误投递**。S6b 的价值是「更早拒绝、缩小 epoch 拒绝面」,而非零误投递的必要条件。

### 3.3 方案建议

1. **权威读 = 独立短连接 READ COMMITTED 当前读**(每语句新快照,使 S6b「权威可见先拒」在生产可达,消除旧快照歧义)。项目先例:`GET /products/{id}?fresh=true` 的「独立新会话 READ COMMITTED 当前读,不能使用旧 RR 快照或 identity map」(`docs/plan/backend/05-管理模块.md:107`);`:221` 已确认 `populate_existing()` 不逃逸 RR 一致性读快照的既有认知。
2. **权威读禁用 `SELECT ... FOR UPDATE`**:当前读会等待 T2 持有的用户行锁 ⇒ 锁外阶段耗时失控(T_DB=1000ms 预算被打穿)、且违反 R7「锁外不等 DB 行锁」。RC 一致性读不锁行、不等行锁,与 E1 `Authority.read` 语义等价。
3. **保持 P2.4 关门顺序不变**(锁用户行→关门→事务→开门):`closed_users + epoch` 双防线是 RR 旧快照兜底的前提。
4. **重试语义**:R7/P2.4 措辞「若与提示不一致则拒绝**或完整重试**」(`05-管理模块.md:43`)——生产取「**拒绝**」路线:E1 钉死单次尝试、无补发(ⓔ,脚本 :595-600 结构上无重试/补发队列);「完整重试」= 重新走三段流程,虽非补发旧帧,但超出 E1 已验证范围,且关门窗口内重试必再撞 `closed_users` 形成无效循环。拒绝后的补偿 = 客户端新世代权威重拉(②2.4 既有机制)。

### 3.4 对 E1 判定的影响

**不构成偏离、不触发重跑 E1**:三段流程、锁序、调用清单、阈值全部不变;权威读仅从模拟存储换为独立 RC 连接——第 2 轮报告未证明项 1 本就声明「生产权威环节按 R7 用独立 DB 当前读实现并另行验证」(`b5-门控原型.md:128`)。验证归属:int5 真实 MySQL RR barrier 复核时追加覆盖「RR 旧快照 × 权威读连接隔离级别=RC」交错条目(计划 `:44` 已要求 int5 用真实 MySQL RR + barrier 复核相关交错)。

---

## ④ R1:ⓐ 受控面边界的生产纪律清单(可勾选,供第 10 步验收与接缝审查)

ⓐ 的「无绕过」=「受控调用面内无绕过」(同栈 TLS 令牌共享不可运行时区分,S1 实证;更下层库入口不设防)。生产必须以纪律维持受控面,以下条目**逐条打勾,任何一条失效即视为偏离清单 = 重跑 E1**:

**A. 模块复用前置声明**

- [ ] A1 生产门控模块**逐字复用** E1 `Gate` 全部结构:`Gate`(锁/epoch/sessions/dead_marks/closed_users/holder/cs/reaper/watchdog)、`phase1_snapshot`、`phase23_commit`、`close_gate`/`open_gate`、`mark_quarantined`、`on_disconnected`、`EmitGuard`;模块 docstring 注明「复用 `scripts/b5_ws_gate_proto.py` @ `4bfb178b` 的 Gate 模型,变更点=无(或逐条列出)」
- [ ] A2 允许·禁止清单(第 2 轮报告 :85-102 + 第 3 轮更新 :197-200 合并版)全文迁入生产模块文档,作为审查基准;与 E1 版本的差异必须逐条声明

**B. 单一入口与守卫**

- [ ] B1 全部下行必经门控模块:业务代码(chat_ws、admin 联动、presence 等)**禁止**直接调用 `sio.emit`/`server.emit`/`socketio.emit` 模块级函数——代码审查以 grep 全量核对 emit 调用点,仅允许门控模块内部 + 受控测试
- [ ] B2 `EmitGuard.wrap(Server.emit)` 于应用启动唯一入口安装;启动自检/测试含 S1b 等价探针(门外裸 emit 必抛 `GateBypassError`)
- [ ] B3 禁止任何代码直接调用 `Socket.send`/`eio.send`/`_send_eio_packet` 及以下层库内部(清单禁止项 4)

**C. 受控 handler 纪律**

- [ ] C1 `connect`/`disconnect` 事件 handler 只做 O(1) 无锁标记 + 入队(或锁内 register 的既有已验证路径),**无 emit、无房间操作、无 DB/Redis/网络 IO、无其他锁等待**
- [ ] C2 收尾线程清理失败 → `mark_quarantined` 按 S9 模式落地(门控锁内 O(1) 单向标记),配失败注入测试(继承 R2 出账义务)
- [ ] C3 reaper 持锁 `unregister_generation` 转世代是唯一世代推进路径;世代/epoch 无任何回退路径

**D. 锁内清单逐条对齐(偏离即重跑 E1)**

- [ ] D1 锁内只出现清单允许项:门控内存结构读写 / 经守卫的 `Server.emit` / 库内 send 触发的受控 handler 链 / `manager.is_connected`+eio sockets 字典读 / 标准库 logger
- [ ] D2 锁内禁止项复核:锁重入与其他锁等待(`time.sleep`、DB/Redis/网络 IO);`Server.disconnect`、`manager.enter_room/leave_room/disconnect`、`flask_socketio.join_room/leave_room/disconnect/emit` 模块级函数(S10 实证依据:锁内房间操作可执行但变更共享房间状态,维持禁止);用户回调内门控 API(`REJECTED_RECURSIVE`);清单外任何新调用点 = 停下上报
- [ ] D3 锁外职责清单:独立 DB 权威 RC 当前读(③方案)、Redis 在线键查询、`Server.disconnect`/房间清理(reaper)、`close_gate`/`open_gate`(持锁 bump)、`mark_quarantined`(收尾线程)
- [ ] D4 阈值钉死不变:T_CS=500ms / T_LOCKWAIT=200ms / T_DB=1000ms / T_WAIT=3000ms;阈值成为常量并被断言引用(顺带修正 T_WAIT 无断言引用的 N-5 瑕疵)
- [ ] D5 变更控制:生产生命周期内对 Gate 模型/清单/阈值的任何修改,评审流程显式检查「是否触发重跑 E1」

---

## ⑤ R5:四处打勾落实计划

| # | 项 | 时间点 | 责任角色 | 证据形态 |
| --- | --- | --- | --- | --- |
| 1 | **同模块复用声明** | 第 10 步 `feat(chat-ws)` 提交时 + 任务级审查 | 实现代理(声明)、任务级审查代理(核对) | 提交信息含声明段;生产模块 docstring(A1);「生产 Gate ↔ E1@4bfb178b diff=零或仅声明变更」的对比记录 |
| 2 | **int5 真实 barrier 复核场景⑥** | int5 阶段(总验收前;不要求在 G1 前倒置) | int5 验证代理 | 真实 MySQL RR + 真实 Socket.IO + `threading.Barrier(2)` 复核 S6a(关门先赢:零帧)/S6c(提交先赢:恰一帧且 `t_put<t_bump`);**追加条目**:RR 旧快照 × 权威读(验证 ③ 推演:权威读 RC 连接可达 S6b 拒绝;人为构造旧快照路径由 epoch/closed_users 兜底拒绝) |
| 3 | **第 6 步接缝交叉审查** | 第 6 步接缝审查 | 接缝审查代理 | 对照表:E1 判定表 20 项(N1/N2/S1/S1b/S2/S3/S4/S4b/S5a/S5b/S5c/S6a/S6b/S6c/B1/B2/S7/S8/S9/S10)↔ 生产代码/测试逐项指认(位置+等价性说明) |
| 4 | **允许·禁止清单逐条对齐** | 第 10 步代码审查(首查)+ 第 6 步接缝复核(复查),两次 | 实现代理自查、审查代理复核 | ④ D1-D3 逐条勾选记录(附 grep 审计输出) |

四处打勾缺一不得判生产门控通过(R9/be-4);四项证据独立留痕,不得互替。

int5 场景⑥联调用例建议(供 int5 卡引用):双真实客户端 A/B 各持有效 JWT;barrier 同步 T1(走完 phase① 后阻塞)与 T2(审核事务:锁用户行 → close_gate → UPDATE banned → commit → open_gate);跑「关门先赢」与「提交先赢(注入慢 emit 窗口)」两个先后;断言零误投递、无补发、`t_put < t_bump` 记录;再以 A 断连重连(新 SID)复核世代拒绝(场景④交叉)。

---

## ⑥ 开放项与归属(汇总)

| 项 | 开放内容 | 归属阶段 | 出口判据 |
| --- | --- | --- | --- |
| R1 | 受控面纪律维持 | 第 10 步验收 + 第 6 步接缝 | ④ 清单全勾 |
| R4/N-3 | 粒度决策(本文档 ②)**须用户拍板(D1)**;落地后误拒监控 | 决策点 → 第 10 步 | 用户确认粒度;上线监控接入 |
| N-4 | 权威读方案(本文档 ③ 建议 RC 独立连接)落地 + int5 验证 | 第 10 步实现 + int5 | RC 连接实现;int5 追加条目 PASS |
| R5 | 四处打勾 | 第 10 步 / int5 / 第 6 步 | ⑤ 表四项证据齐 |
| (继承)R2 落地、清单对齐 | 第 3 轮已出账的生产落地义务 | 第 10 步 | C2/S9 模式失败注入测试 |
| 不变义务 | 单进程硬门禁;多 worker/多实例无共享门控禁止上线(未证明项 5) | 部署约束 | — |

---

## ⑦ 须用户拍板的决策点

| # | 决策点 | 推荐 | 备选与代价 |
| --- | --- | --- | --- |
| **D1** | **epoch 粒度**:保持全局 vs 改每用户 | **保持全局**(②2.5:常规误拒 2.2%、fail-closed 无数据损失、不动已审模型) | 改每用户:误拒归零,但=偏离已审 Gate 模型=**重跑 E1 六场景+变异验证+独立审查**,一个实验周期以上 |
| **D2** | 权威读实现:独立连接 READ COMMITTED 当前读 | **采纳**(③:S6b 路径生产可达;项目 fresh 先例;禁用 FOR UPDATE 防锁外等行锁) | 维持 RR:依赖 closed_users+epoch 双防线兜底,S6b 不可达、epoch 拒绝面变大(②2.3 D=20ms 形态),不推荐 |
| **D3** | R7/P2.4「拒绝或完整重试」取哪条 | **取「拒绝」**(与 ⓔ 单次尝试一致;补偿=客户端权威重拉,机制既有) | 「完整重试」:超出 E1 已验证范围,关门窗口内重试必再撞 closed_users 形成无效循环,须另行验证 |
| **D4** | 误拒监控阈值与改粒度触发条件 | `REJECTED_EPOCH` 率**持续 >5%** 或规模超实验形态一个量级(>500 连接/进程或管理事务 >10/s)即立项每用户 epoch 并重跑 E1 | 自定阈值;不设监控(不推荐——R4 出账义务含重试策略评估,监控是其闭环) |
| **D5** | 本文档入库方式 | 按硬边界**未 git 提交**,由用户决定是否纳入版本库 | — |

---

## 附:证据索引

- 基线回归:`/tmp/b5_ws_recon/` 副本(与 b5be@`6e2c2298` 逐字节一致)20/20 PASS、rc=0、Redis db4 `0→0`;四轮提交 `f7d05059`/`4bfb178b`/`51928305`/`f45ec51d` 均在 HEAD 祖先链。
- 误拒探针:`/tmp/b5_ws_recon/probe_epoch_reject.py` + `probe_full_run.log` + `probe_results.json`(14 组 JSONL);真实校准:`/tmp/b5_ws_recon/probe_real_calib.py` 及两次运行输出(端口 5010 用后无监听复核)。
- 源码行号:全部相对 `campus_backend/scripts/b5_ws_gate_proto.py` @ `4bfb178b`(b5be HEAD `6e2c2298` 内容一致)。
- 前端佐证:`.worktree/b5fe/campus_frontend/src/pages/chat/ChatWindowPage.tsx` :188 / :202-215 / :546 / :561。
- 计划依据:`docs/plan/backend/05-管理模块.md` E1 节 :53-67、P2 修订 :36-51(:42/:43/:44)、:107、:221;`docs/plan/05-管理域.md` R7 规则 3(:64)、规则 1(:71)。

> **效力声明**:本方案为对账评估,经用户确认后方可指导第 10 步 `feat(chat-ws)` 生产实现;**确认前不得开工 WS 生产实现**。评估全程只读 b5be 分支 + /tmp 副本实验,未修改任何分支文件。
