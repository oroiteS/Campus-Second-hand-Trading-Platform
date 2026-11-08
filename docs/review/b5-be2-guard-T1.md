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

---

## 8. 同源 R2 追加记录（2026-11-08）

**角色：接力安全门禁同源复审员。结论：第0块 guard 分项通过；B1 已关闭，新增阻断 0，待处置建议 0。S1 按用户接受限制结案，S2 已同步并核验。此结论不等于 b5be2 完整任务级通过，不放行统计/导入业务、批次或 G1/G2/G3。**

本节只追加；上文 T1 历史结论、实测和限制全部保留，适用其标记的 `a39383c8` 源码版本，历史源码行号不因本次变动改写。当前定位以下文为准。

### 8.1 被审增量与授权

- R2 被审 HEAD：`e72ccddb2cd13d2dc77c1f119c3e00bb95b3b37d`，相对 T1 报告提交 `2b2ad3285817d4b73dc7212680745664bc06ee4b`，恰为两个独立提交、五文件。
- `8c24f562fe538e0966fa6413e063da3f03b07039`：仅 [main](<../../campus_backend/main.py>) / [app](<../../campus_backend/src/app.py>) / [导入测试](<../../campus_backend/tests/test_school_import.py>)，228+/3-；其中测试新增224行。`e72ccddb2cd13d2dc77c1f119c3e00bb95b3b37d`：仅[配置模板](<../../campus_backend/.env.example>) / [README](<../../campus_backend/README.md>)，21+/6-。
- 已读取五文件全部增量、新测试完整代码及开发证据；主仓[正式卡:161–168](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L161-L168>)明确授权入口重排、S1限制接受和S2两文件同步。未借建议扩大修复范围。
- `git diff --exit-code` 核明 guard、Gate、配置代码、router/model/routes/services、公共测试夹具、依赖与契约均无此次改动。未修改 Socket.IO 运行参数或 Gate 算法/生命周期。

### 8.2 B1 关闭证据与测试判别力

修后 [app:39–44](<../../campus_backend/src/app.py#L39-L44>)按 **实际 Flask 配置→原 guard 成功→Socket.IO 模块→router** 执行；[main:8–14](<../../campus_backend/main.py#L8-L14>)保留模块级应用创建，将自己的 Socket.IO import 放到 `main()` 内。只有这两个入口时序改动，没有给异常开关加默认放行。

```mermaid
flowchart LR
    accTitle: R2 修复后的启动门禁
    accDescr: 入口首先创建应用加载实际配置，真实门禁通过后才导入并启动 Gate 线程及装配路由；失败不导入 Socket.IO，成功的 main 再使用已有实例运行。
    entry[入口或 Flask 应用发现] --> config[实际应用配置]
    config --> guard{真实 guard}
    guard -->|拒绝| stop[零线程拒启]
    guard -->|通过| sio[导入 Socket.IO 并启动 Gate]
    sio --> routes[路由与扩展装配]
    routes --> main[main 使用已有实例运行]
```

| B1关闭条件 | R2回执与证据 |
| --- | --- |
| 观察先于项目导入，线程不伪造 | ✅ [测试:353–378](<../../campus_backend/tests/test_school_import.py#L353-L378>)在任何 `src` 导入前安装观察器，执行原 `Thread.start`；成功路径还查线程真实存活，不是 no-op。 |
| 真实 guard 与实际配置 | ✅ [测试:409–420](<../../campus_backend/tests/test_school_import.py#L409-L420>)校验入参为 Flask Config，调用原初始化函数，只有正常返回才置成功；观察到线程时再查 ready。环境True/实际配置False必须拒绝。 |
| main 自己的提前导入也会被发现 | ✅ [测试:445–461](<../../campus_backend/tests/test_school_import.py#L445-L461>)每个独立子进程入口前确认 app/socketio/router/services 未加载；直接 import main 及 CLI发现main都走真实模块。即使 app 已修，若 main 又在 factory 前导入 Socket.IO，失败矩阵仍会记录线程而失败，不会被父pytest缓存遮蔽。 |
| main 内第二次导入和 run 参数 | ✅ [测试:469–485](<../../campus_backend/tests/test_school_import.py#L469-L485>)成功装配后调用真实 `module.main()`，只替换最终 `socketio.run` 边界以禁监听，断言同一app、host/5020/debug/allow_unsafe_werkzeug原参数。此时局部import复用已初始化模块；不宣称实际服务已启动。 |
| Flask CLI 确为真实发现机制 | ✅ [测试:458–461](<../../campus_backend/tests/test_school_import.py#L458-L461>)使用实际 `ScriptInfo.load_app()`；已读安装库 [load_app:333–349](<../../campus_backend/.venv/lib/python3.12/site-packages/flask/cli.py#L333-L349>) / [locate_app:241–264](<../../campus_backend/.venv/lib/python3.12/site-packages/flask/cli.py#L241-L264>)，不是伪factory。仅证明应用发现/装配，不是执行迁移命令、CLI完整命令栈或外部服务连通。 |
| 不提前缓存业务链 | ✅ [测试:422–447](<../../campus_backend/tests/test_school_import.py#L422-L447>)用真实loader执行模块后，仅替换 `ensure_indexes()`；没有事先导入业务服务。迁移窗口=1关闭三个已有任务入口，原25例仍验证其非迁移窗口下的装配次序。 |
| 四入口×五场景断言 | ✅ [测试:500–554](<../../campus_backend/tests/test_school_import.py#L500-L554>)：4正常、16异常。正常恰有两条真实Gate线程且均在guard后；异常为具体原因、零线程、零索引/运行调用。缺包是import finder模拟，不是卸包。 |
| 线程清理没有抹掉早启证据 | ✅ [测试:486–494](<../../campus_backend/tests/test_school_import.py#L486-L494>)先保留启动记录，再Gate.stop/join，断言回收；不能用“已停止”伪装“从未早启”。旧25例新增 [atexit:24–31](<../../campus_backend/tests/test_school_import.py#L24-L31>)，失败回收退出71，避免Python忽略atexit异常造成假绿。 |
| 原独立缺陷探针复演 | ✅ [R2原始结果](</tmp/b5be2-guard-r2-review.w9fn8dE9/order_probe.json>)：`thread_starts=[]`，拒绝原因不变，仅MainThread存活，socketio/router均未导入。沿用T1观测点，改为要求修后零早启；未改生产源码。 |

开发[red日志的20项失败摘要](</tmp/b5be2-guard-b1.nQHS99Q0/red.log#L1170-L1191>)及全部失败断言已核：4正常因 `guard_passed=False`，16异常因线程非空，而非隔离/清理失败；[green日志](</tmp/b5be2-guard-b1.nQHS99Q0/green.log>)为231passed/124.31s。以上是**开发红绿证据**，不冒称独立复跑231或独立做了源码变异。

### 8.3 原 guard 分项逐条复核

| 原分项 | R2状态与定位 |
| --- | --- |
| 实际配置先行 | ✅ [app:39–41](<../../campus_backend/src/app.py#L39-L41>)；新四入口实际False矩阵均拒绝。 |
| 路由/扩展/三个任务后置 | ✅ [app:43–103](<../../campus_backend/src/app.py#L43-L103>)顺序不倒退；原25例重跑。 |
| 所有受审入口后台线程后置 | ✅ B1关闭，见§8.2；仅指受支持入口，不含任意外部程序直接导入横切件。 |
| 配置唯一入口/精确字符串 | ✅ [config:157–159](<../../campus_backend/src/config.py#L157-L159>)、[guard:88–90](<../../campus_backend/src/common/xlsx_guard.py#L88-L90>)不变；原6开关反例和新实际False矩阵通过。 |
| 不洗白不安全预导入 | ✅ [新矩阵:387–391、506](<../../campus_backend/tests/test_school_import.py#L387-L391>)及旧用例通过。 |
| 缺包/实现身份异常拒启 | ✅ [旧负测:295–309](<../../campus_backend/tests/test_school_import.py#L295-L309>)及新两类缺包×4入口通过。 |
| 每worker/preload限制 | ✅ 限定模式内；[fresh exec:330–339](<../../campus_backend/tests/test_school_import.py#L330-L339>)与已注册fork拒绝通过；S1接受不放宽部署边界。 |
| CSV一次设置/锁/幂等 | ✅ [guard:85–101](<../../campus_backend/src/common/xlsx_guard.py#L85-L101>)零diff；旧并发/边界用例重跑。 |
| CSV篡改停止/毒化/不修复 | ✅ [测试:171–198](<../../campus_backend/tests/test_school_import.py#L171-L198>)重跑通过。 |
| ready真实校验 | ✅ [guard:104–109](<../../campus_backend/src/common/xlsx_guard.py#L104-L109>)不变；新真实线程开始前调用、旧未初始化反例通过。T1额外XML恢复仍毒化探针本轮未另重复，不更改原证据属性。 |
| 不同配置/重复/并发 | ✅ 原重复factory和helper并发用例重跑；[测试:199–210](<../../campus_backend/tests/test_school_import.py#L199-L210>)仍不可表述为并发完整factory装配。 |
| 既有配置前提一致性 | ✅ S2关闭；精确开关继续适用于TESTING/迁移，见§8.5。 |
| 真实XML语义及LXML | ✅ 原[XML函数级测试:232–248](<../../campus_backend/tests/test_school_import.py#L232-L248>)重跑；LXML=True仍保守拒启，未增加实际LXML/XLSX/ZIP样本验证承诺。 |

### 8.4 原任务级清单逐项增量回执

本轮只重核五文件修复及接缝，未变更项沿用T1证据，不把“无diff”写成“全仓再测”。

| 原清单项 | R2回执 |
| --- | --- |
| 视图写SQL/业务 | ➖ 不涉及，仍无视图改动；[app:39–44](<../../campus_backend/src/app.py#L39-L44>)仅装配。 |
| service返回Response | ➖ 不涉及；[main:13–26](<../../campus_backend/main.py#L13-L26>)无服务/响应新逻辑。 |
| db实例位置 | ✅ [app:20、50](<../../campus_backend/src/app.py#L20-L50>)继续导入原model实例，无新增。 |
| model反向依赖 | ✅ [model](<../../campus_backend/src/model.py>)零diff，无新增反向边。 |
| 路由堆单文件 | ➖ 不涉及；[router](<../../campus_backend/src/router.py>)零diff。 |
| routes import app | ✅ 仅[app局部导入router:44](<../../campus_backend/src/app.py#L44>)，没有反向边。 |
| 散落os.getenv | ✅ [配置唯一读取:159](<../../campus_backend/src/config.py#L159>)不变；入口修复不读新环境。 |
| 环境文件入git | ✅ 仅授权[模板:18–21](<../../campus_backend/.env.example#L18-L21>)，未跟踪真实环境配置；未加入凭据。 |
| API路径 | ✅ [既有13path精确断言:201–231](<../../campus_backend/tests/test_admin_routes.py#L201-L231>)独立重跑。 |
| API方法 | ✅ 同一[15operation集合断言](<../../campus_backend/tests/test_admin_routes.py#L201-L231>)通过；三接力端点仍不涉及。 |
| HTTP/业务状态码 | ✅ 既有[admin权限反例:31–48](<../../campus_backend/tests/test_admin_routes.py#L31-L48>)与[异常映射抽样:100–176](<../../campus_backend/tests/test_admin_routes.py#L100-L176>)通过；未扩称全错误套件独立复验。 |
| 响应结构 | ✅ 既有[HTTP冒烟:59–80](<../../campus_backend/tests/test_admin_routes.py#L59-L80>)通过，响应生产代码零diff。 |
| 分页 | ✅ 既有[队列分页:66–68](<../../campus_backend/tests/test_admin_routes.py#L66-L68>)抽样通过，无新分页。 |
| 403/404语义 | ✅ 增量无改变；上述403测试重跑，404全域仍未新增认证；[auth](<../../campus_backend/src/common/auth.py>)零diff。 |
| school缓存作用域 | ➖ 不涉及；[auth](<../../campus_backend/src/common/auth.py>)、各服务零diff。 |
| bcrypt密码 | ➖ 不涉及；[原造数hash入口](<../../campus_backend/tests/conftest.py#L454-L456>)未改。 |
| 上传类型/后缀 | ➖ 不涉及业务；[正式卡:118](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L118>)后续执行。 |
| 上传MIME | ➖ 不涉及，未套用图片要求；同[正式卡:118](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L118>)。 |
| 上传大小 | ✅ [CSV字段上限](<../../campus_backend/src/common/xlsx_guard.py#L19>)不变、边界用例通过；不是文件流2MiB业务验证，图片5MB未改。 |
| 上传哈希/落盘 | ➖ 不涉及；[正式卡:118](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L118>)内存导入约束保留。 |
| ORM参数化 | ➖ 不涉及；[新入口:39–44](<../../campus_backend/src/app.py#L39-L44>)无SQL。 |
| admin角色 | ✅ 既有[权限矩阵](<../../campus_backend/tests/test_admin_routes.py#L31-L48>)通过；新三端点角色检验待业务交付。 |
| 测试主/异常路径 | ✅ B1缺口已补；[20例矩阵](<../../campus_backend/tests/test_school_import.py#L500-L554>)及原25例均独立通过。 |
| 断言判别力 | ✅ [真实启动记录及具体原因断言](<../../campus_backend/tests/test_school_import.py#L538-L554>)、开发red和独立旧探针复演共同支持关闭，非只验退出码。 |
| 真实库签名同构 | ✅ guard/Thread.start/ScriptInfo均真实调用；仅[Mongo索引无参桩](<../../campus_backend/tests/test_school_import.py#L431-L435>)与[最终run边界桩](<../../campus_backend/tests/test_school_import.py#L474-L485>)有意隔离，不冒称外部服务连通。 |
| 测试隔离无副作用 | ✅ [新环境白名单](<../../campus_backend/tests/test_school_import.py#L509-L536>)、SQLite、临时路径；独立runner补全启动期禁网并回收父Gate，见§8.6；未接真实库。 |

| 原正式卡重点 | R2回执 |
| --- | --- |
| 0 迁移/契约 | ➖ 未执行迁移，契约零diff；T1所列开发迁移证据属性不变。[README:158–166](<../../campus_backend/README.md#L158-L166>)只是说明。 |
| 1 聚合性能 | ➖ [卡:152](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L152>)仍待统计业务，不因guard通过勾选。 |
| 2 统计口径 | ➖ [卡:153](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L153>)仍待实现。 |
| 3 导入健壮性 | ✅ 启动安全B1关闭；[卡:154](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L154>)其余ZIP/巨型表/业务解析仍待整体测试。 |
| 4 部分成功事务 | ➖ [卡:155](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L155>)未涉及，未认证SAVEPOINT或日志事务。 |
| 5 接力基线 | ✅ 两提交在原T1后，五文件均授权；[卡:161–168](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L161-L168>)例外留痕完备，原业务服务零改动。 |
| 6 6001/9001 | ➖ [卡:157](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L157>)仍待业务实现；拒启异常不算HTTP错误码验收。 |
| 7 契约对齐 | ✅ 旧15op/13path回归；[卡:158](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L158>)新接口字段/days仍待实现，旧挂账测试保持原样。 |
| 8 测试质量 | ✅ 本块新增矩阵与旧负控通过；[卡:159](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L159>)真正XLSX字节包/HTTP导入矩阵仍属后续。 |

### 8.5 S1/S2处置与保留边界

- **S1：用户接受现有限制，关闭建议，不改变技术结论。** [正式卡:167](</Users/syn/my/projects/Campus-Second-hand-Trading-Platform/docs/plan/backend/05-统计与导入.md#L167>)接受初始化后所有Python `os.fork()` 子进程退出78；本轮原fork/stderr关闭/fresh exec用例再次通过。T1初始化hook前fork继承锁停滞证据仍保留为不受支持模式，**没有改写成已安全通过**；本轮未重复该竞态探针。C层绕过、任意WSGI/preload/reloader/多worker仍不获支持，fresh exec能校验不等于多应用进程获准并发运行。
- **S2：已修并关闭。** [模板:18–21](<../../campus_backend/.env.example#L18-L21>)精确 `OPENPYXL_DEFUSEDXML=True`，独立用已装dotenv解析得[字符串True](</tmp/b5be2-guard-r2-review.w9fn8dE9/template.json>)，非bool或容错值。[README:37–44](<../../campus_backend/README.md#L37-L44>)明确拒绝缺省/错值/缺包/不安全预导入，TESTING与迁移窗口不绕过；[测试/迁移说明:149–166](<../../campus_backend/README.md#L149-L166>)均注入精确开关、直接调用已就绪本树Python；迁移说明明确不替代授权/隔离核验。保留的既有环境准备/ruff指令不属于此次启动前提改动，本轮没有执行它们。
- README的主入口命令与受审main路径一致；迁移命令走main的应用发现链已被测试覆盖，但**未执行任何README迁移或完整服务启动命令**。原模板运行模式和main的既有debug/run参数未被此次修复更改，也不能据文档命令获得此前禁止模式的授权。
- XML/CSV/进程守卫不是业务导入完成证明；LXML保守拒启的T1裁定继续有效，本轮未安装依赖、未新增LXML实证。

### 8.6 独立结果、隔离与交接

**独立结果：58 passed，105.58s**，见[日志](</tmp/b5be2-guard-r2-review.w9fn8dE9/pytest.log>)；构成为新增20+原guard25+相关admin路由13。45个guard case中44个涉及真实factory、1个只测未初始化ready；helper并发不算完整factory并发。全部46个fresh测试子进程返回已捕获于[children结果](</tmp/b5be2-guard-r2-review.w9fn8dE9/children.json>)，其中原25例产生26子进程、新20例产生20子进程。正常4入口线程均guard后，16异常入口零线程，所有新入口报告回收为真；[runner结果](</tmp/b5be2-guard-r2-review.w9fn8dE9/runner.json>)确认父pytest Gate也已stop并检查不存活。

独立[runner](</tmp/b5be2-guard-r2-review.w9fn8dE9/run_review.py>)调用未修改的58个pytest case；[执行前缀](</tmp/b5be2-guard-r2-review.w9fn8dE9/execute.sh>)使用 `env -i`、显式四库标识/5020、生产配置、禁dotenv、SQLite测试配置、回环9端口占位及唯一临时上传目录，直接调用本树虚拟环境。新20例自身白名单环境会丢弃父PYTHONPATH，因此runner只对测试Python子进程补入本次[sitecustomize](</tmp/b5be2-guard-r2-review.w9fn8dE9/sitecustomize.py>)路径与临时HOME/TMPDIR，使connect/DNS/send/bind从Python启动期都被拒绝；没有替换factory、guard、解析器、Thread.start或ScriptInfo，也没有修改传入子进程的测试代码。用例内既有隔离/观察逻辑仍实际执行。

核心执行（后端工作目录；脚本包含完整隔离前缀）：

```bash
bash /tmp/b5be2-guard-r2-review.w9fn8dE9/execute.sh /tmp/b5be2-guard-r2-review.w9fn8dE9/run_review.py
bash /tmp/b5be2-guard-r2-review.w9fn8dE9/execute.sh /tmp/b5be2-guard-r2-review.w9fn8dE9/order_probe.py
```

独立[旧观测点复演脚本](</tmp/b5be2-guard-r2-review.w9fn8dE9/order_probe.py>)只更换了修后期待和清理，原T1证据未覆盖。模板解析只读取模板指定键。**未做源码变异，未跑完整pytest、独立ruff、开发231项全套、真实库/迁移/清数据、任何监听服务、安装或同步依赖，也未执行Docker/ps。** 开发[results](</tmp/b5be2-guard-b1.nQHS99Q0/results.json>)的231passed/ruff仅列为开发证据。

验证job `bash-ffdfa7467dea4656` 已完成exit0并由 `job_output` 收取；探针/模板同步命令exit0。所有测试子进程已等待回收，父Gate已收尾，没有启动残留服务。唯一仓库写入为本报告本节追加；提交后核历史前220行逐字保留、工作树干净，停止写入并释放owner。**仅第0块 guard 同源R2零阻断；后续统计和CSV/XLSX业务须另行开发、自检和完整任务级审阅。**
