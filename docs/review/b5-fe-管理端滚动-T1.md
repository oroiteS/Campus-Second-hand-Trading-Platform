# b5 前端管理端滚动修复 · T1（b5fe-scroll）

- 工作树：`.worktree/b5fe-scroll`
- 分支：`fix/fe/b5-admin-scroll`
- 基线：`7ed414095f88c2987a4b169013cafa16e6fb8dd7`（= `integration/b5-admin`）
- 范围：管理端长内容纵向滚动、保留横向滚动、粘性表头、桌面侧栏固定。
- 未改业务逻辑、接口、分页参数、mock、测试及断言；未安装/升级依赖，未改 `package.json`、`pnpm-lock.yaml`、`node_modules` 符号链接或其他工作树。

> **返工说明：** 第 5 节取代第 1.1、1.2、4.3 节中关于「分类表/学校导入结果表把滚动类加在 `.ant-table-content`」的旧描述；该做法已在浏览器实测中失败，最终实现与证据以第 5 节为准。

## 1. 实现与页面判定

### 1.1 共用规则

`campus_frontend/src/pages/admin/admin.css:24-44` 新增唯一共用类 `.admin-scroll-region`：

```css
.admin-scroll-region {
  max-height: calc(100svh - 20rem);
  overflow: auto;
}
```

高度口径只有一个：`100svh - (顶栏 3.5rem + main 上下 padding 共 4rem + 标题/说明/筛选/分页预留 12.5rem)`。`overflow: auto` 同时覆盖纵横两轴，原宽表横向滚动不丢；内容不足时只受内容高度影响，不出现多余滚动条。

- antd 表格与原生数值表表头均为 `position: sticky; top: 0; z-index: 2`，背景为不透明的 `var(--color-surface)`，不会透出数据行（`admin.css:32-39`）。
- 既有 antd `.ant-table-content` 继续承担原来的 `role="region"`、可读 `aria-label` 和 `tabIndex=0`，只追加共用类，没有再包一层重复 region（`CategoryManagePage.tsx:20-27`、`SchoolManagePage.tsx:29-36`）。
- 统计页复用原有 region，学校卡片列表新增一个必要的 region；既有可访问名均未修改。所有滚动区都可键盘聚焦，焦点环使用负向 offset 收进盒内，避免被 `overflow` 裁切（`admin.css:41-44`）。

### 1.2 改动页面

| 页面 | 改动 | 判定依据 |
| --- | --- | --- |
| `CategoryManagePage` | 分类表实际滚动节点追加 `.admin-scroll-region` | 188 个分类、`pagination={false}`，是本次问题的直接来源 |
| `SchoolManagePage` | 学校卡片列表使用共用滚动区；导入失败表实际滚动节点追加共用类 | 学校列表无分页；导入失败表无分页且导入允许最多 1000 数据行 |
| `StatsPage` | 分类分布数值表、每日趋势数值表都复用原有 region 并追加共用类 | 分类分布可包含全部 188 类；趋势表无分页、最多 30 天，长内容不再无限撑高其数值区 |
| `AdminLayout` | ≥768 侧栏 `sticky; top: 0; height: 100svh; overflow-y: auto` | 主内容仍可能高于视口时，底部「返回前台」不随主内容移走 |

### 1.3 排查后不加滚动区的页面

| 页面 | 不加的原因 |
| --- | --- |
| `UserManagePage` | 已有服务端分页，固定 `page_size: 20`，不为“统一”再套一层 |
| `ProductDisposePage` | 已有服务端分页，固定 `page_size: 20` |
| `AdminLogPage` | 已有服务端分页，固定 `page_size: 20` |
| `CertificationQueuePage` | 已有服务端分页，固定 `page_size: 20`，不是无界列表 |

这些页面即使 20 行/卡片让文档超过一屏，也由共用固定侧栏解决「返回前台」可达性；未改其分页、表格 DOM 或交互。

## 2. 1280×800 盒模型算术

以下均为静态盒模型预算，不是浏览器测量。根字号 16px；1280 宽时应用 ≥1024 的 main padding 32px。

### 2.1 每个滚动区的高度

统一上限：

```text
100svh - 20rem = 800 - 20×16 = 480px
```

| 页面/区域 | 800px 视口下的高度 | 整页是否 ≤800px |
| --- | --- | --- |
| 分类管理表 | 188 行时达到上限 **480px** | 正常无错误状态可按下方预算装进 **800px** |
| 学校卡片列表 | `min(实际内容高度, 480px)` | **可能超过**；批量导入 Card 仍占页面高度 |
| 学校导入失败表 | `min(实际内容高度, 480px)`；大量失败时 **480px** | **可能超过**；它与学校列表是两个独立区域 |
| 统计分类分布数值表 | 188 类时 **480px** | **超过**；指标卡和图表仍保留正常文档流 |
| 统计每日趋势数值表 | `min(实际内容高度, 480px)`；30 行长表受 **480px** 上限约束 | **超过**；指标卡和图表仍保留正常文档流 |

分类页正常无错误状态的静态预算：

- 内容宽：`1280 - 侧栏224 - main左右padding 64 = 992px`；说明文字 57 个字符，即使全按 16px 全角宽也为 912px，可按一行计算。
- 顶栏：56px；main 上下 padding：`32×2 = 64px`。
- 页标题行：`max(h1 30×1.25 + 下外边距12, 按钮44) = 49.5px`。
- 说明段：`24 行高 + 12 下外边距 = 36px`；section 两处 gap：`16×2 = 32px`。
- 表格滚动区：480px。
- 合计：`56 + 64 + 49.5 + 36 + 32 + 480 = 717.5px`；外层 `min-height: 100svh` 使文档为 **800px**，等于视口高。错误提示、重试按钮等异常状态不在此正常态预算内。

学校页仅“顶栏/main padding 120 + 标题49.5 + 两个 grid gap 48 + 学校列表480”已为 697.5px，尚未计批量导入 Card，因此不宣称整页≤800px。统计页仅“120 + h1 49.5 + 三个 grid gap 72 + 一个展开的数值表480”已为 721.5px，尚未计指标卡、图表和两个 Card，同样不宣称整页≤800px。这里采用任务允许的第二条保障：固定侧栏，而不是继续压缩或隐藏正常内容。

### 2.2 「返回前台」首屏位置

桌面侧栏高 800px，导航 `flex: 1`，底部 footer 高：

```text
上/下 padding 12×2 + 链接44 + 边框1 = 69px
footer 顶 = 800 - 69 = 731px
链接顶/底 = 731 + 12 = 743px / 787px
```

因此 1280×800 下链接完整位于首屏；主内容再长也只让 sticky 侧栏保持 `top: 0`，不会把链接推到底部。侧栏自身内容在极矮视口超过 100svh 时可纵向滚动。

## 3. 窄屏处理

固定规则只写在 `@media (min-width: 768px)` 内。<768 时侧栏保持原来的 `position: static`、`height: auto`、`overflow-y: visible`，不会继承桌面 sticky/固定高度。

既有窄屏规则完全未改：`.admin-layout__frame` 转为纵列，侧栏变顶部横排，导航允许横向滚动，侧栏 footer 继续按原行为 `display: none`（`AdminLayout.css:128-147`）。表格/数值表自身的纵横滚动和键盘 region 在窄屏仍有效。

## 4. 验证

### 4.1 六项测试前后对照

命令均为 `env -u NODE_OPTIONS node tests/<f>.mjs`，在同一工作树、同一依赖符号链接下运行。

| 测试 | 改动前 | 改动后 | 输出 |
| --- | --- | --- | --- |
| `b5-order-checkout` | exit 0 | exit 0 | 与改动前一致 |
| `b5-chat-capability` | exit 0 | exit 0 | 与改动前一致，含既有两条 mock connection 日志 |
| `b5-order-privacy` | exit 0 | exit 0 | 与改动前一致 |
| `b5-error-mapping` | exit 0 | exit 0 | 与改动前一致 |
| `b5-text-roundtrip` | exit 0 | exit 0 | 与改动前一致 |
| `b5-mock-contract` | exit 0 | exit 0 | 与改动前一致 |

未改测试文件或断言。

### 4.2 静态检查

- `node_modules/.bin/tsc -b`：exit 0，零错误。
- `node_modules/.bin/oxlint src`：exit 0，`Found 0 warnings and 0 errors`（102 files / 116 rules）。
- `git diff --check`：exit 0。

### 4.3 明确边界

jsdom 不实现布局，上述六项测试不加载或计算这些滚动 CSS；测试全绿不能证明表格可滚动，也不能证明滚动条外观、sticky 表头叠层、焦点环或侧栏实际视觉效果。盒模型算术也只是静态推导。

**未做浏览器视觉验收，最终观感由用户确认。** 建议重点确认：188 类时表头与横向滚动、学校导入结果与学校卡片双滚动区、统计 details 展开后的高度，以及 767/768px 临界宽度下侧栏形态。

## 5. 返工：分类表格改用外层滚动容器

- 返工基线：干净 HEAD `ef42a3920dd65cd5f71ddc618914643b06c6e5b1`（含 T1 与独立审查 R1）。
- 用户浏览器实测：分类管理只显示前 11 行，下面被裁掉，无纵向滚动条。上一轮结论作废，不以 R1 的静态通过为依据。

### 5.1 根因已复核

安装链实际为 `antd@6.6.6` → `@rc-component/table@1.11.1`。其 `es/Table.js:243-267` 在 `horizonScroll` 且没有 `fixHeader` 时生成：

```js
scrollXStyle = { overflowX: 'auto' }
scrollYStyle = { overflowY: 'hidden' }
```

随后 `es/Table.js:552-558` 把这两组样式以内联 `style` 写到 `.ant-table-content` 上。上一轮把 `.admin-scroll-region` 加到这个内部节点，`max-height` 能生效，但 `overflow-y: hidden` 是内联样式，压过类规则的 `overflow: auto`；因此只裁切、不滚动。`!important` 不是本轮采用的修复，因为它会继续与 antd 内部横向 scroller 及 sticky 定位祖先打架。

DOM 复核也打印了旧结构等价表：`.ant-table-content inline style=overflow-x: auto; overflow-y: hidden;`，见 5.4 原始输出。

### 5.2 本轮结构修法

| 文件 | 改动 |
| --- | --- |
| `CategoryManagePage.tsx` | 删除 `useLayoutEffect`、内部节点 `classList.add` / `setAttribute` / `tabIndex` hack；删除 `scroll={{ x: true }}`；把 `<Table>` 包进普通 `<div className="admin-scroll-region" role="region" aria-label="分类表格，可纵向与横向滚动" tabIndex={0}>` |
| `CategoryManagePage.css` | 删除失效的 `.ant-table-content:focus-visible` 选择器；给分类 `<table>` 设 `min-width: 48rem`，窄屏由外层 div 横向滚动，不引入 antd 内部 scroller |
| `SchoolManagePage.tsx` | 导入失败表也使用同样的 antd `<Table scroll={{ x: true }}>` + 内部节点 hack，存在同一内联 `overflow-y:hidden` 风险；一并删除该 hack，改用外层 region div 并去掉 `scroll` prop。学校卡片列表仍是普通 div region |
| `admin.css` | 共用规则改为更高权重的 `.admin-layout [role='region'].admin-scroll-region`，显式声明 `overflow-x:auto; overflow-y:auto`；sticky 规则继续命中 `.admin-scroll-region .ant-table-thead > tr > th`，不透明背景仍为 `var(--color-surface)` |
| `StatsPage.tsx` / `SchoolManagePage` 卡片列表 | 无需改 DOM：它们本来就是原生 table/Card 外层 region；DOM 证据确认共用规则权重订正后两轴仍为 `auto` |
| 四个分页页面 | `UserManagePage`、`ProductDisposePage`、`AdminLogPage`、`CertificationQueuePage` 继续不动 |

共用规则权重：`.admin-layout [role='region']` 为 (0,2,0)，返工后的 `.admin-layout [role='region'].admin-scroll-region` 为 (0,3,0)，且位于其后；显式 `overflow-y:auto` 使 jsdom CSSOM 和浏览器都不依赖 shorthand 展开。焦点轮廓继续由高权重共用规则收进盒内。

去掉 `scroll.x` 后，`.ant-table-content` 不再生成内联 overflow，表头到外层滚动 div 之间没有中间滚动祖先，因此 `position:sticky; top:0` 相对外层 div 定位。

### 5.3 验证边界

`vite build + jsdom` 临时脚本位于 `/tmp/b5-scroll-dom-check.mjs`，**未提交**。它构建并挂载真实的 `CategoryManagePage`（API 桩返回 188 行），同时渲染 `Table scroll={{x:true}}` 旧结构作为根因对照，并注入当前 `tokens.css`、`admin.css`、三个页面 CSS 让 jsdom 计算 CSS 级联。

jsdom 没有布局引擎，所以 `clientHeight=480`、`scrollHeight=7576` 是按 CSS 上限和 188 行确定性设置的布局桩；`overflow-x/overflow-y`、`position`、`top`、祖先 overflow 链由真实 CSSOM `getComputedStyle` 计算。脚本对内层的内联 overflow、外层两轴 computed style、sticky 与中间 scroller 均做了断言。

**jsdom 不算布局，测试全绿不证明可滚动；浏览器最终由用户确认。未做浏览器视觉验收。**

### 5.4 DOM 实测原始输出

命令：`env -u NODE_OPTIONS B5_EXPECT_FIX=1 node /tmp/b5-scroll-dom-check.mjs`

```text
根因复核（旧结构 Table scroll={{ x: true }}）
旧结构 .ant-table-content className=ant-table-content
旧结构 .ant-table-content inline style=overflow-x: auto; overflow-y: hidden;
旧结构 .ant-table-content getComputedStyle overflow-y=hidden
返工后真实 CategoryManagePage DOM
外层滚动 div 存在=true
外层 className=admin-scroll-region
外层 role=region aria-label=分类表格，可纵向与横向滚动 tabIndex=0
外层 inline style=(none)
外层 getComputedStyle overflow-x=auto
外层 getComputedStyle overflow-y=auto
外层 getComputedStyle max-height=calc(100svh - 320px)
外层 table rows=188
外层 clientHeight=480 (jsdom 布局桩)
外层 scrollHeight=7576 (jsdom 布局桩)
外层 scrollHeight > clientHeight=true
.ant-table-content className=ant-table-content
.ant-table-content inline style=(none)
.ant-table-content inline overflow=overflow=(none) overflow-x=(none) overflow-y=(none)
.ant-table-content hasInlineOverflow=false
表头 th getComputedStyle position=sticky top=0px background-color=var(--color-surface)
表头 th 到外层滚动 div 之间的祖先 overflow=["TR: overflow-x=visible/overflow-y=visible","ant-table-thead: overflow-x=visible/overflow-y=visible","TABLE: overflow-x=visible/overflow-y=visible","ant-table-content: overflow-x=visible/overflow-y=visible","ant-table-container: overflow-x=visible/overflow-y=visible","ant-table css-var-root ant-table-css-var css-dev-only-do-not-override-jdb7z4: overflow-x=visible/overflow-y=visible","ant-spin-container: overflow-x=visible/overflow-y=visible","ant-spin css-dev-only-do-not-override-jdb7z4 css-var-root: overflow-x=visible/overflow-y=visible","css-var-root ant-table-css-var ant-table-wrapper css-dev-only-do-not-override-jdb7z4: overflow-x=visible/overflow-y=visible"]
SchoolManagePage 列表等价节点 className=school-manage__list admin-scroll-region
SchoolManagePage 列表等价节点 getComputedStyle overflow-x=auto overflow-y=auto
SchoolManagePage 列表等价节点 clientHeight=480 scrollHeight=1200 (jsdom 布局桩)
StatsPage 数值表等价节点 className=admin-stats__table admin-scroll-region
StatsPage 数值表等价节点 getComputedStyle overflow-x=auto overflow-y=auto
StatsPage 数值表等价节点 clientHeight=480 scrollHeight=1256 (jsdom 布局桩)
判据断言=PASS（外层 overflow-y=auto、scrollHeight>clientHeight、表头 sticky 且无中间 scroller、内层无 overflow 内联）
说明=jsdom 不计算布局；clientHeight/scrollHeight 为确定性桩，computed style 为真实 CSS 级联；未做浏览器视觉验收。
```

### 5.5 返工前后回归

命令均为 `env -u NODE_OPTIONS node tests/<f>.mjs`，返工前基线为 `ef42a392`，返工后为本次代码。

| 测试 | 返工前 | 返工后 | 输出 |
| --- | --- | --- | --- |
| `b5-order-checkout` | exit 0 | exit 0 | 一致 |
| `b5-chat-capability` | exit 0 | exit 0 | 一致，含既有两条 mock connection 日志 |
| `b5-order-privacy` | exit 0 | exit 0 | 一致 |
| `b5-error-mapping` | exit 0 | exit 0 | 一致 |
| `b5-text-roundtrip` | exit 0 | exit 0 | 一致 |
| `b5-mock-contract` | exit 0 | exit 0 | 一致 |

- `node_modules/.bin/tsc -b`：exit 0，零错误。
- `node_modules/.bin/oxlint src`：`Found 0 warnings and 0 errors`（102 files / 116 rules）。
- `git diff --check`：exit 0；测试、依赖清单、锁文件与符号链接均未改。

以上六项测试和静态检查全绿只表示既有流程未出现测试可观察回归，不覆盖 CSS 滚动行为；滚动结论以 5.4 的 DOM/CSS 级联证据为限，最终仍以用户浏览器确认为准。
