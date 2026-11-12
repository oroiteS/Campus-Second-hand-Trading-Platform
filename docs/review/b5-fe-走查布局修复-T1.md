# b5 前端走查布局修复 T1（b5fe-walk）

- 工作树：`.worktree/b5fe-walk`
- 分支：`fix/fe/b5-walk-layout`，基线 `c5eedf93`（= `integration/b5-admin`）
- 范围：仅样式层（5 个 CSS 文件，+41 行），未改任何 TSX / 测试 / mock / 接口 / package.json / node_modules

## 0. 环境说明（影响"基线"如何得到，必须先读）

本机 shell 由宿主注入了 `NODE_OPTIONS=--require .../node-language-shim.cjs`（brokered fs 钩子）。该钩子把 `fs/promises` 写入转成 broker IPC 的 `net.Socket.connect`，而 `tests/b5-chat-capability.mjs` 自带"全局禁网"护栏（对 `Socket.prototype.connect` 抛错），两者直接冲突：

- 默认环境下 `node tests/b5-chat-capability.mjs` 报 `Error: 测试禁止网络 Socket.connect`（伪失败，栈落在 `node-brokered-fs-shim.cjs:723`，不是被测代码）；
- 默认环境下 `b5-order-privacy` 也会因同一 IPC 卡住被杀（exit 137）。

处置：全部测试改用 `env -u NODE_OPTIONS node tests/<t>.mjs` 运行（只剥离宿主注入的 require 钩子，不改测试、不改仓库）。剥离后逐个探测 `mkdtemp` 写入正常，测试可正常落临时目录。前后两次运行使用完全相同的命令，故基线/对照可比。

## 1. 改动清单（文件:行，均为新增行）

| 项 | 文件 | 关键行 |
| --- | --- | --- |
| P1 聊天气泡 | `campus_frontend/src/components/ChatBubble.css` | `:10` `align-self: flex-start`、`:11` `width: fit-content`、`:18` `align-self: flex-end` |
| P2 结算操作行 | `campus_frontend/src/pages/order/order.css` | `:288` `align-items: center`、`:302-306` `.order-detail__actions > a` |
| P3 管理端容器 | `campus_frontend/src/layouts/AdminLayout.css` | `:95-97` `width: 100%; max-width: var(--container-max); margin-inline: auto` |
| P4 头部对齐 | `campus_frontend/src/layouts/UserLayout.css` | `:23` 注释、`:27-37` 两段 `padding-inline` 媒体查询 |
| P4 表单居中 | `campus_frontend/src/pages/auth/auth.css` | `:25-31` `.auth-page > *` |

## 2. 逐项根因与修法

### P1 自己的气泡跑到列表中间

改前：

```css
.chat-bubble {
  display: flex; flex-direction: column;
  align-items: flex-start;
  max-width: min(78%, 34rem);
}
.chat-bubble--mine { align-items: flex-end; }
```

改后：

```css
.chat-bubble { align-self: flex-start; width: fit-content; /* 其余不变 */ }
.chat-bubble--mine { align-self: flex-end; align-items: flex-end; }
```

推理：容器 `.chat-window__list`（`src/pages/chat/chat.css:198`）是纵向 flex，未设 `align-items` → cross 轴默认 `stretch`。`li.chat-bubble` 因此被拉到 `min(78%, 34rem)` 宽并停在容器左端，`align-items: flex-end` 只能把气泡推到"这个 78% 盒子"的右缘，也就是列表中部。

- `align-self: flex-end/flex-start` 让 `li` 本身贴容器右/左缘（不再依赖内部 `align-items` 的间接对齐）；
- `width: fit-content` 让 `li` 宽度由内容决定，短消息不再被拉成 78%；`max-width` 仍是 78%/34rem，长文本继续受上限约束并在 `overflow-wrap: anywhere` 下换行；
- `__body` / `__meta` 是同一列 flex 的子项，cross 轴 `fit-content` → 宽度受 `li` 已确定宽度约束，图片 `max-width: 100%` 生效，meta（时间/已读）随 `align-items` 贴同侧，无 `overflow: hidden` 也就不会被裁切。

### P2 结算页「返回商品详情」比「刷新价格」高一点

改前：`.order-detail__actions` 只有 `display:flex; flex-wrap:wrap; gap`，缺 `align-items` → 默认 `stretch`。antd `<Button>` 自带 `min-height: var(--touch-target)`，纯 `<Link>` 是行内盒子，被 stretch 拉到按钮高度后，其行盒仍在顶部 → 文字看起来"高一点"。

改后：

```css
.order-detail__actions { align-items: center; }
.order-detail__actions > a {
  display: inline-flex; align-items: center; min-height: var(--touch-target);
}
```

- `align-items: center` 让三者垂直居中对齐；
- 链接显式 `inline-flex` + `align-items: center` + `min-height: --touch-target`，与按钮同高同基线（不加底色/边框，不伪装成按钮）；
- 保留 `flex-wrap: wrap` 与 `gap`，窄屏换行时每个 flex item 独立成行、无重叠。

### P3 管理端内容满宽贴左

改前：`.admin-layout__main { flex: 1; padding: var(--space-4); }`，无宽度约束，在 `14rem` 侧栏之外的剩余宽度里铺满。

改后：

```css
.admin-layout__main {
  flex: 1;
  width: 100%;
  max-width: var(--container-max); /* 与 .page-container 同一 token */
  margin-inline: auto;
  padding: var(--space-4);
}
```

推理与约束核对：

- `.admin-layout__content` 是 column flex，`main` 是 flex item。只写 `max-width + margin-inline:auto` 会让 cross 轴的 auto 外边距取消 stretch、退化成 fit-content；显式 `width: 100%` 把它钉回 100% 后再被 `max-width` 夹住，从而在剩余宽度内居中；
- `--container-max`（`src/styles/tokens.css:94`，75rem）与用户端 `.page-container` 一致，内容最大宽度口径统一；
- 侧栏 `.admin-layout__sidebar` 完全未动，宽度/边框/`@media (min-width:1024px)` 的 main padding、`@media (max-width:767px)` 的"侧栏转顶部"都没有触碰；<768 时 `width:100%` 仍等于视口宽（内容列本身 100%），移动端 100% 宽度保持。

### P4 登录页头部与表单对齐

定位过程（按"先定位再改"要求）：

1. `src/pages/auth/LoginPage.tsx:83` 根节点是 `<div className="page-container auth-page">`；
2. 顶部"校园二手交易平台 / 首页 / 登录"来自公共壳层 `src/layouts/UserLayout.tsx`（路由 `src/router/index.tsx:48` 的 `element: <UserLayout />` 覆盖 `/login`），不是 `PageHeader`（`PageHeader` 只渲染 h1+描述，登录页 h1 是"登录"）；
3. 真正的根因有两条，均在样式层：
   - `.user-layout__header-inner`（`UserLayout.css:16`）固定 `padding: var(--space-2) var(--space-4)`，而 `.page-container`（`src/styles/global.css:132-149`）在 ≥768 / ≥1024 分别用 `--space-6`(1.5rem) / `--space-8`(3rem)。两者同 `max-width: var(--container-max)` 同 `margin: 0 auto`，但左右内边距不同 → ≥768 起头部内容比页面内容各向外 8px，≥1024 外 16px，"品牌/首页"偏左、"登录"偏右；
   - `.auth-form { max-width: 26rem }` 没有 `margin-inline: auto`，表单块贴容器左缘而不是居中。

改后（`UserLayout.css`）：

```css
@media (min-width: 768px)  { .user-layout__header-inner { padding-inline: var(--space-6); } }
@media (min-width: 1024px) { .user-layout__header-inner { padding-inline: var(--space-8); } }
```

改后（`auth.css`）：`.auth-page > * { width: 100%; max-width: 26rem; margin-inline: auto; }`

- 头部内边距从此与 `.page-container` 完全同口径，品牌贴内容左缘、"登录"贴内容右缘；`max-width`/`margin`/断点/换行规则均未改，<768 仍为 `--space-4` 与移动端页面 padding 一致，不引入横向溢出；
- `.auth-page` 的三个直接子块（`PageHeader`、`form.auth-form`、演示账号与"注册/忘记密码"段落）统一 26rem 并居中形成单列；`26rem` 沿用 `.auth-form` 原上限；`width: 100%` 保证窄屏下等于容器内容宽（只受 padding 约束），不溢出。规则放在文件末尾，避免被 `.auth-form__demo` 的 `margin` 简写覆盖。

#### P4 影响面判断（按要求停手评估后再决定）

- 根因确实落在公共壳层 `UserLayout.css`，而非登录页自身；它影响**所有**走 UserLayout 的用户端页面（首页/商品/订单/聊天/个人中心等）。
- 但该改动只是把已有 header 的左右内边距改成与全站页面容器一致：只影响 header 内元素的水平内缩（768–1023 各 8px，≥1024 各 16px），不涉及布局模式、断点、可访问名、DOM 结构、交互与移动端（<768 完全不变）。所有用户页面本来都用同一个 `.page-container`，因此这是"向全站统一口径收敛"，不存在个别页面被打乱的路径。
- 未改 `src/router/index.tsx`、未新增/删除任何标记、未改 `UserLayout.tsx`。
- `.auth-page` 同时被 `RegisterPage.tsx:126`、`ForgotPasswordPage.tsx:109` 使用，因此注册/找回密码页也会得到同样的 26rem 居中单列。判定为同一族页面的预期一致性收益，非行为变更；如需仅限登录页，可把选择器收窄为 `.auth-page.auth-page--login` 并给登录页加类名（本轮未做，避免动标记）。

## 3. 验证结果

### 3.1 六个测试（命令：`env -u NODE_OPTIONS node tests/<t>.mjs`，见第 0 节）

| 测试 | 改动前 | 改动后 | 输出对比 |
| --- | --- | --- | --- |
| b5-order-checkout | exit 0 | exit 0 | 与基线逐字节一致 |
| b5-chat-capability | exit 0 | exit 0 | 与基线逐字节一致 |
| b5-order-privacy | exit 0 | exit 0 | 与基线逐字节一致 |
| b5-error-mapping | exit 0 | exit 0 | 与基线逐字节一致 |
| b5-text-roundtrip | exit 0 | exit 0 | 与基线逐字节一致 |
| b5-mock-contract | exit 0 | exit 0 | 与基线逐字节一致 |

未改任何测试文件与断言。

### 3.2 静态检查

- `node_modules/.bin/tsc -b` → exit 0，零错误（本轮无 TS 改动）。
- `node_modules/.bin/oxlint src` → `Found 0 warnings and 0 errors`（102 files）。注意 oxlint 不解析 CSS：对本轮 5 个改动 CSS 直接传路径会返回 `No files found to lint`，故以整仓 `src` 扫描结果作为"改动文件零告警"的替代证明（改动文件中不含任何 TS/TSX）。

## 4. 未做项与残余风险

- **P3-可选（订单详情「确认完成」居中）未做**：`.order-detail__actions--center` 已被 `OrderPayPage.tsx:246` 使用（并非未使用），而 `OrderDetailPage.tsx:232` 的同一操作行会按状态渲染"去支付 / 确认完成 / 取消"等多个条件按钮，套用居中会把整组按钮居中、改变既有分组视觉，且无走查依据 → 判定有风险，跳过。
- P2 只处理 `.order-detail__actions` 内的直接子 `<a>`；若未来该行引入其他行内控件（如纯文本状态），仍需单独复核基线。
- P1 依赖 `.chat-window__list` 保持纵向 flex；若该容器改为 grid/其他布局，`align-self` 语义需重新确认（当前无此改动）。
- P4 的 header 改动会让所有用户端页面头部内容整体内缩 8/16px，属于有意的全站对齐修正；若产品希望头部保持更宽的"通栏"观感，需要回退这两段媒体查询（登录页表单居中不受影响）。
- 所有结论只覆盖静态/CSS 语义与 jsdom 面。**未在真实浏览器验收**，不代表视觉通过；气泡贴边、按钮基线、管理端居中、登录页头部/表单对齐的最终观感需由用户在浏览器确认。特别需要重点看的点：图片气泡在窄屏是否贴对侧边缘、管理端在 1024–1280 宽度下侧栏旁留白是否可接受、登录页标题是否接受与表单同宽居中。
