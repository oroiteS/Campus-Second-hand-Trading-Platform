# b5be 任务级审查报告（T1 第一轮）

- 审查对象：`.worktree/b5be`，分支 `feat/be/b5-admin-core` @ `efed0981`（工作树干净）
- 审查范围：基线 `f45ec51d`（E1 终审完成点）→ `efed0981`，共 14 提交（13 开发 + 1 ruff exclude 配置）
- 审查代理：T1 第一轮独立实例，未参与开发；只读审查（报告文件除外），未改动被审分支任何其他文件
- 对照依据：`docs/plan/backend/05-管理模块.md`（v2.3 全文含 §6 白名单与审查重点 14 条）、`docs/plan/05-管理域.md`（R7/R8/R9/裁定 1–4/§3.9）、冻结契约 `docs/api/openapi.yaml` 0.6.0 @ `164a60e4`、`docs/review/b5-be-E1.md` + `docs/review/b5-门控原型.md`
- 开发范围声明核验：实施顺序 1–9 + 11 + 会话 REST 四态服务层；第 10 步 WS 与第 12 步订单快照未实施——**分账边界守约，未发现偷越**（见 C 节）

---

## 结论

**通过（0 阻断 / 5 建议）。**

- 复跑全绿：ruff 全仓零报错；pytest **887 passed / 0 failed / 0 skipped**（基线 736 + 新增 151 = 887，与上报一致；435s）
- 迁移实测：`b5be-` 前缀 18 表（17 业务 + 1 alembic_version）与代理清单一致；`b5_migration_precheck.py` 退出码 0；**空库三段重放（downgrade→upgrade）由本审查在隔离真实 MySQL 独立复现**（18→16→18 表、FK 无悬挂、head 回到 `d5f1a2b3c4e5`）
- E1 三件零改动（`docs/api/**`、`docs/review/b5-be-E1.md`、`docs/review/b5-门控原型.md`、`scripts/b5_ws_gate_proto.py` 本轮 diff 均为空）✅
- 5 条建议均不阻断本轮交付；建议 1/3/4/5 建议在 G1 前处置或在交付说明中如实挂账，建议 2 为一行注解修正可随下轮顺手清

---

## A. 任务级清单（逐条回执）

### A1 分层反模式 — ✅

- `src/routes/admin.py` 零 `db.session`、零 SQL（仅解析校验→调 service→`responses.success`，admin.py:38-87 辅助函数与 :93-261 视图逐个核验）✅
- service 层零 `jsonify/Response` 返回（全 services grep 为空）✅
- `db` 实例只在 `model.py`；`model.py` 零反向依赖（本轮新增 AdminLog/OrderCover/token_version 等均未引入项目内 import）✅
- 路由不堆单文件：管理域独立 `routes/admin.py` 蓝图，`router.py` 仅注册一行（:46-47）✅
- routes 不 import app（grep 为空）✅
- 散落 `os.getenv`：src 下仅 `config.py`（含本轮新增 `_env_migration_window`）与 `model.py:39 prefix()`（b1 既有例外、注释声明前提，非本轮新增）✅；**MIGRATION_WINDOW 读取落点 = config.py 唯一** ✅
- `.env` 不入 git（`git ls-files` 无）✅

### A2 契约一致性 — ✅

- **url_map 15 op / 13 path 与 0.6.0 逐条全等**：本审查独立解析契约 b5be 13 path（certifications 2、users 3、products 3、schools 2 op/1 path、categories 2 op/1 path、logs 1 = 15 op）与 `create_app()` 实测 url_map（13 distinct rule，schools/categories 各 2 method 合 1）逐一对照全等；且 `test_admin_routes.py::test_admin_paths_match_contract`（:123-152）已程序化钉死 `len(actual)==13` / `sum==15` / `actual==expected`，挂账面（order-covers + b5be2 三 path）以 `test_pending_paths_are_contract_registered_but_unimplemented`（:155-163）显式断言「契约在场、实现未挂」，不虚勾 ✅
- 响应体 `{code,message,data}`：`responses.success` 统一封装 ✅
- 分页默认 20 上限 100（`pagination.py:10-12` DEFAULT_PAGE_SIZE=20 / MAX_PAGE_SIZE=100）✅
- 错误码矩阵（1005/9001/9002/9003/6001 注释/1003/2006/1004）与契约 §2/admin 段抽查一致；`errors.py` 仅 60xx 段注释行更新（「6001 归 b5be2、本卡零新码」），未注册任何 errorhandler ✅
- **pending 写拒绝 409/9003 文案逐字**：`conversation_service.py:280 PENDING_WRITE_MESSAGE = "会话当前不可操作，请稍后刷新重试"` 与契约 4212 行 example 逐字一致 ✅
- 删除响应 `{"id":…, "deleted": true}` 与契约 `AdminDeletedResult`（required: id/deleted，:7374-7386）字段集全等，零契约外字段 ✅

### A3 隔离与安全 — ✅

- admin 路由 13 rule 全 `@admin_required`（admin.py 逐装饰器核验无遗漏）；越权用例：学生全端点 1005（test_admin_routes:32）、匿名 401 envelope（:42）✅
- C 端既有接口零误挂 admin 语义：`routes/conversations.py`、`routes/products.py` 等 C 端路由本轮零改动 ✅
- `AdminUserItem` 组装零 email/phone（user_service.py:201-216 逐字段核验）+ 用例钉死（test_admin_users:41 `test_items_contain_no_email_or_phone`）✅
- ORM 参数化（SQLAlchemy 表达式全程，无字符串拼 SQL）；keyword 字面匹配转义 `\`→`\\`、`%`→`\%`、`_`→`\_` + `escape="\\"`（user_service.py:190-197、product_service.py 同款）+ 字面用例（test_admin_users:120，`weird_name` 按字面命中、`litxuser1` 防 `%` 误匹配 decoy）✅
- 撤证非 student 404 / 非 approved 9003：user_service.py:348-357（含管理员自请求 404）+ 用例（test_admin_users:338/347）✅
- 封禁自操作 9003 先于 admin-404：校验链顺序（9001→404 不存在→409 自己→404 role!=student→409 重复，user_service.py:267-277）+ 链序测试（test_admin_users:147）✅

### A4 测试质量 — ✅

- 负向断言非恒真：抽查审核（9003/404/9001 具体断言）、封禁两码（403/2006、401/1003 元组断言）、墓碑（code/message/data 三元组全等断言，test_conversation_gating:198-204）均绑定具体 code/message ✅
- **敏感词变异测试恰红恰绿独立复核**：test_admin_products:443-470——基线（词表无「试试看」）normal → 变异一增词 pending_review（恰红）→ 变异二删「加微信」normal（恰绿）；断言双向有效，本审查逐行确认判别力 ✅；未命中路径零 diff 用例在位（:472 `test_miss_path_zero_diff_from_baseline`）✅
- 新增 151 用例：887 − 736 = 151，覆盖主路径与异常路径（审核校验链/双事务抢占、封禁两链、处置四分叉、迁移三态、四态短路、变异等）✅
- fake 桩不能证明面逐项标注（见上报项 5）✅

### A5 封禁双保险（审查重点 9，最高权重）— ✅（1 条建议见 P4）

- **权威层落点**：`_load_current_user()` 汇合点——缓存命中与查库两分支**汇合后、返回前**统一执行（common/auth.py:39-66），缓存早退逃逸已封；四装饰器 login/verified/admin/img 全部经 `verify_jwt_in_request()` → `_load_current_user()`（:75-142）✅
- **汇合点顺序 status(2006) 先、tv(1003) 后**：以「ban 后未登记令牌返回 2006 而非 1003」唯一判据核验——test_admin_users:231-250 链 B 用登录前签发令牌（tv 必然落后）断言 verified/login/img 三入口 `(403, 2006)`，返回非 1003，**顺序判据成立** ✅
- `token_in_blocklist_loader`（auth.py:174-187）本轮零改动，黑名单先行保持 ✅；链 A 断言已登记 jti → 401/1003（test_admin_users:210-228）✅
- tv 链：迁移列（token_version INTEGER NOT NULL DEFAULT 0，模型+迁移两处）→ ban 同事务自增（user_service.py:286 与 status 同 commit）→ JWT `tv` 声明（security.py issue_token additional_claims）→ unban 不回退（user_service.py:298 仅翻 status）→ **unban 后旧 token 401/1003 断言在位**（test_admin_users:286-305）✅；存量令牌无 tv（None≠0）被拒口径在 docstring 与用例（test_common_auth 直签桩适配）落地 ✅
- `ZRANGEBYSCORE(key, now, '+inf')` 方向（token_store.py:77）+ 方向钉死测试（test_token_store:75，过期成员不进黑名单）✅；TTL=ceil(剩余)≥1s（:48、:80）+ ceil 断言（30.2→31，test_token_store:66）✅
- `revoke_all` 在 `db.session.commit()` 之后（user_service.py:291）+ Redis 故障降级分支测试（fake_redis.fail 注入仍 ban 成功且请求 2006，test_admin_users:253-266；revoke_all 失败返回 0 不抛，test_token_store:84）✅
- 登记表单源：`common/socketio.py`/`chat_ws.py` 本轮零改动，无第二份注册表引入 ✅；`disconnect_user_sockets`/静默客户端断开属第 10 步，挂账显式（user_service.py:259 docstring「WS 主动断开属第 10 步 chat-ws，本轮未实施」）➖（分账内）
- 链 B admin 入口缺显式断言 → 见新问题 P4【建议】

### A6 审核与撤证锁序（审查重点 2/11）— ✅（1 条建议见 P5）

- **审核锁序（R7）**：标量提示（只取 user_id 不缓存实体，certification_service.py:225-230）→ 用户主键 FOR UPDATE（:238）→ 申请主键 FOR UPDATE（:239-242）→ 锁后复核归属与 pending（:243-247，败者 9003）✅
- **双事务交错**：approve×reject、reject×reject 双 session 用例（test_admin_certification:387/431）——败者 9003、申请与用户认证态一致、AdminLog 恰一条 ✅（真实 MySQL 交错已声明移交 int5）
- **approve 单事务三分支**：申请+用户态+known+last_approved+recalc+会话审计+日志同 commit（:281-312）；旧态（prev_history_state/prev_school_id）在覆写用户列**之前**捕获（:252-254），三分支判定不失真 ✅；三分支用例：never_approved 不动（:164）、同校保持（:177）、异校 invalidated（:205）、unknown 无证据标 pending（:230）、unknown→known（:256）✅
- **事务边界**：record_admin_log 纯 add 不 commit（admin_log_service.py:31-44）+ 事务内断言（log.id is None，test_admin_logs:29-44）；注入失败回滚专项仅学校域有（见 P5【建议】）
- **撤证锁序（R5/B3）**：卖家行 FOR UPDATE 当前读复核 approved（user_service.py:359-363，败者 9003 + 竞态用例 :390）→ 商品批量 FOR UPDATE（:366-374）→ on_sale→off_sale（trading 不动）→ unverified + school/campus 清空 + recalc(None,None) + last_approved/known 保留 + 日志同 commit ✅；forced_off/moderation_status 不动 ✅
- **restore 锁序**：卖家行→商品行 FOR UPDATE（product_service.py admin_takedown restore 分支）+ 活跃单锁定当前读四分叉（活跃单→trading / approved 同校→on_sale / 未认证异校→保持 off_sale / 卖家主动下架 off_sale 无 forced_off → 9003）✅

### A7 关多校区迁移事务（审查重点 10）— ✅（1 条建议见 P2）

- `merge_campus_id` 校验三态 9001：缺失（school_service.py:336-346）/ 非法（非 int、不属本校 :340-345）/ 不在提交集合（:347-349）✅
- 三表迁移（users/auth_applications/products sa_update）→ 删除其余校区 → multi_campus=false 单事务（:407-427）✅；迁移计数写日志 reason（:443-447）✅
- 注入 recalc 失败整体回滚：test_admin_schools_categories:329-354（学校名/展示名/日志全回滚、无半更新）✅
- 四认证态×NULL/非 NULL 重算矩阵：approved+有效校区后缀 / approved 历史 NULL 无后缀 / 其余三态仅昵称（含残留脏数据 :318-327）/ banned+approved 不剥后缀 / 异常关联（campus 不属本校）不拼接（_recalc_single_user :141-158）✅
- false→true 不回填（原 NULL 不自动填充，_recalc 只重算不写 campus_id）✅；改名联动（学校名/校区名触发 recalc_targets，:428-443）✅
- 仅重复停用且无其他变化才 9003（other_changes 判定 :367-374；学校/分类两处 + 用例 :396/:464）✅
- 新问题：`_apply_campus_set` 返回注解错误 → 见 P2【建议】

### A8 会话四态（审查重点 13）— ✅

- derive 按序短路（conversation_service.py:284-295）：invalidated 全禁 → suspended → pending → verified；**四态不合并单一布尔**（返回字符串态）✅
- 派生顺序用例逐级断言（test_conversation_gating:237-263：墓碑优先于 suspended+pending、suspended 优先于 pending）✅
- invalidated 列表为过滤（不返 404）：list_conversations join 过滤（:427-441）+ 墓碑不在列表用例 ✅
- suspended 对端 404/9002（check_membership_gated :322-325）+ 列表不返回/未读不计（join 过滤）用例 ✅；**被撤销方本人 1004 由守卫先拦不达 service**：routes/conversations.py `@verified_required` 未动（本轮零改动）+ 用例 test_revoked_user_hits_1004_at_route_guard（:151）✅
- pending 读放行（list_messages 经 gated 无 write ✅）写 9003（mark_read write=True :594-596；send_message WS 入口 :714-731 同口径）✅；REST `POST /conversations/{id}/read` 拒绝用例在位 ✅
- can_write 权威每次重算、pending=false：list_messages 两条路径（Redis 回放/直查）均输出 `state == "verified"`（:565、:576-577），保留全部分页字段 ✅
- 创建/撞唯一重查墓碑统一 404 体：主路径与 rollback 重查路径同一 `peer_not_found()`（:374-377、:391-392）+ 逐字断言 `{"code":9002,"message":"对方不存在或不可发起会话","data":null}`（test_conversation_gating:192-211）✅
- suspended→同校重认证恢复（:171-190，断言不写墓碑）/ 异校审核→invalidated（test_admin_certification:205）两条用例在位 ✅

### A9 MIGRATION_WINDOW（审查重点 + R9/be-5）— ✅

- 默认 0（未设置=0，config.py `_env_migration_window` :97-118）；仅接受字面 `"0"/"1"`（先剥离行内注释）；其余取值 `raise RuntimeError` 并回显原始值（:110-114）；**未复用 `_env_bool`**（独立函数，docstring 明示禁止复用理由）✅
- 用例：unset→0 / "0"/"1" 合法 / 非法值（yes/ture/on/2）fail-fast 且断言原始值回显 / **真实子进程启动失败**（test_snapshot_migration:298-333）✅
- `=1` 三处后台启动全跳过：app.py 三处 `if` 条件各自加 `not _migration_window`（vector worker / sweeper / run_startup_tasks，app.py:50-73）；用例以 start_worker 探针拦截断言 `calls == []`（判别力强于日志断言，任何一处误启动即翻红）+ `=0` 时三处按配置启动（:336-386）✅
- 预检脚本三态拒绝：脚本测试（exit 0 空库 / nonzero 墓碑，:248-259）+ 本审查独立复跑 exit 0 ✅

### A10 unknown / pending / 迁移表数（验收条目）— ✅

- unknown 审核零错误码分支：approve 对 unknown 用户走同链无 unknown 分支（certification_service 无 history_state 拒绝逻辑）+ 用例（test_admin_certification:256 docstring「零错误码分支，置 known + 本次审核学校」）✅；置 known + last_approved_school_id=本次审核校 ✅
- 台账模板在位：`docs/ops/b5-unknown-台账.md`（本轮唯一 docs 改动，49 行）✅
- 迁移三段重放：pytest 桩面如实声明不可证明（test_snapshot_migration:15-19 docstring）；**本审查在隔离真实 MySQL 独立复现 downgrade（d5f1a2b3c4e5→a3f8c2d91e47，18→16 表）→ upgrade（→head，16→18 表）**，FK 无悬挂 ✅
- 降级三态拒绝（墓碑/pending/available 各单独一条 + 全零放行，迁移本体与脚本双口径，:136-174/:248-259）✅；18 表清单 = 17 业务（15 存量 + admin_logs + order_covers）+ 1 alembic，真实库实测一致 ✅
- FK 名与常量一致：迁移 import src.model 三常量（FK_ADMIN_LOGS_OPERATOR/FK_USERS_LAST_APPROVED_SCHOOL/FK_ORDER_COVERS_ORDER）建/删两处引用 + 静态一致性测试（:261）✅

### A11 敏感词（审查重点 4）— ✅

- 仅 create/update 两处挂钩：`_moderation_for_text` 仅被 `create`（product_service.py:234-236）与 `update`（:600-603）调用 ✅
- 词表纯函数零 IO：`sensitive_words.match` 逐词 `in` 判断（:55-63），无配置/网络/文件；零项目内依赖 ✅
- `moderation_status` 不进向量 metadata、不进缓存键（vector_service/category 缓存键 grep 无；`_detail_cache_key` 不含 moderation）✅
- 命中词不进响应不进 message：仅 `current_app.logger.info` 结构化日志（:203），返回值仅状态串 ✅

### A12 统计聚合（审查重点 5）— ✅

- product_count/order_count 标量子查询一次算齐（user_service.py:236-245，`scalar_subquery` 挂在主查询 SELECT，无逐行二次查询）；order_count `count(distinct Order.id)` 按订单去重买卖双角色 ✅；SQL 形态核验通过 + 去重用例（test_admin_users:66）✅
- admin_list_products 的 active_order_count 同款子查询（product_service.py `_active_order_count_sq`）✅

### A13 日志（审查重点 6）— ✅

- 靶点动作逐条在册：`record_admin_log` 调用点清点 = approve/reject/ban/unban/revoke_cert/force_off/restore/dismiss/delete_product/school_create/school_update/category_create/category_update **13 项全有写入点**；`import_schools` 归 b5be2（枚举在 ADMIN_LOG_ACTIONS 预留、无写入点符合分账）✅
- 枚举逐值可写无额外白名单拒写（test_admin_logs:46-58 含 dismiss/import）✅
- 事务内 ban 日志 reason 不含数量：`_BAN_LOG_REASON = "已触发令牌版本失效 + jti 拉黑"`（user_service.py:181）+ 断言（test_admin_users:320）✅
- target_label 写入时定值（快照串拼写入点）+ 用例（test_admin_logs:60-69）✅

### A14 9003 幂等口径（审查重点 7）— ✅

- 重复封禁/解封 9003（user_service.py:276-277 + test_unban_without_ban_is_conflict）；重复审核 9003（锁后复核非 pending + test_double_review_9003）；重复处置按状态域 9003（takedown 非 on_sale/trading、restore 非 off_sale+forced_off、dismiss 非 pending_review，product_service.py 各分支）——无静默成功路径 ✅
- 学校/分类 PUT 仅重复停用且无其他变化 9003、有其他合法更改不拒绝（A7 已核）✅

---

## 上报项独立判定（5 条，不轻信）

### ① ruff exclude 一行（efed0981）— ✅

- `git show efed0981 --stat`：仅 `campus_backend/pyproject.toml` 1 文件 1 增 1 删（`exclude` 数组末追加 `"scripts/b5_ws_gate_proto.py"`）✅
- 注释如实：行尾注释声明「2026-11-05 用户批准排除；生产实现时 Gate 模块按生产标准迁入 src 白名单内」，与批准理由（E1 终审原型脚本不改、生产化时迁入）一致 ✅
- 排除后全仓 `ruff check .` 零报错（本审查独立复跑 All checks passed）✅；未排除其他文件、未改变 lint 规则 ✅

### ② 「基线 736 全绿不实」独立验证 — ✅ 成立

- 方法：`git archive f45ec51d` 导出完整基线树至 /tmp（未触碰被审工作树与任何 git worktree 元数据），复用 worktree `.venv`，以基线树内 0.6.0 契约文件跑 `tests/test_system.py::TestOpenApiEndpoints`
- 实测：**2 failed**——`test_openapi_json_is_raw_spec`（基线断言 `version == "0.5.0"`，契约文件在基线祖先链中已冻结为 0.6.0）与 `test_url_map_matches_contract`（基线 url_map 无任何 `/admin/*` 规则 vs 契约 16 admin/order-covers path）。**开发上报属实：基线上这两用例必然红** ✅
- 修复内容仅限契约对齐：version 断言 0.5.0→0.6.0、paths 集合追加 admin/order-covers、url_map 断言加 `_PENDING` 挂账排除集（order-covers + b5be2 三 path）且 docstring 显式挂账「第 12 步/接力卡补齐后并入」——无测试逻辑弱化（`actual` 方向未放宽，多余路由仍翻红）✅

### ③ 契约/任务卡疑点 4 条裁量 — ✅ 全部合理（附 1 条衍生建议）

1. **admin service 签名增 operator 参数** ✅：§链.5 伪代码未含 operator，但 §链.2 要求日志「全部处置动作调用点显传参」，学校/分类创建与编辑也须写日志（school_create/school_update/category_create/category_update 在动作清单内）；补 `operator: User` 是履行日志义务的最小适配，且与任务卡伪代码中 `admin_set_status(admin, …)`、`review_application(admin, …)` 的既有同构方向一致。未发现以 g 读取替代显式传参的分层妥协（对照：auth_service.logout 读 g 有注释声明，且 routes/auth.py 不在白名单）。
2. **撤证 off_sale→off_sale no-op 字面实现** ✅：`if product.status == "on_sale": product.status = "off_sale"`（user_service.py:369-371）——对已下架商品零写入（无脏 UPDATE）、trading 由活跃订单保护不动；与 §链.5「on_sale/off_sale 置 off_sale（trading 不动）」语义一致，no-op 实现是字面安全的。
3. **发布准入卖家行锁与五入口锁序重排归第 12 步** ✅ 分账成立：本轮 `order_service.py` 零改动、`product_service.create` 未加卖家行锁（发布准入未实现=未越界而非遗漏）；**revoke 侧锁序已按卖家行→商品批量落地**（user_service.py:359-374，见 A6）。⚠️ 但注意：§链.9 卖家 delete 的「卖家行→商品行→活跃订单锁定当前读」同样是 R3/B6/§链.9 的锁序面，本轮只落了活跃订单锁定当前读——见新问题 P1【建议】，不否定分账声明本身（分账表述「五入口」指订单五入口，卖家 delete 未被显式提及）。
4. **删除响应不输出契约外字段** ✅：实现 `{"id": …, "deleted": True}` 与契约 `AdminDeletedResult`（required id/deleted）字段集全等，无多余字段。

### ④ 存量缺陷修复核验 — ✅

- **test_chat_ws `monkeypatch.undo()` 修复（a699ebf9）**：提交仅 `tests/test_chat_ws.py` 1 文件 +5/-1；修复为保存 `original_attacher` 后用 `monkeypatch.setattr` 精确还原本用例注入的 `_room_attacher`。**机理独立核验成立**：pytest function 作用域下 autouse `fake_redis(monkeypatch)` 与测试函数签名中的 `monkeypatch` 是同一 MonkeyPatch 实例，`undo()` 必然连 autouse 桩一并撤销——上报的「误拆 fake_redis 致消息缓存落真实 db4」根因真实（db4 现为零键，修复后无残留佐证）。语义与原意图（恢复真实补挂钩子）一致，未改动其他用例、不掩盖其他问题 ✅
- **category_service.list_enabled 注解修正（遗留 #3）范围**：⚠️ **diff 为零**——`list_enabled` 签名/注解/ docstring 在基线与 HEAD 完全相同（`-> list[dict]` 自 b2 创建起即正确）。核验结论：任务卡「修正 list_enabled 返回注解」的要求**基于错误前提**（注解本无错；遗留 #3 实为 b3 的 keyword LIKE 转义，已在 b3 交付，任务卡 §6/交付物 3 的引用串接有误）。无代码缺陷；但开发须在交付说明中如实表述「核验后确认无需修正」而非将其计入已完成修正项——见 P3【建议】。

### ⑤ 桩不能证明面清单完整性 — ✅ 如实移交

- 真实 MySQL 锁序交错：certification_service.py:236-237、product_service.py admin_takedown 注释显式声明「SQLite 下 FOR UPDATE 为 no-op，语义由锁后复核承担；真实 MySQL 串行/交错验证移交 int5」✅
- 真实 Redis TTL/键家族：test_token_store.py:1 docstring「真实 Redis 键家族/TTL 归 int5」✅
- SQLite FOR UPDATE no-op：同上注释 ✅
- WS 全部（握手链/逐 SID 门控/注册表迁移/静默断开/同码断言）：user_service docstring、test_admin_users:208 docstring「WS 同码属第 10 步」、分账声明一致 ✅
- 空库三段重放：test_snapshot_migration docstring 如实声明「不属 pytest 桩可证明面」且本审查已独立复现（见 A10）✅

---

## 新问题（分级）

### 阻断：无

### 建议

**P1【建议】卖家删除入口锁序不完整（§链.9 字面偏差）**
- 现象：`product_service.delete`（src/services/product_service.py:653-677）本轮仅追加 `_assert_no_active_order_locked`（活跃订单 `SELECT … FOR UPDATE` 当前读，✅ 判据正确），未按 §链.9「先卖家行 FOR UPDATE（认证态当前读）→ 商品行 FOR UPDATE → 锁定当前读活跃订单 → 软删」补齐前两级锁；`_own_product_or_404` 为普通读。同文件 admin_takedown/admin_delete 中管理员侧已按卖家行→商品行/商品行→活跃单落地。
- 依据条目：任务卡 §链.9（R3/B6 + R5/B3「校验在锁内复核……与下单/强下架/回架共用全序锁互斥」）；审查重点 11「卖家删除入口（R3/B6，锁内复核）」。
- 影响面评估（如实）：与下单并发由「活跃订单当前读 + 下单商品锁内状态复核（b1–b4 既有）」双向防住；与管理员 restore 并发时「无活跃单的处置中商品被卖家删除」仍可发生（后果=restore 目标消失 404，非订单悬空）；真实交错本就移交 int5。故不阻断。
- 最小修复方向：卖家 delete 补卖家行→商品行 FOR UPDATE 前置锁（与 admin_takedown 同构），或在交付说明/int5 清单中显式挂账「卖家 delete 全序锁随第 12 步锁序重排一并落地」并说明当前判据的残余窗口。

**P2【建议】`school_service._apply_campus_set` 返回注解与实现不符**
- 现象：签名注解 `-> int`（src/services/school_service.py:265），实际 `return removed, renamed_ids` 返回元组；两处调用方按元组解包（:383、:386）。docstring「返回被删除校区数」未提 renamed_ids。
- 影响：运行时无影响（Python 注解不强制）；属本轮在修正同类注解问题（任务卡要求 category_service 注解修正）的同时新引入的同款问题，ruff 不查。
- 最小修复方向：注解改 `-> tuple[int, set[int]]`，docstring 补第二返回值语义。

**P3【建议】「list_enabled 注解修正」交付口径须如实（diff 为零）**
- 现象：任务卡 §6 白名单/交付物 3 要求「category_service.list_enabled 注解/docstring 修正（遗留 #3）」，实际 diff 零改动；经核验注解自 b2 起即正确，任务卡该要求基于错误前提（遗留 #3 实为 b3 keyword LIKE 转义，已交付）。
- 影响：无代码缺陷；若交付说明将此项列为「已修正」则与 diff 不符。
- 最小修复方向：交付说明中改述为「核验后确认注解无错、无需修正；任务卡引用串接有误（遗留 #3 为 b3 LIKE 转义）」，供任务卡维护方勘误。

**P4【建议】封禁链 B 缺 admin 装饰器入口显式 2006 断言**
- 现象：任务卡验收「链 B……四装饰器入口各断言：verified/admin/img/login」。`test_chain_b_unregistered_token_returns_2006_on_three_entries`（tests/test_admin_users.py:231-250）仅断言 verified（/api/products）、login（/api/users/me）、img（/api/images/999999）三个真实路由；admin 入口仅在 docstring 注明「经 inject_scope 缓存命中路径」，无显式请求断言。
- 影响：代码级 admin_required 同走汇合点（本审查逐装饰器核验无遗漏，A5），非功能性缺口，属测试覆盖缺口。
- 最小修复方向：链 B 补一条被封禁学生令牌访问任一 /api/admin/* 路由 → `(403, 2006)` 断言（同时钉住「汇合点 2006 先于角色 1005」的顺序语义）。

**P5【建议】注入日志失败回滚专项测试仅学校域在位**
- 现象：审查重点 2 要求 approve/revoke/ban/takedown 均验证「注入日志失败点→整体回滚」。现有仅学校域 `test_recalc_failure_rolls_back_everything`（注入 `_recalc_single_user`）；四域无 `record_admin_log` 注入抛异常的回滚用例。
- 影响：机制等价由 `record_admin_log` 纯 add（不 commit）+ 学校域同事务回滚用例旁证，非功能缺口，属测试覆盖缺口。
- 最小修复方向：四域各补一条 monkeypatch `record_admin_log` 抛异常 → 断言业务变更零落库（或合并为一条参数化用例）。

---

## B. 独立复跑结果表

| 项 | 命令（要点） | 结果 | 判定 |
| --- | --- | --- | --- |
| B1 ruff | `.venv/bin/python -m ruff check .`（campus_backend） | All checks passed，exit 0 | ✅ |
| B2 pytest | `TMPDIR=/tmp .venv/bin/python -m pytest -q --basetemp=/tmp/wc-be-t1` | **887 passed / 0 failed / 0 skipped**（435.11s；基线 736 + 新增 151 = 887 与预期一致） | ✅ |
| B3 表清单 | docker exec campus-mysql 查 information_schema（凭据取自 worktree .env，未回显） | `b5be-` 前缀 **18 表** = 17 业务（15 存量 + admin_logs + order_covers）+ alembic_version，与代理清单一致 | ✅ |
| B3 预检 | `PYTHONPATH=. .venv/bin/python scripts/b5_migration_precheck.py` | 「降级预检：通过（墓碑/pending/available 全零）」exit 0 | ✅ |
| B3 三段重放 | `flask --app main db downgrade a3f8c2d91e47` → `db upgrade`（隔离真实 MySQL，b5be- 前缀） | 18 表→16 表→18 表，head `d5f1a2b3c4e5` 回位，FK 无悬挂、无半态 | ✅ 独立复现 |
| B4 url_map | `.venv/bin/python -c "create_app(); …"` | /api/admin/* 共 13 distinct rule（schools/categories 各 2 method 合 1）= 15 op，与 0.6.0 全等 | ✅ |
| B5 白名单 | `git diff --name-only f45ec51d..efed0981` | campus_backend 38 文件全属 §6 ① 白名单（见下）；docs 仅 `docs/ops/b5-unknown-台账.md` 1 文件（§6 ②）；`docs/api/**`、`docs/review/**`（E1 两件）、`scripts/b5_ws_gate_proto.py` 零改动 | ✅ |
| 隔离收尾 | Redis db4–7 DBSIZE / pgrep | db4–7 全 0 键；无残留进程；/tmp 审查产物已清理 | ✅ |

白名单逐文件对照（38 文件 → §6 ① 代码白名单）：src 12 个（model/app/config/router/errors/security/auth/sensitive_words/token_store/admin.py 蓝图 + auth_service/user_service/certification_service/product_service/school_service/category_service/conversation_service/admin_log_service——其中 `common/socketio.py`、`routes/chat_ws.py`、`routes/conversations.py`、`order_service` 等 **零改动=第 10/12 步分账，不属超白名单**）；migrations 1 个；scripts 1 个（precheck）；.env.example 1 个；tests 23 个（conftest 直签桩/tv 适配、test_system 契约对齐、test_chat_ws 卫生修正四处"实际消费者适配"逐一定位核实：test_chat_messages/test_product_visibility/test_user_profile 各一处 issue_token 补 token_version=0、conftest make_auth_header 补 token_version=0、test_common_auth 负例 tv 构造）——全部落在「tests/** 受控集合：共享 conftest + 具名测试 + 经盘点确认的实际消费者」内，无无关重构 ✅。

---

## C. 分账边界核验 — ✅ 全部守约

- **第 10 步 WS 未越界**：`git diff f45ec51d..efed0981 -- campus_backend/src` 中 `routes/chat_ws.py`、`common/socketio.py` **零改动**——无事件层逻辑、无握手链改动、无逐 SID 门控实现；会话改动仅限 `conversation_service.py` 服务层四态/pending 只读（REST 读门槛与 WS send 入口同函数复用属服务层权威口径，非事件层实现）✅
- **订单域零改动**：`services/order_service.py`、`routes/orders.py`、`order_timeout_sweeper.py` 零改动（不在本轮 diff）✅
- **第 12 步产物未混入**：src diff 中无 `expected_price`、无 `snapshot_state='available'` 写入、无封面复制/`order_cover/` 写盘逻辑（唯一命中为 model.py OrderCover docstring 中的路径描述注释与 DDL 列定义，属第 1 步交付物 1 的模型/迁移面）；订单快照写入、fresh、封面 GET 路由均未出现（test_admin_routes 以 `_PENDING_STEP12` 显式断言「契约在场、实现未挂」）✅

---

## 复核声明

- 本审查全程未改动被审分支任何文件（本报告为唯一新增文件）；基线验证经 `git archive` 导出 /tmp 完成，临时产物已清理；未安装任何包（`.venv/bin/python` 直调）；未 git reset/clean；未删除/改动任何既有工作树。
- 凭据未回显、未写入报告；真实 MySQL/Redis 操作均限 `b5be-` 前缀与 db4–7，收尾核验零残留。
- 无法验证面（如实）：真实 MySQL 双事务锁序交错、真实 Redis 多设备/TTL 持久化、多进程部署——桩与 SQLite 环境不可证明，已按开发标注归 int5/第 10 步，本审查确认其移交声明的完整性而非替代执行。

---

## R2 · 聚焦复审（P1–P5 修复，同源）

- 复审对象：`6e6a41fe..49ed2201`（4 提交：`206e1705`/`f3c25e17`/`66f6d6fc`/`49ed2201`），工作树干净
- 复审方式：同源聚焦——逐提交 diff 对账 T1 P1–P5 最小修复方向 + 判别力变异独立复现（/tmp 副本，工作树零留痕）+ 独立复跑，不重跑 T1 全量清单

### 1. 范围与逐提交对账 — ✅

- **恰 5 文件 / 4 提交 / 无夹带**：src 仅 2 文件（product_service.py +13/-1、school_service.py +3/-2）+ tests 3 文件（test_admin_products.py +65、test_admin_users.py +11/-4、test_admin_logs.py +122/-4）；`src/common`、`src/routes`、`migrations`、docs 零触碰（R7/R9 红线面守约）✅
- **P1（206e1705）**：`delete` 在 `_own_product_or_404`（普通读提示）之后补卖家行 `SELECT … FOR UPDATE` → 商品行 `SELECT … FOR UPDATE`，既有活跃订单锁定当前读与状态域复核原位不动——与 §链.9「卖家行→商品行→锁定当前读活跃订单→软删」逐级一致，与 revoke（user_service.py:359-374）/admin_takedown 同构同序；未触第 12 步五入口面 ✅（即 T1 P1 最小修复方向「补齐前置锁」第一选项的精确落地）
- **P2（f3c25e17）**：`_apply_campus_set` 注解 `-> int` → `-> tuple[int, set[int]]` + docstring 补第二返回值语义，零行为变化——与 T1 P2 最小修复方向逐字一致 ✅
- **P3**：零 diff（4 提交文件清单中无 docs）✅；改述文本交主 agent 看板留痕（不在本仓 diff 面，符合「零 diff」处置）
- **P4（66f6d6fc）**：`test_chain_b_…on_three_entries` 改名 `…on_four_entries`，补 `GET /api/admin/users` 显式 `(403, 2006)` 断言——与 T1 P4 最小修复方向一致；注释钉住顺序语义「若角色检查先行则此处为 403/1005，断言 2006 即排除该颠倒」，docstring 同步修正误导表述 ✅
- **P5（49ed2201）**：`TestLogWriteFailureRollsBackFourDomains` 参数化 approve/revoke/ban/takedown 四域，注入 `record_admin_log` 抛异常 → 各域零半状态断言（申请 pending/认证态 pending；approved+school_id+商品 on_sale；`(active, 0)`；`(on_sale, False, normal)`——均为具体值断言非恒真）+ `AdminLog` 零落库——与 T1 P5 最小修复方向一致 ✅

### 2. 判别力抽验（变异独立复现，/tmp 副本零留痕）— ✅

- **P1 spy 机制独立核验** ✅：SQLAlchemy 2.1.5 下 `with_for_update()` 语句携带 `_for_update_arg`（`ForUpdateArg` 实例），普通 select 为 `None`——spy 过滤条件精确（只记 FOR UPDATE 语句，不误记普通读）；`column_descriptions[0]["entity"]` 实体识别正确；`Session.execute` 同步调用序即语句发出序，SQLite 桩下作为 MySQL 全序锁获取顺序的代理合理（真实交错仍归 int5，与实现注释一致）
- **P1 red 变异独立复现** ✅：/tmp 副本移除 delete 两行前置锁（还原 T1 修复前形态）→ `test_seller_delete_lock_order_…` **恰红**：`assert ['Order'] == ['User', 'Product', 'Order']` 失败——与开发声明的 red 形态逐字一致；副本已清理，工作树 `git status` 零留痕复核通过
- **P5 变异独立复现** ✅：/tmp 副本把 ban 分支 `db.session.commit()` 提前到 `record_admin_log` 之前（业务变更先提交、日志写在 commit 后）→ `test_log_failure_rolls_back_whole_transaction[ban]` **恰红**（`'banned' != 'active'`——业务泄漏被「整体回滚」断言击穿），其余三域仍 PASS——P5 对「同一 commit」纪律的判别力实证，与开发侧变异声明一致
- P4 变异（admin_required 角色先行 → 恰红 1005）开发侧已实证；本审查基于 P4 断言口径（2006 vs 1005 可区分两种顺序）独立确认其判别逻辑成立，未重复执行

### 3. 独立复跑 — ✅

| 项 | 结果 |
| --- | --- |
| ruff（campus_backend） | All checks passed，exit 0 |
| pytest 全量 | **893 passed / 0 failed / 0 skipped**（229.58s；887 + P1 两例 + P5 四例 = 893，与交付自检一致） |
| 隔离收尾 | Redis db4–7 全 0 键；MySQL `b5be-` 前缀 18 表不变；无残留进程；/tmp 变异副本与 basetemp 已清理；工作树干净 |

### 4. R2 结论

**P1–P5 全部修复到位且经独立判别力验证，维持 T1「0 阻断」结论——5 条建议全部出账，无新增问题。** 修复面最小（恰 5 文件）、红线未触碰（common/routes/migrations/docs 零改动）、全量回归 893/0/0、隔离干净。

**最终判定建议：后端可记待汇合（G1）。** 第 10 步 WS 与第 12 步订单快照分账、int5 真实环境移交项（真实 MySQL 锁序交错/真实 Redis TTL/真实并发 barrier 场景⑥/E1 四处衔接打勾）保持 T1 登记不变，随对应阶段对账。

> 本节为 R2 聚焦复审追加记录，仅追加不删改 T1 原文；变异均在 /tmp 副本执行，被审分支除本报告追加外零改动（提交前 `git status` 复核仅含本文件变更）。
