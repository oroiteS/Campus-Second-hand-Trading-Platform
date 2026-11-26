# b6be 后端任务级独立审查 T1

2026-11-26 · 分支 `feat/be/b6-seed-hardening` · 指定基线 `bceafa1b` · 被审 HEAD `07fee2e3`。审查员独立执行，工作树为 `/Users/syn/my/projects/Campus-Second-hand-Trading-Platform/.worktree/b6be`。下文源码和测试路径相对于该工作树的 `campus_backend/`，文档路径相对于工作树根目录。

**结论：T1 不通过，5 项阻断、2 项建议、3 项观察。** Ruff 通过。全量 pytest **1,405 passed，0 failed，0 errors，0 skipped**，369.56 秒，无 `InsecureKeyLengthWarning`。正常连续播种实测新增 1,150 行、0 行。额外的故障注入和已有业务数据复跑发现了现有全量测试未覆盖的错误。

## 阻断问题与最小修复

| 编号 | 现象与影响 | 证据及最小修复方向 |
| --- | --- | --- |
| B1 模型层新增项目内依赖 | `src/model.py:13` 直接导入 `src.config`，`src/model.py:38` 在表名和约束名声明时反调配置。文件注释第 4 行自行放宽了规则。任务清单第 1 项及 `docs/plan/00-项目规范.md:118` 明文要求模型零项目内依赖和集中读取环境。 | 将表名前缀作为模型声明的启动输入，由已经先行加载配置的组合入口提供（`src/__init__.py:8`）。保留 ORM、外键名与 Alembic 使用同一前缀。用干净子进程验证有、无前缀两种导入顺序，并检查模型的项目内 import。 |
| B2 合法的同文聊天使种子重跑失败 | 消息按会话、发送人、类型和正文匹配，通用查询要求至多一行。系统允许同一人用不同消息标识重复发送同一句话。内存库已有 20 条种子消息时，增加一条与首条同文的合法记录，再运行播种抛 `MultipleResultsFound`，向量阶段也无法执行。 | `scripts/seed_data.py:182,415–421`，`src/model.py:917–918`，`src/services/conversation_service.py:851–865`。为聊天播种使用稳定标识，或在此处按“存在至少一条”跳过并保留全部原消息。商品同卖家同标题也使用了非唯一匹配（`scripts/seed_data.py:258–262`），一并检查。补“正常用户数据插入后重跑”的回归。实测见 `probe.log:6`。 |
| B3 聊天 recent 写入失败可留下永久 LIST | 新键首次 LPUSH 成功后若 EXPIRE 失败，或已读重写先 DEL 再 RPUSH、EXPIRE 失败，两处异常处理都只清理 meta。两个独立故障场景均留下存在且无 TTL 的 recent。后续若无消息修改，它可一直留在 Redis。 | `src/services/conversation_service.py:798–813,935–950`，任务卡第 49 行。应在每条路径将该 LIST 的写、裁剪或重建和设置有效期放在同一 Redis 事务中；失败时让读取回源。覆盖首写、重写和修改中途失败。见 `probe.log:7–8`。 |
| B4 Chroma 清空失败仍可报告全量重建成功 | 已实现冷启动建连。但是删除集合把所有异常一律按集合不存在记录 warning。随后写入当前商品成功时，旧 ID 可继续参与召回，CLI 同时退出 0。用模拟删除连接故障、成功逐件 upsert 的内存集合验证，300 个现行商品报告 300 synced、0 failed，集合实际有 301 个 ID。权威库为空时同样报告 0 failed。 | `src/common/chroma_client.py:72–78`，`src/services/vector_service.py:220–232`，`scripts/seed_data.py:455,483`。这是基线已有的异常策略，在本次正式种子 CLI 首次作为成功依据。只放过明确的集合不存在错误，其他清理错误上抛或单独计为重建失败并令 CLI 退出非零。成功冷启动测试继续保留。见 `failure2.log:1–3,7`。 |
| B5 显式传入生产配置实例时两个生产校验均跳过 | 两个工厂均接收配置对象，Flask 加载类或实例；校验却只认 `type` 且是 `ProdConfig` 子类。用有效配置跟踪字段读取，生产类读取 CORS 和密钥，生产配置实例没有读取任何待验字段。普通无参 CLI 返回类，正常执行校验。 | `src/app.py:34–45,117,148`，`src/config.py:298–306`。将实例和类统一归一化后识别环境，或按已装载的显式生产模式标记校验。两个工厂均补生产类型及实例回归。证据 `config_probe.py:1–13`、`config.log:1–2`。 |

## 建议与观察

- **S1 ⚠️ 建议** 给失败播种留下的文件提供可核算的恢复方式。PNG 落盘早于关系事务提交。在建完三校商品、构建订单前注入异常，关系库回滚到 0 个用户，上传目录仍有 270 个 PNG；恢复后再跑成功写入 1,150 行。可记录本轮独占创建的路径，在回滚时清理确定无引用的本轮新文件，或输出可重试的残留清单。共享路径和运行前已有文件须保留。`scripts/seed_data.py:193–201,299–307,449–452`，`src/common/uploads.py:90–109`，`failure2.log:4–6`。
- **S2 ⚠️ 建议** 示例密钥为公开的固定 41 字节字符串，部署者复制模板并填写 CORS 后，这个占位值可满足生产长度门槛。D4 的字节长度要求已达成。建议生产启动时同时拒绝该已知占位值，并沿用模板中已有的随机密钥生成说明。`.env.example:4–5,15–20`，`src/config.py:305`，`docs/plan/00-项目规范.md:132`。
- **O1 范围观察** 审查时本地 `main=4c0feb89`，相比基线仅主线更新看板（主线版本 `docs/plan/进度看板.md:77,624`）。字面执行 `git diff --name-only main..HEAD` 得到 19 个文件，含看板；对指定基线或 merge-base 比较均只有 18 个后端文件。分支自身没有越界提交，无需在 b6be 修改看板。
- **O2 基线观察** 全仓扫描在 `src/routes/chat_ws.py:141,170,384,392` 找到 WS 鉴权窗口内的 DB 操作。该文件相对基线无改动，其加锁语义属于先前批次。本次入口和服务改动没有扩大该例外。
- **O3 升级观察** 旧版已存在的无 TTL 评价 HASH 和 recent LIST 在纯读命中时不续期。此轮任务要求新写或重写后设置 TTL。若集成环境沿用这些旧缓存，可在集成记录中注明处置范围。`src/services/review_service.py:263–274`，`src/services/conversation_service.py:610–618,671–683`。

## 全清单逐条回执

| 项目 | 判定 | 核验结果与定位 |
| --- | --- | --- |
| 1.1 提交范围、依赖、环境文件 | ✅ 通过（指定基线） | 三提交 `571c8d2d`、`56bb9736`、`07fee2e3`。两次基线口径差异见 O1。变更全在后端，依赖清单和锁文件无改动。新增脚本导入集中在 `scripts/seed_data.py:5–43`，均为标准库、既有 Flask 或项目模块。未跟踪真实 .env，`git check-ignore campus_backend/.env` 命中；模板见 `.env.example:1–9`。本轮未安装包。 |
| 1.2 单向依赖、环境变量、Response | ❌ 阻断 B1 | `main.py:8–10` → `src/app.py:47–54,73` → `src/router.py:7,25` → 路由、服务、模型。扫描运行时代码、维护脚本、迁移：环境读取位于 `src/config.py:25–33,48,66,90,113,137`。db 单例在 `src/model.py:16`；未检出服务导入路由或返回 Flask Response。WS 既有情况见 O2。 |
| 1.3 种子脚本执行边界 | ✅ 通过 | 直接执行时加后端路径，导入本身不启任务。CLI 解析后加单实例锁，进入无对外路由、无后台 worker 的维护工厂，执行 XLSX 守卫。全新进程导入后线程集合不变，也未导入 router 或 Socket.IO。见 `scripts/seed_data.py:17–43,464–487`，`src/app.py:38–39,141–154`，`probe.log:3`。 |
| 2.1 学校、分类、账号 | ✅ 通过 | 三校分别 3、2、0 条校区记录，最后一校为单校区模式，认证服务要求省略 campus。6 个启用分类，2 个管理员，每校 3 个 approved、1 个 pending、1 个 rejected；后两者归属学校从认证申请读取，驳回原因、审核人、学生证图存在。见 `scripts/seed_data.py:46–55,218–250,436–446`，`src/model.py:433`，`src/services/certification_service.py:91–99`，`tests/test_seed_data.py:70–103`。 |
| 2.2 商品与语义召回样本 | ✅ 通过 | 各校 91 件在售，包含分类 × 成色 × 价格的全部 90 个组合及 1 件取消订单回架商品。3 个语义商品模板各 3 种包装，标题均无“机械键盘”。见 `scripts/seed_data.py:54–64,116–120,270–279,350–375`，`tests/test_seed_data.py:104–115`，`probe.log:5`。真实模型各校 top 10 命中 9 件见开发方演练原始日志第 163–165 行；本轮未调用侧车。 |
| 2.3 历史订单、封面、评价、信誉 | ✅ 通过 | 30 单按完成/已付/待付/取消分布为 21/3/3/3，覆盖最近 7 个自然日。30 单均有 available 标记、标题成色和独立目录中的真实封面，21 条评价逐单对应完成订单，9 位卖家的信誉值均与独立计算的平均分吻合。见 `scripts/seed_data.py:286–340,350–377`，`src/services/review_service.py:242–257`，`tests/test_seed_data.py:117–135,160–164`，`probe.log:5`。 |
| 2.4 会话与图片 | ✅ 通过 | 两组同校会话、20 条消息（18 文本、2 图片）。图片消息存实际 image ID，`purpose=image_message`，图像文件可经鉴权路由读回。`scripts/seed_data.py:398–427`，`tests/test_seed_data.py:137–159`。 |
| 2.5 PNG 内容与路径 | ✅ 通过 | 标准库 struct/zlib 生成 240×144 的 RGB PNG，校验签名、块序、CRC、解压后的像素长度与滤波字节、字节数和 SHA-256 文件名。检查 308 条 Image、300 条 ProductImage、30 条 OrderCover，目录中 332 个物理 PNG，部分相同字节共享路径。`scripts/seed_data.py:131–167,193–202,264–267,299–308`，`tests/test_seed_data.py:37–59,128–164`。按已批准 D1 执行分类配色条纹及示例证件固定标记（`docs/plan/06-集成收尾.md:3,67`），对应原需求 `docs/需求分析.md:1109–1115`。 |
| 2.6 幂等、隔离、向量开关 | ❌ 阻断 B2 | 原样连跑两次正常，首轮 15 表新增 1,150，次轮各表新增 0。独立探针开启 SQLite 外键，17 张业务表名均带指定前缀，foreign_key_check 零行，两个 skip-vectors 调用均返回 vectors=None。Mongo 按配置库名索引，Chroma 按配置后缀构造集合，文件按 UPLOAD_DIR 写。见 `scripts/seed_data.py:176–191,449–483`，`src/config.py:198`，`src/common/mongo_client.py:30–38`，`src/common/chroma_client.py:24–41`，`src/common/uploads.py:97–104`，`tests/test_seed_data.py:62–68,166–172`。 |
| 2.7 外键、事务、密码、错误返回 | ✅ 通过关系事务和密码；❌ 阻断 B4 | 新用户调用 bcrypt，17 份哈希各异，密码校验通过；父子关联在同一会话按需 flush 后提交，异常 rollback 并重抛，MySQL 成功后才重建向量。脚本没有硬编码主库连接。逐商品失败有失败数和非零退出，集合清空失败未计入退出状态。文件恢复见 S1。`scripts/seed_data.py:182–190,205–215,449–455,483`，`src/common/security.py:18–28`，`tests/test_seed_data.py:80–86`。 |
| 3.1 冷启动初始化与回归能力 | ✅ 通过成功路径；❌ 阻断 B4 | `rebuild_all` 直接进入真实 delete，经 _ensure_client 连接后删除指定集合，随后新建。新增测试恢复真实 get/delete 函数、清空所有模块单例、预置 obsolete 并断言 connect→delete→create 顺序和最终唯一 ID；恢复“未初始化就返回”将触发断言失败。`src/common/chroma_client.py:29–61,64–78`，`src/services/vector_service.py:215–232`，`tests/test_vector_service.py:212–247`。正常逻辑在基线已存在。 |
| 4.1 评价统计 TTL 与失败回源 | ✅ 通过 | 写 HASH 后 EXPIRE 3600，写失败记录 warning 并尽力删除半写键，下次 miss 经 DB 重算并重新设 TTL。若 Redis 连补偿删除都不可用，清理仅为尽力而为。见 `src/services/review_service.py:49,120–141,263–274`，`tests/test_review_service.py:285,324–341`。 |
| 4.2 聊天 recent 各写路径 | ❌ 阻断 B3 | 找到两处写入，成功路径均设 CHAT_META_TTL_SECONDS=3600。无变化已读分支不创建 LIST；历史分页缓存 miss 只查 SQL，不另写 recent。故障时两处均可留下无 TTL 的 LIST。`src/services/conversation_service.py:98,671–695,798–813,935–950`。 |
| 4.3 TTL 测试断言 | ✅ 通过正常路径 | 三处均读取内存桩的 TTL 表并断言精确 3600。已读测试先设旧 TTL 为 30，再走真实重写；DEL 会清除旧 TTL，EXPIRE 仅记录真实存在的键。未使用外部 Redis 作 TTL 实测。`tests/test_chat_messages.py:251–256,407–420`，`tests/test_review_service.py:285,338–341`，`tests/conftest.py:176–194,210–215`。 |
| 5.1 D2 CORS | ❌ 阻断 B5（显式实例） | 常规环境类入口正确：开发/测试缺省星号，生产缺失、空、混合星号或非法源抛 ValueError。SocketIO 单例构造已去掉星号，init_app 明确传 origins；HTTP 对相同列表编码为逐字匹配。真实 Flask 测试客户端同时检查 REST 响应头、Engine.IO polling 状态与底层 server.eio 配置，覆盖正常域名、IPv6 及不匹配来源。`src/config.py:152–175,286–305`，`src/app.py:56–65`，`src/common/socketio.py:112`，`tests/test_runtime_config.py:33–61,74–110`。 |
| 5.2 D3 环境白名单 | ✅ 通过 | 未设取 development，三种模式均可识别。空值、拼写、大小写与多余空格等未知输入在启动时抛 ValueError。`src/config.py:309–316`，`tests/test_runtime_config.py:13–30`。 |
| 5.3 D4 密钥 | ❌ 阻断 B5（显式实例） | 常规生产类入口以 UTF-8 字节长度检查，拒绝 31 字节，允许恰好 32 字节。模板 41 字节、公共 fixture 49 字节，pytest 全量零相关警告。见 `src/config.py:298–306`，`.env.example:15–17`，`tests/conftest.py:56–64`，`tests/test_runtime_config.py:64–86`。 |
| 5.4 环境模板及聊天图清理 | ✅ 通过 | 模板说明开发/测试缺省、生产来源清单与密钥生成方式，与 `docs/plan/00-项目规范.md:131–142` 一致。超龄清理查询限制为 product，聊天图随消息和会话授权读取，未发送的图片仍可由上传者预览。`.env.example:13–21,100–105`，`src/common/uploads.py:35–38`，`src/services/upload_service.py:51–71`，`src/services/image_service.py:31–35`。 |
| 6.1 Ruff 与全量 pytest | ✅ 通过 | 独立执行，下方列命令、版本、结果。新用例的覆盖定位见本表 2–5 各项。`ruff.log:1`，`pytest.log:21`。 |
| 6.2 独立边界核验与工作树 | ✅ 通过 | 内存库核验 FK、信誉分、隔离和幂等。单独验证配置读字段、Chroma 清理故障、两条 recent 故障及种子事务回滚。运行结束工作树 `git status --short` 空输出。`probe.py:24–67`，`failure_probe.py:15–38`，`config_probe.py:1–13`。 |
| README 向量耗时 | ➖ 本任务不涉及 | `docs/需求分析.md:1115` 的根 README 项已在 `docs/plan/06-集成收尾.md:17,56` 分工给 b6doc。 |

## 复跑记录与证据边界

工作目录为被审工作树的 `campus_backend/`。所有命令使用主仓 venv 的 Python 3.12.13 和 Ruff 0.17.1。下方变量仅用于缩短命令。全量套件使用允许本机临时端口绑定的执行环境，保留任务指定的 `TMPDIR=/tmp`，pytest basetemp、上传与缓存显式放入审查目录。

```sh
BIN=/Users/syn/my/projects/Campus-Second-hand-Trading-Platform/campus_backend/.venv/bin
REV=/tmp/b6be-review-t1
RUFF_CACHE_DIR="$REV/ruff" "$BIN/ruff" check src tests scripts
OPENPYXL_DEFUSEDXML=True UPLOAD_DIR="$REV/uploads" TMPDIR=/tmp PYTHONDONTWRITEBYTECODE=1 \
  "$BIN/python" -m pytest -q --basetemp="$REV/pytest" -p no:cacheprovider
OPENPYXL_DEFUSEDXML=True UPLOAD_DIR="$REV/focus-uploads" TMPDIR="$REV" PYTHONDONTWRITEBYTECODE=1 \
  "$BIN/python" -m pytest -q tests/test_runtime_config.py \
  tests/test_vector_service.py::TestRebuildAll::test_cold_rebuild_deletes_before_recreating_collection \
  --basetemp="$REV/focus" -p no:cacheprovider
```

| 运行 | 独立结果 | 原始证据 |
| --- | --- | --- |
| Ruff | All checks passed!，退出 0 | `ruff.log:1` |
| 全量 pytest | 1,405 通过，失败/错误/跳过均 0，369.56 秒。没有 warnings summary 或 InsecureKeyLengthWarning | `pytest.log:21` |
| 配置与冷启动定向 | 28 通过，1.24 秒，退出 0。Engine.IO 使用真实 WSGI polling 握手；Chroma 使用内存 transport | `focus.log:2` |
| CLI 帮助及导入 | 直接运行 `python scripts/seed_data.py --help` 正常退出并列出开关。导入未产生额外线程 | `seed-help.log`、`probe.log:3` |
| 维护工厂、双次播种、FK、异常、TTL | 开启外键，检查独立平均分、17 个前缀表、实际 PNG 文件、重复消息和两条缓存异常分支 | `probe.py`、`probe.log:1–8` |
| 回滚恢复、Chroma 故障 | 首次回滚保留 270 个文件，再跑恢复；本轮接口桩分别模拟集合清空失败、逐件同步成功 | `failure_probe.py`、`failure2.log:1–7` |
| 生产配置类及实例 | 使用同一有效源和等长有效密钥，跟踪校验读取字段 | `config_probe.py`、`config.log:1–2` |

独立探针复跑时从同一后端目录设置 `PYTHONPATH=.`、`PYTHONDONTWRITEBYTECODE=1`、`OPENPYXL_DEFUSEDXML=True`、`DB_TABLE_PREFIX=t1probe-`、`MONGO_DB=t1probe_mongo`、`CHROMA_COLLECTION_SUFFIX=t1probe`、`TMPDIR=$REV`；分别令 `UPLOAD_DIR` 指向审查目录内独立空子目录，以指定解释器执行三个探针。关系库配置固定为内存 SQLite，向量与 Redis 故障通过桩注入。

真实 MySQL、Mongo、Chroma 和 8010 语义向量结果来自开发方原始记录。本轮只读核对 `/tmp/b6be-dev/rehearsal-delivery.log:81–82,156–167`：两轮向量均 300/300/0，总耗时 39.145 和 39.924 秒，演练末记录的隔离资源已清理。审查员未再次操作这些服务。最终 `git diff --check bceafa1b..HEAD` 返回 0，`git status --short` 空输出。待开发修复 B1–B5 后复审。
