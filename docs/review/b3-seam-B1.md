# b3 交易域批次 · 接缝交叉审查报告（B 级 · 第 6 步）

- 审查对象：`.worktree/int3`（分支 `integration/b3-order` @ `d7b8e5c6`），批次 diff `9ab84a44..d7b8e5c6`（后端 28 + 前端 34）
- 审查角色：接缝交叉审查 agent（B），只审跨模块/跨端接缝与运行时真实生效；不做单端逐行重审
- 方法与约束：全程只读（未改动任何代码/数据/服务；未 kill/重启任何容器；未对 int3 数据跑 downgrade）。证据 = 代码走查 + 真实存储取证（MySQL/Redis/Mongo/Chroma 直查）+ 匿名 API 实测；**登录态接口未实测**（联调账号密码未在文档中留存，且本审查禁止造数/写库），以联调报告 `docs/review/b3-联调-R1.md` 的 17 项冒烟结果 + 存储侧交叉佐证替代（已逐项核对，见附录 C）
- 审查时间：2026-10-25 17:08–17:25（Asia/Shanghai）

---

## 0. 结论速览

| 维度 | 结果 |
| --- | --- |
| 阻断 | **0** |
| 建议（⚠️） | **3**（其中 2 项为联调 R1 已分诊的 P3 结转，接缝侧核对确认归属与现状） |
| 备案（➖） | 4 |

一句话：**本批新接缝（ORDER_PAID→购买画像、product.status_changed 4 发射点→b2 订阅方、trading 状态机跨端闭环、超时线程并轨、隔离参数落地）全部接线正确且在真实存储中留有生效证据，无阻断；3 条建议均为非阻断尾巴。**

---

## 1. 逐条回执

### 条目 1 · 跨模块接缝（鉴权 / school_id 作用域 / scoped_query）——✅

- **装饰器口径一致**：b3 新 8 个订单路由全部 `@verified_required`（`routes/orders.py:34/42/58/65/73/85/93/101`），用户主页 2 路由同为 `@verified_required`（`routes/users.py:71/80`），与 b1/b2「学生需 approved、管理员放行、未认证 1004」同一装饰器实现（`common/auth.py:64-78`），无第二套实现。管理员交易能力拒绝统一在 service 入口 9003（`order_service.py:277/352/395/418/481/530/564`、`review_service.py:146`），与 b2 product/favorite 的 `admin_rejected` 同款（`product_service.py:73-75` 复用同文案模板）。
- **Order 查询走同校口径**：`list_orders` 经 `scoped_query(Order)` 起点（`order_service.py:362`，Order 冗余 `school_id` 列且写入时落商品学校 `:308`）；单订单读取走 `db.session.get` + 本人买卖双方判定（`:377-390`），管理员入口即 9003，`scoped_query` 的 scope_all 分支实际不可达——口径自洽。防探测统一 404/9002（`order_not_found` `:114-116`），与 b2 `product_not_found` 同构。
- **Review 查询天然满足**：Review 无 school_id 列，其唯一出口是用户主页（`user_service.py:157-170`），入口 `_visible_user_or_404` 已做同校闸门（`:119-127`）；评价本身只能产生于同校订单（下单校验本校商品，`order_service.py:187`），跨校评价数据不可能存在。评价缓存键 `review:user:{id}:*` 以全局唯一 user_id 命名（`review_service.py:54-59`），无跨校串键面。
- **b2 微改口径一致**：product_service 的 trading 买方可见微改**直查 Order 模型**（`product_service.py:33-38` import 的是 `src.model.Order`，非 order_service；判定 `:239-253`），查询维度为 product_id+buyer_id+active 状态，无 school 过滤必要（商品已在本校解析后、buyer 即 viewer），不破坏 scoped_query 约定。

### 条目 2 · 事件链路接缝（本批核心新接缝）——✅

- **ORDER_PAID 全链路**：常量 `events.ORDER_PAID="order.paid"`（`events.py:35`）→ 注册 `events.subscribe(events.ORDER_PAID, _on_order_paid)`（`events_subscribers.py:142`）→ 处理器 `behavior_service.record_purchase(order.buyer_id, product)`（`:123-124`）→ 权重 `purchase: 0.55`（`behavior_service.py:49`）→ Mongo `user_behaviors` 流水（source="order"）+ `user_profiles` upsert。register_all 由 `router.py:53-56` 在 app_context 内幂等接线（`_registered` 防重复注册）。**运行时证据**：Mongo `user_behaviors` 中 action=purchase 共 **4 条**（weight 0.55、source="order"），与 MySQL `int3-order_status_logs` 的 `pending_payment→paid` **恰好 4 条** 一一对齐（附录 A/B）——支付时点触发、无多发漏发。
- **product.status_changed 4 个新发射点全部接线**：创建 `order_service.py:331`（old="on_sale"）、完成 `:546`（old="trading"）、取消 `:579`（old="trading"）、超时 `_close_single:639`（old="trading"），均 `events.emit(PRODUCT_STATUS_CHANGED, product, old_status)`；b2 订阅方 `_on_status_changed(product, old_status)`（`events_subscribers.py:110-112`）→ `vector_service.update_status_metadata`（metadata 六字段局部更新，无 status 白名单过滤，trading/sold 天然可写）+ 各发射点前置 `product_service.invalidate_detail_cache`。载荷签名与 b2 既有发射（`product_service.py:617`）逐字一致。**运行时证据**：Chroma 集合内 status 分布 `on_sale:11 + sold:3`，与 MySQL `int3-products` 完全一致且 **trading 零残留**——取消/超时回架、完成转售的 metadata 同步真实生效（附录 A）。
- **发射时点全在 commit 后**：逐一核对——create `:318 commit → :327 释放锁 → :329 refresh → :331 emit`；pay_status `:518 commit → :519 失效缓存 → :520 emit ORDER_PAID`；complete `:544 → :546`；cancel `:577 → :579`；_close_single `:637 → :639`。并发防线后落败路径（pay_status rowcount=0 → 幂等直返/9003，`:505-513`）不重复 emit；b3 测试对「恰一次 ORDER_PAID」「交错时序零 ORDER_PAID」有显式断言（`test_order_service.py:831-904/928-996`、`test_behavior_purchase.py`），对照 b2 事件测试模式同构。
- ➖ 备案：create 的 emit 载荷经 commit 后 `db.session.refresh(product)` 回读（`:329`），极端窗口下可能读到并发方更新的更新状态；metadata 同步幂等于"当前真值"，无害，仅备案。

### 条目 3 · 商品状态机跨模块接缝——✅

- **无循环 import**（静态依赖图实测为 DAG）：`order_service → product_service, events`；`review_service → order_service`（只读复用公开名 `admin_rejected`/`get_buyer_order`，`:34`）；`user_service → review_service`；`product_service → events`（**不反向**依赖 order_service）；routes 层单向依赖 services。
- **trading→on_sale / trading→sold 闭环**：锁定 `on_sale→trading`（条件更新 `WHERE status='on_sale'`，`:223-237`）、回架 `trading→on_sale`（`:240-253`）、转售 `trading→sold` + sold_at（`:256-265`）全部条件更新抢权，0 行回滚。**真实数据闭环**：订单 1/5/7 completed → 对应商品 sold（3 件）；订单 2/3/4/6（取消/超时）→ 对应商品全部回 on_sale（附录 A）。
- **可见性声明一致**：`GET /api/products/{id}` sold/deleted 无人可见 404（`product_service.py:233`，订单语境的 sold 快照走订单序列化绕过矩阵，`model.py Order.to_summary_dict` 决策点 15）；trading 卖家/该商品 active 订单买方/管理员可见（`:239-253`）；off_sale 仅卖家与管理员（`:254-255`）。`/api/favorites/mine` 契约明示「含 off_sale/sold/trading、不含 deleted」（openapi.yaml:2003 起），实现 `Product.status != "deleted"`（`favorite_service.py:114`）一致；前端同页口径一致——trading 可点入、sold/off_sale 置灰（`MyFavoritesPage.tsx:116-123`）。
- **前端同校/同状态口径**：trading 买方可见的后端半（直查 Order）与前端半（收藏页可点入 + 商品详情页 404 处理）在 `test_product_visibility.py`（新增 198 行）覆盖。

### 条目 4 · 隔离参数真实生效（运行时取证）——✅

逐项证据见附录 A（此处摘要，全部为审查时实查输出）：

| 项 | 期望 | 实查结果 |
| --- | --- | --- |
| MySQL 表名 | `int3-` 前缀 14 表 | `information_schema` 实查 **14/14 全部 `int3-` 前缀**（含 `int3-alembic_version`），库 `campus_trading` |
| alembic 版本 | head `c81e7c2d9f40` | `int3-alembic_version` 实查 = `c81e7c2d9f40` |
| Mongo 库 | `campus_market_int3` 三集合 | `getCollectionNames()` = `user_behaviors / user_profiles / product_vectors`；索引实测：user_profiles.`user_id` **unique**、product_vectors.`product_id` **unique**、user_behaviors `(user_id, created_at)` 复合 + `product_id` 单列——与 `ensure_indexes` 声明逐字一致 |
| Chroma 集合 | `product_vectorsint3`（无下划线拼接） | v2 API 实查集合名 **`product_vectorsint3`**（cosine），14 条向量；`_product_metadata` 六字段键均建倒排索引 |
| Redis db13 | `review:user:*` | 实查 `review:user:1:stats / :2:stats / :3:stats`（HASH）；user1 = `{count:2, average:4.5, 4星:1, 5星:1}`，与 reviews 表 2 条（4+5 星）精确吻合；user2 = `{count:0, average:""}`（null 语义） |
| Redis db15 | 系统库锁键残留应为空 | `KEYS *` = **空**（下单锁 `lock:product:*` commit 后释放无悬挂；限流/黑名单键无残留） |
| Redis db12/db14 | 聊天空/商品库缓存 | db12=0；db14 仅 `product:category:all`（detail 键已被订单流转失效，符合"状态变化失效缓存"设计） |

### 条目 5 · 契约四方一致性（接缝侧抽查：pay-status / review / 用户主页）——⚠️（1 项已知 P3 结转，其余一致）

- **qr_content 固定文案三处逐字一致（26 字）**：后端常量 `PAY_QR_CONTENT`（`order_service.py:59`）＝契约 example（`openapi.yaml:2810`、schema example `:4389`）＝前端 mock `QR_CONTENT`（`mock/orders.ts:54`）。
- **pay-status 四方一致**：契约 `PayStatusData{order_id,status:enum[paid],paid_at,transaction_no}`（openapi.yaml:4395）↔ 后端 `_pay_status_payload`（`order_service.py:455-462`）↔ 生成类型 `types.ts:1462`（`status:"paid"` 字面量）↔ mock（`mock/orders.ts:591-594`）。路由 `Cache-Control: no-store`（`routes/orders.py:80`）与契约「轮询副作用接口不缓存」及前端 `usePayPolling` 1s×10 节奏（`usePayPolling.ts:41-42`）对齐。
- **review 四方一致**：`ReviewCreateInput{rating 必填 1–5, content ≤500}` ↔ `review_service.create:164-176` ↔ `ReviewItem` 契约（required: id/order_id/rating/reviewer/created_at；product_id/product_title/content nullable）↔ `Review.to_item_dict`（`model.py`）↔ mock/users.ts 评价结构。
- **用户主页四方一致**：`UserPublicProfile{id,display_name,nickname,avatar?,credit_score?,review_stats,on_sale_count}` ↔ `get_public_profile`（`user_service.py:139-154`，无用户名/学号/邮箱泄漏）↔ `types.ts:1532` ↔ mock（`mock/users.ts:424-425`）；`GET /users/{id}` 不吞 `/me` 有专门测试兜底（`test_system.py::test_users_me_not_swallowed_by_int_converter`）；404/9002 同校闸门契约↔实现一致。
- ⚠️ **已知偏差结转（非新发现）**：对**已评价**订单复放非法参数（rating=6 / content 501 字）返回 409/9003，契约期望 422/9001——契约 vs 后端校验链顺序的一处四方偏差，联调 R1 已分诊为 P3-1（单端归属 b3be，拦截行为正确、uk_order 兜底无脏数据）。接缝侧核对确认：前端按错误码 toast 展示不依赖 fields 结构，无跨端放大面；建议随 b3 修复记录闭环。

### 条目 6 · 横切一致性——✅

- **错误码集中无分叉**：b3 新增 4001 唯一落在 `common/errors.py:44`（`ORDER_REVIEW_WINDOW_EXPIRED`）；全模块 grep 无散落的裸码定义（`order_service/review_service/routes/orders/users` 中 0 处硬编码 code 字面量），9001/9002/9003/3001/1004 全部经 `ErrorCode` 枚举。契约错误码表 0.4.0 与枚举同步（401→9001 422→9002 404/409 映射等）。
- **分页口径**：b3 新分页入口全部经既有 `parse_pagination`（默认 20/上限 100，`pagination.py:10-12`；orders 列表 `routes/orders.py:45`、users reviews `routes/users.py`），无自解析。
- **统一响应体**：成功/失败均走 `responses.success/failure` 的 `{code,message,data}` envelope（`responses.py`）；pay-status 的 no-store 头以 `responses.success` 返回体追加 header 实现，不破坏 envelope 结构。

### 条目 7 · 超时线程与既有 worker 的接缝——✅（附 1 条 ⚠️）

- **同构性成立**：`order_timeout_sweeper` 与 `vector_retry_worker` 同为「daemon 线程 + while 循环 + 单轮 try/except 兜底 + config 开关 + TESTING 跳过」四件套（`order_timeout_sweeper.py:29-44` ↔ `vector_retry_worker.py:122-135`），sweeper 的 `close_expired` 每单独立事务、单单失败跳过（`order_service.py:586-615`），与 vector worker 的逐消息容错同哲学。
- **注册路径互不干扰**：`create_app` 内两段并列 if 块（`app.py:43-51`），各自 `from ... import start_worker`（模块名不同，无遮蔽），各自线程独立名（`order-timeout-sweeper` / `vector-retry-worker`）；Flask-SQLAlchemy scoped session 按 app context 隔离，两线程互不共用会话。
- ⚠️ **建议**：两 worker 均无模块级防重入闸门——同进程重复调用 `create_app()`（非 TESTING）会各起第二条线程（sweeper 双份扫描有条件更新兜底不会错关单，但属资源浪费）。此形态**同构继承自 b2 vector worker 先例**，非 b3 新引入；生产单进程单 `create_app`、测试全 TESTING 跳过，现网无触发面。建议后续批次统一加 `started` 标志或在 wsgi 层约定单次装配。

### 条目 8 · 测试桩跨批次演进接缝——✅

- **FakeRedis 纯增量兼容**：b3 追加 `set(nx=,ex=)`（命中 None/成功 True，与 redis-py 同构）、`hset/hgetall`（值一律 str，对齐 `decode_responses=True`）、`keys(pattern)`（fnmatch、仅 string 键空间）（`conftest.py` diff +37 行）；既有方法（get/setex/exists/rpush/lpop/delete）零改动，旧版无 `set` 方法（`git show 9ab84a44:conftest.py` 核实），不覆盖任何 b2 语义。b2 既有用例语义不受影响（579 passed 全绿为证，含 b2 全部用例）。
- **b2 既有测试文件改动逐行核对（3 个文件，均为演进型增量）**：
  - `test_events_subscribers.py`：docstring 6→7 事件 + 期望集合追加 `ORDER_PAID`（断言**收紧**而非放松）；
  - `test_vector_retry_worker.py`：同上 +1 行；
  - `test_system.py`：版本钉 0.4.0、契约路径集追加 9 条、新增 2 个测试（url_map 对齐、/me 不被吞）——无任何 b2 断言删除。
  - 其余 6 个测试文件全部为 b3 新增，无误改。

### 条目 9 · 迁移与数据现状一致性——✅

- **迁移 ↔ model 逐列一致**：`c81e7c2d9f40` 四表列名/类型/nullable/索引/唯一约束/FK 名与 `model.py` 四模型逐项对齐（orders 13 列 + uk_order_no + 3 复合索引；order_status_logs 含 `from_status` nullable；payments uk_order_id；reviews uk_order + idx_reviewee；FK 名统一经 `src.model` 常量单一来源）。FK 命名带前缀实测生效（`int3-fk_payments_order` 等，`SHOW CREATE TABLE`）。
- **真实数据满足契约约束**：`payments` 4 行按 order_id 无重复（uk_order_id 在表）；`reviews` 2 行按 order_id 无重复（uk_order 在表）；`order_status_logs` 创建行 `from_status=NULL → pending_payment` 恰 **7 条**（= 订单总数）；全部流转边落在状态机合法集内（NULL→pending、pending→paid/cancelled/closed、paid→completed/cancelled，无非法边）；payments 行数（4）= 触达 paid 的订单数（4），其中 1 条 refunded（协商取消）与订单 6 一致；订单 school_id 全部为 1 且与商品 school_id 一致（同校约束兑现）。
- **不可 downgrade 前提下的一致性核验**：以 `SHOW CREATE TABLE`/`SHOW INDEX` 对照迁移声明替代 downgrade 演练（审查约束禁止 downgrade），索引 7 个（PRIMARY/uk_order_no/2×fk 自动/3 复合）与迁移声明一致。

---

## 2. 阻断项（0 项）

无。所有 9 条清单项均无阻断级接缝缺陷。

## 3. 建议项（3 项，均非阻断）

| # | 建议 | 定位 | 判定依据 | 最小修复方向 |
| --- | --- | --- | --- | --- |
| S-1 | 已评价订单复放非法评价参数返回 9003 而非契约 9001（联调 P3-1 结转，接缝侧确认为「契约↔后端」四方偏差） | `review_service.py:139-158`（一单一评检查先于字段校验） | 契约 ReviewCreateInput 校验链期望字段校验优先；联调 R1 §7 实测复现 | 校验链调序：字段校验（rating/content）提到「一单一评」检查之前 |
| S-2 | 4001 message 硬编码「30 天」，未随 `REVIEW_WINDOW_DAYS` 联动（联调 P3-2 结转） | `common/errors.py:44` + `review_service.py:162` | 演练置 0 时文案仍称 30 天（联调 R1 §4 实测）；code 正确、仅文案 | message 模板参数化（`f"…{window_days} 天…"`）或文案去数字化 |
| S-3 | 两后台线程均无防重入闸门，`create_app` 重复调用会双线程（同构继承 b2 先例，非 b3 新引入） | `app.py:43-51`、`vector_retry_worker.py:122`、`order_timeout_sweeper.py:29` | `start_worker` 每调用必 `Thread(...).start()`，无 started 标志；生产单次装配无触发面 | 模块级 `_started` 标志或应用扩展上挂线程句柄，重复装配跳过 |

## 4. 备案（➖，不影响判定）

1. `create()` 的 status_changed emit 在锁释放与 refresh 之后，极端并发窗口下载荷可能携带比本事务更新的商品状态；metadata 同步幂等于真值，无害。
2. pay-intent 后未支付即取消：payments 表遗留 `status=pending` 行（订单 2/3 若曾有 pay-intent）；契约 PaymentStatus 枚举无 cancelled 态，现状即契约内最合理，仅数据整洁性备案。
3. db13 现存仅 3 个 stats HASH、无 `review:user:*:page:*` 键——列表缓存 TTL 300s 自然过期，非缺失。
4. 匿名 API 实测：`/api/health` overall ok（embedding local/up 1024 维）；未登录 `GET /api/orders`、`GET /api/users/1` 均 401/1001 envelope；`/api/openapi.json` version=0.4.0 且含 orders 7 path + users/{id} 2 path。登录态接口未实测（密码未留存 + 只读约束），以联调 R1 17 项冒烟 + 存储交叉取证替代。

---

## 附录 A · 真实存储取证记录（2026-10-25 实查）

### A1 MySQL（`campus_trading` 库，容器内直查）

```text
SHOW TABLES（information_schema 过滤）→ 14 表：
int3-alembic_version / int3-auth_applications / int3-campuses / int3-categories /
int3-favorites / int3-images / int3-order_status_logs / int3-orders / int3-payments /
int3-product_images / int3-products / int3-reviews / int3-schools / int3-users

int3-orders 按状态：cancelled 3 / closed 1 / completed 3（pending_payment/paid 已清零=闭环终态）
int3-order_status_logs 按 (from,to)：
  NULL→pending_payment ×7   pending_payment→paid ×4    paid→completed ×3
  pending_payment→cancelled ×2   paid→cancelled ×1      pending_payment→closed ×1
int3-payments：4 行（wechat paid 2 / alipay paid 1 / wechat refunded 1）；order_id 无重复
int3-reviews：2 行；order_id 无重复
订单↔商品联动：订单 1/5/7(completed)→商品 sold；订单 2/3/4/6(cancelled/closed)→商品 on_sale
int3-products：on_sale 11 / sold 3 / 无 trading 残留
int3-payments DDL：UNIQUE KEY uk_order_id(order_id) + CONSTRAINT int3-fk_payments_order
int3-orders 索引：PRIMARY/uk_order_no/idx_order_buyer_status/idx_order_seller_status/idx_order_school_created(+fk 自动索引)
int3-alembic_version → c81e7c2d9f40
```

### A2 Redis（db12–15 实查）

```text
db13 KEYS "review:user:*" → review:user:1:stats / review:user:2:stats / review:user:3:stats（TYPE=hash）
  HGETALL review:user:1:stats → count=2, average=4.5, "4"=1, "5"=1   ← 与 reviews 表 (4,5) 星精确吻合
  HGETALL review:user:2:stats → count=0, average=""（null 语义）
db15 KEYS * → 空（下单锁/限流/黑名单键无残留，锁 commit 后释放兑现）
db14 → 仅 product:category:all（detail 缓存已被订单流转失效）
db12 → 空
```

### A3 Mongo（`campus_market_int3`，authSource=admin）

```text
集合：user_behaviors / user_profiles / product_vectors
索引：user_profiles {user_id:1, unique}；product_vectors {product_id:1, unique}；
      user_behaviors {user_id:1, created_at:1} + {product_id:1}
purchase 流水 4 条（weight 0.55 / source "order" / school_id 1）：
  user1→product14；user2→product1/5/9    ← 与 paid 流水 4 条一一对齐
user_profiles 3 个（user 1/2/6，behavior_count 1–4，dim=1024，model=qwen3_embedding_0_6b）
product_vectors 14 docs（每商品 1 条）
```

### A4 Chroma（v2 API 实查）

```text
GET /api/v2/tenants/default_tenant/databases/default_database/collections
  → name = "product_vectorsint3"（cosine，collection id 306f7788-…）
count → 14
get(include=metadatas) → status 分布：on_sale 11 / sold 3（trading 零残留，与 MySQL 完全一致）
  metadata 键：school_id/campus_id/category_id/price/status/seller_id 六字段齐备
```

### A5 匿名 API（经前端代理 5200）

```text
GET /api/health → code 0，embedding local/up qwen3_embedding_0_6b dim=1024
GET /api/orders（未登录）→ {"code":1001,...}
GET /api/users/1（未登录）→ {"code":1001,...}
GET /api/openapi.json → info.version=0.4.0；orders 7 path + /users/{id} + /users/{id}/reviews 在册
```

## 附录 B · 代码定位索引（关键接缝）

| 接缝 | 定位 |
| --- | --- |
| ORDER_PAID 常量 / 注册 / 处理器 | `events.py:35` · `events_subscribers.py:142,123-124` · `behavior_service.py:49,293-300` |
| ORDER_PAID 发射时点（commit 后） | `order_service.py:499-521`（条件更新抢权 `:499-504`，幂等 `:487-488`，emit `:520`） |
| status_changed 4 发射点 | `order_service.py:331（创建）/546（完成）/579（取消）/639（超时）` |
| b2 订阅方（metadata 同步） | `events_subscribers.py:110-112` · `vector_service.py:161-190`（无 status 白名单） |
| trading 买方可见（直查 Order，防成环） | `product_service.py:33-38,239-253` |
| 状态机三条件更新 | `order_service.py:223-237（→trading）/240-253（→on_sale）/256-265（→sold）` |
| 订单同校口径 / 防探测 | `order_service.py:308（school_id 冗余）/362（scoped_query）/377-390（404/9002）` |
| 评价→信誉分单事务（行锁） | `review_service.py:186-198,201-216`；错误码 4001 `errors.py:44` |
| 双 worker 注册 | `app.py:43-51`；sweeper `order_timeout_sweeper.py:29-44` |
| FakeRedis 增量桩 | `tests/conftest.py`（set(nx,ex)/hset/hgetall/keys） |
| 迁移 | `migrations/versions/c81e7c2d9f40_b3_order_domain_tables.py`（FK 名单一来源 `model.py:61-78`） |
| qr_content 三处 | `order_service.py:59` · `openapi.yaml:2810,4389` · `mock/orders.ts:54` |
| 前端轮询/收藏页状态口径 | `usePayPolling.ts:41-42` · `MyFavoritesPage.tsx:116-123` |

## 附录 C · 登录态接口的替代取证说明

联调账号密码未在可读文档中留存，且本审查禁止造数（写库）与压测（登录限流会写 db15 键），故登录态接口未实测。替代证据链：

1. 联调报告 `docs/review/b3-联调-R1.md` §3 的 17 项冒烟（pay-status 首查推进/幂等、交易闭环 credit_score 5.00 三方一致、主页分页、trading 详情四方视角等）覆盖本清单条目 1/3/5 的登录态行为，且 3 项关键用例经 5030 直连与 5200 代理逐字节对照一致；
2. 本审查的存储取证与联调结论独立交叉吻合（purchase 流水数=paid 流水数=4；Chroma status 与 MySQL 完全一致；db13 stats 与 reviews 表精确吻合），可排除「报告通过但运行时未生效」的接缝风险；
3. 匿名可测面（health/401/openapi 版本）已实测（附录 A5）。
