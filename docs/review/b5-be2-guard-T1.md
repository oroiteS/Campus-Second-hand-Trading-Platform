# b5be2 第 0 块 guard 独立审阅 · T1

**结论：阻断，1 项（B1）；另有 2 项非阻断建议。不得进入“guard 分项通过”状态。即使后续 guard 分项通过，也不等于 b5be2 完整 T1、批次审查或放行。**

- 审阅日期：2026-11-08（Asia/Shanghai）。审阅实例：`session-56f7977f8b08`，未参与 b5 开发/修复；只报告，不修源码。
- 被审 HEAD：`a39383c85b85fffc83c5f5f67650f89472afb053`；基线：`85805c91a806a86b8aa5dac058009e5d969ada47`。
- 范围恰为 [app.py](<../../campus_backend/src/app.py>) 6 行变动、[config.py](<../../campus_backend/src/config.py>) 4 行新增、[xlsx_guard.py](<../../campus_backend/src/common/xlsx_guard.py>) 109 行、[test_school_import.py](<../../campus_backend/tests/test_school_import.py>) 330 行。合计 448 insertions / 1 deletion。统计、CSV/XLSX 业务解析及 3 端点未实施，**不作为本块漏做，不勾全任务**。
- 已加载 `flask-backend` / `markdown-mermaid-writing`；全文读取主仓[最新正式接力卡](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md>)（含第 123 行刚批准的存量管理路由测试最小增补）、本树[项目规范](<../plan/00-项目规范.md>)与[后端总纲](<../plan/backend/00-骨架与契约.md>)。被审四文件及公共测试夹具全文读取，截断部分续读；依赖和相关启动调用链按下述定位核验，不以搜索标题代替源码。

## 1. B1：顶层 Socket.IO 导入在 guard 前已启动两线程

**等级：阻断；现象及测试缺口归为同一个根因，不重复计数。**

### 1.1 真实调用链与证据

1. [src 包自举:8–14](<../../campus_backend/src/__init__.py#L8-L14>)先加载配置模块；这不是工厂加载实际 `app.config`。
2. [app.py:18](<../../campus_backend/src/app.py#L18>)顶层导入 Socket.IO 横切件，早于 [create_app:40–42](<../../campus_backend/src/app.py#L40-L42>)创建 Flask、加载实际配置、调用 guard。
3. [Socket.IO 模块:727](<../../campus_backend/src/common/socketio.py#L727>)执行 `gate = Gate(...)`；[Gate 构造:236–242](<../../campus_backend/src/common/socketio.py#L236-L242>)立即真实启动 `gate-reaper` 和 `gate-watchdog`。
4. [主入口:8–11](<../../campus_backend/main.py#L8-L11>)自己也在调用 factory 前导入 Socket.IO，因此**只后移工厂模块的顶层 import 不足以覆盖 main 真实入口**。

独立[观察脚本](</tmp/b5be2-guard-review.YM9GLWeJ/order_probe.py>)在导入工厂前包裹 `threading.Thread.start`，记录后仍调用原实现；没有替换线程为 no-op。使用环境开关 `True`、实际配置对象开关 `False` 调用非 TESTING 工厂，得到[原始证据](</tmp/b5be2-guard-review.YM9GLWeJ/order_probe.json#L1-L23>)：

```text
thread_starts = gate-reaper, gate-watchdog
两者：config_module_loaded=true，guard_module_loaded=false，factory_invoked=false
factory = rejected: defusedxml_flag_must_be_literal_True
捕获工厂异常后仍有 MainThread、gate-reaper、gate-watchdog
router_imported = false
```

这证明工厂确实拒绝无效配置、没有注册路由，但**不能证明“拒启前零后台启动”**。未宣称这些空闲线程已经写库或接收请求，也未将其夸大成已发生数据泄漏；与本块硬性前置顺序冲突本身已足以阻断。

```mermaid
flowchart TB
    accTitle: 当前门禁与线程启动次序
    accDescr: 配置模块自举之后，顶层 Socket.IO 导入先启动两个线程，实际应用配置和解析门禁随后才执行，违反要求的前置顺序。
    package_config[配置模块自举] --> module_import[顶层 Socket.IO 导入]
    module_import --> early_threads[Gate 启动两个线程]
    early_threads --> app_config[创建 Flask 并加载实际配置]
    app_config --> guard_check{解析门禁}
    guard_check -->|拒绝| fail_start[抛错停止工厂]
    guard_check -->|通过| router_extensions[导入路由并装配扩展]
```

**规范依据：**正式卡 [R8/B2:11](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L11>)、[R7:20–21](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L20-L21>)、[验收:147](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L147>)明确要求实际配置→guard→路由/线程/同步任务；[项目规范:563–565](<../plan/00-项目规范.md#L563-L565>)要求规范不符与测试缺失计阻断。

### 1.2 为什么现有测试全绿未抓住

[新测试:46](<../../campus_backend/tests/test_school_import.py#L46>)已导入工厂，直到 [80–99](<../../campus_backend/tests/test_school_import.py#L80-L99>)才布置显式扩展/蓝图/文件锁/三个启动入口与 router import 观察器。没有在任何应用导入前观察 `Thread.start`。`effects=[]` 只代表这些指定观察点没执行，不能代表没有其他线程。

测试将 Mongo 索引、向量 worker、订单 worker、同步任务替换成先断言 ready 再记账的同签名函数，能验证这些调用点的位置；`db.init_app`、蓝图及文件锁包装仍调用真实实现。问题不是这些桩把三个入口放行了，而是**遗漏模块导入的实际副作用**。测试还预导入服务模块，故不能独自证明全部业务导入链都受 guard 保护。

### 1.3 最小修复方向及已批准边界

优先采用**入口导入重排**，不改 Gate 生命周期：

- [app.py](<../../campus_backend/src/app.py>)：Socket.IO import 延至实际配置校验成功后；继续保证 router、扩展、所有注册及任务均在 guard 后。
- [main.py](<../../campus_backend/main.py>)：其 Socket.IO import 也必须延至 `create_app()` 成功之后或等价的后置位置；保留现有 `socketio.run` 参数、CLI/WSGI 的模块级应用暴露方式。
- [test_school_import.py](<../../campus_backend/tests/test_school_import.py>)：在新进程导入应用之前记录真实 `Thread.start`，增加 main、直接 factory、Flask CLI 应用发现入口正负测；拒启断言须覆盖“两线程尚未启动”，不是只看手写 effects。成功路径也必须证明实际配置/guard 已先执行。

相关顶层链已核： [responses](<../../campus_backend/src/common/responses.py#L3-L7>)→errors；[auth](<../../campus_backend/src/common/auth.py#L9-L18>)→redis_client/errors/model；[common 包](<../../campus_backend/src/common/__init__.py>)仅文档；[model:9–15](<../../campus_backend/src/model.py#L9-L15>)无反向依赖。这些链未间接导入 Socket.IO；路由链已经后置。因而对本项目受支持的 main / `flask --app main` / 直接 factory / `flask --app src.app:create_app`，上述入口重排是可行的最小方向，最终效果仍须修复后实测。无需为项目外任意直接导入 Socket.IO 模块的程序新增通用生命周期设计。

另一候选是把 Gate 启动改为惰性启用，但会触及 [E1 生产复用声明](<../../campus_backend/src/common/socketio.py#L14-L59>)、扩大线程生命周期验证面，**本轮不推荐、未获授权**。

**授权留痕：**主 agent 在本次审阅会话转达用户已批准新增 [main.py](<../../campus_backend/main.py>)“仅导入时序”白名单，联同原已授权 [app.py](<../../campus_backend/src/app.py>) / [test_school_import.py](<../../campus_backend/tests/test_school_import.py>)定点修复；禁止改 Gate 算法/生命周期、契约和依赖。该授权不是本报告已修复或已通过的证明，本审阅实例没有修改这些文件。

## 2. guard 分项实审账

| 项目 | 判定 | 证据与边界 |
| --- | --- | --- |
| 实际配置先行 | ✅ 局部通过 | [app:40–42](<../../campus_backend/src/app.py#L40-L42>)传实际配置；环境 True 而实际 False 拒绝。不能抵销 B1 的线程先启。 |
| guard 早于路由、扩展注册及三个显式任务 | ✅ 局部通过 | [app:42–103](<../../campus_backend/src/app.py#L42-L103>)、[router:26–68](<../../campus_backend/src/router.py#L26-L68>)；本块工厂内顺序正确。 |
| guard 早于所有后台线程 | ❌ B1 | 顶层 Socket.IO 链，见 §1。 |
| 配置唯一入口/精确字符串 | ✅ 通过 | [config:157–159](<../../campus_backend/src/config.py#L157-L159>)原样读取；[guard:88–90](<../../campus_backend/src/common/xlsx_guard.py#L88-L90>)仅字符串 `True`；不复用容错布尔。独立缺省与 Python bool True 负测均拒绝。 |
| 不洗白早期不安全导入 | ✅ 通过 | [guard:47–63](<../../campus_backend/src/common/xlsx_guard.py#L47-L63>)检查实际对象，不设置环境、不重载/修补依赖；[测试:40–44](<../../campus_backend/tests/test_school_import.py#L40-L44>)先 False 导入再改 True 仍拒绝。 |
| 缺包/实现身份异常拒启 | ✅ 通过 | [测试:286–300](<../../campus_backend/tests/test_school_import.py#L286-L300>)真实 factory，具体原因及退出码断言；MetaPathFinder 模拟缺包，不是真卸包。 |
| 每实际 worker / preload | ⚠️ 建议 S1 | 新 exec 各自执行 factory；已初始化 Python fork 退出 78。仅单应用进程受支持，不把两个测试子进程当作多 worker 部署验收。边界见 §4。 |
| CSV 一次设置/锁/同值幂等 | ✅ 通过 | [guard:19–23、76–101](<../../campus_backend/src/common/xlsx_guard.py#L19-L101>)锁内设置 2097152，仅首次；[测试:128–141、190–208](<../../campus_backend/tests/test_school_import.py#L128-L208>)首次并发 32 次只设置一次、重复校验不设置、131072/131073/近 2MiB 字段后仍可读正常行。应用所有线程前置仍受 B1 阻断。 |
| CSV 篡改后停止/告警/不修复 | ✅ 通过 | [guard:31–36、66–73、104–109](<../../campus_backend/src/common/xlsx_guard.py#L31-L109>)critical + 永久毒化；[测试:162–189](<../../campus_backend/tests/test_school_import.py#L162-L189>)恢复外部数值也不能恢复运行。 |
| ready 接口真实有效 | ✅ 通过 | 不初始化不放行、重核 PID/CSV/XML；独立 XML iterparse 篡改后拒绝，恢复引用后仍 poisoned，见[探针证据](</tmp/b5be2-guard-review.YM9GLWeJ/probes.json#L26-L30>)。不是空 helper。 |
| 不同配置/重复/并发 | ✅ guard 检查通过 | 每次锁内重验配置与 XML；独立第二配置 False 拒绝且永久毒化；首次/幂等并发测的是 helper，不冒称完成真实并发 Flask 工厂全装配测试。真实重复工厂另测。 |
| 既有配置兼容性 | ⚠️ 建议 S2 | 原 TestConfig 继承 Config，因此测试/迁移/普通启动现在都要求精确开关；没有 TESTING 或迁移绕过。模板及说明未同步，见 §4。 |

### 2.1 已装依赖的真实解析语义

已读本树安装源码，不只看版本/布尔值：

- [openpyxl XML 选择:22–42](<../../campus_backend/.venv/lib/python3.12/site-packages/openpyxl/xml/__init__.py#L22-L42>)：两个环境开关只有精确 `True` 生效；defusedxml 库缺失则 False。openpyxl 默认可把缺省视为 True，但本项目 guard 的实际配置缺省为空，仍拒启。
- [functions:13–42](<../../campus_backend/.venv/lib/python3.12/site-packages/openpyxl/xml/functions.py#L13-L42>)：LXML=False 时 fromstring 与 iterparse 都直接绑定 defusedxml；LXML=True 时 fromstring 是 `partial(lxml.etree.fromstring, parser=XMLParser(resolve_entities=False))`，iterparse 仍按 DEFUSEDXML 选择。
- [defusedxml common:88–129](<../../campus_backend/.venv/lib/python3.12/site-packages/defusedxml/common.py#L88-L129>)：fromstring 每次创建解析器、feed/close；iterparse 默认创建解析器再交给底层，异常需**消费迭代器**才充分暴露。默认 `forbid_dtd=False`、`forbid_entities=True`、`forbid_external=True`，**不是一概禁止 DOCTYPE**；若调用方显式提供 parser，iterparse 不再新建防护解析器。
- [DefusedXMLParser:79–131](<../../campus_backend/.venv/lib/python3.12/site-packages/defusedxml/ElementTree.py#L79-L131>)在 Expat EntityDecl / UnparsedEntityDecl / ExternalEntityRef handler 抛专门异常；[纯 Python 类提取:36–73](<../../campus_backend/.venv/lib/python3.12/site-packages/defusedxml/ElementTree.py#L36-L73>)解释实际底层，不把标准库 C parser 与该实现混为一谈。
- [ExcelReader:133–147](<../../campus_backend/.venv/lib/python3.12/site-packages/openpyxl/reader/excel.py#L133-L147>)分别用 fromstring 读 manifest、用 sharedStrings reader 读文本；[strings:10–24](<../../campus_backend/.venv/lib/python3.12/site-packages/openpyxl/reader/strings.py#L10-L24>)及[worksheet reader:154–176](<../../campus_backend/.venv/lib/python3.12/site-packages/openpyxl/worksheet/_reader.py#L154-L176>)调用 iterparse 不传自定义 parser；[read_only:46–50、77–85](<../../campus_backend/.venv/lib/python3.12/site-packages/openpyxl/worksheet/_read_only.py#L46-L85>)同链。

[现有 XML 样本测试:223–239](<../../campus_backend/tests/test_school_import.py#L223-L239>)对 fromstring 及 `list(iterparse(...))` 两路径测试 XXE/嵌套实体，使用真实解析器、字节流和禁网钩子。**这只是 XML 解析函数级测试，不是恶意 XLSX 包 / ZIP 上限 / HTTP 6001 实证**。这些业务矩阵未实施，待整体接力验收；不能用当前两个小 XML 样本虚勾。

## 3. 项目任务级全清单逐项回执

以下“通过”只指本块增量或明确写出的回归边界，不是全仓重新认证；“不涉及”不是漏验。

| 清单项 | 本块判定 | 定位及说明 |
| --- | --- | --- |
| 视图写 SQL/业务 | ➖ 不涉及 | 四文件不含新视图/业务 SQL；[guard:12–109](<../../campus_backend/src/common/xlsx_guard.py#L12-L109>)仅运行时门禁。 |
| service 返回 Response | ➖ 不涉及 | 无 service 改动；[guard:76、104](<../../campus_backend/src/common/xlsx_guard.py#L76-L109>)返回 None 或抛专门异常，不返回 HTTP 对象。 |
| db 实例位置 | ✅ 通过 | [model:14–15](<../../campus_backend/src/model.py#L14-L15>)唯一实例；[app:21、50](<../../campus_backend/src/app.py#L21-L50>)只导入/初始化。 |
| model 反向依赖 | ✅ 增量通过 | [model:9–15](<../../campus_backend/src/model.py#L9-L15>)底层导入未变；新 guard 不引 model/业务模块。 |
| 路由堆单文件 | ➖ 不涉及 | 无新增路由；[router:7–23](<../../campus_backend/src/router.py#L7-L23>)既有按资源分拆不变。 |
| routes import app | ✅ 增量通过 | 本块仅 [app:44](<../../campus_backend/src/app.py#L44>)局部导入 router，不增加反向边。 |
| 散落 os.getenv | ✅ 通过 | 新读取只在 [config:159](<../../campus_backend/src/config.py#L159>)；guard 的 os 仅 PID/fork/FD；[model:25–39](<../../campus_backend/src/model.py#L25-L39>)既有 prefix 例外有明确说明，不是本块新违规。 |
| .env 入 git | ✅ 通过 | `git ls-files '*.env' '.env' 'campus_backend/.env'` 无输出；[config:22–24](<../../campus_backend/src/config.py#L22-L24>)读取本地配置不改变跟踪状态。 |
| API 路径 | ✅ 既有范围通过；新 API 不涉及 | [既有精确路径断言:201–231](<../../campus_backend/tests/test_admin_routes.py#L201-L231>)独立重跑通过，13 path 保持。 |
| API 方法 | ✅ 既有范围通过；新 API 不涉及 | 同上 15 operation 与冻结契约集合全等；不是“15 path”。本块无新增 3/3。 |
| HTTP/业务状态码 | ✅ 既有范围通过 | [admin 越权矩阵:31–48](<../../campus_backend/tests/test_admin_routes.py#L31-L48>)与[重名回归:100–176](<../../campus_backend/tests/test_admin_routes.py#L100-L176>)通过；[app 错误处理:139–204](<../../campus_backend/src/app.py#L139-L204>)零 diff，启动错误不伪装 HTTP 导入错误。未重跑完整错误映射套件。 |
| 响应结构 | ✅ 增量/抽样通过 | [响应封装:13–32](<../../campus_backend/src/common/responses.py#L13-L32>)不变；[HTTP 冒烟:59–80](<../../campus_backend/tests/test_admin_routes.py#L59-L80>)通过。无新响应承诺。 |
| 分页 | ➖ 无变更；既有抽样通过 | [管理队列分页断言:66–68](<../../campus_backend/tests/test_admin_routes.py#L66-L68>)通过；未新增分页或修改默认/上限。 |
| 403/404 语义 | ✅ 增量通过；403 有回归 | [auth:87–115](<../../campus_backend/src/common/auth.py#L87-L115>)准入/角色不变，测试覆盖既有 admin 403；本块无跨校查询、未把404全域复验算入。 |
| school 缓存作用域 | ➖ 不涉及 | [guard:12–109](<../../campus_backend/src/common/xlsx_guard.py#L12-L109>)无缓存/学校查询；[auth:29–36](<../../campus_backend/src/common/auth.py#L29-L36>)既有 scoped_key 不改。 |
| bcrypt 密码 | ➖ 不涉及 | 门禁不接触密码；[夹具:454–456](<../../campus_backend/tests/conftest.py#L454-L456>)继续经既有 hash_password 造数，不引入明文持久化。 |
| 上传类型/后缀 | ➖ 不涉及业务上传 | 正式卡[导入约束:80–85](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L80-L85>)待后续业务实现；本块不调用图片上传件。 |
| 上传 MIME | ➖ 不涉及 | 正式卡[独立导入规则:118](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L118>)明确非图片、无魔数要求，不擅自追加图片校验。 |
| 上传大小 | ✅ CSV 运行时上限；流上限不涉及 | [guard:19](<../../campus_backend/src/common/xlsx_guard.py#L19>)为 **2MiB**；[config:247](<../../campus_backend/src/config.py#L247>)图片 5MB 不变。CSV 字段字符上限不是文件字节限额，实际输入流≤2MiB 仍待实现。 |
| 上传哈希/落盘 | ➖ 不涉及 | 正式卡[118](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L118>)规定内存读后即弃，不套图片哈希落 uploads 流程。 |
| ORM 参数化 | ➖ 不涉及 | [guard](<../../campus_backend/src/common/xlsx_guard.py>)没有数据库操作；唯一变化是工厂装配顺序。 |
| admin 角色 | ✅ 既有范围通过；新接口不涉及 | [auth:104–115](<../../campus_backend/src/common/auth.py#L104-L115>)不变，既有 15 operation 学生拒绝测试通过；新三接口尚未挂载。 |
| 测试主/异常路径 | ❌ B1 覆盖缺口 | [新测试:276–330](<../../campus_backend/tests/test_school_import.py#L276-L330>)包含主路径、缺包/错开关/预导入/篡改；遗漏真实顶层线程，必须补。 |
| 断言判别力 | ❌ B1 范围不足 | [reason/exit/effects 断言:296–300](<../../campus_backend/tests/test_school_import.py#L296-L300>)非恒真，CSV 不修复、fork 子代码99也具判别力；但 effects=[] 无法代表所有副作用。 |
| 真实库签名同构 | ✅ guard 范围通过 | 解析器使用真实身份和真实 parse；[桩:88–91](<../../campus_backend/tests/test_school_import.py#L88-L91>)分别对应[ensure_indexes()](<../../campus_backend/src/services/events_subscribers.py#L45>)、[start_worker(app)](<../../campus_backend/src/services/vector_retry_worker.py#L122>)、[订单 start_worker(app)](<../../campus_backend/src/services/order_timeout_sweeper.py#L29>)、[run_startup_tasks()](<../../campus_backend/src/services/upload_service.py#L103>)。这不是全库 fake-Mongo/Chroma 真实性认证。 |
| 测试隔离无副作用 | ✅ 数据/文件隔离；❌ 启动观察缺口 B1 | [子进程配置:246–270](<../../campus_backend/tests/test_school_import.py#L246-L270>)隔离标识、SQLite、临时上传目录；[夹具:56–78、392–409](<../../campus_backend/tests/conftest.py#L56-L78>)和 autouse 外部桩。独立运行额外在 Python 启动期禁网；未对真实库写入。线程提前启动不能被“数据隔离通过”掩盖。 |

## 4. 开发裁量与部署兼容性（与阻断分开）

### 4.1 LXML=True：当前分项接受 fail-closed，不宣称该路径安全

[guard:58–63](<../../campus_backend/src/common/xlsx_guard.py#L58-L63>)将 LXML=True 整体拒启。独立裁定：**符合正式卡“实现不可证则失败”的保守边界**；当前已装环境 LXML=False，未出现已有受支持 LXML 功能回归证据，不要求本块实现一个当前未部署的分支。安装源码确有 `resolve_entities=False` 的 lxml parser 路径，但源码存在不等于已证明所有 XLSX 读路径和恶意文件安全。

[测试:103–112](<../../campus_backend/tests/test_school_import.py#L103-L112>)只是将两个标志改为 True 验证拒启，**不是加载实际 lxml 后的恶意 XLSX 验收**。以后启用 LXML 需要独立核查/样本和用户裁定；本轮既未安装 lxml，也未设置 `OPENPYXL_LXML=False` 偷换环境绕过。

### 4.2 S1：全 Python fork 退出的作用域须明确接受

**判定：建议/部署取舍，不追加为本块阻断。**

既有[管理模块部署约束:112](<../plan/backend/05-管理模块.md#L112>)已禁止 reloader/fork/多 worker，保留同机单应用进程、多请求/后台线程；[Socket.IO:8–10](<../../campus_backend/src/common/socketio.py#L8-L10>)也限定 threading 单进程。因此没有证据说明本 guard 破坏了一个已获支持的多 worker/fork 部署。主入口旧注释提及将来换 gunicorn/eventlet，不等于当前批准该运行模式。

| 边界 | 独立核验及结论 |
| --- | --- |
| 注册时间 | [guard:85–100](<../../campus_backend/src/common/xlsx_guard.py#L85-L100>)首次通过配置/XML 验证后、CSV 设置前注册。不是模块导入即覆盖所有 fork。 |
| 重复/并发 | 独立32次并发初始化观察到注册仅1次；已初始化重复 factory 不重复注册。见[registration_once](</tmp/b5be2-guard-review.YM9GLWeJ/probes.json#L32-L36>)。 |
| 毒化/初始化异常 | 初次开关/XML失败时尚未注册，但状态 poisoned，继续 factory 拒绝；注册后的 CSV 初始化失败保留 hook、永久毒化。不会恢复原全局值重试。 |
| 初始化竞态 | 独立 barrier 暂停 XML 检查（锁已持有、hook 未注册）后 fork：子进程调用初始化继承锁，直到测试2秒 alarm 以42终止；**不是78、不是已覆盖的安全成功**。暂停于 hook 已注册而 CSV 尚未设置时 fork 则退出78。见[两项证据](</tmp/b5be2-guard-review.YM9GLWeJ/probes.json#L38-L48>)。在本项目本来禁止的“初始化中 fork”边界内记限制，不强加支持该模式。 |
| 子进程清理 | [回调:39–44](<../../campus_backend/src/common/xlsx_guard.py#L39-L44>)只写fd2并 finally `_exit(78)`，不获取 guard/logging 锁、不执行 Python finally/atexit；OS回收该子进程FD，不应显式 unlock 共享父锁。已有 stderr关闭负测通过。未声称能应对任意恶意阻塞stderr/其他库先注册的卡死回调。 |
| 父锁与 fresh exec | 独立用临时锁观察：fork 子退出后父 flock 仍有效；fresh subprocess exec 能重新校验、不能抢父锁；FD非 inheritable只是exec边界，**CLOEXEC不是fork安全证明**。见[证据](</tmp/b5be2-guard-review.YM9GLWeJ/probes.json#L50-L54>)。 |
| 非worker Python fork | 不识别子进程用途，普通 `os.fork()` 子进程也退出78，包括该子进程本想再 exec 的情形；不是只拦 gunicorn worker。对未来第三方 multiprocessing/fork 消费者有兼容性影响，应交用户确认而非隐瞒。 |
| fresh subprocess / reload | 本树已测 subprocess fresh exec 可行。Flask reload 可能走新 exec，但**项目部署依旧禁止 reloader**，未启动重载服务器实测；不将此项解读成放宽既有单实例约束。 |
| C层fork/其他WSGI模型 | `os.register_at_fork` 不等于操作系统级禁止所有fork；C扩展不调用Python钩子、绕过factory继承app等未证明模式不在支持边界，禁止据本测试宣称安全。当前项目没有已支持且依赖这类进程创建的证据，不要求覆盖项目外任意敌意进程。 |

后续运行导入服务须调用 ready；PID/poison 检查不能替代部署只运行获支持入口的纪律。guard 没有从外部自动识别所有服务器模式的能力。

### 4.3 S2：新增启动前提已入卡，但配置模板/惯用命令仍需同步

**判定：建议，留待获授权的配置/说明维护；本轮不扩大白名单。**

[配置模板](<../../campus_backend/.env.example>)尚无 `OPENPYXL_DEFUSEDXML=True`；[README:143–156](<../../campus_backend/README.md#L143-L156>)仍给不带该变量的测试/迁移命令；[TestConfig:56–64](<../../campus_backend/tests/conftest.py#L56-L64>)仅继承 Config，不单独补值。缺省配置现在会拒启，连既有测试和迁移 CLI 也受影响——这不是可忽略的透明改动。

精确开关依赖已明确登记于正式卡 R7/R8，故拒绝缺省本身是**预期 fail-closed**，不是把它判成应放宽的回归；但不能用“本次命令注入了 True、禁用了 dotenv”冒称部署模板已完成同步。应由主 agent 登记/协调后续说明维护，而不是开发擅改白名单。现有依赖声明和锁文件均在基线，未发现新包；[pyproject:11、20](<../../campus_backend/pyproject.toml#L11-L20>)、[锁:403–408](<../../campus_backend/uv.lock#L403-L408>)与[锁:1045–1053](<../../campus_backend/uv.lock#L1045-L1053>)对应 defusedxml 0.7.1 / openpyxl 3.1.5。

## 5. 接力卡八条审查重点及第0条分账

| 卡项 | 判定 | 本块回执与定位 |
| --- | --- | --- |
| 0 迁移/契约核验 | ➖ 迁移操作不涉及；开发证据已读 | [开发迁移证据](</tmp/b5be2-guard.H66TNgWN/migration.json>)记18表、revision、前缀/FK及17业务表空；本轮不重跑、不回滚、不连接MySQL复验，不替代历史行回填/空库三段重放。 |
| 1 聚合性能 | ➖ 不涉及本块，待整体 | 正式卡[152](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L152>)；统计尚未实施，无SQL计数/EXPLAIN/P95通过声明。 |
| 2 统计口径 | ➖ 不涉及本块，待整体 | 正式卡[153](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L153>)；不虚勾GMV状态/创建日/快照语义。 |
| 3 导入健壮性 | ❌ 启动安全 B1；✅ 已述XML/CSV helper；其余不涉及 | 正式卡[154](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L154>)；§2分账，ZIP流验证/巨型表/纯文本入库/业务失败码均待后续。 |
| 4 部分成功事务 | ➖ 不涉及本块，待整体 | 正式卡[155](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L155>)；无SAVEPOINT/唯一键匹配/日志同commit实现，未以缺失阻断第0块。 |
| 5 接力基线 | ✅ 本块范围通过 | git祖先核验为真；基线合并历史含 `cf048961` 后端G1、`951d47ae` 前端G1及`85805c91`学校PUT已审修复。四文件diff无admin_log_service/既有业务改动，仅工厂配置获准例外；卡依据[156](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L156>)。此为代码历史核对，不代替重新批准G1。 |
| 6 6001/9001 | ➖ 不涉及本块，待整体 | 正式卡[157](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L157>)；启动抛 ImportRuntimeError，不混写为请求6001或9001。 |
| 7 契约对齐 | ➖ 新三接口不涉及；✅ 旧13path/15op回归 | 正式卡[158](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L158>)；SchoolImportResult/days待实施。刚批准的[管理路由测试最小增补:123](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L123>)属于后续三端点交付，本块保持旧测试原样，不能提前改成18op/16path。 |
| 8 测试质量 | ❌ B1；其余按验证层次记账 | 正式卡[159](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L159>)；本块真实factory/函数级XML都有，未构造XLSX归后续；负向原因断言有效，但必须补导入前真实线程观察。 |

## 6. 独立验证、开发证据与未做事项

### 6.1 独立执行结果

| 验证 | 本次结果 | 不可外推的边界 |
| --- | --- | --- |
| 新25项guard + 既有13项admin路由 | **38 passed，68.85s**；[日志](</tmp/b5be2-guard-review.YM9GLWeJ/pytest.log>) | 不是开发211项重跑，不是全pytest。 |
| 额外9个隔离探针 | 9个脚本均正常完成，见[结果](</tmp/b5be2-guard-review.YM9GLWeJ/probes.json>) | 其中初始化前fork明确复现继承锁停滞，不写“9项安全全过”。 |
| 无效实际配置 + 全局真实Thread.start观察 | **B1复现**，观察脚本退出0表示捕获预期缺陷；[证据](</tmp/b5be2-guard-review.YM9GLWeJ/order_probe.json>) | 不是门禁通过。 |

计数口径：25个新增pytest case中，24个涉及真正factory，1个只验证未初始化的ready helper；并发初始化两个case中的32次调用是 helper，不是32个真实factory。额外9个探针中5个场景调用真实factory（第二配置场景调用两次），4个测试helper/fork边界；另独立线程观察调用一次真实factory。未把仅helper结果计作完整应用启动。

运行本树 `.venv/bin/python`，没有 uv run/sync/install；使用全新唯一临时目录。父进程以 `env -i` 清除生产继承，再显式设置 `DB_TABLE_PREFIX=b5be2-`、`REDIS_DB_BASE=8`、`MONGO_DB=campus_market_b5be2`、`CHROMA_COLLECTION_SUFFIX=b5be2`、端口5020、临时上传路径；存储/Embedding地址指向回环未使用端口，凭据为测试占位，SQLite仅内存。`OPENPYXL_DEFUSEDXML=True`、`PYTHON_DOTENV_DISABLED=1`、`PYTHONDONTWRITEBYTECODE=1`。缺省开关负测仅在子进程显式移除该项，其余隔离不变。

[sitecustomize](</tmp/b5be2-guard-review.YM9GLWeJ/sitecustomize.py>)在Python启动期安装审计钩子，禁止 socket connect/DNS/sendto/sendmsg/bind；父pytest及所有fresh子进程继承，不依赖事后把一个数据库地址改掉。没有真实网络服务/监听，没有连接int5的5030或Redis12–15。pytest关闭插件自动加载及cacheprovider，临时文件全部留在新目录；未撤销既有autouse外部桩。

核心命令（工作目录为后端目录，完整隔离前缀按上一段）：

```bash
.venv/bin/python -m pytest -p no:cacheprovider -q \
  tests/test_school_import.py tests/test_admin_routes.py \
  --basetemp=/tmp/b5be2-guard-review.YM9GLWeJ/pytest
.venv/bin/python /tmp/b5be2-guard-review.YM9GLWeJ/probes.py
.venv/bin/python /tmp/b5be2-guard-review.YM9GLWeJ/order_probe.py
```

本轮**未做源码变异测试**，没有复制/编辑生产源码或依赖，也没有可写硬链接副本；探针仅在独立进程内包装函数/设barrier/替换运行时对象，脚本都在临时目录。未运行完整pytest、独立ruff、迁移runner或任何写库/清数据操作；未开服务器、未执行Docker启停/ps/reset/clean，未删除历史证据。main和Flask CLI完整入口的修复后验证列为B1复审条件，不冒称本轮已真实完整启动过它们。

### 6.2 开发证据只作开发证据

已读取[results](</tmp/b5be2-guard.H66TNgWN/results.json>)、[regression2日志](</tmp/b5be2-guard.H66TNgWN/regression2.log>)、[migration全文](</tmp/b5be2-guard.H66TNgWN/migration.json>)、[postflight](</tmp/b5be2-guard.H66TNgWN/postflight.json>)：

- 最终开发报告 **25新增+186既有=211 passed**、ruff绿；保留首轮上传锁夹具失败、stderr未恢复致退出120的第二次失败，以及迁移runner命令语法首错。没有把历史失败抹掉。
- 开发迁移证据为真实upgrade18表、revision `d5f1a2b3c4e5`、17业务表0行；runner仅将 `ensure_indexes` 替换以隔离外部启动。**不等于普通CLI完整外部启动通过**，不等于历史数据回填/降级/重放已验证。
- 开发postflight记录Redis8–11空、Mongo库不存在、Chroma集合无、5020关闭及锁已释放；本轮不重连复验、不清理开发数据。

## 7. 收口与同源复审条件

1. 当前仅 **B1** 阻断；由原开发在已获批准的最小入口白名单内修复，审阅员不代修。两项建议不被暗中升级为生产级强化任务。
2. 同源复审必须核：main及factory/Flask CLI发现链；任何真实 `Thread.start` 均在实际配置与guard成功后；缺包、精确开关失败、预导入不安全时零后台启动；成功路径Socket.IO运行参数不变、既有API不回归；重复/并发及fork限制仍如实分账。
3. 本报告是唯一仓库写入与唯一提交内容。后台 `bash-c756df6c82204cec`（38项pytest）和 `bash-48e8dd5a313f43b2`（9探针）均结束exit0并收取；线程观察同步命令exit0，所有测试子进程已等待回收，未留运行服务器。
4. 提交后核工作树干净，停止写入并释放owner，等待同源复审。**本块未通过；不存在 b5be2 完整T1/整批/G1/G2/G3放行结论。**
