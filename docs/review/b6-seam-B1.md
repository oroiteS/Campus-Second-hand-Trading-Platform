# b6 第 6 步 B1 跨模块接缝审查

**❌ 阻断。共 13 项阻断、1 项建议。** 审查对象为 `integration/b6-release@f3ad5a5c`，基线为 `main@015346d4`。三份契约及生成类型通过冻结核验。R1–R3 的缺陷修复提交与原始记录相符。G2 所需的接缝零阻断条件尚未达到。

定位相对 `.worktree/int6/`。下文 `BE/` 代表 `campus_backend/src/`，`FE/` 代表 `campus_frontend/src/`，`API` 代表 `docs/api/openapi.yaml`。采用源码、Git 对象、已安装的离线类型生成器、迁移 AST 和既有联调文件。未启动应用、未连接四库或 8010、未装包、未改动工作树。涉及故障耗时的实测数字均引用第 5 步；B01 的慢响应场景取自当前代码的超时配置。按项目规范 `docs/plan/00-项目规范.md:565–566,586–599`，本批改动接入的旧模块也在范围内，以下注明既有行为以便归属。

## 阻断

| 编号 | 现象、判定依据及最小修复方向 |
|---|---|
| B01 | **首页、搜索和健康接口的前端截止时间早于服务端降级。** Axios 固定 10 s，三个调用都沿用默认值。b6 将首页冷、暖路径均接入真实推理；侧车若接受请求但迟迟不回，local 探活等待 15 s，auto 可先等云端 5 s 再等本地 15 s。此时页面先进入错误态，收不到可用的随机商品或 LIKE 列表。R3 覆盖快速 HTTP 503 和拒连，未覆盖这个时间窗口。为这些读接口与后端共同设定端到端预算，含探活、搜索重试和回退，验证慢响应时仍能在浏览器收到降级结果。定位 `FE/api/http.ts:103–106`、`FE/api/recommendations.ts:14–18`、`FE/api/products.ts:101–105`、`FE/api/system.ts:11–15`、`BE/common/embedding_client.py:27–29,121–130,185–188`、`BE/services/recommendation_service.py:151–156,201–210`、`BE/services/search_service.py:156–175`、`BE/services/system_service.py:25–30,351–370`、`FE/pages/home/HomePage.tsx:35–45,103–106`、`API:1447–1451,2380–2383`。 |
| B02 | **Embedding 故障信息没有端到端脱敏。** 业务探针只记异常类型；健康探针把异常全文的前 200 字符写入 warning。SDK 异常若带有上游回显的凭据片段，截断会保留片段。业务最终失败也可由搜索、画像或向量同步外层记录原始异常。这是源码可见的泄露路径，本轮没有发现或读取真实密钥。对所有消费路径只记录固定端点类别、异常类型及必要状态码，用无敏感值的回归样例检查日志。定位 `BE/common/embedding_client.py:129–135,153–159,188–192`、`BE/services/system_service.py:41–44,213–216,227–230,292`、`BE/services/search_service.py:160–167`、`BE/services/behavior_service.py:133–138`、`BE/services/vector_service.py:150–158,228–231`。 |
| B03 | **健康的暖缓存会展示已下架商品。** 首页直接缓存序列化商品，再次读取只验证 Mongo、Embedding、Chroma 的可用性。管理员撤证已把商品改为 off_sale 并提交，正常首页仍会在最多 300 s 内返回旧卡片，违反“仅本校在售”的限制。旧缓存行为延续到本批重写的命中分支。复用同校在售的批量回读核对缓存 ID 或在状态变更时可靠地失效缓存，覆盖撤证前暖键及撤证后首次普通 GET。定位 `API:2373–2383,4845–4848`、`BE/services/recommendation_service.py:39–47,80–84,201–210`、`BE/services/user_service.py:385–404`、`BE/services/product_service.py:1124–1144`。 |
| B04 | **搜索、会话和评价列表的 mock 与真分页不同。** 非法 page/page_size 在后端为 422/9001；共用 mock 把 0、101 等强行收敛。合法但超出末页时，后端保留请求页码、返回空 items，mock 改成最后一页，且 pages 在校正 pageSize 前计算。管理列表另有正确的严格校验。修改共享 mock 并覆盖这两类输入。定位 `API:111,4135–4137,6534–6550`、`BE/common/pagination.py:27–43,55–70`、`BE/services/search_service.py:72–82`、`BE/services/user_service.py:169–177`、`FE/api/mock/paginate.ts:9–20`、`FE/api/mock/products.ts:846–850`、`FE/api/mock/conversations.ts:375–380,437–441`、`FE/api/mock/users.ts:557–566`、`FE/api/mock/admin.ts:41–55`。既有接缝。 |
| B05 | **真实评价分页缓存遗漏 page_size。** 同一用户第一页先用 size=1 再用 size=20，在 TTL 内第二次直接复用第一份 items，却回报 page_size=20。反向顺序更会返回多于请求条数的评价。读前的同校授权正确。把页大小纳入版本化键，保持失效覆盖此用户所有分页变体，核对两种访问顺序。定位 `API:3711–3725,6542–6550`、`BE/services/review_service.py:48,61–66,144–151,293–309,321–324`、`BE/services/user_service.py:169–177`。这项既有缺陷与 b6 新增的 stats TTL 分属不同缓存。 |
| B06 | **mock 的身份、状态码和时间投影有偏差。** logout 对游客或已注销会话也 resolve 空对象，真路由要求有效 JWT。搜索非法 q、聊天管理员/不可用同伴、自聊、非法已读截止 ID、评价目标跨校等 mock 忽略 ApiError 的 status 参数，调用侧得到 undefined，真端分别带 422/409/404。mock verified 只看认证状态，实际允许任意 active admin；内置 mock 管理员均 approved，正式种子的管理员默认 unverified。健康 mock 的 checked_at 跟随浏览器时区，契约固定 +08:00。复用角色、身份、错误和时间助手，保留各失败分支的 HTTP 语义。定位 `API:47–65,108,486–492,512–513,1447,3932–3948,4030–4048`、`BE/common/auth.py:80–99`、`BE/routes/auth.py:75–86`、`BE/services/conversation_service.py:460–477`、`BE/services/system_service.py:22–23,36–38`、`FE/api/http.ts:11–22`、`FE/api/mock/auth.ts:183–185,193–195,320–325`、`FE/api/mock/users.ts:125–126,181–187,544–559`、`FE/api/mock/conversations.ts:159–164,399–405,452–456`、`FE/api/mock/products.ts:818–823`、`FE/api/mock/system.ts:14–23`、`campus_backend/scripts/seed_data.py:449`、`BE/model.py:271–273`。这些旧分支与已修复的 2004 分开计。 |
| B07 | **派工要求的管理降级回执在真链路不可达。** 封禁的 Redis 加速层失败只记日志并返回 0，调用方忽略该值；0 也可能是正常空集合。撤证事务后只有 WS 扫描，服务只取得断开数。两者始终返回正常管理用户投影，官方 mock 也只返回正常项。页面支持两字段，测试通过注入 HTTP 响应验了消费端。契约将元字段声明为可选，普通成功体有效；本项阻断特指派工第 3 条要求的真实故障可见性，不等于封禁或撤证事务失效。传播实际发生的加速层或清理故障至成功响应，区分无须清理、无在线 SID 和真正失败；解封及没有 Redis 调用的成功撤证维持正常语义。定位 `API:98–102,4636–4639,4736–4742,4845–4848,4945–4951`、`BE/common/token_store.py:66–89`、`BE/services/user_service.py:332–344,396–415`、`BE/common/socketio.py:764–770`、`FE/api/mock/admin.ts:148–174`、`FE/pages/admin/UserManagePage.tsx:30–45,58,64,70`、`campus_frontend/tests/b6-page-states.mjs:335–352`。 |
| B08 | **向量检索将 90 个候选全部作为结果。** 契约写 top 60、候选放大至 90 供过滤损耗；后端对 90 个候选精筛后直接分页，未截断至 60。R2 的正常语义搜索实测总量 90；mock 正常路径也未限制数量。保留 Chroma 候选数 90，在正常向量路径精筛后取前 60，再计算 total/pages；LIKE 分支独立。定位 `API:1441–1451`、`docs/plan/backend/02-向量与推荐.md:101`、`BE/services/search_service.py:32–33,72–82,93–107`、`FE/api/mock/products.ts:835–850`、`docs/review/b6-联调-R2.md:36,53`。既有实现进入本轮真实数据链。 |
| B09 | **一键启动的访问地址及 Node 前置要求有误。** 裸 pnpm dev 由 Vite 监听 5180 且 strictPort=true，README 两处让用户访问 5173，健康代理演示同样落错端口。R1 明确覆盖到 5200，无法验证 README 的默认端口。另 Node “20+”包括 Vite 8.3.4 不支持的版本。对齐 README 或显式命令参数，并按锁文件写明 Node 范围。定位 `README.md:31,101–110`、`campus_frontend/package.json:6–8`、`campus_frontend/vite.config.ts:94–109`、`campus_frontend/pnpm-lock.yaml:1669–1671`、`docs/review/b6-联调-R1.md:22`。 |
| B10 | **18 表文档总览和字段表与迁移 head 不符。** 总览写 9 业务表，正文列 17 张并在注中列第 18 张版本表。users 的表内缺 token_version、school_history_state、last_approved_school_id；images 缺 preview_state，purpose 枚举漏 image_message。末注把撤证也描述成令牌版本失效，实际只在 ban 增加版本。Redis 表把 recent/meta 笼统标为事务写入，真实消息写入只有 recent 在管线事务中，meta 是散列更新后 expire。同步总览、字段、FK、枚举、撤证语义与写入说明。定位 `docs/数据库表结构.md:3–13,53–73,84–93,314,389–394`、`campus_backend/migrations/versions/d5f1a2b3c4e5_b5_admin_domain_tables.py:103–122,140–146`、`BE/model.py:221–227,276–287`、`campus_backend/scripts/seed_data.py:422–429`、`BE/services/user_service.py:318–326,396–404`、`BE/services/conversation_service.py:929–939`。 |
| B11 | **侧车文档的自测和故障排查仍指向已迁走的解释器。** 主启动命令正确，但自测命令和 FAQ 都要求旧路径；本机只读文件检查确认主路径存在，旧路径不存在。在自测、FAQ 中同步主 Python，历史路径仅在迁移说明中保留。定位 `tools/local_embedding/README.md:12,24–25,33–36,257–262,312–316`、`README.md:73–79`。 |
| B12 | **12 步演示的第 5–6 步会读到上一批推荐。** 首次登录后首页已生成冷启动缓存。按第 5 步点击生成画像后，普通页面刷新仍返回旧随机列表；第 6 步承诺的推荐变化也不一定出现。后端命中暖缓存会验证依赖但保持原序。R1 排练实际用“换批”。明确先点不同、未在去重窗口内浏览的本校他人商品，然后在首页点“换一批”再说明 32+8；后续比较同样使用换批。定位 `README.md:145–147`、`FE/pages/home/HomePage.tsx:33–36,149–157`、`BE/services/recommendation_service.py:193–211`、`BE/services/behavior_service.py:244–254,267–277`、`docs/review/b6-联调-R1.md:121–124`。`bdb53305` 确实补入首次点击提示。 |
| B13 | **归档后的联调报告无法沿仓内链接追溯。** 三份报告与本机原始报告逐字节相同，但相对路径仍针对原始临时目录。归档目录下，R1 的 174、R2 的 45、R3 的 36 个本地链接出现位置全部无法解析，包括 R3 对 R1/R2 的两个互引；同一批链接从原始目录检查均可解析。恢复三份仓内报告的互引，并为临时工件给出有效的真实目录或受控归档索引。另 R3 将 Embedding 503 写为 local/down，原始 JSON 实为配置 local、返回 mode=null/status=down，可在订正证据链接时明确。定位 `docs/review/b6-联调-R1.md:36,145`、`docs/review/b6-联调-R2.md:19,41,68–72`、`docs/review/b6-联调-R3.md:3,13–17,42–48`、`/tmp/b6-int6-r3/http503.json:8–12`、`API:7473–7493`、`docs/plan/00-项目规范.md:616–625`。缺陷闭环本身可以独立核验。 |

## 建议

**⚠️ 建议 S01 · 实测耗时标注。** README 将约 33–40 s 标为 300 件商品的本地向量化耗时。R1 区分外部总耗时与内部向量阶段：首播 47.646 s / 41.184 s，重播 44.052 s / 40.581 s。后两个向量读数都略高于 README 上界；文内缺少首播/重播总耗时，云端更快没有这一组实测作对照。建议按 R1 直接列两次的两种耗时，把冷启动估计单列。定位 `README.md:93–96`、`docs/review/b6-联调-R1.md:27–36`、`campus_backend/scripts/seed_data.py:472–478`、`docs/plan/06-集成收尾.md:77–82`。

## 分项回执与观察

### 1. 契约冻结与四方抽核

**✅ 通过冻结。** `git diff --exit-code 015346d4 f3ad5a5c -- docs/api/openapi.yaml docs/api/websocket-事件.md docs/api/CHANGELOG.md` 返回 0，三组 blob 逐一相同。OpenAPI 0.6.0、WS v0.3.0、CHANGELOG 版本相符。以本地 openapi-typescript 7.13.0 输出到审查临时目录，和签入的 types.ts 逐字节相同，SHA-256 为 `2de5cf1cb020a6567668e7d995aefe9d180e2355f940c76c35583f6240cdedf0`。定位 `API:14`、`docs/api/websocket-事件.md:3`、`docs/api/CHANGELOG.md:21,30`、`campus_frontend/package.json:11`。

路径统一由 `BE/router.py:28–47` 挂上 /api 前缀，客户端基址见 `FE/api/config.ts:10–13`。mock 经函数分派，下面比较其调用结果和错误对象。

| 接口 | 四方定位及结论 |
|---|---|
| ❌ 阻断 · GET /recommendations/home | `API:2368–2415`；`BE/routes/recommendations.py:15–20`；`FE/api/recommendations.ts:10–18`；`FE/api/mock/recommendations.ts:22–45`。正常 200 items、管理员空页、可选降级字段一致，暖缓存、超时及 mock 管理员门禁见 B01/B03/B06。 |
| ❌ 阻断 · GET /products/search | `API:1436–1452,1517–1525`；`BE/routes/search.py:20–33`；`FE/api/products.ts:95–105`；`FE/api/mock/products.ts:813–853`。正常/LIKE 两路均返回分页对象，LIKE 附两项降级字段。B01/B04/B06/B08。 |
| ❌ 阻断 · GET /health | `API:212–245,7473–7506`；`BE/routes/system.py:11–18`、`BE/services/system_service.py:351–371`；`FE/api/system.ts:10–15`；`FE/api/mock/system.ts:12–25`。公开接口，依赖 down 仍 200，data 包含 status、checked_at、四项 services 和 embedding。B01/B02/B06。 |
| ❌ 阻断 · POST /auth/logout | `API:480–513`；`BE/routes/auth.py:75–86`、`BE/services/auth_service.py:204–222`；`FE/api/auth.ts:29–34`；`FE/api/mock/auth.ts:316–325`。正常 {}、真实 Redis 失败两字段均对，经 mock 调用的未认证分支见 B06。 |
| ✅ 通过 · GET /admin/users | `API:4493–4507,4625–4626`；`BE/routes/admin.py:121–135`、`BE/services/user_service.py:196–211,229–244,246–279`；`FE/api/admin.ts:17–18`；`FE/api/mock/admin.ts:41–55,66–70,135–146`。四种筛选、分页、排序、管理用户计数与无联系方式的投影一致，非法分页 422/9001。 |
| ❌ 阻断 · PATCH /admin/users/{id}/status 和 POST /admin/users/{id}/certification/revoke | `API:4628–4639,4736–4742,4837–4848,4945–4951`；`BE/routes/admin.py:138–154`、`BE/services/user_service.py:294–315,374–381`；`FE/api/admin.ts:20–24`；`FE/api/mock/admin.ts:148–174`。ban/unban 同用 action；状态冲突 409/9003、不可操作目标 404/9002、成功投影一致。真实故障反馈见 B07。 |
| ❌ 阻断 · 会话列表/创建、历史消息、已读 | `API:3840–3860,3932–3948,4030–4050,4148–4179`；`BE/routes/conversations.py:33–62,66–88`；`FE/api/conversations.ts:34–77`；`FE/api/mock/conversations.ts:372–379,389–414,432–463`。GET/POST、消息页 can_write、已读的 conversation_id/unread_count/last_read_message_id 三字段一致，错误状态与分页见 B04/B06。 |
| ✅ 通过 · POST /orders/{id}/review 成功与业务窗口 | `API:3477–3492,3525–3530,3584–3595`；`BE/routes/orders.py:167–175`、`BE/services/review_service.py:171–208,230–239`；`FE/api/orders.ts:128–133`；`FE/api/mock/orders.ts:792–809,836–837`。200 返回 OrderReview，reviewer 为 label 对象，标题走订单快照；状态/重复 409/9003、超窗 409/4001、非法评分 9001。 |
| ❌ 阻断 · GET /users/{id}/reviews | `API:3711–3725,3770–3776`；`BE/routes/users.py:76–91`、`BE/services/user_service.py:126–134,169–177`；`FE/api/users.ts:74–87`；`FE/api/mock/users.ts:543–566`。公开条目 reviewer 为字符串“买家”，缺少 page_size 的缓存键、mock 错误及分页见 B04–B06。 |

### 2. 作用域及 Embedding

| 服务 | 回执 |
|---|---|
| recommendation | ❌ 阻断 B03。新算路径以学校和用户形成 Redis 键，Chroma where 同校且 on_sale，MySQL 再按学校精筛，随机池同校。自身排除 ID 查询只按卖家/状态，是内部排除集合，未输出跨校商品。画像按用户全局唯一读取。定位 `BE/services/recommendation_service.py:45–61,89–114,185–189,201–210`、`BE/services/product_service.py:1135–1144,1155–1162`。 |
| vector | ✅ 通过请求侧隔离。该模块是同步、补偿与维护，不执行学生检索；Mongo 以全局唯一 product_id 取权威副本，写入 school_id，元数据相等才复用；Chroma 显式传 metadatas。删除与全量重建按维护职责处理。队列是 db+3 的全局补偿队列；worker 用 MySQL 重取当前商品。定位 `BE/services/vector_service.py:70–91,103–146,167–191,209–226`、`BE/services/vector_retry_worker.py:65–89,100–102`、`BE/services/events_subscribers.py:61–64`。 |
| behavior | ✅ 通过既定模型口径。行为记录持有商品所属学校；去重按 (user_id, product_id, action, 时间窗)，画像按 user_id 唯一，商品向量按 product_id；画像与商品向量会核对模型和维度。迁校后同一人的兴趣可继续参与其新校候选排序。此处并非每一条 Mongo 过滤都含学校，专门设计明确写了唯一键和去重维度，不宜据此报成读取他校商品。定位 `BE/services/behavior_service.py:104–115,154–174,194–205,244–266`、`docs/plan/backend/02-向量与推荐.md:55–57,64`。 |
| conversation | ✅ 通过。列表 scoped_query 再叠加学校、双方和会话状态；历史读先验参与人及墓碑/暂停/pending，后取 conversation_id 键，写操作另经门控。recent/meta 以全局唯一会话为单位，没有学校段；已读和发送写 recent 后续期 3600 s。定位 `BE/services/conversation_service.py:98,133–139,275–312,467–488,510–539,648–661,788–796,929–939`、`docs/数据库表结构.md:253–265,391`。 |
| review | ❌ 阻断 B05。创建依订单参与权与双方当前学校，公开列表先验目标学校；评价及信誉按获准用户全局聚合，缓存无学校段且条目匿名，与 API 公开投影一致。缺页大小会破坏同一授权域内的分页。定位 `BE/services/order_service.py:814–819,856–862`、`BE/services/review_service.py:61–88,178,293–319`、`BE/services/user_service.py:126–134,169–177`、`API:3717–3723`。 |
| upload | ✅ 通过。保存校验后绑定当前用户 owner_id；images 无学校列，授权由用途、归属及绑定实体承担。全库扫描仅为维护助手，自动 GC 已停用；不查 Redis/Mongo/Chroma。定位 `BE/services/upload_service.py:34–48,51–71,103–113`、`BE/model.py:205–227`。 |
| 探活/回退 | ✅ 通过正常协议与 HTTP 故障的模式选择。local 固定本地且忽略 auto 的开关；cloud 只试配置完整的云端；auto 云先本后，需 EMBEDDING_LOCAL_ENABLED 才能回本地。两处探活均发送 ping 推理，云 5 s、本地 15 s，不做 SDK 重试。实际业务批请求另有 10 s 和一次重试。真实健康 down 对外 mode=null。定位 `BE/common/embedding_client.py:27–29,73–95,98–115,121–135,178–198`、`BE/services/system_service.py:27–32,158–180,184–231,265–293`、`API:7473–7493`。❌ 阻断日志和端到端超时见 B01/B02。 |

**➖ 不涉及逐表加学校键。** 聊天/评价的身份型缓存、向量维护队列、画像唯一索引、运维集合 count 均有专门语义；count 的值没有返回给学生。清单中“都带 school_id”若按字面机械执行，会与既定模型和协议相冲突。真实第 5 步隔离命名为 int6- 表前缀、campus_market_int6、product_vectorsint6、db12–15，见 `docs/review/b6-联调-R1.md:22–25`、`BE/common/scope.py:3–13`、`BE/services/recommendation_service.py:128–136`。本轮按派工限制未重查在线库。

### 3. 前后端降级和 2004

- **✅ 通过已收到成功响应时的首页和搜索展示。** 推荐中 Mongo、Embedding、Chroma 三类故障分别返回固定原因和随机 items，Redis 缓存失败直算。搜索走标题 LIKE，复用同校商品过滤。两页都判断 degraded，原因缺失或空白显示 fallback，提示为 role=status，列表及详情仍能操作。R3 对三类快速故障均有真实浏览器点击记录。慢响应见 B01。定位 `BE/services/recommendation_service.py:117–156,162–189`、`BE/services/search_service.py:117–135,153–175`、`BE/services/degradation.py:10–21`、`FE/pages/home/HomePage.tsx:103–109,149–157`、`FE/pages/product/SearchPage.tsx:315–333`、`FE/components/DegradedBanner.tsx:12–21`、`docs/review/b6-联调-R3.md:9–17`。
- **✅ 通过登出降级消费。** Redis 写黑名单故障仍回 200；页面优先取服务端原因，缺省提示令牌自然失效，然后清本机身份并跳转，消息提示可继续显示。定位 `BE/services/auth_service.py:204–222`、`FE/pages/account/ProfilePage.tsx:411–428`、`FE/App.tsx:20`、`campus_frontend/tests/b6-page-states.mjs:264–271`、`docs/review/b6-联调-R1.md:75`。
- **❌ 阻断管理端真实降级见 B07。** 组件优先 reason、失败显示独立错误，操作后刷新；正常操作清除旧条。定位 `FE/pages/admin/UserManagePage.tsx:30–45,56–64,70`、`FE/components/DegradedBanner.tsx:14–20`。
- **✅ 通过 2004。** 未知用户和凭据不匹配共用 422/2004，文案逐字为“重置凭证不匹配”，data 为 null。定位 `API:58`、`BE/common/errors.py:35`、`BE/services/auth_service.py:229–253`、`FE/api/mock/auth.ts:349–356`。

### 4. 横切

- **❌ 阻断分页。** 默认 page=1、page_size=20、上限 100，真实后端和管理 mock 对齐；其他 mock 非法值和末页行为、真实评价键见 B04/B05。定位 `API:6534–6550`、`BE/common/pagination.py:10–12,33–43`、`FE/api/mock/admin.ts:41–55`。
- **✅ 通过统一响应体。** Flask success/failure 统一生成 {code,message,data}，成功默认 HTTP 200/code 0。前端正常解包为 data，HTTP 错误保留业务字段与状态。mock 为同层 Promise，错误状态丢失单见 B06。定位 `API:7387–7407`、`BE/common/responses.py:13–32`、`FE/api/http.ts:25–30,119–149`。
- **✅ 通过 CORS。** REST 字面匹配经转义后锚定，Socket.IO 使用同份 origins；生产校验拒绝空或非法 origin，开发/测试缺省星号。定位 `BE/config.py:146–169,283,295–305`、`BE/app.py:55–65`、`BE/common/socketio.py:8–10,112`。
- **✅ 通过正式种子的外键/枚举。** 从学校和校区 → 用户/审核人 → 商品/图片 → 订单、封面、支付、评价 → 会话、消息逐段核对。买卖双方从同一学校的不同学生取值；订单商品状态映射、两种支付渠道、1–5 分范围、聊天 text/image、图片用途及 preview_state 均在现有值域。R1 两次提交关系表数量相同，第二次新增零行。定位 `campus_backend/scripts/seed_data.py:211–255,264–290,303–352,362–389,410–439,449–462`、`BE/model.py:221–226,271–285,443–447,580–590,625–629,778–808,828–841,909–938`、`API:7763–7770,8215–8220,8895–8903,8921–8929`、`docs/review/b6-联调-R1.md:31–34`。

### 5. 文档

- **❌ 阻断启动指南见 B09。** 三份 env 的位置、前端关闭 mock 并将 /api 和 /socket.io 代理至 5000、四个容器名称、OPENPYXL_DEFUSEDXML=True、仅在升级时 MIGRATION_WINDOW=1、后端直接 python main.py 和独立侧车入口，均与实现相符。定位 `README.md:38–90,100–110`、`docker-compose.yml:19,37,60,79`、`campus_backend/.env.example:13–14`、`BE/config.py:98–114,166–169`、`BE/common/xlsx_guard.py:89`、`BE/app.py:87–93`、`campus_backend/main.py:22–28`、`campus_frontend/vite.config.ts:96–112`。
- **✅ 通过演示凭据和体量。** 密码逐字相同；admin01/02、xinghai01–05、yunshan01–05、mingde01–05 均与生成式吻合，后三组各 3 approved、1 pending、1 rejected。2 多校区、1 单校区，共 5 个显式校区。R1 实数 6 类、17 人、300 商品、30 订单及封面、21 评价、2 会话、20 消息，重播新增 0。定位 `README.md:93–95,114–125`、`campus_backend/scripts/seed_data.py:45–54,216–255,282–291,362–389,410–439,449–461,498–500`、`docs/review/b6-联调-R1.md:31–34`。
- **⚠️ 建议实测耗时见 S01。** 首次与重复运行的总时间和向量计算时间均已在 R1 留痕，定位 `README.md:96`、`docs/review/b6-联调-R1.md:27–34`。
- **❌ 阻断 12 步中的第 5–6 步见 B12。** 第 1–4 步四库、游客/认证、审批、40 件首页与 R1 对应；7–11 步语义检索、双屏、下单支付、评价、管理与统计亦有记录，第 12 步快速故障首屏由 R3 复验补齐。定位 `README.md:142–153`、`docs/review/b6-联调-R1.md:118–129`、`docs/review/b6-联调-R3.md:9–17`。
- **✅ 通过部署备案的运行约束。** 三种 FLASK_ENV、生产白名单、SECRET_KEY 示例拒绝及 UTF-8 至少 32 字节、单进程 threading 和单实例演示入口、三类拒降级记录均有对应实现。文中 _SID_CTX 是旧名字，实际注册表已并入 Gate。定位 `README.md:157–164`、`BE/config.py:295–315`、`BE/common/socketio.py:8–10,27–31,112`、`campus_backend/main.py:17–28`、`campus_backend/scripts/b5_migration_precheck.py:50–60`、`campus_backend/migrations/versions/d5f1a2b3c4e5_b5_admin_domain_tables.py:182–185`。
- **❌ 阻断侧车文档见 B11。** 根目录主 Python 启动命令、127.0.0.1/8010 默认值均正确；自测和 FAQ 旧路径失效。定位 `tools/local_embedding/README.md:31–44,257–262,314–316`、`tools/local_embedding/server.py:52–53,812–815,846`。

**MySQL 逐表回执。** 表中 DDL 文件均在 `campus_backend/migrations/versions/`，用 revision 前缀定位唯一文件；“通过”表示表及列名覆盖。独立读取六版 upgrade 中的 create_table/add_column 并与文档列名集对照，明细见临时目录 `seam/check.txt`。

| 表 | 回执 | 文档行 | DDL 行 |
|---|---|---|---|
| schools | ✅ 通过 | 26–36 | b7da4a2a0b72:30–39 |
| campuses | ✅ 通过 | 38–48 | b7da4a2a0b72:40–52 |
| users | ❌ 阻断 B10 | 50–73,314 | b7da4a2a0b72:53–83；d5f1a2b3c4e5:103–122 |
| images | ❌ 阻断 B10 | 80–93 | b7da4a2a0b72:84–96；d5f1a2b3c4e5:140–146 |
| auth_applications | ✅ 通过 | 95–113 | b7da4a2a0b72:97–112 |
| categories | ✅ 通过 | 119–129 | 0ba95ef975bf:43–52 |
| products | ✅ 通过 | 131–156 | 0ba95ef975bf:53–84 |
| product_images | ✅ 通过 | 158–168 | 0ba95ef975bf:85–97 |
| favorites | ✅ 通过 | 170–182 | 0ba95ef975bf:98–110 |
| orders | ✅ 通过 | 189–210 | c81e7c2d9f40:49–74；d5f1a2b3c4e5:131–139 |
| order_status_logs | ✅ 通过 | 212–222 | c81e7c2d9f40:75–89 |
| payments | ✅ 通过 | 224–234 | c81e7c2d9f40:90–102 |
| reviews | ✅ 通过 | 236–247 | c81e7c2d9f40:103–121 |
| conversations | ✅ 通过 | 253–267 | a3f8c2d91e47:50–67；d5f1a2b3c4e5:123–130 |
| chat_messages | ✅ 通过 | 269–282 | a3f8c2d91e47:69–98 |
| admin_logs | ✅ 通过 | 288–301 | d5f1a2b3c4e5:149–164 |
| order_covers | ✅ 通过 | 303–312 | d5f1a2b3c4e5:167–179 |
| alembic_version | ✅ 通过表名和版本 | 314,401–403 | `BE/app.py:55`；R1:32 |

**✅ 通过 Mongo、Chroma、Redis 的集合/库及 TTL 数值。** Mongo 的 user_behaviors、user_profiles、product_vectors 对应流水/画像/权威向量；Chroma 的 product_vectors 加配置后缀，cosine，ID/embedding/document/6 字段 metadata 与写入端相符。Redis 偏移 0 聊天、1 评价、2 商品、3 系统；recent、meta 和 stats 的 3600 s 数值正确，recent/meta 写入原子性文字见 B10。定位 `docs/数据库表结构.md:340–394`、`BE/services/events_subscribers.py:61–64`、`BE/services/behavior_service.py:194–205,255–266`、`BE/services/vector_service.py:70–83,125–147`、`BE/common/chroma_client.py:24–36,47–63`、`BE/common/redis_client.py:24–32,51–65`、`BE/services/conversation_service.py:98,929–939`、`BE/services/review_service.py:48–49,125–134`、`docs/review/b6-联调-R2.md:59`。

### 6. 第 5 步凭据链

**✅ 通过缺陷、修复和专项复验的对应关系。** R1 的 1 P1 和 3 P2 为默认入口重载冲突、首页降级、auto 回退及向量补偿，另有画像点击前置观察。`bdb53305` 只改 README 第 5 步；`da397b0f` 修改 5 个运行文件和 6 个测试，R2 关闭 3/4，余 AC-17 的 503、暖键 Mongo/Chroma、无画像 Chroma 边界；`c040255d` 修改 2 个运行文件和 4 个测试，R3 对三依赖做快速故障与恢复复验，累计 20/20。三份归档与原始报告逐字节一致。第 5 步实测覆盖没有推翻 B01 所述慢超时条件。定位 `docs/review/b6-联调-R1.md:9–13,42–65`、`docs/review/b6-联调-R2.md:3–19,23–37,61`、`docs/review/b6-联调-R3.md:3,9–29,33–42`、`README.md:146`。**❌ 阻断归档导航见 B13。**

### 7. 收尾

**✅ 通过。** 在指定提交复核 `git --no-optional-locks status --short`，输出为空。分支 `integration/b6-release`，HEAD `f3ad5a5c3fa79e7909206072a2d5283e28a52164`；基线 `015346d491962ac267a784871faf98d16ce2f6b0`。本轮离线证据在 `/tmp/b6-batch-review/seam/`，最终 Git 回执见该目录 `final-git.txt`。对应历史收尾定位 `docs/review/b6-联调-R3.md:44–48`。

