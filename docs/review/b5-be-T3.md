# b5be 任务级审查报告（T3 · 第 10 步 feat(chat-ws) WS 生产门控）

- 审查对象：`.worktree/b5be`，分支 `feat/be/b5-admin-core` @ `2b3f0120`（开工核验：`git rev-parse` 一致、`git status --porcelain` 干净）
- 审查范围：增量 `ab0e044b..2b3f0120`，恰 4 提交 / 8 文件（全部 `campus_backend/`）；基线 = T2-R2 换审通过（`ab0e044b`，pytest 1055/0/0），不重复审
  - `465af3cd` 门控生产模块迁入 `common/socketio.py`＋`SID_USER_REGISTRY` 注册表迁移＋S9 sweep/quarantine＋D4 统计（1 文件 +797/−1）
  - `4e1d9469` 握手五步链＋登记 join 串行窗口＋全出站逐 SID 门控接线（3 文件 +392/−135）
  - `f4bec53e` 管理事务关门/开门 R7 规则 3 接线（2 文件 +99/−39）
  - `2b3f0120` 并发与故障测试增补＋存量断言按冻结契约 v0.3.0 适配（2 文件 +891/−80）
- 审查代理：T3 全新独立审查实例，未参与开发与前置轮；只读审查（仅本报告文件落盘提交），变异抽验均在被审工作树临时执行并当场还原；未改动任何代码/契约/docs/E1 三件/原型脚本/既有报告；未装包；未 git rebase/amend/reset/clean；未触碰主仓与其他工作树；未读取/输出 `.env` 全文或凭据（仅 shell 变量传递）
- 对照依据（按序精读）：`docs/plan/backend/05-管理模块.md`（第 10 步、R6 WS 规格、§链.3、§链.8/R7 锁序、§6 白名单、四处衔接、验收标准、P2 第 4 条逐事件门控流程）、主仓 `docs/plan/b5-ws-对账方案.md`（D1–D4 拍板 + ④节 13 条纪律清单 + ⑤ R5 四处打勾 + ③ N-4 衔接方案）、`docs/review/b5-门控原型.md`（允许·禁止清单 + 第 3 轮更新）、`docs/review/b5-be-E1.md`（保留项 R1–R5）、`campus_backend/scripts/b5_ws_gate_proto.py` @ `4bfb178b`（逐段对比基线）、`docs/api/websocket-事件.md` v0.3.0、`docs/review/b5-be-T2.md`（T2-R2 章节，边界确认）、主仓 `docs/plan/00-项目规范.md`（分级标准）

---

## 结论

**通过（0 阻断 / 0 建议 / 4 微备注不计数）。**

- E1 复用与清单对齐：`Gate`/`Rec`/`Delivery`/`EmitGuard`/`GateBypassError` 与原型 @`4bfb178b` 逐段对比属实——`_recheck` 八步检查序（generation → quarantine 前移 → alive → dead_marks → closed_users → epoch → is_connected）、锁/epoch 四处 bump、quarantine 前移、dead_marks 单向、watchdog、守卫 TLS 语义、阈值 G5 全部逐字保持；开发声明的 11 条变更点逐条审读，**全部判定为「声明内等价变更」，无一构成模型偏离，不触发重跑 E1**（4 条微备注见下）。
- 锁内纪律独立审计成立：门控临界区内零 DB/Redis/网络/time.sleep/房间操作/断连操作/用户回调重入/下层 send 直调；业务代码零裸 socketio emit（全量 grep 复核）。
- D1–D4 独立验证全部落实；6 裁量点逐项独立判定全部成立（裁量①契约受众适配判定为**等强、依据充分、无静默变更**）。
- 独立复跑全绿：ruff **All checks passed**；pytest **1081 passed / 0 failed / 0 skipped**（277.07s，`TMPDIR=/tmp` 直调 `.venv/bin/python`）；`b5be-` 前缀 **18 表**在位（逐表核对）；5010/5180 无监听、无残留进程；工作树干净。
- 三处独立变异「恰红 → 还原绿 → `git status` 零留痕」闭环（S9 quarantine 转换 / epoch 重验 / 契约受众断言）。
- 分账守约：R5 ③int5 / ④第 6 步**未虚勾**且代码可支撑；int5/P2 移交面清单如实。

---

## A. E1 复用与 11 条变更点审读（最高权重）

### A.1 逐段对比基线与方法

- 对比基线：`git show 4bfb178b:campus_backend/scripts/b5_ws_gate_proto.py`（1557 行）；并核验原型脚本自 `4bfb178b` 至 HEAD **零改动**（`git diff 4bfb178b..HEAD -- <脚本>` 为空）——E1 三件与原型本体未被本轮触碰。
- 逐段对比范围：`Gate.__init__` / `register` / `unregister_generation` / `close_gate` / `open_gate` / `on_disconnected` / `mark_quarantined` / `_reaper_loop` / `_watchdog_loop` / `_target_socket`（原型 `eio_socket_of` 同构：`manager.eio_sid_from_sid` + `eio.sockets.get` 两步逐字等价）/ `_recheck` / `phase1_snapshot(_batch)` / `phase23_commit(_batch)` / `deliver_with_snapshot` / `stop` / `EmitGuard` 三方法。

### A.2 核心语义逐字保持核验

| 项 | 原型 @`4bfb178b` | 生产 @`2b3f0120` | 回执 |
| --- | --- | --- | --- |
| `_recheck` 检查序 | rec None→gen→**quarantined（第 3 轮前移）**→alive→dead_marks→closed_users→epoch→is_connected（脚本 :522-548） | 顺序逐字一致（socketio.py:423-446），docstring 钉死（:216-218） | ✅ |
| epoch 四处 bump | register/unregister/close/open（脚本 :449/:458/:465/:472） | :282/:311/:319/:327，全部 `+= 1` 无递减 | ✅ |
| quarantine 前移 | 第 3 轮 S9 改动（脚本 :529-535） | :430-433 前移于 alive 之前，注释同源 | ✅ |
| dead_marks 单向 | 无锁写 :478，单向 | :334 单向写；删除仅 `reset_for_tests`（:705，测试隔离） | ✅ |
| 关门/开门 | closed_users 集合增减 + bump（:461-473） | :315-329 同构 + 统计 | ✅ |
| 受控断连 | O(1) 标记 + 入队（:476-479） | :332-335 逐字 | ✅ |
| mark_quarantined | 锁内 O(1) 单向（:481-494） | :337-350 同构 + 统计 | ✅ |
| 投递三段 | phase① 快照→锁外权威读→phase③ 锁内重验+emit+post-emit（:551-637） | :484-629 批量同构（变更点 6）；提交=`queue.put` 同一传输点 | ✅ |
| 传输提交点 | `engineio/socket.py:77` `queue.put(pkt)` | docstring :97-98 钉死勘误后行号 | ✅ |
| post-emit fail-closed | sock None/closing/closed → `REJECTED_CLOSED_UNCERTAIN`（:619-624） | `_post_emit_ok`（:407-421）真实传输分支逐字 | ✅ |
| GateDiscarded/库内失败分支 | :627-632 | :614-624 同构 | ✅ |
| 守卫 TLS 令牌 | enter/exit_internal 对称置于同一临界区（:381-385,610-614） | :182-186,:592-599 同构 | ✅ |
| 阈值 G5 | T_CS=0.5/T_LOCKWAIT=0.2/T_DB=1.0/T_WAIT=3.0 | :118-121 逐字钉死 | ✅ |

### A.3 11 条变更点逐条独立判定（声明内等价 vs 偏离）

| # | 变更点（模块 docstring :22-59） | 独立审读结论 | 判定 |
| --- | --- | --- | --- |
| 1 | 时钟源 `tnow()`→`time.time()` | 仅影响返回值/时间戳形态，`close_gate`/`open_gate` 持锁 bump 与投递时间戳语义不变 | 声明内等价 |
| 2 | `Delivery`+`event` 字段、`_attempted`/`_resulted` 统计簿记、`user_id: int \| None` | event 仅替换原型模块级 `EVENT` 常量（emit 调用点 `delivery.event`）；统计簿记不参与投递语义（`_tally` 只读 result）；user_id 类型变化配套 `_recheck` closed_users 检查增加 `is not None` 守卫（None 不命中关门集合，fail-closed 方向不变） | 声明内等价 |
| 3 | `Rec`+`conversation_ids` 并档、`SID_USER_REGISTRY`=`gate.sessions` 别名 | 单一注册表（§链.3「无第二份注册表」）；quarantined 标志在记录上（入站守卫 `is_quarantined` 与出站 `_recheck` 同源同值）；gen/epoch 逻辑与原型逐字一致 | 声明内等价 |
| 4 | `register` 可选 `conversation_ids` 参数 + `set_conversations`/`append_conversation` | 默认 None 行为与原型逐字一致；两个新辅助均锁内 O(1) 纯内存簿记（允许清单第 1 项） | 声明内等价 |
| 5 | `Authority` 对象→`auth_fn` 注入回调 | 权威读调用面不变（phase② 锁外、异常/超时/非 active 三分支与原型逐字一致）；缺省 fail-closed `REJECTED_AUTH_FAILED`（生产必须显式注入）——D2/N-4 衔接方案落点 | 声明内等价 |
| 6 | `deliver_batch` 批量投递 | phase① 一次锁内整批快照+重验、phase② 一次权威读、phase③ 一次锁内逐 SID 重验+守卫 emit+post-emit 逐 SID——逐 SID 的 `_recheck`/提交/post-emit 与原型单 SID 同一把锁同一全序（关门 bump 互斥不变）；watchdog 批量置位（置位幂等）为其自然延伸；P2.4「短门控锁内快照…再取锁逐 SID 核验投递」事件级裁定的实现 | 声明内等价 |
| 7 | `register_reap_hook` 收尾挂钩 | 挂钩在 reaper 持锁转世代**之后、锁外**调用（:374-379），异常仅记录不回流门控——与受控 handler 同纪律；fresh 检查保证首次转换触发一次（重复标记不重复推送）。竞态注记：fresh 读与 `unregister_generation` 之间两次锁获取的同字面 SID 复用窗口，后果为新世代投递被 `REJECTED_GENERATION` 拒绝（fail-closed），与原型同窗口同后果，无新投递风险 | 声明内等价 |
| 8 | `snapshot_candidates` 锁内候选枚举 | 锁内纯内存读（alive/quarantined/user_id/dead_marks），`is_connected` 过滤在**锁外**（:672-673）；返回骨架 Delivery、授权一律以 phase①/②/③ 为准——P2.4「以当前会话双方用户 ID 查注册表枚举活跃 SID」+「不以房间为唯一候选来源」落点 | 声明内等价 |
| 9 | D4 统计（`_stats_lock` 小锁 + `stats_snapshot`/`gate_stats`） | `_bump_stat` 在门控锁内获取专用小锁——**顺序获取不嵌套**（`stats_snapshot` 先 `_stats_lock` 拷贝释放、后 `gate.lock` 读快照，无同时持有；反向路径不存在）→ 无死锁环；有 E1 `SendLedger._lock` 临界区内使用先例，允许清单第 1 项已迁入该说明（:67-68）。暴露面为计数快照，「立项改粒度」仅文案声明（:807-809）——D4「本轮只记录不实现」口径一致 | 声明内等价 |
| 10 | `reset_for_tests`/`quiet` | `reset_for_tests` 是全仓唯一 epoch/gen 回退点；grep 实证调用仅 `tests/conftest.py:106/:108`（autouse 复位），src/scripts 零生产调用；`quiet` 为测试探针 | 声明内等价 |
| 11 | post-emit 区分 mock 传输形态 | `"_send_eio_packet" in server.__dict__` 一次性读（实例属性替换=flask_socketio test client 形态；真实 server 为类方法不在实例 dict）→ mock 形态以 `is_connected` 重验为等价防线，真实传输分支与原型逐字；判定为纯内存读，允许清单第 4 项已声明扩展（:76-77） | 声明内等价 |

**判定汇总：11 条变更点全部属「声明内等价变更」，未发现清单外未声明的模型性改动，不触发重跑 E1。** 4 条微备注（不计数）见 F 节。

---

## B. 允许·禁止清单逐条独立对齐（④A2/D1–D3 独立回执）

### B.1 清单迁入核验

- 允许 5 条/禁止 4 条/锁外职责全文迁入生产模块 docstring（:64-94），并含第 3 轮更新（S10 依据注明 :85-86、`mark_quarantined` 锁外职责 :94）与生产扩展声明（统计小锁 :67-68、`server.__dict__` 一次性读 :76-77）——A2「合并版全文迁入」成立。

### B.2 锁内独立审计（不轻信开发 grep）

自行 grep + 代码走读复核（行号为本 HEAD 实测）：

| 审计项 | 方法与结果 | 回执 |
| --- | --- | --- |
| 锁内零 DB/Redis/网络 | 走读全部锁内路径：`phase1_snapshot_batch`（:488-521）与 `phase23_commit_batch`（:569-629）临界区内仅 `_recheck`（纯内存+is_connected）、守卫 emit、`_post_emit_ok`（is_connected/__dict__/sockets 读）、`time.time()`、`_tally`（专用小锁）；`register`/`set_conversations`/`append_conversation`/`unregister_generation`/`close_gate`/`open_gate`/`mark_quarantined`/`snapshot_candidates` 锁内均纯内存 | ✅ |
| 锁内零 time.sleep/其他锁等待 | grep `sleep` 于 socketio.py 仅 reaper/watchdog **线程循环**（`reap_queue.get(timeout=0.1)`、`_wd_stop.wait(0.01)`，非临界区）；临界区内无任何 `acquire` 第二把嵌套锁（`_stats_lock` 为顺序短临界区，见 A.3 #9） | ✅ |
| 锁内零房间/断连操作 | grep `join_room/leave_room/enter_room/basic_leave_room/disconnect` 于 socketio.py：`Server.disconnect` 仅在 `disconnect_user_sockets`（:781，**锁外**收尾线程）；`basic_leave_room` 仅测试注入点；锁内零房间调用 | ✅ |
| 锁内零用户回调重入 | `holder==tid` 探针在 phase①/③ 入口拒绝（:491-496/:576 处 holder 置位）；测试实证 `REJECTED_RECURSIVE`（test_chat_ws :1056-1087）；`on_lock_acquired` 生产接线不传（grep 零命中，仅测试并发注入用） | ✅ |
| 锁内零下层 send 直调 | grep `Socket.send/eio.send/_send_eio_packet` 于 src：仅测试 `_inject_send_packet` 包装（还原式注入）；门控 emit 走 `self.sio.emit`（SocketIO.emit→Server.emit 守卫必经点） | ✅ |
| 业务代码零裸 emit | 全量 grep `\.emit(` 于 src/：命中全部为 `events.emit`（进程内事件总线，b2 既有，非 socketio 下行）；socketio 下行 emit 仅存在于 `src/common/socketio.py`（门控内部）与 `chat_ws.py`（全部经 `gate.deliver_batch`/`_emit_*` 助手）；`routes/conversations.py` REST read 原 `socketio.emit(to=房间)` **已删除**、改 `ws_emit_conversation_read` 门控逐 SID（diff 核验）——B1「单一出口」成立 | ✅ |
| 业务层零房间/断连 | grep `join_room/leave_room/disconnect` 于 src/services+routes（除 chat_ws/socketio）：presence_service 仅注释与 Redis 在线键；user_service 两处 `disconnect_user_sockets` 均 commit 后锁外；app.py/router.py 仅 init_app 与 handler 注册 | ✅ |

### B.3 锁外职责清单（④D3）与守卫安装（B2）

- 锁外职责全部落位：独立 DB 权威 RC 当前读（conversation_service `_ws_rc_session`）、Redis 在线键（presence_service）、`Server.disconnect`/房间清理（reaper/收尾线程）、关门/开门（持锁 bump 有界）、`mark_quarantined`（收尾线程）。
- 守卫安装于应用启动唯一入口：`_wrap_init_app` 装配钩子（:730-748）在 `init_app` 返回后立即 `install_guard`（幂等，按 server 实例 `_ws_gate_guarded` 标记）——覆盖 `SocketIO.emit` 与 `Server.emit` 单一必经点；S1b 等价探针（门外裸 emit 必抛）由测试面 `GateBypassError` 语义继承（E1 S1b 判据）。
- B3 禁止下层库入口：src 零 `Socket.send/eio.send/_send_eio_packet` 直调 ✅。

---

## C. D1–D4 落实独立验证

| 项 | 拍板口径 | 生产落点 | 回执 |
| --- | --- | --- | --- |
| **D1** 全局 epoch 无回退 | 保持全局 epoch，改粒度须重跑 E1 | 四处 bump（A.2 表）；唯一回退点 `reset_for_tests` 仅 pytest（grep 实证）；quarantine 前移防洗白；dead_marks 单向；世代绝不回退（unregister gen+1、register gen=prev+1） | ✅ |
| **D2** 权威读=独立短连接 RC 当前读、禁 FOR UPDATE | ③节方案 | `_ws_rc_session()`（conversation_service）：独立 `Session(bind=engine)` + 非 SQLite 显式 `READ COMMITTED`、零 `FOR UPDATE`（grep 核验 `_ws_rc_session`/`ws_conversation_authority`/`ws_self_authority` 全部 `.get()` 普通读）；RR 旧快照由 closed_users+epoch 双防线兜底（对账 ③.2）。**边界划分独立判定：握手用户行 `FOR UPDATE`（chat_ws :141-143）属任务卡 R6/§链.3 握手协议规格（05-管理模块.md :224「① 用户行 SELECT...FOR UPDATE 当前读并先复核 status」），不属 D2 权威读面——两者划分正确**：D2 约束的是投递三段的 phase② 权威读（保证锁外不等 DB 行锁），握手 FOR UPDATE 是与 ban/revoke 全序互斥的事务性当前读，二者语义不同、依据各自独立 | ✅ |
| **D3** 失败/不确定一律拒绝、单次尝试 | 取「拒绝」 | phase② 超时→`REJECTED_DB_TIMEOUT`、异常→`REJECTED_AUTH_FAILED`、非 active→`REJECTED_STATE`、缺 auth_fn→`REJECTED_AUTH_FAILED`（:540-568）；`ws_conversation_authority` 查询异常**上抛**转拒绝（docstring 明示）；结构上无重试/补发队列（`deliver_batch` 单次流程）；测试实证 `rejected_auth_failed`/`rejected_db_timeout` 分桶 + REST 补偿闭环（test_chat_ws :863-920） | ✅ |
| **D4** 统计暴露面不改粒度 | 监控触发阈值仅记录 | `_init_stats` 恒定键集 21 键 + alive_sids/registered_sids/epoch；`REJECTED_EPOCH` 结构化告警日志（:464-468）；`gate_stats` docstring 钉死触发判据（>5% / >500 连接 / >10 事务/s）但仅暴露计数——「立项改粒度」未实现（正确，属未来决策） | ✅ |
| **G5** 阈值钉死 | T_CS=0.5/T_LOCKWAIT=0.2/T_DB=1.0/T_WAIT=3.0 | 常量钉死（:118-121）并被断言引用：`test_pinned_thresholds_are_constants` 四值断言 + `T_WAIT` 被 `_wait_quiet`/`_drain_until`/barrier timeout 实际引用——N-5「T_WAIT 无断言引用」瑕疵修正落实 | ✅ |

---

## D. 6 裁量点逐项独立判定

### ①契约受众口径（最高裁量权重）——✅ 等强适配成立

逐字对照与证据链：

1. **冻结契约原文**：`docs/api/websocket-事件.md` v0.3.0 :74「`message:new`……**仅向经会话门控授权的对端 SID 投递**」——明文受众是「对端 SID」，不含发送者；:125「原 v0.2.0『自动加入全部会话房间』『向全部房间广播 presence』**仅为历史口径，均被本版替代**」。b4 存量断言（发送者收自身 new）正是被废止的 v0.2.0 房间语义，契约文件本轮零改动（git diff 核验）。
2. **存量断言改造（3 处）逐字对比**（基线 `ab0e044b` ↔ HEAD `2b3f0120`）：
   - 基线 :332 `assert len(_of(sender_events, "message:new")) == 1`（房间模型语义）→ HEAD :540 `assert _of(sender_events, "message:new") == []`（发送者零 new）；对端 `message:new` **全字段精确全等断言原样保留**（HEAD :542-552，与基线 :334-345 逐字段一致）、ack 三断言保留（:534-538）、对端不收 ack 断言保留（:553）；
   - 基线 :680-681 `mine=...; assert len(mine)==1`（F1 场景）→ HEAD :1438 `== []` + 对端恰一条全字段（:1440-1450）+ ack 双向断言（:1436/:1451）；
   - 基线 :720 `assert len(...)==1  # 仅发送者本人在房内` → HEAD :1478 `assert _of(...,"message:new") == []  # 对端离线零投递`。
   - **等强性判定**：受众断言方向反转（发送者恰 1 条 → 发送者零条）+ 对端正向断言等强保留，负向断言具翻红判别力（变异 3 实证，见 E 节）——符合 T2 先例「删除旧契约形态断言须替换等强断言」，且负向断言实为更强（房间语义下该断言恒真无法区分受众实现，逐 SID 门控下可区分）。
3. **F1 套件改述**：基线 `test_reuse_path_also_attaches_online_peer`（房间补挂依赖，:725-742）→ HEAD `test_delivery_is_registry_sourced_not_room_sourced`（:1486-1513）：注入停用补挂钩子（双方无房间）后 message:new 仍经注册表候选送达对端恰一次——契约 §会话状态与下行门控 :84「从权威双方用户 ID 及单进程共享连接注册表枚举双方全部活跃 SID」「不能以旧房间、join 清单、缓存或 can_write 替代授权」逐字对齐，改述后判别力**更强**（能检出「投递退化回房间语义」的回归）。
4. **presence 保留含本人**：契约 :78 对 `presence:update` 的限定是「仅按实际事件时机，逐会话、逐目标 SID 授权投递」，**无「对端」限定词**（与 message:new 明文区别）；b4 房间语义含本人；契约未排除本人 → 保留含本人与契约一致、且非静默变更（HEAD 测试 :1551-1552 注释显式声明「含本人」语义）。对 message:new 契约有明文「对端」限定而 presence 无——两者的差别处理恰是对契约文本的忠实。
5. **前端佐证**：`b5fe ChatWindowPage.tsx:354`——`payload.sender_id === meId` 时直接 `return`（自身 new 不渲染；发送者消息由本地回显机制呈现）→ 服务端停发自身 new 与前端既有行为兼容，无用户可见回归，构成行为兼容依据。
6. **静默变更风险判定**：变更在测试 docstring（HEAD :518-521 声明契约依据与前端佐证）、chat_ws.py 模块 docstring（:34 受众口径）、提交信息（`2b3f0120`「存量断言按冻结契约 v0.3.0 适配」）、看板补记十三四处显式声明——非静默；且本质是「存量 b4 实现（v0.2.0 口径）向已冻结 v0.3.0 契约的适配」，契约本身在 T2 基线前已冻结、b4 实现落后于契约，第 10 步 WS 改造正是落实冻结契约。

### ②主 agent 派发笔误留痕 / ⑥零上报——知悉，不判定 ✅

按任务卡口径知悉登记：②系主 agent 误推断（`f6577162` 已注明 WS 事件层留第 10 步），代理按任务卡原文正确实施、未造成损害；⑥中途零上报。均无需本轮动作。

### ③admin_set_status 目标行升级 FOR UPDATE——✅ 判定正确

- 升级点在校验链第 2 步（404 不存在判定处，user_service :305-308），先于 close_gate——**「先锁用户行再关门」顺序正确**（R7 规则 3）。
- 与握手全序互斥：ban 持用户行锁期间握手 FOR UPDATE 阻塞至 commit 后读到 banned（2006）；握手持行锁期间 ban 的 FOR UPDATE 阻塞至握手 commit 后才关门——「封禁期间的握手必读到 banned」双向封死。
- 锁序对照 §链.8：本入口仅涉用户行（无商品/订单），无倒序；门控锁从不与 DB 行锁嵌套持有（close_gate/open_gate 独立短临界区，返回即释放；ban 事务仅持用户行锁）→ 无死锁环。审核路径同序（用户行→申请行→门控锁独立短临界区）；revoke 路径（卖家行→[门控锁]→商品行→commit→[门控锁]）门控锁与商品行锁不嵌套，无环。
- SQLite no-op 兼容行为已注明（docstring「语义由锁后判定承担；真实 MySQL 行锁串行移交 int5」），如实。

### ④unban 不接线关门——✅ 论断成立

- 「ban 后无存活 SID」：ban commit 后扫描 `disconnect_user_sockets` 断开全部 SID；断连失败者保持 quarantine（单向，出站 `REJECTED_QUARANTINED`）。
- 「握手被 2006 拒」：banned 期间五步链第②步拒连（test_chat_ws :257-264 实证），无法新建 SID。
- 「无 WS 可见授权变化」：unban 时该用户必然无活跃/quarantine 可投递 SID（snapshot_candidates 零候选）→ 关门纯空转，且全局 epoch 下关门 bump 会徒增无关投递误拒面（与 D1 拍板的保守误拒语义相悖）——不接线是正确裁量。
- 接线齐备性：审核 `review_application`（certification_service :297-302 关门/finally 开门）、撤证 `admin_revoke_certification`（user_service :382-409）、封禁 ban（user_service :314-330）三处接线齐备且同构（关门→try 事务 commit/except rollback→finally 开门→commit 后扫描）。
- 会话核验（P2.4「会话核验/状态变更按适用路径关门」）属 P2 审计脚本面：`b5_audit_conversations.py` 未在本轮 8 文件，与 T2-R2/F5 及看板补记十「挂 P2 恢复与脚本接缝验收项，不并入 WS 轮」口径一致——归属正确，本轮不虚勾。

### ⑤establishment 失败 9005 经门控自回执 + S-1 alive 语义——✅ 与 E1 世代记忆模型一致

- E1 模型：disconnect 后注册表记录**保留**（世代记忆防同字面 SID 复用 ABA 复活；gen 单调）。S-1「零活跃残留」若断言字典键不存在，则与世代记忆模型冲突（要求删除记录 → 复用时 gen 重开 1 → ABA 风险）；改为 alive 语义（`_alive_records_of` 基于 `alive and not quarantined`，test_chat_ws :118-127 helper docstring 明示理由）与 E1 一致。
- 9005 经门控自回执：建立段异常时 SID 已在串行窗口登记（register 先于注入点）→ `_emit_error` 经门控可达（ws_self_authority 判 active）→ 回执后 rollback + `unregister_generation`（世代转换）+ 拒连；未登记（半建立早期）SID 无授权回执通道仅留痕（chat_ws :249-255 fail-closed）——「已关闭或不具备接收条件的 SID 不因回执复活」契约口径一致。测试实证（test_chat_ws :769-812：拒连后直读 queue 断言 9005 恰一条 + alive 零残留 + 在线键未写）。

---

## E. S9 / 握手 / 串行窗口 / 新增用例判别力与变异抽验

### E.1 S9 生产落地（R2 出账义务）✅

- `disconnect_user_sockets`（socketio.py:761-791）：先 `gate.mark_quarantined(sid)`（:779，锁内 O(1) 单向）→ 再 `socketio.server.disconnect(sid)`（:781）；断连失败异常冒出至本收尾线程 → catch 保持 quarantine + `logger.exception` 告警（:783-786）——§链.3「先置 quarantine 再断连；失败保持 quarantine 并告警」逐条落地，注入点为**真实逐房间清理调用点** `basic_leave_room`（与 E1 第 3 轮核验的库内部真实链路同款，非透传层）。
- 调用点：ban/revoke 均 commit 后调用（user_service :331/:411）——§链.3「commit → 扫描」顺序约定。
- 失败注入测试 `test_double_failure_cleanup_keeps_quarantine_s9_mode`（test_chat_ws :1185-1235）：armed 定点 bob_sid 失败→断言注入在真实逐房间调用点命中（`failed_rooms` 非空）、成功数 0、quarantined 单向保留、reaper 转世代（gen+1）、该 SID 投递终态 `REJECTED_QUARANTINED` 且零下行（前移检查不被世代转换洗白）、另一 SID 正常投递（失败隔离）——链路五环全部真实、断言非恒真。**变异 1 实证**（删除 `mark_quarantined` 调用 → 该用例恰红）。

### E.2 握手五步链与登记 join 串行窗口 ✅

- 五步链（chat_ws `_handshake_user` :115-155）：①JWT 解码（1001/1002）→ jti 黑名单（1003）→ ②用户行 FOR UPDATE 当前读复核 status（2006）→ ③tv 比对（1003）→ ④role=student（9003）→ ⑤approved（1004）——与契约 :12 五步短路序逐条一致，status 先于 tv（R9/裁定 4）。
- 顺序唯一判据测试在位：`test_banned_with_lagging_tv_returns_2006_not_1003`（:319-332，ban 同款 tv 自增后 tv 必落后，返回 2006 即证明 status 先行）+ `test_active_with_lagging_tv_returns_1003`（:334-342）+ `test_same_token_same_code_rest_and_ws`（:344-370，REST/WS 同码双向）。
- 登记 join 串行窗口（on_connect :370-389）：`gate.register(sid, user.id, [])` → `conversation_ids_of`（普通 RR 读，同校+双侧成员过滤）→ `gate.set_conversations` → 逐会话 `join_room` → `db.session.commit()`（窗口关闭，放行用户行锁）→ 锁外 presence 登记与逐会话门控推送——全程持用户行锁（握手 FOR UPDATE 事务未提交），ban/revoke 的关门只能排在窗口之后，commit 后扫描必捕获窗口内登记的 SID（R5/B1 双向窗口闭合）。
- join 发生在复核之后 ✅（验收标准「房间 join 发生在复核之后」——join_room 在五步链通过、register 之后）。

### E.3 新增 26 用例对账与判别力 ✅

- 对账：def test_ 44→70（净 +26＝新增 30 − 改名/合并 4）；pytest 收集 51→77（`--collect-only` 实证 77）；全量 1055→1081（+26）——其他测试文件零改动（git diff --name-only 核验仅 conftest.py 与 test_chat_ws.py）。改名/合并 4 例均有对应新用例承接（`test_attach_registers_ctx_and_covers_disconnect_presence` / `test_offline_peer_covered_by_registration_on_reconnect` / `test_delivery_is_registry_sourced_not_room_sourced` / `test_sid_registered_in_single_registry_and_dead_after_disconnect`），语义未弱化。
- 断言有效性逐类审读：并发/故障类全部绑定「特定终态 + 物理 put/帧计数 delta + 注册表世代/统计分桶」，负向断言绑定具体 code/message/载荷（非恒真非空转）；`threading 模式首次 drain 完整列表过滤`先例延续（:528-531 注释）。
- **三处独立变异抽验**（工作树临时改动 → 目标用例恰红 → 立即还原 → `git status --porcelain` 零留痕复验）：

| # | 变异 | 改动点 | 翻红断言 | 实测 |
| --- | --- | --- | --- | --- |
| 1 | 删除 S9 quarantine 转换 | `disconnect_user_sockets` 内 `gate.mark_quarantined(sid)` 行 | `test_double_failure_cleanup_keeps_quarantine_s9_mode`（quarantined 单向保留断言） | **1 failed**（RuntimeError 注入路径 → quarantine 断言翻红）→ 还原 1 passed ✅ |
| 2 | 删除 epoch 重验 | `_recheck` 的 `REJECTED_EPOCH` 比较块 | `test_epoch_bump_rejects_in_flight_delivery_barrier`（:1014 `outcomes[0]==[]` 零投递断言——**误投递被检出**） | **1 failed** → 还原 1 passed ✅ |
| 3 | message:new 受众加入发送者（回退房间语义） | chat_ws on_message_send audience `(peer_id,)` → `(peer_id, sender_id)` | `test_text_message_routes_new_and_ack` :540 与 `test_rest_created_first_message_reaches_online_peer` :1438（`== []` 受众断言） | **2 failed** → 还原 1 passed ✅ |

- 变异 1↔E1 负控 m1 同源、变异 2↔E1 负控变异②同源——生产面判别力与原型负控对应。

### E.4 并发用例与 E1 场景生产面对应 ✅

`TestGateConcurrency` 与 E1 判定表逐项对应：S6a↔barrier 关门先赢（REJECTED_EPOCH/零帧/无补发）、S6c↔提交先赢（`t_commit < t_bump` 等价仪器 + 恰一帧）、S1↔锁内重入（REJECTED_RECURSIVE/无死锁/零误投递）、S2↔锁外窗口 disconnect（REJECTED_CLOSED/gen+1）、S1/②↔临界区内 disconnect 注入（受控标记/fail-closed）、S4/S4b↔ABA（真实重连新 SID + 同字面复用模块级模拟、gen 单调）、S3/S9↔双失败 quarantine、S5a↔watchdog 超预算（有界锁等待 `elapsed < T_LOCKWAIT+0.2`）。门控模型语义与原型判定表一一可指认（第 6 步接缝交叉审查的对照表基础已具备）。

---

## F. 微备注（不计数，4 条）

1. **守卫安装点装配差异未单列入 11 条变更点清单**：`EmitGuard.wrap` 由原型 `wrap(sio)`（直接取 `sio.server.emit`）改为生产 `wrap(server)` + `_ws_gate_guarded` 幂等标记 + `_wrap_init_app` 装配钩子（守卫随 `init_app` 后的 server 实例安装）。守卫算法（TLS 令牌/GateBypassError/单一必经点）逐字保持，变化仅为 flask_socketio `init_app` 时序所需的生产化装配适配，且已在方法 docstring（:188-195）声明——不构成模型偏离、不触发重跑 E1；建议后续将该装配差异补记进模块 docstring 变更点清单，使 A1「变更点=无或逐条列出」的字面完备性无瑕。
2. **`phase23_commit_batch` 的 `snap_epoch=delivery.t_snap_epoch or self.epoch` 兜底**（:583）与原型 `snap_epoch=delivery.t_snap_epoch`（:603）文本有差：`t_snap_epoch=0`（falsy）时会以当前 epoch 替代快照、跳过一次 epoch 比较。但 epoch=0 仅存在于无任何注册的空门控，而 delivery 必经 `register`（epoch≥1）方可存在——该分支在可达路径上无行为差异，属防御性写法。如实记录。
3. **watchdog「提交前止损」在生产真实库路径无注入点**：测试的零帧断言依赖测试仪器内抛 `GateDiscarded`（`slow_and_discard`）；生产真实库无该检查点，watchdog 置位后帧仍会 put、post-emit 标 `REJECTED_TIMEOUT_DISCARDED`（提交后按拒绝统计，fail-closed 方向）。与 E1 未证明项 3「watchdog 是模型级兜底而非库级抢占」的边界声明一致，原型同款仪器语义，不构成偏离；如实记录。
4. **D4 统计的 `alive_sids` 等三键在 `gate.lock` 内读**（stats_snapshot 第二段）：为顺序短临界区、与其他锁不嵌套，无死锁面；已由允许清单第 1 项声明覆盖。

---

## G. 测试隔离纪律 ✅

- `monkeypatch.undo()` 零实际调用：grep `.undo()` 于 tests/ 命中 4 行全部为注释/docstring 文字提及（:20 禁令声明、:184 helper docstring、:791 与 :1505 修正注释）；恢复一律「保存原引用 → 精确 setattr 还原」（`_inject_send_packet` :187-197、:793、:882、:1508）——a699ebf9/3e744748 双先例纪律延续。
- 异步收尾排空：`ws` fixture teardown `assert _wait_quiet(2.0)`（:218）——reaper 收尾强制在 fake 桩存续期内排空，超时即红。
- autouse 门控复位：`_reset_ws_gate`（conftest :95-109）前后各 `reset_for_tests()` 一次（对齐 `_reset_behavior_breaker` 先例），收尾挂钩覆盖式注册不清除（正确）。
- 未起监听服务器：全部用例走 `socketio.test_client`（内存桩），复跑后 5010/5180 无监听实证；零外部网络调用面。

---

## H. 白名单与边界 ✅

- 恰 8 文件 ∈ §6 ①代码白名单：`src/common/socketio.py`、`src/routes/chat_ws.py`、`src/routes/conversations.py`、`src/services/certification_service.py`、`src/services/conversation_service.py`、`src/services/user_service.py`（全部具名在册）+ `tests/conftest.py`、`tests/test_chat_ws.py`（tests 受控集合：「允许修改共享 conftest.py…可新增本卡专项测试」）。
- `git diff --name-only ab0e044b..2b3f0120` 限定核验：docs/、scripts/（含 E1 三件与原型本体 `b5_ws_gate_proto.py`——自 `4bfb178b` 零改动）、`docs/api/`（契约冻结零触碰）、campus_frontend/、pyproject.toml、uv.lock、migrations/ 全部零改动。
- 零新增迁移：MySQL 隔离库 `b5be-` 前缀 **18 表**实测（17 业务 + `b5be-alembic_version`，逐表清单核对）。

---

## I. 独立复跑结果表

| # | 项目 | 命令/方式 | 结果 |
| --- | --- | --- | --- |
| 1 | ruff 全仓 | `cd campus_backend && .venv/bin/python -m ruff check .` | **All checks passed**（exit 0）✅ |
| 2 | pytest 全量 | `TMPDIR=/tmp .venv/bin/python -m pytest -q --basetemp=/tmp/wc-be-t3`（后台，277.07s） | **1081 passed / 0 failed / 0 skipped** ✅ 与开发自报基线 1081 一致 |
| 3 | MySQL 表数 | 凭据从 `campus_backend/.env` 读、经 shell 变量传递（MYSQL_PWD env 注入 docker exec，零回显） | `b5be-` 前缀 **18 表**（清单逐表核对与 T2-R2 一致）✅ |
| 4 | 变异抽验 | 工作树临时改动 ×3 → 恰红 → 立即还原 → `git status --porcelain` 复验 | 3 组全部「恰红→还原绿」闭环，零留痕 ✅ |
| 5 | 端口/进程 | `lsof -i :5010 -i :5180`、`pgrep` | 无监听、无残留进程 ✅ |
| 6 | 工作树 | `git status --porcelain` | 干净（本报告追加前）✅ |
| 7 | 收尾 | /tmp basetemp 与变异副本清理 | 已清理 ✅ |

> 依任务卡安全核验说明：测试桩机制（autouse fake_redis/fake_mongo）经 T2-R2 轮全量运行+MONITOR 双向实证不触真实 Redis，主 agent 已核验隔离数据；本实例未发现**新的**会触真实外部状态的代码路径（全部 DB 写入限 SQLite tmp/`b5be-` 前缀隔离 MySQL；本实例仅一次只读 information_schema 查询），未自行绕过任何核验。

---

## J. int5 / P2 分账确认（不虚勾核验）✅

- **R5 ③int5 barrier 场景⑥**：本交付的 `test_epoch_bump_rejects_in_flight_delivery_barrier` / `test_commit_first_wins_boundary` 为 SQLite + test_client 桩级生产面等价用例（真实 threading barrier、权威读为注入函数）；**未声称完成**真实 MySQL RR 复核——TestGateConcurrency docstring（:976-977）显式「真实多设备/多进程与 flock 子进程互斥移交 int5——分账，不虚勾」。**代码可支撑**：场景⑥两先后（S6a/S6c 等价）生产面用例与仪器在位，int5 可直接叠加真实 MySQL RR + 真实 Socket.IO + 对账方案 ⑤「追加条目 RR 旧快照 × 权威读 RC 连接」。
- **R5 ④第 6 步接缝交叉审查**：本交付无接缝审查报告、未声称完成——不虚勾；E1 判定表 20 项 ↔ 生产代码/测试的逐项对应基础已具备（本报告 E.4 对照即接缝审查输入）。
- **int5/P2 移交面清单如实**：SQLite FOR UPDATE no-op（chat_ws :139-140、user_service docstring）、SQLite 跳过 SET TRANSACTION/真实 RC 隔离（conversation_service `_ws_rc_session` docstring）、真实多设备多 SID/多 worker/queue.put 在途边界（chat_ws 模块 docstring 与对账方案边界一致）、flock 子进程互斥（TestGateConcurrency docstring）、`b5_audit_conversations.py`+P2 lease（F5 归属三方一致，本轮不实现）——逐项如实声明，无虚勾。
- 单进程硬门禁不变：模块 docstring（:8-9）与对账方案「多 worker 未完成统一门控验证不能上线」口径保持，未虚勾部署面。

---

## 最终判定：**通过**

依据：
1. E1 同模块复用属实且 11 条变更点全部为声明内等价变更，核心语义（检查序/锁/epoch/quarantine/dead_marks/watchdog/守卫/阈值/传输提交点）逐字保持——不触发重跑 E1；
2. 允许·禁止清单全文迁入且锁内纪律经独立 grep+走读复核成立；业务代码零裸 socketio emit、单一出口 B1 成立；
3. D1–D4 拍板逐条独立验证落实（D2 边界划分正确、D3 fail-closed 单次尝试、G5 钉死且 T_WAIT 引用修正落实）；
4. 6 裁量点逐项独立判定成立，裁量①契约受众适配判定为**等强、依据充分（契约冻结原文+前端佐证+三处等强断言替换+更强制件改述）、无静默变更**；
5. S9 按 basic_leave_room 真实调用点落地配失败注入测试；握手五步链与串行窗口与 R6 规格逐条对照成立；
6. 新增 26 用例精确对账、判别力经三处独立变异「恰红→还原绿→零留痕」实证；
7. 独立复跑全绿（ruff / pytest 1081/0/0 / 18 表）；白名单与分账守约，R5 ③④不虚勾且代码可支撑。

> 本报告为唯一落盘变更（`docs/review/b5-be-T3.md` 新建、单独提交）；变异抽验均在被审工作树临时执行并当场还原（三次 `git status` 零留痕复验）；未安装任何包、未 git rebase/amend/reset/clean、未触碰主仓与其他工作树。四处打勾之 R5③（int5）/④（第 6 步接缝）按任务卡不倒置，缺项不得判整批生产门控通过——本判定仅覆盖第 10 步任务级交付面。
