# b4 批次审查 · 接缝交叉审查(B1 · seam)

_审查实例:**B1 新派实例**(未参与本批次任何开发/修复/联调)· 审查对象:`integration/b4-chat` 相对 `main` 基线 `033b09ef` 的全部增量(审查基线 HEAD **`e97cf11f`**)· 工作目录 `.worktree/int4` · 审查日 2026-10-27 · 依据:[项目规范](../plan/00-项目规范.md)「批次审查清单(第 6 步)」九条 + [04-聊天域](../plan/04-聊天域.md)批次计划 + [openapi.yaml](../api/openapi.yaml) 0.5.0 + [websocket-事件.md](../api/websocket-事件.md) v0.2.0 · 聚焦「单端审查看不见」的跨模块接缝与跨批次横切,任务级(T1×多轮)与聚焦复审(R1–R5)已覆盖面不重复重审_

> **范围实测注记**:看板 v3.30 派发口径「55 文件 +8404/−83、49 提交」系派发时点统计;至审查基线 `e97cf11f` 实测 **54 文件 +8434/−65、50 提交**(派发后联调 R3 报告追加 `ac043c70` 与后端 R5 报告追加 `e97cf11f` 两个纯追加提交所致,文件数差 1 系统计口径,无实质影响)。契约三件(docs/api)在基线 `033b09ef` 前已随 b4api 合入 main,本增量不含 docs/api 改动——契约增量属 b4api 单独任务并已有 T1 凭据,不在本报告重审面内。
>
> **只读纪律**:本审查全程零源文件改动;动态验证仅只读探活、pytest 复跑与 `pnpm build`(产物 `dist/` 为 gitignored 验证性输出,构建后工作区 `git status` 源文件零漂移);运行时取证全部经真实容器(MySQL/Redis/Mongo/Chroma)与运行中服务(5030/5200)实查,非转述。

---

## 一、清单逐条回执

图例:✅ 通过 · ⚠️ 有观察(不构成阻断)· ❌ 阻断 · ➖ 不适用

### A. 跨批次横切(本批对共用件的改动波及面)

#### A1 `redis_client.py` F3 改动对 b1–b3 既有消费方的波及 —— ✅

**改动面**(`src/common/redis_client.py`):构造参数新增 `retry=_FAIL_FAST_RETRY`(`Retry(NoBackoff(), 0)`,模块级常量),`get_redis(db_offset)` 全部 4 个 offset 统一生效;其余连接参数(socket_connect_timeout=1.0 / socket_timeout=1.0 / decode_responses)不变。

**默认行为实证**(本机 `.venv`,redis-py **8.1.0**):

```text
default retries: 10 | backoff: ExponentialWithJitterBackoff   ← F3 注释声称的默认值与实际一致
failfast retries: 0  | backoff: NoBackoff                      ← F3 构造生效
```

重试仅作用于失败场景,**正常路径零变化**;失败时异常类型不变(仍是 `redis.exceptions.ConnectionError` 等),变化仅为「首次失败即抛」替代「指数退避 ×10 后抛」——即 F3 只改变降级**时延**,不改变降级**语义**。

**逐消费方故障路径取证**(全部为宽 `except Exception` 捕获,均不依赖重试成功):

| 消费方 | 键/库 | 故障路径 | 波及判定 |
| --- | --- | --- | --- |
| b1 `auth_service._check_login_rate`(:169) | rate:login / 系统库 | except → fail-open 放行 | ✅ 语义不变,更快放行 |
| b1 `auth_service._record_login_failure`(:181)/`_clear_login_failures`(:191) | 同上 | except → 仅告警日志 | ✅ 不变 |
| b1 `auth_service.logout`(:202) | auth:blacklist | except → 200 + `degraded` 标记 | ✅ 不变(degraded 更快可见) |
| b1 `common/auth.py` jti 黑名单(:156) | auth:blacklist | except → fail-open 放行 | ✅ 不变(WS 侧 chat_ws `_jti_revoked` 同款) |
| b2 `category_service`(:27/:44) | category 缓存 / 商品库 | except → 降级直查直算 + 写失败日志 | ✅ 不变 |
| b2 `product_service._cached_detail_body`(:300/:311)/`invalidate_detail_cache`(:322) | product:detail | except → 降级直算 | ✅ 不变 |
| b2 `recommendation_service`(:67/:82) | 推荐缓存 | 同款降级 | ✅ 不变 |
| b3 `order_service._acquire_product_lock`(:148) | lock:product / 系统库 | except → **降级放行,DB 条件更新兜底** | ✅ 锁降级路径更快到达,DB 权威不变 |
| b3 `order_service._release_product_lock`(:165) | 同上 | except → 等 TTL 自然过期 | ✅ 不变 |
| b3 `review_service` stats/列表缓存(:108/:125/:228/:253/:273) | 评价库 | except → 回源 DB / 失效失败容忍 | ✅ 不变 |
| b2be2 `vector_retry_worker.process_once`(:67-68) | queue:vector:retry / 系统库 | 单轮异常被 `start_worker` 循环 try/except 兜住,仅日志 | ✅ 线程常驻不受影响 |
| b2be2 `vector_service._enqueue_retry`(:89) | 同上 | except → 日志兜底不上抛 | ✅ 不变 |
| b4 `conversation_service`/`presence_service`(本批新增) | 聊天库 | 各自 try/except 降级(F2 自愈 / 仅日志 / None) | ✅ 与 F3 同批设计,自洽 |

联调 R2 已实测降级态 13.9s → **9.2–20.5ms**(~700–1500×)、正常态 6–37ms 无回归(看板 v3.28 引 R2 §9);`tests/test_redis_client.py`(新增 82 行)以策略对象断言 + 计时性断言钉住 F3 语义。

→ **⚠️ 观察备案 S-1**(建议级,零代码):NoBackoff+0 使**瞬时抖动**(单次瞬断)不再被 10 次重试吸收,一次失败即走降级路径。所有消费方的降级路径与正常路径**输出语义等价**(回源 DB/放行/仅日志),正确性无损;仅瞬时抖动窗口内回源率略增。与 F3 注释「不再叠加故障短熔」的裁量一致,备案即可,无需改动。

#### A2 F1 房间补挂回调机制(`register_room_attacher`)与 b2 事件总线、b3 ORDER_PAID 订阅方交互 —— ✅

- **注册时序**:`routes/chat_ws.py:184` `conversation_service.register_room_attacher(attach_room_to_online_sids)` 在 `register_socketio_handlers` 内执行,后者由 `router.py:61-66` 在 `register_routes` 末尾调用(REST blueprint 全部接线后)——每个 `create_app()` 恰好注册一次。依赖方向 routes → services 合法(项目分层方向),services 层不反向 import routes;未注册时 `_room_attacher=None` 调用点 no-op(纯 REST/早期初始化安全)。
- **多 create_app(测试)安全**:① python-socketio `server.py:125` `self.handlers[namespace][event] = handler` 为字典赋值,**同名事件覆盖**(本机 venv 源码实证),重复注册 handler 幂等;② `register_room_attacher` 为 global 覆盖赋值,注册对象是模块级同一函数,重复注册无副作用。
- **异常隔离**:`conversation_service._attach_room_to_online`(:68-82)对 hook 调用整体 try/except,失败仅 `logger.warning`,**不阻断会话创建主流程**(MySQL 权威 + REST 补偿兜底);hook 内部遍历 `_SID_CTX` 用 `list()` 拷贝防遍历中变异。
- **与 b2 事件总线交互**:无共享状态。`events.register_all` 有 `_registered` 全局防重入(b2 既有),b4 的大量新增 create_app(8 个新测试文件)不会造成 ORDER_PAID 等 7 事件订阅者重复追加;`conftest` 个别用例显式 `_reset_for_tests()+register_all()` 是既有受控路径。`events.emit` 逐订阅者 try/except 隔离是总线契约本身,ORDER_PAID → `record_purchase` 链路不受 b4 改动影响(增量对该三文件零触碰)。

#### A3 `main.py` `socketio.run` 改造与启动线程三兄弟共存 —— ✅

- **daemon 化与退出语义**:三个后台线程全部 `daemon=True`——`vector-retry-worker`(b2be2 既有)、`order-timeout-sweeper`(b3 既有,:42)、`chat-presence-renew-{user}`(本批,presence_service.py:74-76,具名线程)。进程退出(SIGINT)daemon 线程立即终止,不阻塞;S-2 修复特意不走 `socketio.start_background_task`(threading 模式下为非 daemon,会拖住优雅退出),理由与 stop Event 精确取消机制在 docstring 留痕。
- **debug/reloader 无回归**:新 `main.py` `socketio.run(debug=app.config["DEBUG"], allow_unsafe_werkzeug=True)`——`DEBUG` 与 FLASK_ENV 同源(DevConfig=True/ProdConfig=False)。旧行为 `app.run(host, port)` 不传 debug 时 Flask 由 `app.debug`(同样由 FLASK_ENV 推导)决定 reloader,改造前后 reloader 行为一致,`allow_unsafe_werkzeug=True` 为 werkzeug 队列限制的开发定位参数(docstring 注明生产不传)。
- **TESTING 模式影响面**:`app.py:36` `socketio.init_app(app)` 恒执行(TESTING 亦然,`socketio.test_client` 依赖,决策点 9);vector worker/sweeper 在 TESTING 下跳过(app.py:47-55 既有条件);presence 续期线程仅真实 connect 触发,测试内由 `on_disconnect` 的 stop Event 清理,未断开的残留线程 daemon 属性保证不阻塞 pytest 退出。迁移 CLI(`flask --app main db ...`)走模块级 `app`,不进 `main()`,与 `socketio.run` 无交集——b4-be-T1 §C3/B8 已实测迁移 CLI 在改造后跑通,pytest 路径本次全量复跑 736/736 独立复核(见「运行时取证记录」)。
- **事件 handler 注册与 init_app 解耦**:handler 注册在 `common/socketio.py` 唯一实例上,init_app 每次绑定当前 app;多 app 场景(测试)由 A2 的同名覆盖语义保证取最后一次绑定。

#### A4 uploads `purpose=image_message` 扩展与 b2 商品图链路共存 —— ✅

- **目录隔离**:`common/uploads.py:111-113` 落盘规则 `UPLOAD_DIR/<purpose>/<年月>/`,product 与 image_message 天然分目录(与 avatar/student_card 同构),无路径交叠。
- **孤儿清理**:`upload_service.cleanup_orphan_product_images` SQL 显式 `Image.purpose == "product"` 过滤(upload_service.py:71)——聊天图**真实不参与**清理,docstring 注释(「消息即消费方;残留上传未发送的聊天图由 b6 复核」)与实际行为一致;启动任务(TESTING 跳过)不受影响。
- **五件套无分叉**:两条路径同一 `validate_and_save`(扩展名/MIME 配对/大小/魔数嗅探/sha256 改名),`routes/uploads._PURPOSES` 与 `upload_service.SAVEABLE_PURPOSES` 同值域、`common/uploads._PURPOSES` 为超集(含认证类用途),三层对齐。
- **横切防御**:WS `send_message` 对 image_id 校验 `owner_id == 本人 且 purpose == "image_message"`(conversation_service.py:698-700)——防冒用商品图/他人图片 id,REST 上传与 WS 引用闭环;管理员 9003 文案按 purpose 分支(「商品图片」/「聊天图片」)逐字对齐契约 409 example 的「管理员无交易能力」口径(非「无聊天能力」,注释显式防混)。

#### A5 conftest.py FakeRedis 增量对 b1–b3 既有测试的影响 —— ✅

- **additive 核验**:增量 = 新方法五件(`lpush/ltrim/lrange/hincrby/hdel`,全部先 `_maybe_fail()`)+ `hset` 扩展 redis-py 真实双签名(mapping 形式保留)+ `delete` 修正为三键空间(string/list/hash)+ `expire` 增记 `ttls`。既有签名兼容:b3 唯一既有调用点 `review_service._write_stats_cache` 用 `hset(key, mapping={...})` 位置参数形式,新签名 `(name, key=None, value=None, mapping=None)` 完全兼容。
- **`delete` 行为修正的等价性**:旧实现只清 string 空间,但 b1–b3 测试从未「写 list/hash 后 delete」(当时 FakeRedis 无列表方法),对外观察无差异;修正后 recent LIST 重写(delete+rpush)不再翻倍——属忠实度修正,b4-be-T1 R1 已判「必要」。
- **既有用例零改动核验**:`git diff 033b09ef..e97cf11f -- campus_backend/tests/` 中既有文件仅 `test_system.py`(+10/−5)——内容为契约钉死断言随 0.5.0 更新(version 0.4.0→0.5.0、paths 集合 +3 条),系契约驱动的既定维护,与 FakeRedis 无关;b1–b3 全部既有测试文件零改动。
- **动态回归**:本审查独立复跑全量 pytest **736 passed**(188.43s,exit 0),与看板 v3.29「736=732+4 恰对账」一致——既有用例零回退。
- **⚠️ 观察备案 S-4**(建议级,零代码):`FakeRedis.keys()` 仍仅扫 string 键空间(conftest 注释显式声明「仅扫描 string 键空间」),与真实 `KEYS` 跨类型语义有差异;当前无消费方对 LIST 键使用 keys()(b3 评价缓存为 string),纯备案防未来踩坑。

### B. 数据与配置接缝

#### B1 chat 两表与既有 14 表 FK 共存;school_id 冗余与隔离三件套一致性 —— ✅

- **迁移实查**(代码 + 运行时双源):`a3f8c2d91e47`(单提交 `882ed13e`,此后零改动)FK 约束名 7 个全部经 `model.prefix()` 参数化,模型与迁移统一引用 `src.model` 的 `FK_*` 常量(单一来源);MySQL 8.4 实库 `information_schema.referential_constraints` 实查:`int4-fk_conversations_user_a/user_b/school/last_message` + `int4-fk_chat_messages_conversation/sender/receiver` 全部在册,与既有表的隐式名(`int4-users_ibfk_1` 等)并存无撞名(8.0+ 约束名 schema 内唯一,重复即 1826 报错——前缀参数化正是防御此点)。成环 FK(`conversations.last_message_id ↔ chat_messages.conversation_id`)按 b1 教训后置 `create_foreign_key`(use_alter 的迁移等价),downgrade 先摘成环 FK 再逆序 DROP。
- **索引/唯一约束实查**:`uk_user_pair(user_a_id,user_b_id)`、`idx_user_a`、`idx_user_b`、`idx_conversation_created(conversation_id,created_at)` 全部在册;规范化读写同一 `min/max` 口径(`_find_pair`),撞库 IntegrityError 回滚转复用 200。
- **school_id 冗余与隔离三件套**:F5 后 `_own_conversation_filter`(conversation_service.py:347-360)为列表与 WS 自动 join 的**唯一共享口径**(school_id 等值 + `or_` 双侧成员);`list_conversations` 叠加 `scoped_query` 冗余同校条件(幂等);WS 无请求上下文场景 `conversation_ids_of` 由已验身 user 显式传 school_id(S-3 统一);创建时冗余 school_id=双方共同学校(对端校验链已含同校)。Redis 聊天键无 school 段(docstring 备案:会话 id 全局唯一替代,b3 S-3 同族口径)——实测键名 `chat:conv:1:recent` 与备案一致。
- **防探测一致性**:非双方/不存在/跨校对端一律 `404/9002` 不可区分(`conversation_not_found`/`peer_not_found` 统一出口),管理员 `9003`,与自己 `9001` fields.peer_id——REST 与 WS 两侧复用同一 service 函数,无分叉。

#### B2 Redis 库位分配与联调实测键位 —— ✅

- 集成参数实测(后端 `.env`,值经运行时取证非仅文件):`REDIS_DB_BASE=12` + `CHAT_DB_OFFSET=0` → 聊天库 **db12**;`SYSTEM_DB_OFFSET=3`/`REVIEW_DB_OFFSET=1`/`PRODUCT_DB_OFFSET=2` → db15/db13/db14(本联调态均为 0 键,语义分配正确、无键误落)。
- **键位取证**:db12 实测 5 键——`chat:conv:{1,3,4,5}:recent`(LIST)+ `chat:conv:3:meta`(HASH),全部带 `chat:` 前缀;online 键 0(无活跃连接,disconnect DEL / TTL 60s 形态正确)。
- db0–11 全 0:主仓语义(db0–3)既有键已随 TTL 自然过期,本批零触碰形态一致(无残留、无新增、无跨库写入)。

#### B3 `CHAT_*` 配置进 config.py 与 .env.example —— ✅

- `CHAT_ONLINE_TTL_SECONDS`/`CHAT_ONLINE_RENEW_INTERVAL_SECONDS` 经既有 `_env_int` 家族入 `config.py:206-211`(默认 60/45),与 `REVIEW_WINDOW_DAYS` 等既有条目同风格;presence 服务仅从 `app.config` 读取(无散落 os.getenv)。
- `.env.example` 增量两行在场(:84-89,含语义注释「须小于 TTL」),与 config 同步。

#### B4 配置与密钥 —— ✅

- `git check-ignore`:`.env`、`campus_backend/.env`、`campus_frontend/.env` 均被忽略;`git ls-files` 全库 grep 与 `git show HEAD:...` 核实三者均**未被 git 跟踪**;本增量 diff 中 env 相关仅 `campus_backend/.env.example`(+6,模板)。
- 无硬编码凭据:`SECRET_KEY` 默认 `dev-insecure-secret-key` 为既有开发兜底口径(b0 起不变,非本批引入);增量代码 grep 无密码/token 字面量;联调 `.env` 降级演练已由联调 R1 以 md5 前后一致留证复原。

### C. 运行时取证(实查非转述)

#### C1 MySQL —— ✅

`int4-` 前缀 **16 表**在册(`SHOW TABLES` 排序清单:alembic_version / auth_applications / campuses / categories / **chat_messages** / **conversations** / favorites / images / order_status_logs / orders / payments / product_images / products / reviews / schools / users = 13 既有业务 + 2 聊天 + 版本表);`b4be-`/`int3-`/`int2-`/`b3be-` 旧前缀 information_schema 实查**零残留**。

#### C2 Redis —— ✅(含备案 S-3)

- db12 聊天键抽查:`chat:conv:3:meta` HASH 字段 `unread_b=2`、`last_message_id=35`、`last_message_at=2026-10-27T11:10:48+08:00`,与 MySQL `int4-conversations` id=3 行(`last_message_id=35`)及 `int4-chat_messages` 权威 COUNT(receiver=user_b=5 未读=2)**逐值一致**——F5 水位防御的「一致性」面实测成立;`chat:conv:3:recent` LIST 头两条 message_id 35→34(新→旧序正确),条目七字段齐(message_id/sender_id/content_type/content/image_id/created_at/read_at);`chat:conv:1:recent` llen=41(≤50 上限内)。
- **⚠️ 备案 S-3**:该 meta 键 `ttl=-1`(无 TTL)——系 R1 时代(F2 修复前)写入的存量键,内容当前可信(F5 水位比对放行 + 实测与权威一致),但与 F2「成功写顺续期 + TTL 兜底」的新口径不一致。联调 R2/v3.28 已将「存量键一次性清洗」作 F6 P3 备案,维持该处置:发布级调试顺手 `DEL chat:conv:*`(聊天库纯缓存可安全重建)即可归一,不构成本批缺陷。
- db13/14/15 与 db0–11 全 0,归属正确(见 B2)。

#### C3 Mongo —— ✅(含观察 S-2)

- `campus_market_int4` 三集合(product_vectors / user_behaviors / user_profiles)与既有 `campus_market`(同三集合,b2/b3 数据,最新记录 2026-10-23)并存,**互不串扰**(`MONGO_DB=campus_market_int4` 实测生效)。
- `int4.product_vectors` = **3 条**(与 Chroma 双写一致;权威副本字段 product_id/dim=1024/model/text_hash/school_id/status/updated_at 齐全,updated_at 2026-10-27T10:55+08:00 联调时段)。注:先前探查误用集合名 `product_texts`(不存在)曾报 0,纠正集合名后双写一致,特此留痕防误读。
- **⚠️ 观察 S-2**(建议级,零代码):`int4.user_behaviors` = **0 条**。归因:联调用例为 API 直连造会话/发消息(联调 R1 §2/§3),不触达商品详情(无 `PRODUCT_VIEWED` → view 流水)与支付(无 `ORDER_PAID` → purchase 流水),`user_behaviors=0` 与联调范围**一致,非管道故障**;Mongo 通道健康已由向量 3 条间接证实。画像管道在 int4 库的写入路径留待第 7 步发布级调试演示链路(含详情浏览/支付)自然覆盖,届时可顺带取证一条流水,无需本批动作。

#### C4 Chroma —— ✅

`product_vectorsint4` 集合在册(v2 API 实查,且为主库同名集合清账后的唯一集合),**count=3**(ids 1/2/3 = 联调 3 商品);metadata 六字段口径逐条核对:`seller_id/category_id/price/school_id/campus_id/status` 与 b2 管道一致,**均带 school_id**(隔离字段在册)。

#### C5 运行服务 —— ✅

- 5030:`/api/health` ok(embedding local/up、chroma up、mongodb up);`/api/openapi.json` version **0.5.0**,36 path items / **43 REST operations**——契约路径全覆盖;任务书「44 规则」口径 = 43 REST + swagger-ui 蓝图 `/api/docs/`(尾斜杠)首页路由(b4-be-T1 R1 起的同款统计口径),本审查以「契约 43 operations + docs 蓝图」对账,无缺路径。
- 5200:`/api/health` 经代理 200;`/socket.io/?EIO=4&transport=polling` 经代理与直连 5030 均 `0{"sid":...,"upgrades":["websocket"]}` 握手一致——WS 代理通道实测在线。
- vite.config F4/F7 接管代码带 `// 仅 dev server 生效——本文件不参与 vite build 产物` 注释,与 E2 产物扫描互证。

### D. 契约与文档接缝

#### D1 CHANGELOG 0.5.0 与 websocket v0.2.0 状态标注 —— ✅

- CHANGELOG 0.5.0 条目(操作人 b4api/变更摘要/影响说明三段完整)与实际文件逐项一致:4 接口、6 schema(名称逐一在 openapi `components/schemas`,引用计数 10 处可解析)、uploads enum `[product, image_message]`(:2162)、50xx「无专属码」处置与 `errors.py` 注释同步(聊天域段注释改为「无专属码,全复用」,60xx 预留保留)、排序三键勘误补登、Forbidden description 语境中立化。
- websocket-事件.md 头部「v0.2.0(批次 4 已定稿)」标注、事件总表状态列「v0.2.0 已定稿」、`typing` 维持 P2 预留——与批次计划 §5.5 验收一致。
- 前端 `types.ts` 生成类型同步(purpose 联合类型 `product | "image_message"` 与契约逐字一致);`test_system.py` paths 钉死集合同步 +3。契约四方一致(openapi ↔ routes ↔ src/api ↔ mock)在单端 T1 已逐字段比对,本审查抽查无漂移;联调 R1「gen:api 幂等」凭据在案。

#### D2 进度看板 v3.30 记录一致性(抽查 5 枚 hash,实抽 8 枚) —— ✅

`e4187a5d`(R3 集成 HEAD)/ `ac043c70`(R3 报告入库,现 HEAD 父提交)/ `84739f9f`(F5 续补)/ `26017069`(F7 续补)/ `a51fbdc0`(分诊修复并入)/ `0297764e`(双端首次并入)/ `a2dee088`(F3)/ `743d001f`(F4)——**8 枚全部命中真实 commit**,4 个 merge 节点提交主题与看板 v3.24/v3.27/v3.29 叙述逐字对应;分支头 `e97cf11f` 与任务卡一致。统计口径差异(55/49 → 54/50)见卷首注记,无实质矛盾。主仓误合并事故(v3.27)已在看板留痕且 `git reset` 纠正,main 现状 53ab3667 纯 docs、无代码残留(v3.24 清理核验 + 本审查 `033b09ef..e97cf11f` 边界双确认)。

#### D3 `typing` P2 红线与 docs 越界 —— ✅

- 全仓扫描:后端 `chat_ws.py` 无 typing handler、前端 socket 事件常量表(socket.ts:25-32)与 mock/socket.ts 无 typing 事件——**零实现零依赖**;仅 ProductListPage/SearchPage 两处 b3 时代注释文案含「typing 时的 URL 签名」字样,系表单草稿语义非聊天输入中,非违规。
- docs 增量边界:`033b09ef..e97cf11f` 中 docs/ 改动仅 `docs/review/` 三件(b4-be-T1 / b4-fe-T1 / b4-联调-R1),docs/plan 与 docs/api 零改动——符合「报告原文落盘存档」边界,无越界。

### E. 迁移与构建

#### E1 迁移链从零重放证据 —— ✅

- revision 链核对:`None → 9539b1447ed4(b0)→ b7da4a2a0b72(b1)→ 0ba95ef975bf(b2)→ c81e7c2d9f40(b3)→ a3f8c2d91e47(b4)`,单线无分叉,`down_revision` 逐一咬合。
- 从零重放实证**引用既有凭据**(本审查不触碰 int4 正式数据):b4-be-T1 §C3 于独立临时库 `campus_trading_t1chk`(前缀 `t1chk-`)执行 `upgrade`(16 表,聊天两表 + 7 FK + uk 在册,成环 FK 后置建成功)→ `downgrade c81e7c2d9f40`(14 表,聊天两表零残留)→ 再 `upgrade`(16 表恢复),测后 `DROP DATABASE + REVOKE` 清理完成;联调 R1 于 int4 集成库完整迁移(16 表 @ `a3f8c2d91e47`)同向佐证。本审查复核 int4 正式库 `int4-alembic_version = a3f8c2d91e47` 在册、迁移文件自提交后零改动——证据链闭合。

#### E2 前端 build 产物抽查 —— ✅

- `pnpm build` 本审查复跑:**201ms 干净通过**(rolldown,无警告阻断)。
- 产物四项扫描(dist/):`.map` 文件 **0**(无 sourcemap);`/Users/syn`、`campus_backend`、`.worktree` 内部路径 **0**;`VITE_USE_MOCK` 字符串与 mock 模块标识(`mockConversations`/`api/mock`)**0**(mock 分支构建期消除,联调态 `campus_frontend/.env` `VITE_USE_MOCK=false` 生效且该文件不入 git);代理 target(127.0.0.1:5030)**0** 泄漏。dist 为 gitignored 验证性产物,未入 git。

---

## 二、阻断汇总

**0 项。** 全部清单条目(A1–A5 / B1–B4 / C1–C5 / D1–D3 / E1–E2)通过,无 ❌。

## 三、建议汇总(均备案性质,零代码改动要求)

| # | 级别 | 条目 | 内容 | 建议处置 |
| --- | --- | --- | --- | --- |
| S-1 | P3 备案 | A1 | F3 NoBackoff+0 后,瞬时抖动(单次瞬断)不再被重试吸收,一次失败即走各消费方降级路径——输出语义等价、正确性无损,仅抖动窗口回源率略增 | 看板留痕一句即可(b3 P2-2 同族收敛结论已含此裁量) |
| S-2 | P3 观察 | C3 | `int4.user_behaviors`=0 系联调用例范围使然(无详情浏览/支付触点),非管道故障;int4 库画像写入路径尚无直接流水证据 | 第 7 步发布级调试演示链路(含详情/支付)顺带取证一条 view/purchase 流水,归档即可 |
| S-3 | P3 备案 | C2 | db12 存量无 TTL meta 键(`chat:conv:3:meta` ttl=-1,R1 时代遗留):F5 水位防御保证内容可信(实测与 MySQL 逐值一致),但与 F2「TTL 兜底」新口径不一致 | 维持联调 R2/v3.28 既有 F6 备案:发布级调试顺手 DEL 聊天库前缀键归一(纯缓存可安全重建) |
| S-4 | P3 备案 | A5 | FakeRedis `keys()` 仅扫 string 键空间(注释显式),与真实 KEYS 跨类型语义有差异;当前无消费方受影响 | 维持注释现状;未来若有 LIST/HASH 键使用 keys(pattern) 的需求,先扩桩再消费 |

## 四、运行时取证记录(2026-10-27 实查)

```text
容器:campus-mysql/campus-redis/campus-mongo/campus-chromadb 全部 Up(healthy) · 侧车 8010 embedding local/up(经 5030 health)
MySQL:int4- 16 表在册;旧前缀(b4be-/int3-/int2-/b3be-)零残留;int4-alembic_version=a3f8c2d91e47
       7 FK 约束名 int4-fk_* 前缀参数化在册;uk_user_pair/idx_user_a/idx_user_b/idx_conversation_created 在册
       conv3 权威值:last_message_id=35;receiver=user5 未读 COUNT=2
Redis(认证经容器 env,密码未出容器/对话):db12=5 键(chat:conv:{1,3,4,5}:recent + chat:conv:3:meta)
       meta: unread_b=2 / last_message_id=35 / last_message_at=2026-10-27T11:10:48+08:00 / ttl=-1(S-3)
       recent 条目七字段齐、新→旧序;db13/14/15=0;db0–11=0
Mongo:campus_market(既有,最新 2026-10-23)‖ campus_market_int4(三集合同构)互不串扰
       int4.product_vectors=3(与 Chroma 双写一致);int4.user_behaviors=0(范围使然,S-2)
Chroma:product_vectorsint4 count=3;metadata 六字段 ×3 条,均含 school_id
服务:5030 health ok;openapi 0.5.0(36 paths/43 operations)+ swagger 蓝图;5200 /api 200、/socket.io 握手 sid 签发
动态:后端 pytest 全量 736 passed(188.43s,本审查独立复跑);前端 pnpm build 201ms 干净;产物 0 sourcemap/0 泄漏/0 mock 残留
依赖实证:redis-py 8.1.0 默认 Retry(ExponentialWithJitterBackoff,10) → F3 Retry(NoBackoff,0);
         python-socketio handlers[ns][event] 字典赋值(同名覆盖)→ 多 create_app 幂等
```

## 五、总结论

**接缝交叉审查 B1:零阻断,4 项 P3 备案/观察(S-1–S-4,均零代码)。**

本批对共用件的三处改动(F3 redis 客户端重试策略、F1 房间补挂回调、main.py socketio.run 改造)经逐消费方波及取证,对 b1–b3 既有语义**零破坏**:故障路径全部保持既有降级设计(F3 仅缩时延不改语义)、事件订阅与 handler 注册在多 create_app 下幂等、三后台线程 daemon 化共存且 TESTING 影响面受控。数据与配置接缝(表前缀/FK 参数化/库位/配置家族/密钥纪律)代码与运行时双源一致;契约三件与看板留痕与实际吻合;迁移链重放凭据闭合;前端联调态产物干净。`integration/b4-chat` @ `e97cf11f` 相对 main 的全部增量在接缝面**未发现单端审查遗漏的跨模块问题**,具备进入 G2 门禁汇报的条件(阻断面以 B 级三报告汇合为准)。

_审查报告完 · B1 实例(接缝交叉)· 落盘未 commit_
