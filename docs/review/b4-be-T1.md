# b4be T1 审查报告（第 1 轮）

_审查对象：feat/be/b4-chat @ a6e7c1b7（基点 168aaa09，8 提交）· 审查 agent：独立实例（未参与开发）· 日期：2026-10-26_

审查方式：文档通读（任务卡 / 批次计划 / openapi 0.5.0 / websocket v0.2.0 / backend/00 总纲）→ 全量代码细读（24 文件 diff，+3175/-33）→ 动态复跑（ruff / pytest 全量 / 迁移可逆实测 / url_map / 5010 服务 + WS polling 探活含落库取证）→ 基线独立核验（git archive 基点 collect-only）。

---

## 一、清单逐条回执（A1–A4 / B1–B11 / C1–C11 / D0–D1）

### A. 项目规范·后端任务级（flask-backend 反模式逐条对照）

| # | 结论 | 定位 | 依据 |
| --- | --- | --- | --- |
| A1-分层（视图不写 SQL/业务） | ❌ | campus_backend/src/routes/chat_ws.py:53-60 | `_conversation_ids_of` 在"视同 routes 层"（backend/00 §分层 L122）的事件层文件内写 `db.session.query(Conversation.id)`——自动 join 的会话集合查询属业务数据访问，应下沉 conversation_service（详见阻断 B-2）。`_handshake_user`/`_user_of_sid` 的 `db.session.get(User)`（chat_ws.py:103,121）与 common/auth.py:45 `_load_current_user` 同性质（横切鉴权），援引先例豁免 |
| A1-其余分层项 | ✅ | campus_backend/src/ 全量 | `db` 实例仅 model.py:11；model.py 零项目内依赖（import 仅 sqlalchemy/datetime）；service 不返回 Response（conversation_service 全部返回 dict/tuple）；路由不堆单文件（conversations.py 94 行 / chat_ws.py 301 行按资源拆分）；routes 不 import app（grep 空）；`os.getenv` 仅 config.py（grep 核验，`_env_int` 集中）；`.env` 不入 git（diff 无）；common/ 无反向依赖（grep 空）；依赖链单向 main→app→router→routes→services→model（router.py:61 延迟 import chat_ws 属 router→routes 正向） |
| A2-REST 契约一致 | ✅ | campus_backend/src/routes/conversations.py:34-94 · src/services/conversation_service.py:71-83 | 4 接口路径/方法（url_map 44 规则实测：GET+POST /api/conversations、GET …/messages、POST …/read）；200 响应结构与 schema 逐字段（ConversationSummary 五字段 model.py:876-889、ChatMessage 七字段 model.py:975-983、MarkReadData 三字段 conversation_service.py:408-413 且测试钉 `set(data)==三字段` test_chat_messages.py:297）；分页 PaginatedData 容器 conversation_service.py:243-251；错误码全矩阵（401/1001、403/1004、404/9002、409/9003、422/9001）测试逐条在场（test_chat_messages.py:86-116,130-169,206-225,380-391）；9003 四文案与契约 example 逐字（conversation_service.py:81-83 + test 断言）；9002 两文案逐字（"会话不存在"/"对方不存在或不可发起会话" conversation_service.py:71-78）。备注：契约 422 example 的分页 fields 文案（"页码须为不小于 1 的整数"）与 pagination.py:60-68 实际文案（"页码必须为整数"/"页码不得小于 1"）非逐字——b2 既有助手复用、存量口径，非本批引入，不另立项 |
| A2-WS 契约一致 | ✅ | campus_backend/src/routes/chat_ws.py:153-301 | 事件名与载荷逐字段对齐 websocket-事件.md v0.2.0 §5.2：`message:new` 七字段（chat_ws.py:243-255，探活实测逐字段一致）、`message:ack` 四字段（:256-265）、`message:error` code/message+可选定位（:127-134）、`conversation:read` 四字段（:289-298）、`presence:update` 两字段（:171-176,186-191）；握手四步链顺序（§5.1：JWT→banned→student→approved，chat_ws.py:85-113）；`message:send` 载荷约束（client_msg_id ≤64 / content 1–2000 / image 条件必填，conversation_service.py:477-506）；先 new 后 ack（§链.6，chat_ws.py:241-265 + 探活实证）；connect_error 载荷 `{code,message}`（探活实测 `44{...,"data":{"code":1001,...}}`，与契约前端示例 `err.data` 形态一致） |
| A3-隔离与安全 | ✅ | conversation_service.py:139-146,161-206,219-229 · upload_service.py:29-40 | 跨校/不存在统一 9002 防探测（peer 校验五条件合一 conversation_service.py:176-184，跨校/不存在/管理员/未认证对端不可区分，测试 test_conversation_service.py:104-134）；缓存键口径：`chat:conv:{id}:recent`/`meta`/`chat:online:{uid}` 无 school 段系任务卡 §链.2 明文备案（会话 id 全局唯一，redis_client.py:8-10 注释在案，探活实测键名一致）；管理员全接口/握手/上传聊天图 9003 三处口径齐（conversations.py verified+service 前置 / chat_ws.py:108-110 / upload_service.py:31-35）；ORM 全参数化（filter/get/in_，无字符串拼接）；JWT：REST 走装饰器、WS 握手 decode_token+jti 黑名单（chat_ws.py:63-72，fail-open 与 REST 同款）；上传五件套复用 common/uploads.validate_and_save（upload_service.py:37） |
| A4-测试质量 | ❌ | campus_backend/tests/test_chat_ws.py:321,334 | 两处路由负向断言恒真（同客户端第二次 drain 后断言空，threading 模式事件同步入队必空）——"发送者不重复收 new"/"对端不收 ack"未被有效验证，且 L321 注释与实现行为相反（emit to room 含发送者，探活实证发送者收到自己 message:new）；详见阻断 B-1。其余断言整体有效：覆盖主路径与异常路径（132 新例全绿）、FakeRedis 增量与 redis-py 语义同构（见 B7）、桩无掩盖生产行为的失真 |

### B. 任务卡审查重点（§🔍 11 条）

| # | 结论 | 定位 | 依据 |
| --- | --- | --- | --- |
| B1-WS 异常隔离 | ⚠️ | chat_ws.py:194-218,221-273,275-301 vs :153-177,180-191 | 三个业务 C→S 事件 handler（join/send/read）双层 try/except 全覆盖：ApiError→message:error（码/文案复用 REST）、未预期→9005 兜底+logger.exception，只断当前连接；探活与 712 绿佐证进程稳定（python-socketio 线程级异常隔离兜底，实测服务全程存活）。**未全覆盖处**：connect 建立段（join/presence/on_connect，:165-177）与 disconnect（:181-191）无 try/except——任务卡 §链.5"任何异常"字面未全；实际风险低（框架线程兜底不崩进程、disconnect 场景 message:error 无通道、presence_service 内部 Redis 已自包），列建议 S-1 |
| B1-message:error 码/文案 | ✅ | chat_ws.py:127-134 · conversation_service.py:67-83 | 复用矩阵逐字：9002"会话不存在"、9001"参数校验失败"+fields、9003 管理员族；未预期异常兜底 9005"服务开小差了，请稍后重试"（errors.py:27，与 REST 兜底同码同文案）——判定见 D1⑥ |
| B2-权威序三查 | ✅ | conversation_service.py:511-527 · chat_ws.py:240-265 | 代码路径：单事务（INSERT+UPDATE 冗余列）→ `db.session.commit()`（:524）→ 才 `_cache_message`（:526，内部失败仅日志 :565-568）→ WS 层 emit 先 new（:243）后 ack（:256）。测试双证明：commit 失败注入无 Redis 写无 emit（test_chat_ws.py:451-469 + test_chat_messages.py:422-439）；Redis 失败消息仍落库（test_chat_messages.py:441-450）；探活实测 commit 后 Redis recent/meta 与双 emit 均在（§四） |
| B3-握手校验链完备 | ✅ | chat_ws.py:85-113 · test_chat_ws.py:112-179 | 六负向逐一有码级测试：1001（无/非字符串/无效/未知身份 :115-145）、1002（过期 :124-131）、1003（jti 黑名单 :133-141）、2006（:147-154）、9003（:156-159）、1004（三状态参数化 :161-170）+ 正向 :172-179；集成级拒连无在线键副作用 :191-195。重连重验：每次连接重走 `_handshake_user`（代码结构保证）；连接期角色变化不处理系任务卡明示备案口径 |
| B4-房间与推送路由 | ✅（一处断言缺陷见 B-1） | chat_ws.py:165-177,206,243-265 · test_chat_ws.py:205-256,229-241 | `message:new` 只达会话房间（to=_room(cid)，发送者在房间内收自己也系房间模型自然语义，契约无排除要求）、`message:ack` 只达发送者 sid（to=request.sid，探活实证）、presence 不泄露无会话用户（test_presence_not_leaked_to_unrelated_user :229-241）；自动 join 集合查询与列表同 or_ 口径（chat_ws.py:55-60 ↔ conversation_service.py:223）；新会话 join 扩展 disconnect 推送覆盖（:243-255）。正向路由断言有效（bob 收 new/alice 收 ack），负向断言恒真缺陷另列 B-1 |
| B5-并发双开 | ✅ | conversation_service.py:186-206 · test_conversation_service.py:182-204 | 规范化 min/max 写侧（:187）读侧（_find_pair :152-158）一致；IntegrityError → rollback → 同口径回查转复用（:198-203）；测试预插行+首查放空模拟并发窗口，断言未产生第二条（:202）；双序复用同 id（:162-167） |
| B6-已读幂等与范围 | ✅ | conversation_service.py:347-454 · test_chat_messages.py:288-398 | 重复 read 幂等（:306-316）、范围 `id<=last`（:318-333）、receiver 维度不动自己发的（:335-341）、他处消息 id/大于最新→422（:350-369）、空会话 effective=0（:393-398）；MySQL 与 meta 两处清零最终一致：降级窗口陈旧仅日志（:449-454），恢复自愈=下一次 mark_read 重写 recent+清零 meta（docstring :420-425 明示），读侧 meta 故障回源 COUNT（:109-133，测试 :284-306）；两路径口径一致由 test_cache_and_mysql_paths_consistent（test_chat_messages.py:246-264）钉住 |
| B7-FakeRedis 增量忠实度 | ✅ | tests/conftest.py:106-114,144-160,178-212,238-266 | lpush/ltrim/lrange 闭区间负索引同构（_list_window :238-246）、hincrby 返回 int 存储字符串（:206-212，decode_responses=True 语义）、hset 双签名（:178-200，第二参数名恰为 key 与 redis-py 一致）；既有 b3 调用点 review_service.py:108 `hset(key, mapping=…)` 形式兼容，评价统计用例全量绿回归；delete 三键空间修正是必要忠实度修正（D1⑨），既有 string 键调用点行为不变 |
| B8-main.py 改造回归面 | ✅ | main.py:16-27 · app.py:34-36 | 迁移 CLI 不受影响：本审查 C3 实测即经 `flask --app main db upgrade/downgrade` 跑通（§四）；pytest 全量绿；既有消费方：REST 探活 curl 直连正常（§四）；`allow_unsafe_werkzeug=True` 开发定位注释在场（main.py:19-22：werkzeug 队列限制、生产不传）；模块级 `app = create_app()` 与 CLI 路径未动 |
| B9-typing 零实现 | ✅ | 全仓 grep | `socketio.on` 注册仅 connect/disconnect/conversation:join/message:send/message:read 五处（chat_ws.py:153,180,194,221,276），无 typing 事件注册（src/ 全 grep 空） |
| B10-存量零触碰 | ⚠️ | git diff 168aaa09..a6e7c1b7 --stat | 六文件挂载点级确认：main.py（+socketio.run）/app.py（+3 行 init_app）/config.py（+6 行两配置）/router.py（+9 行注册+接线）/errors.py（注释 3 行）/upload_service.py（36 行 purpose 泛化+清理注释）；b2 事件总线 events 常量与订阅方零 diff（git diff 空）。六文件外另三处：common/uploads.py:29-30（_PURPOSES +1 值）、routes/uploads.py:16-33（purpose 扩展+save_user_image 调用）、tests/test_system.py（+10 行契约同步）——前两处系任务目标"POST /api/uploads purpose=image_message 枚举扩展"的必然组成（判定见 D1②，合规），第三处见 D0（合规）；合计触碰面收敛、无越界 |
| B11-presence 推送口径 | ✅ | chat_ws.py:170-176,186-191 · presence_service.py:7-12,85-95 | emit 点恰为 connect/disconnect 各一次（全仓仅此两处 presence:update）；**无在线键过期主动推送**：renew 仅 EXPIRE 无 emit（presence_service.py:85-95，键不存在静默不重建），模块 docstring 明示定稿口径（:7-12）——未发现加严实现，契约无私改；`is_online` 降级 None 分支仅日志 return None 无推送副作用（:98-108，测试 test_presence.py:88-92） |

### C. 任务卡验收标准（动态复跑）

| # | 结论 | 定位/命令 | 结果 |
| --- | --- | --- | --- |
| C1-ruff | ✅ | `UV_CACHE_DIR=/tmp/uvcache-b4beT1 uv run ruff check .` | All checks passed! |
| C2-pytest 全量 | ✅ | `TMPDIR=/tmp UV_CACHE_DIR=/tmp/uvcache-b4beT1 uv run pytest -q --basetemp=/tmp/wcbe` | **712 passed in 173.02s，0 跳过**；基线口径独立核验：git archive 168aaa09 独立目录 collect-only = **580**，新增 5 测试文件 collect = **132**，580+132=712 成立（开发上报 579+1+132 拆解相容，+1 系 b3 期 pinned 用例，见 D0） |
| C3-迁移可逆 | ✅ | 独立临时库 `campus_trading_t1chk`（int 前缀 `t1chk-`） | 从零 upgrade：16 表（14+2，`t1chk-conversations`/`t1chk-chat_messages` 在场，FK 约束名全部前缀参数化、uk_user_pair 在场、成环 FK 后置 create_foreign_key 成功）→ downgrade c81e7c2d9f40：14 表聊天两表无残留 → 再 upgrade：16 表恢复；实测后 DROP DATABASE + REVOKE 完成清理 |
| C4-url_map 对齐 | ✅ | create_app 导出全规则 | 44 规则：4 新（GET/POST /api/conversations、GET /api/conversations/<int>/messages、POST /api/conversations/<int>/read）+ 存量 40 无回归 |
| C5-服务启动+WS 探活 | ✅ | `uv run python main.py`（5010）+ polling 手工协议 | health 200/code 0 四库 up；WS 负向握手 connect_error 载荷 `{code:1001,message:…}`；正向握手 40 确认+自动 join（收自己 presence:update）；`message:send` → **先 message:new 后 message:ack**，载荷与契约逐字段一致；MySQL `b4be-chat_messages` 落库（id=1）+ `b4be-conversations` 冗余列更新；Redis db4 recent 1 条/meta（unread_b=1、last_message 覆写）/在线键 `chat:online:3`="1" 全实证；探活增量数据留库（任务卡允许） |
| C6-规范化唯一 | ✅ | test_conversation_service.py:144-204 | 大 id 发起规范化、双序同 id、uk 并发双开转复用三用例在场 |
| C7-权威序 | ✅ | test_chat_messages.py:422-450 · test_chat_ws.py:451-469 | commit 失败（无 Redis 写/无 emit/9005 回执）+ Redis 失败（仍落库）测试在场 |
| C8-WS 事件矩阵 | ✅ | test_chat_ws.py 全文件（538 行） | 握手矩阵（六负向+正向）、join 权限/幂等、send 全校验链（9001 六分支参数化+image 归属三例+9002 两例）、new/ack 路由、read→conversation:read（WS+REST 两路径）、message:error 载荷、presence 推送/不泄露/断开 |
| C9-已读同步 | ✅ | test_chat_ws.py:473-526 · test_chat_messages.py:246-264,288-341 | read_at 发送方视角可见（缓存直读与 MySQL 两路径一致断言）、未读清零、conversation:read 载荷逐字段（conversation_id/reader_id/last_read_message_id/read_at） |
| C10-在线键三态 | ✅ | test_presence.py:22-110 | SET/续期（真实循环 0.05s 间隔计数验证）/DEL 三态 + Redis 故障 None + 任务停替五组用例 |
| C11-隔离三件套 | ✅ | test_conversation_service.py:110-118 · test_chat_messages.py:206-225,380-391 · test_upload_chat_image.py:60-73 | 参数化全查询；管理员 9003 全接口（4 REST+WS+上传聊天图）；`b4be-` 前缀表 + Redis db4 探活实证；无 Mongo/Chroma 隔离数据（聊天域零向量依赖，代码路径核验） |

### D. 开发上报事项独立判定

**D0 基线契约同步 —— ✅ 合规，口径成立**

- 现象：main 上 `tests/test_system.py` 的契约钉死断言（版本号 0.4.0 + 路径集合）在 b4api 并入 0.5.0 后实为红；本分支 +10 行同步（版本 0.5.0 + conversations 3 路径，tests/test_system.py:106-149）。
- 判定：该断言自 b3（849ac070，"钉死断言随契约/接线更新"）即为既定流程——pinned 断言与契约冻结版本绑定，注释明示"随契约更新，见 CHANGELOG"；b3 先例 `test_review_window_error_code_pinned`（test_review_service.py:236）同性质随契约同步。b4api 任务受"契约三件之外零改动"约束不可能自己同步 main 的测试，故同步责任必然落在首个基于 0.5.0 的开发任务，本分支处理合规；与"存量零触碰"不冲突（该约束目标为 b1–b3 生产代码与测试语义，钉死断言同步是使断言继续有效的最小动作，非语义改动）。严格基线口径独立核验：基点 168aaa09 collect-only **580**（git archive 独立目录实测），新增 5 文件 **132**，580+132=**712** 成立；开发"579+1+132"拆解（579=b3 收尾口径、+1=pinned 用例随 b3 期合入）与实测相容。
- 结论：合规，无需动作。

**D1 观察 12 条逐条独立评级**

| # | 评级 | 判定依据 |
| --- | --- | --- |
| ① recent 缓存 JSON 含 read_at 增量字段 | ✅ 认可 | conversation_service.py:542-553：read_at 是"缓存直读路径与 MySQL 输出一致"的必要素材（mark_read 同步改写 :426-447），任务卡 §链.2 六字段为写入最小集而非封闭集；一致性由 test_chat_messages.py:246-264 钉死；对外载荷无增量泄漏（REST ChatMessage.read_at 本为契约字段、WS message:new 不含 read_at） |
| ② 六文件外 uploads 两文件触碰 | ✅ 认可 | 任务卡目标节明列"POST /api/uploads 仅 purpose=image_message 枚举扩展（五件套校验与目录规则复用）"——值域定义所在文件（common/uploads.py:29-30、routes/uploads.py:16-33）必然改动，属任务必然组成；diff 最小（+1 枚举值+调用泛化）；验收标准"六文件"列举不含此两文件系卡面与目标节的内部张力，以目标节为准 |
| ③ presence:update 本人收自己上线 | ✅ 认可 | 契约 §5.4/事件表"推送范围 = 该用户全部会话房间"字面——房间含本人是自然语义（前端按 user_id 忽略）；探活实证，无隔离问题（房间仅会话双方） |
| ④ 同 user 双开首断停任务+DEL 键 | ✅ 认可 | 在线键与续期任务均 user 维度（任务卡 §链.4 签名字面 on_connect(user_id)/on_disconnect(user_id)），双开边界是该设计的必然结果；presence_service.py:26-28 注释备案 + 测试 test_presence.py:112-121 覆盖任务替换；前端超时判定兜底（ws 契约连接规范） |
| ⑤ 续期线程非 daemon | ⚠️ 建议（S-2） | 开发定位下 Ctrl+C 需等待非 daemon 线程（stop.wait(interval) 周期醒）；kill/SIGTERM 不受影响（本审查探活服务正常终止实证）；建议 daemon 化或注册停机钩子，b6 前顺手 |
| ⑥ message:error 未预期异常兜底 9005 | ✅ 认可 | ws 契约 §5.3/§事件 schema 列举的复用码（9001/9002/9003）约束的是**校验失败**场景；未预期异常非校验失败，不在列举域内。9005 在 errors.py:27 为通用内部错误码、REST 侧 app 错误处理器同用它兜底——WS 复用同码与"码复用 REST 段"精神一致（REST 段含 9005），且为 commit 失败等提供确定回执（test_commit_failure_no_redis_no_emit 依赖），优于静默吞异常。非契约偏离；若从严可在 ws 契约 §5.3 备注一句，非必须 |
| ⑦ 空会话 read 返回 last_read_message_id: 0 | ✅ 认可 | 契约 MarkReadData 三字段 required int（0.5.0 :5120-5132），0 为幂等无害值且与 b4fe mock 口径一致；unread_count 恒 0 系契约字面（"上报后恒为 0" :5128）——显式旧 last_message_id 时返回 0 亦契约字面，非实现偏差 |
| ⑧ mark_read 返回 data 附带 read_at 素材键 | ✅ 认可 | service 内部接口契约（任务卡 §链.4 签名返回 tuple 供两条路径组装 emit）；REST 响应只输出三字段由路由层过滤（conversations.py:88-93）且测试钉死 `set(data)==三字段`（test_chat_messages.py:297,314-316）；WS 载荷 read_at 是契约字段 |
| ⑨ FakeRedis.delete 修正为三键空间 | ✅ 认可 | 真实 redis-py DEL 删任意类型键，同构；既有调用点（限流/黑名单/评价/商品缓存失效）全为 string 键，`store.pop` 先行命中行为不变，712 全绿回归证明；不做此修正则 `_clear_unread_cache` 的 delete+rpush 重写在桩上列表翻倍、缓存直读用例失真——属必要忠实度修正而非超"纯增量"约束的扩权（修正量=既有方法缺陷修复，非新语义） |
| ⑩ WS handler 重复注册依赖同名覆盖 | ✅ 认可 | python-socketio handler 表同名覆盖语义；conftest 每用例 create_app（:67-69）×712 用例全绿是行为证据；router.py:61-64 注释明示幂等依赖 |
| ⑪ 5010 冒烟 polling+curl | ✅ 认可（充分） | 本审查复刻同法并扩展：负向/正向握手、message:send→new/ack、MySQL+Redis 落库、在线键全链路取证（§四 C5）——服务级事件层行为已充分验证；websocket 帧升级依赖 simple-websocket（已装、握手响应 upgrades:["websocket"] 宣告），真实 ws 传输留 int4 由 socket.io-client 覆盖合理，不构成本批验收缺口 |
| ⑫ uploads 409 与 conversations 9003 两族文案并存 | ✅ 认可 | 均契约 example 逐字：uploads 族"管理员无交易能力，不能上传聊天图片"（openapi 0.5.0 :2202-2207，实现 upload_service.py:25-35 逐字+测试 test_upload_chat_image.py:60-73 断言）；conversations 族"管理员无聊天能力，不能XX"（:3631-3652 等，实现逐字）；两族并存系契约本身口径（上传域沿用 b2"无交易能力"族），实现还专门注释防混用（upload_service.py:23-25） |

---

## 二、阻断项汇总

### B-1 WS 路由负向断言恒真（A4 / 任务卡 §🔍4）

- **现象**：`tests/test_chat_ws.py:316-334`（test_text_message_routes_new_and_ack）中两处断言在**同一测试客户端已完整 drain 之后**的第二次 drain 上断言空列表：
  - L321 `assert _of(_drain(alice_client), "message:new") == []`（注释："发送者不重复收 new"）
  - L334 `assert _of(_drain(bob_client), "message:ack") == []`（注释："对端不收 ack"）
  threading 模式下 `client.emit()` 同步执行服务端 handler、全部 emit 在返回前已入队，第一次 `_drain` 已取走全部事件，第二次 `_drain` 恒空——两条断言在任何实现下都通过，无区分力。且 L321 注释与实际行为**相反**：`message:new` emit to 房间（chat_ws.py:243-255），发送者 connect 时已自动 join 房间，发送者会收到自己的 message:new（本审查探活单连接会话实证，收到 new+ack 两事件）。
- **判定依据**：任务卡 §🔍4 要求"`message:new` 只达会话房间、`message:ack` 只达发送者 sid"的路由正确性有测试证明；A4 明文"断言有效（非恒真）"。当前负向证明为假在场：若未来 ack 误广播进房间或 new 误发到会话外目标，本测试仍绿，回归漏检。
- **最小修复方向**：保存第一次 drain 的完整事件列表再过滤断言，如 `events_a = _drain(alice_client); assert _of(events_a, "message:ack") == [...]`、`events_b = _drain(bob_client); assert _of(events_b, "message:ack") == []`；同时修正 L321 注释（发送者会收到自己的 new，属房间模型语义，可另立断言 `_of(events_a, "message:new")` 长度 1 明确化）。

### B-2 事件层文件内写业务 SQL 查询（A1 反模式命中 / backend/00 §分层）

- **现象**：`src/routes/chat_ws.py:53-60` `_conversation_ids_of` 在 routes 层文件内直接 `db.session.query(Conversation.id).filter(...)` 查询会话集合（connect 自动 join 用）。backend/00 骨架明文："WebSocket 事件层……事件处理器视同 routes 层——解析事件载荷 → 调 service → 组装推送；持久化与业务规则全部在 services/"（00-骨架与契约.md §分层 L122）；flask-backend 反模式清单"视图函数里写 db.session / SQL → 移到对应 service"命中。存量口径对照：b1–b3 全部 routes 文件零 db.session（users.py:4 / orders.py:4 等均有"本层不写 db.session"声明，grep 实证），conversations.py:4 同声明且确实干净——本批 chat_ws.py 引入 3 处 db 调用，其中 `_conversation_ids_of` 属业务数据访问（会话域查询），违例明确。
- **判定依据**：A1 审查条目（flask-backend 反模式逐条对照，"视图不写 SQL/业务"命中即不通过）；backend/00 DoD"flask-backend 分层与依赖方向合规"。注：`_handshake_user`（:103）与 `_user_of_sid`（:121）的 `db.session.get(User)` 属鉴权身份解析，与 common/auth.py:45 `_load_current_user` 同性质（横切鉴权先例），不在违例之列。
- **最小修复方向**：将 `_conversation_ids_of` 下沉为 `conversation_service.conversation_ids_of(user_id) -> list[int]`（与既有 `list_conversations` 同 or_ 过滤口径，顺带统一 scoped 口径注释），chat_ws connect 处改调 service；测试 test_sid_ctx_registered_and_cleared 等无需改动（行为不变）。

## 三、建议项汇总

| # | 事项 | 定位 | 说明 |
| --- | --- | --- | --- |
| S-1 | connect 建立段与 disconnect handler 未包 try/except | chat_ws.py:165-177,181-191 | 任务卡 §🔍1"逐 handler try/except 全覆盖"字面未全（三个业务事件 handler 已全覆盖）。实际风险低：python-socketio 线程级异常隔离兜底（探活进程稳定实证）、disconnect 场景 message:error 无通道、presence_service 内部 Redis 调用已自包 try/except。建议补包裹落日志（结构化异常留痕），connect 建立段失败可主动拒连给客户端明确 connect_error |
| S-2 | 续期后台线程非 daemon | presence_service.py:55-71 | 开发定位 Ctrl+C 需等待线程（stop.wait 周期醒后才检查停止位）；kill/SIGTERM 不受影响（实证）。建议 `socketio.start_background_task` 换 daemon 线程或注册停机钩子 set stop；与 D1⑤ 对应 |
| S-3 | `_conversation_ids_of` 与列表查询的 school 作用域口径不统一 | chat_ws.py:55-60 ↔ conversation_service.py:221-229 | 列表走 `scoped_query`（school 过滤），自动 join 走裸 or_ 过滤。语义等价（user_id 全局唯一，本人会话必属本校，无泄露路径），但口径不统一；随 B-2 下沉 service 时顺带统一或加注释说明等价性 |

## 四、动态验证记录

| 验证 | 命令/方式 | 关键数字与结果 |
| --- | --- | --- |
| ruff | `UV_CACHE_DIR=/tmp/uvcache-b4beT1 uv run ruff check .`（campus_backend/） | All checks passed! |
| pytest | `TMPDIR=/tmp UV_CACHE_DIR=/tmp/uvcache-b4beT1 uv run pytest -q --basetemp=/tmp/wcbe` | **712 passed in 173.02s，0 skipped**（独立复跑，与开发上报一致） |
| 基线口径 | `git archive 168aaa09` → /tmp 独立目录 `pytest --collect-only -q`；新增 5 文件单独 collect | 基点 **580** 用例；新增 5 文件 **132** 用例；580+132=712 ✅ |
| 迁移可逆 | 独立库 `campus_trading_t1chk`（root 建库+授权 campus_app，前缀 `t1chk-`）：`flask --app main db upgrade` → `downgrade c81e7c2d9f40` → `upgrade` → SHOW TABLES 逐步取证 | 16 表（`t1chk-conversations`/`t1chk-chat_messages` 在场，uk_user_pair、7 个 FK 全前缀参数化、成环 FK 后置建成功）→ 14 表（聊天两表零残留）→ 16 表恢复；结束后 **DROP DATABASE + REVOKE** 清理完成，未触碰 `b4be-` 正式数据结构 |
| url_map | create_app 导出规则 | 44 规则 = 4 新 + 存量 40 无回归 |
| 服务探活（5010） | `uv run python main.py` + curl REST + Socket.IO polling 手工协议（EIO=4） | health 200 code 0；负向握手 `44{...code:1001...}`（connect_error 载荷 {code,message}）；正向 `40{"sid":...}` 确认 + 自动 join（收自己 presence:update）；`message:send` 回执 **先 `message:new` 后 `message:ack`**，七字段/四字段逐字段与契约一致；MySQL：`b4be-chat_messages` id=1 落库 + `b4be-conversations.last_message_id/at` 更新；Redis db4：`chat:conv:3:recent` 1 条、`chat:conv:3:meta`={unread_b:1, last_message_id, last_message_at}、`chat:online:3`="1"；探活增量数据留 `b4be-` 库（任务卡允许） |
| 静态 grep | typing 事件注册 / routes import app / common 反向依赖 / b2 事件总线 diff / socketio.on 清单 | 全部空或仅五契约事件；零违规 |

## 五、总结论

**本轮 2 阻断 / 3 建议。**

- B-1（测试断言恒真）与 B-2（事件层写业务 SQL）均为小范围、行为无错的工程纪律缺陷，最小修复合计约 30 行（测试断言改写 + 查询函数下沉 service），不动契约、不动数据结构、不影响 132 新例主体。
- 契约一致性（A2 REST+WS）、隔离与安全（A3）、权威序（B2）、握手链（B3）、已读同步（B6）、presence 口径（B11）等核心面**零阻断**：代码-契约-测试-探活四重对齐。
- 开发上报 D0/D1 全部独立复核通过（D1 ⑤ 建议级、余认可）。
- **需要修复轮**：请开发 agent 按第二节最小修复方向处理 B-1/B-2（S-1/S-2/S-3 可顺手），修复后仅需聚焦复审两处改动 + 全量回归。

---

# R2 复审（修复轮聚焦复审，2026-10-27）

_复审对象：`feat/be/b4-chat` `fe1c6501..c8e3ef33`（恰 2 提交、恰 3 文件 +26/−18，工作区干净）· 复审 agent：R1 阻断判定者同源实例 · 修复提交：`19c56378`（B-2）+ `c8e3ef33`（B-1）_

## 一、范围与基线核验

- `git diff fe1c6501..HEAD --stat`：恰 3 文件（src/routes/chat_ws.py −15/+2、src/services/conversation_service.py +10、tests/test_chat_ws.py +14/−5），合计 +26/−18 ✅；工作区干净（复审全程零残留，变异抽查后 `git status` 复核为空）。
- `fe1c6501` 为 R1 报告入库提交（a6e7c1b7 之后），修复不夹带其他改动。

## 二、B-1 复核：路由负向断言恒真 → 已消除（✅）

- **diff 复核**（tests/test_chat_ws.py:306-348）：`sender_events`/`peer_events` 各自保存**首次 drain 的完整事件列表**（:318-319），全部断言改为基于该列表过滤——二次 drain 恒空断言已废弃；原反向注释（"发送者不重复收 new"）已修正为房间模型语义明示（docstring :307-308 + :326-328 注释"发送者自动 join 在房内：会收到自己的 message:new，恰 1 条"）。
- **正向覆盖无削弱**：ack 四断言（len/client_msg_id/conversation_id/message_id+created_at，:321-325）、发送者收自己 new 恰 1 条（:328）、对端 new **七字段全等断言**（:330-339）、DB 落库与 recent 长度断言（:341-342）全部在场。
- **独立变异抽查**（复审方自做，非依赖修复方自述；每次注入→跑单用例→`git checkout` 恢复→确认零残留）：
  - 基线：未变异 `test_text_message_routes_new_and_ack` 绿（1 passed）。
  - **变异 A**（chat_ws.py:253 `message:ack` 目标 `to=request.sid` → `to=_room(cid)`，即 ack 广播进房间）：测试翻红于 tests/test_chat_ws.py:343 `assert _of(peer_events, "message:ack") == []`（1 failed）——恰为 B-1 核心负向断言，"对端不收 ack"恢复区分力。
  - **变异 B**（chat_ws.py:243 `message:new` 目标 `to=_room(cid)` → `to=request.sid`，即 new 只发发送者、不达对端）：测试翻红于 tests/test_chat_ws.py:333 `assert len(new) == 1`（`where 0 = len([])`，1 failed）——对端送达正向断言同样有效。
  - 恢复后基线复跑绿（1 passed）；`git status` 空。
- **结论**：R1 指出的两处恒真断言均已改为有效断言，且经双向注入实证具备区分力。B-1 **清零**。

## 三、B-2 复核：事件层写业务 SQL → 已消除（✅）

- **diff 复核**：`_conversation_ids_of` 自 chat_ws.py 整体删除（含调用点改 `conversation_service.conversation_ids_of(user.id)`，chat_ws.py:154）；新函数落 conversation_service.py:254-262，查询体与原函数**逐行等价**（`db.session.query(Conversation.id).filter(or_(user_a_id==uid, user_b_id==uid)).all()` + 列表推导），school 口径不变（S-3 零触碰、维持开放）。
- **豁免点原状**：chat_ws.py 剩余 `db.session` 恰 2 处——:92 `_handshake_user`、:110 `_user_of_sid`，均为 R1 判定援引 common/auth.py:45 鉴权先例豁免的 `db.session.get(User)` 点查，无新增违例。
- **import 卫生**：`from sqlalchemy import or_` 与 `Conversation` 已自 chat_ws.py 移除（:28-32），ruff 零报错佐证无残留未用 import；services 无反向 import routes（grep 空，无循环依赖）。
- **结论**：查询下沉 service、事件层恢复"解析→调 service→组装推送"分层。B-2 **清零**。
- 备注（不立项）：新函数 docstring"口径同 list_conversations"指会话集合判定的 or_ 条件同口径；school 起点差异（scoped_query vs 裸过滤）仍属 R1 S-3 范畴，本轮未触碰、留 G1。

## 四、回归复跑记录

| 验证 | 命令 | 结果 |
| --- | --- | --- |
| ruff | `UV_CACHE_DIR=/tmp/uvcache-b4beR2 uv run ruff check .` | All checks passed! |
| pytest 全量 | `TMPDIR=/tmp UV_CACHE_DIR=/tmp/uvcache-b4beR2 uv run pytest -q --basetemp=/tmp/wcbeR2` | **712 passed in 179.58s，0 skipped**（与修复方自报 712/172.84s 口径一致） |
| 范围核验 | `git diff fe1c6501..HEAD --stat` | 恰 3 文件 +26/−18；url_map 未受影响（B-2 为纯函数搬家，无路由变更） |

## 五、R2 总结论

- **R1 两项阻断全部清零**：B-1（独立变异抽查双向实证区分力恢复）、B-2（查询逐行等价下沉 + 豁免点原状 + import 卫生）。
- **无新阻断、无新建议**：B-1 改写无正向覆盖削弱（七字段全等断言在场）；B-2 下沉无循环依赖；全量回归 712/0 与 ruff 零错。
- S-1 / S-2 / S-3 维持开放留 G1（本轮零触碰，符合派单边界）。
- **该端可判「零阻断待汇合」**，建议进入 G1 汇报。

---

# R3 复审（G1 建议修复聚焦复审，2026-10-27）

_复审对象：`feat/be/b4-chat` `e1730b96..c09bea15`（恰 3 提交、恰 6 文件 +246/−33，工作区干净）· 复审 agent：R1 阻断判定者同源实例 · 修复提交：`73ce8ae6`（BE-S-1）+ `1e19ca70`（BE-S-2）+ `c09bea15`（BE-S-3）_

## 一、范围核验

`git diff e1730b96..HEAD --stat`：恰 6 文件（chat_ws.py / conversation_service.py / presence_service.py + 对应三测试文件），+246/−33 ✅；`e1730b96` 为 R2 报告入库提交，修复不夹带；工作区干净。

## 二、BE-S-1 复核：connect 建立段与 disconnect 兜底 → 落地合格（✅）

- **实现复核**（chat_ws.py:155-175,189-201）：建立段（自动 join/sid 登记/presence）整体 try/except → `logger.exception` + `_SID_CTX.pop` 自清 + `_emit_error`（9005 缺省文案）+ `ConnectionRefusedError` 拒连；disconnect 整体 try/except 仅结构化日志（无回执通道，处理正确）。
- **源码行为断言独立验证**（复审方直读 .venv 内 python-socketio server.py `_handle_connect`）：
  1. "handler 前登记 sid"成立：`sid = self.manager.connect(eio_sid, namespace)` 在 `_trigger_event('connect', ...)` **之前**执行——handler 内 `emit to=request.sid` 回执可达本人 ✅；
  2. "拒连不触发 disconnect handler"成立：`success is False` 分支走 `self.manager.disconnect(sid, namespace, ignore_queue=True)`（manager 层数据结构清理），disconnect **事件** handler 仅由 eio 层 `_handle_disconnect` 触发——拒连路径不会执行 → 半建立 `_SID_CTX` 映射必须建立段自清，修复的 `pop` 自清**必要且正确** ✅。
- **9005 文案一致性**：`ApiError(ErrorCode.INTERNAL_ERROR)` 缺省文案"服务开小差了，请稍后重试"（errors.py:27），与 REST 兜底族逐字一致；测试①断言与该文案逐字相等 ✅。9005 `message:error` + connect_error 双通道属防御性裁量：ws 契约对建立段未预期异常无规定，两通道均满足"仅达触发者本人"，不构成契约偏离。
- **映射自清完备性**：两个注入点分别覆盖登记前失败（conversation_ids_of 注入，断言映射未登记 + 在线键未写）与登记后失败（on_connect 注入，断言映射自清）✅。

## 三、BE-S-2 复核：续期任务 daemon 化 → 落地合格（✅）

- 实现复核（presence_service.py:55-75）：`threading.Thread(target=_loop, name=f"chat-presence-renew-{user_id}", daemon=True).start()`，弃 `socketio.start_background_task`（threading 模式下建非 daemon 线程——R1 S-2 判定依据）；`stop` Event 循环体逐字不动。
- **先例同构核验**：`vector_retry_worker.py:133`、`order_timeout_sweeper.py:42` 均为 `threading.Thread(target=_loop, name=..., daemon=True)`——具名 + daemon 风格与既有两 worker 完全同构 ✅；`from src.common.socketio import socketio` 已随弃用移除（模块无残留引用）✅。
- **stop 语义未被破坏**：`thread.join(timeout=2)` + `not thread.is_alive()` 的 join 级断言精确验证取消机制仍生效（daemon 只改进程退出语义）✅。

## 四、BE-S-3 复核：school 口径统一 → 落地合格（✅）

- 实现复核（conversation_service.py:212-224,268-280）：`_own_conversation_filter(user_id, school_id)` 返回 `[school_id 等值, or_(双侧成员)]`；`list_conversations` 与 `conversation_ids_of` 两处共用同一构造（同构实证，非复制粘贴）。
- **隔离约定未回退**：列表侧 `scoped_query(Conversation)` 起点保留，叠加的 `school_id == user.school_id` 在学生路径下与 `g.school_id` 恒等（`list_conversations` 前置 admin 9003，仅学生可达）——幂等冗余条件，逻辑等价、同列等值由优化器合并无计划退化；or_ 双侧仍命中 idx_user_a/idx_user_b ✅。
- **签名变更消费方完整**：`conversation_ids_of(user_id, school_id)` 生产消费方唯一（chat_ws.py:157，双参同步、从已验身 user 显式传入——WS connect 无请求上下文的替代方案合理）；测试消费方 4 处均双参 ✅。
- **语义变化边界已钉住**：正常数据下与原裸 or_ 等价（uk 双侧同校不变式）；脏数据下更严且与列表口径一致——测试②直插脏 school 行验证两查询一致排除，并附**正向对照**（`conversation_ids_of(alice, 他校id) == [dirty.id]`，证明 school 参数真实参与过滤、非摆设）✅。

## 五、新增 7 用例质量（A4 标准）

| 用例 | 关键断言 | 有效性 |
| --- | --- | --- |
| connect 查询注入（test_chat_ws.py:561-583） | 拒连 + queue 直读 `{"code":9005,"message":"服务开小差了…"}` 逐字 + 映射/在线键零残留 + undo 后可重连（进程不崩） | ✅ 有效（拒连后 get_received 不可用，queue 直读是唯一通道） |
| presence 段注入（:586-602） | 拒连 + 登记后映射自清 | ✅ 覆盖自清路径 |
| disconnect 注入（:604-625） | 不抛出 + 映射已清 + 在线键残留 "1"（DEL 未发事实钉住）+ presence:false 未发 + caplog exc_info 结构化栈 | ✅ 有效 |
| 同集合断言（test_conversation_service.py:331-344） | `set(ids) == set(list_ids) == {…}` 两查询同构 | ✅ 有效 |
| 脏行排除（:347-370） | 两查询一致排除 + **正向对照**（他校口径命中脏行，参数非摆设） | ✅ 高质量 |
| daemon 断言（test_presence.py:135-154） | 具名单任务 + `thread.daemon is True` + stop 后线程消失 | ✅ 有效 |
| stop 退出（:157-169） | `stop.set()` → `join(2s)` → `not alive` | ✅ join 级精确 |

## 六、修复引入新问题核查

- **六负向握手矩阵无干扰**：六负向走 `_handshake_user` ApiError → 既有 except 分支拒连，不进新 try（代码结构分离）；test_chat_ws.py 38 个测试函数（35 存量 + 3 新增）全量绿 ✅。
- **emit → 拒连顺序无竞态**：同一 handler 线程内顺序执行（emit 同步入队后再 raise），单线程无竞态面 ✅。
- **B-1/B-2 成果零回退**：本轮 test_chat_ws.py diff 为纯尾部追加（`sender_events`/`peer_events` 零触碰，grep 计 0）；conversation_ids_of 仍在 service 层（S-3 仅改签名与共享构造）✅。
- 卫生备注（不立项）：`tests/__pycache__/test_tmp_probe*.pyc` 为开发临时探针的编译残留（源文件不存在、不入 git、pytest 不加载），无害。

## 七、回归复跑记录

| 验证 | 命令 | 结果 |
| --- | --- | --- |
| ruff | `UV_CACHE_DIR=/tmp/uvcache-b4beR3 uv run ruff check .` | All checks passed! |
| pytest 全量 | `TMPDIR=/tmp UV_CACHE_DIR=/tmp/uvcache-b4beR3 uv run pytest -q --basetemp=/tmp/wcbeR3` | **719 passed in 173.67s，0 skipped**（= 712 基线 + 7 新增，与修复方自报一致） |
| 范围核验 | `git diff e1730b96..HEAD --stat` | 恰 6 文件 +246/−33 |

## 八、R3 总结论

- **G1 建议修复（含本审查 R1 的 S-1/S-2/S-3）全部落地合格**：S-1 源码行为断言经复审方直读 python-socketio 源码独立证实、自清逻辑必要正确；S-2 与既有 daemon 先例同构、stop 语义 join 级验证；S-3 共享构造两处同构、隔离约定未回退、脏数据边界正向对照钉住。
- **无新阻断、无新建议**；B-1/B-2 成果零回退；回归 719/0 + ruff 零错。
- **该端维持「零阻断待汇合」**，可进入 G1 用户确认与双端汇合。

---

# R4 复审（int4 联调分诊修复 F1/F2/F3 后端聚焦复审，2026-10-27）

_复审对象：`integration/b4-chat` `5875a2fa..a51fbdc0` 的后端部分（恰 3 源文件 + 5 测试文件 +500/−10，工作区干净）· 复审 agent：R1 阻断判定者同源实例 · 复审场地：`.worktree/int4`（内容与被审提交逐字一致）· 修复提交：`a2c75106`（F1）+ `7bae15e5`（F2）+ `a2dee088`（F3）· F4（前端代理）由另一同源实例复审，不在本节范围_

## 一、范围核验

`git diff 5875a2fa..a51fbdc0 --stat -- campus_backend/`：恰 8 文件（redis_client.py / chat_ws.py / conversation_service.py + conftest.py / test_chat_messages.py / test_chat_ws.py / test_conversation_service.py / test_redis_client.py 新建），+500/−10 ✅；工作区干净。

## 二、F1 复核：会话创建/复用出口补挂双方在线连接 → 落地合格（✅）

按派单六项重点逐条：

1. **补挂时序**：`_attach_room_to_online(conversation.id, (user.id, peer.id))` 位于 `get_or_create` 统一出口（conversation_service.py:246）——创建路径 commit 成功 / uk 撞库复用确定**之后**、return 之前；补挂失败仅日志不回滚不阻断主流程（:76-83）✅。竞态窗口分析：join_room 幂等（房间成员集合）× 对端 connect 每次重查 `conversation_ids_of`（已 commit 的会话必入快照）→ 两侧任意交错均收敛（对端先连先 join + 补挂重复 join = no-op；对端后连自动 join 含新会话）；仅存的毫秒级理论盲区（connect 快照查询在 commit 前 ∧ attach 拷贝在 sid 登记前）由客户端进聊天窗的 `conversation:join` 幂等补挂兜底 ✅。
2. **复用路径幂等**：统一出口复用同样触发；join 集合语义 + ctx 清单 `if conversation_id not in` 防重 append；测试双证（重复创建各消息恰一次、注入停用后复用调用收口）✅。
3. **回调注册分层**：services 层定义注册点（`register_room_attacher` / 模块级 `_room_attacher=None` 缺省 no-op，conversation_service.py:50-66），routes/chat_ws.py:184 接线注册——routes→services 正向依赖，services 零 routes import（grep 空），依赖倒置合规 ✅；多次 create_app 重复注册为引用覆盖，无累计 ✅。
4. **`_SID_CTX` 遍历并发安全**：`list(_SID_CTX.items())` 拷贝遍历（chat_ws.py:169 注释明示防御性），遍历中只改 ctx 内 list（GIL 下 append 原子），不改 dict 本身 ✅。
5. **presence 语义不回退**（R1 B11 口径）：补挂同步登记 ctx 房间清单（与 conversation:join 同款）→ disconnect 的 presence:false 覆盖新会话（测试在场）；**F1 全程零新增 presence:update emit**——"emit 点恰 connect/disconnect 两处"定稿口径保持 ✅。
6. **emit 纪律未变**：F1 纯房间成员管理零新增业务 emit；F2/F3 只动缓存层；`send_message` 权威序（commit→cache→先 new 后 ack）结构零触碰 ✅。

## 三、F2 复核：meta 写失败自愈 → 落地合格（✅）

1. **事务边界与失败次序**：写失败（`_cache_message` / `_clear_unread_cache` 的 except）→ 原 warning 日志 → `_invalidate_meta`（DEL 作废）；DEL 自身失败仅内层日志（等待 TTL 过期兜底）——次序清晰、半写不残留 ✅（测试实证 DEL 后 meta 为空、恢复读回源重建）。
2. **TTL 与 miss 回填相互作用**：`HSET` 单字段不覆盖其他字段（无互踩）；成功写顺续期（活跃键不过期）+ 键过期后读 miss 重建 + 重建再续期——无"回填即过期"抖动环；hincrby 与回填的理论交错偏差上界 = TTL 1h（修复 docstring 诚实声明；较修复前联调实测的"永久偏差 30 vs 31"为质变改善）✅。读 miss 判据（`cache_ok`）与"读取故障只回源不回填"分支（零写放大）由测试快照对照钉住 ✅。
3. **b3 评价缓存互不串扰**：DEL/重建仅触 `chat:conv:{id}:meta`（聊天库 `CHAT_DB_OFFSET=0` → int4 db12）；评价 stats 在 `REVIEW_DB_OFFSET=1`（db13）且键名 `review:*`——库与键名双隔离；b3 stats 键无 TTL 的既有语义不受影响 ✅。
4. **桩一致性**：FakeRedis 增量 `self.ttls` 记录 expire 调用与参数（+3 行，TTL 断言用）；expire 返回值仍仅查 string 键空间——经 grep 核实生产代码三处 `client.expire(...)` 均**不消费返回值**（presence renew 与 b1 限流同），桩返回值偏差无影响 ✅。
5. 既有测试适配（test_commit_failure_no_redis_write 改快照对照）：F2 后 get_or_create 出口的 unread 读 miss 会预建 meta（未读 0 回填），原"meta 为空"断言不再成立——改为发送前后快照对照（仍验证发送路径零新增写），适配理由成立非削弱 ✅。

## 四、F3 复核：显式 NoBackoff 快速失败 → 落地合格（✅）

1. **机制独立证实**（复审方直读 .venv redis 8.1.0 源码）：`client.py:285-290` 默认 `Retry(ExponentialWithJitterBackoff, DEFAULT_RETRY_COUNT)`（修复注释"默认指数退避、refused 单命令实测 3.7–4.5s"与源码一致）；`connection.py:900-905` 显式传入的 retry 被 deepcopy 采用；`Retry(NoBackoff(), 0)` 的 retries=0 → 任何错误零重试立即抛 ✅。
2. **b1–b3 降级语义零变化**：retry 仅参与失败路径（成功命令不进 retry 分支，正常路径零变化）；调用方捕获的异常类型不变（ConnectionError 族），黑名单 fail-open / 限流放行 / 评价商品缓存降级口径全部不变——只是失败得更快 ✅。
3. **最坏耗时上界**：本机 refused 亚毫秒（计时测试 <1s 宽松阈值区分两档）；网络黑洞由 `socket_connect_timeout=1.0` 上界 → 单命令 ≤ ~1s；多命令线性累计的残留成本已在"不加短熔"裁量声明中量化（docstring：每次调用一次立即被拒的 TCP 尝试；熔断的模块级状态与测试隔离复杂度相对收益不成比例）——取舍有声明有依据，与看板既有 b3 遗留 #9/#10（Redis 重试收敛备案 b6）口径相容 ✅。
4. **桩一致性**：全部既有用例走 fake 桩不受 retry 影响；test_redis_client 经顶层 from-import 绑定原函数绕过桩（模块属性替换不影响既有绑定，docstring 说明正当）+ `_isolated_client_cache` 快照还原连接缓存 + `bind(0)` 即关即用取未监听端口 ✅。

## 五、新增 13 用例质量（A4 标准）

| 组 | 用例 | 关键断言 | 有效性 |
| --- | --- | --- | --- |
| F1（6） | 联调 1:1 复现 | 首条 new 七字段全等 + ack 只达发送者（**首 drain 列表**，B-1 教训延续） | ✅ |
| | 复用幂等 | 各消息恰一次无重复推送 | ✅ |
| | 离线对端重连 | 首条仅落库 → 重连自动 join 第二条实时达 | ✅ |
| | 注入停用收口 | attacher=None 首条无人收（含发送者）→ 恢复后复用补挂收口 | ✅ 高质量 |
| | presence 覆盖 | ctx 清单登记 + disconnect presence:false 照达 | ✅ |
| | 直测函数 | 无连接/空 ids 返回 0 no-op | ✅ |
| F2（4） | 30→31 自愈 | 落库 31 → meta 已 DEL → 读 31 → 重建 "31" 全链 | ✅ |
| | 已读清零自愈 | DEL → 读 0 → 重建 "0" | ✅ |
| | 读故障零回填 | meta_before 快照对照（无新增字段） | ✅ |
| | TTL 续期 | 成功写与重建路径 ttls 记录断言 | ✅ |
| F3（3） | 策略对象 | 四库客户端 retries==0 + NoBackoff（私有属性直读有注释） | ✅ |
| | 常量对照 | 模块常量即构造参数 | ✅ |
| | 计时断言 | refused 单命令 <1.0s 快速返回 | ✅ |

## 六、回归复跑记录

| 验证 | 命令 | 结果 |
| --- | --- | --- |
| ruff | `UV_CACHE_DIR=/tmp/uvcache-int4R4 uv run ruff check .` | All checks passed! |
| pytest 全量 | `TMPDIR=/tmp UV_CACHE_DIR=/tmp/uvcache-int4R4 uv run pytest -q --basetemp=/tmp/wcbeR4` | **732 passed in 185.66s，0 skipped**（= 719 + 13 新增，与修复方自报一致） |
| 范围核验 | `git diff 5875a2fa..a51fbdc0 --stat -- campus_backend/` | 恰 8 文件 +500/−10 |

## 七、R4 总结论

- **联调分诊修复后端部分（F1/F2/F3）全部落地合格**：F1 六项重点逐条核验通过（时序/幂等/分层/并发/presence 不回退/emit 纪律未变）；F2 自愈闭环（DEL→miss→回填）事务边界清晰、库与键名双隔离、桩忠实度无缺口；F3 机制经 redis-py 8.1.0 源码独立证实、b1–b3 降级语义零变化。
- **无新阻断、无新建议**：F1 的 O(n) 遍历与 F3 的多命令线性累计残留成本均为已声明的裁量取舍（docstring 在案），与看板既有备案口径相容，不满足立项条件。
- **新增 13 用例断言全部有效**，异常路径覆盖到位；回归 732/0 + ruff 零错。
- **后端部分合格，该端维持零阻断**，待 F4（前端）复审结论汇合后进入批次审查（B 级）。

---

# R5 复审（联调 R2 分诊续补 F5 后端聚焦复审，2026-10-27）

_复审对象：`integration/b4-chat` `a51fbdc0..e4187a5d` 的后端部分（`84739f9f`，恰 3 文件：conversation_service.py +62/−14 · conftest.py +11 · test_conversation_service.py +96，工作区干净）· 复审 agent：R1 阻断判定者同源实例 · 复审场地：`.worktree/int4` · F7（前端代理）不在本节范围_

## 一、范围核验

`git diff a51fbdc0..e4187a5d --stat -- campus_backend/`：恰 3 文件 +155/−14 ✅；工作区干净（变异抽查后复核为空）。

## 二、F5 复核：unread 命中侧水位比对防脏键 HIT → 落地合格（✅）

按派单重点逐条：

1. **水位比对正确性**：
   - ①脏键 HIT 识破：命中条件升级为 `raw is not None and _meta_watermark_consistent(conversation, meta)`（conversation_service.py:183）——R1 时代遗留键（meta 卡旧水位、unread 永久偏差，联调 31 vs 34 形态）被识破视同 miss → 回源 COUNT + 重建。**独立变异抽查**（复审方自做）：去掉命中侧比对后 `test_dirty_watermark_hit_falls_back_and_rebuilds` 恰翻红于回源断言 :514（HIT 返回 3 ≠ 5），恢复后 4 用例全绿、工作区零残留——判别力实证 ✅。
   - ②一致键零行为变化：水位一致即照读缓存值、零改写（不 touch TTL/不 hset）；测试②以"水印一致 + unread 人为置 7（≠MySQL）"钉住**照读 + meta_before 快照零改写**——如实圈定防御边界（水位是唯一判据；新代码半写已由 F2 DEL 兜底，docstring 声明"本比对不针对新写入"）✅。last_message_at 无读侧消费者不同步系已声明取舍 ✅。
   - ③两边缘与 F2 语义：双 None（空会话 + meta 无水印）= 一致 HIT；行 None 而 meta 带水印 = 不一致 → miss → COUNT 0 + **hdel 清残留脏水印**（避免半治愈态，测试③断言 healed 无水印残留）；读故障（cache_ok=False）只回源不回填——`raw is None` 短路使 `_meta_watermark_consistent` 不被调用，F2 语义原样保持（测试④快照对照）✅。
   - ④重建与 HINCRBY 无互踩：重建写 `{field: count, last_message_id: 行权威值}` mapping + TTL——完整一致态，后续 HINCRBY 在正确基数上递增；理论并发交错（重建 COUNT 后、HSET 前，消息推进）会被**下一次水位比对再次识破自愈**——单次偏差即时收敛，水位防御与 TTL 构成双兜底 ✅。
2. **分层/性能**：比对用 `conversation.last_message_id` 已加载列属性（list_conversations 的 rows / get_or_create 的对象均在 session 中）——**零额外查询** ✅；每命中 +1 次 dict 取值（纳秒级）✅；全部改动收敛在 conversation_service（`_rebuild_unread_meta` 签名变更调用点唯一，grep 核实），services 层无越界 ✅。
3. **桩忠实度**：FakeRedis 增量 `hdel(key, *fields)` 与 redis-py 同构（返回实际删除字段数、不存在 no-op、`_maybe_fail` 前置）；既有调用点零影响（首次引入 hdel 的消费方即 F5）✅。
4. **新增 4 用例质量**：`_legacy_advance_row` 直插消息 + 推进行水位（绕开 Redis）忠实模拟"降级窗 MySQL 推进而 meta 卡旧"的 R1 遗留形态；断言链完整有效（读数对齐 + 重建 + 水位归一 + TTL；一致键快照零改写；边缘双验证；读故障不回填）✅。

## 三、回归复跑记录

| 验证 | 命令 | 结果 |
| --- | --- | --- |
| ruff | `UV_CACHE_DIR=/tmp/uvcache-int4R5 uv run ruff check .` | All checks passed! |
| pytest 全量 | `TMPDIR=/tmp UV_CACHE_DIR=/tmp/uvcache-int4R5 uv run pytest -q --basetemp=/tmp/wcbeR5` | **736 passed in 185.03s，0 skipped**（= 732 + 4 新增，与修复方自报一致） |
| 范围核验 | `git diff a51fbdc0..e4187a5d --stat -- campus_backend/` | 恰 3 文件 +155/−14 |
| 变异抽查 | 去掉命中侧水位比对 → 单测翻红（:514）→ 恢复全绿 | 判别力独立实证 |

## 四、R5 总结论

- **F5 落地合格**：水位比对正确性四项（脏键识破/一致零变化/边缘无冲突/重建无互踩）逐条核验通过，判别力经独立变异抽查实证；比对零额外查询、改动收敛在 service 层。
- **无新阻断、无新建议**：防御边界（水位一致即信任缓存）由测试②如实钉住且与新代码 F2 DEL 机制衔接自洽，不构成缺口。
- **后端维持零阻断**，回归 736/0 + ruff 零错；待 F6/F7 分诊项结论汇合。
