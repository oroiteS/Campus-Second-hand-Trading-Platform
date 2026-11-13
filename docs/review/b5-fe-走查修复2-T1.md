# b5 前端走查修复 2 · T1（b5fe-chart）

- 工作树：`.worktree/b5fe-chart`
- 分支：`fix/fe/b5-walk-chart`，基线 `7c52fa0e`（= `integration/b5-admin`，已含上一轮布局修复）
- 范围：统计页图表主题与图例限额、聊天图片可放大、antd 弃用属性迁移。未改测试、mock、接口、`package.json` / `pnpm-lock.yaml`、`node_modules` 符号链接，未安装/升级任何依赖。

## 1. 改动清单（文件:行）

| 项 | 文件 | 关键行 | 内容 |
| --- | --- | --- | --- |
| P1 文字配色 | `campus_frontend/src/pages/admin/StatsPage.tsx` | `:32-35` | `axisText`（`labelFill` + `labelOpacity`）、`legendText`（`itemLabelFill` + `itemLabelFillOpacity`），取 antd token |
| P1 图例限额 | 同上 | `:36-43` | 按 `product_count` 降序取前 10，其余合并「其他（N 类）」；`aria-label` 与新渲染一致 |
| P1 图表套用 | 同上 | `:49`、`:54` | 分类 Column + 趋势 Column/Line 全部传入 `axis`（Line 无图例，只传 `axis`） |
| P2 图片可放大 | `campus_frontend/src/components/ChatBubble.tsx` | `:61-79` | `<img>` 外包 `<a target="_blank" rel="noopener noreferrer" title aria-label>` |
| P2 样式 | `campus_frontend/src/components/ChatBubble.css` | `:57-67` | `.chat-bubble__image-link`（`display:block`、`cursor:zoom-in`、圆角）与 `:focus-visible` 焦点轮廓 |
| P3 弃用迁移 | `campus_frontend/src/pages/product/MyProductsPage.tsx` | `:223` | `focusTriggerAfterClose` → `focusable={{ focusTriggerAfterClose: true }}` |

## 2. 逐项根因与修法

### P1 统计图表在深色外观下不可读

根因（两层，均已核对安装包源码/类型，非凭记忆）：

1. **配色层**：`Column`/`Line` 未传任何主题配置，G2 使用内置浅色主题。安装链为 `@ant-design/charts@2.6.7` → `@ant-design/plots@2.6.8` → `@antv/g2@5.4.8` → `@antv/component@2.1.12`。主题源码 `@antv/g2/lib/theme/create.js:190-200` 给轴文字 `labelFill: colorBlack`、`labelOpacity: alpha45`（0.45）；`create.js:284-292` 给分类图例 `itemLabelFill: colorBlack`、`itemLabelFillOpacity: 0.9`。深色下即为深底深字。
2. **信息层**：`colorField="category_name"` 把 188 个分类全部塞进图例，图例区被压成一屏小点。

修法：

```tsx
const axisText = { labelFill: token.colorTextSecondary, labelOpacity: 1 }
const legendText = { itemLabelFill: token.colorText, itemLabelFillOpacity: 1 }
```

- 配置键名以实际安装版本的类型定义为准：`@antv/g2/lib/spec/mark.d.ts:57-58` 定义 `axis?: Record<PositionChannelTypes, AxisComponent>` 与 `legend?: Record<AtheisticChanelTypes, LegendComponent>`（即 `axis={{ x, y }}`、`legend={{ color }}`）；`@antv/component/src/ui/axis/types.ts:168` 以 `PrefixStyleProps<..., 'label'>` 生成 `labelFill` / `labelOpacity`；图例项经 `category/items.ts:144` 的 `subStyleProps(..., 'item')` 生成 `itemLabelFill` / `itemLabelFillOpacity`。
- 必须同时把 `labelOpacity` 从主题默认 0.45 抬到 1：只换 `labelFill` 时仍是「白色 0.65 × 0.45 不透明度」，深色下合成色仅 `#5d5f65`（对 `#1a1d26` 2.64:1，仍不达标）。
- 图例限额：`distribution` 先按 `product_count` 降序、同值按 `category_id` 升序稳定排序，`slice(0, 10)` 为图例项；其余分类合并为 `其他（N 类）`，其 `product_count` 取剩余分类之和，因此合并前后总和不变、数值不丢。分类数 ≤ 10 时不产生合并项。
- 数值表仍遍历 `overview.category_distribution` 全量渲染（`:49`），未截断；`details/summary`、`role="region"`、`tabIndex`、`caption` 结构未动。
- `role="img"` 的 `aria-label` 改为按实际渲染生成：`共 X 个分类，图中显示商品数最多的 10 项，其余 N 类合并为「其他（N 类）」；完整数值见下方表格`；分类数 ≤ 10 时省略合并说明。
- 趋势图两处（新增用户/商品/订单 Column、成交额 Line）同样传 `axis={{ x: axisText, y: axisText }}`；趋势 Column 另传 `legend={{ color: legendText }}`，Line 为单系列无图例，只传 `axis`。

### P2 聊天图片无法放大

根因：`ChatBubble` 的图片态只有裸 `<img>`，项目内无任何预览组件。

修法（最小改动，不引入依赖、不改弹窗）：

```tsx
<a className="chat-bubble__image-link" href={image.url} target="_blank"
   rel="noopener noreferrer" title="查看原图（在新标签打开）"
   aria-label={mine ? '查看原图：我发送的图片消息' : '查看原图：对方发送的图片消息'}>
  <img className="chat-bubble__image" ... />
</a>
```

- 点击/回车在新标签打开原图；`rel="noopener noreferrer"` 防反向控制与 Referer 泄露。
- 可放大提示：`title` 悬停可见、`aria-label` 供读屏，`cursor: zoom-in` 提供指针形态。
- 键盘：`<a href>` 原生可聚焦，补 `:focus-visible` 轮廓（复用 `--focus-outline` / `--focus-offset`，`tokens.css:47-48`）。
- 图片失败 fallback 未动：`onError` 仍置 `imageBroken`，`role="img" aria-label="图片加载失败"` 的 span 原样保留；`alt`、`loading="lazy"`、`decoding="async"` 未变。

### P3 antd 弃用迁移

`node_modules/antd/es/modal/interface.d.ts:112` 明确标注 `focusTriggerAfterClose` 已弃用、改用 `focusable.focusTriggerAfterClose`；`drawer/useFocusable.d.ts` 的 `FocusableConfig` 为 `{ focusTriggerAfterClose?: boolean; trap?: boolean }`。改为 `focusable={{ focusTriggerAfterClose: true }}`，与原来「关闭后焦点回到触发按钮」的行为一致（antd 内部仍以 legacy 参数回退兼容）。

## 3. 验证结果

### 3.1 六个测试（`env -u NODE_OPTIONS node tests/<t>.mjs`）

| 测试 | 改动前 | 改动后 | 输出对比 |
| --- | --- | --- | --- |
| b5-order-checkout | exit 0 | exit 0 | 与基线逐字节一致 |
| b5-chat-capability | exit 0 | exit 0 | 与基线逐字节一致 |
| b5-order-privacy | exit 0 | exit 0 | 与基线逐字节一致 |
| b5-error-mapping | exit 0 | exit 0 | 与基线逐字节一致 |
| b5-text-roundtrip | exit 0 | exit 0 | 与基线逐字节一致 |
| b5-mock-contract | exit 0 | exit 0 | 与基线逐字节一致 |

未修改任何测试文件或断言。**P2 未触发测试断言冲突**：六个测试均不引用 `ChatBubble` / `chat-bubble__image` / `<img>`，包裹 `<a>` 后 DOM 文本与结构断言无交集，输出与基线逐字节相同，因此无需任何测试调整。

### 3.2 静态检查

- `node_modules/.bin/tsc -b` → exit 0；另跑 `tsc -b --force` → exit 0，零错误。
- `node_modules/.bin/oxlint src` → `Found 0 warnings and 0 errors`（102 files，116 rules）。

### 3.3 图表配色配置项与对比度手算

传入图表的配置项与取值来源：

| 图表 | 配置项 | 取值 | 来源 token |
| --- | --- | --- | --- |
| 分类 Column / 趋势 Column / 趋势 Line | `axis.x.labelFill`、`axis.y.labelFill` | `rgba(255,255,255,0.65)`（深色） | `theme.useToken().colorTextSecondary` |
| 同上 | `axis.x.labelOpacity`、`axis.y.labelOpacity` | `1` | 覆盖 G2 主题默认 0.45 |
| 分类 Column / 趋势 Column | `legend.color.itemLabelFill` | `rgba(255,255,255,0.85)`（深色） | `theme.useToken().colorText` |
| 同上 | `legend.color.itemLabelFillOpacity` | `1` | 覆盖 G2 主题默认 0.9 |

antd 实际 token 值（`theme.getDesignToken` 读取，非估算）：深色 `colorText = rgba(255,255,255,0.85)`、`colorTextSecondary = rgba(255,255,255,0.65)`、`colorBgContainer = #141414`；浅色 `colorText = rgba(0,0,0,0.88)`、`colorTextSecondary = rgba(0,0,0,0.65)`。

对比度（WCAG 2.x 相对亮度公式，半透明前景先与底色合成；手算值保留两位）：

| 外观 | 文字 | 合成后色值 | 卡片底色 | 对比度 |
| --- | --- | --- | --- | --- |
| 深色 | 图例 `colorText`@0.85 | `#ddddde` | `tokens.css` `--color-surface` `#1a1d26` | **12.40:1** |
| 深色 | 轴 `colorTextSecondary`@0.65 | `#afb0b3` | `#1a1d26` | **7.76:1** |
| 深色 | 图例 `colorText`@0.85 | `#dcdcdc` | antd 实际 Card 底 `#141414` | 13.43:1 |
| 深色 | 轴 `colorTextSecondary`@0.65 | `#adadad` | `#141414` | 8.21:1 |
| 浅色 | 图例 `colorText`@0.88 | `#1f1f1f` | `#ffffff` | 16.48:1 |
| 浅色 | 轴 `colorTextSecondary`@0.65 | `#595959` | `#ffffff` | 7.00:1 |

对照修复前（同一深色底 `#1a1d26`）：G2 浅色主题轴文字 `#000` × `labelOpacity` 0.45 → 合成 `#0e1015`，对比度 **1.13:1**（即走查看到的深底深字）。若只换 `labelFill` 而不抬 `labelOpacity`，为 **2.64:1**；两者均低于 WCAG AA 4.5:1，故必须同时覆盖不透明度。图例若只换色仍保留默认 0.9，为 10.26:1，本可接受，但与轴统一显式设为 1 以减少主题版本差异带来的漂移。

> 卡片底色说明：项目未覆盖 `.ant-card` 背景，实际渲染取 antd 深色 `colorBgContainer` `#141414`；上表同时给出任务要求的 `tokens.css` 深色段 `--color-surface` `#1a1d26` 口径，两种底色的对比度均 > 4.5:1。

## 4. 未做项与风险

- **未做浏览器视觉验收**：以上对比度是「token 取值 + 手算合成」的静态证明。jsdom 测试不加载图表、不计算 CSS，测试全绿不能证明深色下图表实际可读；图例换行、11 项图例在窄屏的占位、长分类名在 x 轴的旋转/省略效果，均需真实浏览器复核。
- **颜色复用**：分类柱状图沿用原 3 色 `palette`（`colorPrimary`/`colorSuccess`/`colorWarning`），前 10 类 + 「其他」共 11 项会出现颜色循环复用；这是既有配色的延续，本轮只修文字可读性，未扩展调色板。
- **合并总额口径**：「其他（N 类）」取剩余分类的 `product_count` 之和，因此图例总和 = `category_distribution` 全量之和。按接口语义（每个未删除商品归属一个分类，分布枚举全部分类）等于 `product_count`；若后端未来出现「无分类商品」或「只返回启用分类」，图例总和会小于 `product_count`，届时需要在后端/前端另立任务明确「未分类」桶，本轮不臆造该桶。
- **P2 交互边界**：新标签打开依赖浏览器默认行为；被 `Content-Security-Policy` 或图片源站 `X-Frame-Options` 之外的策略限制时行为可能不同，未在真实环境验证。未改为弹窗/lightbox，未新增键盘缩放手势或关闭焦点回收。
- **P3 行为**：只做属性迁移，未做真实浏览器焦点回归；类型定义显示行为等价，antd 对旧参数仍保留兼容。
- 未改 `package.json` / `pnpm-lock.yaml` / 符号链接 / 其他工作树；未安装或升级任何依赖。

## 5. 环境与命令

- 测试统一使用 `env -u NODE_OPTIONS node tests/<file>.mjs`：剥离宿主注入的 `NODE_OPTIONS` require 钩子，避免其 broker fs 钩子与聊天测试的禁网护栏冲突；改动前后命令完全相同，基线可比。
- 基线（`7c52fa0e`，改动前）：六个测试 exit 0；改动后同命令复跑全部 exit 0 且输出逐字节一致。

## 6. R1 独立审查处置（B-1 / S-1 / S-2 / S-3）

- R1 报告：`docs/review/b5-fe-走查修复2-R1.md`（commit `ab64cecc`），结论 1 阻断 / 3 建议。
- 本节记录四项处置，并**取代**第 3.3 节中仅含文字/图例的对比度表（本轮补入刻度/网格）；第 2 节 P2 关于 mock 环境可点性的描述以本节 B-1 为准。

### 6.1 改动清单（R1 增量）

| 项 | 文件 | 关键行 | 内容 |
| --- | --- | --- | --- |
| B-1 | `campus_frontend/src/components/ChatBubble.tsx` | `:24-36` | `isNewTabOpenableUrl` 判定函数 + 注释（浏览器禁止顶层导航到 `data:`） |
| B-1 / S-3 | 同上 | `:55-70`、`:84-105` | 仅 http(s)/站内绝对路径渲染 `<a>`；`data:`/`blob:` 只渲染 `<img>`，无链接/提示 |
| S-1 | `campus_frontend/src/pages/admin/StatsPage.tsx` | `:32-46` | `axisStyle` 增加 `tickStroke`/`tickOpacity`、`gridStroke`/`gridStrokeOpacity`（`lineStroke`/`lineStrokeOpacity` 经第五轮 S-4 复核为死键，已删除，详见 6.3） |
| S-2 | 同上 | `:47-57` | 仅 `restCategories.length > 1` 合并；剩 1 类保留真名（最多 11 项真实分类），`aria-label` 同步 |
| S-3 | `campus_frontend/src/components/ChatBubble.tsx` | `:56-58`、`:97-98` | `title` 与 `aria-label` 共用同一 `imageLinkLabel`；链接内 `img alt=""`（第五轮 S-5，`c93e339`：已把 `title` 改短为「在新标签打开」，`aria-label` 继续独自承担完整可读名称，对应 `ChatBubble.tsx:97-98`；`img alt=""` 装饰语义不变） |

### 6.2 B-1（阻断）mock `data:` 图片点击无效

根因：mock 聊天图片是 `data:image/svg+xml,…`（`src/api/mock/conversations.ts` 的 `svgDataUrl`、`src/api/mock/imageData.ts`），Chrome 60+/Firefox 59+/Safari 均禁止顶层导航到 `data:`；`target="_blank"` 指向 data URI 时点击/回车被浏览器拦下，新标签不会出现图片。原实现因此在走查所用 mock 环境下提供了"假的可点"。

修法（白名单，非黑名单）：

```tsx
function isNewTabOpenableUrl(url: string): boolean {
  const value = url.trim()
  return /^https?:\/\//i.test(value) || (value.startsWith('/') && !value.startsWith('//'))
}
```

- 只放行 `http(s)://` 与站内绝对路径（如 `/api/images/{id}`）；`data:`、`blob:`、`javascript:`、协议相对 `//host` 一律不渲染链接。
- 不可打开时退回普通 `<img>`：没有 `<a>`、没有 `title`/`aria-label`、`cursor` 保持默认，不再承诺"可点开"；图片本身仍可正常查看缩略图。
- 未引入依赖、未改 mock 数据、未改图片失败 fallback（`onError` → `role="img" aria-label="图片加载失败"` 的 span）。
- 影响：mock 演示下图片不再可放大（符合"宁可不放大也不给假承诺"）；真实后端 `/api/images/{id}` 与任何 http(s) 图源保留新标签打开能力。

### 6.3 S-1（建议）深色刻度/网格仍是黑色

根因同 P1：G2 浅色主题默认 `tickStroke` = `#000` × 0.45、`gridStroke` = `#000` × 0.10（`@antv/g2@5.4.8` 的 `lib/theme/create.js:195-210`），深色下分别约 1.07:1 / 1.02:1，实际不可见。（轴线 `lineStroke` 同处默认，但见下方 S-4 复核：轴线默认不显示，不参与可见性。）

修法（`axisStyle` 同时传给分类 Column、趋势 Column、趋势 Line）：

```tsx
tickStroke: token.colorTextTertiary,   tickOpacity: 1,
gridStroke: token.colorTextQuaternary, gridStrokeOpacity: 1,
```

- 键名出处：`@antv/component@2.1.12` 的 `AxisBaseStyleProps` 以 `PrefixStyleProps<…, 'line' | 'tick' | 'grid'>` 生成；`AxisTickStyleProps` 继承 `LineStyleProps`（含 `stroke`/`strokeOpacity`/`opacity`），`AxisGridStyleProps` 继承 `GridStyleProps`，故有效键为 `tickStroke`/`tickOpacity`/`gridStroke`/`gridStrokeOpacity`。运行时：`@antv/g2@5.4.8` 的 `lib/component/axis.js` 把配置交给 `new Axis({ style })`。
- 深浅两端都取自 antd `theme.useToken()`：深色 `colorTextTertiary = rgba(255,255,255,0.45)`、`colorTextQuaternary = rgba(255,255,255,0.25)`；浅色 `rgba(0,0,0,0.45)` / `rgba(0,0,0,0.25)`。
- 层次：刻度比轴文字（`colorTextSecondary`）弱一档，网格再弱一档，保证可读但不抢眼；`gridLineDash`（默认 `[3,4]`）未改。
- 口径订正（第五轮 S-4）：安装版 `@antv/g2@5.4.8` 的 `lib/theme/create.js:203` 默认 `axis.line = false`；`lib/component/axis.js:361-363` 据此注入 `lineOpacity: 0`（同时强制 `line: true` 仅为让标题对齐而建轴线 shape），`lib/component/utils.js:137-162` 的 adaptor 把 `lineOpacity` 原样传给 `@antv/component@2.1.12`；后者 `lib/ui/axis/guides/line.js:217-222` 将 `line*` 样式应用到轴线 shape，但 `lineOpacity → opacity: 0` 使整条轴线不可见。因此 `lineStroke`/`lineStrokeOpacity` 为无效死键，已从 `axisStyle` 删除；真正可见的结构线只有刻度与网格，故全文「轴线」口径统一订正为「刻度」。

### 6.4 S-2（建议）恰 11 个分类时第 11 个真分类被改名

修法：`shouldMergeRest = restCategories.length > 1`，只有剩余 **> 1 类**才生成「其他（N 类）」；剩余恰 1 类时 `chartDistribution = distribution`，该分类保留原名（图例最多 11 项真实分类）。`aria-label` 同步改为：

- 合并时：`共 X 个分类，图中显示商品数最多的 10 项，其余 N 类合并为「其他（N 类）」`；
- 不合并时（≤11 类）：`共 X 个分类，图中全部展示`。

两种分支下"图例项 ↔ 文案"均逐项对得上；数值表仍全量、未截断。合并项总和仍为剩余分类 `product_count` 之和。

### 6.5 S-3（建议）链接与图片可访问名重复

修法：`imageLinkLabel` 一条文案同时用于 `title` 与 `aria-label`（如「查看我发送的图片原图（在新标签打开）」）；链接存在时 `img alt=""`，可访问名只由链接承担，读屏播报一次且包含"谁发送 / 查看原图 / 新标签"信息。不可打开（`data:`/`blob:`）时不渲染链接，`img alt` 保留「我/对方发送的图片消息」，同样只播一次。

### 6.6 对比度（R1 后完整重算）

WCAG 2.x 相对亮度；半透明前景先与底色合成。深色分别对 `tokens.css` `--color-surface` `#1a1d26` 与 antd 实际 Card 底 `#141414` 计算：

| 外观 | 元素 | token / 透明度 | 合成色 | 底色 | 对比度 |
| --- | --- | --- | --- | --- | --- |
| 深色 | 图例文字 | `colorText`@0.85 | `#ddddde` | `#1a1d26` | **12.40:1** |
| 深色 | 轴文字 | `colorTextSecondary`@0.65 | `#afb0b3` | `#1a1d26` | **7.76:1** |
| 深色 | 刻度 | `colorTextTertiary`@0.45 | `#818388` | `#1a1d26` | **4.44:1** |
| 深色 | 网格 | `colorTextQuaternary`@0.25 | `#53565c` | `#1a1d26` | **2.29:1** |
| 深色 | 图例文字 | `colorText`@0.85 | `#dcdcdc` | `#141414` | 13.43:1 |
| 深色 | 轴文字 | `colorTextSecondary`@0.65 | `#adadad` | `#141414` | 8.21:1 |
| 深色 | 刻度 | `colorTextTertiary`@0.45 | `#7e7e7e` | `#141414` | 4.54:1 |
| 深色 | 网格 | `colorTextQuaternary`@0.25 | `#4f4f4f` | `#141414` | 2.25:1 |
| 浅色 | 图例文字 | `colorText`@0.88 | `#1f1f1f` | `#ffffff` | 16.48:1 |
| 浅色 | 轴文字 | `colorTextSecondary`@0.65 | `#595959` | `#ffffff` | 7.00:1 |
| 浅色 | 刻度 | `colorTextTertiary`@0.45 | `#8c8c8c` | `#ffffff` | 3.36:1 |
| 浅色 | 网格 | `colorTextQuaternary`@0.25 | `#bfbfbf` | `#ffffff` | 1.84:1 |

修复前对照（同一深色底）：刻度 `#000`@0.45 在 `#141414` → `#0b0b0b` **1.07:1**、`#1a1d26` → `#0e1015` **1.13:1**；网格 `#000`@0.10 → **1.02:1 / 1.03:1**；浅色刻度保持 3.36:1（未变），浅色网格由 1.25:1 提升到 1.84:1。

说明：刻度/网格是结构性图形而非文本，WCAG 未要求 4.5:1；本轮目标为"可见且弱于文字"。刻度（≥3.36:1）清晰可辨，网格（1.84–2.29:1）保持背景层次；图例与轴文字仍远高于 AA 4.5:1。

### 6.7 验证（R1 后）

| 项 | 结果 |
| --- | --- |
| 六测试（`env -u NODE_OPTIONS node tests/<f>.mjs`） | 全部 exit 0；输出与 R1 前一轮逐字节一致 |
| 断言调整 | **无**。六测试不渲染图片消息（R1 报告 §8 已证），`data:` 分支与 `<a>` 分支均未被测试执行，不存在 DOM 断言冲突 |
| `tsc -b` / `tsc -b --force` | exit 0 |
| `oxlint src` | 0 warnings / 0 errors（102 files / 116 rules） |

仍未做浏览器视觉验收：以上为 token 取值 + G2 组件源码路径 + WCAG 手算，不代表深色实际观感；刻度/网格粗细、图例 11 项排布、mock 下图片缩略图与真实后端图片的新标签打开，均需真实浏览器复核。
