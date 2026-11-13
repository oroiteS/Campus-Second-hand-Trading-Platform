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
