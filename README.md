# 校园二手交易平台（Campus Second-hand Trading Platform）

面向高校师生的多校同校隔离二手交易平台（SDD 重写版）。前端基于 **React 19 + TypeScript + Vite + Ant Design + Zustand**，后端基于 **Python 3.12 + Flask + Flask-SQLAlchemy + Flask-SocketIO**，采用 **MySQL 8.4 / MongoDB 8.0 / Redis 7.4 / Chroma 1.5.9** 四库分离架构，支持基于 **Qwen3-Embedding-0.6B（本地侧车默认 / 云端可选双模）** 的商品语义搜索与个性化兴趣推荐。

---

## 一、架构与四库职责

| 组件 | 技术与版本 | 职责 |
| --- | --- | --- |
| **前端** (`campus_frontend/`) | React 19 · TypeScript · Vite · Ant Design · Zustand · `socket.io-client` | 游客/未认证/认证学生/管理员四态路由守卫、商品浏览与语义搜索、下单与模拟支付、实时聊天、管理后台 7 页与统计图表 |
| **后端** (`campus_backend/`) | Python 3.12 · Flask · SQLAlchemy · Alembic · Flask-SocketIO · `openpyxl`+`defusedxml` | 分层 REST API（`/api/*`，Swagger UI `/api/docs`）、同校作用域隔离、订单隐私快照与封面授权、Socket.IO 逐 SID 出站门控、管理统计与批量导入 |
| **本地 Embedding 侧车** (`tools/local_embedding/`) | Qwen3-Embedding-0.6B（1024 维，OpenAI 兼容 HTTP） | 默认纯本地向量化端点（`http://127.0.0.1:8010/v1`），零云端依赖；支持切换云端/自动模式 |
| **MySQL 8.4** | 库 `campus_trading`（17 业务表 + `alembic_version`） | 事务权威库：学校/校区、用户/认证、商品/分类/收藏、订单/支付/评价/封面快照、会话/消息、管理日志 |
| **MongoDB 8.0** | 库 `campus_market`（3 集合） | 用户行为流水 `user_behaviors`、归一化兴趣画像 `user_profiles`、商品向量权威副本 `product_vectors` |
| **Chroma 1.5.9** | 集合 `product_vectors`（cosine） | 按 `school_id` 元数据过滤的商品向量近邻检索（推荐与语义搜索） |
| **Redis 7.4** | 单实例 4 库分库（`db0`–`db3`） | `db0` 聊天（recent/meta/online）、`db1` 评价缓存、`db2` 商品与推荐缓存、`db3` 系统（限流/jti 黑名单/向量重试队列） |

详细设计文档：
- 需求基线：[docs/需求分析.md](docs/需求分析.md)
- 项目协作与发布规范：[docs/plan/00-项目规范.md](docs/plan/00-项目规范.md)
- API 契约（OpenAPI 0.6.0 & WS v0.3.0）：[docs/api/openapi.yaml](docs/api/openapi.yaml) · [docs/api/websocket-事件.md](docs/api/websocket-事件.md) · [docs/api/CHANGELOG.md](docs/api/CHANGELOG.md)
- 数据库全景结构：[docs/数据库表结构.md](docs/数据库表结构.md)

---

## 二、环境前置要求

- **Docker & Docker Compose**（运行 MySQL 8.4 / MongoDB 8.0 / Redis 7.4 / Chroma 1.5.9）
- **Python 3.12 + `uv`**（后端工程 `campus_backend/`）
- **Node.js `^20.19.0` 或 `>=22.12.0` & `pnpm`**（前端工程 `campus_frontend/`，对齐 `vite@8.3.4` 引擎要求）
- **本地 Embedding 推理环境**（可选，默认启用本地侧车时需安装 `torch` / `transformers` / `safetensors`，并具备 `qwen3_embedding_0_6b/` 模型目录；详见 [tools/local_embedding/README.md](tools/local_embedding/README.md)）

---

## 三、一键启动指南（AC-01）

### 1. 准备环境变量文件

1. 仓库根目录 `.env`（供 `docker compose` 插值使用，不可删除）：
   ```bash
   cp .env.example .env
   # 按需填写 MySQL / Mongo / Redis 凭据
   ```
2. 后端应用配置 `campus_backend/.env`：
   ```bash
   cp campus_backend/.env.example campus_backend/.env
   # 填写与根 .env 一致的数据库凭据；生产模式务必设置 >=32 字节随机 SECRET_KEY 与显式 CORS_ORIGINS
   ```
3. 前端配置 `campus_frontend/.env`（联调/演示模式需关闭 mock）：
   ```bash
   cat <<'EOF' > campus_frontend/.env
   VITE_USE_MOCK=false
   VITE_PROXY_TARGET=http://127.0.0.1:5000
   EOF
   ```

### 2. 启动四库容器并等待健康检查

```bash
docker compose up -d
docker compose ps
```
确认 `campus-mysql`、`campus-mongo`、`campus-redis` 为 `healthy`，`campus-chromadb` 为 `Up`。

### 3. 安装前后端依赖（首次克隆执行）

```bash
cd campus_backend && uv sync
cd ../campus_frontend && pnpm install --frozen-lockfile
```

### 4. 启动本地 Embedding 侧车（默认纯本地模式）

在仓库根目录执行（单独终端常驻）：
```bash
~/my/python/.venv/bin/python tools/local_embedding/server.py
# 默认监听 http://127.0.0.1:8010，探活：curl http://127.0.0.1:8010/health
```
> 若改用云端 Embedding 端点，可在 `campus_backend/.env` 设置 `EMBEDDING_MODE=cloud`（或 `auto`）并填写 `EMBEDDING_BASE_URL` / `EMBEDDING_API_KEY` / `EMBEDDING_MODEL`。

### 5. 执行数据库迁移与幂等种子脚本

```bash
cd campus_backend
# 1) 建表迁移（6 版线性单链至 d5f1a2b3c4e5，共 17 业务表 + alembic_version）
OPENPYXL_DEFUSEDXML=True MIGRATION_WINDOW=1 .venv/bin/python -m flask --app main db upgrade

# 2) 运行正式幂等种子脚本（默认同步重建 Mongo & Chroma 向量索引）
OPENPYXL_DEFUSEDXML=True .venv/bin/python scripts/seed_data.py
```

**种子脚本体量与实测耗时说明**：
- 自动生成 **3 所学校**（2 多校区 + 1 单校区）、**5 个校区**、**6 个分类**、**17 个演示账号**、**300 件商品**（每校 90 件全组合在售 + 1 件回架在售，每校含 9 件描述带机械键盘外设语义的召回商品，纯标准库生成合法 PNG 占位图，零外网依赖）、**30 条分布于近 7 日的历史订单与封面快照**、**21 条评价（重算 9 位卖家信誉分）**、**2 组同校会话与 20 条消息（含图片消息）**。
- **幂等性**：支持重复执行，二次运行关系表新增 **0 行**，不产生重复数据。
- **预期耗时**：本机 Apple Silicon MPS 本地 Embedding 模式（`qwen3_embedding_0_6b`）实测 300 件商品：首播总耗时约 **47.65 秒**（向量同步阶段 **41.18 秒**），重播幂等总耗时约 **44.05 秒**（向量阶段 **40.58 秒**，全部关系表新增 0 行）；首次模型冷启动加载另计约 10 秒。云端模式耗时取决于网络与接口延迟。若仅需关系数据演练可加 `--skip-vectors`。

### 6. 启动后端与前端

```bash
# 终端 A：启动后端（默认监听 http://127.0.0.1:5000；Swagger UI 位于 /api/docs）
cd campus_backend
OPENPYXL_DEFUSEDXML=True .venv/bin/python main.py

# 终端 B：启动前端（vite.config.ts 默认固定监听 http://127.0.0.1:5180，strictPort: true）
cd campus_frontend
pnpm dev
```

打开浏览器访问 `http://127.0.0.1:5180`，健康检查可访问 `http://127.0.0.1:5180/api/health`，接口文档可访问 `http://127.0.0.1:5000/api/docs`。

---

## 四、预置演示账号一览

全部种子账号统一初始密码：**`CampusSeed123!`**

| 角色 | 用户名 | 所属学校 / 校区 | 认证状态 | 演示用途 |
| --- | --- | --- | --- | --- |
| 管理员 | `admin01` / `admin02` | 跨校管理 | — | 管理后台 7 页、认证审核、商品处置、统计图表与导入 |
| 学生（多校区） | `xinghai01` / `xinghai02` / `xinghai03` | 星海理工大学（东/西/南校区） | `approved` | 主演示账号、同校买卖交易、双屏聊天与推荐画像 |
| 学生（待审核） | `xinghai04` | 星海理工大学 | `pending` | 管理员认证审核队列演示（AC-05） |
| 学生（已驳回） | `xinghai05` | 星海理工大学 | `rejected` | 驳回原因展示与重新提交认证演示 |
| 学生（多校区） | `yunshan01`–`03` / `04` / `05` | 云杉师范大学（本部/新校区） | 3 approved / 1 pending / 1 rejected | 跨校隔离验证（AC-03） |
| 学生（单校区） | `mingde01`–`03` / `04` / `05` | 明德学院（单校区） | 3 approved / 1 pending / 1 rejected | 单校区展示名 `昵称-学校`（AC-04） |

---

## 五、Embedding 双模切换（AC-18）

在 `campus_backend/.env` 中通过 `EMBEDDING_MODE` 控制：
- `local`（**默认**）：仅请求本地侧车 `EMBEDDING_LOCAL_BASE_URL`（默认 `http://127.0.0.1:8010/v1`），零云端请求；
- `cloud`：仅请求 `EMBEDDING_BASE_URL` 指定的 OpenAI 兼容云端端点；
- `auto`：优先云端，失败自动回退本地侧车（受 `EMBEDDING_LOCAL_ENABLED` 控制）。

访问 `GET /api/health` 可实时查看 `data.embedding`（`mode` / `model` / `dim` / `status`）。停掉 Embedding 服务后，搜索自动降级为 MySQL 标题 LIKE 检索、首页自动降级为随机推荐，并返回 `degraded: true` 与前端非阻塞提示条（AC-17）。

---

## 六、8 分钟答辩演示脚本（12 步）

1. 运行 `docker compose ps`，展示四库容器分离与职责；
2. 游客访问商品页被拦跳登录；注册新账号，访问商品列表被 403/1004 拦截引导认证；
3. 提交校园认证（多校区选校区 + 上传学生证），用 `admin01` 登录 `/admin` 审核通过；
4. 新学生重新登录，查看展示名 `昵称-学校(校区)`，首页加载 40 件同校推荐商品；
5. 登录 `xinghai01`（若刚执行完初始种子脚本，先点击 2–3 件未浏览过的本校他人商品以生成兴趣画像，再在首页点击「换一批」绕过冷启动暖缓存），对照 Redis db2 缓存键说明 32 画像 + 8 随机推荐配比；
6. 继续点击若干件 24 小时内未浏览过的数码类他人商品，回到首页点击「换一批」（`refresh=true`），观察推荐结果变化并展示 MongoDB `user_profiles` 向量更新；
7. 在搜索栏输入“机械键盘”，展示 Chroma 语义召回标题不含“机械键盘”的客制化轴体商品（且严守同校隔离）；
8. 发布新商品，切换同校另一账号 `xinghai02` 搜索并点击「联系卖家」，双屏演示 Socket.IO 实时文本/图片消息与已读回执；
9. 下单商品（携带 `expected_price` 校验）→ 弹出固定模拟支付二维码 → 点击「已完成支付」轮询至 `paid`；
10. 确认交易完成 → 商品转已售 → 提交评价 → 查看订单匿名快照、独立订单封面授权与卖家主页信誉分更新；
11. `admin01` 进入 `/admin` 演示认证队列、商品强制下架/恢复、学校批量导入与概览/近 7 日统计图表；
12. 断开 Embedding 服务（或切换无效端口），演示 `/api/health` 报告 `degraded`、搜索/首页降级可用且页面展示非阻塞降级提示条。

---

## 七、关键配置与生产部署备案

- **`FLASK_ENV`**：仅接受 `development` / `production` / `testing`（未知值 fail-closed 拒启）。
- **`OPENPYXL_DEFUSEDXML`**：必须显式设为字面 `True`（`xlsx_guard` fail-closed 门禁，确保 `openpyxl` 启用 `defusedxml` 实体防护）。
- **`CORS_ORIGINS`**：REST 与 Socket.IO 同源读取；开发/测试默认 `*`，**`production` 模式必须显式配置逗号分隔白名单**（缺省、为空或含 `*` 拒启）。
- **`SECRET_KEY`**：**`production` 模式强制 UTF-8 长度 ≥ 32 字节且拒绝 `.env.example` 公开占位串**。
- **单进程 Socket.IO 定位备案**：当前 `campus_backend/src/common/socketio.py` 与 `chat_ws.py` 的 `_SID_CTX` 及出站门控运行于单进程 `threading` 模式（`main.py` 中的 `allow_unsafe_werkzeug` 仅限课程演示/开发定位）；生产多 worker 部署需替换为 `eventlet`/`gevent` + 外部消息队列并将连接表迁入 Redis。
- **迁移降级保护（规范 v0.7.2 / v0.7.3）**：b5 起存在会话墓碑（`invalidated_at IS NOT NULL`）、`history_audit_state='pending'` 或 `orders.snapshot_state='available'` 时，`scripts/b5_migration_precheck.py` 与迁移脚本均会双保险拒绝降级；生产升级前须停写备份，故障采用前向修复。
