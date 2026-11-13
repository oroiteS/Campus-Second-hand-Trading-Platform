# b5 前端走查修复 2 · R1 独立审查

_2026-11-13 · 独立审查员（全新实例，未参与实现，只审不修业务代码）· `.worktree/b5fe-chart` · `fix/fe/b5-walk-chart` · 受验 HEAD `67806b44`（父 `7c52fa0e`）_

---

## 一、结论

**1 阻断 / 3 建议。** P1（图表配色、图例限额、对比度）与 P3（antd 弃用迁移）经源码与安装包实证判定通过；P2 的 `<a>` 包裹写法本身正确，但在**本仓库 mock 数据形态**下"新标签打开原图"会被浏览器拦截，走查所用 mock 环境点击无反应，故列为阻断。

| 级别 | 编号 | 一句话 |
| --- | --- | --- |
| 阻断 | B-1 | mock 聊天图片是 `data:` URL，主流浏览器禁止顶层导航到 `data:`，走查（mock=true）下点击图片无任何反应，"可放大"实际不可用 |
| 建议 | S-1 | 深色下坐标轴线/刻度/网格仍是 G2 浅色主题的黑色（约 1.07:1 / 1.00:1，实际不可见），本轮只修文字，同一根因未闭环 |
| 建议 | S-2 | 分类数恰为 11 时，第 11 个真实分类被改名成「其他（1 类）」，图上丢失其名称（表格仍在） |
| 建议 | S-3 | P2 的 `title`（含"在新标签打开"）与 `aria-label` 文案不一致；`img alt` 与链接名重复播报，建议统一为一条并让图承担装饰 |

**范围判定：通过。** `git show --stat 67806b44` 恰 4 个源码文件 + 1 份报告（+169/−13）：`ChatBubble.css`、`ChatBubble.tsx`、`StatsPage.tsx`、`MyProductsPage.tsx`、`docs/review/b5-fe-走查修复2-T1.md`。无 `package.json` / `pnpm-lock.yaml` / 依赖 / `node_modules` 符号链接改动，无测试文件与断言改动，无其他工作树写入。起始与结束时 `git status` 均干净（仅 `!! campus_frontend/node_modules` 忽略项）。

## 二、受验对象与依赖实证

实际安装版本（pnpm 布局，从 `.pnpm` 目录逐个读取 `package.json`，非凭记忆）：

| 包 | 版本 | 说明 |
| --- | --- | --- |
| `@ant-design/charts` | 2.6.7 | 应用直接依赖 |
| `@ant-design/plots` | 2.6.8 | charts 依赖，`Column`/`Line` 的真实实现 |
| `@antv/g2` | 5.4.8 | 图表内核（主题、组件推断） |
| `@antv/component` | 2.1.12 | 轴/图例组件（样式前缀解析） |
| `antd` | 6.6.6 | 主题 token 与 Modal |

T1 报告所述版本链与实测一致。

## 三、逐项判定

### 1. 范围 —— 通过

见上。另核 `git log --oneline -3`：`67806b44` 的父提交为 `7c52fa0e`，与任务一致；无夹带提交。测试目录 `campus_frontend/tests/` 未出现在 diff 中。

### 2. P1-a 配色 API 是否真实存在 —— 通过（逐个 key 有类型与运行时代码双向出处）

先说明一个**必须写明的限制**：G2 的 `AxisComponent` / `LegendComponent` 都带 `[key: string]: any` 索引签名（`@antv/g2/lib/spec/component.d.ts:26-44`），所以**传错 key 名 `tsc` 不会报错**。本轮判定不能依赖"类型过了"，必须落到运行时。

| 传入 key | 类型定义出处 | 运行时如何生效 |
| --- | --- | --- |
| `axis.x` / `axis.y` | `@antv/g2/lib/spec/mark.d.ts:57`（`axis?: … Record<PositionChannelTypes, AxisComponent>`） | `lib/runtime/transform.js:227-247` `addGuideToScale` 把 `axis[channel]` 写成 `scale[channel].guide`；`Column`/`Line` 是 `type:'view'`（`@ant-design/plots/es/core/plots/column/index.js:35-50`），`lib/composition/view.js:29-33` 把 view 的 `axis` 深合并下发给子 mark |
| `axis.{x,y}.labelFill` | `@antv/component/lib/ui/axis/types.d.ts:145`（`PrefixStyleProps<Partial<AxisLabelStyleProps>, 'label'>`）+ `:97-124`（`AxisLabelStyleProps` 与 `keyof TextStyleProps` 求交，含 `fill`） | `@antv/g2/lib/component/axis.js:342-345` 把未识别键收进 `userDefinitions` 并覆盖主题；`:375-383` 交给 `new Axis({style})`；`@antv/component/lib/ui/axis/guides/labels.js:221` `subStyleProps(attr,'label')` 落到文字 |
| `axis.{x,y}.labelOpacity` | 同上（`TextStyleProps.opacity`） | 同上；G2 主题默认 0.45 被覆盖为 1 |
| `legend.color` | `@antv/g2/lib/spec/mark.d.ts:58`（`legend?: … Record<AtheisticChanelTypes, LegendComponent>`） | `transform.js:247` `color: { guide: legend.color }`；`lib/component/legendCategory.js:180-200` 把 `style` 合并到 `legendCategory` 主题之上 |
| `legend.color.itemLabelFill` | `@antv/component/lib/ui/legend/category/items.d.ts:22`（`PrefixStyleProps<CallableItemStyle,'item'>`）→ `item.d.ts:11,13`（`ItemTextStyle = Omit<TextStyleProps,'text'>`，`PrefixObject<…,'label'>`） | `items.js:79` `subStyleProps(attributes,'item')` → `item.js:225` `subStyleProps(attr,'label')` |
| `legend.color.itemLabelFillOpacity` | 同上（`opacity`） | 同上；默认 0.9 被覆盖为 1 |

主题默认值出处（实现者声称的根因属实）：`@antv/g2/lib/theme/create.js:198-199`（轴 `labelFill: colorBlack`、`labelOpacity: alpha45`）、`:287-288`（分类图例 `itemLabelFill: colorBlack`、`itemLabelFillOpacity: alpha90`）。

选项合并链也核过，不会把默认项冲掉：`@ant-design/plots/es/core/base/index.js:128` 用 `mergeWithArrayCoverage({}, base, default, options)` 深合并，`Column` 默认的 `axis.x/y.title=false` 得以保留（否则轴标题会重新冒出来）；`es/hooks/useChart.js` 的 `useEffect [config]` 在 token 变化时 `chart.update()`，系统深浅切换会重绘，不会停在旧色。

**结论**：4 组 key 全部真实存在且能到达渲染层，不是静默无效的无效键。

### 3. P1-b 图例限额 —— 通过（附 1 条边界建议 S-2）

- **求和恒等**：后端 `campus_backend/src/services/stats_service.py:54-72` 中 `product_count` 就是同一批聚合行的求和，`category_distribution` 与它同源，故 `Σ distribution ≡ product_count` 是构造性保证；mock `campus_frontend/src/api/mock/admin.ts:365-376` 用 `MOCK_CATEGORIES × categoryCounts()`，商品分类为必填外键、种子与新建均取启用分类，求和同样等于 `products.length`。实现取 `Σ(top10) + Σ(rest)`，合并不丢数。
- **并列名次**：`sort((a,b)=>b.product_count-a.product_count || a.category_id-b.category_id)`（`StatsPage.tsx:36`）稳定且确定；第 10/11 名同值时按 `category_id` 升序取舍，不影响总和，只影响"谁单独成柱"，可接受。
- **`N` 口径**：`N = restCategories.length`，即**剩余分类数**（不是剩余商品数），与「其他（N 类）」措辞一致。
- **数值表未截断**：表格仍遍历 `overview.category_distribution` 全量（`StatsPage.tsx:49`），`details/summary`、`role="region"`、`tabIndex`、`caption` 结构未动。
- **`aria-label` 与渲染一致**：`StatsPage.tsx:43` 生成「共 X 个分类，图中显示商品数最多的 10 项，其余 N 类合并为「其他（N 类）」；完整数值见下方表格」；X 为真实总数、10 为单独成柱数、N 为合并类数，与"10 根真实柱 + 1 根合并柱"逐项对得上，不再出现"说 X 画 11"的错位；分类 ≤ 10 时省略合并分句。
- **边界（S-2）**：`restCategories.length === 1` 时会把唯一的剩余分类整体改名为「其他（1 类）」，该分类真名从图上消失（表格可见）。建议 `restCategories.length <= 1` 时不做合并。

### 4. P1-c 对比度 —— 通过（数值可复现，且确实把不透明度算进去了）

用 antd 6.6.6 的 `theme.getDesignToken` 直接取本应用 `createAntdTheme(isDark)` + `darkAlgorithm` 的真实 token（非估算）：

- 深色 `colorText = rgba(255,255,255,0.85)`、`colorTextSecondary = rgba(255,255,255,0.65)`、`colorBgContainer = #141414`
- 浅色 `colorText = rgba(0,0,0,0.88)`、`colorTextSecondary = rgba(0,0,0,0.65)`、`colorBgContainer = #ffffff`

按 WCAG 2.x 相对亮度、半透明前景先与底色合成后复算（独立脚本，结果与 T1 表格吻合到 0.01）：

| 外观 | 元素 | 合成色 | 底色 | 对比度 |
| --- | --- | --- | --- | --- |
| 深色 | 图例 `colorText@0.85` | `#dcdcdc` | `#141414`（antd Card） | **13.43:1** |
| 深色 | 轴 `colorTextSecondary@0.65` | `#adadad` | `#141414` | **8.21:1** |
| 深色 | 图例 | `#ddddde` | `#1a1d26`（`--color-surface`） | **12.40:1** |
| 深色 | 轴 | `#afb0b3` | `#1a1d26` | **7.76:1** |
| 浅色 | 图例 `colorText@0.88` | `#1f1f1f` | `#ffffff` | **16.48:1** |
| 浅色 | 轴 `colorTextSecondary@0.65` | `#595959` | `#ffffff` | **7.00:1** |

**是否把"文字不透明度"算进去了**：算了，而且是本轮的关键。实现同时传了 `labelOpacity: 1` / `itemLabelFillOpacity: 1`，把 G2 主题的 0.45 / 0.9 抬回 1；若只换色不抬不透明度，轴文字为 `#5d5f65`，在 `#1a1d26` 上仅 **2.64:1**（我复算 2.63，四舍五入同）。修复前（浅色主题黑字 × 0.45）在 `#141414` 上是 `#0b0b0b`、**1.07:1**，与走查"深底深字"一致。

**浅色没有改坏**：浅色下轴 7.00:1、图例 16.48:1，均优于修复前（黑字 × 0.45 约 3.3:1），不存在"只顾深色把浅色做差"。

**未闭环的部分（S-1）**：同一套浅色主题给坐标轴 `lineStroke`/`tickStroke` 是 `#000` × 0.45、`gridStroke` 是 `#000` × 0.10（`create.js:191-210`），在 `#141414` 上分别约 **1.07:1** / **1.00:1**，深色下轴线、刻度与网格实际不可见。本轮只覆盖了文字，图"看着没框"的问题仍在。更彻底的做法是给 `Column`/`Line` 传 `theme="classicDark"`（或按 `isDark` 切换 `@antv/g2` 主题）再叠加本轮的 token 覆盖。

### 5. P2 聊天图片 —— 写法正确，但 mock 环境下功能不成立（B-1）

- **嵌套/语义**：`<a>` 内包 `<img>` 合法（`a` 允许 flow content），不构成嵌套可交互元素（`img` 非交互），未把整条气泡变成链接，点击区域就是图片本身（`ChatBubble.css:57-73` 中 `display:block` + 图片 `max-width:100%`，容器 `width:fit-content`）。
- **`rel`/`target`**：`rel="noopener noreferrer"` + `target="_blank"`，防反向控制与 Referer 泄露，到位。
- **`alt`**：保留「我/对方发送的图片消息」，到位；但链接 `aria-label` 与 `img alt` 同时存在会在部分读屏器里重复播报（S-3）。
- **焦点可见性**：`:focus-visible` 用 `--focus-outline`/`--focus-offset`（`tokens.css:47-48`），气泡 body 无 `overflow:hidden`，2px 外扩轮廓不会被裁切，通过。
- **加载失败 fallback**：`onError` 仍置 `imageBroken`，渲染分支改为 `role="img" aria-label="图片加载失败"` 的 `<span>`（`ChatBubble.tsx:50-56`），`<a>` 随之卸载，不会留下死链，通过。
- **B-1（阻断）**：mock 的聊天图片 URL 是 **`data:` URL**——`src/api/mock/conversations.ts:76-80` 走 `svgDataUrl`，`src/api/mock/imageData.ts:51` 返回 `data:image/svg+xml,…`，上传图片经 `readFileAsDataUrl` 同样是 data URI。Chrome 60+/Firefox 59+ 起**禁止顶层导航到 `data:`**，Safari 亦限制，因此 `target="_blank"` 指向 data URI 时点击/回车只会被拦下（控制台报 "Not allowed to navigate top frame to data URL"），新标签不会显示图片。历史看板记载走查在 **mock=true** 的隔离浏览器里进行（`docs/plan/进度看板.md` 补记九），即本功能的验收环境恰好是它失效的环境。真实后端不受影响：`campus_backend/src/model.py:231` 返回 `/api/images/{id}`，图片路由「Bearer 优先、缺失回退图片 Cookie」且 Cookie `Path=/api/images`（`src/common/auth.py:26`），新标签直连可带 Cookie 授权。
- 建议修法（择一）：① 用已装 antd 的 `<Image preview>` 做页内灯箱（支持缩放、`data:`/http 都可用，零新依赖）；② 显式识别 `data:` 分支走页内预览，仅 `http(s)` 走新标签；③ 让 mock 产出可直连的 `http` 图片地址。

### 6. P3 antd 迁移 —— 通过

- `node_modules/antd/es/modal/interface.d.ts:112-114`：`focusTriggerAfterClose` 标注 `@deprecated Please use focusable.focusTriggerAfterClose instead`，`focusable?: FocusableConfig`。
- `node_modules/antd/es/drawer/useFocusable.d.ts:2-8`：`FocusableConfig { focusTriggerAfterClose?: boolean; trap?: boolean }`，且 `useFocusable(focusable, defaultTrap, legacyFocusTriggerAfterClose)` 保留旧参数回退。
- 运行时：`node_modules/antd/es/modal/Modal.js:108-111` 以 `useFocusable({...}, mergedMask, focusTriggerAfterClose)` 合并，`:178`/`:252` 使用合并结果。`focusable={{focusTriggerAfterClose:true}}` 与旧写法语义等价（默认值本就为 true），且不再触发弃用提示。
- `cancelButtonProps={{autoFocus:true}}` 与 `focusable.trap` 无冲突，改动位置（`MyProductsPage.tsx:223`）正确。

### 7. 独立复跑 —— 与实现者结论一致

| 项 | 命令 | 结果 |
| --- | --- | --- |
| 六测试 | `env -u NODE_OPTIONS node tests/<f>.mjs` ×6 | 全部 `exit 0`（b5-order-checkout / b5-chat-capability / b5-order-privacy / b5-error-mapping / b5-text-roundtrip / b5-mock-contract），末行均为各自"测试通过"结论 |
| 类型 | `node_modules/.bin/tsc -b` | `exit 0` |
| 类型（全量） | `node_modules/.bin/tsc -b --force` | `exit 0` |
| Lint | `node_modules/.bin/oxlint src` | `Found 0 warnings and 0 errors`，102 files / 116 rules |

复跑前后 `git status` 干净，未生成被跟踪的构建产物；未安装/升级任何依赖，未触碰 `package.json`/lock/符号链接。

### 8. 关键判断：六测试是否覆盖本次改动 —— **不覆盖**

**结论：不覆盖。** 具体到三类改动：

- **CSS**（`ChatBubble.css` 新增 11 行）：六测试不加载样式表、不做布局/计算色，无法证明焦点轮廓、圆角、`cursor` 生效。
- **图表配置**（`StatsPage.tsx` 的 `axis`/`legend`/top10 聚合）：`StatsPage` 未被任何测试挂载；G2 走 canvas，jsdom 无 2D 上下文，即使挂载也画不出轴与图例。**top10 聚合与 `aria-label` 文案更是零断言**——mock 只有 7 个分类（`src/api/mock/categories.ts:17-25`），永远走不到"合并其他"分支。
- **DOM 包裹**（`ChatBubble` 的 `<a>`）：`b5-chat-capability` 确实以 jsdom 挂载了真实 `ChatWindowPage`，但该构建 `VITE_USE_MOCK=false`（`tests/b5-chat-capability.mjs:573`）且 axios adapter 全部用文本夹具（`historyPage`/`historyMessage`，`:888`、`:962` 起），`content_type:'image'` 的消息从未进入渲染，新 `<a><img></a>` **连一次都没有被执行过**；更没有对 `href`/`rel`/`aria-label`/焦点的断言，jsdom 也不会触发图片 `onError`。T1 报告中"P2 未触发测试断言冲突…DOM 文本与结构断言无交集"的结论方向正确，但"结构无交集"的措辞容易被误读成"新结构已被渲染且未破坏断言"——实际是**新结构根本未被渲染**。

**因此"测试全绿"能证明**：改动没有引入语法/类型/lint 回归；聊天页仍能挂载；订单、隐私、错误映射、文本往返、导入六个既有契约链路未被波及；`tsc` 对 `MyProductsPage` 的 antd 新属性名接受（这条有实质意义，因为 `focusable` 是真实类型字段）。

**不能证明**：轴/图例文字在深色下真的变成了 `colorText*`（G2 组件类型带索引签名，键名写错也能过 `tsc`——本轮只能靠读安装包源码判定）；图例从 188 项降到 11 项后的实际排布；「其他（N 类）」的求和与 `aria-label` 的准确性；深色轴线/网格仍不可见；链接在 mock 下点击无反应（B-1 正是"全绿"掩盖掉的那类问题）；焦点可见性与触控点击区域。

**一句话**：这六个测试保的是"别的功能没被这次改动弄坏"，不是"这次改动做对了"；本次三项修复的正确性证据全部来自源码/类型/取值复核，而非测试。

## 四、残余风险

1. **B-1 的浏览器行为**依据的是各浏览器对顶层 `data:` 导航的既有拦截策略，本次未在真实浏览器复现（见边界声明）；若走查环境实际连真实后端，则 B-1 降级为"mock 演示不可用"的体验缺陷，代码本身无需改。
2. **深色轴线/刻度/网格不可见（S-1）**未修；分类柱色仍只有 3 色、11 项循环复用（沿旧），图例与柱的对应关系在 11 项时辨识度有限。
3. **图例排布**：11 项图例在窄屏（320/768）会换行并挤压绘图区高度，未验；长分类名在 x 轴的旋转/省略也未验。
4. **`aria-label` 的"共 X 个分类"**仍以大数开头，虽有后半句解释，快速浏览的读屏用户可能先得到"188 个分类"的印象；可考虑改为"图中显示前 10 类，另 N 类合并"起句。
5. **P2 语义细节**：`title` 与 `aria-label` 不一致（S-3）；`img alt` 与链接名重复；`cursor:zoom-in` 与实际行为（开新标签）不完全对应。
6. **P3** 仅做属性迁移，未做真实浏览器焦点回归；依据类型与 `useFocusable` 合并逻辑判定等价。
7. **求和口径**：图表总额等于 `product_count` 依赖"每个未删除商品都有分类"这一后端不变量（`stats_service.py:54-72` 注释已声明为必填外键）；若将来出现无分类商品，合并项之和会小于 `product_count`，需另立"未分类"桶。

## 五、边界声明

- **未做浏览器视觉验收**：本报告对配色的判定是"antd 真实 token 取值 + WCAG 公式复算 + G2 组件源码路径核对"，不是截图或像素采样；深色下的实际观感、图例换行、轴线可见性、焦点轮廓、触控命中区均需真实浏览器复核。
- **未运行后端**，未验证真实 `/api/images/{id}` 在新标签中的鉴权回退，仅依据 `src/common/auth.py:26` 的 Cookie 作用域与路由注释判定可行。
- 未修改任何业务代码、测试、依赖、契约或计划文档；仅新增本报告。审查期间未执行 `install/upgrade`、未改 `package.json`/lock/符号链接、未 `reset/clean/stash/switch`、未写其他工作树。
- 复跑使用仓库内 `node_modules/.bin`（指向 int5 树的符号链接），只读调用。

## 六、审查方法留痕

- 读 `git show 67806b44` 全量 diff 与 `--stat`；读 T1 自检报告全文。
- 用 `node -p` 逐包读取 `.pnpm` 下真实版本号；用 `node` 调 `antd.theme.getDesignToken` 取本应用两套外观的真实 token；用独立脚本按 WCAG 2.x 公式复算 11 组合成色对比度。
- 逐条通读 `@antv/g2` 的 `theme/create.js`、`component/axis.js`、`component/legendCategory.js`、`runtime/transform.js`、`composition/view.js`，与 `@antv/component` 的 `ui/axis/types.d.ts`、`ui/axis/guides/labels.js`、`ui/legend/category/{items,item}.{d.ts,js}`、`core/types.d.ts`，确认 key 名 → 类型 → 运行时三段闭合。
- 读 `@ant-design/plots` 的 `core/plots/{column,line}/index.js`、`core/base/index.js`、`hooks/useChart.js`，确认 view 级 `axis`/`legend` 下发与深合并、token 变更后的 `chart.update()`。
- 读 `antd/es/modal/{interface.d.ts,Modal.js}` 与 `antd/es/drawer/useFocusable.d.ts`。
- 读 `StatsPage.tsx`、`ChatBubble.tsx/.css`、`MyProductsPage.tsx`、`tokens.css`、`theme.ts`、`App.tsx`、`useSystemDark.ts`，以及后端 `stats_service.py`、`model.py`、`routes/images.py`、`common/auth.py` 与前端 mock `admin.ts`、`categories.ts`、`conversations.ts`、`imageData.ts`、`uploads.ts`。
- 六测试 + `tsc -b` + `tsc -b --force` + `oxlint src` 独立复跑，逐条记录退出码。

---

## 七、R2 复审（`d0a1fbf3`）

_2026-11-13 · 同一审查实例续审（只复审这一笔，不重开 R1 其他项）· 受验 `d0a1fbf3`_

### 7.1 结论

**0 阻断 / 2 建议 —— 通过，建议并入 int5。** R1 唯一阻断（B-1）已实质闭合，S-1/S-2/S-3 处置有效；新增两条低危建议均为文档口径/细节层，不阻塞合入。

| 级别 | 编号 | 一句话 |
| --- | --- | --- |
| 建议 | S-4 | `lineStroke`/`lineStrokeOpacity` 是死配置：G2 浅色主题 `line:false` 会在运行时强制 `lineOpacity:0`，轴线根本不画，T1 "轴线 4.54:1" 实为刻度 |
| 建议 | S-5 | `title` 与 `aria-label` 完全同文，NVDA/JAWS 可能把 `title` 当 description 再读一遍同一句；建议 `title` 改短（如"在新标签打开"）或去掉 |

**范围**：`git show --stat d0a1fbf3` 恰 3 文件（`ChatBubble.tsx`、`StatsPage.tsx`、T1 报告追加 96 行），累计 `67806b44..d0a1fbf3` 无测试、无 `package.json`/lock、无依赖/符号链接、无 CSS 变更，无断言改动。

> 口径更正：任务书写父提交 `67806b44`，实际父提交为 `ab64cecc`（本 R1 报告提交）。对代码而言差异仍只在 `67806b44..d0a1fbf3` 的两个源码文件，结论不受影响。

### 7.2 B-1 —— 通过

- **白名单**（`ChatBubble.tsx:33-36`）：`/^https?:\/\//i` 放行 http(s)（大小写不敏感），或"以 `/` 开头且不以 `//` 开头"放行站内绝对路径；`trim()` 处理首尾空白。我用等价函数跑了绕过用例：`data:image/svg+xml,…`、`DATA:image/png;base64,…`、` blob:http://… `、`javascript:alert(1)`、`\u0000javascript:…`、`//evil.com/a.png`、`../x`、`./x`、`x.png`、`http:/x`、`https:\\x` **全部拒绝**；`/api/images/42`、`  /api/images/7  `、`HTTPS://EXAMPLE.COM/a.png` 放行。属白名单而非黑名单，"漏一个协议就放行"的风险已消除。
- **无可点暗示**：`data:`/`blob:` 走 `ChatBubble.tsx:101-102` 的 `imageEl` 分支，只渲染 `<img>`——无 `<a>`、无 `title`、无 `aria-label`；`cursor: zoom-in` 只挂在 `.chat-bubble__image-link`（本次未改 CSS），普通图片无该样式。假承诺已清除。
- **fallback 仍工作**：`imageBroken || !image` 仍是最先判定（`:87-90`），`onError` 仍 `setImageBroken(true)`；出错时 `<a>` 与 `<img>` 一并卸载，换成 `role="img" aria-label="图片加载失败"` 的 span，不会留下死链。
- **残余（非本轮可控）**：`/\evil.com/a` 能通过白名单，而浏览器按 WHATWG 规则把它归一为 `http://evil.com/a`；`http://`/`https://` 空主机也放行（会得到不可用链接）。当前 `image.url` 由服务端生成（`/api/images/{id}`）或来自 mock 的 `data:`，**不可被上传方或用户控制**，故不构成越权面；若未来 url 由用户输入，应改为 `new URL(value, location.origin)` + origin 校验。
- **行为取舍已明示**：mock 演示下图片不再可放大（宁可不放大也不给假承诺）。这与 R1 阻断的验收标准一致，但意味着**"聊天图片可放大"这条走查项在 mock 环境仍未闭环**，需在真实后端或后续灯箱任务复核（见 7.7）。

### 7.3 S-1 —— 通过（附 S-4）

键名逐条落到安装版本的类型与运行时，标准同 R1（不依赖 `tsc`）：

| key | 类型出处 | 运行时 |
| --- | --- | --- |
| `lineStroke` / `lineStrokeOpacity` | `AxisLineStyleProps = Omit<LineStyleProps,…>`（`@antv/component/lib/ui/axis/types.d.ts:65`）+ `PrefixStyleProps<…,'line'>`（`:145`） | `@antv/g2/lib/component/axis.js:342-345` 并入 `userDefinitions` 覆盖主题；`@antv/component/lib/ui/axis/guides/line.js:220` `subStyleProps(attr,'line')` |
| `tickStroke` / `tickOpacity` | `AxisTickStyleProps ∩ LineStyleProps`（`types.d.ts:80-95`）+ 前缀 `tick`（`:145`） | `axis/guides/ticks.js:57` `subStyleProps(attr,'tick')` |
| `gridStroke` / `gridStrokeOpacity` | `AxisGridStyleProps = Omit<GridStyleProps,…>`，`GridStyleProps = BaseStyleProps`（`ui/grid/types.d.ts:5-6`），`BaseStyleProps` 含 `stroke`/`strokeOpacity`（`@antv/g-lite/types/types.d.ts:82,121`） | `axis/guides/grid.js:64` `subStyleProps(attr,'grid')` |

**但 `lineStroke`/`lineStrokeOpacity` 不生效（S-4）**：G2 浅色主题 `axis.line = false`（`@antv/g2/lib/theme/create.js:203`），`axis.js:363` 因此追加 `{ lineOpacity: 0 }`，最终样式里 `line:true` + `lineOpacity:0` —— 轴线以零不透明度绘制，等于不画（浅色同样如此，并非本轮回归）。所以 T1 §6.6 的"轴线/刻度 4.54:1 / 3.36:1"只在**刻度**上成立；这两个 key 属无害死配置，建议删除，或确需基线时显式 `line: true` 并另评对比度。

**对比度复算**（与 T1 完全一致，深色对 antd Card `#141414`）：刻度 `#7e7e7e` **4.54:1**、网格 `#4f4f4f` **2.25:1**；对 `--color-surface #1a1d26`：4.44 / 2.29；浅色：刻度 `#8c8c8c` **3.36:1**、网格 `#bfbfbf` **1.84:1**。修复前深色为 1.07 / 1.02。

**是否影响读数**：不影响。网格是辅助结构、不是数据载体——柱色（`colorPrimary` 等）与轴文字（7.76/8.21:1）远高于阈值，精确值另有全量表格；2.25:1 的网格"可见但不抢眼"，符合设计意图。需要留意的是**浅色网格由 `#e6e6e6`（1.25:1）变成 `#bfbfbf`（1.84:1）**，比 G2/antd 默认明显加重，是否过密只能靠浏览器观感判断（见 7.7）。

### 7.4 S-2 —— 通过

按实现原样复演 `shouldMergeRest = restCategories.length > 1` 分支（同一表达式，非阅读推断）：

| 输入分类数 | 图例/柱数 | 末项 | 求和 = 总数 | aria-label 关键句 |
| --- | --- | --- | --- | --- |
| 1 / 9 | 1 / 9 | 真名 | ✔ | 共 N 个分类，图中全部展示 |
| **10** | 10 | 真名 | ✔ | 共 10 个分类，图中全部展示 |
| **11** | **11** | 真名（不再被改名） | ✔ | 共 11 个分类，图中全部展示 |
| **12** | 11 | 其他（2 类） | ✔ | 显示前 10 项，其余 2 类合并为「其他（2 类）」 |
| 13 / 30 | 11 | 其他（3 类）/ 其他（20 类） | ✔ | N 与剩余类数逐字一致 |

三种指定输入下"柱数 ↔ 文案 ↔ N 口径"全部自洽：11 类走"全部展示"且保留 11 个真名；12 类起才产生合并项，N = 剩余类数 = 被合并的类数，`product_count` 取剩余之和，合并前后总和不变。数值表仍遍历全量（`StatsPage.tsx:63`），未截断。

### 7.5 S-3 —— 通过（附 S-5）

- **名称链路只一次**：有链接时链接 `aria-label` 承担可读名称（含"谁发送 / 查看原图 / 在新标签"三要素），`img alt=""` 作为装饰不参与可访问名（`ChatBubble.tsx:65`、`:92-100`）；无链接（`data:`/`blob:`）时 `img alt` 回落到「我/对方发送的图片消息」，图片自身有可读名称（`:65`、`:101-102`）。
- **信息完整**：`title` 与 `aria-label` 共用 `imageLinkLabel` 一条文案，不再出现两套说法。
- **S-5**：两者完全同文时，NVDA/JAWS 常把 `title` 作为 description 在名称后再播一遍同一句；信息不丢但偏啰嗦。建议 `title` 改短（例如只写"在新标签打开"）或直接去掉，`aria-label` 独自承担名称。

### 7.6 复跑与范围

| 项 | 命令 | 本轮结果 |
| --- | --- | --- |
| 六测试 | `env -u NODE_OPTIONS node tests/<f>.mjs` ×6 | 全部 `exit 0`，且与 R1 轮日志 **`diff` 逐字节一致**（6/6 identical） |
| 类型 | `tsc -b` / `tsc -b --force` | 均 `exit 0` |
| Lint | `oxlint src` | `Found 0 warnings and 0 errors`（102 files / 116 rules） |
| 范围 | `git show --stat d0a1fbf3` | 3 文件（2 源码 + 报告）；无测试断言、无 `package.json`/lock/依赖/符号链接变更 |
| 工作树 | `git status --porcelain` | 复跑前后均干净 |

与 T1 结论一致：六测试输出与上一轮逐字节相同，说明测试仍未执行本次三处改动（`data:`/链接分支、图表配置、11 类边界），"全绿"依旧只证明无回归，不证明改动正确——与 R1 §8 判断相同，不再展开。

### 7.7 残余风险

1. **mock 下图片仍不可放大**：这是本轮的有意取舍（不给假承诺），但 P2 走查条目应记为"待真实后端或灯箱方案复核"，**不因 B-1 关闭而视为该体验项已修复**。
2. `lineStroke`/`lineStrokeOpacity` 死配置（S-4）与 T1 表中"轴线"口径偏差。
3. `title` 与 `aria-label` 同文可能被读屏器复读（S-5）。
4. 浅色网格加重到 `#bfbfbf`（1.84:1）、深色网格 2.25:1 的实际观感，以及 11 项图例在 320/768 宽下的排布，均未做浏览器验收。
5. 白名单对 `/\host` 与空主机 `http://` 的放行（当前 url 源不可控，风险低）；若 url 将来可被用户影响需改 origin 校验。
6. 三条改动仍无自动化覆盖（R1 §8 结论不变）。

### 7.8 边界与并入建议

- 未做浏览器视觉验收、未运行后端；判定依据为源码/类型/运行时链路、token 取值复算、分支复演与命令复跑。未修改任何业务代码、测试、依赖、契约；仅追加本节。
- **建议并入 int5**：R1 唯一阻断已闭合且无回归，两条建议均为文档/细节层。建议随合并记账三项：① mock 图片不可放大（P2 条目待真实后端复核）；② `lineStroke*` 死键清理与"轴线"口径更正；③ `title`/`aria-label` 同文复读，择机收窄。
