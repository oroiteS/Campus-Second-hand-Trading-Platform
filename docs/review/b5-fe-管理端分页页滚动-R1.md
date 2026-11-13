# b5 前端管理端「分页页」滚动统一 · R1 独立审查

- 审查对象：`.worktree/b5fe-pages-scroll`，分支 `fix/fe/b5-admin-pages-scroll`
- 目标提交：`efcc4ce7e20f14966d09a5ed048c2e1baa24bb6e`，父 `2b381208`（= `integration/b5-admin`）
- 对照材料：实现者 `docs/review/b5-fe-管理端分页页滚动-T1.md`；上一轮 `docs/review/b5-fe-管理端滚动-R1.md`（含 R2 返工复审）
- 审查方式：独立读取提交 diff、三页与分类页源码、`useQueryList`、全部相关 CSS 与布局；自读并**独立复跑** `/tmp` 证据脚本；另写 `/tmp` 补充探针验证分页 DOM；复跑六测试与全部静态检查。
- 身份声明：独立审查员（全新实例，未参与实现）。**只审不修业务代码**，唯一仓库内交付物为本 R1 报告。

> **结论：可并入 int5（代码级）；阻断 0 条，建议 3 条。** 三页改动范围、分页等价、级联根因、可访问性与 DOM 证据均通过独立核对；上一轮「静态审查 + 测试全绿」的假阳性缺口已被针对具体根因的可证伪 DOM/CSSOM 证据补上。但 jsdom 无布局引擎，**用户浏览器实测仍为最终关闭条件**，不得以本轮全绿替代。

## 1. 逐项判定总表

| 必查 | 判定 | 一句话依据 |
| --- | --- | --- |
| 1. 范围 | **通过** | `diff --name-status` 仅 5 文件（3 页 + `admin.css` + T1 报告），无接口/数据/筛选/业务/mock/测试/断言/依赖/符号链接改动 |
| 2. 分页行为等价 | **通过** | 五 props 逐项保持；`onChange=setPage → page → fetcher → useQueryList useEffect` 重载链路完整；error/loading 未被破坏 |
| 3. 级联与根因 | **通过** | 删 `scroll.x`+hack 后 `.ant-table-content` 无内联 overflow（负控实证非恒真）；region `overflow-y:auto` 由 (0,3,0) 规则提供并胜出；表头到 region 无中间 scroller |
| 4. 横向滚动与窄屏 | **代码级通过 / 实测缺席** | `min-width` 1200/1200/800 命中、region `max-width:100%`+`overflow:auto`、`min-width:0` 链路阻止向上撑宽；375px 未浏览器实测 |
| 5. 可访问性 | **通过（有边界）** | 三页 `role/aria-label/tabIndex` 齐备且文案一致；无无标签滚动区残留；分页在 region 外、页码项结构可聚焦 |
| 6. DOM 证据可信度 | **通过** | 真实 vite build + jsdom 挂载；我复跑 284 行与实现者及报告内嵌输出**三方逐字一致**；负控真实；`clientHeight/scrollHeight` 如实标桩 |
| 7. 复跑结果 | **通过** | 六测试 exit 0 且与 before/after 日志逐字一致；`tsc -b` / `oxlint src` / `git diff --check` 全 exit 0；status 干净 |
| 8. 必答 | **已答** | 见第 9 节：从「无关测试绿灯」升级为「真实组件渲染 + 可证伪负控」；仍缺真实浏览器布局/滚动条/交互 |

## 2. 必查 1｜范围：通过

`git diff --name-status 2b381208 efcc4ce` 恰好 5 个文件：

```
M  campus_frontend/src/pages/admin/AdminLogPage.tsx
M  campus_frontend/src/pages/admin/ProductDisposePage.tsx
M  campus_frontend/src/pages/admin/UserManagePage.tsx
M  campus_frontend/src/pages/admin/admin.css
A  docs/review/b5-fe-管理端分页页滚动-T1.md
```

逐行读完 4 个源码文件的完整 diff 后确认：改动仅为「滚动容器 div 的类/ARIA、`scroll.x` 与 `useLayoutEffect` hack 的删除、`pagination={false}`、外部 `<Pagination>`、`Pagination` import」以及 `admin.css` 两条 `min-width` 规则 + 注释。三页的 `columns`、`dataSource`、`rowKey`、`loading`、`locale`、`fetcher`（含 `page_size: 20`）、筛选 `onChange`、`run`/`submit`/`Modal` 等**均未出现在任何 `-`/`+` 行**；`docs/api`、`campus_frontend/tests`、`package.json`、`pnpm-lock.yaml`、mock 与断言均不在 diff 中。`campus_frontend/node_modules` 仍是指向 `.worktree/int5/campus_frontend/node_modules` 的符号链接（已 `readlink` 复核），未安装/升级依赖。

T1 报告即范围要求中的「报告」一项，符合「3 个页面 + `admin.css` + 报告」。

## 3. 必查 2｜分页行为等价：通过

### 3.1 五个 props 逐项保持

改造前（父提交）：`<Table pagination={{ current: page, pageSize: 20, total: data?.total ?? 0, onChange: setPage, showSizeChanger: false }} />`
改造后（三页一致）：`<Table pagination={false} />` + region 外 `<Pagination current={page} pageSize={20} total={data?.total ?? 0} onChange={setPage} showSizeChanger={false} />`

| prop | 改造前 | 改造后 | 判定 |
| --- | --- | --- | --- |
| `current` | `page` | `page` | 保持 |
| `pageSize` | `20` | `20` | 保持（与 `fetcher` 的 `page_size: 20` 一致） |
| `total` | `data?.total ?? 0` | `data?.total ?? 0` | 保持 |
| `onChange` | `setPage` | `setPage` | 保持 |
| `showSizeChanger` | `false` | `false` | 保持；复跑输出 `[6]` 无 `.ant-pagination-options`，补充探针亦为 `false` |

两处回调签名同为 antd 的 `(page, pageSize) => void`；`setPage` 是 React `useState` setter，接收第一个 number 参数，第二个 `pageSize` 被忽略（value 非函数），改造前后同为该用法，无新增陷阱。

### 3.2 `onChange` 仍触发数据重载（读依赖链，非仅看 props 形似）

不是靠「props 长得像」判定，而是逐层读了取数链路：

- 三页 `fetcher` 由 `useCallback` memoize 且依赖数组含 `page`：
  - `UserManagePage.tsx:24` → `[search, school, auth, status, page]`
  - `ProductDisposePage.tsx:28` → `[search, school, status, moderation, page]`
  - `AdminLogPage.tsx:15` → `[target, operator, page]`
- `useQueryList.ts:50-70` 的 `useEffect` 依赖为 `[fetcher, enabled, tick]`，回调内直接 `fetcher()`。
- 因此 `onChange(newPage) → setPage → page 变更 → fetcher 引用变更 → effect 重跑 → 重新请求 → data 更新`。**翻页确实触发该页数据重载**，与 `pagination` 组件放在 Table 内还是外无关。
- 佐证：补充探针用 `total=1000` 时页码项折叠为 6 个（`[6]` 中 `ProductDisposePage` 的 4 页也与 mock `total` 对应），说明 `total` 仍在驱动分页控件，不是死值。

### 3.3 翻页时 `error` / `loading` 未被破坏

`useQueryList.ts:45-48,82` 定义 `current = settled.fetcher === fetcher && settled.tick === tick`，`fetching = enabled && !current`，`error = current ? state.error : null`。翻页瞬间 `settled` 仍是旧 `fetcher`，故：

- `error` 立即清空（切页自动离开旧错误态，改造前后同一 hook，未受分页位置影响）；
- `fetching = true` → `loading={fetching}` 传给 Table 显示骨架，`dataSource={error || fetching ? [] : data?.items ?? []}` 为空表 + 加载态；
- `data` 按 stale-while-revalidate 保留旧值（`useQueryList.ts:64-65,79`），`total` 不闪回 0，分页不跳回第 1 页；
- 请求成功/失败分别写入 `settled`，`error` 仅在键匹配时暴露。

三页改造前后这几行表达式**一字未改**，且 `aria-busy={fetching}` / `{fetching || busy}` 未变。翻页状态机等价。

### 3.4 位置变化的等价性

分页从 Table 内 `.ant-pagination`（改造后在 region 内会被 `max-height` 限高）变为 `<section>` 的直接子节点、region 的兄弟（方案 A）。功能上 `onChange` 仍是同一个 `setPage`，故翻页行为不变；差异仅为表现层（左对齐/间距、分页不被滚动区裁切反而更稳定）。复跑输出 `[6]`：`region.contains(pagination) = false`、`与 region 同父 = true`、`.ant-pagination 数量 = 1`、当前页 `1`。

## 4. 必查 3｜级联与根因：通过

### 4.1 删 `scroll.x` 与内部 hack 后，内层不再有内联 overflow

三页均删除 `scroll={{ x: 1200/800 }}` 和给 `.ant-table-content` 写 `tabIndex/role/aria-label` 的 `useLayoutEffect` hack。独立复跑输出 `[2]`（三页各一段）：

```
存在；inline style attr            = null
style.overflowX / overflowY       = "" / ""
getComputedStyle overflow-x/y     = visible / visible
结论：内层内联 overflow = 无 ✔
```

即 `.ant-table-content` 仍存在但**不再是滚动节点**，computed 为 `visible/visible`。

### 4.2 负控真实，证明「内层无内联 overflow」不是恒真断言

这是本轮最关键的可证伪证据。脚本用真实 `mod.AntdTable` 渲染裸 `<Table scroll={{ x: 1200 }}>`（`dom-evidence.mjs:278-299`），复跑输出：

```
对照组：裸 <Table scroll={{ x: 1200 }}>
  .ant-table-content inline style = "overflow-x: auto; overflow-y: hidden;"
  style.overflowX / overflowY     = "auto" / "hidden"
  含内联 overflow（上一轮翻车根因）= 是
```

同一个检查（`/overflow/.test(inline)`）在对照组为 `true`、在三页为 `false`，**断言具有区分力**，排除了「恒真 PASS」的可能。对照的是上一轮浏览器实测「限高却完全无法滚动」的根因（内联 `overflow-y:hidden` 压过 CSS）。边界：负控证明的是「rc-table 会写内联 overflow」，浏览器端「该内联压过 CSS 导致无法滚动」的完整链条沿用上一轮已知实测事实，本脚本不重演浏览器布局。

### 4.3 外层 region 的 `overflow-y:auto` 胜出

`admin.css`（父提交既有规则，本轮未改）：

- `:19-22` `.admin-layout [role='region'] { max-width:100%; overflow-x:auto }` —— 权重 (0,2,0)，只设 `overflow-x`；
- `:27-32` `.admin-layout [role='region'].admin-scroll-region { max-height: calc(100svh - 20rem); overflow:auto; overflow-x:auto; overflow-y:auto }` —— 权重 (0,3,0)，位于其后且显式 `overflow-y:auto`。

我对 `campus_frontend/src` 全量 CSS 做了 `overflow*` / `admin-scroll-region` / `min-width` 检索：**没有任何其它规则对匹配元素设置 `overflow-y`**（`AdminLayout.css:113` 的 `overflow-y:auto` 作用于 `.admin-layout__sidebar`，`chat.css:206` 属聊天页，`StatsPage.css:3` 仅 `overflow-x` 且权重低）。复跑输出 `[1]` 三页 `getComputedStyle overflow-y = auto`、`overflow-x = auto`、`max-height = calc(100svh - 320px)`（jsdom 把 `20rem` 按 16px 换算，为既有规则，非本轮改动）、`max-width = 100%`、`inline style attr = null`。级联结论成立。

### 4.4 表头 sticky 到 region 之间无别的 scroller

复跑输出 `[5]` 逐层打印 `th → tr → thead → table → .ant-table-content → .ant-table-container → .ant-table → .ant-spin-container → .ant-spin → .ant-table-wrapper → .admin-scroll-region`：中间 10 层全部 `computed overflow-x/y = visible/visible`、无内联 overflow，唯一 `auto/auto` scroller 是 region；`-> 中间层存在其它 scroller = 否 ✔`、`-> 中间层存在内联 overflow = 否 ✔`。`[3]` 表头 `position=sticky`、`top=0px`、`z-index=2`（`background-color` 保留 `var()`，jsdom 不解析，已如实标注）。故 `top:0` 的相对滚动容器就是 region，表头粘滞不被中间层截断（jsdom 级联层证据）。

## 5. 必查 4｜横向滚动与窄屏：代码级通过，实测缺席

- `admin.css:53-54` 新增两条规则 `.admin-layout .admin-scroll-region.admin-table-1200 .ant-table table { min-width:1200px }` / `...admin-table-800 ... { min-width:800px }`，来源即各页原 `scroll.x`（注释已写明）。复跑 `[4]` 三页 computed `min-width` 分别 `1200px / 1200px / 800px`，命中无误；该模式与既有 `CategoryManagePage.css:5` 的 `min-width:48rem` 一致。
- region 带 `max-width:100%`（`admin.css:20`）与 `overflow:auto`（两轴，`:27-32`），宽度由父容器决定、内容超宽在 region **内部**横滚。
- 不撑破整页的链路：`AdminLayout.css:68-73` `.admin-layout__content { flex:1; min-width:0 }`、`:95-103` `.admin-layout__main { width:100%; max-width: var(--container-max); padding }`；且 region 的 `overflow != visible` 使其作为 flex/grid item 的自动最小宽度为 0，不会把 `<table>` 的 1200px min-content 向祖先传递。375px 窄屏下 `<768px` 侧栏转顶部横排（`AdminLayout.css:129-148`），main 内容宽约 `375 - 2×--space-4`，横滚发生在 region 内。与上一轮 R2 第 10.1 节第 3 项的静态结论一致。
- **边界（如实标注）**：jsdom 不做布局，以上为 CSS 静态推导 + CSSOM 级联，**375px 未浏览器实测**。另有一处本轮新引入的观察：外部 `<Pagination>` 移出 region 后**不再受 region 的 `overflow-x:auto` 兜底**。补充探针显示 `total=1000`（50 页）时页码项折叠为 6 个 + prev/next/jump（项数有界，低风险），但极端字号/语言/多页数下仍有整页横溢的理论可能，见建议 2。

## 6. 必查 5｜可访问性：通过（有边界）

- 三页滚动 div 齐备且与内容一致：`role="region"`、`tabIndex={0}`、`aria-label` 分别为 `用户表格，可纵向与横向滚动` / `商品表格，可纵向与横向滚动` / `操作日志表格，可纵向与横向滚动`（复跑 `[1]` 逐页打印）。文案与分类管理一致，且改为「可纵向与横向滚动」比旧 hack 的「可横向滚动」更准确。
- **无无标签滚动区残留**：旧 hack 曾把 role/aria 加在 `.ant-table-content` 上；现该节点无内联 overflow、computed `visible`（`[2]`）→ 它不是滚动区，去掉 role 不构成「无标签滚动区」。唯一 scroller 是带标签的 region（`[5]` 佐证中间层全 `visible`）。
- 分页控件在 region 外（复跑 `[6]`：`region.contains=false`、同父 `<section>`），因此不受 `max-height`/`overflow` 裁切，翻页控件始终可见。
- **键盘操作**：改造前后用的是同一个 antd `Pagination` 组件（仅位置不同），可键盘性由组件本身保证。补充探针（`/tmp/r1-pagination-probe.mjs`，exit 0）实测 DOM：页码项为 `<a tabindex="0">`（结构可 Tab 聚焦），prev/next 为 `<button tabindex="-1">`（antd 固有，改造前后一致，非本轮回归）；`showSizeChanger=false` 无 options。jsdom 中 `focus()` 未更新 `activeElement`（焦点桩限制），故**真实 Tab/Enter 翻页仍需浏览器实测**，不能据 jsdom 断言完全可操作。
- 观察（非本轮回归，列为建议）：`ul.ant-pagination` 无 `role`/`aria-label`（探针实测均为 `null`），antd 默认即如此；改造后成为独立节点，补可访问名成本更低。

## 7. 必查 6｜DOM 证据可信度：通过（独立复跑）

### 7.1 脚本真实、在 /tmp 且未提交

`/tmp/b5fe-pages-scroll-evidence/dom-evidence.mjs`（19215 B）确实存在；`git ls-files` 检索确认 `dom-evidence`/`pagination-probe` 均未进仓库。读源码确认其方法（`dom-evidence.mjs:48-57,62-91,128-146`）：

- 用 `vite.build({ ssr: entry.ts, configFile:false, preserveSymlinks:true, define 注入 VITE_USE_MOCK })` 把三页**真实组件**打进 `entry.js`；`temp/node_modules` 符号链接复用本工作树依赖（单一 React 实例）；
- jsdom 注入真实 `tokens.css` + `admin.css` 为 `<style>`，补齐 `matchMedia`/`ResizeObserver`/`getComputedStyle`，用真实 `createRoot().render()` 分别挂载三页；
- 逐页打印 DOM/CSSOM 事实，并设裸 `scroll={{x:1200}}` 对照组。

不是手写常量或纯静态核对脚本；脚本 `finally` 清理临时构建目录，不触碰工作树。

### 7.2 我自己复跑并与实现者/报告三方对照

命令：`env -u NODE_OPTIONS node /tmp/b5fe-pages-scroll-evidence/dom-evidence.mjs`

| 项 | 结果 |
| --- | --- |
| exit | 0 |
| stdout | **284 行** |
| stderr | 4 行 `Not implemented: Window's getComputedStyle() method: with pseudo-elements`（jsdom 对 antd CSS-in-JS 伪元素查询的已知桩，与真实元素断言无关） |
| 与实现者 `dom-evidence.out` | `diff` 无输出，**逐字一致** |
| 与 T1 报告内嵌 ```text 代码块 | python 提取比对：`embedded == real stdout = True`，**284 行逐字一致，未裁剪/伪造** |
| PASS / FAIL | 33 / 0，与 T1 第 5.4 节声明一致 |

关键行逐项核对：对照组 `overflow-x: auto; overflow-y: hidden;`（第 274 行）；三页 `[2]` `inline style attr = null`；`[1]` `overflow-x/y = auto`；`[4]` `1200/1200/800px`；`[5]` 唯一 scroller 为 region；`[6]` `region.contains(pagination) = false`。三页「判据总评」均 `PASS ✔`。

### 7.3 负控与桩标注

- 负控见 4.2，真实且非恒真。
- **`clientHeight` / `scrollHeight` 如实标注为 jsdom 布局桩**：脚本 stdout 第 280 行 `局限声明：jsdom 不算布局，clientHeight/scrollHeight 是桩（恒为 0/无意义）`，T1 报告第 361-365 行与第 380 行同样明确声明；且我通读脚本确认**全文没有任何断言读取 `clientHeight` / `scrollHeight`**，不存在把桩值当实测高度的误导。T1 第 5.4/5.3 局限声明与脚本输出一致。
- 边界：CSSOM 是 jsdom 的级联解析，不等价真实布局；`var()` 颜色、`20rem→320px` 换算、伪元素查询均为 jsdom 行为，报告已标注「仅参考」。

## 8. 必查 7｜复跑结果：全部通过，与实现者一致

| 检查 | 我的复跑 | 与实现者对照 |
| --- | --- | --- |
| 六测试 `env -u NODE_OPTIONS node tests/<f>.mjs` | 6/6 exit 0 | 各自与 `before-*.log`、`after-*.log` **逐字一致**（独立复现「改动前后输出一致」） |
| `node_modules/.bin/tsc -b` | exit 0，零输出 | 一致 |
| `node_modules/.bin/oxlint src` | `Found 0 warnings and 0 errors`，102 files / 116 rules，exit 0 | 一致 |
| `git diff --check 2b381208 efcc4ce` | exit 0 | 一致 |
| `git diff --check`（工作区） | exit 0 | — |
| `git status --porcelain` | 复跑后无输出 | 干净 |
| 补充探针 `/tmp/r1-pagination-probe.mjs` | exit 0，无 stderr | 本审查新增 |

六测试名：`b5-chat-capability` / `b5-error-mapping` / `b5-mock-contract` / `b5-order-checkout` / `b5-order-privacy` / `b5-text-roundtrip`。聊天测试既有 `mock connection not registered` 日志一并包含在与 before/after 的逐字比对中。

## 9. 必答 8｜这次证据相比上一轮强在哪，还缺什么

### 9.1 强在哪（对照上一轮「静态审查 + 测试全绿」）

上一轮 R1（`9b1b106`，见 `docs/review/b5-fe-管理端滚动-R1.md:124-152,177-194`）的放行依据是**静态盒模型复算 + 六测试/tsc/oxlint 全绿**；而该报告自己第 7 节（`:144-152`）已承认六测试「没有引用 `admin-scroll-region`、`AdminLayout`、…、`admin.css`、sticky 或 100svh」，即**绿灯与「能否滚动」完全无关** → 假阳性放行，用户浏览器实测分类表「只显示前 11 行、下面被裁掉、无纵向滚动条」（R2 背景 `:180`）。根因是 `scroll.x` 让 rc-table 给 `.ant-table-content` 写内联 `overflow-y:hidden`，压过 CSS。

本轮证据相对上一轮的实质增强：

1. **从「源码推断」升级为「真实组件渲染」**：vite SSR build 三页真实组件 + jsdom `createRoot().render()` 挂载真实 antd Table，而非读代码猜 DOM 结构；我复跑并三方逐字核对，输出不是手写常量。
2. **直击上一轮具体根因并用 CSSOM 验证**：`getComputedStyle` 实测两轴 `overflow`、表头 sticky、祖先链无中间 scroller、`<table> min-width`、`max-height`、分页节点 DOM 归属；正是上一轮失效的那一层（内联 overflow 覆盖 CSS）。
3. **引入可证伪的负控**：裸 `scroll={{x:1200}}` 复现内联 `overflow-x:auto; overflow-y:hidden;`，证明「内层无内联 overflow」检查不是恒真 PASS —— 这是上一轮静态审查完全缺失的「断言有效性」证明，也是本轮最值得肯定的一点。
4. **把分页改动也纳入 DOM 断言**：`pagination={false}` + 外部 `<Pagination>` 的 `region.contains=false`、同父、无 options、当前页，都有实测而非仅 props 形似；本审查另补探针验证分页项可聚焦结构与项数有界。
5. **边界声明更诚实**：明确 `clientHeight/scrollHeight` 是桩、jsdom 无布局/滚动条，不把 CSSOM 通过冒充浏览器验收。

### 9.2 还缺什么（浏览器视觉 / 真实滚动条）

- **真实布局引擎与滚动条**：滚轮/拖动能否滚到底、滚动条是否出现、`overflow:auto` 在真实内容高度下是否生效；`max-height` 与内容高度关系 jsdom 不计算。
- **绘制与交互**：sticky 表头是否叠字、暗色模式背景令牌实色覆盖、焦点环是否被裁切、字体换行、`375px` 宽与低高度视口（R1 建议 1：`375px` 高时 region 仅 55px）的真实表现、浏览器兼容性。
- **键盘/读屏**：Tab 顺序、Enter/Space 翻页、屏幕阅读器对 region 与外部分页的播报；探针显示 prev/next `tabindex="-1"`、分页 ul 无标签，需浏览器实测确认。
- **分页数据**：每页 20 项为前端请求/UI 约定，真实后端响应未验收。
- **一句话**：上一轮正是「静态通过 → 浏览器失败」，本轮虽升级到 DOM/CSSOM 级并加了负控，仍**不能**以 jsdom 或六测试全绿替代用户浏览器实测关闭问题。

## 10. 发现：阻断 0 条，建议 3 条

### 阻断项（0）

无。范围、分页等价、级联根因、可访问性、DOM 证据与全部复跑均未发现阻断合并的问题；本轮正确复用分类管理已修好的外层 `.admin-scroll-region` 方案，并以负控锁死了上一轮的翻车根因。

### 建议项（3，均非本轮阻断）

1. **必须完成用户浏览器实测后再关闭。** 重点：三页翻页确实重载、region 纵/横滚、sticky 表头不叠字、`375px` 窄屏无整页横溢、外部 `<Pagination>` 窄屏表现、低高度视口与「返回前台」首屏可见；上一轮正是静态通过而浏览器翻车，jsdom 仍无布局引擎。
2. **收尾外部 `<Pagination>` 的两点。** 现为独立节点后，建议补可访问名（如 `aria-label="分页导航"` / `role="navigation"`，探针实测当前 `ul.ant-pagination` 的 role/aria-label 均为 `null`），并验证窄屏/多页数时分页控件不被撑出整页（它已不在 region 的 `overflow-x:auto` 兜底内）；Tab/Enter 翻页与 prev/next 的 `tabindex="-1"` 固有行为宜在浏览器复测。
3. **复核 `20rem` 统一预留对三页是否偏紧，并把证据沉淀进仓库。** `max-height: calc(100svh - 20rem)` 的 320px 预留按分类页定；三页表格外多了筛选行 / `Tabs` / 独立分页，可能出现页面级纵向滚动条，与「和分类管理一样」的一屏手感有差距，建议在 `1280×800` 实测并按页微调（或给 region 高度下限）。`/tmp` 证据脚本目前未提交，建议整理为仓库内 DOM/CSSOM 回归或浏览器 E2E。

## 11. 残余风险

- 未运行真实浏览器；CSSOM 为 jsdom 级联解析，无布局、滚动条、合成层、字体测量。
- 负控只证明 rc-table 的内联写入，浏览器端「内联压过 CSS 导致无法滚动」的完整链条沿用上一轮已知实测事实。
- 外部 `<Pagination>` 失去 region 的 `overflow-x` 兜底（窄屏 / 极多页数 / 大字号）；分页 ul 无 `aria-label`、prev/next `tabindex="-1"`（antd 固有，改造前后一致，非本轮回归）。
- `320px` 统一预留对三页偏紧 → 可能的页面级滚动条或双滚动区；低高度视口（R1 建议 1）继续有效。
- 分页每页 20 项为前端约定，未做真实后端响应验收。
- 六测试、tsc、oxlint 均不加载这些管理端 CSS/DOM，全绿只能证明「既有测试与静态检查通过」，不能证明滚动可用。

## 12. 边界声明

- 本审查**未修改任何业务代码、测试、断言、接口、分页、mock、`package.json`/lock 或 `node_modules` 符号链接**；未安装/升级依赖，未执行 `reset`/`clean`/`stash`/切分支，未写其他工作树。
- 唯一仓库内新增交付物为本 R1 报告，单独提交。证据脚本 `/tmp/b5fe-pages-scroll-evidence/dom-evidence.mjs` 与补充探针 `/tmp/r1-pagination-probe.mjs` 均在 `/tmp`、未提交；复跑所用 `/tmp/r1-*.log/.out/.err` 亦不进仓库。
- 受「禁止切分支/reset/clean/stash」纪律约束，未签出父提交重新执行六测试；「改动前输出一致」是通过与实现者保存的 `before-*.log` 逐字比对**间接**确认，非独立复现改动前源码状态。
- 未独立复核真实后端每页 20 项、浏览器视觉/滚动条/键盘交互；结论为**代码级**建议，最终观感与可操作性以用户浏览器验收为准。

## 13. 提交与状态

- 本 R1 报告单独 commit；提交后 `git status` 干净，无未跟踪/未提交改动。
- **声明释放 owner**：本独立审查工作树的交付完成，`b5fe-pages-scroll` 工作树可释放，不再占用；可并入 `int5` 的结论为代码级建议。

---

## 14. R2 S-2 复审（仅审 `4a11fb0a`）

- 对象：`4a11fb0aeab48132d63cad1922a3b2a014892a77`，父 `047d803d942fce9213515f8c3f8a117e9864b892`（即本 R1 报告提交）；实际链路 `2b381208 → efcc4ce7 → 047d803d → 4a11fb0a`，HEAD 即该笔，`git status` 干净。
- 范围：`git diff --name-status 4a11fb0a^ 4a11fb0a` 恰好 5 文件（三页 `.tsx` + `campus_frontend/src/pages/admin/admin.css` + T1 报告追加节），源码净 `18 insertions(+), 3 deletions(-)`。实现者 T1 第 9 节声明 **S-1**（用户浏览器实测）与 **S-3**（`20rem` 预留按页微调 / 证据入库）**均不动**；本复审按指令**只审这一笔、不重开其他项**。
- 审查方式：独立读 diff 与当前三页/CSS，全量 CSS 检索选择器覆盖，用 `git show` 两版本逐字比对 `<Pagination>` props，自读并**独立复跑** `/tmp/b5fe-pages-scroll-evidence/s2-probe.mjs`，复跑六测试与全部静态检查。
- **结论：阻断 0 条，建议 0 条；建议并入 int5（代码级）。** 四点全部通过；浏览器实测仍是 S-1 的既有最终关闭条件，本轮不重开为建议。

### 14.1 四点逐项判定

| 只查 | 判定 | 依据 |
| --- | --- | --- |
| 1. 外层容器 / 优先级 / 无第三套样式 | **通过** | 三页共用 `<nav className="admin-pagination">` 一条规则，`max-width:100%`+`overflow-x:auto` 均生效，(0,2,0) 优先级无覆盖，负控非恒真 |
| 2. 可访问名 / region 语义 | **通过** | 三页 `<nav aria-label>` 文案与页面一致且不与 region 重复；nav 未显式 role；`role=region` 仍在表格滚动 div |
| 3. 翻页零改动 / DOM 探针 | **通过** | 五 props 跨版本逐字一致；`region.contains(pagination)=false` 三页成立；探针复跑三方逐字一致 |
| 4. 复跑与范围纪律 | **通过** | 六测试 / `tsc -b` / `oxlint src` / `git diff --check` 全 0；无断言/依赖/lock/符号链接改动 |

#### 点 1：外层容器、优先级、无第三套样式

三页均为 `<nav className="admin-pagination" aria-label="…"><Pagination … /></nav>`；`admin.css:56-63` 仅新增**一个三页共用类** `.admin-layout .admin-pagination { max-width:100%; overflow-x:auto }`（含 S-2 来源注释）。全量 `*.css` 检索确认：`.admin-pagination` 只在 `admin.css:60` 定义一次，三页无专属 CSS 文件、无内联 `style`（探针 `inline style attr = null`，静态核对「无内联 style: true」），**没有另造第三套样式**。

优先级 `.admin-layout .admin-pagination` 权重 (0,2,0)：全量检索无其它规则对该 nav 设 `max-width`/`overflow-x`——`global.css:34` 是 `img,svg,video { max-width:100% }`，`admin.css:19-22` 的 `[role='region']` 不命中 nav（nav 无 `role=region`），`admin.css:65-69` 的 `.admin-layout__nav` 是不同类名且仅在 ≤767px。探针 computed 实测三页 `overflow-x=auto`、`max-width=100%`；**负控**（不带类的 `<div class="s2-no-class-control">`）为 `overflow-x=visible`、`max-width=none`，证明新规则确实生效、检查非恒真 PASS。优先级足够且实际生效。

观察（非建议）：单设 `overflow-x:auto` 时真实浏览器按 CSS 规范把 `overflow-y:visible` 计算为 `auto`，jsdom 打印 `overflow-y=visible` 是其级联桩行为；`nav` 为 block、高度自适应内容，不产生纵向滚动条，不影响本项判定。

#### 点 2：可访问名与 region 语义

三页 `<nav aria-label>` 齐备且与页面/内容一致：`用户列表分页`（用户管理）、`商品列表分页`（商品处置）、`操作日志分页`（操作日志）；与 region 的 `aria-label`（`用户/商品/操作日志表格，可纵向与横向滚动`）语义不同、**不重复**。`nav` **未显式写 `role`**（探针 `显式 role 属性 = null`），采用隐式 `role=navigation`，与表格滚动 div 的 `role=region` 是两个不同 landmark、各有独立标签；加上 `AdminLayout.tsx:24` 既有 `<nav aria-label="管理端导航">`，两个 navigation landmark 各有唯一可访问名，**不冲突**。antd 内部 `ul.ant-pagination` 的 `aria-label`/`role` 仍为 `null`（探针实测），可访问名稳定落在 `nav` 上。

`role="region"` / `aria-label` / `tabIndex={0}` **仍在三页表格滚动 div**（`UserManagePage.tsx:43`、`ProductDisposePage.tsx:58`、`AdminLogPage.tsx:26`），S-2 diff 未触及该 div。

#### 点 3：翻页零改动与 DOM 探针真实性

用 `git show 047d803d:` 与 `4a11fb0a:` 提取三页 `<Pagination … />` 并逐字比对，**三页字符串完全一致**：`current={page} pageSize={20} total={data?.total ?? 0} onChange={setPage} showSizeChanger={false}`，与 R1 第 3.1/3.2 节审过的版本零差异（重载链路 `setPage → fetcher → useQueryList` 亦未动）。

`region.contains(pagination)=false` 三页仍成立（探针第 91/130/169 行）；分页现为 `nav` 的子节点（`pagination.parentElement === nav = true`），`nav` 与 region 同父（`= true`）——即 R1 中「分页与 region 同父」自然变为「nav 与 region 同父」，**方案 A（分页在滚动 region 之外）仍成立**；当前页 `1`、`showSizeChanger` 关闭、页码项数 `1/4/1`（`total` 仍驱动）。

探针真实性：读 `/tmp/b5fe-pages-scroll-evidence/s2-probe.mjs` 源码确认是 vite `build({ssr:entry,…})` + jsdom `createRoot().render()` 挂载三页真实组件、注入**改动后真实** `tokens.css`/`admin.css`（第 43-64 行），非手写常量。我自己复跑 `env -u NODE_OPTIONS node /tmp/b5fe-pages-scroll-evidence/s2-probe.mjs`：exit 0、stdout **137 行**、PASS **27** / FAIL **0**、stderr 3 行 `Not implemented: getComputedStyle with pseudo-elements`（已知 jsdom 桩）；与实现者 `s2-probe.out`、`s2-embedded.txt`、T1 报告内嵌最后一个 ```text 块**三方逐字一致**（未裁剪/伪造）。

#### 点 4：复跑与范围纪律

| 检查 | 我的复跑 | 对照 |
| --- | --- | --- |
| 六测试 `env -u NODE_OPTIONS node tests/<f>.mjs` | 6/6 exit 0 | 与 `before2-*.log`、`after2-*.log`、T1 基线 `after-*.log` **三方逐字一致** |
| `node_modules/.bin/tsc -b` | exit 0 | 一致 |
| `node_modules/.bin/oxlint src` | `Found 0 warnings and 0 errors`（102 files / 116 rules），exit 0 | 一致 |
| `git diff --check 4a11fb0a^ 4a11fb0a`（及工作区） | exit 0 / exit 0 | 一致 |

改动文件仅 5 个，`grep` 核对**无** `package.json` / `pnpm-lock.yaml` / `node_modules` / `tests/` / `docs/api` / 断言或 mock 改动；`campus_frontend/node_modules` 仍为指向 `.worktree/int5/campus_frontend/node_modules` 的符号链接；`/tmp` 的 `s2-probe.mjs` 等证据与 `/tmp/r2-*` 日志均未进仓库（`git ls-files` 核对）；复跑后 `git status --porcelain` 无输出。

### 14.2 发现

- **阻断项：0。** 四点全部通过，S-2 补修正确、最小、未越界。
- **建议项：0。** 按「只复审这一笔、别重开其他项」的指令，S-1 / S-3 及 R1 其余建议不在本轮重开；四点范围内亦无新的实质问题。

### 14.3 残余风险与边界声明

- jsdom 不算布局：`max-width:100%` + `overflow-x:auto` 在 375px 真实视口是否出现横滚条、是否确实避免整页横溢、读屏对 `nav` landmark 的实际播报，仍由 **S-1 浏览器实测**确认（本轮按指令不重开为建议）；探针第 199-202 行与 T1 第 9.5 节已如实声明。
- `overflow-y` 在真实浏览器计算为 `auto`、jsdom 打印 `visible` 为桩（见点 1 观察）。
- 本复审**只覆盖四点与 `4a11fb0a` 这一笔**；R1 第 11 节其余残余风险（低高度视口、20rem 预留、每页 20 项后端约定等）及 S-3 继续有效，不在本轮复述为结论或重开。
- 受「禁止切分支/reset/clean/stash」纪律约束，未签出父提交重新执行六测试；「改动前一致」通过与 `before2-*.log` / 基线日志逐字比对**间接**确认。
- 只审不改业务代码：唯一仓库内交付物为本追加节并单独提交；未安装/升级依赖，未改 `package.json`/lock/`node_modules` 符号链接，未 `reset`/`clean`/`stash`/切分支，未写其他工作树；`/tmp` 证据脚本与日志不进仓库。结论为**代码级**建议，最终观感以用户浏览器验收为准。

### 14.4 提交与状态

- 本追加节单独 commit；提交后 `git status` 干净。
- **声明释放 owner**：R2 S-2 复审交付完成，`b5fe-pages-scroll` 工作树可释放，不再占用。
