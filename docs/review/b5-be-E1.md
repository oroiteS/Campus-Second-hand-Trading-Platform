# b5be E1 出站门控原型实验 · 独立审查报告

- 审查对象：分支 `feat/be/b5-admin-core` @ `f7d05059464a3ae13391acb66206dabbcab0a456`（工作树干净）
- 被审文件：`campus_backend/scripts/b5_ws_gate_proto.py`（1345 行）、`docs/review/b5-门控原型.md`（145 行）
- 审查代理：独立实例，未参与 E1 开发与实验；只读审查 + 变异/复跑验证 + 本报告落盘与提交
- 对照依据：`docs/plan/backend/05-管理模块.md`「E1 出站门控原型实验」节及「传输边界补充」、P2 修订第 4 点、「presence 裁定与验收补充」节；`docs/plan/05-管理域.md` R7 规则 3；负例提交 `52a6c0ed`
- 环境约束遵守：未修改被审两文件；变异全部在 `/tmp/e1_audit_mutants/` 副本运行（工作树零留痕，`git status --porcelain` 复核为空）；未安装任何包；未 git reset/clean

---

## A. 六场景覆盖完整性（对照任务卡逐条）

| # | 任务卡要求 | 脚本实现（行号） | 回执 | 说明 |
| --- | --- | --- | --- | --- |
| ① | 注入 `emit` 回调：monkeypatch 使 `emit(to=sid)` 回调触发 `join_room`/`disconnect`/再入 `emit`，观察重入/死锁/绕过 | `scenario_1`（b5_ws_gate_proto.py:763-827）：注入点 `_send_eio_packet`（:770,:796，位于门控 emit 调用栈内），注入递归 `deliver_with_snapshot`（:776-780）、`server.disconnect`（:781-786）、同栈裸 `sio.emit`（:787-793）；断言无死锁（:805 `elapsed < 5.0`）+ `REJECTED_RECURSIVE`（:806） | ✅（含 ⚠️ 小缺口，见新问题 N-1） | `join_room`（enter_room）仅在第 1 轮 naive 锁探针 N1（:717）出现，**门控锁内未单独注入 join_room 实测**。disconnect 与再入 emit 的锁内注入真实且判别力经变异验证。非缩水、非偷换概念，属覆盖面小缺口 |
| ② | 注入 `disconnect` 回调：门控持有期间对同一 sid `disconnect()`，断言不投递且注册表一致 | `scenario_2`（:830-864）：注入点为锁外窗口权威读包装（:839-846），断言 `REJECTED_CLOSED`（dead mark）+ reaper 后 `alive=False`/gen 递增（:853-856）+ 帧 delta=0（:860） | ✅ | 注入时机是「锁外窗口」（phase ① 与 ③ 之间），非物理锁持有中；报告 S2 行（b5-门控原型.md:70）如实声明「锁外窗口注入」。锁内注入 disconnect 由 S1（:781-786，emit 栈内）覆盖。两者合并覆盖任务卡语义，无未声明偷换 |
| ③ | 双失败：`disconnect` 与 `leave_room` 同时失败（mock 抛异常），断言该 SID 零下行 | `scenario_3`（:867-924）：mock 两函数抛异常（:880-886），直接调用确认 2 次抛出（:891-899），手工 quarantine 先行（:873-875），断言 `REJECTED_QUARANTINED` + 零帧（:906-908）+ 另一 SID `DELIVERED`（:910-915） | ⚠️ | mock「双失败」是**直接调用注入函数**确认抛出，非库内部清理链路真实调用失败；「清理失败 → quarantine」的转换为手工布置而非被测代码路径。报告 S3 行写「quarantine 先行」声明了顺序，但未声明该转换是布置。零下行结果断言真实（对 quarantine 检查有判别力）。见新问题 N-2 |
| ④ | ABA：断开→重连同/新 sid 世代判断，旧投递不落新连接 | `scenario_4`（:927-970）：S4 真实 `disconnect()`+重连（:936-941），断言 `REJECTED_GENERATION`（:950）+ 新连接零帧（:945）+ `new_sid != a_sid`（:951）；S4b 同字面复用模块级模拟（:957-963），断言 gen 递增 `g2 > g1` + `REJECTED_GENERATION`（:966） | ✅ | 真实库分配新 sid，同字面复用只能模块级模拟——脚本注释与报告 S4b 行均如实声明「simulation at module level」（b5-门控原型.md:73）。世代绝不复用/回退被断言钉住 |
| ⑤ | 门控窗口内注入 ≥ 阈值延迟，按失败处理且不阻塞其他 SID | `scenario_5`（:973-1076）：S5a `ProxyQueue` 注入 600ms 慢提交（:1003-1004，`INJECT_SLOW_CS=0.6 >= T_CS=0.5`，:60,64），watchdog 丢弃（:466-476）→ `REJECTED_TIMEOUT_DISCARDED` + put delta=0 + 另一 SID `REJECTED_LOCK_TIMEOUT` 且 `elapsed < T_LOCKWAIT+0.2`（:1012-1015）；S5b 真实 ping 超时无 monkeypatch（:1024-1041）；S5c 权威读 1.5s > T_DB（:1043-1076） | ✅ | 任务卡字面只写「≥ 阈值」，报告钉死 T_CS=500ms/注入 600ms（b5-门控原型.md:52,124）合理——阈值不钉死则判定不可执行。`watchdog 是模型级兜底、真实库 put 前无任意延迟注入点`的边界在未证明项 3（b5-门控原型.md:130）**如实声明**。S5b 真实库静默路径 + S5c 锁外超时为超出任务卡最低要求的增益 |
| ⑥ | 双线程 Barrier：T1 快照→barrier 阻塞→T2 ban 提交+bump→放行 T1 重验→断言拒投；另含 emit 期间 bump 变体 | `scenario_6`（:1079-1190）：S6a `threading.Barrier(2)`（:1095），T1 = `phase1_snapshot` → `b1.wait` → `b2.wait` → stale 权威读 → `phase23_commit`（:1098-1104），T2 = `b1.wait` → `mark_banned` → `close_gate([])` bump → `b2.set`（:1106-1110）；断言 `REJECTED_EPOCH` + 零帧（:1119）。S6c 变体：T2 经 `on_lock_acquired=t2.start` 在 T1 持锁 emit 时启动关门（:1152-1157），注入 0.3s 慢 put（:1148）；断言 `DELIVERED` + 恰一帧 + `t_put < t_bump`（:1168-1171） | ✅ | **Barrier 双线程结构与任务卡逐要素一致**（读代码确认：T1 完成快照并释放锁后在 b1 阻塞；T2 过 b1 完成 ban+bump 后 b2 放行 T1；T1 用 `read_stale` 钉死「权威读是旧的」，迫使重验承担拒绝责任）。`close_gate([])` 空 users 纯 bump 使拒绝归因唯一化（epoch 比较，:1088-1090 注释）。无缩水 |

**传输边界两种先后**：

- 关门先赢（B1）：复用 S6a 证据——关门/bump 赢得锁序后无 MESSAGE put（`message_puts_between` delta=0，:1011,1032 计数自 `CountingQueue.put`，:125-147，即物理提交点）、重验拒绝、客户端零帧（:1183-1189）。✅ 真实。
- 提交先赢（B2）：`t_put`（CountingQueue.put 记录的 `real_put` 时间戳）、`t_bump`（`close_gate` 持锁内返回 `tnow()`，:442）、`t_recv`（客户端 collector 收帧时间戳，:241-243）三个测量均为真实仪器记录，非推算；复跑实测 `t_put=11.569993 < t_bump=11.570238 <= t_recv=11.5706…`。断言强制 `t_put < t_bump`（:1168 `commit_first`），`t_bump <= t_recv` 记录于日志而非断言（帧到达由 `got`+`total==1` 断言，:1171）——测量真实可信。✅
- 「帧不可撤回、接受为历史信号」的语义与任务卡传输边界补充逐字对齐（b5-门控原型.md:81,114-115 引 `Socket.close` 只置标志 + `queue.put(None)`，已 put 帧仍被 writer 发出——机理经本审查对库源码核验属实，见 C 节）。

**结论 A**：六场景全部真实实现，无缩水、无未声明的偷换概念；两处小缺口（场景① join_room 锁内注入、场景③ 清理失败→quarantine 转换布置）分别见新问题 N-1/N-2。

## B. ⓐ–ⓔ 判定逐项核验

| 项 | 报告声明 | 实际证据核对 | 回执 |
| --- | --- | --- | --- |
| ⓐ | 「检查至投递无绕过：通过」，边界声明：同线程锁内 emit 调用栈上裸库调用守卫无法区分（S1 实证放行），由受控 handler+清单排除（b5-门控原型.md:106,119,129） | 业务线程绕过被拦截有实证（S1b `GateBypassError`，:819-827）；并发窗口/异常/回调/跨 SID 交错均有对应场景（S6a/S1/S2/S3/S5a）。但「无绕过」在运行时仅覆盖**受控调用面**：TLS 令牌在同线程共享（:355-361,566-570），门控 emit 栈上任何代码（含库内部回调）都可借用令牌裸 emit——S1 的 `seen["naked"]="passed (same-stack token shared)"` 是实证 | ⚠️ 成立（含边界，须登记保留项，见最终判定 R1） |
| ⓑ | 「锁内不触发可重入回调：通过」+ 允许·禁止清单逐条（b5-门控原型.md:87-102） | S1 递归 deliver → `REJECTED_RECURSIVE`（holder==tid 检查，:509-512）；注入 disconnect 的同步回调以受控 handler（O(1) 无锁标记，:452-455,677-680）无害化；真实 ping 超时同路径（S5b）。清单五允许/四禁止与代码逐一对应（核对 :89-93 允许项均有实现，:97-100 禁止项脚本未违反） | ✅ 与证据匹配，无过度声明 |
| ⓒ | 「双失败与 ABA 零误投递：通过」 | S3 `REJECTED_QUARANTINED`+零帧+隔离；S4 真实断开重连 `REJECTED_GENERATION`+新连接零帧；S4b 同字面复用同判。全部断言含帧计数 delta==0 | ✅ 与证据匹配 |
| ⚙ⓓ | 「超时路径有确定结果：通过」 | 四条路径终态确定：S5a watchdog 丢弃（put 前止损）、S5b 真实 ping 超时（post-emit 兜住库静默分支）、S5c 权威读超时、S7 Redis 故障；均零投递且其他 SID 有界 200ms 得到终态（:1015 断言 `elapsed < T_LOCKWAIT+0.2`） | ✅ 与证据匹配 |
| ⓔ | 「场景⑥零误投递且无事后补发：通过」 | S6a 拒投零帧、S6c 恰一帧；「结构上不可能事后补发」经代码核实：`deliver_with_snapshot` 单次流程，无重试/补发队列（:595-600）；REJECTED 任务 put delta=0 有 LEDGER 实测 | ✅ 与证据匹配 |

**对 ⓐ 的独立判定**：任务卡 ⓐ 要求「能证明检查至投递之间无绕过」。在应用层包装（不修改库）的实现下，「同线程锁内 emit 调用栈上的裸库调用」在运行时原理上不可区分——除非修改 python-socketio/engineio 内部或限制 emit 入口到库内部令牌，任何应用层守卫都存在该残余面。E1 的证明方式是「结构受限调用面（守卫拦业务线程，S1b）+ 受控 handler 纪律（handler 只标记，S1/S5b 实证其无害）+ 清单逐条排除 + 接缝交叉审查兜底」。评估：该组合在**原型级定位**（R9/be-4「原型通过 ≠ 生产门控正确」，生产另有四处打勾）下是任务卡可接受的证明方式——任务卡要求的是模型可行性证明而非生产级运行时强制，且报告把该边界同时写入 ⓐ 边界与未证明项 2，处理诚实。**但「通过」必须附带保留项登记**：ⓐ 的「无绕过」=「受控面内无绕过」；生产实现若新增任何锁内调用点、或 handler 未遵守清单，该结论即失效——这正是未证明项 6 的四处衔接义务。不构成阻断（报告未夸大：S1 放行被如实记录为边界实证而非掩饰）。

## C. Gate 模型实现审查（代码级）

**G1 单锁串行化** ✅
- 快照（:507-529）与重验+物理提交（:552-592）为同一把非重入 `threading.Lock` 上的两次临界区；**重验与 emit（物理提交 `queue.put`）在同一临界区内**（:559 重验 → :568 emit），关门 `close_gate`（:437-442）持同一锁 bump → 提交与关门全序互斥，S6c 实测 close_gate 阻塞至提交完成后获得锁（t_put < t_bump）。
- epoch 四处递增（register :425、unregister :434、close :441、open :448），无任何递减路径；S4b 实测 gen 1→3 绝不回退。✅
- fail-closed 方向：`acquire(timeout=T_LOCKWAIT)` 失败即拒绝（:513-516,552-555）；权威读异常/非 active 一律拒绝（:539-550）。

**G2 断连回调无锁化** ✅
- 受控 handler `on_disconnected`（:452-455）仅字典单向写 + 入队，O(1) 无锁无重入——与第 1 轮死锁负例（持锁 emit → engineio 同步回调 → 重取锁卡死）对照，机理消除点真实。库源码核验：`engineio/socket.py:117-130` `close()` 确以 `run_async=False` 同步触发 disconnect。
- reaper（:457-463）持锁 `unregister_generation` 转换世代（alive=False + gen+1 + epoch+1）；竞态安全：dead_marks 无锁写/锁内读在 CPython dict 原子性下无不一致读；标记单向不撤销。
- N1 探针 handler 覆盖/恢复正确：`socketio/base_server.py:125` 为覆盖式注册（`self.handlers[namespace][event] = handler`，本审查核验），:760 恢复受控 handler 有效，无探针残留。

**G3 post-emit 检查** ✅
- `Socket.send`（`engineio/socket.py:72-80`，本审查核验）ping 超时分支 `return` 无 put 无异常无返回值——「裸 emit 返回不可读作提交成功」的机理成立；post-emit `closing/closed/None` 检查（:575-581）方向为 fail-closed（可能误拒在途帧、绝不误报成功），S1 外层 deliver 与 S5b 双向实证。另一条静默丢包路径（eio sockets KeyError）由同一检查与 `sock is None` 分支兜住。✅

**G4 守卫** ✅（含已声明边界）
- 包装点选择正确：`SocketIO.emit` → `server.emit` 单一必经点（S1b 拦截 `fixture.sio.emit` 实证链路），TLS 令牌同线程 `enter_internal/exit_internal` 对称置于同一临界区（:566-570）。
- 可绕过面两处，均已在报告声明：同栈令牌共享（未证明项 2）、`Socket.send`/`eio.send` 以下层入口（禁止清单 4 + 未证明项 2）。无未声明的额外绕过面。

**阈值与 watchdog** ✅（一处轻微不一致 ➖）
- T_CS=0.5/T_LOCKWAIT=0.2/T_DB=1.0（:60-62）均被断言直接引用；**T_WAIT=3.0（:63）钉死但无任何断言引用**（各 `wait_for` 硬编码 3.0/5.0，:250,1116-1117 等）——一致性小瑕疵，不影响判定（见 F-N-5）。
- watchdog（:466-476）10ms 轮询持 `cs` 引用置 `discarded`，经注入队列的 `discard_fn` 在真实 put 前抛 `GateDiscarded`（:200-205）——S5a 断言 put delta=0（:1012）能抓住 watchdog 失效（若 watchdog 未跑，0.6s 后真实 put 发生 → 断言失败）。判别力真实。

**脚本自身并发正确性 / 恒真断言排查** ✅
- 未发现恒真断言。逐项核验判别力：每个 PASS 断言都绑定「特定终态 + 物理 put/帧计数 delta」，并经 D 节变异实证（三个变异分别使 S5b、S6a+BOUNDARY-1、S4+S4b 翻红）。
- 时序脆弱点排查：S5a 断言余量（0.2s 锁等待 vs 0.2+0.2 上限）、S5c `fast_elapsed < 1.0` vs 实测 0.00s、S1 `elapsed < 5.0` vs 实测 0.00s——余量充分，低 flaky 风险；报告声明连续 3 次 18/18，本审查复跑亦一次通过。
- `ensure_live_connection`（:259-281）消除跨场景连接状态污染；LEDGER 锁内追加（:103-105）无竞态；`inject_proxy_queue` 嵌套处理（:221-223）与 finally 恢复（:1009-1010,1159-1160）配对完整。

**模型级观察（非缺陷，登记备查）**：`_recheck` 的 epoch 比较为**全局 epoch**（:499-501）——任何会话的注册/断连/开关门 bump 都会使其他无关投递的 phase ③ 重验拒绝（fail-closed 误拒）。R7 语义允许全局单调 epoch，方向安全，但生产投递误拒率与重试策略未评估，见新问题 N-3。

## D. 实验判别力变异验证（/tmp 副本，工作树零留痕）

三个变异均在 `/tmp/e1_audit_mutants/` 副本运行（生成后逐个执行，副本留存于 /tmp 不在仓库内；运行后 `git status --porcelain` 为空，`git diff` 为空——**零留痕复核通过**）：

| 变异 | 改动点 | 翻红断言 | 实测结果 |
| --- | --- | --- | --- |
| 变异① | 移除 post-emit `closing/closed` 检查（原 :575-582），改为无条件 `DELIVERED` | **S5b real ping-timeout FAIL**（期待 `REJECTED_CLOSED_UNCERTAIN`，实际 `DELIVERED` 且 `MESSAGE puts delta=0`——「把 emit 返回读作提交成功」的错误模型被检出） | `NOT PASSED (1 failing checks)`，退出码 1 |
| 变异② | 移除 `_recheck` 的 epoch 比较（原 :499-501） | **S6a FAIL**（T1 陈旧权威读 active 通过重验 → `DELIVERED` 误投，期待 `REJECTED_EPOCH` 落空）+ **BOUNDARY-1 连带 FAIL**（复用 six_a_ok） | `NOT PASSED (2 failing checks)`，退出码 1 |
| 变异③ | 移除 `_recheck` 的 generation 比较（原 :487-489） | **S4 FAIL + S4b FAIL**（期待 `REJECTED_GENERATION` 落空；即使 `alive=False`/`not connected` 兜底仍拒投，断言仍检出「世代防线缺失」） | `NOT PASSED (2 failing checks)`，退出码 1 |

结论：三个变异全部翻红，且各自钉住的正是对应防线的断言（S5b↔G3 post-emit、S6a↔epoch 重验、S4/S4b↔世代比较），判别力实证成立。变异①翻红点是 S5b（S1 断言不含外层 deliver 终态，故 S1 不翻红——与代码核验一致）。

## E. 独立复跑

- 命令（工作目录 `campus_backend`）：`PYTHONPATH=. timeout 280 /Users/.../campus_backend/.venv/bin/python -u scripts/b5_ws_gate_proto.py`（报告命令的绝对路径展开）
- 运行前：5010 端口无监听（`lsof` 空）✅
- 结果：**18/18 PASS，退出码 0**，`E1 ROUND-2: all scenario checks passed (model-level; prototype pass != production gate correctness)`；全程约 18s
- 结束隔离（脚本自带 + 独立复核）：Redis db4 键 `0→0` ✅、MySQL `campus_trading` `b5be-` 前缀表 `0→0` ✅、`non-daemon threads left=[]` ✅、运行后 5010 无监听（`lsof` 空）✅、无残留进程（三个变异进程均已同步结束退出）✅
- 与报告判定表逐项一致（N1/N2/S1/S1b/S2/S3/S4/S4b/S5a/S5b/S5c/S6a/S6b/S6c/B1/B2/S7/S8）。复跑可复现性成立。

## F. 合规与留痕核验

- **提交范围** ✅：`git show f7d05059 --stat` 仅两文件（脚本 +1405/-… 与报告 md 121 行改动）；`git diff 52a6c0ed..f7d05059 --name-only` 仅该两文件；无业务代码、无依赖清单变更（无 requirements/pyproject/uv.lock 改动）、无白名单外文件（文档/脚本产物恰在白名单两张表的产物列内）。
- **负例保留** ✅：`docs/review/b5-门控原型.md:3-37` 第 1 轮负例全文保留（含 `52a6c0ed` 死锁机理、退出码 1、传输边界未证明等表述），符合「负例全文保留」要求。
- **未证明项清单（7 条）完整性** ✅：逐条核对报告 :126-134，与脚本实际边界一致（权威模拟、守卫覆盖面、注入钩子、post-emit fail-closed、单进程、四处衔接、未覆盖场景均属实、无掩饰性表述）。
- **本审查发现的未声明假设/边界（新问题清单）**：

| 编号 | 级别 | 内容 | 定位 |
| --- | --- | --- | --- |
| N-1 | 【建议】 | 场景①的 `join_room` 回调未在**门控锁内**注入实测：`enter_room` 仅出现在 N1 naive 锁探针（脚本 :717），门控锁内只注入了递归 deliver/disconnect/裸 emit。锁内禁止清单含 `manager.enter_room`（报告 :98）但无对应 S 级实测。生产对齐清单时应补一条锁内 join_room 注入验证或在衔接声明中引用 N1 | 脚本 :763-827、报告 :87-102 |
| N-2 | 【建议】 | 场景③的「清理失败 → quarantine」转换为**手工布置**（脚本 :873-875 先置 quarantined），mock 双失败仅为直接调用确认抛出（:891-899），真实清理链路（reaper/收尾线程调 disconnect/leave_room 失败 → 置 quarantine → 拒投）未端到端演练。生产实现须自行落地该转换路径并补测；E1 未为其提供可复用模板。报告声明了「quarantine 先行」但未声明「布置而非被测路径」 | 脚本 :867-924、报告 :71 |
| N-3 | 【建议】 | 全局 epoch 的保守误拒面：任何会话的注册/断连/开关门都 bump 全局 epoch（脚本 :425,434,441,448），无关投递在 phase ③ 一律 `REJECTED_EPOCH`。方向 fail-closed 安全，但生产误拒率与重试/退避策略未评估，报告未讨论 | 脚本 :483-504 |
| N-4 | 【建议】 | S6b 判定对**模拟权威源强一致读**的依赖：`read` 返回 `users` 实时值（:323-329），T1 必然看到已提交的 banned；真实 DB RR 下若 T1 读时点早于 T2 commit 则读不到 banned，届时仅剩 epoch 重验防线（该防线已由 S6a 钉住）。未证明项 1 已涵盖「SQL 语义未验证」，本条为点名强调 S6b 结论不可外推到真实 DB 时序 | 脚本 :1128-1142、报告 :128 |
| N-5 | 【建议】 | 两处一致性瑕疵：`T_WAIT=3.0` 钉死（:63）但无断言引用（wait_for 硬编码）；报告两处写 `engineio/socket.py:78`（b5-门控原型.md:48,114），实测 `queue.put(pkt)` 在 **:77**（本审查核验）——机理不受影响，建议勘误 | 脚本 :63、报告 :48,114 |

- 报告未输出 .env/凭据 ✅（Redis/MySQL 凭据从既有环境配置读取，脚本与报告均未回显）。

## 最终判定：**有保留通过**

依据：
1. 六场景（含场景⑥ Barrier 双线程核心竞态与两种传输边界先后）全部真实实现，无缩水；18/18 检查 PASS 经本审查独立复跑复现（退出码 0、结束隔离干净）。
2. ⓐ–ⓔ 五项判定与脚本证据逐项匹配，无过度声明；三个独立变异（post-emit 检查、epoch 重验、世代比较）全部翻红，实验判别力实证。
3. ⓐ 的「无绕过」在受控调用面内成立且边界诚实声明——按 R9/be-4「原型通过 ≠ 生产门控正确」，E1 的定位是模型级可行性证明，该证明方式可接受，但须以下列保留项登记入账：

**保留项（登记义务，进入第 10 步 `feat(chat-ws)` 前必须对账）**：
- R1：ⓐ 成立范围 = 受控面内（守卫 + 清单纪律 + 接缝审查）。生产必须保持「全部下行经门控模块」；任何新增锁内调用点、或断连 handler 偏离「只标记」纪律，即视为偏离清单，重跑 E1。
- R2：生产实现须补「清理失败 → quarantine」转换路径（E1 为手工布置，无模板），并配失败注入测试。
- R3：生产对齐清单时补门控锁内 join_room 注入验证（或在衔接声明中显式引用 N1 naive 探针证据并论证等价性）。
- R4：生产实现须评估全局 epoch 误拒率与重试策略（含重试不得变为补发的约束——单次尝试语义必须保留）。
- R5：int5 真实并发复核（barrier 重验场景⑥）、第 6 步接缝交叉审查、生产复用声明四处打勾缺一不可——E1 通过不传递为生产正确（报告已声明，本审查确认其必要性）。

**未通过项**：无。

> 本报告为独立审查结论，审查过程未修改被审文件；变异副本位于 `/tmp/e1_audit_mutants/`（仓库外），b5be 工作树在审查全程保持干净（提交前 `git status` 复核仅含本报告新增文件）。

---

## 复核 · 第 3 轮补齐（R2/R3/N-5）

- 复核对象：`4bfb178b`（父 `51928305`，仅两文件：脚本 +236/-14 行级改动与报告 +70/-2；`git diff 51928305..4bfb178b --name-only` 核验无白名单外文件）。同源独立复核，聚焦增量。
- **S9（R2/N-2）链路真实性：✅**。注入点经库源码核验属实——`Server.disconnect`（`socketio/server.py` disconnect → `manager.disconnect`）→ `basic_disconnect`（`socketio/base_manager.py:95-110`）逐房间循环调用 `basic_leave_room`（:103），内部**不经过** `Manager.leave_room` 透传（开发侧说明属实，第 2 轮 S3 直接调用注入函数确实掩盖了该层）。链路五环全部真实：库内抛出 RuntimeError（`rooms=['b5be-q-room']` 实测）→ 尾线程 catch → 新增受控 API `Gate.mark_quarantined`（脚本 :481-495，锁内 O(1) 单向，与断连 handler 同纪律）→ reaper 持锁转世代（gen 1→2 实测）→ 投递 `REJECTED_QUARANTINED` 零帧 + 失败隔离。非预置标记（与第 2 轮 S3 :873-875 手工布置对照明确）；报告如实记录首跑误包装透传层未命中的修正过程。
- **S10（R3/N-1）五维断言非恒真：✅**。in_cs（holder==tid）、锁重入探针（acquire(blocking=False) 必须 False）、join completed、无死锁（elapsed<5.0）、零误投递（目标恰 1 帧 + 被 join SID 零帧）+ 房间副作用可观测（get_participants 含 b_sid）+ 锁外清理——每一维都可独立翻红；负控 m3（注入裸 emit→被 join SID delta=1）经报告记录佐证「零误投递」维判别力。机理注记经核验属实：`base_manager.py`/`manager.py` 均无 Lock/threading 字段（本审查 grep 为空），「锁内 join_room 风险是共享房间状态变更而非死锁」成立；禁止清单条目 2 维持禁止并获得首次 S 级实测依据，处置（维持禁止+记录依据）合理。
- **`_recheck` 检查前移无新风险：✅**。generation 检查仍在最前（S4/S4b 判定不变）；第 2 轮 S3（quarantined 且 alive）命中同一 quarantined 分支、终态不变（复跑回归确认）；S2（无 quarantine）走 alive 分支不变；S5b（无 quarantine）走 dead_marks 分支不变；S9 的「quarantined+转世代后同代投递」正是前移所修复的洗白路径。语义上 quarantine 是更具体可疑态、优先报告合理。全量回归 18 项保持 PASS 复跑证实无回归。
- **负控可信：✅（抽查 2 个自行复现）**。m2（quarantined 移回 alive 后）：S9 FAIL→`REJECTED_CLOSED (record not alive)` 洗白，退出码 1；m1（删除 mark_quarantined 调用）：S9 FAIL→`marked=False`+`REJECTED_CLOSED`，退出码 1。均与报告负控记录一致；/tmp/e1_r3_review/ 副本运行，`git status --porcelain` 复核工作树零留痕。
- **勘误一致性：✅**。脚本两处 `:77` 引用正确（模块 docstring :12、CountingQueue docstring :152），残留 `:78` 仅存在于勘误说明文本；报告 :78 残留仅两处且均为勘误上下文（:48 勘误注记、:204 N-5 节）。本审查独立核验 `engineio/socket.py:77` 为 `self.queue.put(pkt)`、:78 起为 logger.info——勘误正确。
- **未扩散：✅**。diff 9 hunks 全部过目：docstring/CountingQueue 注释、mark_quarantined 新增、_recheck 顺序、scenario_9/10 新增、main 挂载、verdict 文案 round-2→round-3。守卫（G4）、阈值（G5）、全局 epoch、模拟权威源、投递三段流程均未改动——R1/R4/R5 与 N-3/N-4 留账范围未变，判定结构（原型级有保留通过）未被本轮改动。
- **独立复跑：✅ rc=0**。运行前 5010 无监听；**20/20 PASS**（18 项回归 + S9 + S10），`E1 ROUND-3: all scenario checks passed (model-level; prototype pass != production gate correctness)`，约 18s；运行后 5010 无监听、无残留进程、Redis db4 `0→0`、`b5be-` 表 `0→0`、`non-daemon threads left=[]`。S9/S10 实测行与报告判定表一致。
- **复核结论：通过（维持「有保留通过」判定结构）**。R2/R3 在实验层面已补齐且链路真实、判别力实证；N-5 勘误正确。R2/R3 相应出账（生产实现仍须按 S9 模式落地「收尾线程 catch 清理失败 → mark_quarantined」路径，并按 S10 依据维持锁内禁止房间操作）；R1/R4/R5 与 N-3/N-4 继续留第 10 步对账，R9/be-4 四处打勾义务不变。
