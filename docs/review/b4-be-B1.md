# b4 后端批次审查报告（B 级 · B1）

_审查对象：`integration/b4-chat` `033b09ef(main)..e97cf11f` 后端全部增量（campus_backend 25 文件，+4027/−33，含 fix 轮 F1/F2/F3/F5）· 审查 agent：b4be 任务级 T1 审查同源实例（R1–R5 凭据链在手）· 日期：2026-10-27 · 场地：`.worktree/int4`_

审查定位：按批次审查规范，本报告**只查单端任务级审查看不见的面**（跨模块接缝/契约四方/全仓分层/运行时隔离取证/桩-真实一致性/配置密钥/迁移可重放/横切一致性/存量回归面）；单端已覆盖的项以交叉引用 T1 R1–R5 凭据方式回执。与前端/接缝审查并行，互不阻塞。

---

## 一、批次审查清单逐条回执（9 项）

### 1. 跨模块接缝 ✅

- **鉴权装饰器一致性**：conversations 4 接口全部 `@verified_required`（src/routes/conversations.py:35,47,56,68），与 b3 orders 同款（src/routes/orders.py:34）；管理员 9003 由 service 统一前置（T1 R1 A3 已逐条），与 favorites/orders「装饰器放行 + service 拒绝」先例同构。
- **school 作用域 / scoped_query**：列表查询 `scoped_query(Conversation)` 叠加共享过滤 `_own_conversation_filter`（src/services/conversation_service.py:222-226,212-224）；点查走 `db.session.get` + 双方成员判断（check_membership:163/send_message），与 b2/b3 点查先例一致（favorite_service.py:28、order_service.py:382 等）；WS 自动 join 查询经 S-3 统一后与列表同构（T1 R3 复审凭据）。
- **F3 redis_client（共用横切件）跨模块消费方取证**：下单锁 `_acquire_product_lock`（order_service.py:140-144）docstring 明示「Redis 故障降级放行——DB 条件更新仍兜底（权威），不会因 Redis down 而放行双卖」；b2 商品缓存（product_service.py:301,314,323 等 `except Exception` 缓存降级：可用性优先）；评价 stats（review_service.py:116,130,229,254 直查直算）——三类消费方全部捕获异常族做降级，**与失败耗时无关**；F3（NoBackoff+0 重试）仅使失败从秒级退避变为亚毫秒抛出，异常类型与降级路径零变化（T1 R4 已直读 redis-py 8.1.0 源码证实机制）。736 用例全绿 + 联调 R1–R3 真实容器降级演练（Redis 断连期间下单/评价/商品照常，消息不丢）交叉印证。
- F1 依赖倒置（`register_room_attacher`，conversation_service.py:57-66 定义 / chat_ws.py:184 接线）：services 零 routes import（grep 空，T1 R4 凭据），未注册时 no-op——纯 REST 消费方（pytest service 级直调）行为不变。

### 2. 契约四方一致 ✅

- **openapi.yaml 0.5.0 ↔ routes/conversations + chat_ws ↔ 契约 example ↔ 真实运行**：T1 R1 A2 已做 REST 4 接口 + WS 全事件逐字段对齐（含 message 文案与 example 逐字、错误码全矩阵、分页容器）；本批补集成态证据——url_map 44 规则（conversations 4 接口在场、存量 40 无回归，本日快照）；联调 R1–R3 双浏览器真实互发（`message:new`/`ack`/`conversation:read`/`presence:update` 载荷实测与契约一致，见 docs/review/b4-联调-R1.md §复测）。四方（契约/实现/桩测试/真实运行）闭环。
- **conversations tag 与 uploads `image_message`**：conversations tag 在 openapi tags 段（0.5.0 :164-165）；uploads purpose 枚举 `[product, image_message]`（:2162）与实现 `_PURPOSES`（common/uploads.py:29-30、routes/uploads.py:16）一致；上传链路复用五件套（R1 D1② 判定合规）；409 两族文案并存均为契约 example 逐字（R1 D1⑫）。

### 3. 分层全仓扫描 ✅

- 全仓 `db.session` 网点复查：routes 层恰 2 处（chat_ws.py:94,112，均为 R2 判定援引 common/auth.py:45 鉴权先例豁免的 `db.session.get(User)`）；conversations.py docstring 声明「本层不写 db.session」且实证干净；service 层事务边界完整（send_message 单事务 commit→cache、mark_read 单事务、get_or_create uk 撞库回滚复用）。
- model.py 零项目内依赖（import 仅 sqlalchemy/datetime，T1 R1 凭据）；services 不返回 Response；依赖链 main→app→router→routes→services→model 单向（grep 全仓无反向）。
- F1 依赖倒置无越界（见第 1 项）。

### 4. 隔离参数真实生效 ✅（运行时取证，本日实测）

| 存储 | 取证结果 |
| --- | --- |
| MySQL | 共享库 `campus_trading` 内 **16 表全部 `int4-` 前缀**（含 `int4-chat_messages`/`int4-conversations`）；`int4-alembic_version` 版本 = `a3f8c2d91e47`（迁移链顶） |
| Redis db12 | 聊天键 9 个：`chat:conv:{1..5}:meta` + `chat:conv:{1,3,4,5}:recent`；meta 结构正确（unread_a/unread_b 按视角 + last_message_id 水位）；recent ≤50（conv1=41）；**水位 5/5 与行权威一致**（行 =53/51/35/39/42 ↔ meta 同值）；TTL：4 键顺续期余量在 1220–3236s，conv3 为 -1（历史键，见观察备注） |
| MongoDB | `campus_market_int4` 独立库在场，集合 product_vectors(3)/user_behaviors(0)/user_profiles(0) |
| Chroma | `product_vectorsint4` 集合在场（3 条目，与 3 商品对应） |

**观察备注（不立项）**：conv3 meta 为 F2 并入前的历史无 TTL 键（此后无新写故未续期）；其水位与行一致（值可信），若未来变脏由 F5 命中侧水位比对识破重建（重建顺带 TTL）——正是 F5 设计覆盖的存量形态（T1 R5 变异抽查已实证判别力）。

### 5. 桩与真实依赖一致性 ✅

- FakeRedis 增量与 redis-py 同构复核：lpush/ltrim/lrange（闭区间负索引）、hincrby（返回 int 存字符串）、hset 双签名（第二参数名恰为 key）、hdel（返回删除数/no-op/`_maybe_fail` 前置，R5）、ttls 记录（expire 调用与参数可断言；expire 返回值偏差经 grep 证实生产零消费，R4）——逐项凭据在 T1 R1 §B7 / R4 §三 / R5 §二。
- `socketio.test_client` ↔ 真实 socket.io 行为：测试矩阵（握手/房间/收发路由/已读/presence）与联调 R1–R3 真实双端互发实测**结论一致**（事件名/载荷/时序/路由语义无分叉；connect_error 载荷形态两者均 `{code,message}` 于 err.data）；F1 房间补挂、F5 脏键防御均有「测试桩用例 + 真实容器复测」双通道证据（联调 R1 §9/§10 复测）。

### 6. 配置与密钥 ✅

- `CHAT_ONLINE_TTL_SECONDS=60` / `CHAT_ONLINE_RENEW_INTERVAL_SECONDS=45` 在 `.env.example:86-88` 同步（config.py:206-209 唯一读环境变量处）；`CHAT_META_TTL_SECONDS=3600` 为模块级代码常量（conversation_service.py:98，F2 裁量不进 config，docstring 在案）——两配置口径与任务卡交付物 2 一致。
- int4 `.env` 未入 git（`git ls-files campus_backend/.env` 为空）；隔离参数实测生效（第 4 项：5030/int4-/db12/campus_market_int4/int4 后缀）。

### 7. 迁移可重放 ✅（本日临时库实测）

- **五段迁移链从零重放**：临时库 `campus_trading_b1chk`（root 建库授权、前缀 `b1chk-`）`flask --app main db upgrade` 一次跑通 `9539b1447ed4(b0be) → b7da4a2a0b72(b1) → 0ba95ef975bf(b2) → c81e7c2d9f40(b3) → a3f8c2d91e47(b4)`，**16 表全部 `b1chk-` 前缀**；实测后 DROP DATABASE + REVOKE 清理完成。
- 历史证据链交叉引用：T1 R1 C3 可逆闭环（16→14→16）；int4 现场（共享库 0 表起跑完整迁移成功，16 表在场且版本表在链顶）。

### 8. 横切一致性 ✅

- 分页：新 4 接口统一 `parse_pagination`（默认 20/上限 100/9001 字段级，与 b2/b3 同源助手）。
- 响应体：全部经 `responses.success` envelope（conversations.py:39,50,60,88）。
- 错误码：errors.py:46-49 维持「聊天域无专属码，全复用（契约 0.5.0）」注释口径，零新码（T1 R1 A2 已对齐契约错误码表 50xx 行）。
- 时间口径：新模型序列化统一 `model.iso8`（东八区 +08:00；Conversation.to_summary_dict / ChatMessage._preview_fields / _cache_message entry 均同源），无分叉。

### 9. 既有模块回归面 ✅

- 后端存量触碰恰 9 文件：挂载点五文件（main/app/config/router/errors 注释）+ uploads 扩展两文件（common/uploads.py + routes/uploads.py）+ model.py 追加 + redis_client.py（F3 +22）——**逐文件均经 T1 R1–R5 审过**（R1 B10 挂载点核验、D1② uploads 判定、R4 F3 复审）；测试基建（conftest/test_system 契约同步）为 R1 D0 判定合规项。
- b2 事件总线 7 常量与订阅方零 diff；vector_retry_worker / order_timeout_sweeper 零 diff（`git diff main..HEAD --stat` 空）。
- 全量回归：pytest **736 passed / 0 skipped**（T1 R5 复跑 185.03s）+ ruff 零错。

---

## 二、阻断项汇总

无。

## 三、建议项汇总

无。（T1 遗留 S 级项已全部在 R3 修复闭环；F1 O(n) 遍历 / F3 多命令线性累计 / conv3 历史 TTL 键均为已声明裁量或设计内形态，见各节备注。）

## 四、动态验证记录

| 验证 | 方式 | 结果 |
| --- | --- | --- |
| 隔离参数取证 | pymysql/redis-py/pymongo/chromadb 只读探查（int4 .env 参数） | MySQL 16 表全前缀 + 版本链顶；Redis db12 聊天键形态/水位一致；Mongo/Chroma 独立库集合在场 |
| 迁移可重放 | 临时库 `campus_trading_b1chk` 从零 upgrade 全链 | 五段迁移一次跑通，16 表全 `b1chk-` 前缀；测后 DROP+REVOKE |
| url_map | create_app 快照 | 44 规则，conversations 4 接口在场，存量 40 无回归 |
| 全量回归 | T1 R5 复跑（pytest + ruff） | 736 passed / 0 skipped；ruff 零错 |
| 静态扫描 | grep 全仓（db.session/依赖方向/事件总线 diff/typing） | 恰 2 处豁免点；零反向依赖；零 diff；零 typing |

## 五、总结论

**b4 后端增量批次审查（B 级）：9 项清单全 ✅，0 阻断 / 0 建议。**

- 单端任务级审查（T1 R1 五清单 + R2/R3 修复闭环）+ 联调 R1–R3 分诊收口（F1–F7）+ 本批跨模块/运行时取证三层凭据闭环；后端增量可随批次进入 G2 汇报。
- 附观察备注一项（conv3 历史无 TTL 键，F5 防御设计内覆盖），无需动作。
