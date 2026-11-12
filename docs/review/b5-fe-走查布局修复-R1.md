# b5 前端走查布局修复 · 独立审查 R1（b5fe-walk）

- 审查对象：`.worktree/b5fe-walk`，分支 `fix/fe/b5-walk-layout`，提交 `fd0c12bb`（父提交 `c5eedf93`）
- 审查方式：全新实例独立复核；只读业务代码 + 复跑命令 + 静态盒模型推导；仅新增本报告
- 审查基线口径：与实现者一致，测试统一用 `env -u NODE_OPTIONS node tests/<t>.mjs`（剥离宿主注入的 brokered fs 钩子，不改测试/仓库）

## 0. 结论

- **阻断：0 条**
- **建议：4 条**（S1–S4，见 §9）

四处修法在 CSS 语义上均成立：P1 同时解决了"盒子位置"（`align-self`）与"盒子宽度"（`width: fit-content`）；P2 消除了链接与按钮的垂直中心差；P3 在剩余内容列内以 `--container-max` 居中且不动侧栏/断点；P4 头部内边距与 `.page-container` 断点口径一致，`26rem` 单列扩散到注册/找回密码属同族页面的可接受一致性收益，未发现与契约/设计文档冲突。

**核心限定**：六个测试全部不加载、不断言本次任何 CSS（详见 §7）。"测试全绿"只能证明 JS 行为零回归，**不能作为布局修复有效的证据**；本报告的通过判定基于静态级联与盒模型推导，最终视觉仍需浏览器验收。

## 1. 范围核验（必查 1）

`git show --name-status fd0c12bb`：

```
M campus_frontend/src/components/ChatBubble.css
M campus_frontend/src/layouts/AdminLayout.css
M campus_frontend/src/layouts/UserLayout.css
M campus_frontend/src/pages/auth/auth.css
M campus_frontend/src/pages/order/order.css
A docs/review/b5-fe-走查布局修复-T1.md
```

- 5 个 CSS + 1 份自检报告，`6 files changed, 189 insertions(+)`，零删除、零新增代码文件。
- 逐文件读 diff 后确认：**无任何 JS/TS/TSX、接口、mock、测试断言、`package.json`/lock、`node_modules` 改动**；`campus_frontend/src` 下无 TSX 变更，`OrderCheckoutPage.tsx:364` 只是既有 actions 行的消费点。
- 提交作者/提交者均为 `oroiteS`，工作树初始干净；`node_modules` 仍为指向 int5 树的符号链接（未动）。

## 2. P1 聊天气泡（必查 2）— 通过

证据（`ChatBubble.css:6-20`）：

- 列表 `chat.css:198` 为 `display:flex; flex-direction:column`，未设 `align-items` → cross 轴默认 stretch；`li.chat-bubble` 因此被夹在 `max-width: min(78%, 34rem)` 并从容器左缘起排，`--mine` 的 `align-items:flex-end` 只在该 78% 盒内右对齐 → 这正是"气泡停在列表中间"的根因。
- 修后 `.chat-bubble` 增加 `align-self: flex-start` + `width: fit-content`；`--mine` 覆盖 `align-self: flex-end`（同特异性、后出现，级联正确）。**位置与宽度两个维度都处理了**，不构成"只挪盒子"的阻断情形。
- 长文本：`__body` 与 `__text` 都有 `overflow-wrap: anywhere`，`__text` 还有 `pre-wrap`；`fit-content` 的 max-content 受 `max-width`（78%/34rem）与可用宽度双重夹取，长文本在 78% 处换行，`anywhere` 保证无断点长串也不撑破（320px 视口下列表内容宽约 246px、78% 约 192px，仍有富余）。
- 图片气泡：`__image` 的 `max-width:100%` 在 `li` 宽度确定后按 body 内容盒解析，等比缩放 + `max-height:14rem` 不变；`fit-content` 的固有尺寸计算与百分比 `max-width` 的两阶段解析在主流浏览器均收敛到 `min(图片固有宽, li 宽)`，无循环依赖问题。
- meta 行：`__meta` 是 li 的列 flex 子项，宽度参与 li 的 `fit-content` 计算，不会比气泡窄；`--mine` 下随 `align-items:flex-end` 贴同侧，无 `overflow:hidden`，时间/已读/发送失败不会被裁切。
- `max-width: min(78%, 34rem)` 原样保留且仍生效（`34rem` = 544px 上限）。

说明（不影响通过）：`width: fit-content` 对**可见气泡**宽度实际是冗余的——`__body` 本身在列 flex 中是 shrink-to-fit，改前也不会被 78% 拉长；被拉成 78% 的是 `li` 盒。保留该声明无副作用，但 CSS 注释（`ChatBubble.css:4`）与 T1 §2 的"短消息被拉长"表述不准确，见 S3。

## 3. P2 结算操作行（必查 3）— 通过

证据（`order.css:284-306`，消费点 `OrderCheckoutPage.tsx:364-380`）：

- 三个控件：`Button`（提交订单）、`Button`（刷新价格）、`<Link>`（返回商品详情）。antd v6 按钮样式为 `display:inline-flex; align-items:center`（`antd/es/button/style/index.js:24-26` 实证），工程再以 `.order-detail__actions .ant-btn { min-height: var(--touch-target) }`（`order.css:297`，44px）统一高度。
- 改前父级缺 `align-items` → 默认 stretch：链接的 flex item 盒被拉到 44px，但行内文字仍在顶部 → 视觉上"比按钮高一点"。改后父级 `align-items:center`，链接再显式 `inline-flex + align-items:center + min-height:44px`，三者盒高均 44px、垂直中心一致。字号差异（antd 14px vs 链接继承 16px）带来约 1px 的严格基线偏差，视觉上等价于对齐，不构成缺陷。
- 窄屏：`flex-wrap: wrap` 与 `gap` 未动；换行后每行 item 仍 44px 高、`align-items:center` 按行生效，无重叠；链接的 44px 命中区反而补齐了原先行盒约 21px 的触控目标缺口（设计规范要求 ≥44px）。
- 副作用面：选择器限定 `.order-detail__actions > a`，仅命中 `OrderReviewPage.tsx:311` 的"返回订单详情"（同类语义，预期收益）；`OrderDetailPage.tsx:232` / `OrderPayPage.tsx:246` 的 actions 行内没有直接 `<a>`，仅按钮，`align-items:center` 对等高按钮无可见变化；不会把任何元素横向加宽。

## 4. P3 管理端容器（必查 4）— 通过（附口径限定）

证据（`AdminLayout.css:91-99`、`AdminLayout.tsx:29-54`）：

- 结构：`.admin-layout__frame`（row flex）→ `.admin-layout__sidebar`（14rem, shrink:0）+ `.admin-layout__content`（column flex, flex:1, min-width:0）→ header + `.admin-layout__main`。
- `max-width` 加在**主内容 main** 这一层，不在 frame/content 上，侧栏宽度 14rem、边框、`max-width:767px` 的"侧栏转顶部"均未触碰；sidebar 不会被收窄。
- 正确性：main 是 column flex 的 cross 轴项，仅 `max-width + margin-inline:auto` 会因 auto 外边距退化为 fit-content；补 `width:100%` 后先取内容列 100%，再被 75rem 夹住、交由 auto 外边距居中（`tokens.css:94`）。`box-sizing:border-box` 全局（`global.css:10-13`），`max-width` 含 padding，与 `.page-container` 同模型。
- 横向滚动：内容列 ≤1200 时 `width:100%` 无剩余空间、外边距为 0；>1200 时固定 1200 + 对称留白，均不超出内容列，不产生横向滚动。
- 断点：`max-width:767px` 的 frame 纵排、`min-width:1024px` 的 main padding 均保持原规则（`AdminLayout.css:100-122`），768/1024 判定未变。
- **口径限定**：与用户端真正一致的只有 `max-width: var(--container-max)`（1200px）。内边距仍不同：admin main 为 16px（≥1024 为 32px），用户 `.page-container` 为 16/32/48px（`global.css:132-149`）；≥1024 时内容内宽相差 32px。T1 只声称"同一 `--container-max` 居中容器"，措辞未越界，但若审查口径要求像素级一致则未达成，见 S4。

## 5. P4 头部/表单对齐（必查 5）— 通过

证据（`UserLayout.css:16-37`、`auth.css:25-31`）：

- `UserLayout.css` 改的是 `.user-layout__header-inner`，与 `AdminLayout.css` 的 `.admin-layout__header` 类名/文件均不相交，**不波及管理端壳层**；`UserLayout.tsx`、路由、DOM 未改。影响面是全部走 UserLayout 的用户端页面头部，改法为"向 `.page-container` 的既有断点内边距收敛"（<768 仍 16px；≥768 32px；≥1024 48px），属跨页统一，不是单页特判。
- `.auth-page > *` 作用于三个页面共用的直接子块（`LoginPage.tsx:83-160`、`RegisterPage.tsx:126-300`、`ForgotPasswordPage.tsx:109-252`）：`PageHeader`、`form.auth-form`、`.auth-form__demo`/`.auth-form__links`。`26rem` 沿用 `.auth-form` 原上限，`width:100%` 保证 320px 下只受 padding 约束；规则在文件末尾，`margin-inline` 不被 `.auth-form__demo` 的 `margin` 简写覆盖（已核级联顺序）。
- 扩散是否可接受：登录/注册/找回密码同属 auth 族，三页此前都是"416px 表单贴 1200px 容器左缘"，统一居中不改变任何交互/DOM/可访问名。检索 `docs/plan/frontend/*`：设计规范只约束令牌、≥44px 触控、320px 起无横向滚动、768/1024 断点，**未规定 auth 页宽度或左对齐**，不存在契约冲突；也未发现与 `docs/api` 相关的界面契约。
- 限定：`26rem` 是全宽度上限而不是新容器，超宽屏下表单与头部品牌不再共享左缘（这是"居中窄列"的正常形态）。是否接受属视觉取向，需浏览器走查确认，非阻断。

## 6. 独立复跑（必查 6）

工作目录 `campus_frontend/`，全部使用仓库内二进制（不安装、不改 lock）：

| 命令 | 结果 |
| --- | --- |
| `node_modules/.bin/tsc -b` | exit 0，零输出/零错误 |
| `node_modules/.bin/oxlint src` | `Found 0 warnings and 0 errors`，102 files，exit 0 |
| `node_modules/.bin/oxlint src/components/ChatBubble.css` | `No files found to lint`，exit 1（佐证 oxlint 不解析 CSS，T1 说明属实） |
| `env -u NODE_OPTIONS node tests/b5-order-checkout.mjs` | exit 0（乱序/重确认/unknown/切号/9001 等断言通过） |
| `env -u NODE_OPTIONS node tests/b5-chat-capability.mjs` | exit 0（SEND/READ 交错、断连造场、完整窗口页与布局联动等通过） |
| `env -u NODE_OPTIONS node tests/b5-order-privacy.mjs` | exit 0（负例矩阵、变异负控通过） |
| `env -u NODE_OPTIONS node tests/b5-error-mapping.mjs` | exit 0 |
| `env -u NODE_OPTIONS node tests/b5-text-roundtrip.mjs` | exit 0 |
| `env -u NODE_OPTIONS node tests/b5-mock-contract.mjs` | exit 0 |

与实现者结论一致：静态检查 0 错、六测全绿。**未复跑 `c5eedf93` 基线**（环境纪律禁止动工作树/切分支），T1 的"与基线逐字节一致"我未能实测复现；但由于改动仅 CSS、且测试不加载/断言样式（见 §7），该结论在逻辑上可接受，对本次判定不构成证据。

## 7. 关键判断：六个测试是否覆盖本次 CSS 改动？（必答）

**没有覆盖，一条也没有。**

实证：

- `grep -rn "getComputedStyle|offsetWidth|offsetHeight|getBoundingClientRect|scrollWidth" tests/ src` → 零命中；测试全程无任何布局测量或计算样式断言。
- `grep -rn "user-layout|admin-layout|header-inner|auth-page|chat-bubble|order-detail" tests/` → 零命中；测试甚至没有引用本次改动的类名。
- `grep -rn "\.css" tests/*.mjs` → 零命中；测试不加载样式表。`b5-order-checkout` / `b5-chat-capability` 用 `renderToStaticMarkup` + jsdom 渲染 DOM 并断言文本/行为，而 jsdom **不实现布局**，`align-self`、`fit-content`、`max-width`、`margin-inline:auto` 在 jsdom 里不会产生任何可测几何结果。
- 因此"六测全绿"只证明：TS 编译通过、既有 JS 行为（路由/门禁/请求/状态机/可访问属性）零回归。**它不是视觉通过，也不能证明四处布局问题已被修复**；把 jsdom 绿当成视觉通过属于无效论证。

替代判据（本次采用，可复核）：

1. **级联推理**：确认每条新增声明命中目标元素、特异性/顺序未被覆盖（`--mine` 覆盖、`auth-page > *` 置于文件末尾、媒体查询在基础规则之后）。
2. **盒模型算术**（border-box + token 实值）：
   - P1：列表列 flex 无 `align-items` → 改前 li 的 cross 尺寸被 stretch 夹到 `min(78%,544px)`；改后 `align-self` 决定起排边、`width:fit-content` 决定盒宽，`min(78%,544px)` 仍为上限；320px 时上限约 192px，长文本在 `anywhere` 下换行。
   - P2：按钮与链接的 border-box 高均为 `--touch-target: 2.75rem` = 44px，父级 `align-items:center` 使三者垂直中心同线（严格基线差 ≈1px，字号 14 vs 16）。
   - P3：1440px 视口下内容列 1216px → main = min(1216,1200) = 1200px，左右 auto 外边距各 8px；1920px 下左右各 248px；≤1200px 时 main = 100% = 内容列宽，无溢出。
   - P4：768/1024 断点下 `.user-layout__header-inner` 与 `.page-container` 的左右 padding 均为 32/48px，内容盒左右缘同轴；`auth-page` 子块宽 = min(100%, 416px) 且水平居中。
3. **静态副作用面审计**：用类名/选择器命中范围确认无跨壳层、无跨页面误伤（见 §2–§5）。

**仍然缺的判据**：真实浏览器的 computed layout / 截图对比（尤其 320px、768/1024 断点、1440/1920 宽屏）。本报告不声称完成视觉验收。

## 8. 自检报告自洽性（必查 8）

与 `git diff c5eedf93 fd0c12bb` 对照：

- 改动清单 5 项、文件/行号全部可对上（`ChatBubble.css:10/11/18`、`order.css:288/302-306`、`AdminLayout.css:95-97`、`auth.css:25-31`、`UserLayout.css:23/27-37`）；"+41 行"与实际 6+5+13+8+9=41 一致；"未改 TSX/测试/mock/接口/package" 属实。
- "未做项"（P3 可选的动作行居中、P2 仅直接子链接、P1 依赖列 flex、P4 全站头部内缩、未做浏览器验收）与代码一致，无夸大通过。
- 但存在三处**表述不准确**（不影响修复结论，见 S3）：① 把按钮 44px 归因于"antd Button 自带 min-height"，实际来自项目规则 `order.css:297`；② "短消息被拉长"实际是 li 盒被 stretch，可见气泡本就是 shrink-to-fit；③ P3 解释中"auto 外边距把主轴尺寸压成 fit-content"应为 cross 轴（列 flex 的宽度）。
- 另有两处**残余风险漏项**：P3 宽屏下 header 与居中 main 的左缘错位（S1）；P4 断点处 header 可用内宽收窄可能引起导航提前换行（S2）。

## 9. 建议清单（4 条，均不阻断）

- **S1（P3，视觉一致性）**：`max-width` 只加在 main 上。720p 以上到 1440px 影响很小（1440 时 header 文字与 main 内容左缘差约 24px），但 1920px 时 main 居中留白各 248px，header 仍是通栏 16px 内边距，左缘错位可达约 264px。建议后续把 header 内容纳入同一 `--container-max` 容器（或明确接受"header 通栏"），并在 T1 残余风险中登记。
- **S2（P4，断点回归面）**：768/1024 两档 header 内容区左右各多 16px（合计 32px）。学生态 8 项导航在 1024px 附近可能由一行变两行（`ul` 有 `flex-wrap`，不会横向滚动，但 header 会变高）。建议浏览器在 1024/768/320 三档各看一眼学生态头部；T1 未列此风险。
- **S3（文档/注释准确性）**：修正 T1 与 CSS 注释中的三处归因（antd 自带高度、气泡被拉长、主轴/cross 轴），避免后续维护者按错误前提改样式。
- **S4（P3，口径措辞）**：admin 与用户端只统一了 `max-width`，内边距仍差 16/32px（≥1024 内容内宽差 32px）。若产品要求"与用户端像素级同口径"，需另议 padding；建议在报告/注释中把"同一容器"限定为"同一最大宽度"。

## 10. 残余风险

- 全部结论未经真实浏览器渲染验证；`align-self/fit-content` 的实际贴边、图片气泡缩放、结算行基线、管理端宽表在 1200px 容器内的横向滚动表现、登录页 26rem 单列观感，均需浏览器确认。
- 管理端宽表/多列表格由通栏改为 1200px 容器后，可能出现容器内横向滚动（`admin.css` 仅对 `[role='region']` 兜底），需在 1024/1440 实机确认。
- `.auth-page > *` 是面向"未来直接子元素"的通配规则；后续若给 auth 页加通栏元素（如全宽提示条）会被强制 26rem，属于可维护性风险。
- P1 依赖 `.chat-window__list` 维持纵向 flex；若改为 grid/其他布局，`align-self` 语义需重新确认。
- 未复跑基线输出，"逐字节一致"仅接受为逻辑推论，非实测。

## 11. 边界声明

本审查**未做浏览器视觉验收**：无 Playwright/真实浏览器截图，无 computed layout 测量，未启动 dev server。所有"通过"均指 CSS 级联与盒模型推导自洽、无范围外改动、无静态可判定的副作用；jsdom 全绿不作为视觉通过证据。最终验收需在浏览器按 320 / 768 / 1024 / 1440+ 四档复核 P1–P4。

## 12. 写权限

本报告为唯一新增文件，单独提交；提交后 `git status` 干净。审查结束时已释放该工作树写入 owner。

---

# R2 复审：S1 补修 e6cb66ed

- 复审对象：`e6cb66ed`。**实际父提交是 `da6f629a`（R1 报告提交），不是任务描述里的 `fd0c12bb`**；链路为 `c5eedf93 → fd0c12bb → da6f629a → e6cb66ed`，属正常叠加，不影响范围判定。
- 范围：仅 `campus_frontend/src/layouts/AdminLayout.css` 与 `docs/review/b5-fe-走查布局修复-T1.md` 两个文件；无 TS/JS/测试/mock/接口/package 改动（`git show --name-status` 实证）。
- 结论：**0 阻断 / 1 建议**（建议仅为新写报告文字订正，代码通过）。

## R2-1. padding 公式的百分比基准与五档对齐（必查 1）

**百分比基准**：`padding` 的百分比按**包含块的 inline-size（width）**解析，既不是元素自身内容宽，也不是视口。`.admin-layout__header` 是 `.admin-layout__content`（column flex）的 flex 子项，其包含块是 flex 容器的 content box，宽 `W` = 视口 − 侧栏 224px（`<768` 时 frame 纵排，W = 视口宽）。本例 header 为 cross 轴 stretch、无 width/max-width/auto margin，其 border-box 宽也恰为 `W`，因此"自身宽度"与"包含块宽度"数值重合；若未来给 header 加自动外边距或显式宽度，公式需重推。

**恒等推导**：main 宽 `min(W, 1200)`，`margin-inline:auto` → 左偏移 `o = max(0, (W − 1200)/2)`，main 内容左缘 = `o + p_main`；header `padding-inline = max(p_main, (W − 1200)/2 + p_main) = p_main + max(0, (W − 1200)/2) = o + p_main`。两侧对称，右缘同理，故任意 W 下同值。

| 视口 | 内容列 W | main 左偏移 o | p_main | main 内容左缘（相对 W） | header padding-inline | 同值 | 绝对 x（含 224 侧栏） |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1440（≥1024） | 1216 | 8 | 32 | 8 + 32 = **40** | max(32, 40) = **40** | 是 | 224 + 40 = **264** |
| 1920（≥1024） | 1696 | 248 | 32 | 248 + 32 = **280** | max(32, 280) = **280** | 是 | 224 + 280 = **504** |
| 1024（≥1024） | 800 | 0 | 32 | **32** | max(32, −168) = **32** | 是 | 224 + 32 = **256** |
| 768（768–1023） | 544 | 0 | 16 | **16** | max(16, −312) = **16** | 是 | 224 + 16 = **240** |
| 375（<768） | 375 | 0 | 16 | **16** | max(16, −396.5) = **16** | 是 | **16**（侧栏横排，无 224 偏移） |

- 1440/1920 由居中项主导；1024/768/375 由 `max()` 的 token 兜底项主导。
- 该修法同时补齐了 1024–1423 档：改前 header 固定 16px 而 main 在 ≥1024 是 32px，两者本就差 16px；改后一致（1440 的 40 已包含这一项）。
- 数值假设 `1rem = 16px`、macOS overlay 滚动条（不占宽）。经典滚动条会同时缩小两侧的 `W`（整体数值偏移约半个滚动条宽），但 header 与 main 共用同一个 `W`，**对齐关系不变**。

## R2-2. 副作用核查（必查 2）

- **横向滚动：无。** `box-sizing:border-box`（`global.css:10-13`），padding 计入 header 宽度。W > 1200 时两侧 padding 之和 = `(W − 1200) + 2·p_main`，内容宽 = `1200 − 2·p_main`（≥1136px）；W ≤ 1200 时两侧之和仅 32/64px，320px 视口仍余约 288px。任何 W 下 padding 总和 < W。
- **sticky：N/A。** 管理端 header 本就没有 `position: sticky`（`AdminLayout.css` 全文无 `sticky`/`position`/`overflow` 规则），本次也未新增；用户端 `.user-layout__header` 的 sticky 未被触碰。
- **border-bottom：仍通栏。** header 仍由 column flex stretch 撑满内容列（未加 width/max-width/负 margin），padding 在 border box 内侧，底边仍横贯内容列；"通栏"指内容列（侧栏右侧），改前改后一致。
- **<768：无变化。** 侧栏横排规则未动；base 仍为 `padding-block: 8px` + `padding-inline: 16px`（`max()` 在 W<1200 时取 16），与改前 `8px 16px` 完全相同。
- 768–1023：仍 16px，与改前一致（该档 main 也是 16px，本就对齐）。
- ≥1024：header 左右由 16px → 32px（1024–1423 可见右移 16px），是与 main 的 ≥1024 padding 对齐的**预期变化**；header 内只有一个短文本 span（`AdminLayout.tsx:47`），无换行/溢出路径。

## R2-3. 报告订正核对（必查 3）

- **44px 出处：已订正且属实。** `order.css:297-299` 的 `.order-detail__actions .ant-btn { min-height: var(--touch-target) }` 才是 44px 来源；T1 现写 `order.css:297`，并明确"不是 antd 自带"。antd 只提供 `inline-flex + align-items:center`（`antd/es/button/style/index.js:24-26`）。
- **cross 轴表述：已订正且属实。** T1:89 改为"cross 轴（交叉轴，水平方向）…注意是 cross 轴，不是主轴"，与 column flex 的宽度方向一致。
- **token 数值：已订正且属实。** `tokens.css:56/57`：`--space-6 = 2rem/32px`、`--space-8 = 3rem/48px`；T1 将 P4 头部内缩由错误的 8/16px 改为 16/32px，正确。
- **代码注释"主轴"遗留：已如实记录，但定位信息过期。** `AdminLayout.css` 现 **:98** 仍写"auto 外边距把主轴尺寸压成 fit-content"，T1 §5 第 3 条已记录为未修遗留；但 T1 写的是 `:93-94`（本次在 header 处插入 6 行后已下移到 :97-98）。同句"按'只改报告文字、不改代码'的要求未改动"与本次同时改了 CSS 的事实相左，准确说法应是"本次未顺手改该注释"。
- **新发现（S5）**：T1:205 的 S4 段落把方向写反——admin padding 为 16/32，用户端为 32/48，管理端是**少内缩 16px**（内容更靠近容器边缘），不是"多内缩 16px"；括号"32 vs 16、48 vs 32"把用户端断点错位了一档，应为"16 vs 32、32 vs 48"。"若要求像素级一致需把 admin ≥1024 padding 改为 `--space-8`"这一结论方向正确，但只改 ≥1024 仍会留下 768–1023 的 16px 差，需同时补 `≥768: --space-6` 才真正同口径。
- 其他小偏差：T1:194 的 `:105-115` 实际媒体查询到 `:114`；"共 3 处规则"实为 2 条 header 规则（main 规则未动）。均不影响结论。

## R2-4. 范围与复跑（必查 4）

- 提交仅 2 文件：`AdminLayout.css`（+11/−1）、T1 报告（文字）。无业务逻辑/接口/mock/测试/package 变更。
- 复跑（`env -u NODE_OPTIONS`）：`tsc -b` exit 0；`oxlint src` 0 warnings / 0 errors（102 files）；六测全 exit 0（order-checkout / chat-capability / order-privacy / error-mapping / text-roundtrip / mock-contract）。输出与我 R1 轮一致。
- 测试仍不加载/断言任何 CSS（R1 §7 结论不变）：上述全绿只证明 JS 行为零回归，**不构成视觉通过**。

## R2-5. 建议（1 条，纯文档）

- **S5**：订正 T1 §5 的三处文字——S4 段"多内缩 16px / 32 vs 16 / 48 vs 32"应改为"少内缩 16px / 16 vs 32 / 32 vs 48"并补 768–1023 档；"主轴"注释的定位 `:93-94` 应改为 `:98`；"只改报告文字、不改代码"改为"本次未顺手改该注释"。不影响 `e6cb66ed` 的代码通过。

## R2-6. 残余风险

- 五档数值为盒模型推导，未做浏览器 computed layout/截图验收；经典滚动条、字体缩放（浏览器最小字号/200% zoom）下绝对值会变，但 header/main 共用同一 `W` 的对齐关系不变；zoom 会同时缩放 rem 与 px 表达式，理论上仍恒等，但建议实机看一眼。
- 1024–1423 顶栏文字右移 16px 属预期，但需走查确认观感。
- R1 的 S2（用户端 768/1024 头部导航换行）仍未浏览器复测；S4 的 admin/user padding 16px 差仍在。
- 管理端宽表在 1200px 容器内的横向滚动表现仍未实机确认。

## R2-7. 边界与写权限

本节同样**未做浏览器视觉验收**，jsdom 不参与样式计算。R2 仅追加本节到 R1 报告并单独提交；提交后 `git status` 干净，释放该工作树写入 owner。
