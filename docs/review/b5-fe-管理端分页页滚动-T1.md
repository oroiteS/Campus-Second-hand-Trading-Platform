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

---

## 9. S-2 处置（审查 R1 建议 2，追加节）

> 本节为 T1 交付后独立审查 R1（`047d803d`，**0 阻断 / 3 建议**）中 **S-2** 的处置记录，对应**第二个 commit**。
> 第 1–8 节为 T1 原始交付记录，**原文未改动**（保留历史记录）。按要求**只处理 S-2**：**S-1**（用户浏览器实测）与 **S-3**（`20rem` 预留按页微调 / 证据沉淀进仓库）**均不动**——故 `/tmp` 探针仍不提交、`admin.css` 的 `20rem` 高度口径不变。

### 9.1 问题

方案 A 把 `<Pagination>` 移到滚动 region 外后，它不再受 `[role='region']` 规则里 `overflow-x:auto` 的兜底（R1 `:130`、`:218`、`:225`）。审查探针实测：分页 `ul` 无 `aria-label`/`role`；页数多或 375px 窄屏时分页可能在 `<section>` 内被撑出整页横溢；prev/next `tabindex="-1"` 属 antd 禁用态正常表现，按 S-2 要求**不改**。

### 9.2 读类型确认：antd 等价写法存在，但采用 `<nav>` 语义包装

已读类型与实现确认「antd 支持的等价写法」确实存在：

| 依据 | 事实 |
| --- | --- |
| `antd/es/pagination/Pagination.d.ts:17,23` | `PaginationProps extends Omit<RcPaginationProps, …>` 保留 `React.AriaAttributes`；另显式 `role?: string` |
| `@rc-component/pagination@1.4.0/es/interface.d.ts:49,54` | `PaginationProps extends Partial<PaginationData>, React.AriaAttributes`（`aria-label` 来自此）、`role?: React.AriaRole` |
| `@rc-component/pagination/es/Pagination.js:210,421-425` | `pickAttrs(props, { aria: true, data: true })` 把 `aria-*` 挑出并展开到根 `<ul>` |
| `antd/es/pagination/Pagination.js:195-197` | `…restProps` 透传给 `RcPagination` |

即 `<Pagination aria-label="分页" />` / `role="navigation"` 可把可访问名落到 `ul.ant-pagination`，类型与实现都支持。另注意 `antd/es/pagination/Pagination.js:98,124` 的 `'aria-label'` 只服务于 **sizeChanger 下拉**，本三页 `showSizeChanger={false}` 不走该分支，不构成可访问名来源。

**仍选择 `<nav aria-label>` 语义包装**，理由：① `<nav>` 是原生 navigation landmark（隐式 `role=navigation`），`aria-label` 为其命名，读屏可明确识别「这是分页导航」，比给无 role 的 `<ul>` 加 label 更标准；② 不依赖 antd 是否把 `aria-*` 透传到内部 `<ul>` 的实现细节，探针实测 `ul.ant-pagination` 的 `aria-label`/`role` 均为 `null`，可访问名稳定落在 `nav` 上；③ 一个 `<nav>` 同时承担「横滚兜底容器」与「语义命名」，DOM 最少、改动最小；④ 未显式写 `role`，故**不重复**滚动 div 的 `role="region"`（navigation 与 region 是两个不同 landmark，不冲突）。

### 9.3 改动（三页一致，最小）

- 三页各自把 `<Pagination … />` 包一层 `<nav className="admin-pagination" aria-label="…">`：
  - `UserManagePage` → `用户列表分页`
  - `ProductDisposePage` → `商品列表分页`
  - `AdminLogPage` → `操作日志分页`
- `<Pagination>` 的五个 props（`current` / `pageSize={20}` / `total` / `onChange` / `showSizeChanger={false}`）**一字未改**，翻页行为、当前页、总条数、每页 20 条不变。
- `admin.css` 新增**一个三页共用类**（含 S-2 来源注释），无每页内联样式：

```css
.admin-layout .admin-pagination {
  max-width: 100%;
  overflow-x: auto;
}
```

`max-width:100%` 令 `nav` 不超过父 `<section>` 宽度，`overflow-x:auto` 让超宽的分页 `ul` 在 `nav` 内部横滚，避免把整页撑出横向溢出；`nav` 为 block 且成为滚动容器，不向上撑宽。

### 9.4 DOM/CSSOM 证据（临时探针 `/tmp/.../s2-probe.mjs`，不提交）

方法沿用第 5.1 节：**vite build**（SSR、`preserveSymlinks`、`VITE_USE_MOCK='true'`）打三页真实组件 → **jsdom** 注入改动后的真实 `tokens.css` + `admin.css`（含 S-2 规则）→ `createRoot().render()` 真实挂载三页 → 逐页打印分页外层容器 CSSOM 与可访问名，并复验方案 A 的 `region.contains(pagination)=false`。命令：

```text
env -u NODE_OPTIONS node /tmp/b5fe-pages-scroll-evidence/s2-probe.mjs
```

另设**负控**：不带 `.admin-pagination` 的普通 `<div>` computed `overflow-x=visible`（`max-width=none`），与各页 `nav` 的 `auto`/`100%` 对照，证明新规则确实生效、检查非恒真 PASS。

#### 原始输出（脚本 stdout 逐字粘贴）

```text
==============================================================================
S-2 处置探针：分页外层 <nav> 横滚兜底 + 可访问名 + region.contains(pagination)
==============================================================================
admin.css 含 .admin-pagination { max-width:100%; overflow-x:auto } : true
注入的 admin.css 为改动后真实文件（含 S-2 注释）                   : true
负控 <div class="s2-no-class-control"> computed overflow-x        : visible  (期望 visible)
负控 computed max-width                                          : none

==============================================================================
PAGE: UserManagePage
==============================================================================
------------------------------------------------------------------------------
[分页外层容器 nav.admin-pagination]
    tagName / className                   = NAV / "admin-pagination"
    inline style attr                     = null
    getComputedStyle overflow-x           = auto
    getComputedStyle overflow-y           = visible
    getComputedStyle max-width            = 100%
    aria-label                            = "用户列表分页"
    显式 role 属性                        = null  (null=未重复 region 的 role；nav 隐式 role=navigation)
------------------------------------------------------------------------------
[方案 A 仍成立：分页在滚动 region 之外]
    region 存在                           = true
    .ant-pagination 存在                  = true
    region.contains(pagination)           = false  (期望 false)
    pagination.parentElement === nav      = true
    nav 与 region 同父（兄弟）            = true
------------------------------------------------------------------------------
[可访问名落在 nav，antd 内部 ul 仍无标签（印证采用 nav 而非依赖 ul）]
    ul.ant-pagination 的 aria-label       = null
    ul.ant-pagination 的 role             = null
------------------------------------------------------------------------------
[翻页行为 / props 未改：当前页、每页 20、总数、showSizeChanger]
    当前页 .ant-pagination-item-active    = "1"
    showSizeChanger 关闭（无 options）    = true
    页码项数（total 驱动）                = 1
------------------------------------------------------------------------------
    PASS  容器 overflow-x=auto
    PASS  容器 max-width=100%
    PASS  容器 aria-label=用户列表分页
    PASS  容器 tagName=NAV
    PASS  未显式重复 region 的 role
    PASS  region.contains(pagination)=false
    PASS  pagination 是 nav 的子节点
    PASS  nav 与 region 同父（兄弟，方案 A）
    ==> UserManagePage S-2 判据总评：PASS ✔

==============================================================================
PAGE: ProductDisposePage
==============================================================================
------------------------------------------------------------------------------
[分页外层容器 nav.admin-pagination]
    tagName / className                   = NAV / "admin-pagination"
    inline style attr                     = null
    getComputedStyle overflow-x           = auto
    getComputedStyle overflow-y           = visible
    getComputedStyle max-width            = 100%
    aria-label                            = "商品列表分页"
    显式 role 属性                        = null  (null=未重复 region 的 role；nav 隐式 role=navigation)
------------------------------------------------------------------------------
[方案 A 仍成立：分页在滚动 region 之外]
    region 存在                           = true
    .ant-pagination 存在                  = true
    region.contains(pagination)           = false  (期望 false)
    pagination.parentElement === nav      = true
    nav 与 region 同父（兄弟）            = true
------------------------------------------------------------------------------
[可访问名落在 nav，antd 内部 ul 仍无标签（印证采用 nav 而非依赖 ul）]
    ul.ant-pagination 的 aria-label       = null
    ul.ant-pagination 的 role             = null
------------------------------------------------------------------------------
[翻页行为 / props 未改：当前页、每页 20、总数、showSizeChanger]
    当前页 .ant-pagination-item-active    = "1"
    showSizeChanger 关闭（无 options）    = true
    页码项数（total 驱动）                = 4
------------------------------------------------------------------------------
    PASS  容器 overflow-x=auto
    PASS  容器 max-width=100%
    PASS  容器 aria-label=商品列表分页
    PASS  容器 tagName=NAV
    PASS  未显式重复 region 的 role
    PASS  region.contains(pagination)=false
    PASS  pagination 是 nav 的子节点
    PASS  nav 与 region 同父（兄弟，方案 A）
    ==> ProductDisposePage S-2 判据总评：PASS ✔

==============================================================================
PAGE: AdminLogPage
==============================================================================
------------------------------------------------------------------------------
[分页外层容器 nav.admin-pagination]
    tagName / className                   = NAV / "admin-pagination"
    inline style attr                     = null
    getComputedStyle overflow-x           = auto
    getComputedStyle overflow-y           = visible
    getComputedStyle max-width            = 100%
    aria-label                            = "操作日志分页"
    显式 role 属性                        = null  (null=未重复 region 的 role；nav 隐式 role=navigation)
------------------------------------------------------------------------------
[方案 A 仍成立：分页在滚动 region 之外]
    region 存在                           = true
    .ant-pagination 存在                  = true
    region.contains(pagination)           = false  (期望 false)
    pagination.parentElement === nav      = true
    nav 与 region 同父（兄弟）            = true
------------------------------------------------------------------------------
[可访问名落在 nav，antd 内部 ul 仍无标签（印证采用 nav 而非依赖 ul）]
    ul.ant-pagination 的 aria-label       = null
    ul.ant-pagination 的 role             = null
------------------------------------------------------------------------------
[翻页行为 / props 未改：当前页、每页 20、总数、showSizeChanger]
    当前页 .ant-pagination-item-active    = "1"
    showSizeChanger 关闭（无 options）    = true
    页码项数（total 驱动）                = 1
------------------------------------------------------------------------------
    PASS  容器 overflow-x=auto
    PASS  容器 max-width=100%
    PASS  容器 aria-label=操作日志分页
    PASS  容器 tagName=NAV
    PASS  未显式重复 region 的 role
    PASS  region.contains(pagination)=false
    PASS  pagination 是 nav 的子节点
    PASS  nav 与 region 同父（兄弟，方案 A）
    ==> AdminLogPage S-2 判据总评：PASS ✔

==============================================================================
静态核对：三页 <Pagination> props（current/pageSize/total/onChange/showSizeChanger）一字未改
==============================================================================
  UserManagePage       nav+aria-label: true  Pagination props 原样: true  无内联 style: true
  ProductDisposePage   nav+aria-label: true  Pagination props 原样: true  无内联 style: true
  AdminLogPage         nav+aria-label: true  Pagination props 原样: true  无内联 style: true

==============================================================================
局限声明：jsdom 不算布局，窄屏最终由用户浏览器确认。
本探针只证明 DOM 结构 / 可访问名 / CSS 级联层面的事实；max-width:100% 与 overflow-x:auto
在 375px 真实视口下是否产生横向滚动条、是否避免整页横溢，不由 jsdom 断言，需浏览器实测。
==============================================================================
```

### 9.5 判据汇总与局限声明

- 三页「S-2 判据总评」均 `PASS ✔`（每页 8 条 PASS，0 FAIL）；静态核对三页 `nav+aria-label` / `Pagination props 原样` / `无内联 style` 均 `true`。
- 关键输出：三页 `nav.admin-pagination` 的 `getComputedStyle overflow-x = auto`、`max-width = 100%`、`aria-label` 分别为 `用户列表分页` / `商品列表分页` / `操作日志分页`、`显式 role 属性 = null`；`region.contains(pagination) = false`、`pagination.parentElement === nav = true`、`nav 与 region 同父 = true`（**方案 A 仍成立**）；`ul.ant-pagination` 的 `aria-label`/`role` 均为 `null`（可访问名来自 `nav`）；当前页 `1`、`showSizeChanger` 关闭、页码项数 `1/4/1`（`total` 仍驱动）。
- 负控 `overflow-x=visible` / `max-width=none` 与带类 `nav` 的 `auto` / `100%` 形成对照，证明 `.admin-pagination` 规则生效。
- stderr 3 行 `Not implemented: Window's getComputedStyle() method: with pseudo-elements` 为 jsdom 对 antd CSS-in-JS 伪元素查询的已知桩限制，与本节断言（真实元素、无伪元素）无关。

> **明确声明：jsdom 不算布局，窄屏最终由用户浏览器确认。** 本证据只证明 DOM 结构 / 可访问名 / CSS 级联层面：分页外层容器具有 `max-width:100%` 与 `overflow-x:auto`、`aria-label` 落在 `nav`、方案 A 的 `region.contains(pagination)=false` 仍成立。375px 真实视口下是否出现横向滚动条、是否确实避免整页横溢、读屏对 `nav` landmark 的实际播报，均不由 jsdom 断言，需用户浏览器实测（与 S-1 一致，本轮不替代）。

### 9.6 其余验证（改动前 = `047d803d`；改动后 = S-2）

| 检查 | 结果 |
| --- | --- |
| 六测试 `b5-order-checkout / chat-capability / order-privacy / error-mapping / text-roundtrip / mock-contract` | 改动前 exit 0 ×6、改动后 exit 0 ×6；`before2`/`after2` 日志**逐字一致**，且与 T1 基线日志亦逐字一致（跨轮无回归） |
| `tsc -b` | exit 0 |
| `oxlint src` | `Found 0 warnings and 0 errors`（102 files / 116 rules），exit 0 |
| `git diff --check` | exit 0 |

未改接口、数据、筛选、业务逻辑、mock、测试文件与断言；未安装/升级依赖，未改 `package.json` / `pnpm-lock.yaml` / `node_modules` 符号链接，未 `reset`/`clean`/`stash`/切分支，未写其他工作树。

### 9.7 提交与状态

- 单 commit：`fix(admin): 分页控件补可访问名与窄屏横滚兜底（审查 S-2）`（含本追加节）。
- 本轮源码改动 `4 files, 18 insertions(+), 3 deletions(-)`（3 页 + `admin.css`），另本报告追加节。
- `git status` 干净；`/tmp` 探针与日志不进仓库。
- **声明释放 owner**：S-2 处置交付完成，本独立工作树不再占用。
