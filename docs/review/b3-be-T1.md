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
