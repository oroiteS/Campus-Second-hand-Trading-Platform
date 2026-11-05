# b5be 任务级审查报告（T2 第一轮 · 第 12 步 v2.3）

- 审查对象：`.worktree/b5be`，分支 `feat/be/b5-admin-core` @ `2942c9d7`（工作树干净）
- 审查范围：增量 `6e2c2298..2942c9d7`，共 9 提交 / 34 文件（全部 `campus_backend/`）；基线 = T1 第一轮（实施顺序 1–9+11+会话四态，已过 T1 审查 + P1–P5 修复 + R2 复审）
- 审查代理：T2 第一轮独立实例，未参与开发；只读审查（仅本报告文件落盘提交），未改动被审分支任何其他文件，未 reset/clean，真实 MySQL/Redis 仅只读核验零残留
- 对照依据：`docs/plan/backend/05-管理模块.md`（v2.3 A/B/C 节 + §链.8/R7 + §6 白名单 + 验收标准）、`docs/api/openapi.yaml` 0.6.0（OrderSummary/OrderDetail/OrderProductSnapshot/OrderReview/OrderActor/PublicReviewItem/viewer_role/expected_price/fresh/order-covers 全部逐字段对照）、`docs/plan/05-订单快照与隐私设计.md`、`docs/plan/05-管理域.md` §3.10/R7、`docs/review/b5-be-T1.md`（第一轮凭据与遗留，未重复审查）

---

## 结论

**不通过（2 阻断 / 3 建议 / 2 备注）。须修复 2 项阻断并复验后方可进入下一轮。**

- 复跑全绿：ruff 全仓零报错；pytest **1039 passed / 0 failed / 0 skipped**（268.6s，`TMPDIR=/tmp` 直调 `.venv/bin/python`）；`b5be-` 前缀 18 表在位；`b5_migration_precheck.py` exit 0（PYTHONPATH=. 前提）；url_map 封面 GET/HEAD 在位 + admin 13 path/15 op 不变
- 分账守约：`chat_ws.py`/`common/socketio.py` 零改动（第 10 步 WS 无混入）；`docs/api`、`docs/review`、`campus_frontend`、两处 `pyproject.toml`、`scripts/`、E1 三件全部零改动；34 文件逐一对白名单①全过；未装包
- 但 **v2.3 A 节有两处规格项未实施**（A.5 三态「新上传写 unused」、A.7 标题文字安全整组），且开发上报 6 项均未覆盖此二项——属**未声明的规格缺口**，非分账内挂账；另发现 1 处 uk 重试路径潜在 NameError 及其覆盖测试空转

---

## A. 任务级清单（逐条回执）

### A.1 订单列表按成员读取 — ✅

- `list_orders` 按 `buyer_id/seller_id` 成员过滤、**显式直查绕过 `scoped_query`**（`order_service.py:746-747`，注释声明 R8/be-6 意图）；grep 全文件零 `scoped_query`、列表链路零 `school_id` 注入 ✅
- query 仍 `bought|sold`（非法值 9001，:737-743）；管理员入口 9003（:735）✅
- 本人 active+approved+student 由 `@verified_required` + 汇合点（status 先 tv 后，T1 已审）承担 ✅
- 迁校后 bought/sold 可见、非参与者详情 404/9002 用例在位（`test_order_projection.py:91-116`，买方置 `school_id=None` 模拟迁校）✅

### A.2 投影精确性 — ✅

- `summary_payload` 精确七键 `id/order_no/status/amount/created_at/viewer_role/product`（`order_service.py:689-697`）；`detail_payload` 加且仅加 `deal_place/buyer_remark/pay_deadline/timeline/payment/review`（:705-718）——与 openapi 8246-8330 `additionalProperties: false` 逐字段全等 ✅
- `viewer_role` 仅为本人角色（:695，由调用方保证 viewer 是参与者）✅；**零对端稳定 ID/身份/主页/商品链接**：投影四函数逐字段核验无 `buyer/seller/product_id` 键，旧 `Order.to_summary_dict/to_detail_dict` 已移除（`model.py:676-678` 注释）✅
- `product` 仅 `snapshot_state/title/condition/cover`（:648-664）；available 三者非空 + `{url}`（URL 形态符合契约 `^/api/images/order-covers/[0-9]+$`）；旧单 unavailable 三者 null 不回填 ✅
- 流水投影固定 `operator.label=操作方不可确定`、`note=订单状态已更新`，原始 note 仅留库（`model.py:737-750` to_dict）✅
- OrderReview 七键、reviewer 恒 `{"label":"买家"}`、product_title 仅取订单快照（:667-682；评价创建共用，`review_service.py:222-230`）✅
- 精确键集测试钉死（`test_order_projection.py:69/118/152`；`test_review_service.py` 适配为 `set(item)==七键` 且断言增强）✅

### A.3 快照写入与结果未知 — ✅（1 项建议见 F3）

- 下单事务内同版本保存标题/成色/首图原始字节：商品行锁内当前读（`populate_existing`）→ `snapshot_title/snapshot_condition` 取 `locked_product`（:449-451）；**EXIF 字节级断言在位**（`test_order_snapshot.py:111` 副本与源逐字节全等）✅
- 路径 `order_cover/YYYY-MM/<16hex 随机键>/<sha256>.<ext>`（:401-404 + 正则断言 :100-105；与设计 §5/模型 docstring 的**下划线**一致，见上报判定 1）✅
- 独占临时写（`write_temp_exclusive` O_EXCL）+ MIME/魔数/长度/hash 核验（:408-421）→ `exclusive_write`（O_CREAT|O_EXCL）不可覆盖终建（:428）；`FileExistsError` 时读回核验同哈希才复用（:430-434）✅
- 源缺失/损坏/图集空/写盘失败 → rollback + `503/9004`「商品图片暂不可用，请稍后重试」零写零文件（测试 :149-204 `_assert_zero_writes` 含零临时文件）✅
- 结果未知语义：模块 docstring :22-26 与设计逐条对齐（不自动重发/保留可能被引用文件/提交中 2013 不作未提交证明）✅；「uk 冲突清理独占终建重试」声明与实现不符 + 覆盖测试空转 → 见 F3【建议】
- ⚠️ 备注：快照标题取 `product.title`，而发布链路将 strip 后值入库（见 A.7/F2）——「API→商品→订单快照原文往返」实际不成立；`test_order_snapshot.py:92` 的「原样保存（不 strip）」断言因 `product_factory` 绕过 service 校验直插而失真，不构成该验收面的证据

### A.4 封面路由 — ✅

- `GET/HEAD /api/images/order-covers/{order_id}`（`routes/images.py:32-47`）；`login_required_img` Bearer 优先、无效头不回退 Cookie（既有实现 + `test_order_cover_route.py:84` 用例）✅
- 授权链顺序逐级核验（`image_service.py:142-168`）：非 student（含管理员）404 → 本人未 approved `403/1004` → 缺单/非成员统一 404/9002 → 封面引用缺失 404（旧单不回填）→ 规范路径别名/越界 404 → 文件缺失 404+告警 → sha256 篡改 404+告警 ✅（被撤销对端状态不参与判定，:147 仅成员判定）
- `conditional=False` + 显式移除 `ETag/Last-Modified/Accept-Ranges`（:44-46）；Range/条件头鉴权后忽略（测试 :261/:270，无 206/304/validator）✅
- 成功/错误统一 `private, no-store` + `nosniff`（蓝图 `after_request` :50-56 覆盖错误 handler 输出，测试 :64-65/:250-251）✅；HEAD 同状态同头无体（测试 :244/:253）✅
- banned `403/2006`、匿名 401、登出/黑名单经 T1 权威层保持 ✅

### A.5 五类图片授权 — ❌（1 项阻断见 F1）

- `product`：owner-unused 预览须 approved（`image_service.py:72-75`）；关联商品逐个 `_assert_visible`（按请求者学校/状态/角色独立校验）取并集（:80-91）；sold 后 404（`_assert_visible` sold/deleted 一律 404，`product_service.py:269-271`；`test_image_policy.py:130` 用例）；管理员保留跨校（:70-71）✅
- `avatar`：本人含未认证可读、他人同校作用域（:55-67）；`student_card`：本人或管理员不扩大（:50-52）；`image_message`：复用 `derive_conversation_state` 四态——pending/verified 可读、suspended/invalidated 不可读、多会话并集（:94-114 + `conversation_service.py:302-320`；测试 :266-298 全四态）✅
- unknown purpose 拒绝（:116）✅；读取并集不授写权 ✅
- **「新上传写 unused」未实施 → F1【阻断】**：真实上传全部落 `unknown`，owner 对新上传 product/image_message 图在绑定前 GET 404
- preview_state 三态绑定：unused/unknown→consumed 事务内置位（`product_service.py:189-196` create/edit 两处 + `conversation_service.py:780-782`）；失败随事务回滚、解绑不回退（纯 ORM 赋值无独立 commit）；unknown 无可读关联不授独立预览（unused 分支不含 unknown）✅——但三态的「新上传 unused」半边缺失使独立预览能力整体不可达（F1）

### A.6 商品详情与主页 — ✅

- `_assert_visible` 所有状态（含 trading/off_sale）**先验本校再判状态/角色**（`product_service.py:269-293`，管理员例外不变）；缓存命中前经 `_get_visible_product` 鉴权（:298-303 + :379）✅
- 主页评价投影仅 `rating/content/created_at/reviewer` 四键、reviewer 恒字符串「买家」、零标识符/标题/头像/链接（`review_service.py:303-311`）；`(created_at,id)` 降序稳定排序不输出 id（:296-298）；分页 20/上限 100（`pagination.py` 既有）；旧 `review:user:{id}:page:{n}` ReviewItem 键停读不迁移（v2 键版本隔离 :51-63 + `test_public_reviews.py:142`）；`private, no-store`（`routes/users.py:87-93`）；聚合 stats 缓存保留（`test_public_reviews.py:162`）✅
- 主页/评价经 `@verified_required` + `_visible_user_or_404`（本人/同校/管理员跨校例外），未加目标 approved 门槛（`user_service.py:126-133/185-198`）✅

### A.7 文字安全 — ❌（阻断见 F2）

- 去空白判空使用 Python `str.strip()` 默认集合——恰为任务卡固定空白集合（U+0009–000D/001C–001F/0020/0085/00A0/1680/2000–200A/2028/2029/202F/205F/3000；U+FEFF 不在集合）✅（集合本身正确）
- 但**长度校验按 strip 后字符串**（`product_service.py:158-159` `len(title.strip()) <= 50`）而非原文码点数；**入库值 strip**（:171 `"title": title.strip()`）违反「原样保存/不将去空白后的值存库」；**无孤立代理等不可编码 Unicode 的 422/9001 防护**（全仓 grep 零 surrogate/encode 校验，MySQL 写入将 500）——整组 v2.3 A.7 规则未实施，具名证据「标题跨端字符边界」零覆盖 → F2【阻断】

### A.8 旧单迁移回退 — ✅

- 旧单 unavailable/null 实测：`test_order_projection.py:178-218`（legacy 单投影三 null + 不回填）+ `test_snapshot_migration.py`（迁移后旧单三列 null、downgrade 保护、中断重跑不重置 available）✅

---

## B. 价格与 fresh

### B.9 expected_price — ✅

- 路由局部 raw body 保真：`json.loads(parse_float=Decimal, parse_constant=哨兵)`（`routes/orders.py:43-49`），**不经默认 float**；语法错/非对象沿 body 错优先（:50-53 + 测试 `test_order_snapshot.py:298-309`）✅
- `1.000`/`1.23e0`/`199.000` 词法尾零/指数放行（as_tuple 整数倍判断不受上下文精度影响，`order_service.py:163-180` + raw body 测试 :254-278）；`1.0000000000000001`/`0.0100000000000000001` 数学非倍数拒绝（**raw body 字节直接构造**，`test_expected_price.py:50-51`）✅
- string/bool/null/容器/NaN/Infinity/极端指数（±e999999）/万位 token 安全失败不 500 不写入（:126-158）✅
- 错误前序：本人准入（装饰器）→ product_id 类型 → 资源 404/3001/自购 9003 → 锁 → 字段 422 → 比价；「无商品+缺价 404」「自购+缺价 9003」「off_sale+缺价 3001」组合用例钉死资源先于字段（`test_expected_price.py:175-204`）✅
- 锁内比价不等仅创建入口 `409/9003`「商品价格已变化，请刷新后重新确认」逐字、data=null、零写零文件零事件（`test_order_snapshot.py:207-230`）✅；1213/1205 →「系统繁忙，请稍后重试」不误判变价（分岔测试 `test_expected_price.py:206+` + `test_app_errors.py`）✅

### B.10 fresh — ✅

- 缺省/单个小写 false 保留 Redis 缓存行为（`product_service.py:388-392`）；true 独立新会话 + 非 SQLite 显式 `READ COMMITTED`（SQLite 跳过已在 docstring :447-453 注明，移交 int5）+ `FOR UPDATE`/`populate_existing` 同版本复核学校/状态/价格/可见性（:455-466）→ 同行锁内原子 `view_count+1` 并回读（:468-474）→ commit 前物化（:476-479）→ commit 后按原签名 `PRODUCT_VIEWED(viewer.id, product)`（:485，detach 兼容实测 `test_fresh.py:174`）✅
- 空/大小写/1/0/重复（含同值）→ `422/9001` 文案逐字「fresh 须为 true 或 false 且只能出现一次」（`_FRESH_FIELD_ERROR` 与契约 1762 行逐字一致；`getlist` 保留重复/空值，`routes/products.py:81`）且**在本人及目标可见性检查后**（:379-381 + `test_fresh.py:68/81`）✅
- 含任意 fresh 成功/错误均 `private, no-store`（蓝图 after_request :86-93）；无 304/条件头忽略（`test_fresh.py:220`）✅；权限/参数失败不计数不发事件（:196）✅

---

## C. 文件协调与守卫

### C.11 C 节文件协调 — ✅

- 规范路径：拒绝 `..`/绝对路径/逐级符号链接（`file_coordination.py:52-69`，lstat）；`read_exclusive_source` 拒绝硬链接别名（nlink>1）与超限（:129-144）；测试 :19-46 ✅
- 注册表：短锁原子创建、运行中不移除不替换（:72-80）；多路径 `locked_paths` 排序获取、逆序释放、异常释放（:83-101 + 测试 :59-99）——排序为 str 码点序，UTF-8 码点序与字节序全同且实际路径全 ASCII，合规 ✅；集合变化场景由调用方按尝试整体重入（uk 重试即重新进入 `locked_paths`）✅
- 同哈希复用前字节一致核验（`uploads.py:_save_exclusive` :67-82 + `order_service.py:430-434`）✅；独占写 `O_CREAT|O_EXCL` 绝不截断覆盖（:114-126 + 测试 :101）✅
- flock 单实例守卫挂 `app.extensions["single_instance_lock"]`、TESTING 由 factory 跳过、真实子进程互斥移交 int5（`app.py:61-71` + docstring 声明）——与上报判定 6 一致，**移交面如实** ✅；P2 同进程 lease 复用未实现（`SingleInstanceLease` 无脚本复用/校验接口）——与白名单「提供 P2 lease」文字有差，属 P2 挂账面（见 F5）

### C.12 锁序重排（最高权重之二）— ✅

- create：Redis 锁（commit 后 finally 释放）→ 双方用户 id 升序逐主键 FOR UPDATE（:332-337 `sorted({buyer_id, seller_id})`）→ 商品行 + `populate_existing` 当前读复核（:513-515）→ 图集 ProductImage(sort 0)→Image 行锁（:340-355）→「源+目标」字节序文件锁（:407）→ 同事务写快照三列+OrderCover+首流水+trading 条件更新（:438-465）——对照设计 §7 写路径表逐级一致，无倒序 ✅
- 五入口共用 `_locked_order_for_action`：无锁防探测提示 → 用户升序 → 商品 → 订单行锁 + 锁后复核成员/本人（1004 先序）→ 对端（9003 固定文案）（:799-849）✅
- `_close_single`：卖家用户 → 商品 → 订单（:1036-1043），不检查买家准入；回架分叉四分支：非 trading 保持 / forced_off → off_sale（处置维持）/ approved 同校 → on_sale / 否则 off_sale（:1056-1077）= R7 规则 3 逐条 ✅（`test_order_projection.py:413-443` 三分支用例）
- SQLite FOR UPDATE no-op 语义由 populate_existing + 锁后复核承担的声明逐处注明（:320-322/:815-817），真实 MySQL 移交 int5 如实 ✅

### C.13 9003 文案与分岔 — ✅

- 五入口全部 `409/9003`「订单当前不可操作，请稍后刷新重试」逐字（`order_service.py:92` 常量；管理员/状态冲突/未发起支付/对端禁写/1213/1205 endpoint 分流全覆盖——`test_order_projection.py:261/288/312` + `test_app_errors.py:69-147`）✅
- 创建变价独立文案与五入口互不污染（分岔测试 `test_expected_price.py:206+`）✅

---

## D. 回归与分账

### D.14 存量适配未弱化 — ✅

- pytest **1039 = 基线（T1 后 R2 复审 893）+ 本轮 146**（总数 1039 独立复跑吻合；基线拆分取自开发上报口径，T1 报告终值 887 + T1 后 P 修复增量一致，未单独重建基线复跑——如实标注）✅
- B-1/B-2 双会话交错用例按新机制适配：`db` 替身补 `select=real_db.select`（`test_order_service.py:397-434` diff），恰一次推进（1 条 paid 流水/1 次 emit/幂等载荷全等，:855-936）与败者 9003（:938+）语义断言完整保留 ✅
- 其余存量适配均为 expected_price 显式传价/夹具真实 PNG 字节/UPLOAD_DIR 用例级隔离（`conftest.py` diff），零断言删除（`test_user_profile/test_system/test_behavior_purchase/test_order_timeout_sweeper/test_product_visibility` diff grep 零移除 assert）✅
- can_write/四态（第一轮）零回归：全量 1039 绿含四态/门控/握手存量模块 ✅

### D.15 分账 — ✅

- `chat_ws.py`、`common/socketio.py` 增量零改动（git diff 空）✅；事件层/握手链/逐 SID 门控零触碰
- order_service 五入口外 b3 既有行为回归：严格前置不补建（:396-412）、幂等复访（:416-458）、3001 条件更新兜底（:267）、超时单单独立事务（sweeper 用例）均保留 ✅
- 第 12 步挂账清空：`test_admin_routes.py:120 _PENDING_STEP12=set()` + 封面路由注册断言（:166+）；b5be2 三 path 挂账保持（:121 + :155-163「契约在场、实现未挂」）✅

### D.16 白名单与边界 — ✅

- 34 文件逐一对 §6 ①：src 15（app/model/uploads/file_coordination[新]/routes 4/services 7/新增 tests 不限）+ tests 19——全部在白名单①（`src/services/upload_service.py`、`image_service.py`、`routes/users.py`、`routes/images.py`、`routes/products.py`、`routes/orders.py`、`common/uploads.py`、`common/file_coordination.py`、`src/app.py`、`src/model.py` + services/routes/tests 受控集合）✅
- `docs/api`、`docs/review`、`campus_frontend`、两处 `pyproject.toml`、`scripts/`、E1 三件（`b5_ws_gate_proto.py`/`b5-门控原型.md`/`b5-be-E1.md`）零改动 ✅；未装包（依赖零改动）✅
- ⚠️ 具名偏差：具名矩阵 `tests/test_order_price_raw_http.py`（新）实际落为 `tests/test_expected_price.py`——内容覆盖到位，仅文件名与具名不符（备注 R2）

---

## 上报 6 项独立判定（不轻信）

1. **order_cover 下划线 vs 连字符 — ✅ 实现正确**：任务卡 v2.3 A.3（「`UPLOAD_DIR/order_cover/YYYY-MM/…`」）、设计 §5（:141）、模型 docstring（`model.py:1070-1072`）三处均为**下划线**；实测产物目录与正则断言一致。连字符系派发笔误，复核通过。
2. **`scripts/b5_audit_conversations.py` 未建 — ⚠️ 属实；归属建议不当**：脚本属 R8 裁定 1/2 + R9/be-6 + P2 验收项（受控离线审计 + 停服窗口 + lease），与第 10 步 WS（chat_ws 握手/逐 SID 门控）**无共同改造面**，「并入第 10 步 WS 轮」的归属建议不成立；应挂入「P2 恢复与脚本接缝」验收项（与 lease 复用、真实子进程互斥同窗交付）并在看板/交付说明显式登记跨轮缺口。登记为 F5。
3. **pay_status 推进机制变化 — ✅ 语义保持**：B-1/B-2 双会话交错用例适配后恰一次推进/败者 9003 均成立（见 D.14）；「订单行锁 + populate_existing 当前读复核」承接原条件更新抢权，SQLite no-op 由复核承担、真实 MySQL 移交 int5 的声明与任务卡口径一致。
4. **OperationalError handler — ✅ 实现正确；⚠️ 行为声明不准确**：仅 1213/1205 → rollback + 按 endpoint 五入口固定文案/系统忙 409/9003，1062/2013 在 handler 内**直接构造** 500/9005 envelope（不误映射、不 rollback），测试钉死（`test_app_errors.py:152-160`）。但 docstring「Flask errorhandler 内重新 raise 不会再被其他 handler 采集」经本审查以 Flask 3.1.3 最小应用**实证为假**：handler 内 re-raise 会被 wsgi_app 兜底采集并落入已注册 `Exception` handler（实测返回 500 + Exception handler body）。实现未依赖该声明（直接构造，结果确定），无需改码；建议修正注解防止后人依错误理由引入 re-raise 逻辑（F4）。
5. **profile-review 主体提前随 order-projection 提交 — ✅ 粒度微偏、功能面完整**：PublicReviewItem 四键零标识符/v2 键停读/no-store/聚合缓存保留/分页上限全部在位并有 5 项专项测试（`test_public_reviews.py`）+ 收尾提交 `62c77102`；仅提交粒度与实施顺序建议分步不完全一致，无功能缺失。
6. **单实例守卫 TESTING 跳过与 P2 移交 — ✅ 如实**：factory `if not TESTING` 跳过 + docstring 显式声明「真实子进程互斥验证移交 int5」；C 节要求的「应用持锁时脚本拒绝/脚本持锁时应用拒绝」等实测属 P2 受控脚本范围（脚本未建，见 F5）；P2 同进程 lease 未实现已如实声明（`SingleInstanceLease` docstring「本模块不承载」）。移交面声明与 C 节差异**如实**。

---

## 新问题（分级）

### 阻断

**F1【阻断 · A.5/A.6 三态】新上传图片未写 `preview_state="unused"`，真实上传路径独立预览能力全失**

- `common/uploads.py` `validate_and_save` 返回的 `Image` 不设 `preview_state`；模型默认 `"unknown"`（`model.py:226`，迁移 server_default 同——该默认值正确服务于**存量行**，但被直接用作**新上传**值）；三个上传调用方（`upload_service.py:44`、`user_service.py:109`、`certification_service.py:105`）均不补写。全仓 grep：src 下**无任何位置写 `"unused"`**。
- 后果（规格违反 + 用户可见回归）：product 新上传未绑定图 owner 本人 GET → `unused` 分支（`image_service.py:72`）不命中 → 关联查询为空 → **404**；image_message 未发送新图 owner 预览同因（:95）→ 404。设计 §6 明文「新上传写 unused；旧数据写 unknown」；「本人发布/编辑预览可用」「待发送图片仅上传者预览」两条能力在真实上传链路不可达（仅测试里手工构造的 unused 行可达）。avatar/student_card 不受影响（按 owner/管理员读，不看 preview_state）；绑定不受影响（绑定资格不检查 preview_state，unknown→consumed 允许）。
- 测试缺口掩盖缺陷：`test_image_policy.py:39 _image(..., preview_state="unused")` 直接构造行；`test_images.py`/`test_upload_chat_image.py` 全部只断言上传响应 URL 字符串，**无一条「真实上传→owner GET」用例**。
- 修复方向：`validate_and_save` 或三个调用方补写 `preview_state="unused"` + 补「上传→owner 预览 200/他人 404」真实链路用例；修复后三态矩阵（unused 预览/consumed 关联读/unknown 不授预览）才完整成立。

**F2【阻断 · A.7/验收标准「标题空白与编码」】商品标题 v2.3 文字安全整组未实施**

- 三处规格偏离（`product_service.py:156-171`）：①长度按 `len(title.strip())` 而非原文 Unicode 码点数（「50/51 含前后空格」边界失效：51 码点含尾部空格会被放行）；②入库/返回/向量模板/订单快照均为 **strip 后值**（:171 返回 `"title": title.strip()`；`order_service.py:450` 快照取该值）——违反「原样保存」「不将去空白后的值存库」，「API→商品→订单快照原文往返」验收不成立；③无「无效/不可编码 Unicode（含孤立代理码点）→ 422/9001 零写」防护（全仓无 surrogate/编码校验，MySQL utf8mb4 写入报错将 500/9005）。
- 具名证据「标题跨端字符边界」（任务卡 v2.3 具名测试节，验收标准明列「标题空白与编码」为本轮任务级条目）零实现零测试；开发上报 6 项未声明该缺口（非挂账，属漏做）。
- 既有测试不构成覆盖：`test_products.py:156` 仅 `"x"*51` 基础负例（b2 遗留）；`test_order_snapshot.py:92` 的「原样保存（不 strip）」断言因 `product_factory` 绕过 service 校验直插 DB 而**失真**（见 A.3 备注）。
- 修复方向：`_validate_product_payload` 按原文码点判长（1≤len(title)≤50）+ 判空用固定空白集合 strip 结果、库存原文 + 补不可编码 Unicode 422/9001 防护与 50/51（含空白）/纯空白/非 BMP/组合字符/原文往返具名用例。

### 建议

**F3【建议 · A.3】uk 重试分支 NameError + 覆盖测试空转**

- `create()` 的 `except IntegrityError` 分支引用 `created_final_abs`（`order_service.py:559`），该变量由 `_copy_cover_and_write_order` **返回时**才绑定；真实 `order_no` uk 冲突必然在 helper 内 `flush`（:454）/autoflush 处抛出 → 赋值未发生 → **NameError** → 500/9005，声明的「清理本次独占终建 + 重试」（docstring :489-490）不可达，且孤儿终建文件无人清理。uk 冲突仅 commit 处才可能进入该分支且变量已绑定——该分支要么不可达、要么 NameError，「清理独占终建重试」实际两种路径都无法成立。注：flush 处 IntegrityError 未捕获在 b3 基线即如此（基线仅捕 commit），触发概率≈同秒+6hex 同串（~1/16M/次），故计建议级；但 v2.3 docstring 与测试均声称该行为存在。
- 覆盖测试 `TestUkRetryCleanup.test_order_no_conflict_cleans_then_retries`（`test_order_snapshot.py:312-341`）**无判别力**：monkeypatch 首次返回 `"ORD"+"9"*20` 与任何既有行不冲突（未预插冲突行），本审查插桩实测——helper 仅调用 1 次、`IntegrityError` 0 次、重试 0 次（`copy#1 OK`），用例在「零冲突普通创建」下即全绿。该具名验收面实际未被验证。
- 修复方向：`created_final_abs` 先置 None 再 try；测试改为预插同 `order_no` 行（或注入 flush 处 IntegrityError）使首试真实撞 uk，并断言清理+重试两分支。

**F4【建议 · 注解】OperationalError handler 的 Flask 行为声明不准确**

- docstring `app.py:157-159`「Flask errorhandler 内重新 raise 不会再被其他 handler 采集」——本审查以 Flask 3.1.3 最小应用实证：re-raise 会被 `wsgi_app` 兜底采集并落入已注册 `@errorhandler(Exception)`。实现（handler 内直接构造 9005）不依赖该声明、行为正确且有测试；仅注解需修正，防止后续维护者依错误理由引入 re-raise 依赖。

**F5【建议 · 挂账登记】`b5_audit_conversations.py` 与 P2 lease 的归属登记**

- 两者均属「P2 恢复与脚本接缝」验收项（脚本 + lease 复用/校验 + 真实子进程互斥实测），本轮未实施且开发已如实声明；但开发建议的「并入第 10 步 WS 轮」归属不当（见上报判定 2）。处置：在看板/交付说明按 P2 验收项显式挂账，勿并入 WS 分账。

### 备注（不计数）

- R1：具名矩阵要求 `tests/test_order_price_raw_http.py`，实际落为 `tests/test_expected_price.py`——内容（raw body 矩阵/前序组合/变价与系统忙分岔）覆盖到位，仅文件名偏差。
- R2：`test_app_errors` 的 2013 注入经 monkeypatch `db.session.execute` 实现，「提交中 2013」为模拟面；真实提交中断移交 int5 与 docstring 声明一致，无虚勾。

---

## 独立复跑结果表

| # | 项目 | 命令/方式 | 结果 |
| --- | --- | --- | --- |
| 1 | ruff 全仓 | `.venv/bin/ruff check .` | **All checks passed** ✅ |
| 2 | pytest 全量 | `TMPDIR=/tmp .venv/bin/python -m pytest -q --basetemp=/tmp/wc-be-t2` | **1039 passed / 0 failed / 0 skipped**（268.6s）✅ |
| 3 | 18 表清单 | 只读 inspect 隔离 MySQL（`b5be-` 前缀库） | 17 业务表 + `b5be-alembic_version` = **18**（含 order_covers/admin_logs/快照三列/preview_state）✅ |
| 4 | 迁移预检 | `PYTHONPATH=. .venv/bin/python scripts/b5_migration_precheck.py` | 「降级预检：通过（墓碑/pending/available 全零）」**exit 0** ✅（注：不带 PYTHONPATH 直接调 `python scripts/…` 因 `src` 不在 sys.path 报 ModuleNotFoundError，脚本运行方式依赖调用方 cwd/PYTHONPATH，与 T1 同） |
| 5 | url_map | create_app 实测 | `/api/images/order-covers/<int:order_id>` GET+HEAD 在位 ✅；admin **13 distinct path / 15 op** 不变 ✅；契约断言测试实装（`test_admin_routes.py:111-170`，`_PENDING_STEP12=set()`）✅ |
| 6 | 封面文件结构 | 读测试断言 + 实测产物 | `order_cover/YYYY-MM/<16hex>/<sha256>.<ext>` 正则钉死（`test_order_snapshot.py:100-105`）+ 字节级全等（:111）+ 独占终建/O_EXCL 拒覆盖/同哈希复用（`test_file_coordination.py:101-167`）✅ |
| 7 | 附加实证 A | uk 测试插桩（pytest hook 计数） | `TestUkRetryCleanup`：helper 1 次调用 / 0 IntegrityError / 0 重试——**零冲突普通创建即绿，测试空转**（F3 证据） |
| 8 | 附加实证 B | Flask 3.1.3 最小应用 | errorhandler 内 re-raise → 被 `Exception` handler 兜底采集（500）——docstring 声明为假（F4 证据） |
| 9 | 隔离核验 | 本审查全部 MySQL/Redis 操作 | 仅只读（inspect/precheck 计数）；pytest 走 SQLite tmp + fake redis；**零残留** ✅ |

---

## 复核声明

- 无法验证项显式标注：真实 MySQL 行锁/RR 双连接交错、READ COMMITTED 隔离、flock 真实子进程互斥、提交中断注入、MySQL utf8mb4 不可编码写入、浏览器/SW/代理缓存面——均按开发声明与任务卡口径移交 int5/P2/前端配对，本审查仅核验声明一致性，不视为已验证。
- 「1039 = 893 + 146」的基线拆分取自开发上报，本审查独立复跑仅确认 HEAD 全量 1039/0/0 与 T1 终值 887 的衔接合理，未重建基线提交点复跑。
- 本报告为唯一落盘变更；未改动被审分支任何代码/文档/配置；未安装任何包。
