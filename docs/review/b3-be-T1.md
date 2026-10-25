# b3be · 后端交易模块 · T1 审查报告（第 1 轮）

_审查 agent：zai-coding-cn/glm-5.3 · 被审 HEAD 849ac070（10 提交 3efa94c5..849ac070）· 只读审查，未改动任何文件_

---

## 一、动态验证记录（实际执行的命令与关键输出摘要）

| # | 验证 | 命令（均在 `.worktree/b3be/campus_backend`） | 结果 |
| --- | --- | --- | --- |
| 1 | C1 lint | `TMPDIR=/tmp UV_CACHE_DIR=/tmp/uvcache-b3be-t1 uv run ruff check .` | `All checks passed!` |
| 2 | C2 测试 | `TMPDIR=/tmp UV_CACHE_DIR=/tmp/uvcache-b3be-t1 uv run pytest -q --basetemp=/tmp/wc-b3be-t1` | **576 passed**（249.66s，0 跳过）＝基线 481 + 新增 95，与开发自检一致 |
| 3 | C4 路由 | `uv run python`（TestConfig 建 app，遍历 url_map + `bind('').match`） | 10 新接口全部在场；`/api/users/me` → `users.get_me`（不被 `<int:user_id>` 吞）、`/api/users/5` → `users.user_profile` |
| 4 | C8 范围 | `git diff main..HEAD --stat -- docs/api/`、`-- campus_backend/pyproject.toml`、`-- campus_backend/uv.lock` | 三者均为 0 行（契约零私改、无新依赖） |
| 5 | **B1 并发实证** | `/tmp/race_check_b3be.py`（双独立 SQLAlchemy 会话交错模拟两并发请求；文件型 SQLite 建于 /tmp，未触碰 worktree） | 请求 B 完整执行 `pay_status` 提交后，持有 pending 快照的请求 A 仍成功提交 → 流水边序列 `[('pending_payment','paid'), ('pending_payment','paid')]`，**paid 流水 2 条**，ORDER_PAID 双发射。结论：并发双推进成立（详见阻断 B-1） |
| 6 | A1 分层 | `grep` 五组（routes import app / services 返回 Response / model 反向依赖 / 散落 os.getenv / db 实例位置） | 全部干净（唯一命中为注释与 b1 既有 `model.py:38` 表前缀装配期读取，见 A1 说明） |
| 7 | D2 桩复核 | 通读 `tests/conftest.py` FakeRedis 并与 redis-py 语义比对；`order_timeout_sweeper.py` 与 `vector_retry_worker.py` 逐点比对 | 见 D2 回执 |
| 8 | 只读自律 | `git status --porcelain`（worktree） | 空输出，被审工作区未被改动；实证脚本与 sqlite 均落在 /tmp |

---

## 二、清单逐条回执（A1–A4、B1–B9、C1–C8、D1–D2，共 23 条）

### A. 任务级清单

**A1 分层反模式 — ✅ 通过**
- 视图写 SQL/业务：`routes/orders.py`（全 106 行）无 `db.session`、无 SQL，8 视图只做「解析→调 service→组装 envelope」（`orders.py:33-105`）；`routes/users.py:62-83` 同。
- service 返回 Response：`src/services/` grep `jsonify|make_response|Response` 仅命中 docstring 文字（`system_service.py:4`、`services/__init__.py:3`），无代码违规。
- db 实例位置：`grep "SQLAlchemy(" src/` 仅 `model.py` 顶部一处。
- model.py 反向依赖：`grep "^from src|^import src" src/model.py` 为空，零项目内依赖。
- 路由堆单文件 / routes import app：orders 独立成文件（一资源一文件）；`grep "from src.app" src/routes/` 为空。
- 散落 os.getenv：src 下仅 `config.py` 与 `model.py:38`（`DB_TABLE_PREFIX`，b1 既有装配期设计，docstring `model.py:24-30` 已声明豁免理由，属项目允许例外）。
- `.env` 入 git：`git ls-files` 无 `.env`，仅 `.env.example`。

**A2 契约一致性 — ✅ 通过（附建议 S-1）**
- 10 新接口逐字段对齐 `openapi.yaml` 0.4.0（orders 节 L2327-3379、users 主页节 L3381-3528）：
  - 路径/方法/状态码：`POST/GET /orders`、`GET /orders/{id}`、`pay-intent(POST)`、`pay-status(GET, no-store)`、`complete/cancel/review(POST)`、`GET /users/{id}`、`GET /users/{id}/reviews` 全一致（`routes/orders.py`、`routes/users.py:63-83`、`router.py:39-40`）。
  - create 校验链顺序（管理员→404/9002→3001 三种 message→自家 9003→9001）逐条落地于 `order_service.py:277-293` + `_orderable_product_or_error:178-196`，与契约 L2337-2340 一致，且有顺序钉死用例 `test_create_state_conflict_before_own_check`（test_order_service.py:95-108）。
  - 9003 管理员各接口 message 逐字一致（`admin_rejected` `order_service.py:119-121` ↔ 契约「不能下单/查看订单/发起支付/查询支付/确认完成/取消订单/评价」各 example）。
  - 响应结构：`Order.to_summary_dict/to_detail_dict`（model.py）与 `OrderSummary`(required 8 字段)/`OrderDetail`（deal_place/buyer_remark/pay_deadline nullable + timeline/payment/review）逐字段一致；`PayIntentData` 6 字段（`order_service.py:445-452`）、`PayStatusData` 4 字段（`:455-462`）、`ReviewItem` 8 字段（`Review.to_item_dict`）、`UserPublicProfile` 7 字段（`user_service.py:132-143`）、`UserSummary`（新公开 `User.to_summary_dict` model.py:294-307）均对齐；分页沿既有 PaginatedData 口径。
  - `qr_content` 固定文案逐字（`order_service.py:59` = 契约 L2810，测试 `test_pay_intent_fixed_qr_and_reuse:324` 断言）。
- b2 14 接口无回归：`test_system.py` 契约 paths 集合断言（25 路径）+ 新增 `test_url_map_matches_contract`（url_map ↔ 契约双向对齐）随 576 全绿通过；C4 独立核验一致。
- 微差一处：pay-intent 非法状态 message 实现「…不允许发起支付」vs 契约 example「…不允许**重复**发起支付」（L2837），语义相同、code/HTTP 一致，计建议 S-1。

**A3 隔离与安全 — ✅ 通过**
- 403/404 语义：未认证学生 403/1004、匿名 401（test_order_service.py:200-213、test_user_profile.py:97-106）；非本校/不存在一律 404/9002 防探测（商品 `order_service.py:187-188`、订单 `order_not_found:114-116`、用户主页 `user_service.py:34-42`），测试三域各有钉住。
- 缓存键：商品缓存失效沿 b2 `product:detail:{school_id}:{id}`（product_service.py:291-292，含 school_id）；b3 新键 `lock:product:{product_id}`、`review:user:{user_id}:*` 按全局唯一主键维度，与任务卡「内部行为契约 §3」键定义逐字一致，无跨校串显面（user/product 主键全局唯一；同口径先例：b1 `rate:login`/`auth:blacklist` 亦不含 school_id）。
- ORM 参数化：订单域全部查询走 ORM（`scoped_query` + filter 参数化）；三处 `sa_update` 条件更新均参数化（`order_service.py:228-232,246-250,258-262,599-603`）。
- 管理员前置：订单 8 接口 service 入口统一 `admin_rejected`（`order_service.py:277,352,395,418,476,503,537` + `review_service.py:146`）——经核对 b2 favorites 先例（`routes/favorites.py:20` 文案「管理员 9003」、拦截实际在 `favorite_service`），「沿用 favorites 口径」成立；主页两接口按契约 verified 学生或管理员均可查看（`user_service.py:38-40` 管理员跨校可见）。
- `verified_required` 落位：`orders.py` 8 处装饰器、`users.py:64,75` 2 处。

**A4 测试质量 — ✅ 通过（附建议 S-2）**
- 断言有效：95 新例普遍断到 code+message+库态+流水边+锁键+缓存键（如 test_order_service.py:427-430 断言流水边序列恰为两条、:436 断言复访不追加；test_product_visibility.py:127-137 sold 404），无恒真断言；`TestLockDoubleInsurance` 三例（:226/:245/:261）docstring 自述「单线程桩环境串行等价断言」，未伪装并发（与看板无效派发核验留痕一致，本次独立复核确认）。
- 覆盖：主路径（创建→支付→完成→评价全链路）与异常路径（校验链每分支、状态机全边、竞态、缓存降级、Redis 故障）均覆盖；唯一空点：并发轮询 pay-status 无防线亦无用例（计阻断 B-1 的组成部分）、「评价不落行为流水」意图注释无实体断言（S-2，风险极低——`review_service.create` 全程无 emit 调用）。

### B. 任务卡「审查重点」9 条

**B1 pay-status 副作用三查（决策点 17）— ❌ 阻断 1 项（幂等性并发面失守）**
- 严格前置 ✅：无支付记录 → 9003「请先发起支付」且不补建（`order_service.py:480-481`；`test_pay_status_strict_precondition_9003:374-392` 断言 `Payment.count()==0`）——决策点 10 用户改选落实。
- 单事务 ✅：支付记录置 paid + 订单 paid_at/状态 + 状态流水一个 `commit`（`order_service.py:486-491`）。
- 买家限定 ✅：`_own_order_or_404(buyer_only=True)`（`:478`），卖家/第三人 404/9002（`test_pay_endpoints_buyer_only_404:455-474`）。
- 幂等性（并发轮询不重复推进）❌：**阻断 B-1，见第三节**。串行复访幂等正确（`:482-483` 直返 + `test_pay_status_advances_and_idempotent:431-436` 流水不追加），但并发窗口内两请求各持 pending 快照可双双推进（推进路径 `:486-491` 仅内存检查 + ORM 按主键无条件 UPDATE，无 `WHERE status='pending_payment'` 条件更新防线；同文件 `_close_single:599-606` 有该防线、create/complete/cancel 各有商品侧条件更新兜底，唯独 pay-status 推进无任何 DB 层防线）。已实证复现（动态验证记录 #5）。

**B2 锁的正确性 — ✅ 通过**
- 抢锁失败 3001（`order_service.py:295-298`）与 DB 条件更新失败 3001（`:233-237`）均返回，失败方统一收「商品已被锁定，请稍后重试」（复用矩阵要求口径）；下单预检查 message 区分三种状态（`:80-84` + 参数化测试 :110-130）。
- 锁在 commit 后释放：`create` 内 commit（`:318`）在 try body、`_release_product_lock`（`:327`）在 finally——本次独立复核与既有 AST 证据一致（无效派发核验 B-1 结论维持）。
- 异常路径不悬挂：try/finally 覆盖全部异常出口，`test_lock_released_after_commit_and_on_failure:282-303` 钉住成功/异常两路径。

**B3 状态机完备性 — ✅ 通过**
- `_LEGAL_TRANSITIONS`（`order_service.py:73-77`）与需求状态机图（需求分析.md:283-303）逐边一致：`[*]→pending_payment`、`pending_payment→{paid,cancelled,closed}`、`paid→{completed,cancelled}`；终态无出边，非法边一律 9003（`:216-217`）。全部合法边 + 每条非法边均有用例（test_order_service.py 状态机各例 + `test_cancel_terminal_states_9003:573-584`）。
- 取消分叉支付记录差异：pending 取消 `payment: null` 语义（`:540-541` 无支付变更，测试 :552）；paid 取消置 `refunded`（`:546-547`，测试 :559-571 断言 `payment.status=="refunded"`）。
- 商品联动：创建 `on_sale→trading`（条件更新 `:302`）、取消/超时 `trading→on_sale`（`:549`/`:609`）、完成 `trading→sold` + `sold_at` 落库（`:516` + `_mark_product_sold:256-265`；test_complete_success_marks_sold:504-519 断言 sold_at 非空）。

**B4 超时线程与 cancel 竞态 — ✅ 通过**
- 条件更新 `WHERE status='pending_payment'` 影响行数 0 → rollback + `return False` 跳过不报错（`order_service.py:599-606`；`test_race_with_cancel_skips_silently` 钉住，无 closed 流水、状态仍 cancelled）。
- daemon 线程异常不退出：`_loop` 每轮 try/except 仅日志（`order_timeout_sweeper.py:33-40`）；单轮内单单失败亦跳过（`close_expired:581-587`）。
- `close_expired` 每单独立事务（`_close_single` 内自含 commit；重复关闭防御 `test_repeat_close_no_double_processing`）。
- 对齐 vector_retry_worker 先例：启动开关（`app.py:47-50`，TESTING 跳过）、间隔、`sweep_once` 可独立调用（`test_sweep_once_runs_in_app_context`）齐备；与 D2 的逐点比对互证。

**B5 信誉分一致性 — ✅ 通过**
- 评价事务内全量重算：`_recalc_credit_score`（`review_service.py:201-216`）在 flush 后同事务 `SELECT...FOR UPDATE` 锁卖家行 → `_compute_stats` 全量聚合（Decimal ROUND_HALF_UP 两位小数）→ 回写 `users.credit_score`——决策点 18「全量重算、增量触发」落实；两位小数用例（4+5→`Decimal("4.50")`，test_review_service.py:198-216）、无评价 null（:218-227）。
- Redis：stats HASH 重写 + 列表缓存失效在 commit 后（`:195-197`）、评价库 `REVIEW_DB_OFFSET`（`:108,125`）；缓存读穿/失效/故障降级三态测试齐（TestReviewCache）。
- 并发评价同卖家：行锁串行化后到事务（docstring 自述 SQLite 忽略 / MySQL 生效，`:204-206`），AVG 计数不漂移。
- `users.credit_score` 与 stats 一致性：`test_stats_cache_rewrite_and_readthrough` + AC-12 联调真机项兜底。

**B6 trading 买方可见微改 — ✅ 通过**
- 直查 Order 模型、不 import order_service：`product_service.py:239-251` 仅 import `model.Order`（`from src.model import ... Order`，`:33`），grep 证实 product_service 无 order_service 引用（仅注释提及）；active 判定 `status.in_(("pending_payment","paid"))` 含历史单反例用例（test_product_visibility.py `test_buyer_visibility_requires_active_order`）。
- 依赖方向无环：`order_service→product_service`（`order_service.py:50`）单向；`review_service→order_service` 复用公开名 `get_buyer_order/admin_rejected`（`review_service.py:34`，遗留 #8 教训执行）；`user_service→review_service`（`user_service.py:16`）；product_service 零反向。
- deleted 订单商品 `product: null`：`Order.to_summary_dict`（model.py，`status=="deleted"` → None）+ `test_detail_deleted_product_snapshot_null` 钉住；sold 仍不可见：`test_sold_not_visible_even_to_buyer`（404/9002）。

**B7 画像接线 — ✅ 通过**
- `ORDER_PAID` 常量与载荷 `(order, product)`（`events.py:34-35`）；emit 仅在 pay-status 推进 commit 后（`order_service.py:491-493`，commit@491 先于 emit@493）。
- 下单/取消/超时零触发：`test_create_cancel_close_never_trigger_purchase`（user_behaviors 空 + profile 不存在）；协商取消不回滚（`test_negotiated_cancel_keeps_profile`，决策点 12 备案）。
- `ACTION_WEIGHTS["purchase"]=0.55`（`behavior_service.py:48`）+ `record_purchase`（`:291-301`，source="order"）；权重与流水断言（test_behavior_purchase.py:33-50，w=0.55、向量模长 1）。
- 订阅注册于 `register_all`（`events_subscribers.py:141-142`，7 事件）；`test_order_paid_subscribed_via_register_all` + 存量两测试事件名单已同步 +1。
- 24h 去重沿用 `(user_id, product_id, action)`：`test_reemit_same_order_dedup_keeps_profile`（重放流水照记、画像计数不增）。

**B8 快照语义 — ✅ 通过**
- 订单详情 `product` 绕过可见性矩阵的边界均有测试钉住：sold 可见（`test_complete_success_marks_sold:512` 断言 `data["product"]["status"]=="sold"`；trading 态 `test_detail_buyer_seller_third_party:685`）、deleted → null（`test_detail_deleted_product_snapshot_null:712-732`）；实现于 `Order.to_summary_dict`（订单语境实时关联，不走 `_get_visible_product`）。

**B9 4001 窗口 — ✅ 通过**
- 边界参数化三例（test_review_service.py:110-155）：完成后 29 天（第 30 天内）可评 / 31 天 4001 / `REVIEW_WINDOW_DAYS=0` 立即 4001；窗口经 `app.config["REVIEW_WINDOW_DAYS"]` 注入 + `completed_at` 偏移造数，全程不 sleep 真实时间。
- 4001 三元组 `(4001, 409, "评价期已过，订单完成后 30 天内可评价")` 与任务卡 §交付物 2 逐字（`errors.py` + `test_review_window_error_code_pinned` 钉死）。

### C. DoD 与验收核验

**C1 ruff — ✅ 通过**：`uv run ruff check .` → `All checks passed!`（动态验证记录 #1）。

**C2 pytest — ✅ 通过**：576 passed / 0 skip（249.66s），恰为基线 481 + 新增 95（动态验证记录 #2）。

**C3 迁移可逆与表前缀 — ✅ 通过**（代码层核对，未连 MySQL）：`migrations/versions/c81e7c2d9f40_b3_order_domain_tables.py` upgrade 建 4 表（表名全部经 `prefix()` 包裹、FK 约束名统一 import `src.model` 的 11 个 `FK_*` 前缀参数化常量——模型与迁移单一来源）、downgrade 按依赖逆序 DROP 4 表对称（reviews→payments→order_status_logs→orders），索引随表删并按 b1 教训注释「不可先删」（MySQL 1553）；4 新模型 `__tablename__` 均走 `prefix()`（model.py:589,666,718,741）；与模型 `__table_args__` 的索引/唯一约束逐一对齐（uk_order_no / 三复合索引 / uk_order_id / uk_order / idx_reviewee / idx_order）。

**C4 url_map 与契约对齐 — ✅ 通过**：独立核验 10 新接口在场、`/users/me` 注册先于 `<int:id>` 不被吞（match 实证，动态验证记录 #3）；b2 14 接口无回归（`test_system.py` 契约 paths 集合断言 + `test_url_map_matches_contract` 双向对齐测试随全量绿）。

**C5 隔离三件套 — ✅ 通过**：订单域查询 `list_orders` 走 `scoped_query(Order)` + 本人 buyer/seller 过滤（`order_service.py:361-364`），详情/支付等按 id+身份（订单冗余 school_id、买卖双方必同校）；Redis 锁在系统库 `SYSTEM_DB_OFFSET=3`（`order_service.py:148,165`）、评价键在评价库 `REVIEW_DB_OFFSET=1`（`review_service.py:108,125,225,250,270`），叠加 REDIS_DB_BASE 生效，测试钉死（`test_redis_db_offsets_pinned`）；商品缓存失效走 product_service（PRODUCT_DB_OFFSET=2）。

**C6 存量微改最小化 — ✅ 通过（含两点说明）**
- `product_service.py`：恰两处微改——`_get_visible_product` trading 买方判定（:239-251）与 `list_on_sale` LIKE 三字符转义 + `escape="\\"`（:462-470），单文件内，无其他改动。
- 其余存量 src 触碰均为任务卡交付物声明范围：`model.py`（§1 四模型）、`errors.py`/`redis_client.py`/`config.py`（§2）、`user_service.py`/`events.py`/`events_subscribers.py`/`behavior_service.py`（§3）、`routes/users.py`/`router.py`（§4）。`app.py` 5 行为超时线程启动接线（§3「对齐 vector_retry_worker 模式（启动开关）」的必然落点，vector worker 先例即在 app.py 启动），最小必要、非越界。
- 存量测试触碰 3 个均属「契约声明允许范围」：`test_system.py`（0.4.0 版本钉死 + 路径集合 + url_map/me 不吞三测试，契约随动）、`test_events_subscribers.py`/`test_vector_retry_worker.py`（7 事件名单 +1 行）。
- **`docs/plan/进度看板.md` 的 38 行 diff 为时序假象**：b3be 分支基点 `c43babec` 早于 main HEAD `63cb55dc`（主 agent 开发期间更新 main 看板至 v1.8/v1.9），`git log main..HEAD -- docs/plan/进度看板.md` 为空——b3be 零提交触碰看板，非开发越权；合并入集成分支时以 merge 处理不会产生实际回退。

**C7 配置纪律 — ✅ 通过**：四配置 `ORDER_TIMEOUT_SWEEPER/_PAY_TIMEOUT_MINUTES/_ORDER_SWEEP_INTERVAL_SECONDS/_REVIEW_WINDOW_DAYS` 仅在 `config.py:197-203` 读取（`_env_bool/_env_float/_env_int`；`PAY_TIMEOUT_MINUTES` 用 float 解析支持联调 0.05，`config.py:54-72` 注释说明）；`.env.example:74-83` 同步四行带注释；src 下无其他读取点（见 A1）。

**C8 范围与契约纪律 — ✅ 通过**：`git diff main..HEAD` 不含 `docs/api/`（0 行）；`pyproject.toml`/`uv.lock` 零改动（无清单外新依赖）；worktree 工作区干净（动态验证记录 #4、#8）。

### D. 主 agent 委托专项

**D1 AC-10 真实并行用例暂缓项评估 — 结论：①足以守住；②本批不补真线程并行用例，留待 int3 真机冒烟覆盖，但修复 B-1 时应附带「双独立会话交错」确定性用例**

- 现状复核：`TestLockDoubleInsurance`（test_order_service.py:223-303）三例为单线程桩环境的串行等价断言，docstring 自述「用预置/直调模拟」「AC-10 串行等价断言」；全仓 `tests/` 零 `threading` 引用（grep 实证）；`conftest.py:61` `sqlite:///:memory:` 单连接——单线程桩环境确无双连接并行能力，与看板留痕一致。
- **① 串行等价断言是否足以守住 AC-10 语义：足以。** 理由：AC-10 双保险的两道防线各自被独立钉住且正确性不依赖并发时序——Redis `SET NX EX` 抢锁失败 3001（FakeRedis nx 语义与 redis-py 同构，D2 已复核，真实并发下锁必分胜负）；DB 条件更新 `WHERE status='on_sale'` 影响行数 0 → 3003/3001（原子条件更新，直调用例断言）。两道串联后，并发第二请求**必在两道之一落败**，锁时序（commit 后释放、异常不悬挂）另有专项用例钉住。桩与真实依赖同构（不存在 b2 B-1 式「桩假绿」面），串行等价断言的证明力在此成立。
- **② 真实并行用例补做评估：不补（留 int3），但 B-1 修复须附交错等价用例。** 理由与代价：
  - 代价：全局并行改造需 `TestConfig` 改文件型 SQLite + 双引擎双 scoped session（或真线程），conftest 改动波及 576 全量用例的夹具隔离（每用例文件库创建/清理成本、潜在 flaky）；且 SQLite 并发行为（库级写锁）≠ 生产 MySQL（行锁 + REPEATABLE READ），「真线程用例」证明力反而有限。
  - 收益：AC-10 拦截路径已被等价断言全覆盖；联调清单已有「两账号同时下单同一商品 → 一单 200、另一单 3001」真机冒烟项（真实 MySQL + 真实 Redis），才是权威验证点。
  - **但本次阻断 B-1 说明并行缺口真实存在于 pay-status**（非 AC-10 下单路径）。其验证不需要真线程：本次审查所用的「双独立会话交错」方法（请求 B 先完整提交、请求 A 持旧快照续行）是确定性复现，建议修复时以此风格补一条等价用例（仅该测试模块内独立文件库夹具，约 +40 行，不动全局 conftest），将「并发轮询不重复推进」钉死。
  - 估计：全局并行改造 conftest +30~50 行 + 全量回归（风险中，不建议）；单模块交错用例约 +40 行（风险低，建议随 B-1 修复）；int3 真机并发冒烟 0 改动（用例已在清单）。

**D2 桩与真实依赖一致性（b2 B-1 教训）— ✅ 通过**
- `FakeRedis.set(key, value, nx=, ex=)`（conftest.py:121-128）：`nx=True` 且键存在 → 返回 `None`、写入成功 → `True`，与 redis-py（`decode_responses=True`）`SET ... NX EX` 的返回语义**同构**（真实：OK→True / nil→None）；`order_service._acquire_product_lock` 以 `is True` 判定（:147-152）与两种实现一致。`ex` 不做时钟回收已 docstring 声明（锁测试以显式 delete 模拟释放）——桩语义最小化且明示，非隐性偏差。增量三件（set/hset/hgetall/keys）签名与 review_service/lock 的实际调用形态一致（hset 仅 mapping 形态＝唯一使用形态；值一律 str 化同构 decode_responses）。
- `order_timeout_sweeper` 与 `vector_retry_worker` **真对齐而非仅注释声称**（逐点比对）：单轮入口自建 `app.app_context()`（sweep_once ↔ process_once）、`start_worker` daemon 线程 + 命名线程、`_loop` 均 `while True → sleep → try 单轮 except 仅日志`（先 sleep 后首轮的节奏亦一致）、启动开关在 `app.py` 条件启动且 TESTING 跳过、单轮可独立调用供测试。唯一差异为间隔配置化（模块常量 60 → `app.config["ORDER_SWEEP_INTERVAL_SECONDS"]`），系决策点 8 的明确要求（配置入 .env.example），属增强非偏离。

---

## 三、阻断项明细

### B-1 pay-status 并发推进无 DB 层条件防线，并发轮询可重复推进（重复状态流水 + 重复 ORDER_PAID 发射）

- **现象**：两个 pay-status 请求几乎同时到达（多标签页/双设备同点「已完成支付」）且都在对方 commit 前加载订单（`pending_payment` 快照）时，两个请求都能通过 `_transition` 的内存检查并各自提交成功。实证（动态验证记录 #5，双独立会话交错）：`order_status_logs` 出现 **2 条 `('pending_payment','paid')` 流水**、`ORDER_PAID` 事件双发射。最终订单状态与支付记录仍为 paid（写覆盖幂等），但状态时间线出现重复边，`user_behaviors` 画像流水双写（画像本身有 24h 去重兜底）。
- **判定依据**：任务卡审查重点 B1 第一查「幂等性（并发轮询不重复推进）」+ 决策点 17「幂等 + 单事务 + 买家限定」三点核；分级定义「能导致错误的一律计阻断」。FR-ORD-10 状态流水供时间线与 b5 统计消费，重复边污染两者。
- **定位**：`campus_backend/src/services/order_service.py:484-491`——推进路径为 `payment.status='paid'` / `order.paid_at` / `_transition`（内存检查 `:216-217`）+ `commit`，ORM UPDATE 仅按主键无状态谓词。对比同文件：`_close_single:599-606` 有 `WHERE status='pending_payment'` 条件更新抢处置权；`create/complete/cancel` 各有商品侧条件更新兜底（`_lock_product_row_or_conflict` / `_mark_product_sold` / `_restore_product_on_sale`）——**pay-status 是全部流转中唯一无 DB 层并发防线的推进**。测试侧：串行复访幂等有钉住（test_order_service.py:431-436），并发窗口零防线零用例（单连接桩环境天然不可见，本次以双独立会话实证）。
- **最小修复方向**：推进改为条件更新（对齐 `_close_single` 先例）——

  ```python
  result = db.session.execute(
      sa_update(Order)
      .where(Order.id == order.id, Order.status == "pending_payment")
      .values(status="paid", paid_at=now)
  )
  if result.rowcount == 0:  # 已被并发推进：回滚回读，幂等直返
      db.session.rollback(); db.session.refresh(order)
      return _pay_status_payload(order, order.payment)
  payment.status = "paid"; payment.paid_at = now
  _transition(order, "paid", user.id, "模拟支付成功")  # 或直接 _write_log
  db.session.commit()
  ```

  并按 D1 建议附「双独立会话交错」确定性用例（文件库 + 独立 Session，仅该测试模块内夹具）钉住「并发轮询不重复推进」。

---

## 四、建议项明细

| # | 事项 | 定位 | 说明 |
| --- | --- | --- | --- |
| S-1 | pay-intent 非法状态 message 与契约 example 措辞差「重复」二字 | `order_service.py:432-434`（「…不允许发起支付」）vs `openapi.yaml:2837`（「…不允许**重复**发起支付」） | code/HTTP/语义一致，仅示例文案微差；若追求示例级逐字对齐可补「重复」二字（需同步测试断言）。不影响联调（冒烟断言 code） |
| S-2 | 「评价不落行为流水」意图注释无实体断言 | `test_review_service.py:64-66`（注释后 `_ = 0` 空占位） | 代码层 `review_service.create` 全程无 emit，风险极低；建议在 test_behavior_purchase.py 补一条「评价后 user_behaviors 不增」或删除该占位注释，避免占位语句被误读为断言 |
| S-3 | `_invalidate_list_cache` 使用 `KEYS` 命令 | `review_service.py:122-133` | Redis 单线程模型下 KEYS 为 O(N) 阻塞命令；当前评价库键空间小已有注释权衡，真机键量增长后建议换 SCAN（联调/发布观察项，不强制本批改） |
| S-4 | pay-intent 并发双调可因 `uk_order_id` 撞约束落全局 500 兜底 | `order_service.py:435-444`（`payment is None` 分支 INSERT 无 IntegrityError 捕获；全局兜底在 `app.py:114`） | 双标签页同时首次发起支付的极小窗口下，后到 INSERT 撞唯一约束 → IntegrityError → 全局 Exception 兜底 500 envelope（非裸崩）。契约对 pay-intent 并发幂等无明确要求（「创建（或复用）」复用逻辑覆盖串行复调），故计建议；可参照 `create` 的 IntegrityError 处理模式捕获后转复用返回 |

---

## 五、结论

- **阻断 1 项**（B-1：pay-status 并发推进无 DB 条件防线——已实证复现重复流水与重复事件发射）；**建议 4 项**（S-1 message 措辞、S-2 空占位断言、S-3 KEYS 备案、S-4 pay-intent 并发撞 uk 兜底）。
- **未达零阻断**：B-1 需修复后复审（修复面收敛在 `order_service.py:484-491` 单点 + 新增交错等价用例，不影响其余交付物结论）。
- 其余 22 条清单项全部通过：分层纪律、契约 10 接口逐字段、隔离三件套、锁时序、状态机全边、超时竞态、信誉分、画像接线、快照语义、4001 边界、迁移对称、配置纪律、契约零私改均核验无误；既有无效派发核验的三项结论（锁时序正确、AC-10 并行用例确不存在、FakeRedis nx 同构）经独立复核全部维持。D1 专项结论：AC-10 串行等价断言足以守住语义，真实并行验证留待 int3 真机冒烟，B-1 修复时应附双独立会话交错用例。

---

# b3be · 后端交易模块 · T1 复审（R2 · 换审）

_复审 agent：zai-coding-cn/glm-5.3 · 被审 HEAD 3b5199b1（含修复提交）· 换审：R1 审查实例上下文已不可延续，按规范全量重跑。只读复审，除 red-green 临时变异（已完整恢复并核对干净）外未改动 worktree 任何文件；实证脚本与 SQLite 均落 /tmp。_

---

## 一、动态验证记录（含 red-green 复演）

| # | 验证 | 命令（`campus_backend/`，沙箱参数 `TMPDIR=/tmp UV_CACHE_DIR=/tmp/uvcache-b3be-r2`） | 结果 |
| --- | --- | --- | --- |
| 1 | C1 lint | `uv run ruff check .` | `All checks passed!` |
| 2 | C2 全量测试 | `uv run pytest -q --basetemp=/tmp/wc-b3be-r2` | **577 passed**（248.83s，0 跳过）＝ R1 基线 576 + 新增 1，与预期一致 |
| 3 | **red 复演** | `git checkout 849ac070 -- src/services/order_service.py` 后 `uv run pytest -q tests/test_order_service.py::TestPayStatusInterleavedAdvance` | **恰在双流水断言失败**：`assert edges.count(("pending_payment","paid")) == 1` → `AssertionError: assert 2 == 1`，实际 `[(None,'pending_payment'), ('pending_payment','paid'), ('pending_payment','paid')]`——B-1 双流水现象复现，用例有判别力 |
| 4 | green 复演 | `git checkout HEAD -- src/services/order_service.py` 后整模块 `uv run pytest -q tests/test_order_service.py` | 43 passed；复演前后 `git status --porcelain` 均空，HEAD=3b5199b1，无残留 |
| 5 | **synchronize_session 独立实证** | `/tmp/sync_check_b3be_r2.py`（文件型 SQLite 独立会话，SQLAlchemy 2.1.5） | 案A（默认 auto，即 R1 示例代码形态）：执行后内存 `order.status='paid'`、对象**不**入 dirty、`_transition` **实抛** `ApiError('订单当前状态为已支付，不允许该操作')`；案B（`synchronize_session=False`）：内存保持 pending → `_transition` 合法推进 → commit 后库态 paid、流水恰 `[(None,'pending_payment'),('pending_payment','paid')]`、payment=paid；案C（商品侧默认 auto）：内存预置 trading、不入 dirty、flush 无二次 UPDATE |
| 6 | **回退分支「取消赢家」实证** | `/tmp/race_cancel_check_b3be_r2.py`（同款双独立会话交错，B 改为真实 `cancel`） | 详见第三节 **B-2**：A 对 cancelled 订单拿到 `{'status': 'paid', 'paid_at': None}`，库态正确（cancelled/pending）、无多余事件——响应错误已复现 |
| 7 | C4 路由 | `create_app(TestConfig)` 遍历 url_map + `bind().match` | 32 条 /api 路径；10 新接口全在场；`/api/users/me → users.get_me`（不被 `<int:user_id>` 吞）、`/api/users/5 → users.user_profile`、orders 各子路径 match 正确 |
| 8 | C8/A1/C6 | `git diff main..HEAD --stat -- docs/api/ pyproject/ uv.lock`（空）；分层五组 grep；`--stat -- src/` | 契约与依赖零触碰；分层干净；存量触碰面与任务卡交付物逐项对上（见第四节 C6） |
| 9 | 只读自律 | `git status --porcelain`（复演全程前后 4 次核对） | 全程空输出，最终态干净 |

---

## 二、B-1 消除确认与修复正确性复核

逐行细读 3b5199b1 中 `order_service.py` 的 +20 行（现 `order_service.py:473-476` docstring、`:491-506` 实现）：

- **推进真正改为条件更新** ✅：`:497-502` `sa_update(Order).where(Order.id == order.id, Order.status == "pending_payment").values(status="paid", paid_at=now)`——ORM 构造自动参数化，WHERE 谓词含状态条件，与 `_close_single`（`:619-623`）同款先例。并发双轮询各持 pending 快照时，仅一方 rowcount=1。
- **rowcount==0 幂等路径** ✅（主体）：`:503-506` rollback → refresh → `_pay_status_payload(order, order.payment)` 直返；不调 `_write_log`、不 emit、不改支付记录——交错用例以 `emitted.count==1`、`len(payments)==1`、总边序列完整三断言钉死。**但该直返未复核刷新后终态**——若并发赢家是 cancel/close 而非另一 pay-status，会对 cancelled/closed 订单错报 paid，见第三节 **B-2（新阻断）**。
- **rowcount>0 单事务提交** ✅：`:507-511` 支付记录置 paid/paid_at、`order.paid_at`、`_transition` 写流水与 Core UPDATE 同处一个事务，单次 `commit()`；无中间提交。
- **ORDER_PAID 时点** ✅：`:511` commit → `:513` emit，仍在 commit 后；且回退路径（`:503-506`）与幂等直返（`:486-487`）均不 emit——仅实际推进时发射一次。
- **既有语义原样保留** ✅：diff 仅在 `now = cst_now()` 之后插入，`:480-489`（admin 9003 → `_own_order_or_404(buyer_only=True)` → 无支付记录 9003 不补建 → 已 paid 直返 → 非 pending 9003）与修复前逐行一致；测试 `test_pay_status_strict_precondition_9003`（test_order_service.py:374-392）、`test_pay_endpoints_buyer_only_404`（:455-474）、`test_pay_status_advances_and_idempotent`（:394-436）随 577 全绿。
- **synchronize_session=False 正确性独立核验** ✅（动态验证 #5 案A/案B）：
  - 修复 agent 登记的论断**成立**：默认 `auto`（evaluate 策略）会在 Core UPDATE 后立即把会话内 `order.status` 预置为 `paid`（以 committed value 写入、不入 dirty），随后 `_transition`（`:216-217`）按 `paid→paid` 判非法边**实抛 9003**——即 R1 报告 B-1 节的示例代码若原样落地，每次推进都会误抛。显式 `synchronize_session=False` 是必要且正确的处理。
  - **无副作用**：关闭同步后内存保持 pending 快照，`:509-510` 的常规属性赋值照常将对象置 dirty，flush 时按主键发同值 UPDATE（与 Core UPDATE 同事务同值，幂等覆盖），commit 后对象态与库态一致；rowcount==0 路径的 `refresh` 使关系属性失效、`order.payment` 懒加载重读（交错用例 `payload_a == payload_b` 通过即为证据）；Flask-SQLAlchemy 会话按 app context 隔离，无跨请求共享该旧快照的消费点。

**结论：B-1（重复流水 + 重复 ORDER_PAID 发射）已消除**，修复主体正确；但修复新增的回退分支自身带一处新缺陷（B-2）。

---

## 三、修复引入新问题排查（+188 行全部过目）

**新阻断 ❌ B-2：`rowcount==0` 幂等回退未复核终态——并发「取消/超时关闭」赢家下，pay-status 对 cancelled/closed 订单返回 200/paid（且 paid_at=null 自相矛盾）**

- **现象**（动态验证 #6，已复现）：请求 A 加载 pending 快照 → 请求 B 调真实 `cancel` 完整提交（pending→cancelled）→ A 续行 `pay_status`：条件更新 rowcount=0 → rollback+refresh → **无条件直返** `_pay_status_payload`，返回 `{'order_id': 1, 'status': 'paid', 'paid_at': None, 'transaction_no': 'PAY…'}`。库态终局正确（order=cancelled、payment=pending、流水边恰 2 条、无多余事件）——**仅响应错误，无数据污染**。
- **波及面**：回退分支假定「赢家必是另一 pay-status」不成立。可达赢家还有 ①并发 `cancel`（pending→cancelled，双标签页一边轮询一边取消）②超时线程 `_close_single`（pending→closed）——后者恰是「买家在 30 分钟死线最后一秒支付 vs 扫描线程关单」的现实竞态。对称面：若 pay 先胜，`_close_single` 的 rowcount=0 跳过是正确的，misreport 只发生在 pay 落败一侧。
- **判定依据**：契约 `PayStatusData.paid_at` 为 `format: date-time` **不可空**（返回 null 违反 schema），且 pay-status 409 明确定义 `invalid_status` example「订单已取消或已关闭 → 9003『订单当前状态不允许查询支付』」——串行路径（`order_service.py:488-489`）即如此实现并有 `test_pay_status_after_cancel_9003`（:438-453）钉住，回退分支却绕开该语义；分级定义「能导致错误的一律计阻断」。需说明：该缺陷形态源自 R1 报告 B-1 节最小修复示例本身的 `return` 直返（修复 agent 忠实落地了 R1 指定方向），但按标准仍须计阻断。
- **定位**：`campus_backend/src/services/order_service.py:503-506`（回退分支）；契约 `docs/api/openapi.yaml` PayStatusData 定义与 `/orders/{id}/pay-status` 409 examples。
- **最小修复方向**（单点，约 +3 行）：回退分支 refresh 后复核终态——`if order.status != "paid": raise _status_conflict("订单当前状态不允许查询支付")`（与串行非 pending 分支同款 message），再直返 paid 载荷；并在 `TestPayStatusInterleavedAdvance` 补一条「取消赢家」变体（B 改调 `cancel`，断言 A 抛 9003、流水仍恰 2 条、无 ORDER_PAID），约 +20 行。

**交错用例判别力** ✅：red-green 复演成立（动态验证 #3/#4）——修复前恰失败于 `edges.count(("pending_payment","paid")) == 1`（实际 2 条 paid 边），修复后通过。断言钉死全部到位（test_order_service.py:871-896）：两响应均 paid 且载荷全等（:869-871）、订单终态 paid + paid_at 落库（:875-876）、支付记录恰 1 条且 paid（:880-882）、`(pending_payment, paid)` 流水恰 1 条**且总边序列完整** `[(None,"pending_payment"),("pending_payment","paid")]`（:892-893）、ORDER_PAID 恰 1 次（:896）。

**夹具隔离性** ✅（附一条新建议）：`monkeypatch.setattr`（:850-851, :853-855, :864-866）随 monkeypatch 夹具自动还原，不污染其他用例（577 全绿互证）；文件库建在 `tmp_path` 每用例独立目录，engine/session 在 `finally` 关闭（:898-900）；未动全局 conftest。微瑕：用例未请求 `fake_redis` 夹具，B 推进路径的 `product_service.invalidate_detail_cache` 会尝试真实 Redis 连接（`product_service.py:319-324` 降级容忍故不致失败），违背 conftest「全用例隔离真实 Redis（防误连本机实例）」惯例（conftest.py:193-201）——计**建议 S-5**。

---

## 四、全量清单逐条回执（23 条，全部独立重验）

### A. 任务级清单

**A1 分层反模式 — ✅ 通过**：`routes/orders.py`（106 行）无 `db.session`/SQL，8 视图只做解析→service→envelope（:33-105）；`src/services/` grep `jsonify|make_response|Response` 零代码命中；`SQLAlchemy(` 仅 `model.py:14`；`model.py` 无 `from src`/`import src`；`src/routes/` 无 `from src.app`；`os.getenv` 仅 config.py 与 `model.py:38`（`DB_TABLE_PREFIX`，docstring :24-34 声明的装配期豁免）；`.env` 不入 git。

**A2 契约一致性 — ✅ 通过（S-1 维持）**：契约 0.4.0 脚本核验——10 新接口路径/方法/响应码逐一对上（orders 8 + users 主页 2，含 pay-intent/pay-status 422/409 面）；字段级：`OrderSummary` required 8 ↔ `Order.to_summary_dict`（model.py:646-667）、`OrderDetail` allOf（timeline/payment/review + deal_place/buyer_remark/pay_deadline nullable）↔ `to_detail_dict`（:672-702）、`PayIntentData` 6/6（order_service.py:445-452）、`PayStatusData` 4/4（:455-462）、`ReviewItem` 8/8（`Review.to_item_dict` model.py:802-813）、`UserPublicProfile` 7/7（user_service.py:139-153）、`UserSummary` 7/7（model.py:294-307）、`OrderStatusLogItem` 5/5、`ReviewStats` 3/3；`qr_content` 固定文案逐字（order_service.py:59 ↔ 契约 L2810/L4389）；create 校验链顺序（order_service.py:277-293 + :178-196，test :95-108 钉死）；9003 管理员 message 逐字（:119-121）；b2 14 接口无回归（test_system.py:109-155 版本钉死+路径集合+url_map 双向对齐随 577 绿，C4 独立核验互证）。微差一处维持 S-1：`order_service.py:433`「…不允许发起支付」vs 契约 L2837「…不允许**重复**发起支付」。

**A3 隔离与安全 — ✅ 通过**：非本校/不存在一律 404/9002 防探测（商品 order_service.py:187-188、订单 :114-116/:377-390、用户主页 user_service.py:120-128）；订单支付/完成/取消/评价 buyer_only（:385-387）；缓存/锁/评价键与任务卡 §3 键定义逐字一致（`scoped_key` 纯命名空间拼接 auth.py:29-38，user/product 主键全局唯一无跨校串显面，同 b1 `rate:login` 先例）；全部查询走 ORM 参数化、四处 `sa_update` 均参数化；管理员前置统一 service 入口 9003（:277,352,395,418,480,524,558 + review_service.py:146，沿 favorites 口径）；`verified_required` 落位 orders.py 8 处、users.py:64,75。

**A4 测试质量 — ✅ 通过（S-2 维持，S-5 新增）**：96 例（95+1）断言普遍到 code+message+库态+流水边+锁键+缓存键，无恒真；新交错用例五组断言钉死（见第三节）；`TestLockDoubleInsurance` docstring 自述串行等价断言未伪装并发；遗留空点 S-2（test_review_service.py:63-65 `_ = 0` 占位）未动（复核 `review_service.create` :139-198 全程无 emit，风险极低）；新用例缺 `fake_redis` 请求计 S-5。

### B. 任务卡「审查重点」9 条

**B1 pay-status 四查 — ✅ 四查通过（B-1 已消除；同函数修复新增回退缺陷另计 B-2，见第三节）**：幂等（并发轮询不重复推进）✅ 条件更新防线 + 交错用例 red-green 钉死；严格前置 ✅ `:484-485` 无支付记录 9003 不补建（test :374-392 断言 `Payment.count()==0`）；单事务 ✅ `:497-511` Core UPDATE + 支付记录 + 订单 + 流水一 commit；买家限定 ✅ `:482` + test :455-474。

**B2 锁正确性 — ✅ 通过**：抢锁失败 3001（:295-298）与条件更新 0 行 3001（:233-237）统一「商品已被锁定，请稍后重试」；预检查三状态 message（:80-84）；commit（:318）在 try body、释放（:327）在 finally，异常不悬挂（test :282-303 两路径钉住）。

**B3 状态机完备 — ✅ 通过**：`_LEGAL_TRANSITIONS`（:73-77）与需求状态机逐边一致（[*]→pending、pending→{paid,cancelled,closed}、paid→{completed,cancelled}），非法边 9003（:216-217）；取消分叉 payment 差异（pending 无支付变更 :560-561 / paid 置 refunded :566-567）；商品联动条件更新（创建 :302、取消 :549、超时 :609、完成 sold+sold_at :516/:256-265）；全合法边+非法边有用例。

**B4 超时线程与 cancel 竞态 — ✅ 通过**：`_close_single` 条件更新 0 行 → rollback + return False 静默跳过（:619-626）；refresh 回读 + 硬编码 from_status（:627-628）规避 auto 同步（与第五节互证）；`close_expired` 每单独立事务、单单失败跳过（:601-608）；sweeper daemon 线程命名、`_loop` 先 sleep 后单轮 try/except 仅日志（order_timeout_sweeper.py:29-44）；启动开关 app.py:47-50 TESTING 跳过。

**B5 信誉分 — ✅ 通过**：`_recalc_credit_score`（review_service.py:201-216）flush 后同事务 `SELECT…FOR UPDATE` 锁卖家行 → `_compute_stats` 全量聚合（Decimal ROUND_HALF_UP 两位，:70-96）→ 回写 credit_score；stats HASH 重写 + 列表失效在 commit 后（:195-197）；评价库 `REVIEW_DB_OFFSET` 全键一致。

**B6 trading 买方可见无环 — ✅ 通过**：`_get_visible_product` trading 判定直查 `Order` 模型（product_service.py:236-251，import 仅 `src.model` :26-39，无 order_service 引用）；active 判定含历史单反例；依赖链单向 `order_service→product_service`（:50）、`review_service→order_service` 复用公开名（:34）、`user_service→review_service`、product_service 零反向。

**B7 画像接线 — ✅ 通过**：`ORDER_PAID` 常量（events.py:35）载荷 `(order, product)`；emit 仅 pay-status 实际推进 commit 后（order_service.py:511→513）；`register_all` 注册（events_subscribers.py:142）；`ACTION_WEIGHTS["purchase"]=0.55` + `record_purchase`（behavior_service.py:49, 293-300）；下单/取消/超时零触发、协商取消不回滚（决策点 12 备案）有测试钉住（随 577 绿）。

**B8 快照语义 — ✅ 通过**：`Order.to_summary_dict`（model.py:646-667）deleted → `product: null`、sold/trading 实时关联可见（test_order_service.py:504-519/:663-686/:712-732 三态钉住）。

**B9 4001 边界 — ✅ 通过**：`ORDER_REVIEW_WINDOW_EXPIRED = (4001, 409, "评价期已过，订单完成后 30 天内可评价")`（errors.py:44）三元组逐字；窗口经 `app.config["REVIEW_WINDOW_DAYS"]` 注入 + 29/31/0 三例参数化（test_review_service.py:110-155），不 sleep 真实时间。

### C. DoD 与验收核验

**C1 ruff — ✅**：All checks passed（动态验证 #1）。**C2 pytest — ✅**：577 passed / 0 skip = 576 + 1 新例（动态验证 #2）。**C3 迁移可逆与前缀 — ✅**：`c81e7c2d9f40` upgrade 4 表全经 `prefix()`、11 个 FK 约束名 import `src.model` 常量单一来源、downgrade 依赖逆序 DROP（reviews→payments→order_status_logs→orders）、复合索引随表删不先删（b1 教训注释）；与模型 `__table_args__` 索引/唯一约束逐一对照一致（uk_order_no/三复合/uk_order_id/uk_order/idx_reviewee/idx_order）。**C4 url_map — ✅**：独立核验 32 路径，10 新接口在场、`/users/me` 不被 int converter 吞（动态验证 #7）。**C5 隔离三件套 — ✅**：`list_orders` 走 `scoped_query(Order)` + 本人过滤（order_service.py:361-364）；订单冗余 school_id；锁在 `SYSTEM_DB_OFFSET`（:148,165）、评价键在 `REVIEW_DB_OFFSET`（review_service.py:47-53 等）、商品缓存走 PRODUCT_DB_OFFSET，`test_redis_db_offsets_pinned` 随 577 绿。**C6 存量微改最小化 — ✅**：`git diff main..HEAD --stat -- src/` 16 文件逐一归属任务卡交付物（product_service.py 恰两处功能微改：trading 买方判定 :236-251 + LIKE 转义 :459-470；app.py +5 为线程启动接线；model.py +309 四模型；其余均为 §2/§3/§4 声明范围）；`进度看板.md` 分支零提交（merge-base c43babec 时序假象维持）。**C7 配置纪律 — ✅**：四配置仅 `config.py:197-204` 读取（`_env_bool/_env_float/_env_int`，float 支持联调 0.05）；`.env.example:74-83` 同步；src 下无其他读取点（grep 实证）。**C8 范围与契约纪律 — ✅**：`docs/api/`、`pyproject.toml`、`uv.lock` 相对 main 零改动；3b5199b1 仅触碰 2 文件（order_service.py +20 / test_order_service.py +168，`git diff 849ac070..3b5199b1 --name-only` 实证）。

### D. 主 agent 委托专项

**D1 AC-10 暂缓项维持评估 — 结论维持：①足以守住（且本轮补强）；②真线程并行用例仍留 int3，不补**
- ① R1 判断经本轮独立复核成立：AC-10 双保险两道防线（FakeRedis nx 同构 + DB 条件更新原子性）各自被钉死、正确性不依赖并发时序；且 D1 要求的「双独立会话交错」确定性用例已随 B-1 修复落地（TestPayStatusInterleavedAdvance），red-green 证明其判别力——本轮我再用同款技术抓出 B-2，反证该用例风格证明力足够。
- ② 全局 conftest 并行改造代价（577 用例夹具波及 + SQLite 库级写锁 ≠ MySQL 行锁）仍大于收益；int3 真机「两账号同时下单/双端同时支付」冒烟是权威验证点，清单已在。维持暂缓。

**D2 桩与真实依赖一致性 — ✅ 通过**：`FakeRedis.set(key, value, nx=, ex=)`（conftest.py:121-128）`nx=True` 命中返回 None / 写入返回 True，与 redis-py `SET NX EX` 返回语义同构，`_acquire_product_lock` 以 `is True` 判定（:147-152）两侧一致；`ex` 不做时钟回收已 docstring 明示（锁测试显式 delete 模拟释放）；hset(mapping)/hgetall/keys(fnmatch) 与 review_service 实际调用形态一致、值一律 str 化同构 `decode_responses=True`。sweeper 与 vector_retry_worker 逐点对齐（自建 app context 单轮入口 / daemon 命名线程 / 先 sleep 后单轮 try-except / app.py 条件启动 TESTING 跳过 / 单轮可独立调用），唯一差异间隔配置化系决策点 8 明确要求。

---

## 五、报告外发现 2 条的独立评估

1. **「示例代码 synchronize_session 坑已在实现中规避」——成立（已实证）**。动态验证 #5 案A：按 R1 报告 B-1 节示例代码形态（不带 `synchronize_session=False`）执行后，evaluate 策略立即把会话内 `order.status` 预置为 `paid`（committed value 写入、不入 dirty），`_transition` 随即**实抛** `ApiError('订单当前状态为已支付，不允许该操作')`——示例代码原样落地会让每次推进都误抛 9003。实现显式 `execution_options(synchronize_session=False)`（:501）正确规避且无副作用（案B 验证）。
2. **「既有三处商品侧条件更新 auto 同步无实际缺陷仅备案」——成立（已实证+补一处）**。案C：商品侧条件更新（`_lock_product_row_or_conflict` :228-237 / `_restore_product_on_sale` :246-253 / `_mark_product_sold` :256-265）默认 auto 同步只把 `product.status` 以 committed value 预置进内存（不入 dirty、flush 无二次 UPDATE），且三处调用点均不在 commit 前对内存 `product.status` 做再校验（create 更在 :329 显式 refresh）——不存在 pay-status 式 `_transition` 误判面。**补充备案**：`_close_single:619-623` 的订单侧条件更新同为默认 auto 同步（登记未列），其安全靠 :627 显式 refresh + :628 硬编码 `from_status="pending_payment"`，与商品侧同理无缺陷——建议后续登记补全为「四处」。

---

## 六、结论

- **阻断 1 项（新）**：❌ **B-2**——pay-status `rowcount==0` 幂等回退未复核终态，并发「取消/超时关闭」赢家下对 cancelled/closed 订单返回 200/paid（含 `paid_at:null`，违反契约 PayStatusData 非空定义与 409 invalid_status 语义；已实证复现；库态无污染）。定位 `order_service.py:503-506`，修复面单点（回退分支加 `order.status != "paid"` 复核转 9003）+ 交错用例取消赢家变体，约 +20 行。
- **建议 5 项**：S-1（pay-intent message「重复」二字，order_service.py:433 ↔ openapi.yaml:2837）、S-2（评价不落流水空占位，test_review_service.py:63-65）、S-3（`_invalidate_list_cache` 用 KEYS，review_service.py:113-126）、S-4（pay-intent 并发撞 uk 兜底 500，order_service.py:435-444）——四项均为 R1 既有、修复提交依规未触碰，维持；**S-5（新）**：TestPayStatusInterleavedAdvance 未请求 `fake_redis` 夹具，B 路径 `invalidate_detail_cache` 可能触达真实本机 Redis（降级容忍不致失败，建议补夹具参数对齐 conftest 隔离惯例）。
- **上轮 B-1 确认消除**：条件更新防线 + 回退幂等 + 交错用例 red-green 全部验证通过；`synchronize_session=False` 处理经独立实证正确且无副作用。
- **未达零阻断**：B-2 为修复新增回退分支的缺陷（其形态源自 R1 示例代码，修复 agent 忠实执行了 R1 指定方向，非实现走样）；**b3be 端循环未清零**，需第 3 轮修复（修复面收敛在 `order_service.py:503-506` 单点 + 1 条用例变体，风险低）。其余 22 条清单项全部通过：分层、契约 10 接口逐字段、隔离三件套、锁时序、状态机全边、超时竞态、信誉分、画像接线、快照语义、4001 边界、577 测试、迁移对称、配置纪律、契约零私改均独立重验无误；报告外 2 条判断经实证均成立（附 `_close_single` 第四处 auto 同步备案补全）。

---

# b3be · 后端交易模块 · T1 复审（R3 · 换审）

_复审 agent：zai-coding-cn/glm-5.3 · 被审 HEAD f9b7f0a9 · 换审全量重跑_

---

## 一、动态验证记录（含 red-green 复演）

| # | 验证 | 命令（`.worktree/b3be/campus_backend`，沙箱参数 `TMPDIR=/tmp UV_CACHE_DIR=/tmp/uvcache-b3be-r3`） | 结果 |
| --- | --- | --- | --- |
| 1 | C1 lint | `uv run ruff check .` | `All checks passed!` |
| 2 | C2 全量测试 | `uv run pytest -q --basetemp=/tmp/wc-b3be-r3` | **578 passed**（248.90s，0 跳过）＝ R2 基线 577 + 新增 1（cancel 赢家变体），与预期一致 |
| 3 | **red 复演** | `git checkout 3b5199b1 -- src/services/order_service.py` 后 `uv run pytest -q tests/test_order_service.py::TestPayStatusInterleavedAdvance::test_interleaved_cancel_winner_returns_9003 --basetemp=/tmp/wc-b3be-r3-red` | **恰在 B-2 阻断点失败**：`with pytest.raises(ApiError)` → `Failed: DID NOT RAISE ApiError`（test_order_service.py:965）——还原至 3b5199b1 后回退分支对 cancelled 订单不抛 9003 而错报 paid，B-2 现象复现，新用例有判别力 |
| 4 | green 复演 | `git checkout HEAD -- src/services/order_service.py` 后整模块 `uv run pytest -q tests/test_order_service.py --basetemp=/tmp/wc-b3be-r3-green` | 44 passed（R2 时 43 + 新增 1）；复演前后 `git status --porcelain` 均空 |
| 5 | **报告外发现① 实证（autouse 桩化链）** | `uv run python`（模拟 monkeypatch `redis_client.get_redis` 模块属性 → 调 `product_service.invalidate_detail_cache`，Probe 桩记录调用） | 桩 `delete` 被调用 `[ ['product:detail:1:99'] ]`——monkeypatch 模块属性对 product_service 的运行时属性访问（`product_service.py:21` 导入模块 + `:300/:311/:322` 属性调用）**生效，不触真实 Redis**；结合 conftest.py:192 `@pytest.fixture(autouse=True)`（fake_redis），全部用例无条件被桩化 |
| 6 | C4 路由 | `create_app(TestConfig)` 遍历 url_map + `bind('').match` | 34 条 /api 路径（含 docs/health/openapi 工具路径）；`/api/users/me → users.get_me`（不被 `<int:user_id>` 吞）、`/api/users/5 → users.user_profile`、`/api/orders/3/pay-status → orders.pay_status`；`/review` GET 请求 405 恰证 POST-only 路由与方法约束在场 |
| 7 | C8/A1 范围与分层 | `git show f9b7f0a9 --name-only`；`git diff main..HEAD --stat -- docs/api/ pyproject/ uv.lock`（空）；分层五组 grep | f9b7f0a9 仅触碰 order_service.py + test_order_service.py；契约与依赖零改动；分层干净（见 A1/D4 节） |
| 8 | 只读自律 | `git status --porcelain`（red-green 前后 + 最终 3 次核对） | 全程空输出；最终 HEAD=f9b7f0a9，工作区干净 |

---

## 二、B-2 消除确认与 B-1 主体零改动核验

### B-2 消除确认（逐行细读 f9b7f0a9 中 order_service.py 的 +17/−7）

修复后回退分支（`order_service.py:505-513`）：

```python
if result.rowcount == 0:
    db.session.rollback()
    db.session.refresh(order)
    # 赢家未必是另一 pay-status：并发 cancel / 超时 ``_close_single``
    # 同样会抢走 pending——复核刷新后终态，非 paid 转串行同款 9003
    # （B-2：不得对 cancelled/closed 订单错报 paid）。
    if order.status != "paid":
        raise _status_conflict("订单当前状态不允许查询支付")
    return _pay_status_payload(order, order.payment)
```

- **复核终态语义正确** ✅：rollback + refresh 后按刷新终态分叉——`!= "paid"`（cancelled / closed / completed 一切非 paid 终态）→ 复用 `_status_conflict`（`:124-125`）抛 9003，message「订单当前状态不允许查询支付」与串行非 pending 分支（`:490`）**逐字相同**，且与契约 `openapi.yaml:2936`（pay-status 409 invalid_status example）逐字一致；仅终态 paid 才幂等直返 `_pay_status_payload`。R2 指出的「违反 PayStatusData.paid_at 非空（L4400 required）+ 409 语义」两个错报面均封死：非 paid 不再有 200 响应体，直返路径 status 恒 paid。
- **泛化判断无漏网** ✅：复核写的是 `!= "paid"` 而非特判 cancelled——closed（超时 `_close_single` 赢家）与 completed 走同一 raise，不存在枚举漏配面。
- **直返路径行为不变** ✅：paid 赢家直返仍不写流水、不 emit、不改支付记录（交错推进用例五组断言随 578 绿）。
- **red-green 钉死** ✅（动态验证 #3/#4）：还原 3b5199b1 后新用例恰在 `pytest.raises` 处 `DID NOT RAISE`——判别力直指 B-2 缺陷本身。

### B-1 主体路径零改动核验（git diff 3b5199b1..f9b7f0a9 逐行过目）

order_service.py 的 diff 全部 17 行变更（+12/−5 + 上下文）**仅 3 处**，全部落在 pay_status 的文档与回退分支：

1. docstring 并发防线段更新（`:473-477`，描述回退新行为）；
2. 条件更新前注释更新（`:492-495`）；
3. 回退分支 rollback+refresh 之后插入 5 行（4 注释 + 1 判断 2 语句，`:508-512`）。

**主体路径一行未动** ✅：
- 条件更新 `sa_update(Order).where(Order.id==, Order.status=="pending_payment").values(status="paid", paid_at=now)`（`:499-503`）——与 3b5199b1 逐字一致；
- `execution_options(synchronize_session=False)`（`:503`）未动；
- rowcount>0 单事务段（`:514-518`：payment 置 paid/paid_at → `order.paid_at` → `_transition` 写流水 → 单次 `commit()`）未动；
- commit 后 emit 段（`:519-521`：`invalidate_detail_cache` → `events.emit(ORDER_PAID)`）未动；
- 前置校验段（`:481-490`：admin 9003 → `_own_order_or_404(buyer_only=True)` → 无支付记录 9003 不补建 → paid 幂等直返 → 非 pending 串行 9003）未动（test_pay_status_strict_precondition_9003 / test_pay_endpoints_buyer_only_404 / test_pay_status_after_cancel_9003 随 578 绿互证）。

**结论：B-2 已消除，B-1 修复主体零改动，两代修复正确叠加。**

---

## 三、第 2 轮修复引入新问题排查（+114/−7 全部过目）

### 3.1 新用例断言钉死核验（test_order_service.py:910-999，+95 行全部过目）

`test_interleaved_cancel_winner_returns_9003` 五组断言全部到位且与任务要求逐项对应：

- **A 收 9003 且 message 逐字** ✅（`:965-970`）：`pytest.raises(ApiError)` + `(code, message) == (9003, "订单当前状态不允许查询支付")` 二元组断言；
- **流水总边恰 `[(None,pending_payment),(pending_payment,cancelled)]`** ✅（`:984-993`）：按 id 排序全量取边、列表全等断言（非 count 局部断言，无 paid 边混入可能）；
- **ORDER_PAID 0 次** ✅（`:996`）：`emitted.count(events.ORDER_PAID) == 0`——B 走 cancel，emit 桩记录含 `PRODUCT_STATUS_CHANGED`，断言仅数 ORDER_PAID，语义精确；
- **订单终态 cancelled** ✅（`:973-975`）：`request_a.expire_all()` 强制失效后重读（避开会话缓存假绿）；
- **支付记录仍 pending 恰 1 条** ✅（`:978-981`）：`len==1` + `status=="pending"` + `paid_at is None` 三断言（排除走 refunded 退款分叉的可能）。

造数复用 `_seed_pending_order`（`:761-826`，与变体一共用，含首条流水与 pending 支付记录）；交错机制与变体一同款（双独立 sessionmaker 会话 + monkeypatch `order_service.db`/`events` 换轨）；finally 关会话 dispose 引擎（`:997-999`）。无恒真断言。

### 3.2 S-5 落点核验

- **两个交错用例均显式请求 `fake_redis` 夹具** ✅：变体一签名（`:828-830`）与变体二签名（`:910-912`）均为 `(self, app, monkeypatch, tmp_path, fake_redis)`；类 docstring 补注说明（`:748-751`）。
- **monkeypatch/夹具隔离性** ✅：`monkeypatch.setattr`（`:946-957/:962-964`）随 monkeypatch 夹具自动还原；文件库 `tmp_path` 每用例独立目录（`b1_race.sqlite3` / `b2_race.sqlite3` 不冲突）；未动全局 conftest；578 全量无污染（全绿互证）。
- **重要修正：S-5 的风险前提经实证不成立，本轮撤销**（详见 3.3-①）。

### 3.3 修复 agent 报告外发现 2 条的独立评估

**① 「conftest.py fake_redis 疑似 autouse=True，R2 对 S-5 表述过于悲观」——属实（已实证），S-5 撤销**

证据链三点闭环：
- conftest.py:192-193：`@pytest.fixture(autouse=True)` 装饰 `fake_redis`——pytest 标准语义下对**全部用例无条件生效**，不依赖显式请求；其 docstring「全用例隔离真实 Redis」正是 autouse 声明；
- conftest.py:200：`monkeypatch.setattr(redis_client, "get_redis", lambda db_offset=3: stub)` 改的是 `src.common.redis_client` **模块属性**；
- product_service.py:21 `from src.common import redis_client`（导入模块对象）+ `:300/:311/:322` 运行时属性访问 `redis_client.get_redis(...)`——monkeypatch 必然命中（动态验证 #5：Probe 桩 `delete` 收到 `['product:detail:1:99']`，未触真实 Redis）。

结论：R2 S-5 称「B 推进路径的 invalidate_detail_cache 会尝试真实 Redis 连接」**判断有误**——无论用例是否显式请求 `fake_redis`，`get_redis` 均已被 autouse 桩化，真实 Redis 从不可达。f9b7f0a9 补显式参数的实际效果是**依赖声明 + 文档化惯例**（契合 conftest 意图、顺带取得 stub 引用），无害且方向正确，但非隔离必需。**S-5 自本轮撤销**（前提证伪；R2 表述过于悲观成立）。

**② 「closed 赢家与 cancel 共用同一复核分支、未单写 closed 变体用例」——评估：可接受，不构成测试缺失**

- 路径同构：closed 赢家（`_close_single` 先抢到条件更新，`order_service.py:626-630`）后，pay_status 败方与 cancel 赢家场景走**完全相同**的代码（`:505-512` rollback → refresh → `!= "paid"` → 同一 message 的 9003）——差异仅在终态枚举值，而复核是泛化判断，不存在「实现特判 cancelled 漏 closed」的错配面；
- cancel 变体的判别力覆盖该分支全部可观测行为（red-green + code/message 逐字 + 库态 + 流水全等 + 零 emit），再写 closed 变体是同一分支的重复枚举（边际收益趋零）；
- `_close_single` 自身（胜者侧）语义与覆盖完备：条件更新抢处置权（`:626-630`）、竞态落败 rollback+return False（`:631-633`，test_race_with_cancel_skips_silently）、重复关闭防御（test_repeat_close_no_double_processing）、paid/completed 不关（test_paid_and_completed_not_closed）、closed 流水边 `(pending_payment, closed)`（test_after_window_closes_and_restocks:57）——`_close_single` 产生 closed 的路径已被钉死；
- 串行面同理：pay_status 串行非 pending 分支（`:489-490`）同为泛化统一 message，cancelled 有直接用例（test_pay_status_after_cancel_9003:438-453）钉住该行，closed 无串行直接用例（test_order_service.py grep "closed" 零命中，closed 覆盖在 test_order_timeout_sweeper.py）——同样不构成「能导致错误」的缺失。

按分级定义（测试缺失须「能导致错误」才计阻断），此项**不计阻断、不计新建议**，登记为备案说明。

### 3.4 其余 +行排查

docstring/注释改动（类 docstring `:744-751`、函数 docstring `:913-919`）与实现一致，无文档漂移；无其他 src 改动。**未发现修复引入的新问题。**

---

## 四、全量清单逐条回执（23 条，全部独立重验）

### A. 任务级清单

**A1 分层反模式 — ✅ 通过**：`src/routes/` grep `from src.app` 零命中；`src/services/` grep `jsonify|make_response|Response` 仅 docstring 文字命中（services/__init__.py:3、system_service.py:4），无代码违规；`SQLAlchemy(` 仅 model.py:14；model.py 无 `from src`/`import src` 反向依赖；`os.getenv` 仅 config.py 与 model.py:38（`DB_TABLE_PREFIX` 装配期豁免，docstring :24-34 声明）；`.env` 不入 git。

**A2 契约一致性 — ✅ 通过（S-1 维持）**：10 新接口在场（C4 独立 match 核验）；pay-status 409 message「订单当前状态不允许查询支付」契约 L2936 ↔ 实现 `order_service.py:490/:512` 逐字一致——**B-2 修复使回退分支与串行分支、契约三方对齐**；PayStatusData required 4 字段 + status enum `[paid]`（L4395-4407）修复后恒满足（非 paid 一律 9003，不再有 200+null paid_at 响应）；`qr_content` 固定文案逐字（`order_service.py:59` ↔ 契约 L2810/L4389）；create 校验链顺序落地（`:277-293` admin→404/9002→3001 三 message→自家 9003 + `_orderable_product_or_error:178-196`）；9003 管理员 message（`:119-121`）；b2 14 接口无回归（test_system.py 契约版本钉死 + 路径集合 + url_map 双向对齐测试随 578 全绿，C4 互证）。微差一处维持 S-1：`order_service.py:433`「…不允许发起支付」vs 契约 L2837「…不允许**重复**发起支付」（f9b7f0a9 依规未触碰）。

**A3 隔离与安全 — ✅ 通过**：非本校/不存在一律 404/9002 防探测（商品 `:187-188`、订单 `order_not_found:114-116`）；pay-status buyer_only（`:483` `_own_order_or_404(buyer_only=True)`，test_pay_endpoints_buyer_only_404:455-474 随 578 绿）；锁/评价/缓存键按全局唯一主键维度无跨校串显面；查询与四处 `sa_update` 全参数化；管理员前置 service 入口统一 9003（`:277/:482` 等各入口本轮过目）；`verified_required` 装饰器落位 orders/users 路由。

**A4 测试质量 — ✅ 通过（S-2 维持，S-5 撤销）**：578 例全绿；新用例五组断言钉死（见第三节 3.1）；交错两用例 red-green 双向判别力实证（B-1 变体 R2 已证、B-2 变体本轮 #3）；无恒真断言（`expire_all` 重读、列表全等断言均为强断言）。遗留空点 S-2（test_review_service.py 空占位注释）未动，维持；S-5 撤销（3.3-①）。

### B. 任务卡「审查重点」9 条

**B1 pay-status 四查 — ✅ 四查全过（B-1 消除、B-2 消除）**：幂等 ✅——串行复访直返（`:487-488`）+ 并发条件更新防线（`:499-504`）+ 回退复核终态（`:505-513`：paid 直返 / 非 paid 9003），交错推进用例（pay 赢家）与取消赢家用例双变体 red-green 钉死，**含取消赢家语义**（并发 cancel 赢家下败方收 9003 而非错报 paid，库态零污染）；严格前置 ✅（`:485-486` 无支付记录 9003 不补建，test:374-392 断言 `Payment.count()==0`）；单事务 ✅（`:499-518` Core UPDATE + payment + order + 流水一个 `commit`）；买家限定 ✅（`:483`）。

**B2 锁正确性 — ✅ 通过**：抢锁失败 3001「商品已被锁定，请稍后重试」（`:295-298`）与 DB 条件更新失败 3001（`:302` `_lock_product_row_or_conflict`）双防线；锁获取故障降级放行有注释依据（`:141-159` DB 兜底权威）；commit（`:318`）在 try body、释放（`:327`）在 finally，异常不悬挂；IntegrityError uk_order_no 重试一次（`:319-323`）。

**B3 状态机完备 — ✅ 通过**：`_LEGAL_TRANSITIONS`（`:73-77`）＝ `[*]→pending_payment`、`pending→{paid,cancelled,closed}`、`paid→{completed,cancelled}`，非法边统一 9003；cancel 分叉（pending 无支付变更 `:567-568` / paid 置 refunded `:573-574`）；商品联动条件更新（创建 `:302`、取消 `:576`、超时 `:636`、完成 sold+sold_at）。

**B4 超时竞态 — ✅ 通过**：`_close_single` 条件更新 `WHERE status='pending_payment'` rowcount=0 → rollback + return False 静默跳过（`:631-633`）；refresh 回读 + 硬编码 from_status 规避 auto 同步（`:634-635`）；`close_expired` 每单独立事务、单单失败跳过（`:608-614`）；sweeper `_loop` 先 sleep 后单轮 try/except 仅日志、daemon 命名线程（order_timeout_sweeper.py:29-46 本轮全文过目）；启动开关 app.py:48 TESTING 跳过。test_order_timeout_sweeper.py 五用例（超窗关闭/重复关闭/cancel 竞态/paid 不关/sweep_once）随 578 绿。

**B5 信誉分 — ✅ 通过**：`_recalc_credit_score`（review_service.py:201-216）flush 后同事务 `SELECT...FOR UPDATE` 锁卖家行 → `_compute_stats` 全量聚合 → Decimal ROUND_HALF_UP 两位回写；commit（`:190`）先于 stats HASH 重写与列表失效（`:195-196`）；评价库 `REVIEW_DB_OFFSET` 全键一致（`:108/:125/:225/:250/:270`）。

**B6 trading 买方可见无环 — ✅ 通过**：product_service grep `order_service` 仅注释命中（`:228-229`），零代码引用；trading 判定直查 Order 模型；依赖链单向（order_service→product_service、review_service→order_service、user_service→review_service，无反向）。

**B7 画像接线 — ✅ 通过**：emit 仅 pay-status 实际推进 commit 后（`order_service.py:518→520`），回退 9003 路径与幂等直返路径均不 emit（cancel 赢家用例 `emitted.count(ORDER_PAID)==0` 钉死）；`ACTION_WEIGHTS["purchase"]=0.55`（behavior_service.py:49）+ `record_purchase`（`:293-300`，source="order"）。

**B8 快照语义 — ✅ 通过**：`Order.to_summary_dict`（model.py:646+）订单语境实时关联快照（deleted → null、sold/trading 可见），随 578 绿的三态用例钉住。

**B9 4001 边界 — ✅ 通过**：`ORDER_REVIEW_WINDOW_EXPIRED = (4001, 409, "评价期已过，订单完成后 30 天内可评价")`（errors.py:44）三元组逐字；窗口经 `app.config["REVIEW_WINDOW_DAYS"]` 注入 + 29/31/0 三例参数化，不 sleep 真实时间。

### C. DoD 与验收核验

**C1 ruff — ✅**：All checks passed（动态验证 #1）。**C2 pytest — ✅**：578 passed / 0 skip = 577 + 1（动态验证 #2）。**C3 迁移可逆与前缀 — ✅**：`c81e7c2d9f40` upgrade 4 表（orders/order_status_logs/payments/reviews）表名全经 `prefix()`、FK 约束名 import `src.model` 常量单一来源（:49-122）；downgrade 按依赖逆序 DROP（reviews→payments→order_status_logs→orders，:129-132）；索引随表删并按 b1 教训注释不先删。**C4 url_map — ✅**：10 新接口在场、`/users/me` 不被 `<int:user_id>` 吞、orders 各子路径 match 正确（动态验证 #6）。**C5 隔离三件套 — ✅**：下单锁在 `SYSTEM_DB_OFFSET`（order_service.py:148,165，redis_client.py:15）、评价键在 `REVIEW_DB_OFFSET`（review_service.py 5 处）、商品缓存走 `PRODUCT_DB_OFFSET`（product_service.py:300-322）；`list_orders` 本人过滤；`test_redis_db_offsets_pinned` 随 578 绿。**C6 存量微改最小化 — ✅**：R2 已核 `git diff main..HEAD -- src/` 16 文件逐一归属任务卡交付物；本轮增量 f9b7f0a9 仅 2 文件（order_service.py/test_order_service.py 均为交付物与 B-2 修复面），无新增越界面。**C7 配置纪律 — ✅**：四配置仅 `config.py:198-204` 环境读取（`_env_bool/_env_float/_env_int`），服务层一律经 `app.config`（order_service.py:174/:596、review_service.py:159、order_timeout_sweeper.py:34）；`.env.example:74-83` 四行带注释同步。**C8 范围与契约纪律 — ✅**：`docs/api/`、`pyproject.toml`、`uv.lock` 相对 main 零改动；f9b7f0a9 仅触碰 2 文件；**S-1/S-4 对应 pay_intent 函数体零触碰**（diff hunk 全在 pay_status，`grep -c "pay_intent"` = 0）、test_review_service.py / _invalidate_list_cache / model.py / 迁移 / review_service / user_service / order_timeout_sweeper / product_service 全部未触碰（`git diff 3b5199b1..f9b7f0a9 --name-only` 仅 2 文件实证）。

### D. 主 agent 委托专项

**D1 AC-10 暂缓项维持评估 — 结论维持：①足以守住（本轮再补强）；②真线程并行用例仍留 int3，不补**
- ① 双保险两道防线各自钉死且不依赖并发时序（FakeRedis nx 同构 + DB 条件更新原子性）；「双独立会话交错」确定性用例族本轮从 1 条扩至 2 条（pay 赢家 + cancel 赢家），后者 red-green 复演判别力直指 B-2——该用例风格已两次证明足以捕获并发缺陷（R2 抓 B-2、本轮钉 B-2 修复）。
- ② 全局 conftest 并行改造代价（578 用例夹具波及 + SQLite 库级写锁 ≠ MySQL 行锁）仍大于收益；int3 真机「两账号同时下单/双端同时支付」冒烟是权威验证点，清单已在。维持暂缓。

**D2 桩与真实依赖一致性 — ✅ 通过**：`FakeRedis.set(key, value, nx=, ex=)`（conftest.py:121-128）`nx=True` 键存在返回 None / 写入返回 True，与 redis-py `SET NX EX` 同构，`_acquire_product_lock` 以 `is True` 判定（order_service.py:147-152）两侧一致；`ex` 不做时钟回收 docstring 明示；hset(mapping)/hgetall/keys(fnmatch) 与 review_service 调用形态一致；delete（:134-140）覆盖锁释放与缓存失效两形态。**本轮补强实证**：autouse fake_redis 经模块属性 monkeypatch 对 product_service 等 `from src.common import redis_client` + 属性访问形态的全部消费方生效（动态验证 #5）——桩隔离无死角。sweeper 与 vector_retry_worker 逐点对齐（本轮全文过目：sweep_once 自建 app context / daemon 命名线程 `order-timeout-sweeper` / `_loop` 先 sleep 后单轮 try-except 仅日志 / app.py:48 条件启动 TESTING 跳过 / 单轮可独立调用），唯一差异间隔配置化系决策点 8 要求。

---

## 五、结论

- **阻断 0 项。** 上轮 B-2 已消除：回退分支 rollback+refresh 后复核终态（`order_service.py:508-512`），非 paid 一律复用 `_status_conflict` 转串行同款 9003（message 与契约 L2936 逐字），仅终态 paid 幂等直返——red 复演（还原 3b5199b1 → `DID NOT RAISE` 恰在阻断点）+ green 复演（44 passed）双向钉死；B-1 修复主体（sa_update 条件更新 / synchronize_session=False / 单事务 / commit 后 emit）经 `git diff 3b5199b1..f9b7f0a9` 逐行核验**一行未动**。
- **本轮未发现修复引入的新阻断或新建议**：新用例五组断言全部钉死（9003+message 逐字 / 终态 cancelled / 支付恰 1 条 pending / 流水总边恰 2 / ORDER_PAID 零发射）；两交错用例均显式请求 `fake_redis`、monkeypatch 隔离性无污染（578 全绿互证）。报告外发现 2 条评估：① **S-5 前提经实证证伪并撤销**——fake_redis 实为 autouse（conftest.py:192）且 monkeypatch 模块属性对 product_service 生效（Probe 实证），任何用例均不可能触达真实 Redis，R2「可能触达真实 Redis」表述过于悲观成立，显式参数定性为文档化惯例；② closed 赢家共用复核分支未单写变体——**可接受**（泛化 `!= "paid"` 判断无枚举漏配面，cancel 变体已钉住分支全部行为，`_close_single` 胜者路径有五用例完备覆盖），不计阻断不计建议，登记备案。
- **建议 4 项（均为 R1/R2 既有，第 2 轮修复依规未触碰，维持）**：S-1（pay-intent message「重复」二字，`order_service.py:433` ↔ `openapi.yaml:2837`）、S-2（评价不落流水空占位，`test_review_service.py`）、S-3（`_invalidate_list_cache` 用 KEYS，`review_service.py:122-133`）、S-4（pay-intent 并发撞 uk 兜底 500，`order_service.py:435-444`）。
- **零阻断达成，b3be 端循环清零**：23 条清单全部独立重验通过（578 passed / ruff 干净 / 契约零私改 / 范围零越界 / 工作区干净）；B-1 → B-2 两代缺陷均消除且互不回退，遗留 4 条建议均为措辞/优化/备案级，不构成合流障碍，建议随批合流（S-1/S-2 可择机顺手修，S-3/S-4 留观察项）。red-green 复演全程遵守只读纪律，复演后 `git status` 干净、HEAD=f9b7f0a9。

---

# b3be · 后端交易模块 · T1 复审（R4 · 换审）——G1 建议修复覆盖

_审查 agent：zai-coding-cn/glm-5.3 · 被审 HEAD 6d8d0599（新增 4a7d6362/6d8d0599）· 换审全量重跑_

---

## 一、动态验证记录（含 BE-S2 变异测试）

| # | 验证 | 命令（`.worktree/b3be/campus_backend`，沙箱参数 `TMPDIR=/tmp UV_CACHE_DIR=/tmp/uvcache-b3be-r4`） | 结果 |
| --- | --- | --- | --- |
| 1 | C1 lint | `uv run ruff check .` | `All checks passed!` |
| 2 | C2 全量测试 | `uv run pytest -q --basetemp=/tmp/wc-b3be-r4` | **579 passed**（124.85s，0 跳过）＝ R3 基线 578 + 新增 1（BE-S2 用例），与预期一致 |
| 3 | BE-S2 green 基线 | `uv run pytest -q tests/test_behavior_purchase.py::TestPurchaseProfileWiring::test_review_create_never_triggers_behavior --basetemp=/tmp/wc-b3be-r4-green` | 1 passed |
| 4 | **BE-S2 变异 red** | review_service.create 的 `_invalidate_list_cache` 后临时插入 2 行（`from src.services.behavior_service import record_purchase` + `record_purchase(buyer.id, order.product)`，带 `R4-MUTATION` 标记）后单跑该用例 | **恰在零流水断言失败**：`assert len(fake_mongo["user_behaviors"].docs) == 1` → `AssertionError: assert 2 == 1`（2 条 purchase 流水：支付那笔 + 评价误触发那笔）——新用例判别力直指「评价路径误触发行为流水」缺陷面 |
| 5 | BE-S2 恢复 green | `git checkout -- src/services/review_service.py` 后整模块 `uv run pytest -q tests/test_behavior_purchase.py --basetemp=/tmp/wc-b3be-r4-green2` | 8 passed（含新用例）；`grep R4-MUTATION` 零残留 |
| 6 | C4 路由 | `uv run python /tmp/urlmap_b3be_r4.py`（TestConfig 建 app，遍历 url_map + `bind('').match`） | 40 条 /api 路径；关键 match 全对：`/api/users/me → users.get_me`（不被 `<int:user_id>` 吞）、`/api/users/5 → users.user_profile`、`/api/orders/3/pay-status → orders.pay_status`、`/api/orders/3/pay-intent → orders.pay_intent`、`/api/orders/3/review → orders.review_order`；orders 8 + users 主页 2 共 10 新接口全在场 |
| 7 | 范围核验 | `git diff main..HEAD --stat -- docs/api/ pyproject/ uv.lock`（空）；`git diff f9b7f0a9..HEAD --name-only` | 契约与依赖零私改；增量恰 3 文件（order_service.py / test_behavior_purchase.py / test_order_service.py），禁区全部零 diff（见第三节范围核验） |
| 8 | 只读自律 | `git status --porcelain`（变异前后 + 最终 3 次核对） | 全程空输出；最终 HEAD=6d8d0599、工作区干净、变异零残留 |

---

## 二、BE-S1/BE-S2 逐行复核

### BE-S1（4a7d6362：pay-intent 非法状态文案对齐契约 example）

- **message 与契约逐字一致** ✅：实现 `order_service.py:432-434` `f"订单当前状态为{STATUS_LABELS[order.status]}，不允许重复发起支付"`——契约 example（`docs/api/openapi.yaml:2837`）`message: 订单当前状态为已支付，不允许重复发起支付`。example 对应场景 status=paid，`STATUS_LABELS["paid"]="已支付"`（`order_service.py:64-70` 五状态标签定义核对无误），渲染结果与 example **逐字一致**；前缀为模板化形态，cancelled/closed 等其余状态按标签各自展开（如「订单当前状态为已取消，不允许重复发起支付」），语义正确。
- **两条 message 未改串** ✅：diff 逐行过目（+1/−1，恰 `:433` 一行）；同函数域 pay-status 的另一条 message「订单当前状态不允许查询支付」两处（`order_service.py:490` 串行非 pending 分支、`:512` 回退分支）**零改动**，与 pay-intent 的「不允许重复发起支付」语义各自独立正确（前者无状态前缀、后者有——恰与契约 L2936/L2837 两个 example 的形态差异一一对应）。
- **断言收紧有效钉死** ✅：`test_order_service.py:372` 由 `"已支付" in res.get_json()["message"]` 收紧为 `res.get_json()["message"] == "订单当前状态为已支付，不允许重复发起支付"`（逐字 `==`，非 `in`）。被改用例 `test_pay_intent_non_pending_9003`（`test_order_service.py:355-373`）语义仍完整：真实链路造数（client 下单 → pay-intent → pay-status 推进 paid）→ 复调 pay-intent → `(409, 9003)` 二元组 + message 逐字，随 579 全绿。全仓 grep 旧文案「不允许发起支付」（不含「重复」）零残留——唯一断言点即 `:372`。
- **契约 example 措辞语义差——登记观察（按任务指示不算新问题）**：契约 example 的「重复」二字在 cancelled/closed 订单**首次**发起支付的场景下措辞不精确（该买家从未发起过支付，无「重复」可言）。G1 备案核对：看板 v2.3 拍板记录为「BE-S1（pay-intent message 补『重复』对齐契约 example，含测试断言同步）」——备案了「以契约 example 逐字对齐优先」的取舍本身，R1 报告 S-1 的「语义相同」判断基于 paid 场景成立；「非 paid 场景措辞不精确」这一点未在备案文字中显式展开。本轮登记观察：该措辞差属契约 example 自身问题，实现以契约为准是正确优先级，留待后续契约修订时一并考虑（与 BE-S4 同归「后续契约修订」类）。

### BE-S2（6d8d0599：补评价零画像行为断言）

- **造数走真实链路** ✅：`test_behavior_purchase.py:115-131` 新用例 `test_review_create_never_triggers_behavior`，五步全部真实 service 调用（`:124-128`）：`order_service.create` → `order_service.pay_intent` → `order_service.pay_status`（推进 paid + ORDER_PAID）→ `order_service.complete` → `review_service.create`——零直插库、零手工状态翻转，被测面（review_service.create 是否触发行为流水）经由完整业务链路到达。
- **断言有效** ✅：双断言钉死——`len(fake_mongo["user_behaviors"].docs) == 1`（`:129`，仅支付那笔，评价零新增）+ `profile is not None and profile["behavior_count"] == 1`（`:131`，画像维持支付后原状）。「总数恰 1」是强断言：评价路径若误发射**任何** action 流水即翻红；`behavior_count == 1` 兜住「流水记了但画像被去重吞掉」的弱化面。
- **判别力变异测试** ✅（动态验证 #4/#5）：临时给 `review_service.create` 插入 `record_purchase(buyer.id, order.product)` 后，用例**恰在 `:129` 零流水断言失败**（`assert 2 == 1`，评价多记一条 purchase 流水）——证明断言对「评价误触发行为」这一缺陷面有判别力，非恒真；恢复后整模块 8 passed、`git status` 干净、`grep R4-MUTATION` 零残留。
- **夹具风格一致** ✅：签名（`:116-117`）与既有零触发用例 `test_create_cancel_close_never_trigger_purchase`（`:96-98`）、`test_negotiated_cancel_keeps_profile`（`:133-135`）完全同款（`app/wired_events/fake_mongo/fake_chroma/fake_embedding/db_create_all/school_fixtures/user_factory/category_fixtures/product_factory` 十夹具序列）；造数口径同 `_verified` + `product_factory` + `_user` 重取对象；模块 docstring 同步 +1「评价零触发」（`:2`）。
- **不污染全量** ✅：579 passed（=578+1）实证；用例未引入新夹具/未动 conftest，`fake_mongo` 经 autouse + `wired_events` 既有隔离链路。
- 复核 `review_service.py:139-198` create 全文：确实零 emit/零 record_* 调用（grep 全文件零命中）——green 前提与断言预期一致；`test_review_service.py:62-64` 的 `_ = 0` 占位按范围核验维持原状（G1 拍板的修复落点即在 test_behavior_purchase.py，S-2 空点已补，占位注释文本未更新指向新用例——无功能影响，不另立建议）。

---

## 三、全量清单逐条回执（23 条）

### A. 任务级清单

**A1 分层反模式 — ✅ 通过**：五组 grep 独立重验——`src/routes/` 无 `from src.app`（零命中）；`src/services/` grep `jsonify|make_response|Response` 仅 docstring 文字命中（`services/__init__.py:3`、`system_service.py:4`）无代码违规；`SQLAlchemy(` 仅 `model.py:14`；`model.py` 无 `from src`/`import src` 反向依赖；`os.getenv` 仅 config.py 与 `model.py`（`DB_TABLE_PREFIX` 装配期豁免，docstring :24-34 声明）；`.env` 不入 git。f9b7f0a9..HEAD 增量不触碰分层面。

**A2 契约一致性 — ✅ 通过（S-1 经 BE-S1 修复关闭）**：本轮重点面逐字复核——pay-intent 409 invalid_status example（L2837）↔ 实现 `order_service.py:432-434` **逐字一致**（S-1 关闭，见第二节）；pay-status 409 message（L2936「订单当前状态不允许查询支付」）↔ 实现 `:490/:512` 两处逐字；pay-intent 422 channel example（L2851）↔ 实现 `:426-427` 逐字；`qr_content` 固定文案（L2810）↔ `PAY_QR_CONTENT`（`order_service.py:59`）逐字。结构面：`PayIntentData` 6 字段、`PayStatusData` 4 字段（B-2 修复后无非 paid 200 响应面）；create 校验链顺序；9003 管理员 message 各接口动作词与契约各 example 逐字。10 新接口 url_map 独立 match 核验全在场；b2 14 接口无回归：`test_system.py` 0.4.0 版本钉死 + paths 集合断言 + `test_url_map_matches_contract` 双向对齐随 579 全绿互证。

**A3 隔离与安全 — ✅ 通过**：防探测 404/9002 三域统一；buyer_only 落位五处 + review 复用；管理员前置 service 入口统一 `admin_rejected`（沿 favorites 口径）；缓存/锁/评价键按全局唯一主键维度（锁 SYSTEM、评价 REVIEW、商品 PRODUCT）无跨校串显面；查询与四处 `sa_update` 全 ORM 参数化。

**A4 测试质量 — ✅ 通过（S-2 经 BE-S2 修复关闭）**：579 例全绿、0 跳过；新用例判别力经**变异测试实证**；既有用例断言面抽查无恒真；`TestLockDoubleInsurance` docstring 自述串行等价断言未伪装并发（维持 R1-R3 判定）。

### B. 任务卡「审查重点」9 条

**B1 pay-status 四查 — ✅ 四查全过（B-1/B-2 修复面零回退）**：幂等/严格前置/单事务/买家限定全部维持；本轮 diff（f9b7f0a9..HEAD）对 pay_status 函数体**零触碰**（唯一改动在 pay_intent `:433`）。

**B2 锁正确性 — ✅ 通过**：双防线统一口径；commit 在 try body、释放在 finally，异常不悬挂；IntegrityError uk_order_no 回滚重试一次。

**B3 状态机完备 — ✅ 通过**：`_LEGAL_TRANSITIONS` 与需求状态机逐边一致，非法边统一 9003；取消分叉；商品联动条件更新。

**B4 超时竞态 — ✅ 通过**：`_close_single` 条件更新 0 行静默跳过；refresh 回读 + 硬编码 from_status；sweeper daemon 命名线程（本轮全文过目零 diff）。

**B5 信誉分 — ✅ 通过**：flush 后同事务 `SELECT...FOR UPDATE` 锁卖家行 → 全量聚合 → Decimal 两位回写；stats HASH 重写 + 列表失效在 commit 后。

**B6 trading 买方可见无环 — ✅ 通过**：trading 判定直查 `Order` 模型；依赖链单向本轮 grep 实证，无环。

**B7 画像接线（含评价零触发新断言）— ✅ 通过**：emit 仅 pay-status 实际推进 commit 后；回退/幂等/取消赢家路径均不 emit；下单/取消/超时零触发有测试；**评价零触发新断言落地并被变异实证判别力**——R1 S-2 空点正式关闭。

**B8 快照语义 — ✅ 通过**：订单语境实时关联，deleted → `product: null`、sold/trading 可见（三态用例随 579 绿）。

**B9 4001 边界 — ✅ 通过**：三元组逐字；窗口经配置注入 + 三例参数化，不 sleep 真实时间。

### C. DoD 与验收核验

**C1 ruff — ✅**。**C2 pytest — ✅**：**579 passed** / 0 skip。**C3 迁移可逆与前缀 — ✅**：upgrade 4 表全经 `prefix()`、FK 约束名单一来源、downgrade 依赖逆序 + b1 教训注释；f9b7f0a9..HEAD 迁移零 diff。**C4 url_map — ✅**：40 条路径、10 新接口在场、`/users/me` 不被吞。**C5 隔离三件套 — ✅**：scoped_query + 本人过滤；三域 Redis offset 分库，`test_redis_db_offsets_pinned` 随 579 绿。**C6 存量微改最小化 — ✅**：16 文件逐一归属交付物；f9b7f0a9..HEAD 增量恰 3 文件且均在交付物与 G1 修复面内。**C7 配置纪律 — ✅**：四配置仅 config.py 读取；本轮 diff 零触碰。**C8 范围与契约纪律 — ✅**：`docs/api/`、`pyproject.toml`、`uv.lock` 相对 main 零改动；工作区干净。

### D. 主 agent 委托专项

**D1 AC-10 暂缓项维持评估 — 维持**：双保险两道防线各自钉死；交错用例族已两次证明判别力；全局 conftest 并行改造代价仍大于收益，int3 真机冒烟为权威验证点。BE-S1/BE-S2 修复均不触及该评估前提。

**D2 桩与真实依赖一致性 — ✅ 通过**：FakeRedis set(nx, ex) 与 redis-py 同构；fake_redis autouse 对全部消费方生效（R3 Probe 实证维持）；BE-S2 新用例走 wired_events 真实接线 + fake_mongo 桩，无新偏差面。

### 范围核验（f9b7f0a9..HEAD 禁改清单）— ✅ 全部未触碰

`git diff f9b7f0a9..HEAD --name-only` 恰 3 文件。逐项核对：**BE-S3**（review_service 的 KEYS）零 diff；**BE-S4**（pay_intent 的 IntegrityError 捕获）零触碰；**docs/api/** 零 diff；**model.py** 零 diff；**迁移**零 diff；**order_timeout_sweeper / user_service / product_service** 零 diff；**test_review_service.py 的 `_ = 0` 占位**零 diff（原样维持）。

---

## 四、结论

- **阻断 0 项。** BE-S1/BE-S2 两提交逐行复核通过：pay-intent message 与契约 L2837 逐字一致（含状态前缀模板形态，pay-status 另一条 message 未改串）、测试断言收紧为逐字 `==` 且用例语义完整、旧文案零残留；新用例走五步真实链路、双断言钉死「评价零画像行为」，判别力经变异测试实证（注入 record_purchase → 恰翻红于零流水断言 → 恢复后 8 passed → git 干净）。
- **本轮新建议 0 项。** 登记 1 条观察（非建议、按任务指示）：契约 L2837 example 的「重复」措辞在 cancelled/closed 首次发起支付场景下语义不精确——G1 已拍板「以契约 example 逐字对齐优先」，该措辞差属契约 example 自身问题，留待后续契约修订时与 BE-S4 一并考虑。
- **遗留建议 2 项（G1 已拍板留观察，非待修项）**：S-3（KEYS，触发条件已登记）、S-4（归后续契约修订）。原 S-1 经 4a7d6362 修复关闭、原 S-2 经 6d8d0599 修复关闭。
- **零阻断维持，23 条清单换审全量重跑全部独立回执通过**：ruff 零错 · pytest 579 全绿 · url_map 40 路径实证 · 契约零私改 · 范围恰 3 文件且禁区零触碰 · B-1/B-2 修复面零回退 · 工作区干净。**b3be 端维持零阻断状态，G1 建议修复通过复审，可随批并入 `integration/b3-order`。**
