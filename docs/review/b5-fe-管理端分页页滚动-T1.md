# b5 前端管理端「分页页」滚动统一 · T1（b5fe-pages-scroll）

- 工作树：`.worktree/b5fe-pages-scroll`
- 分支：`fix/fe/b5-admin-pages-scroll`
- 基线：`2b381208`（= `integration/b5-admin`，本任务起点即 HEAD）
- 范围：`UserManagePage` / `ProductDisposePage` / `AdminLogPage` 三页统一到「分类管理」（已修好）的外层滚动手感。
- owner：b5 第四轮前端修复 owner，独立工作树，交付后释放。
- 硬约束遵守：未安装/升级依赖（`pnpm/npm/npx install` 均未执行），未改 `package.json` / `pnpm-lock.yaml` / `node_modules` 符号链接，未 `reset`/`clean`/`stash`/切分支，未写其他工作树；`campus_frontend/node_modules` 仍为指向 int5 的符号链接。
- 未改接口、数据、筛选、业务逻辑、mock、测试文件与测试断言；`docs/api`、`campus_frontend/tests` 均不在 diff 中。

> **结论**：三页均改为外层 `div.admin-scroll-region` 承担纵横滚动，表头 sticky、侧栏固定、「返回前台」首屏可见，全部沿用 `admin.css` 既有共用规则；分页选**方案 A**（`pagination={false}` + 滚动 div 外独立 `<Pagination>`）。第 5 节给出 vite build + jsdom 的 DOM/CSSOM 级证据，三页判据全 PASS；六测试改动前后输出逐字一致，`tsc -b` / `oxlint src` / `git diff --check` 均 exit 0。

## 1. 背景与关键教训

- 分类管理（提交 `ce226d50` 返工后）已用外层 `.admin-scroll-region` 修好：`admin.css` 的 `.admin-layout [role='region'].admin-scroll-region` 显式 `overflow-x/y:auto`、`max-height: calc(100svh - 20rem)`；表头规则 `.ant-table-thead > tr > th { position: sticky; top: 0; z-index: 2; background-color: var(--color-surface) }`；`AdminLayout.css` 中 ≥768px 侧栏 `position: sticky; height: 100svh`，底部「返回前台」不随主内容移走。
- **上一轮真实浏览器翻车**：`<Table scroll={{ x: ... }}>` 会让 `@rc-component/table@1.11.1` 给 `.ant-table-content` 写内联 `overflow-x:auto; overflow-y:hidden`，压过我们的 CSS，造成「限高但不给滚」。本报告第 5.3 节用**对照组**实证复现了该内联写入（裸 `scroll={{x:1200}}` → 内联 `overflow-x: auto; overflow-y: hidden;`），证明「内层无内联 overflow」这条检查不是恒真。
- 三页原本每页 20 条服务端分页。前一轮报告 `docs/review/b5-fe-管理端滚动-T1.md` 第 1.3 节以「已有服务端分页、不为统一再套一层」为由**故意未动**这三页。本轮按用户「把用户管理、商品处置、操作日志改成一样的效果」补齐同样手感。

## 2. 三页改动（逐页）

每页公共动作：

1. 删 `<Table scroll={{ x: ... }}>`；
2. 删 `useLayoutEffect` + `tableContainer` ref 对 `.ant-table-content` 写 `tabIndex/role/aria-label` 的内部节点 hack；`useLayoutEffect` 及不再使用的 `useRef` 从 import 清理（`busyRef` 仍用 `useRef`，故用户/商品页保留该 import）；
3. 把 `<Table>` 包进 `<div className="admin-scroll-region …" role="region" aria-label="…可纵向与横向滚动" tabIndex={0}>`，**沿用** `admin.css` 共用类，不另造一套 overflow 规则；
4. `<Table pagination={false}>`，滚动 div **外**单独渲染 `<Pagination current={page} pageSize={20} total={data?.total ?? 0} onChange={setPage} showSizeChanger={false} />`；
5. `<table>` 的 `min-width` 由 `admin.css` 两条修饰类保留（见第 4 节）。

可访问名不丢：`role="region"` / `aria-label` / `tabIndex={0}` 从 antd 内部节点移到真正的滚动容器；文案由旧 hack 的「可横向滚动」改为与分类管理一致的「可纵向与横向滚动」。

| 页面 | 删除 | 新增 | min-width 修饰类 | aria-label |
| --- | --- | --- | --- | --- |
| `UserManagePage.tsx` | `scroll={{x:1200}}` + 分页属性 + `.ant-table-content` hack（`useLayoutEffect`/`useRef` 部分清） | `admin-scroll-region` 包裹 + `pagination={false}` + 外层 `<Pagination>` + `Pagination` import | `admin-table-1200`（1200px） | `用户表格，可纵向与横向滚动` |
| `ProductDisposePage.tsx` | 同上（原 1200）+ 同族 hack | 同上 | `admin-table-1200`（1200px） | `商品表格，可纵向与横向滚动` |
| `AdminLogPage.tsx` | `scroll={{x:800}}` + 分页属性 + 同族 hack（`useLayoutEffect`/`useRef` 全清） | 同上；保留 `locale={{ emptyText: '暂无操作日志' }}` | `admin-table-800`（800px） | `操作日志表格，可纵向与横向滚动` |

`columns` / `dataSource` / `rowKey` / `loading` / `locale` / 筛选 / `fetcher` / `run` / `submit` / Modal 等业务逻辑一字未改；`Pagination` 的五个 props 与原 `Table.pagination` 完全一致。

## 3. 分页方案取舍：选 A

- **方案 B（保留 Table 的 pagination，CSS 让 `.ant-pagination` 在滚动容器内 `position: sticky; bottom: 0` 且背景不透明）的问题**：antd 把分页渲染进 `.ant-table-wrapper`，而该 wrapper 位于滚动 div 内部；分页会随表格一起被限高。sticky-bottom 依赖「不透明背景 + 容器内粘滞」两个前提，且与 antd 内部 DOM 强耦合，翻页控件是否始终可见取决于容器滚动态与背景覆盖，证据上更难判定；一旦 antd 结构调整或背景 token 变化即失效。
- **方案 A（推荐，已采用）**：`pagination={false}`，在滚动 div **外面**渲染独立 antd `<Pagination>`。分页节点是滚动 div 的**兄弟**（同父 `<section>`），永远不受 `max-height`/`overflow` 裁切，翻页控件始终可见；props 一字不改（`current`=page、`pageSize`=20、`total`=`data?.total ?? 0`、`onChange`=setPage、`showSizeChanger=false`），因此翻页行为、当前页、总条数、每页 20 条都不变。DOM 证据 `[6]` 段直接验证 `region.contains(pagination) === false`。
- 取舍代价：分页从 antd 表尾样式变为独立节点（默认左对齐/自带间距），属表现层差异，不影响功能；为保持 diff 最小、不新增 CSS，未额外包对齐容器。

## 4. min-width 来源与共用 CSS

删除 `scroll.x` 后由外层 `.admin-scroll-region` 承担横滚；为让窄屏在容器内部横滚、不把整页撑出横向溢出，`admin.css` 给 `<table>` 保留原阈值宽度（**px，来源即各页原 `scroll.x`**，已写进注释）：

```css
.admin-layout .admin-scroll-region.admin-table-1200 .ant-table table { min-width: 1200px; }
.admin-layout .admin-scroll-region.admin-table-800 .ant-table table { min-width: 800px; }
```

选择器沿用分类页验证过的 `.admin-scroll-region .ant-table table` 结构；`.admin-scroll-region` 本身来自 `[role='region']` 规则的 `max-width:100%`，故窄屏横滚发生在 region 内部。未改动 `.admin-scroll-region` 的 `overflow` / `max-height` / 表头 sticky 规则（静态核对确认仍在）。

## 5. DOM/CSSOM 级证据

### 5.1 方法

临时脚本 `/tmp/b5fe-pages-scroll-evidence/dom-evidence.mjs`（**放 /tmp，不提交**），命令：

```text
env -u NODE_OPTIONS node /tmp/b5fe-pages-scroll-evidence/dom-evidence.mjs
```

- 用 **vite build**（SSR 构建，`configFile:false`、`preserveSymlinks:true`、`define` 注入 `VITE_USE_MOCK='true'`）把三页真实组件打成一个 `entry.js`；`temp/node_modules` 符号链接指向本工作树 node_modules（复用仓库既有 `b5-*` 测试配方，依赖外部化、单一 React 实例）。
- **jsdom** 挂载：注入真实 `tokens.css` + `admin.css` 作为 `<style>`，补齐 antd 所需 `matchMedia` / `ResizeObserver` / `getComputedStyle` 等全局，用真实 `createRoot().render()` 分别挂载三页（禁用网络 fetch，mock 数据由内存加载），逐个打印 DOM/CSSOM 事实。
- 另设**对照组**：裸 `<Table scroll={{x:1200}}>`，复现「内联 overflow」翻车根因，证明检查非恒真。
- 三页均**成功真实挂载**，无页面触发「无法渲染 → 静态核对兜底」；静态核对仍附上作为源码级互证。

### 5.2 判据

- 外层滚动 div：`className` 含 `admin-scroll-region`、`inline style` 无（尤其无内联 overflow）、`getComputedStyle overflow-x/overflow-y = auto`、`max-height` 受限；`role/aria-label/tabIndex` 齐备。
- `.ant-table-content` 无内联 overflow；表头 `position = sticky`（`top: 0`）。
- 表头 → 滚动 div 的祖先链：除 `.admin-scroll-region`（唯一预期 scroller，auto/auto）外，无其它 `auto/scroll` scroller、无内联 overflow。
- `<table>` `min-width` = 原 `scroll.x` 值（1200 / 1200 / 800）。
- 分页（方案 A）：`.ant-pagination` 存在、`region.contains(pagination) === false`、与 region 同父、`showSizeChanger` 关闭、当前页项可见。

### 5.3 原始输出（脚本 stdout 逐字粘贴）

```text
==============================================================================
静态核对：三页源码（滚动容器 / 删除 scroll.x 与内部节点 hack / 分页方案 A）
==============================================================================

[UserManagePage]
  has admin-scroll-region + role=region + tabIndex : true
  has min-width modifier admin-table-1200      : true
  <Table pagination={false}>                          : true
  standalone <Pagination                              : true
  no scroll={{ x: ... }}                               : true
  no useLayoutEffect / .ant-table-content hack         : true
  Pagination props current/pageSize/total/onChange    : true

[ProductDisposePage]
  has admin-scroll-region + role=region + tabIndex : true
  has min-width modifier admin-table-1200      : true
  <Table pagination={false}>                          : true
  standalone <Pagination                              : true
  no scroll={{ x: ... }}                               : true
  no useLayoutEffect / .ant-table-content hack         : true
  Pagination props current/pageSize/total/onChange    : true

[AdminLogPage]
  has admin-scroll-region + role=region + tabIndex : true
  has min-width modifier admin-table-800      : true
  <Table pagination={false}>                          : true
  standalone <Pagination                              : true
  no scroll={{ x: ... }}                               : true
  no useLayoutEffect / .ant-table-content hack         : true
  Pagination props current/pageSize/total/onChange    : true

[admin.css] min-width 规则来源注释 + 1200/800 阈值：
  admin-table-1200 -> min-width: 1200px : true
  admin-table-800  -> min-width: 800px  : true
  overflow 显式两轴 / sticky 表头规则仍在  : true

==============================================================================
PAGE: UserManagePage  (vite build + jsdom 真实挂载，方案 A：pagination={false} + 外层 <Pagination>)
==============================================================================
------------------------------------------------------------------------------
[1] 外层滚动 div（滚动容器 = .admin-scroll-region）
    className                          = "admin-scroll-region admin-table-1200"
    role / aria-label / tabIndex       = "region" / "用户表格，可纵向与横向滚动" / "0"
    inline style attr                  = null
    getComputedStyle overflow-x        = auto
    getComputedStyle overflow-y        = auto
    getComputedStyle overflow          = auto
    getComputedStyle max-height        = calc(100svh - 320px)
    getComputedStyle max-width         = 100%
------------------------------------------------------------------------------
[2] .ant-table-content 是否还有内联 overflow（关键教训：scroll.x 会写内联压过 CSS）
    存在；inline style attr            = null
    style.overflowX / overflowY       = "" / ""
    getComputedStyle overflow-x/y     = visible / visible
    结论：内层内联 overflow = 无 ✔
------------------------------------------------------------------------------
[3] 表头 sticky（.ant-table-thead > tr > th）
    th 数量                           = 11
    getComputedStyle(th).position     = sticky
    getComputedStyle(th).top          = 0px
    getComputedStyle(th).z-index      = 2
    getComputedStyle(th).background-color = "var(--color-surface)"  (var() jsdom 不解析，仅参考)
------------------------------------------------------------------------------
[4] <table> min-width（删除 scroll.x 后由 CSS 保留原阈值宽度）
    getComputedStyle(table).min-width  = 1200px  (期望 1200px)
------------------------------------------------------------------------------
[5] 表头 → 滚动 div 的祖先链（判据：除 region 外无其它 scroller、无内联 overflow）
      th.ant-table-cell
        inline style = null | computed overflow-x/y = visible/visible
      tr
        inline style = null | computed overflow-x/y = visible/visible
      thead.ant-table-thead
        inline style = null | computed overflow-x/y = visible/visible
      table
        inline style = "table-layout: auto;" | computed overflow-x/y = visible/visible
      div.ant-table-content
        inline style = null | computed overflow-x/y = visible/visible
      div.ant-table-container
        inline style = null | computed overflow-x/y = visible/visible
      div.ant-table.css-var-root.ant-table-css-var.css-jdb7z4
        inline style = null | computed overflow-x/y = visible/visible
      div.ant-spin-container
        inline style = null | computed overflow-x/y = visible/visible
      div.ant-spin.css-jdb7z4.css-var-root
        inline style = null | computed overflow-x/y = visible/visible
      div.css-var-root.ant-table-css-var.ant-table-wrapper.css-jdb7z4
        inline style = null | computed overflow-x/y = visible/visible
    * div.admin-scroll-region.admin-table-1200
        inline style = null | computed overflow-x/y = auto/auto  <= 唯一预期 scroller
    -> 中间层存在其它 scroller(auto/scroll) = 否 ✔
    -> 中间层存在内联 overflow             = 否 ✔
------------------------------------------------------------------------------
[6] 分页控件（方案 A：分页节点须在滚动 div 之外，始终可见）
    .ant-pagination 数量                 = 1
    className                          = "ant-pagination css-jdb7z4 css-var-root"
    parentElement                      = <section> (region 的 parent = <section>)
    region.contains(pagination)        = false  (方案 A 期望 false)
    与 region 同父（兄弟节点）          = true
    当前页 .ant-pagination-item-active  = "1" (title="1")
    showSizeChanger 关闭（无 .ant-pagination-options）= true
    页码项数 / 总条数对应页数           = 1
------------------------------------------------------------------------------
    PASS  overflow-y=auto
    PASS  overflow-x=auto
    PASS  max-height 受限
    PASS  className=admin-scroll-region
    PASS  role/aria-label/tabIndex 齐备
    PASS  内层无内联 overflow
    PASS  表头 sticky
    PASS  table min-width=1200px
    PASS  表头到 region 无中间 scroller
    PASS  分页在 region 之外(方案 A)
    ==> UserManagePage 判据总评：PASS ✔

==============================================================================
PAGE: ProductDisposePage  (vite build + jsdom 真实挂载，方案 A：pagination={false} + 外层 <Pagination>)
==============================================================================
------------------------------------------------------------------------------
[1] 外层滚动 div（滚动容器 = .admin-scroll-region）
    className                          = "admin-scroll-region admin-table-1200"
    role / aria-label / tabIndex       = "region" / "商品表格，可纵向与横向滚动" / "0"
    inline style attr                  = null
    getComputedStyle overflow-x        = auto
    getComputedStyle overflow-y        = auto
    getComputedStyle overflow          = auto
    getComputedStyle max-height        = calc(100svh - 320px)
    getComputedStyle max-width         = 100%
------------------------------------------------------------------------------
[2] .ant-table-content 是否还有内联 overflow（关键教训：scroll.x 会写内联压过 CSS）
    存在；inline style attr            = null
    style.overflowX / overflowY       = "" / ""
    getComputedStyle overflow-x/y     = visible / visible
    结论：内层内联 overflow = 无 ✔
------------------------------------------------------------------------------
[3] 表头 sticky（.ant-table-thead > tr > th）
    th 数量                           = 9
    getComputedStyle(th).position     = sticky
    getComputedStyle(th).top          = 0px
    getComputedStyle(th).z-index      = 2
    getComputedStyle(th).background-color = "var(--color-surface)"  (var() jsdom 不解析，仅参考)
------------------------------------------------------------------------------
[4] <table> min-width（删除 scroll.x 后由 CSS 保留原阈值宽度）
    getComputedStyle(table).min-width  = 1200px  (期望 1200px)
------------------------------------------------------------------------------
[5] 表头 → 滚动 div 的祖先链（判据：除 region 外无其它 scroller、无内联 overflow）
      th.ant-table-cell
        inline style = null | computed overflow-x/y = visible/visible
      tr
        inline style = null | computed overflow-x/y = visible/visible
      thead.ant-table-thead
        inline style = null | computed overflow-x/y = visible/visible
      table
        inline style = "table-layout: auto;" | computed overflow-x/y = visible/visible
      div.ant-table-content
        inline style = null | computed overflow-x/y = visible/visible
      div.ant-table-container
        inline style = null | computed overflow-x/y = visible/visible
      div.ant-table.css-var-root.ant-table-css-var.css-jdb7z4
        inline style = null | computed overflow-x/y = visible/visible
      div.ant-spin-container
        inline style = null | computed overflow-x/y = visible/visible
      div.ant-spin.css-jdb7z4.css-var-root
        inline style = null | computed overflow-x/y = visible/visible
      div.css-var-root.ant-table-css-var.ant-table-wrapper.css-jdb7z4
        inline style = null | computed overflow-x/y = visible/visible
    * div.admin-scroll-region.admin-table-1200
        inline style = null | computed overflow-x/y = auto/auto  <= 唯一预期 scroller
    -> 中间层存在其它 scroller(auto/scroll) = 否 ✔
    -> 中间层存在内联 overflow             = 否 ✔
------------------------------------------------------------------------------
[6] 分页控件（方案 A：分页节点须在滚动 div 之外，始终可见）
    .ant-pagination 数量                 = 1
    className                          = "ant-pagination css-jdb7z4 css-var-root"
    parentElement                      = <section> (region 的 parent = <section>)
    region.contains(pagination)        = false  (方案 A 期望 false)
    与 region 同父（兄弟节点）          = true
    当前页 .ant-pagination-item-active  = "1" (title="1")
    showSizeChanger 关闭（无 .ant-pagination-options）= true
    页码项数 / 总条数对应页数           = 4
------------------------------------------------------------------------------
    PASS  overflow-y=auto
    PASS  overflow-x=auto
    PASS  max-height 受限
    PASS  className=admin-scroll-region
    PASS  role/aria-label/tabIndex 齐备
    PASS  内层无内联 overflow
    PASS  表头 sticky
    PASS  table min-width=1200px
    PASS  表头到 region 无中间 scroller
    PASS  分页在 region 之外(方案 A)
    ==> ProductDisposePage 判据总评：PASS ✔

==============================================================================
PAGE: AdminLogPage  (vite build + jsdom 真实挂载，方案 A：pagination={false} + 外层 <Pagination>)
==============================================================================
------------------------------------------------------------------------------
[1] 外层滚动 div（滚动容器 = .admin-scroll-region）
    className                          = "admin-scroll-region admin-table-800"
    role / aria-label / tabIndex       = "region" / "操作日志表格，可纵向与横向滚动" / "0"
    inline style attr                  = null
    getComputedStyle overflow-x        = auto
    getComputedStyle overflow-y        = auto
    getComputedStyle overflow          = auto
    getComputedStyle max-height        = calc(100svh - 320px)
    getComputedStyle max-width         = 100%
------------------------------------------------------------------------------
[2] .ant-table-content 是否还有内联 overflow（关键教训：scroll.x 会写内联压过 CSS）
    存在；inline style attr            = null
    style.overflowX / overflowY       = "" / ""
    getComputedStyle overflow-x/y     = visible / visible
    结论：内层内联 overflow = 无 ✔
------------------------------------------------------------------------------
[3] 表头 sticky（.ant-table-thead > tr > th）
    th 数量                           = 6
    getComputedStyle(th).position     = sticky
    getComputedStyle(th).top          = 0px
    getComputedStyle(th).z-index      = 2
    getComputedStyle(th).background-color = "var(--color-surface)"  (var() jsdom 不解析，仅参考)
------------------------------------------------------------------------------
[4] <table> min-width（删除 scroll.x 后由 CSS 保留原阈值宽度）
    getComputedStyle(table).min-width  = 800px  (期望 800px)
------------------------------------------------------------------------------
[5] 表头 → 滚动 div 的祖先链（判据：除 region 外无其它 scroller、无内联 overflow）
      th.ant-table-cell
        inline style = null | computed overflow-x/y = visible/visible
      tr
        inline style = null | computed overflow-x/y = visible/visible
      thead.ant-table-thead
        inline style = null | computed overflow-x/y = visible/visible
      table
        inline style = "table-layout: auto;" | computed overflow-x/y = visible/visible
      div.ant-table-content
        inline style = null | computed overflow-x/y = visible/visible
      div.ant-table-container
        inline style = null | computed overflow-x/y = visible/visible
      div.ant-table.css-var-root.ant-table-css-var.css-jdb7z4
        inline style = null | computed overflow-x/y = visible/visible
      div.ant-spin-container
        inline style = null | computed overflow-x/y = visible/visible
      div.ant-spin.css-jdb7z4.css-var-root
        inline style = null | computed overflow-x/y = visible/visible
      div.css-var-root.ant-table-css-var.ant-table-wrapper.css-jdb7z4
        inline style = null | computed overflow-x/y = visible/visible
    * div.admin-scroll-region.admin-table-800
        inline style = null | computed overflow-x/y = auto/auto  <= 唯一预期 scroller
    -> 中间层存在其它 scroller(auto/scroll) = 否 ✔
    -> 中间层存在内联 overflow             = 否 ✔
------------------------------------------------------------------------------
[6] 分页控件（方案 A：分页节点须在滚动 div 之外，始终可见）
    .ant-pagination 数量                 = 1
    className                          = "ant-pagination css-jdb7z4 css-var-root"
    parentElement                      = <section> (region 的 parent = <section>)
    region.contains(pagination)        = false  (方案 A 期望 false)
    与 region 同父（兄弟节点）          = true
    当前页 .ant-pagination-item-active  = "1" (title="1")
    showSizeChanger 关闭（无 .ant-pagination-options）= true
    页码项数 / 总条数对应页数           = 1
------------------------------------------------------------------------------
    PASS  overflow-y=auto
    PASS  overflow-x=auto
    PASS  max-height 受限
    PASS  className=admin-scroll-region
    PASS  role/aria-label/tabIndex 齐备
    PASS  内层无内联 overflow
    PASS  表头 sticky
    PASS  table min-width=800px
    PASS  表头到 region 无中间 scroller
    PASS  分页在 region 之外(方案 A)
    ==> AdminLogPage 判据总评：PASS ✔

==============================================================================
对照组：裸 <Table scroll={{ x: 1200 }}>（复现上一轮「限高不给滚」翻车根因）
==============================================================================
  .ant-table-content inline style = "overflow-x: auto; overflow-y: hidden;"
  style.overflowX / overflowY     = "auto" / "hidden"
  含内联 overflow（上一轮翻车根因）= 是
  说明：三页删除 scroll.x 后该内联不再写入（见各页 [2]），滚动改由外层 region 承担。

==============================================================================
局限声明：jsdom 不算布局，clientHeight/scrollHeight 是桩（恒为 0/无意义），
getComputedStyle 只解析 CSS 级联、不做真实布局/滚动条；最终滚动条是否出现、
表头粘滞观感、「返回前台」首屏可见与侧栏固定由用户浏览器确认。
本脚本仅证明 DOM 结构 / 内联样式 / CSS 级联规则层面的事实。
==============================================================================
```

### 5.4 判据汇总与局限声明

- 三页「判据总评」均为 `PASS ✔`，原始输出中 `PASS` 33 行、`FAIL` 0 行。
- 关键输出摘录：
  - 三页外层 div：`admin-scroll-region admin-table-1200/800`，`inline style attr = null`，`overflow-x=auto`、`overflow-y=auto`、`max-height = calc(100svh - 320px)`、`max-width=100%`。
  - 三页 `.ant-table-content`：`inline style attr = null`、`style.overflowX/overflowY = "" / ""`、computed `visible/visible` —— **内层无内联 overflow**（对照组则写到 `overflow-x: auto; overflow-y: hidden;`）。
  - 表头：`position=sticky`、`top=0px`、`z-index=2`；11 / 9 / 6 个 `th`。
  - `<table> min-width`：`1200px / 1200px / 800px`。
  - 祖先链：`th → tr → thead → table → .ant-table-content → .ant-table-container → … → .ant-table-wrapper → .admin-scroll-region`，中间层全部 `visible/visible`、无内联 overflow，仅 region 为 `auto/auto`。
  - 分页：`.ant-pagination` 各 1 个，`region.contains(pagination)=false`，`与 region 同父=true`，当前页 `1`，`showSizeChanger` 关闭，页数 1 / 4 / 1（对应 mock 数据总条数，证明 `total` 仍生效）。
- stderr 中 4 行 `Not implemented: Window's getComputedStyle() method: with pseudo-elements` 是 jsdom 对 antd CSS-in-JS 伪元素查询的已知桩限制，与本报告断言（均为真实元素、无伪元素）无关。

> **明确声明：jsdom 不算布局，`clientHeight` / `scrollHeight` 是桩，最终滚动条与观感由用户浏览器确认。** 本证据只证明 DOM 结构 / 内联样式 / CSS 级联规则层面的事实：`overflow-y=auto` 已生效、内层无 rc-table 内联 overflow 覆盖、表头到 region 之间无其它 scroller、分页控件按方案 A 位于 region 之外可达。真实滚动条是否出现、表头粘滞观感、「返回前台」首屏可见与侧栏固定，仍需在用户浏览器实测，不由本报告替代。

## 6. 其余验证

### 6.1 六测试改动前后对比

命令：`env -u NODE_OPTIONS node tests/<f>.mjs`。改动前/后各跑一遍，日志逐字 `diff`：

| 测试 | 改动前 | 改动后 | 输出 diff |
| --- | --- | --- | --- |
| `b5-order-checkout` | exit 0 | exit 0 | 一致 ✔ |
| `b5-chat-capability` | exit 0 | exit 0 | 一致 ✔ |
| `b5-order-privacy` | exit 0 | exit 0 | 一致 ✔ |
| `b5-error-mapping` | exit 0 | exit 0 | 一致 ✔ |
| `b5-text-roundtrip` | exit 0 | exit 0 | 一致 ✔ |
| `b5-mock-contract` | exit 0 | exit 0 | 一致 ✔ |

（六份 `before-*.log` / `after-*.log` 存于 `/tmp/b5fe-pages-scroll-evidence/`，不提交。）

### 6.2 静态检查

| 检查 | 结果 |
| --- | --- |
| `tsc -b` | exit 0 |
| `oxlint src` | `Found 0 warnings and 0 errors`（102 files / 116 rules），exit 0 |
| `git diff --check` | exit 0 |

## 7. 改动文件清单

```
campus_frontend/src/pages/admin/UserManagePage.tsx
campus_frontend/src/pages/admin/ProductDisposePage.tsx
campus_frontend/src/pages/admin/AdminLogPage.tsx
campus_frontend/src/pages/admin/admin.css
docs/review/b5-fe-管理端分页页滚动-T1.md   （本文件）
```

`git diff --stat`：4 个源码文件 `23 insertions(+), 39 deletions(-)`（不含本报告）。

## 8. 提交与状态

- 单 commit：`fix(admin): 用户管理/商品处置/操作日志统一外层滚动容器`（含本报告）。
- `git status` 干净（仅本 commit，无未跟踪/未提交改动）；`/tmp` 临时脚本与日志不进仓库。
- **声明释放 owner**：b5 第四轮前端修复 owner 在本独立工作树的交付完成，工作树可释放，不再占用。
