# b3 交易域批次审查 · 后端增量（B 级 · 第 6 步）B1

- 批次：b3be（交易域后端）· 集成 worktree `.worktree/int3`（分支 `integration/b3-order` @ `d7b8e5c6`）
- 审查范围：`git diff 9ab84a44..d7b8e5c6 -- campus_backend/`（28 文件，+3813/−23；13 提交，`git log` 见附录 A）
- 契约基线：`docs/api/openapi.yaml` 0.4.0（冻结）；任务卡 `docs/plan/backend/03-交易模块.md`；批次计划 `docs/plan/03-交易域.md`
- 审查方式：只读审查 + 动态验证（ruff / pytest / 迁移临时库实测 / 存储四件套只读核查 / gen:api 漂移复核）；未改动被审分支任何文件（唯一写入即本报告）
- **总结论：✅ 通过（阻断 0 · 建议 6）**——实现与契约 0.4.0 及任务卡逐项对齐，隔离真实生效、迁移实测可逆、579 测试全绿；登记 6 条建议（含对联调-L1/L2 的独立复核评级，均维持 P3、定性修正），无阻断项。

---

## 1. 批次审查清单逐条回执

### 1.1 跨模块接缝 —— ✅ 通过

- **鉴权**：10 接口全部 `verified_required`（`routes/orders.py:34-105`、`routes/users.py:68-82`）；管理员 9003 在 service 入口统一拦截（`order_service.py:277、352、395、418、481、530、564`，`review_service.py:146`），文案与契约各 `admin_forbidden` 示例逐字一致。
- **school_id 作用域**：列表走 `scoped_query(Order)`（`order_service.py:362`；`Order.school_id` 冗余隔离列 `model.py:634-640` 段）；单订单读写以「本人买卖双方」校验覆盖（`_own_order_or_404`，`order_service.py:377-390`，防探测 404/9002）；下单商品本校校验 `order_service.py:187`；用户主页同校/管理员口径 `user_service.py:_visible_user_or_404`（diff 段）；`close_expired` 全量扫描属系统批处理语义，有注释备案（`order_service.py:598-599`，对齐 vector worker 先例，隔离由表前缀保证，不构成跨校泄漏面）。
- **缓存键**：下单锁系统库（`SYSTEM_DB_OFFSET`）、评价键评价库（`REVIEW_DB_OFFSET`），落位有钉死测试（`test_review_service.py` `test_redis_db_offsets_pinned`）。⚠️ 键名未带 school 段（与 b2 商品键风格有张力），见建议 S-3——无隔离风险（PK 全局唯一）。
- **Mongo/Chroma**：b3 无新增查询面；`record_purchase` 复用 b2 `_record` 链路，画像按 `user_id` 查询、行为流水文档带 `school_id` 字段（`behavior_service.py:263`）；Chroma 复用 b2 `update_status_metadata`（metadata 含 school_id，联调 §2.3 观测证实）。

### 1.2 契约四方一致（本端：openapi.yaml ↔ routes）—— ✅ 通过

逐接口比对（10 操作 × 路径/方法/状态码/响应结构/错误码/message）：

| 契约操作 | 实现 | 比对结果 |
| --- | --- | --- |
| `POST /orders` | `routes/orders.py:33-38` → `order_service.create` | ✅ 校验链与契约 description（`openapi.yaml:2337-2340`）顺序一致：管理员→存在/本校 9002→非 on_sale 3001（三态 message 逐字）→自家 9003→字段 422 殿后 |
| `GET /orders` | `routes/orders.py:41-54` | ✅ role 缺省 bought、status 枚举 9001、分页契约一致；管理员 9003 message 逐字 |
| `GET /orders/{id}` | `routes/orders.py:57-61` | ✅ 买卖双方/第三人 9002；快照绕过可见性矩阵（deleted→`product: null`，`model.py` `to_summary_dict`，有测试 `test_detail_deleted_product_snapshot_null`） |
| `POST .../pay-intent` | `routes/orders.py:64-69` | ✅ body 可省略（`_json_payload(optional=True)`）；qr_content 固定文案逐字（`order_service.py:59`）；复用语义 channel 保持首值（docstring 备案，契约未定序，裁量合规） |
| `GET .../pay-status` | `routes/orders.py:72-81` | ✅ 严格前置 9003 不补建；查询即推进单事务；幂等；`Cache-Control: no-store` 为实现加强（契约未声明，不违背） |
| `POST .../complete` | `routes/orders.py:84-89` | ✅ pending 专属文案逐字（`order_service.py:534-538`）；sold_at 落库 |
| `POST .../cancel` | `routes/orders.py:92-97` | ✅ 双分叉（refunded 置位 `order_service.py:573-574`）；终态三分文案逐字（`:550-554`） |
| `POST .../review` | `routes/orders.py:100-106` | ✅ 字段/结构一致；校验链顺序见建议 S-1（联调-L1） |
| `GET /users/{id}` | `routes/users.py:67-71` | ✅ 注册在 `/me` 后 + int converter（不吞 me，有专测 `test_users_me_not_swallowed_by_int_converter`）；UserPublicProfile 7 字段齐 |
| `GET /users/{id}/reviews` | `routes/users.py:74-83` | ✅ PaginatedData 五字段齐；条目 ReviewItem 八字段齐 |

响应字段逐项核对：`OrderSummary/OrderDetail/PayIntentData/PayStatusData/ReviewItem/ReviewStats/UserPublicProfile/OrderStatusLogItem` 的 required 字段实现全部齐备（`model.py` 序列化 + `order_service.py:445-452/455-462`、`user_service.py` 主页组装）；envelope `{code,message,data}` 与分页（1 起/默认 20/上限 100，`pagination.py:15-17`）与契约 `PageParam/PageSizeParam` 一致。唯一 message 漂移：4001 文案比契约 example 长（并入 S-2/联调-L2）。

- **CHANGELOG.md**：0.4.0 条目登记 10 接口、4001、12 schema、orders tag、修订 6 项、双端影响说明 ✅（`docs/api/CHANGELOG.md`）。
- **openapi-typescript 重生成**：`pnpm gen:api` 后 `git status --porcelain` 零输出——**零漂移**（本次独立复核，与联调 R1 结论一致）。

### 1.3 分层与依赖方向（全仓扫描）—— ✅ 通过

- `db = SQLAlchemy()` 仅 `model.py:14`；`model.py` 仅 import `os/datetime/flask_sqlalchemy`，无反向依赖（`model.py:8-11`）。
- routes 无 `import app`、无 `db.session` 写操作（全目录 grep 零命中，`routes/orders.py` docstring 口径与实现一致）。
- services 无 `make_response/jsonify/Response`（零命中）。
- 散落 `os.getenv`：仅 `model.py:38` `prefix()` 读 `DB_TABLE_PREFIX`（b1 起既有豁免，注释说明迁移层无法读 app.config；b3 未新增）。
- `common/` 无反向引用 services/routes（`common→model` 为既有允许方向：`auth.py:18`、`security.py:15`、`uploads.py:18`）。
- service 间方向无环：`review_service→order_service` 仅引公开名 `admin_rejected/get_buyer_order`（`review_service.py:34`，遗留 #8 教训兑现）；`product_service` trading 买方判定直查 `Order` 模型不 import order_service（`product_service.py` diff 段，决策点 13 兑现）。

### 1.4 隔离参数真实生效 —— ✅ 通过（只读实测）

不看 `.env` 写了什么，查运行时真实值：

- **MySQL**：`campus_trading` 库实查仅 `int3-` 前缀 14 表（orders/order_status_logs/payments/reviews 四新表在场），`int3-alembic_version` = `c81e7c2d9f40`（b3 head）。
- **Redis**：db12=0 / db13=4（`review:user:{1,2,3}:stats` + `review:user:2:page:1`）/ db14=1（商品缓存）/ db15=0（锁键已随 TTL/释放清空）——评价键、锁键落在正确库。
- **Mongo**：`campus_market_int3` 三集合（user_behaviors 10 / user_profiles 3 / product_vectors 14）；主仓 `campus_market` 独立并存无串扰。
- **Chroma**：唯一集合 `product_vectorsint3`（cosine）。

### 1.5 桩与真实依赖一致性 —— ✅ 通过（附 S-6 备案）

- `FakeRedis.set(key, value, nx=, ex=)`（`tests/conftest.py:121-128`）：签名与返回值（成功 `True`/NX 失败 `None`）与 redis-py（decode_responses=True）一致；调用方 `order_service.py:147-151` 以 `is True` 判定，两侧语义吻合。`setex(key, seconds, value)` 位置参数兼容；`hset(mapping=)/hgetall/keys` 与 `review_service` 调用形态匹配（`review_service.py:108-115/125-129/225/250/270-272`）。
- `fake_mongo`/`fake_embedding` 本批零触碰（conftest diff 仅 FakeRedis 增量 + `import fnmatch`），b2be2 桩语义未被破坏。
- 并发防线测试不依赖桩语义：`test_order_service.py:828-909`（双 SQLite 会话交错推进恰一次）与 `:910+`（cancel 赢家变体 9003）用真实 service 代码 + 独立会话，覆盖 B-1/B-2 修复点。
- 桩能力缺口备案见 S-6（`ex` 不回收 TTL、`hset` 返回值偏差、`keys` 只扫 string 空间——当前均无消费方受影响）。

### 1.6 配置与密钥 —— ✅ 通过

- `.env` 未入 git（`.gitignore:15-22`，`git ls-files` 仅 `.env.example` 被跟踪）；批次 diff 无硬编码凭据（扫描唯一命中为 `secrets` 模块随机单号生成，非凭据）。
- `.env.example` 四变量同步（`ORDER_TIMEOUT_SWEEPER=1`/`PAY_TIMEOUT_MINUTES=30`/`ORDER_SWEEP_INTERVAL_SECONDS=60`/`REVIEW_WINDOW_DAYS=30`，diff 可见）。
- `config.py:54-66`（`_env_float`，联调演练 0.05 分钟的浮点解析备案）+ `:196-205`（四配置）；`errors.py:44`（4001 登记入 40xx 段）；`redis_client.py:18-19`（`REVIEW_DB_OFFSET=1`）——新增变量全部在配置处登记。

### 1.7 迁移可重放 —— ✅ 通过（临时库实测 + 静态审读双证据）

实测（共享 MySQL 建临时库 `campus_trading_mchk`，`MYSQL_DB` 环境变量覆盖 + `campus_app` 临时授权；**int3 现有数据全程未触碰**，测后复查 14 表 @ head 完好）：

1. 空库 `flask db upgrade`：`9539b1447ed4(b0)→b7da4a2a0b72(b1)→0ba95ef975bf(b2)→c81e7c2d9f40(b3)` 全链通，14 表全 `int3-` 前缀（隔离前缀在迁移路径真实生效的又一证据）；
2. `flask db downgrade 0ba95ef975bf`：b3 四表删净（14→10），version 回退 ✅；
3. 再次 `upgrade`：复建 14 表回 head ✅；
4. 清理：`DROP DATABASE campus_trading_mchk`（复查 leftover=0）+ `REVOKE` 临时授权 ✅。

静态审读：`migrations/versions/c81e7c2d9f40_b3_order_domain_tables.py` FK 约束名全部经 `src.model` `FK_*` 常量前缀参数化（模型/迁移单一来源）；downgrade 依赖逆序 DROP、不先删复合索引（b1 MySQL 1553 教训注释在场）；与 b1/b2 迁移模式一致。➖ 列类型一处与任务卡字面差异见 S-4。

### 1.8 前端集成面（本端职责：后端实际返回 vs 契约声明）—— ✅ 通过

联调 R1 冒烟 17 项经前端代理链路执行，后端实际返回与契约声明逐项一致，唯一偏差即评价接口错误码顺序（联调-L1，见 §2 评级，非契约明文不符）；pay-status 直连/代理逐字节一致；错误码兜底（1004/9002/9003/3001/9001/4001）均有真实链路验证记录。前端路由四态与 mock 对照由前端侧审查 agent 负责，不在本报告范围。

### 1.9 横切一致性 —— ✅ 通过（附 S-5）

- 分页：`parse_pagination` 全局单实现（1/20/100、9001 字段级），orders 列表与 reviews 列表均复用，`page=0`→9001 有联调证据。
- 响应体：`responses.success` 统一 `{code:0,message:"ok",data}`；`failure` 统一 ErrorCode 三元组。
- 错误码表：`ErrorCode` 集中定义无分叉；b3 仅增 4001；管理员 9003 文案按 action 参数化与契约 7 处示例逐字一致。
- ⚠️ 校验顺序裁量分叉：create 字段殿后（契约明文）vs pay-intent 字段先于状态（`order_service.py:421-434`）vs review 字段殿后（`review_service.py:164-176`）——见 S-5。

---

## 2. 联调登记问题独立评级

### 联调-L1（评价接口错误码顺序）—— 独立评级：⚠️ 建议（维持 P3，定性由「契约不符」修正为「契约未定义组合行为的校验顺序裁量」）

- **核验**：`review_service.create` 校验链为「管理员→订单存在且买家→仅 completed 9003（`:154-155`）→一单一评 9003（`:156-158`）→窗口 4001（`:159-162`）→rating/content 字段 9001（`:164-176`）」，即一单一评检查确先于字段校验（联调定位属实）。
- **判独立定级依据**：
  1. 契约 `POST /orders/{id}/review`（`openapi.yaml:3260-3379`）422 声明为「字段校验失败（rating 越界 / content 超长）」，**未声明字段校验优先于业务状态检查**；对「已评价订单 + 非法参数」的组合，契约同时给出「重复评价→9003」（`:3350-3355`）与「rating 越界→422」（`:3368-3379`）两种期望，无唯一答案；
  2. 同契 `createOrder` 明文校验链「…自家 9003 → **字段 422 殿后**」（`openapi.yaml:2337-2340`），本实现 review 链序与自家契约风格自洽（`review_service.py:142` docstring「校验链（契约顺序）」即据此）；
  3. 批次计划冒烟期望（rating=6→9001、501 字→9001）在**未评价订单**上已兑现（联调补充定位证实 422/9001 正确）——拦截行为正确、无脏数据（`uk_order` 兜底 `:191-193`）、有专测（`test_duplicate_review_9003_uk_backstop`、`test_review_field_validation_9001`）。
- **故不构成「契约不符」阻断**；但「同一非法参数在不同订单状态下错误码漂移（9001↔9003）」对前端错误提示体验有真实影响，登记建议。
- **最小修复方向**：将 `review_service.py:164-176` 字段校验块前移到 `:154`（completed 检查）之前（与 pay-intent「字段先于状态」口径统一），或在 openapi.yaml review description 补一句校验链顺序声明（走契约修订）。

### 联调-L2（4001 message 硬编码 30 天）—— 独立评级：⚠️ 建议（维持 P3）

- **核验**：`errors.py:44` `ORDER_REVIEW_WINDOW_EXPIRED = (4001, 409, "评价期已过，订单完成后 30 天内可评价")` 为静态三元组，`review_service.py:162` 直接抛出——`REVIEW_WINDOW_DAYS` 调整时 code/HTTP 正确、message 不联动（联调定位属实）。
- **附加发现**：契约 `window_expired` example message 为「评价期已过」（`openapi.yaml:3348`），实现文案更长——契约 example 非强制逐字（与 qr_content 的「逐字」明示不同），属轻微漂移一并归入本条。
- **不升阻断理由**：状态码与拦截逻辑正确、4001 三元组有钉死测试（`test_review_window_error_code_pinned`）；纯展示文案问题。
- **最小修复方向**：改为动态 message（`ApiError(ErrorCode.ORDER_REVIEW_WINDOW_EXPIRED, message=f"评价期已过，订单完成后 {current_app.config['REVIEW_WINDOW_DAYS']} 天内可评价")`）或对齐契约 example 短文案；**注意** `test_review_window_error_code_pinned`（`test_review_service.py:220-228`）把现文案钉死，修复须同步更新该断言。

---

## 3. 建议项汇总（6 条，均非阻断）

| # | 级别 | 位置 | 现象与建议 |
| --- | --- | --- | --- |
| S-1 | ⚠️ 建议 | `review_service.py:142-176` | 联调-L1：评价字段校验殿后于业务检查，非法参数错误码随订单状态漂移；建议字段校验前置或契约补校验链声明（详见 §2） |
| S-2 | ⚠️ 建议 | `errors.py:44` | 联调-L2：4001 message 硬编码「30 天」未随 `REVIEW_WINDOW_DAYS` 联动，且比契约 example 文案长；建议参数化或对齐（详见 §2） |
| S-3 | ⚠️ 建议 | `order_service.py:136-137`、`review_service.py:54-59` | Redis 键未带 school 段：`lock:product:{id}`/`review:user:{id}:*` 按全局唯一 PK 命名，与 `auth.py:33-34`「批次 2 起商品域键前置 g.school_id」约定有风格张力；契约键表本身无 school 段、PK 全局唯一 + Redis 库偏移隔离，**无串扰风险**。建议在 auth.py docstring 或键常量处备案「按全局唯一 PK 命名的键免 school 段」，防 b4/b5 复用时风格漂移 |
| S-4 | ⚠️ 建议 | `model.py:795`、迁移 `c81e7c2d9f40`（rating 列） | `rating` 落 `sa.SmallInteger`（MySQL SMALLINT），任务卡/批次计划 §3.0 存储纪律写「TINYINT」；模型与迁移内部一致、值域 1-5 由 service 校验，功能等价。建议下批次顺手对齐 `TINYINT` 或在任务卡备案 |
| S-5 | ⚠️ 建议 | `order_service.py:282-293` vs `:421-434` vs `review_service.py:164-176` | 接口间「非法参数 × 非法状态」组合行为三种裁量：create 字段殿后（契约明文）、pay-intent 字段先于状态、review 字段殿后。建议统一为「字段校验前置」并将口径写入 backend/00 骨架规范，减少前端错误码兜底分支 |
| S-6 | ⚠️ 建议 | `tests/conftest.py:121-171` | FakeRedis 桩-真实偏差备案（均无当前消费方）：① `set(ex=)` 不做 TTL 回收——「锁 TTL 过期后重抢」分支无测试覆盖面；② `hset` 返回 `len(mapping)` 而真实 redis-py 返回新增字段数；③ `keys()` 仅扫 string 键空间（真实扫全类型）。b4 复用桩时注意 |

---

## 4. 动态验证记录

| 项 | 命令 | 结果 |
| --- | --- | --- |
| lint | `UV_CACHE_DIR=/tmp/uvcache-int3 TMPDIR=/tmp uv run ruff check .`（int3/campus_backend） | **All checks passed!**（exit 0，零错） |
| 测试 | `UV_CACHE_DIR=/tmp/uvcache-int3 TMPDIR=/tmp uv run pytest -q --basetemp=/tmp/wc-int3b` | **579 passed in 248.82s**，无跳过（基线 579 一致；tests 零改动） |
| 契约类型漂移 | `pnpm gen:api`（campus_frontend）→ `git status --porcelain` | **零漂移**（独立复核） |
| MySQL 隔离 | `docker compose exec mysql ... information_schema.tables WHERE table_schema="campus_trading"` | 仅 `int3-` 前缀 14 表；`int3-alembic_version`=`c81e7c2d9f40` |
| Redis 隔离 | `redis-cli -n {12..15} DBSIZE`（容器内 `$REDIS_PASSWORD`，密码未回显） | db12=0 / db13=4（review 键） / db14=1 / db15=0；键名 `review:user:{id}:stats`/`page:{n}` 与契约键表一致 |
| Mongo 隔离 | `mongosh --authenticationDatabase admin` listDatabases + getCollectionNames | 业务库仅 `campus_market`（主仓）+ `campus_market_int3`；int3 库 user_behaviors 10 / user_profiles 3 / product_vectors 14 |
| Chroma 隔离 | v2 API collections | 唯一集合 `product_vectorsint3` |
| 迁移可重放 | 临时库 `campus_trading_mchk`：upgrade 全链 → downgrade 0ba95ef975bf → upgrade；测后 `DROP DATABASE` + `REVOKE` | 三段全通（§1.7）；临时库已删净（leftover=0）；int3 库全程未触碰 |
| 服务健康 | `curl :5030/api/health` | overall ok，embedding local/up（qwen3_embedding_0_6b, 1024 维） |
| 收尾 | `git status --porcelain`（int3） | **0 输出，干净**；运行中服务/容器未启停；int3 `.env` 未动 |

## 附录 A：批次提交列表（`git log --oneline 9ab84a44..d7b8e5c6 -- campus_backend/`）

```
6d8d0599 test(profile): 补评价零画像行为断言（G1 BE-S2）
4a7d6362 fix(order): pay-intent 非法状态文案对齐契约 example（G1 BE-S1）
f9b7f0a9 fix(order): pay-status 回退分支复核终态——取消/超时赢家转 9003 + 交错用例取消赢家变体（T1 B-2/S-5）
3b5199b1 fix(order): pay-status 并发推进改条件更新——幂等防线 + 交错等价用例（T1 B-1）
849ac070 test: b3 交易域全量测试——95 新例 + 钉死断言随契约/接线更新
aa24a263 fix(product): trading 买方可见 + keyword LIKE 转义（遗留 #3/#7 后端半）
3f56035c feat(profile): ORDER_PAID 订阅接线 + purchase 0.55 画像触发
08b37a0e feat(user): 用户主页两接口——同校可见性与收到的评价分页
28cccb91 feat(review): 评价创建 + 信誉分全量重算 + 评价库缓存
aa07a45b feat(order): 支付超时扫描线程——每单独立事务与竞态防御
f823c134 feat(order): 模拟支付/完成/取消——严格前置、幂等推进与商品联动
241754ee feat(order): 下单/列表/详情——Redis 锁 + DB 条件更新双保险与状态流水
94b6134e feat(common): 交易域 4001 错误码 + REVIEW_DB_OFFSET + 订单四配置
3efa94c5 feat(model): b3 交易域四模型（orders/order_status_logs/payments/reviews）+ 迁移
```

## 附录 B：任务级审查重点抽样核验（第 2 步清单不重复，仅批次面补充确认）

- **锁正确性**：锁失败与 DB 条件更新失败均 3001 且 message 一致（`order_service.py:295-298/223-237`）；锁在 commit 后释放 + try/finally 防悬挂（`:299-327`，测试 `test_lock_released_after_commit_and_on_failure`）；Redis 故障降级放行由 DB 权威兜底（`:140-159` 降级哲学注释）。
- **pay-status 三查**：条件更新抢推进权 + `synchronize_session=False` 备注清晰（`:499-504`）；输家回读复核终态（cancel/closed 赢家转 9003，`:505-513`，B-2 修复）；单事务 + commit 后 emit（`:514-521`）；买家限定 `_own_order_or_404(buyer_only=True)`。
- **超时线程竞态**：`_close_single` 条件更新抢处置权、rowcount=0 跳过（`:626-633`）；与 cancel 双向竞态推演均收敛（cancel 侧 `_restore_product_on_sale` 条件更新兜底回滚）。
- **信誉分一致性**：`SELECT ... FOR UPDATE` 锁卖家行 + 全量 AVG 两处 Decimal `ROUND_HALF_UP` 量化（`review_service.py:201-216`），无评价 `credit_score=None`（契约 null），测试 `test_credit_score_average_two_decimals_half_up`/`test_no_review_credit_score_null`。
- **画像接线**：purchase 仅在 pay-status 推进 commit 后触发；下单/取消/超时/评价零触发 + 协商取消不回滚均有专测（`test_behavior_purchase.py` 8 例）。
