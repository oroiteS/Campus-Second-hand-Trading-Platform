# b6fe 前端任务级独立审查 · T2 同源复审

**通过。T1 的 5 项阻断、2 项建议均已核销，b6fe 前端达到 0 阻断，满足该端 G1 准入。** T2 新增 0 阻断、1 建议、0 观察。新增建议涉及仓库测试中一条被替换的断言，现行行为已由独立实验验证。

2026-11-26。同一 T1 审查实例复核 `feat/fe/b6-polish-degrade` 的唯一追加提交 `ed1ca0e05d4a208082758446df6345aa433cb743`，其父提交为 `54284dfbae29598b8144a794872fc78c82f3acb5`。以下源码路径相对 `campus_frontend/`。本次从目标 HEAD 导出新的审查副本，核对锁文件后复制已有依赖，在 `/tmp/b6fe-review-t2/` 独立构建和执行。浏览器使用该次生产产物与本机 HTTP 夹具，React 分支和失败状态另用开发模式 jsdom 验证。

## T1 逐项核销

| 项目 | T2 判定 | 源码与复跑证据 |
|---|---|---|
| B1 四张管理表格误报空态 | ✅ 核销 | `src/pages/admin/UserManagePage.tsx:60`、`ProductDisposePage.tsx:60`、`AdminLogPage.tsx:27`、`CategoryManagePage.tsx:86` 均在请求待定或读取失败时收起中文空态。四页各经首次待定、失败、重试待定、成功空/成功有行两条分支，空态与记录展示互斥，见 `tests/b6-page-states.mjs:275–313`。独立探针重放待定与失败；浏览器在延迟用户列表时测得 busy=true、转圈可见、占位文字为空，响应结束后才出现“没有符合条件的用户”。 |
| B2 首次读取失败后重试入口消失 | ✅ 核销 | 学校与分类将读取错误和操作错误分别保存，成功落盘才清除读取错误。见 `src/pages/admin/SchoolManagePage.tsx:36–48,113,125–126`、`CategoryManagePage.tsx:20–32,84–86`。两页首次读失败、重试中均保留错误和重试入口，读取错误没有关闭按钮；重试成功显示实际列表或业务空态。另分别让两个页面的状态开关操作失败，点击关闭后错误消失、既有记录仍在。 |
| B3 只读/断连空会话邀请发送 | ✅ 核销 | `src/pages/chat/ChatWindowPage.tsx:634,666` 的邀请受 `writable && connected` 控制。可写已连接、只读已连接由 `tests/b5-chat-capability.mjs:725` 验证，可写接口结果下断连由 `tests/b6-page-states.mjs:231` 验证。浏览器用 `can_write=false` 重放原现场，仅显示“还没有聊天记录”和“当前暂不可发送，请刷新后重试”，保留刷新入口。 |
| B4 共享空态链接低于 44px | ✅ 核销 | `src/components/StateView.css:28–34` 将空态内链接和按钮设为 inline-flex，两轴最小值使用 `var(--touch-target)`，对应 `src/styles/tokens.css:95`。六种空态 × 三个视口均达标。另以真实 Tab 键聚焦订单空态链接，匹配 `:focus-visible`，可见焦点环为 3px 实线。 |
| B5 320px 商品列表排序溢出 | ✅ 核销 | `src/components/FilterBar.tsx:254–257`、`FilterBar.css:50–65` 使排序项可换行，范围限定于排序控件。三个视口均验证了各项完整可见、无裁字、点击切换选中态与实际 URL 同步。右方向键事件可从“最新”切换到“价格从低到高”。320px 时第三项换至下一行，右缘 x=153。 |
| S1 封禁/解封/撤证恢复矩阵 | ✅ 核销 | `tests/b6-page-states.mjs:335–352` 在同一挂载中对三种操作分别返回省略原因的降级成功及普通成功，验证兜底文案、输入可用及旧提示消失。独立重放 T1 撤证的自定义服务端原因也正确显示。 |
| S2 五处 Alert 旧属性 | ✅ 核销 | `src/pages/account/CertificationPage.tsx:108,117,134,165` 和 `src/pages/product/ProductPublishPage.tsx:415` 已使用 `title`。以开发模式分别挂载待审核、已通过、被驳回、管理员免认证及已售商品禁编五个分支，标题断言及控制台零诊断断言均通过。见 `tests/_env.mjs:2`、`tests/b6-page-states.mjs:142–145,175,316–328`。 |

## 浏览器测量

下表的宽高为 CSS px。相同场景在 320、768、1024 三种视口实测得到相同链接尺寸。

| 空态链接 | 320px | 768px | 1024px |
|---|---:|---:|---:|
| 首页「发布商品」 | 64×44 | 64×44 | 64×44 |
| 买单「去逛逛」 | 48×44 | 48×44 | 48×44 |
| 卖单「发布商品」 | 64×44 | 64×44 | 64×44 |
| 我的商品「发布第一件」 | 80×44 | 80×44 | 80×44 |
| 收藏「去逛逛」 | 48×44 | 48×44 | 48×44 |
| 会话「浏览商品并联系卖家」 | 144×44 | 144×44 | 144×44 |

| 商品列表视口 | 根 clientWidth / scrollWidth | 最新 / 价格升序 / 价格降序 | 交互 |
|---:|---:|---|---|
| 320 | 320 / 320 | 54×44 / 118×44 / 118×44 | 三项逐一切换通过 |
| 768 | 768 / 768 | 54×44 / 118×44 / 118×44 | 三项逐一切换通过 |
| 1024 | 1024 / 1024 | 54×44 / 118×44 / 118×44 | 三项逐一切换通过 |

完整尺寸、边界、键盘与复现实验原始输出见 `logs/browser.log`、`logs/focus.log`、`logs/browser-extra.log` 与 `logs/extra.log`。

## 修复影响及新增项

- 增量共 13 个文件，全部位于 `campus_frontend/`。后端、docs、包清单和锁文件无差异，`git diff --check 54284dfb..ed1ca0e` 通过。两处样式修改复用现有触控令牌，无新增色值或固定间距，保留原生链接与排序键盘语义。
- 全量源码扫描只命中 T1 已确认的 `src/utils/errors.ts:37`、`src/api/mock/socket.ts:134` 两处 console.warn。debugger 和 TODO/FIXME/XXX/HACK 均为零。
- **新增建议 T2-S1**。三操作矩阵覆盖缺省原因及普通成功。扩展矩阵时替换了 T1 中撤证操作带自定义 `degraded_reason` 的持久化断言。当前实现在独立探针中能显示指定原因；建议在 `tests/b6-page-states.mjs:341` 旁恢复一个“服务端原因优先”的管理端用例，避免将来误用固定文案仍通过该矩阵。
- T1 的两条观察仍适用。O1 为当前 main 的看板提交产生的两点比较差异。O2 为全量 lint 的既有测试告警和统计页既有 chunk 提示，均未计为本轮新增。

## 全量独立复跑

| 检查 | 结果 |
|---|---|
| `pnpm lint src` | exit 0，oxlint 0 errors / 0 warnings。 |
| `pnpm lint` | exit 0，0 errors。既有 `tests/b5-order-privacy.mjs:333–334` 两个精度告警。pnpm 提示已复用依赖的配置项差异。 |
| `pnpm build --outDir /tmp/b6fe-review-t2/dist --emptyOutDir` | exit 0。141 个产物，0 个 .map，内联 sourcemap 与扫描的本机路径模式命中均为 0。StatsPage 约 1467 kB 的既有 chunk 提示保留。 |
| `openapi-typescript` 7.13.0 与 `diff -u` | 均 exit 0。对冻结 OpenAPI 生成 `/tmp/b6fe-review-t2/types.ts`，与仓库类型零差异，两者 SHA-256 均为 `2de5cf1cb020a6567668e7d995aefe9d180e2355f940c76c35583f6240cdedf0`。 |
| `node tests/b5-admin-school-search.mjs` | exit 0 |
| `node tests/b5-chat-capability.mjs` | exit 0 |
| `node tests/b5-error-mapping.mjs` | exit 0 |
| `node tests/b5-mock-contract.mjs` | exit 0 |
| `node tests/b5-order-checkout.mjs` | exit 0 |
| `node tests/b5-order-privacy.mjs` | exit 0 |
| `node tests/b5-text-roundtrip.mjs` | exit 0 |
| `node tests/b6-page-states.mjs` | exit 0，共 8/8；按任务跳过预加载器 `_env.mjs`。 |
| 审查工作树结束状态 | `git status --short` 输出 0 字节。临时产出均在 T2 目录，未安装依赖、未写工作树、未提交。 |

命令退出码见 `logs/results.tsv`，产物扫描见 `logs/bundle.json`，工作树状态见 `logs/git-final.txt`。
