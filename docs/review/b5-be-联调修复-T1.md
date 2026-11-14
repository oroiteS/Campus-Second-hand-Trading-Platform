# b5 后端联调期修复任务级独立审查 T1

_审查对象：feat/be/b5-admin-core，基线 dec8574c，修复 6f8347ef、a21d9f27；受审 HEAD a21d9f27473176e843c4908dfb0725b3ab61f886。独立审查，未参与修复。_

## 📌 结论与分级

- **阻断 1（验证缺口 B1）**：学校改名真实 MySQL 并发唯一冲突及事务结果尚无可采信的修复后实证；在可确认独占隔离的真实环境完成下述回归前，本修复不作验证闭环。不是已证实的代码新缺陷，不要求为凑验证而修改生产代码。
- **建议 1（S1）**：新增会话链的测试名 `real` 容易误读为真实数据库/WS；建议将证据口径固定为「Flask 测试客户端 + SQLite + fake Redis」，或调整命名。它证明请求链真实可达，并非真实部署联调。
- 没有发现已证实的新生产代码错误。原 P2 的已存在重名入口有针对性修复及 SQLite 证据；MySQL 竞态未证。三个 P3 候选按下文各自范围可以关闭为**顺序业务语义候选**，不等于关闭真实并发、WS 及全批门控。
- POST 学校并发唯一性仅记录为独立未验证风险，不纳入 B1 修复范围、不要求本次扩展。
- 不判断整批联调或 R5③ 门控通过；原报告 §6 的结论不能替代独立实证，也不能替代第 6 步接缝审查。

## 🔍 身份、范围与证据边界

开始执行 `pwd; git status --short --branch; git rev-parse HEAD; git log -3 --oneline; git diff --stat dec8574c..HEAD; git diff --name-only dec8574c..HEAD`：工作树 `.worktree/b5be`，分支 `feat/be/b5-admin-core`，HEAD 与任务卡一致，状态干净。两提交线性，增量恰为 `campus_backend/src/services/school_service.py` 及 `tests/test_admin_routes.py`、`tests/test_admin_schools_categories.py`、`tests/test_conversation_gating.py`。未改 API/WS 契约；代码与测试符合 [任务卡白名单](../plan/backend/05-管理模块.md#L453-L495)，本报告为独立审查产物，不与业务代码白名单混算。

必读的原联调报告 [§2–7](../../../int5/docs/review/b5-联调-R1.md#L13-L459) 为**第三方历史报告**，不是本轮重跑。冻结契约以 [OpenAPI PUT](../api/openapi.yaml#L5584-L5701)、[WS 四态](../api/websocket-事件.md#L80-L88) 及 [任务卡锁序](../plan/backend/05-管理模块.md#L71-L77)、[学校规则](../plan/backend/05-管理模块.md#L324-L345) 为依据。

## 🧪 独立测试记录

| 证据 | 命令 / 结果 | 边界 |
| --- | --- | --- |
| 静态 | 在 `campus_backend` 执行 `.venv/bin/python -m ruff check .`：`All checks passed!`，退出 0 | 仅 lint |
| 隔离测试 | 在 `campus_backend` 执行 `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_admin_routes.py tests/test_admin_schools_categories.py tests/test_conversation_gating.py`：**48 passed in 26.28s**，退出 0 | [TestConfig](../../campus_backend/tests/conftest.py#L56-L78) 为 SQLite 内存、上传临时目录；[Redis fake](../../campus_backend/tests/conftest.py#L392-L409)，不是 MySQL 或真实 Redis/WS |
| 全量 | 未运行；不声称预期 1088 全绿 | 全套部分测试自行创建继承实际 Config 的 app，例如 [此处](../../campus_backend/tests/test_embedding_dual_mode.py#L618-L625)；本轮未证明所有副作用均不触及共享状态，遵照隔离停止原则 |
| MySQL / 真实服务 | 本轮未连接、未写入、未启动服务；原报告是真实服务的历史记录，不冒充本次独立重跑 | 多工作树/真实库隔离和进程状态未独立确认；不操作容器、数据库或其他工作树 |
| 变异负控 | 未做；未创建隔离副本，不对工作树变异 | 对判别力采用静态路径分析，不声称红绿负控实测 |
| 状态 | 测试后 `git status --short --branch` 仅显示分支，`git diff --check dec8574c..HEAD` 退出 0 | 测试未产生受跟踪文件修改 |

## 🛠️ 学校改名修复及阻断

### B1：真实 MySQL 并发与回滚待验证

**依据与现象**：联调报告 §2 s3b、§7 记录真实服务 PUT 重名 `500/9005`；当时请求还包含多校区校区集合，代码赋校名后，后续关系读取/查询触发 autoflush 抛 1062。入口实际是 [PUT 路由](../../campus_backend/src/routes/admin.py#L210-L216)，不是 POST 或仅校区开关故障。契约要求 [404 → 422 → 409](../api/openapi.yaml#L5590-L5600)。原报告还记载缺 `multi_campus` 的载荷先返回 422，不能用于验证 1062 修复。

修复后 [school_service.py:333–414](../../campus_backend/src/services/school_service.py#L333-L414) 在赋值前完成结构、merge 和校区 ID 归属校验，`name_changed` 排除本人后预检；先 flush 学校名后再做校区、迁移、重算和写日志，避免查询 autoflush 偷跑；捕获 IntegrityError 先 rollback，仅学校名唯一键转 409/9003。commit 的 IntegrityError 同样先 rollback，非目标冲突重新抛出，[app.py](../../campus_backend/src/app.py#L135-L143) 统一封套；后续中间 autoflush 或其他异常不在此两个局部 catch 中，不能因此笼统宣称所有异常都经显式 rollback，失败请求结束由会话生命周期收尾，提交结果未知亦不可当确定回滚。已有测试 [HTTP 重名、跳过预检、MySQL 异常注入](../../campus_backend/tests/test_admin_routes.py#L100-L174) 通过：第二个是 SQLite 实际唯一键 + monkeypatch 跳过预检，并非双事务；第三个是 SQLite 执行前注入 PyMySQL 形状异常，并非真实 MySQL 1062。测试检查原校名、校区、零日志，未对真实并发两事务中所有用户/申请/商品/展示名及锁行为提供证据。

归属判别 [school_service.py:108–123](../../campus_backend/src/services/school_service.py#L108-L123)：MySQL 仅错误号整数 1062 且消息结尾精确 `name` 或运行时带前缀表名 `.name`；SQLite 精确表列字符串。`other`、1452 不映射为重名，测试见 [test_admin_schools_categories.py:99–125](../../campus_backend/tests/test_admin_schools_categories.py#L99-L125)；实际 MySQL 驱动、表前缀、collation、错误文本及真实 RR 两事务顺序仍待验证。`name` 非全限定形式仅在此次目标 school 更新 flush 的上下文安全归属，不能推广为任意语句的全局唯一键识别。该表 `name` 有唯一约束，见 [model.py](../../campus_backend/src/model.py#L158-L164)。

**闭环要求**：独占隔离的真实 MySQL、真实 API/驱动、运行时前缀和实际排序规则；两个连接屏障保证双方均通过预检后竞争同名，分别控制胜出方（PUT–PUT，亦可用已提交的其他写者提供竞争），核唯一键报错确属学校 name、失败方 409/9003、胜方成功与精确最终值；同时核学校、校区、三表引用、展示名、admin log 以及无其他副作用；注入/制造非目标完整性错误不得误报重名。记录事务隔离与真实 1062 原始**脱敏**证据。不确定隔离则暂停，不清库、不绕过进程守卫。异常注入可补充，不可替代真实并发。

**独立范围外风险**：POST [school_service.py:259–277](../../campus_backend/src/services/school_service.py#L259-L277) 预检后首个 `flush()` 位于 commit 的 try 之外，存在竞态时未经该 catch 处理的疑点；仅静态观察、尚未真实验证，不要求本轮修复或扩展测试范围。

## 🔎 三项 P3 独立复核

| 候选 | 冻结口径、代码与证据 | 结论及残余 |
| --- | --- | --- |
| suspended 本人/对端 | [WS 四态](../api/websocket-事件.md#L80-L82) 明定本人 REST 403/1004、已认证对端 404/9002；[历史路由](../../campus_backend/src/routes/conversations.py#L54-L64) 先 `verified_required`。新增 [测试](../../campus_backend/tests/test_conversation_gating.py#L38-L78) 真经申请、审核、创建会话及撤证 HTTP，再分别断言两码；原报告 §2 s4b 亦有真实服务 REST 双边证据 | 顺序 REST 分码候选关闭；新测试不证明真实 WS、多 SID 或并发撤权。 |
| 异校墓碑及迁回 | [认证审核](../../campus_backend/src/services/certification_service.py#L215-L248) 用覆盖前历史学校判定，异校写墓碑、同校不清；[审核](../../campus_backend/src/services/certification_service.py#L251-L305) 锁用户再申请。新增 [链](../../campus_backend/tests/test_conversation_gating.py#L63-L95) 首次认证→撤证→异校批准，断新 school 与墓碑，再撤证迁回，断墓碑时间不变及双方历史 404；原报告 §2 s4b 记录真实服务迁校、迁回与墓碑持续 | 顺序业务候选关闭；SQLite `FOR UPDATE` 无效，未验证审核与创建/send/read 真实并发锁序及 WS 下行。任务卡 [R7](../plan/backend/05-管理模块.md#L71-L77) 仍要求真实 MySQL RR 屏障；本轮不据此放行门控。 |
| 被删校区迁移 / 历史 NULL | [契约](../api/openapi.yaml#L5594-L5600)、[任务卡](../plan/backend/05-管理模块.md#L324-L341)：迁移被删校区三表引用，不猜填原 NULL；[实现](../../campus_backend/src/services/school_service.py#L427-L449) 仅更新 `campus_id IN other_ids`；[既有测试](../../campus_backend/tests/test_admin_schools_categories.py#L177-L241) 断言 user/application/product 的 west→east、用户历史 NULL 保持、删除和日志。新增提交未增加此项专用测试，不能归功新增会话测试；原联调 §2 s3c 仅给迁移计数和 NULL，未证明该 NULL 先前绑定了被删校区 | 指向被删校区的迁移与用户历史 NULL 顺序口径有 SQLite 证据，候选关闭；原联调该单点并不足反证。应用/商品原 NULL 的独立断言及真实 MySQL 三表原子性仍建议在隔离真实环境补验；不能认定原用户 NULL 原值已知。 |

## ✅ 后端任务级清单逐条回执

按 [项目规范任务级清单](../plan/00-项目规范.md#L560-L572)，仅针对本次四文件增量及关联路径，不冒充全仓审计：

| 条目 | 结果 | 定位及理由 |
| --- | --- | --- |
| 视图 SQL/业务 | 通过 | [admin 路由](../../campus_backend/src/routes/admin.py#L210-L216) 只委托 service；修改在 service。 |
| service 返回 Response | 通过 | [service 返回 dict](../../campus_backend/src/services/school_service.py#L478-L485)，路由封装。 |
| db 实例位置 | 通过 | 本增量只导入 [model.db](../../campus_backend/src/services/school_service.py#L15-L24)，未新建实例。 |
| model 反向依赖 | 不涉及 | 本次未修改 model，service 单向导入 model。 |
| 路由堆单文件 | 不涉及 | 未增加路由或更改路由组织，[admin 原资源入口](../../campus_backend/src/routes/admin.py#L191-L216) 不变。 |
| routes import app | 不涉及 | 此次未修改 routes。 |
| 散落 getenv | 不涉及 | 本增量无配置读取。 |
| .env 入 git | 通过 | 四文件增量无 `.env`；不检查或输出凭据。 |
| 路径/方法 | 通过 | [PUT](../../campus_backend/src/routes/admin.py#L210-L216) 对应 [契约](../api/openapi.yaml#L5584-L5594)，无新增操作。 |
| 状态码/响应结构 | 部分通过，B1 | [契约 409/422](../api/openapi.yaml#L5648-L5679) 与 SQLite 断言一致；MySQL 竞态待证；无新增 envelope。 |
| 分页 | 不涉及 | PUT 与新增会话测试未改变分页协议。 |
| 403/404 隔离 | 通过（顺序 REST） | [认证守卫](../../campus_backend/src/routes/conversations.py#L54-L60) 及上表撤证分码；真实竞态另行验证。 |
| 缓存键含 school_id | 不涉及 | 改名增量无缓存键变动；不据此声明全仓缓存正确。 |
| bcrypt 密码 | 不涉及 | 未改密码或认证加密路径。 |
| 上传校验 | 不涉及 | 测试使用 PNG 走既有认证申请，不改上传实现，不能从本轮推断 MIME/5MB/哈希全覆盖。 |
| ORM 参数化 | 通过 | [重名查询](../../campus_backend/src/services/school_service.py#L108-L111) 使用 ORM 表达式而非拼接 SQL。 |
| 管理接口角色校验 | 通过 | [PUT](../../campus_backend/src/routes/admin.py#L210-L215) 保留 `admin_required`，无放宽。 |
| 测试断言有效性 | 部分通过，B1 / S1 | 409、错误归属、字段先序、回滚与真实申请链均有有效断言；注入不等于 MySQL，未做变异负控。 |
| 主路径 / 异常路径 | 部分通过，B1 | [新增 HTTP](../../campus_backend/tests/test_admin_routes.py#L100-L174)、[字段先序](../../campus_backend/tests/test_admin_schools_categories.py#L119-L128)、[会话链](../../campus_backend/tests/test_conversation_gating.py#L38-L95)；真实 MySQL 竞争、真实 WS/并发未在本轮执行。 |

锁序补充：本次早 flush 将学校行唯一索引写提前，随后才校区、三表、展示名和日志，可能改变数据库隐式锁等待时点；代码未新增用户/会话锁，不可用 SQLite 或排序推断 MySQL 死锁自由。审核代码的用户→申请锁可静态看到，但会话审计查询本身不是逐会话 `FOR UPDATE` 的证据；该跨模块并发/门控是既有路径，非本次改动且未在本轮全面裁决，应按任务卡独立真实环境复核。

## 🔁 同源复审 R2：B1 验证闭环

_原 T1 审查者复审；开始时 HEAD `57b6894bb2ae88b21f09d8d6ee2681a343bffc90`，分支正确、工作树干净，生产代码未变。以上 T1 为历史记录，不改写。_

**结论：B1 关闭，限于 T1 所要求的学校 PUT 预检竞态与事务回执口径；本轮 0 个剩余阻断。** S1 仍为建议，未改测试名，继续明确标注 SQLite/fake，是否改名由用户取舍。没有发现新增生产代码缺陷；POST 独立风险仍未验证、范围不变。此结论不等于证明 MySQL 锁等待或死锁处理、会话/WS 门控、R5③ 或整批通过。

### 证据与仪表审计

- 审查执行者提供的 [README](/tmp/b1mysql.tGpxbGij/README.md)、[run_b1.py](/tmp/b1mysql.tGpxbGij/run_b1.py)、[environment.py](/tmp/b1mysql.tGpxbGij/environment.py)、[events.jsonl](/tmp/b1mysql.tGpxbGij/events.jsonl)、[runner.log](/tmp/b1mysql.tGpxbGij/runner.log) 和 [postcheck.py](/tmp/b1mysql.tGpxbGij/postcheck.py)。事件与 runner 为同一事件流的两份输出，不算两个独立实验。脚本由执行者先前运行；本审查者未重跑有写入的迁移或测试脚本。
- 前缀 `bvd4fd21-` 的预检表和约束数为 0，18 表迁移后保留；schema 级 ALL PRIVILEGES 及前缀检查见 [scope.log](/tmp/b1mysql.tGpxbGij/scope.log#L10-L15)、[preflight.log](/tmp/b1mysql.tGpxbGij/preflight.log#L1-L8)、[migration.log](/tmp/b1mysql.tGpxbGij/migration.log#L1-L5)。DB 权限是共享 schema 范围，并非数据库强制前缀权限；隔离依赖实际配置、受控脚本及用户授权。Redis db8–11 独占由用户明确确认，不是 `ps` 实测；`ps` 曾被策略拒绝，没有绕过。无容器生命周期、清理或删除操作。
- [environment.py:7–8](/tmp/b1mysql.tGpxbGij/environment.py#L7-L8) 设置指定前缀、Redis 基址 8、独立 uploads、迁移窗口及关闭两个后台开关；[run_b1.py:37–39](/tmp/b1mysql.tGpxbGij/run_b1.py#L37-L39) 检查非 TESTING、迁移窗口与隔离配置；[app.py:61–99](../../campus_backend/src/app.py#L61-L99) 表明非 TESTING 取实际单实例文件锁，后台工作及启动任务被跳过。服务是真实单进程线程化 HTTP，非 Flask test client；正常 JWT、admin 和业务路由未被 monkeypatch，匿名 401/1001 的 [事件](/tmp/b1mysql.tGpxbGij/events.jsonl#L28) 证明匿名守卫，但它不单独证明所有角色矩阵。
- [仪表](/tmp/b1mysql.tGpxbGij/run_b1.py#L45-L60) 对两请求均先调用原 `_school_name_taken`，确认 false，记录连接 ID 哈希和请求对象身份后 barrier；只放行指定赢家，败方等到赢家 HTTP 返回并记录后才继续。两轮分别 A/B 胜，见 [事件 6–13](/tmp/b1mysql.tGpxbGij/events.jsonl#L6-L13) 和 [17–24](/tmp/b1mysql.tGpxbGij/events.jsonl#L17-L24)。连接哈希和上下文不同；赢家 200/0 意味 service commit 成功返回后，败方早期 flush 才进入真实数据库并经 SQLAlchemy `handle_error` 捕获 1062，提取准确键 `bvd4fd21-schools.name`，随后返回 409/9003。此为**预检竞态**，人为延迟败方直到胜方提交，不能称为锁等待或真实 1205/1213，也未证明全部交错。仪表保留错误号与从驱动原始异常解析的键，**未保存完整脱敏 1062 原文**；本次凭源代码中从 `ctx.original_exception` 取值与精确键提取、真实引擎事件及响应时序综合采信，不声称完整原文曾被独立复核。
- 两轮成功方的学校、保留/删除校区、用户/申请/商品指向、三类原 NULL、展示名和一条 admin log 的 before/after 见上述事件；败方对应快照完全不变。败方 1062 发生在早期 flush，后续迁移和日志压根尚未执行；这里证明零后续副作用，不将未执行的操作误称已回滚。
- 原本既存重名 PUT 带有效多校区和校区修改载荷：真实 HTTP 409/9003，前后快照一致，见 [事件 27](/tmp/b1mysql.tGpxbGij/events.jsonl#L27)。非目标 1452 在 `before_cursor_execute` **人为注入** `IntegrityError`，响应 500/9005，快照不变，见 [脚本](/tmp/b1mysql.tGpxbGij/run_b1.py#L163-L173) 与 [事件 30](/tmp/b1mysql.tGpxbGij/events.jsonl#L30)；它不是数据库真正产生的 1452。满足 T1「注入/制造非目标完整性错误不得误报重名」最低口径，非真实非目标数据库故障覆盖。
- 另一个用例在学校/校区/三表迁移、重算及日志添加后强制 flush，事务内实际查询已变更，再注入 `RuntimeError`，随后请求 500/9005 且重查快照恢复，见 [脚本](/tmp/b1mysql.tGpxbGij/run_b1.py#L174-L191) 与 [事件 32–33](/tmp/b1mysql.tGpxbGij/events.jsonl#L32-L33)。这是真实 MySQL 事务内的**人为运行时异常回滚**，不是非目标 IntegrityError 或数据库自身报错；也不证明 commit 过程中连接中断等未知提交结局。

### 本审查者独立只读复核

先读 `postcheck.py` 后在工作树执行 `PYTHONDONTWRITEBYTECODE=1 campus_backend/.venv/bin/python /tmp/b1mysql.tGpxbGij/postcheck.py`，退出 0：实际库隔离级别 RR，学校名列排序规则 `utf8mb4_unicode_ci`，18 表留存，schools/campuses/users/applications/products/logs 分别 8/14/17/16/16/2，Redis db8–11 均 0 键。此脚本使用有权写入的账户但实际 SQL 均为 SELECT、Redis 仅 DBSIZE，不表示其账户只读。

另外以 PyMySQL `SET SESSION TRANSACTION READ ONLY`，仅对测试前缀表执行 SELECT，独立逐字段比较两轮双方及三个故障/既存重名用例的 **7/7 留存终态快照**（每份学校、校区、用户、申请、商品、日志六组）与事件一致。首版比对因数据库驱动返回 tuple、JSON 为 list 导致断言退出 1；统一容器类型后重试只读查询退出 0，未改数据库或证据。此校验能独立佐证留存最终状态，不能独立重建历史 precheck、异常发生瞬间或执行者脚本外其他写者是否存在。独立确认历史环境身份仍以用户授权、执行者日志及仪表审计为依据。未重跑全量 pytest、未启动服务器或执行写入，测试数据和 18 表按指令保留。
