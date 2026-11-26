# campus_backend —— 校园二手交易平台后端

Flask 应用工厂 + 蓝图分层。依赖方向（flask-backend 规范，单向）：
`main → app → router → routes → services → model`；横切件在 `src/common/`
（统一响应、错误码表、分页助手、Swagger 装配）。端内总纲见
`docs/plan/backend/00-骨架与契约.md`。

## 目录

```text
campus_backend/
├── main.py               # 仅入口：import + main()（app.run）
├── .env / .env.example   # 应用配置（不入 git）/ 模板（入 git）
├── migrations/           # flask-migrate（Alembic）迁移脚本
├── src/
│   ├── app.py            # create_app()：扩展初始化、注册路由与错误处理
│   ├── config.py         # 唯一读环境变量处
│   ├── model.py          # db = SQLAlchemy() + prefix() + 全部 ORM 模型
│   ├── router.py         # 唯一蓝图注册处（/api 前缀）
│   ├── common/           # 横切件：responses / errors / pagination / swagger
│   ├── routes/           # web 层：每资源一文件，导出 bp
│   └── services/         # 业务层：业务逻辑 + 数据库操作
└── tests/                # pytest，与 routes/services 对应
```

## 环境准备

- Python 3.12 + uv；依赖已在 `pyproject.toml` 全量声明，**禁止安装清单外包**。
- 复制 `.env.example` 为 `.env` 并填写（存储凭据取自仓库根目录 `.env`）。

```bash
uv sync        # 仅恢复已声明依赖
```

## 启动

XLSX 安全前提：应用进程首次导入解析器前必须注入精确字面
`OPENPYXL_DEFUSEDXML=True`（[配置模板](<.env.example>)已列出）。缺省、其他值、
依赖缺失或提前不安全导入均会使真实工厂拒绝启动；不能在请求中改环境补救。
`TESTING` 与 `MIGRATION_WINDOW` 不绕过此检查，独立 shell 自检也不能替代应用进程门禁。
下列启动、测试与迁移命令直接使用本树已就绪的虚拟环境，不触发依赖安装或同步。

```bash
OPENPYXL_DEFUSEDXML=True .venv/bin/python -m main  # host/port 来自 .env（HOST 固定 127.0.0.1）
```

骨架接口（契约 `docs/api/openapi.yaml` 0.1.0）：

- `GET /api/health` —— MySQL / MongoDB / Redis / Chroma 连通性 + Embedding
  生效模式；任一依赖不可用仍 200，`data.status = degraded`
- `GET /api/openapi.json` —— 契约原文的 JSON 序列化
- `GET /api/docs` —— Swagger UI（flask-swagger-ui，离线静态资源）

## Embedding 三模式（默认纯本地，云端开关保留）

Embedding 端点的探测策略由 `EMBEDDING_MODE` 决定，**默认 `local`：只打本地
侧车，完全不碰云端**（零外发请求、零云端费用、无云端等待）。`/api/health`
的 `data.embedding.mode` 如实上报实际生效的一方：

| `EMBEDDING_MODE` | 探测顺序 | 成功时 mode / model | 失败时 mode / model |
| --- | --- | --- | --- |
| `local`（默认） | 只探本地侧车 | `local` / `EMBEDDING_LOCAL_MODEL` | `null` / `EMBEDDING_LOCAL_MODEL` |
| `cloud` | 只探云端 | `cloud` / `EMBEDDING_MODEL` | `null` / `EMBEDDING_MODEL` |
| `auto`（旧行为） | 云端 → 本地 → down | `cloud` 优先，云端失败则 `local` 兜底 | `null` / `EMBEDDING_MODEL` |

补充规则：

- `mode` 三态严格按契约映射：只有真正接管的一方才上报 `local` / `cloud`，
  不可用一律 `null`，`status=down`。契约（`docs/api/openapi.yaml`
  `EmbeddingHealth`）未改，枚举仍是 `cloud | local` 且 nullable。
- `local` 模式**无视** `EMBEDDING_LOCAL_ENABLED`（已显式选择本地，恒探测）；
  该开关只在 `auto` 模式下用于关闭兜底。
- `auto` 模式下云端配置不全（`EMBEDDING_BASE_URL` / `EMBEDDING_API_KEY` /
  `EMBEDDING_MODEL` 任一为空）时**直接跳过云端且不发请求**：
  `OpenAI(base_url="")` 会隐式回落到官方 `https://api.openai.com/v1`，若 key
  非空则凭据外泄。`cloud` 模式同样遵守这条安全短路。
- `EMBEDDING_MODE` 取值非法（如 `LOCALX`、空串）→ 回退 `local` 并落 WARNING，
  绝不会因笔误退回「先打云端」。
- 任一依赖不可用仍 **HTTP 200**，只让 `data.status = degraded`；失败必落
  WARNING 日志（仅原因摘要，不含凭据）。
- 排障提示：`mode=null` 时**只有看 `model` 才能判断走没走云端**——`local`
  模式报**本地模型名**（云端根本没参与，日志里也不会有任何云端字样）；
  `auto` / `cloud` 模式报**云端模型名**。两者 `mode` 都是 `null`，别只看
  `mode` 就以为"肯定试过云端"。
- 本地侧车地址的探活**强制直连、绕过系统代理**：macOS 开着 Clash 等全局代理
  时，`httpx` 默认会把本机回环请求也发给代理，侧车停掉时代理返回 502 且耗时
  数秒，把纯本机探活变成对外依赖。云端地址不受影响，仍按系统代理设置出海。

  > **适用边界（重要）**：该直连保护**只对回环 / 本机地址生效**（`127.0.0.0/8`
  > 任意地址、`localhost`、`localhost.`、`::1`、IPv4-mapped `::ffff:127.0.0.1`，
  > 以及 `0.0.0.0` 这种本机监听等价写法）。若将来把侧车挪到**非回环地址**
  > （docker 服务名、`172.x`、`host.docker.internal` 等），保护**不生效**，
  > 请求会重新走系统代理——实测会以绝对 URI 进代理并退化成「502 + 秒级耗时」。
  > 届时需在探针侧显式指定 `trust_env=False`，或给代理加 `no_proxy` 例外。

**探活耗时与三级预算（与代码实装对齐）**：
- 单端点探活/推理硬截止：云端 `3s`、本地 `3s`；
- `/api/health` 并发整体预算：`local`/`cloud` **`3.5s`**、`auto` **`6.5s`**（四库并发各 `3s`）；
- 前端客户端请求超时：`/api/health`、`/api/recommendations/home`、`/api/products/search` 统一 **`15s`**（交互式推荐/搜索服务端另设 `10s` 共享请求预算）。

| 模式 / 场景 | 典型耗时 | 最坏耗时（硬截止） |
| --- | --- | --- |
| `local` + 侧车正常 | 数 ms ~ 数十 ms | ≤ `3.5s` |
| `local` + 侧车未启动 | 立即降级（连接拒绝 `ECONNREFUSED`） | ≤ `3.5s`（HTTP 200 + `degraded`） |
| `local` + 侧车挂死/慢滴（已建连无响应） | 约 `3s` 单端截止后降级 | ≤ `3.5s`（单端 `3s` + 0.5s 收口） |
| `cloud` + 云端正常/阻塞 | 数十 ms ~ 1s | ≤ `3.5s`（不回落本地） |
| `auto` + 云端不可达、本地正常 | **≈ 3s +** 本地耗时 | ≤ `6.5s` |
| `auto` + 双不可达/慢滴 | — | ≤ `6.5s`（双端 `2×3s` + 0.5s 收口） |

也就是说：**默认 `local` 模式无云端等待**，且所有模式在极端阻塞或慢滴故障下均于 **`≤ 6.5s`** 内返回 HTTP 200 降级响应，客户端按 **`15s`** 设超时即可安全接收全部降级结果。

**切回云端**：只改一行 `.env` 即可（不需要改代码，也不需要重启之外的任何操作）：

```dotenv
EMBEDDING_MODE=auto    # 云端优先 + 本地兜底（推荐，最平滑）
# EMBEDDING_MODE=cloud # 只走云端，本地不参与
```

切回前确认 `EMBEDDING_BASE_URL` / `EMBEDDING_API_KEY` / `EMBEDDING_MODEL`
三项已填（`cloud` 模式下缺项会直接 `mode=null/status=down`，不再兜底本地）。

本地侧车是**独立进程**（torch/MPS 与后端运行时不同），位于仓库根
`tools/local_embedding/`，后端只经 HTTP（OpenAI 兼容）调用它：

```bash
# 仓库根执行（首次加载模型约 3s，默认监听 127.0.0.1:8010）
~/my/python/.venv/bin/python tools/local_embedding/server.py
curl -s http://127.0.0.1:8010/health | python3 -m json.tool
# → status=ok, dim=1024, device=mps, selftest=ok
```

侧车 `/health` 的 `selftest` 字段是启动时的**推理内核自检**结论
（`ok` / `failed` / `error` / `skipped`）。`failed` 表示该设备/精度的注意力内核
算出错误结果、向量不可信——此时后端探活仍会显示 `mode=local/status=up`
（HTTP 层确实通了），排障请以侧车 `/health` 与日志为准。

后端 `.env` 对应配置（`.env.example` 已含模板）：

```dotenv
EMBEDDING_MODE=local                                       # 默认：纯本地
EMBEDDING_LOCAL_BASE_URL=http://127.0.0.1:8010/v1
EMBEDDING_LOCAL_MODEL=qwen3_embedding_0_6b
EMBEDDING_LOCAL_ENABLED=true                              # 仅 auto 模式生效
# 以下三项仅 cloud / auto 模式读取，local 模式不读、不发请求
# EMBEDDING_BASE_URL=... / EMBEDDING_API_KEY=... / EMBEDDING_MODEL=...
```

启动方式、API 细节、`input_type` 查询前缀、常见问题见
[`tools/local_embedding/README.md`](../tools/local_embedding/README.md)。

## 测试与 Lint

```bash
uv run ruff check .
OPENPYXL_DEFUSEDXML=True .venv/bin/python -m pytest
```

## 数据库迁移（flask-migrate / Alembic）

CLI 同样创建应用，必须在启动 CLI 的环境中提供精确开关；迁移窗口也不会跳过门禁。
以下仅补充启动前提，不替代既有的迁移授权、停写与隔离核验。

```bash
export OPENPYXL_DEFUSEDXML=True
.venv/bin/python -m flask --app main db upgrade              # 升级到最新版本
.venv/bin/python -m flask --app main db current              # 查看当前版本
.venv/bin/python -m flask --app main db revision -m "描述"   # 新增手写迁移
.venv/bin/python -m flask --app main db revision --autogenerate -m "描述"  # 自动比对模型
```

说明：

- Alembic 版本表名带 `DB_TABLE_PREFIX` 前缀（如 `b0be-alembic_version`），
  业务表前缀经 `src/model.py` 的 `prefix()` 助手统一应用——worktree 之间
  共库不同前缀，互不干扰。
- `migrations/` 入 git；`flask db init` 仅首次 scaffolding 使用，勿重复执行。
