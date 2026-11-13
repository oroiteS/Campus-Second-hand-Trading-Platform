# b5 前端管理端滚动修复 · R1 独立审查

- 审查对象：`.worktree/b5fe-scroll`，分支 `fix/fe/b5-admin-scroll`
- 目标提交：`9b1b1067962f2b4def1f6652d981fef4105940ae`
- 父提交：`7ed414095f88c2987a4b169013cafa16e6fb8dd7`
- 对照材料：`docs/review/b5-fe-管理端滚动-T1.md`
- 审查方式：独立读取目标提交 diff、相关 JSX/CSS 与分页调用，静态盒模型复算，并在目标工作树复跑指定检查。
- 总结判定：**可并入 int5；阻断 0 条，建议 3 条。** 本判定不替代真实浏览器视觉验收。

## 1. 改动范围：通过

`7ed41409..9b1b106` 共 6 个文件，前端代码净变化为 39 行新增、3 行删除，另有 124 行 T1 报告：

| 文件 | 实际变化 |
| --- | --- |
| `campus_frontend/src/layouts/AdminLayout.css` | 仅新增 ≥768px 的侧栏 sticky、定高和自身纵向滚动规则 |
| `campus_frontend/src/pages/admin/admin.css` | 仅新增共用滚动区、sticky 表头和焦点环规则 |
| `campus_frontend/src/pages/admin/CategoryManagePage.tsx` | 仅在既有 `.ant-table-content` 上追加滚动类 |
| `campus_frontend/src/pages/admin/SchoolManagePage.tsx` | 仅追加滚动类；学校列表原 `div` 增加 region 语义与滚动类 |
| `campus_frontend/src/pages/admin/StatsPage.tsx` | 仅在两个既有数值表 region 上追加滚动类 |
| `docs/review/b5-fe-管理端滚动-T1.md` | 实现者自检报告 |

逐项检查完整 diff 后，未发现业务操作流程、API 调用、接口类型、分页参数、mock、测试文件或测试断言改动；`package.json`、`pnpm-lock.yaml`、`docs/api` 和 `campus_frontend/tests` 均不在 diff 中。JSX 变化属于表现层类名及无障碍属性，不是业务逻辑变化。

`git diff --check 7ed41409..9b1b106` 为 exit 0。

## 2. 共用高度口径：通过（1280×800 正常态）

### 2.1 实际 DOM 与样式依据

分类页的滚动类加在 antd 真正的 `.ant-table-content` 节点，而非另包一层容器（`campus_frontend/src/pages/admin/CategoryManagePage.tsx:20-27`）。该页使用 `pagination={false}`，因此 188 项会全部进入这一内部滚动节点（`campus_frontend/src/pages/admin/CategoryManagePage.tsx:71`）。

共用规则为 `max-height: calc(100svh - 20rem); overflow: auto`（`campus_frontend/src/pages/admin/admin.css:27-30`）。根字号为 16px，正文行高 1.5，h1 为 30px/1.25，间距令牌与 44px 控件高度见 `campus_frontend/src/styles/tokens.css:51-75`、`campus_frontend/src/styles/tokens.css:95`。

1280px 宽时，侧栏宽 224px，main 因 ≥1024px 媒体查询使用左右各 32px padding（`campus_frontend/src/layouts/AdminLayout.css:117-125`），故分类说明可用宽度为：

```text
1280 - 224 - 32×2 = 992px
```

说明文字实际为 57 个 Unicode 码点；即使保守地全部按 16px 全角宽度计算也只有 912px，小于 992px，正常态可按一行计算。

### 2.2 高度复算

| 表格外项目 | 计算 | 高度 |
| --- | --- | ---: |
| 管理端顶栏 | `min-height: 3.5rem`，边框盒 | 56px |
| main 上下 padding | `32×2` | 64px |
| 分类页标题 header | h1 `30×1.25 + 12`，高于 44px 按钮 | 49.5px |
| 说明段 | `16×1.5 + 12` 下外边距 | 36px |
| section 两个 grid gap | `16×2` | 32px |
| **表格外合计** | `56+64+49.5+36+32` | **237.5px** |

因此，在题目指定的 1280×800 下：

```text
滚动区上限 = 800 - 20×16 = 480px
表格外实际占用 = 237.5px ≤ 320px
320px 预留余量 = 320 - 237.5 = 82.5px
正常态内容总高 = 237.5 + 480 = 717.5px
```

外层 frame 的 `min-height:100svh` 将正常态文档补至 800px（`campus_frontend/src/layouts/AdminLayout.css:5-8`），不会由该滚动区把分类页正常态撑破视口。480px 也不是只剩一两行的过小高度。

**结论：20rem 不是脱离本页 CSS 的拍脑袋值；对本次 1280×800 分类页正常态有足够且可复算的余量。** 但它是统一预留值，不保证学校、统计等结构不同页面整页不高于一屏，也不覆盖低高度视口，见第 8 节。

上述为静态盒模型计算，不是浏览器测量。错误 Alert、重试按钮、文字换行等异常状态会增加表格外高度，此时允许页面自身纵向滚动，固定侧栏仍负责「返回前台」可达性。

## 3. sticky 表头、双轴滚动与 region：通过（静态）

### 3.1 表头与双轴滚动

- antd 与原生数值表头均命中 `position:sticky; top:0; z-index:2`（`campus_frontend/src/pages/admin/admin.css:33-39`）。
- `background-color:var(--color-surface)` 是不透明令牌：亮色为 `#ffffff`，暗色为 `#1a1d26`，均非透明或半透明（`campus_frontend/src/styles/tokens.css:26`、`campus_frontend/src/styles/tokens.css:112`）。从样式上可避免滚动时数据文字透出叠字。
- `overflow:auto` 同时允许 x/y 两轴；`max-height` 只限高，不设新宽度，也未改 antd `scroll={{x:true}}` 或原生表格宽度。既有横向滚动与新增纵向滚动可共存，宽表不会因本轮规则被强制压缩。
- 统计原生表仍有 `width:100%`、单元格 padding 和边框（`campus_frontend/src/pages/admin/StatsPage.css:3-5`）；本轮没有覆盖这些宽度规则。

### 3.2 region、名称与键盘焦点

| 区域 | role / aria-label / tabIndex | 是否重复嵌套或丢失 |
| --- | --- | --- |
| 分类表 | 同一 `.ant-table-content` 上设置三项（`CategoryManagePage.tsx:20-27`） | 否；未新增外层 region |
| 学校导入失败表 | 同一 `.ant-table-content` 上设置三项（`SchoolManagePage.tsx:29-36`） | 否；未新增外层 region |
| 学校卡片列表 | 原列表 `div` 同时新增三项（`SchoolManagePage.tsx:112`） | 否；与导入结果区域为兄弟结构，不是父子嵌套 |
| 统计两个数值表 | 复用原 region，保留原三项，仅追加类（`StatsPage.tsx:64-70`） | 否 |

所有新增滚动区仍可键盘聚焦，共用 focus-visible 规则将焦点环 offset 收进盒内（`campus_frontend/src/pages/admin/admin.css:41-44`）。原 aria-label 多只写“可横向滚动”，未补充“纵向”，但名称仍存在、可辨识，不属于本轮要求中的丢失或重复。

以上能证明选择器、DOM 归属和颜色令牌正确；实际 sticky 绘制、叠层和宽表观感仍需浏览器验收。

## 4. 桌面与窄屏侧栏：通过（常规桌面）

桌面规则直接加在 frame 的 flex 子项 `aside.admin-layout__sidebar` 上（`campus_frontend/src/layouts/AdminLayout.tsx:18-43`、`campus_frontend/src/layouts/AdminLayout.css:107-115`）：

```css
position: sticky;
top: 0;
align-self: flex-start;
height: 100svh;
overflow-y: auto;
```

`height:100svh` 使侧栏受视口高度约束，`overflow-y:auto` 使侧栏自身超长内容仍可滚动到达，不是把溢出内容裁成不可达。1280×800 下 footer 高 `12×2 + 44 + 1 = 69px`，链接位于视口 y=743–787px，首屏完整可见；主内容变长不会把它继续推向文档底部。

桌面规则仅存在于 `@media (min-width:768px)`。<768px 时这些声明不匹配，侧栏回到初始 `position:static`、`height:auto`、`overflow:visible`；既有窄屏规则将 frame 改为纵列、导航改为横排，并继续隐藏 footer（`campus_frontend/src/layouts/AdminLayout.css:128-147`）。因此窄屏没有继承桌面 sticky/定高的问题。

「始终可见」需限定：正常桌面及本题 800px 高度下成立；极矮视口中侧栏内容高于视口时，footer 需要通过侧栏自身滚动到达，不能声称无条件固定在首屏。窄屏 footer 隐藏是既有行为，本轮未改变。

## 5. 四个分页页面不追加滚动区：通过

不是依据 T1 报告，而是逐页核对了请求参数、数据源和分页 UI：

| 页面 | 服务端请求 | 前端分页 UI | 判定 |
| --- | --- | --- | --- |
| UserManagePage | `page_size:20`（`UserManagePage.tsx:33`） | `pageSize:20`、`showSizeChanger:false`（`UserManagePage.tsx:53`） | 每页请求并展示最多 20 个表格项 |
| ProductDisposePage | `page_size:20`（`ProductDisposePage.tsx:37`） | `pageSize:20`、`showSizeChanger:false`（`ProductDisposePage.tsx:68`） | 每页请求并展示最多 20 个表格项 |
| AdminLogPage | `page_size:20`（`AdminLogPage.tsx:24`） | `pageSize:20`、`showSizeChanger:false`（`AdminLogPage.tsx:36`） | 每页请求并展示最多 20 个表格项 |
| CertificationQueuePage | `page_size:20`（`CertificationQueuePage.tsx:18`） | `pageSize:20`、`showSizeChanger:false`（`CertificationQueuePage.tsx:49`） | 每页最多 20 个申请卡片，不是字面上的 20 个表格行 |

四个页面均无用户修改 page size 的入口，也未在本轮 diff 中被改动。它们属于有界 20 项分页，不是分类页那种 188 项一次性渲染；不额外嵌套纵向滚动区是正当的最小改动。20 个商品行或认证卡片仍可能让文档超过一屏，但桌面固定侧栏已解决「返回前台」随主内容移走的问题。

此判定依据前端固定请求与渲染逻辑；服务端是否始终遵守 page size 不属于本次前端静态审查实测范围。

## 6. 独立复跑：全部通过，与 T1 的目标提交结果一致

所有测试均从 `campus_frontend` 目录以 `env -u NODE_OPTIONS node tests/<f>.mjs` 运行：

| 检查 | 实测结果 | 与 T1 对照 |
| --- | --- | --- |
| `b5-order-checkout.mjs` | exit 0 | 一致 |
| `b5-chat-capability.mjs` | exit 0；含既有两条 `mock connection not registered` 日志 | 一致 |
| `b5-order-privacy.mjs` | exit 0 | 一致 |
| `b5-error-mapping.mjs` | exit 0 | 一致 |
| `b5-text-roundtrip.mjs` | exit 0 | 一致 |
| `b5-mock-contract.mjs` | exit 0 | 一致 |
| `node_modules/.bin/tsc -b` | exit 0，零输出 | 一致 |
| `node_modules/.bin/oxlint src` | exit 0；0 warnings / 0 errors；102 files / 116 rules | 一致 |
| `git diff --check 7ed41409..9b1b106` | exit 0 | 一致 |

复跑后、写入本报告前 `git status --short` 无输出，说明上述检查未留下受 Git 跟踪的工作区变化。

受“禁止切分支/reset/clean/stash”的纪律约束，本次没有签出父提交重新执行六测试；因此独立确认的是目标提交上的结果及其与 T1“改动后”记录一致，T1 所称“改动前一致”未由本审查独立复现。

## 7. 测试覆盖必答：本轮改动没有被这些测试直接覆盖

六个测试没有引用 `admin-scroll-region`、`AdminLayout`、`CategoryManagePage`、`SchoolManagePage`、`StatsPage`、`admin.css`、sticky 或 100svh；它们覆盖订单、聊天、隐私、错误映射、文本与 mock 契约。`tsc` 和 `oxlint` 只做类型/静态代码检查，不计算 CSS 布局。

**“全绿”能证明：** 在目标提交上，这六组既有测试所覆盖的流程未出现测试可观察的回归，且 TypeScript 构建检查与 oxlint 通过。

**“全绿”不能证明：** 188 分类时滚动区实际出现且高度合适、表头 sticky 不叠字、横纵滚动条可同时使用、焦点环不被裁切、侧栏在 767/768px 或各浏览器表现正确、真实后端每页必为 20 项，也不能概括证明全部 JS/TS“零回归”。

因此 T1 第 122 行“全绿只证明本轮 JS/TS 零回归”的措辞仍偏强，应收窄为“六项既有测试及静态检查通过”；T1 第 124 行承认未做浏览器视觉验收是必要的边界声明。

## 8. 发现、建议与残余风险

### 阻断项（0）

无。针对用户报告的 1280×800、188 分类场景，代码范围、滚动节点、正常态高度预算和桌面侧栏可达性均未发现阻断合并的问题。

### 建议项（3，均非本轮阻断）

1. **低高度视口另做适配验证。** 当前统一公式在 375px 高视口只剩 `375-320=55px` 表格上限，320px 时为 0；手机横屏或极矮桌面虽仍可外页滚动，但内部表格可用性很差，后续宜采用有可用下限的响应式策略并实测。
2. **补一条管理端浏览器级回归。** 至少覆盖 1280×800 的 188 分类纵滚、sticky 表头、宽表横滚、footer 位置及 767/768px 临界宽度；现有六测试与 jsdom 无法防止这些 CSS 回归。
3. **收窄 T1 的全绿结论。** 将“证明本轮 JS/TS 零回归”改为“指定既有测试与静态检查通过”，避免把未覆盖的管理端布局也包括进保证范围。

### 残余风险

- 未运行真实浏览器，未实际观察滚动条、sticky 绘制、暗色模式叠层、焦点环、字体换行或浏览器兼容性；第 2–4 节为代码与盒模型静态审查。
- 学校页批量导入 Card、学校列表和导入结果可形成页面滚动加独立区域滚动；统计页指标卡、图表与展开数值表也仍可能使整页高于一屏。这是保留正常内容并依靠固定侧栏的设计，不应误写成“所有页面整页 ≤800px”。
- 极矮视口的表格高度与 footer 首屏可见性有上述限制；窄屏 footer 仍按既有规则隐藏。
- 分页页“最多 20 项”核实的是前端请求及 UI 约束，没有进行真实后端响应验收。

## 9. 边界声明

本审查未修改任何业务代码、测试、断言、接口、分页、mock、package/lock 或 `node_modules` 符号链接；未安装/升级依赖，未执行 reset/clean/stash/切分支，未写其他工作树。唯一新增交付物为本 R1 报告，并按要求单独提交。

## 10. R2 返工复审（仅审 `ce226d50`）

- 对象：`ce226d50fbb42a73c29ac2ba1875575dc85d243`，父提交 `ef42a3920dd65cd5f71ddc618914643b06c6e5b1`，分支 `fix/fe/b5-admin-scroll`。
- 背景：用户浏览器实测上一轮实现「分类表只显示前 11 行、下面被裁掉、无纵向滚动条」，因此 R1 第 2–4 节关于「把滚动类加在 `.ant-table-content`」的静态结论就本问题作废；T1 第 5 节取代其旧描述。
- 复审范围：`ef42a392..ce226d50` 共 5 个文件，其中前端代码 4 个、T1 报告 1 个；`StatsPage.tsx`、`AdminLayout.css`、四个分页页面、测试、mock、依赖清单、锁文件和 `node_modules` 符号链接均不在 diff 中。
- **总结：代码级复审通过，建议并入 int5；R2 阻断 0 条，建议 2 条。** 仍须把用户浏览器复测作为最终关闭条件，不能用 jsdom 或六测试全绿替代。

### 10.1 七项逐项判定

| 必查 | 判定 | 依据 |
| --- | --- | --- |
| 1. 根因 | **属实** | 实际安装链为 `antd@6.6.6` → `@rc-component/table@1.11.1`（经 `.worktree/int5/campus_frontend/node_modules/.pnpm` 解析）。`es/Table.js:141,158,221-222` 定义 `fixHeader=scroll && validateValue(scroll.y)`、`horizonScroll=scroll && validateValue(mergedScrollX) || Boolean(expandableConfig.fixed)`；`es/Table.js:243-267` 在 `horizonScroll && !fixHeader` 时生成 `scrollXStyle={overflowX:'auto'}` 与 `scrollYStyle={overflowY:'hidden'}`；`es/Table.js:479,550-560` 在 unique-table 分支把二者展开为 `.ant-table-content` 的 React 内联 `style`。`validateValue` 只判断非 null/undefined（`es/utils/valueUtil.js:25-27`），故旧 `scroll={{x:true}}` 且无 `scroll.y`、无 fixed/sticky 列时必然命中。返工后 `CategoryManagePage.tsx:60` 与 `SchoolManagePage.tsx:105` 均不再传 `scroll`，`horizonScroll` 为假，独立 DOM 复跑也得到 `.ant-table-content hasInlineOverflow=false`。 |
| 2. DOM 证据 | **可信，且有明确边界** | T1 第 5.4 节输出不是手写常量：临时脚本 `/tmp/b5-scroll-dom-check.mjs`（SHA-256 `8b8c2346414d32c7a75a79109faf8fcbc7df59a4797ebd69eac648b09573d06c`）用 Vite `build({ssr:entry,outDir:temp,cacheDir:temp})` 构建真实 `CategoryManagePage` 并用 jsdom `createRoot/act` 挂载，API 桩返回 188 行；脚本注入当前 `tokens.css`、`admin.css` 与三个页面 CSS，通过 `getComputedStyle` 得到外层 `overflow-y=auto`、内层无内联 overflow、sticky 与祖先 overflow 链。脚本仅位于 `/tmp`，临时构建目录在 `finally` 删除，不在提交 diff 中，复跑后 `git status --short` 仍干净。`clientHeight=480` 是直接写入 `HTMLElement.prototype.clientHeight` getter 的桩值，`scrollHeight=7576` 由 `56 + 188×40` 的桩公式得出；T1 第 165、187–188、203 行及脚本第 47–62 行均如实标为「jsdom 布局桩」，因此 `scrollHeight>clientHeight` 只能证明判据在桩条件下成立，不能当作浏览器实测高度。 |
| 3. 结构正确性 | **通过（静态/CSSOM；375px 未浏览器实测）** | 分类外层 div 具备 `role="region"`、`aria-label="分类表格，可纵向与横向滚动"`、`tabIndex={0}`（`CategoryManagePage.tsx:60`），没有重复嵌套 region。375px 时 `<768` 侧栏为横排、main 内容宽约 `375-32=343px`；外层 region 受 `max-width:100%`、`overflow-x:auto` 约束，且其 `overflow` 非 `visible` 使 grid item 自动最小宽度为 0；`.admin-layout__content{min-width:0}`、`.admin-layout__main{width:100%}`、`.category-manage{min-width:0}` 进一步阻止向祖先传递 768px 最小宽度（`CategoryManagePage.css:1,5`）。因此 `min-width:48rem=768px` 的 `<table>` 应由外层 region 内部横向滚动，而不是把整页撑宽。T1 的祖先链从 `th` 到外层 div 全部为 `overflow-x/y=visible`，无中间 scrolling ancestor，sticky `top:0` 的相对滚动容器就是外层 div。 |
| 4. 连带改动 | **通过** | 学校导入失败表改为外层 `admin-scroll-region` div，保留 `role=region`、`aria-label="学校导入结果表格，可横向滚动"` 与 `tabIndex=0`，并删除 `scroll={{x:true}}` 和内部节点 hack（`SchoolManagePage.tsx:105`）；外层 `overflow-x:auto` 保留横向滚动能力，但不强制 min-width，何时出现横滚由两列表格内容决定；学校卡片列表仍是独立 region（`SchoolManagePage.tsx:107`）。可访问名未丢失，但仍只写「可横向滚动」、未提纵向，属于措辞保守而非功能缺失。StatsPage 两个原生数值表本来就是外层 region，无 antd 内部 scroller，T1 的等价节点 CSSOM 为 `auto/auto`，未改正当；四个分页页仍固定 `page_size:20`/`pageSize:20`，且没有把 `.admin-scroll-region` 加到其 `.ant-table-content`，故 rc-table 的 `overflow-y:hidden` 内联没有配合 `max-height` 裁切 20 行，未改正当。 |
| 5. 优先级 | **通过** | `.admin-layout [role='region']` 权重 (0,2,0)，只设 `max-width:100%` 与 `overflow-x:auto`；新版 `.admin-layout [role='region'].admin-scroll-region` 权重 (0,3,0) 且位于其后，设 `overflow:auto; overflow-x:auto; overflow-y:auto`（`admin.css:19-32`）。`StatsPage.css:3` 的 `.admin-stats__table{overflow-x:auto}` 仅 (0,1,0)，虽按组件加载顺序可能后到，也不能覆盖；全量 CSS 搜索没有别的规则对匹配元素设置 `overflow-y`。独立 DOM 脚本中外层无 `style` 属性，computed `overflow-x/y` 均为 `auto`，学校列表与统计等价 region 也为 `auto/auto`，因此显式 `overflow-y:auto` 未被覆盖。 |
| 6. 复跑与范围 | **通过** | 六项 `env -u NODE_OPTIONS node tests/<f>.mjs` 均 exit 0；`tsc -b` exit 0；`oxlint src` exit 0（0 warnings/0 errors，102 files/116 rules）；`git diff --check ef42a392..ce226d50` exit 0。`ef42a392..ce226d50` 只涉及 `CategoryManagePage.css/.tsx`、`SchoolManagePage.tsx`、`admin.css` 与 T1 报告，无断言、测试、mock、API、依赖清单、lock 或符号链接改动；复跑后工作树保持干净。 |
| 7. 证据强弱 | **明显强于 R1 的「测试全绿」，仍不等价于浏览器验收** | R1 的六测试、tsc、oxlint 完全不加载这些管理端 CSS/DOM；返工证据则真实构建并挂载 `CategoryManagePage`、渲染 antd Table、对照旧 `scroll.x` 结构的内联样式、用 CSSOM 计算两轴 `overflow`、检查 188 行与 sticky 祖先链，并直接定位并消除了上一轮的具体冲突。它仍缺少 jsdom 不具备的真实布局、滚动条、鼠标/滚轮/键盘交互、sticky 绘制、焦点环、字体换行、暗色叠层、375px 宽与 375px 高视口，以及浏览器兼容性；`scrollHeight>clientHeight` 是布局桩，因此不能证明「滚轮真的能滚到底」。 |

### 10.2 独立复跑记录

- `env -u NODE_OPTIONS B5_EXPECT_FIX=1 node /tmp/b5-scroll-dom-check.mjs`：exit 0；输出与 T1 第 5.4 节逐行一致，包含旧结构内联 `overflow-x:auto; overflow-y:hidden`、新结构 `hasInlineOverflow=false`、外层 `overflow-x/y=auto`、`position=sticky top=0px`、188 行、全 `visible` 的中间祖先链，以及 `判据断言=PASS`。
- `b5-order-checkout`、`b5-chat-capability`、`b5-order-privacy`、`b5-error-mapping`、`b5-text-roundtrip`、`b5-mock-contract`：均 exit 0；聊天测试仍输出既有两条 `mock connection not registered` 日志，与 T1 第 5.5 节一致。
- `node_modules/.bin/tsc -b`：exit 0；`node_modules/.bin/oxlint src`：`Found 0 warnings and 0 errors`，102 files / 116 rules。
- 独立复跑后 `git status --short` 无输出；临时 DOM 脚本与临时 Vite 构建目录均未进入工作树或提交。

### 10.3 R2 发现与残余风险

**阻断项：0。** 本轮正确识别了上一轮浏览器失败的根因，把滚动容器移到 antd 内部 scroller 之外，避免继续用类规则与内联 `overflow-y:hidden` 对抗，并且在真实组件渲染的 DOM/CSSOM 层面验证了关键不变量；未发现本轮代码层面的新阻断。

**建议项：2。**

1. **必须完成用户浏览器复测后再关闭问题。** 重点复测 1280×800 下 188 分类能滚轮/拖动纵向滚动、sticky 表头不叠字、宽表横滚、学校导入结果与统计 details，以及 767/768px 和 375px 窄屏；上一轮正是静态通过而浏览器失败，本轮 jsdom 仍没有布局引擎。
2. **把 DOM/CSSOM 断言与窄屏/低高度布局纳入长期回归。** `/tmp` 脚本目前未提交，建议后续整理为仓库内自动检查或浏览器 E2E；375px 的「内部横滚而非整页横滚」和 R1 第 8 节提出的低高度视口（如 375px 高时滚动区仅 55px）仍只有静态推导，没有真实布局测量。

**其他残余风险：** 学校导入结果的可访问名仍只描述横向滚动；`scrollHeight/clientHeight` 是桩而非浏览器尺寸；SchoolManagePage 与 StatsPage 的 DOM 证据为「等价节点」而非完整页面挂载；四个分页页仍依赖后端每页返回不超过 20 项；R1 的学校/统计整页可高于一屏、极矮桌面侧栏需内部滚动等边界继续有效。

### 10.4 边界声明

R2 只复审 `ce226d50` 这一笔返工，未修改任何业务代码、测试、断言、接口、分页、mock、package/lock 或 `node_modules` 符号链接；未安装/升级依赖，未执行 reset/clean/stash/切分支，未写其他工作树；唯一新增内容为追加到本文件的 R2 报告并单独提交。是否并入 int5 的结论是代码级建议，最终观感与可操作性以用户浏览器验收为准。
