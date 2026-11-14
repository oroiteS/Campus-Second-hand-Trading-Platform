# b5 走查第五轮 · 学校管理增加本地搜索 · 独立审查报告（R1）

## 0. 基本信息

| 项 | 值 |
| --- | --- |
| 本轮角色 | 第五轮**独立审查员**（全新实例，未参与实现）；只审不修业务代码，仅新增本报告 |
| 审查对象 | 工作树 `.worktree/b5fe-school-search`；分支 `fix/fe/b5-admin-school-search`；提交 `c93e339d2e750e5e56391f14826848b4f5302af9`（父 `3d264b16` = `integration/b5-admin`） |
| 自检报告 | `docs/review/b5-fe-学校管理搜索-T1.md` |
| 需求来源（原话） | 「学校管理加一个搜索功能？不然根本找不到学校在哪。」——int5 库 3231 所学校，学校管理页为卡片网格，原本无任何搜索/筛选控件 |
| 契约冻结（第一原则） | `docs/api/openapi.yaml:5406` `GET /admin/schools`：「无业务 query；全量含停用及校区，不分页」→ 搜索只能是前端本地过滤，不得改接口/契约/后端/mock/分页/静默截断 |
| 纪律核对 | `campus_frontend/node_modules` 为符号链接；审查全程未安装/升级、未改 package/lock/符号链接、未 reset/clean/stash/切分支、未写其它工作树；测试统一 `env -u NODE_OPTIONS node tests/<f>.mjs`；六测试基线日志 `/tmp/b5-search-base-*.log` |
| 结论 | **0 阻断 / 2 建议**（2 条均为文档自洽，不影响功能、不阻断）；**建议并入 int5**（见第 13 节） |

## 1. 结论摘要

- **阻断 0 条**：契约冻结、`listSchools()` 签名、后端/mock/依赖全部零改动；过滤正确性、搜索框层级、计数同步、行为零回归、测试真实有效性、DOM 探针、S-4/S-5 尾巴均经独立实证通过；六测试 / 新增测试 / `tsc -b` / `oxlint src` / `git diff --check` 独立复跑全绿。
- **建议 2 条**（均为文档自洽，不影响功能、不阻断）：
  - **S-1**：T1 报告 `:44` 称「工作树变动文件仅 7 个（5 改 + 2 新增）」，与 `git show --stat c93e339` 的 **8 个文件（5 改 + 3 新增，含 T1 报告自身）** 不符，建议统一口径（注明「不含本报告自身」或改为 8 个）。
  - **S-2**：`b5-fe-走查修复2-T1.md` 6.1 历史清单 S-3 行仍记「`title` 与 `aria-label` 共用同一 `imageLinkLabel`」，与第五轮 S-5（`title` 改短为「在新标签打开」）后状态不一致（同行 S-1 已补 S-4 注记而 S-3 未补 S-5 注记），建议补一句避免读者误读。

## 2. 第 1 项：范围与契约 —— 通过

实证：

- `git show --stat c93e339`：`8 files changed, 391 insertions(+), 21 deletions(-)`；`git diff --name-status 3d264b16 c93e339` 同名 8 个文件，全部为前端页面/组件/CSS/纯函数/测试/文档：`ChatBubble.tsx`(M)、`SchoolManagePage.css`(M)、`SchoolManagePage.tsx`(M)、`StatsPage.tsx`(M)、`schoolFilter.ts`(A)、`tests/b5-admin-school-search.mjs`(A)、`b5-fe-学校管理搜索-T1.md`(A)、`b5-fe-走查修复2-T1.md`(M)。
- 逐项 `git diff 3d264b16 c93e339 -- <path>` 行数：`docs/api/openapi.yaml`=0、`campus_frontend/src/api/admin.ts`=0、`campus_frontend/src/api/mock/admin.ts`=0、`campus_backend`=0、`campus_frontend/package.json`=0、`campus_frontend/pnpm-lock.yaml`=0、`campus_frontend/node_modules`=0。
- `readlink campus_frontend/node_modules` → `/Users/syn/my/projects/Campus-Second-hand-Trading-Platform/.worktree/int5/campus_frontend/node_modules`（符号链接未改、仍指向 int5）。
- `openapi.yaml:5406-5416` 原文：「无业务 query；全量含停用及校区，不分页；排序按学校名、校区名升序（候选）」。
- `campus_frontend/src/api/admin.ts:35-37` `listSchools(): Promise<S['SchoolManageItem'][]>` = **无参**、`http.get('/admin/schools')` **无 params**、返回**数组**而非 `Page`（对比 `listCertifications`/`listAdminUsers`/`listAdminProducts` 才带 `Query<...>` + `Page<T>`）。无 query、无分页。
- `campus_frontend/src/api/mock/admin.ts:256-259` `listSchools()` = `requireAdmin(); return MOCK_SCHOOLS.map(schoolItem)`，全量数组、无分页、无截断。

判定：契约冻结第一原则完全遵守；未改接口/契约/后端/mock/依赖/分页，未静默截断。

## 3. 第 2 项：过滤正确性 —— 通过

`schoolFilter.ts:17-30`：`q = keyword.trim().toLowerCase()`；`q === ''` 原样 `return schools`（空/纯空白返回全量且保序、零拷贝）；否则 `schools.filter(...)`：`school.name`（`typeof === 'string'` 防御）或 `campuses[].name` 任一命中即保留；`Array.isArray(campuses)` + `campus == null || typeof campus !== 'object'` + `typeof name === 'string'` 三重防御。组件调用 `SchoolManagePage.tsx:34` `useMemo(() => filterSchools(schools, keyword), [schools, keyword])`，依赖齐全。

| 口径 | 判定 | 实证 |
| --- | --- | --- |
| 空/空白关键词全量且保序 | ✓ | `:19` 返回原数组引用；测试 `:41` `strictEqual(filterSchools(schools,''), schools)`、`:42-43` `[1..5]` 保序 |
| 校名大小写/空格/部分匹配 | ✓ | `toLowerCase` + `includes`；测试 `:46-50` `int5a`→`[1]`、`INT5`→`[1,2]`、`INT5B`→`[2]`、`'  清华  '`→`[3]`、`大学`→`[1,2,3,5]` |
| **校区名匹配（用户主诉路径）** | ✓ | 测试 `:53-56` `紫金港`→`[2]`、`yuquan`→`[4]`、`燕园`→`[5]`（停用学校）、`深圳`→`[3]`（校名不含仅校区含）；DOM 探针输入「紫金港」卡片 5→1 复核 |
| `campuses` 缺失/null/元素缺 name 防御 | ✓ | 测试 `:78-84` 畸形数据不崩、`大学`→`[90,91,92]`、`有效校区`→`[92]` |
| 不误把 `status`/`multi_campus` 当匹配字段 | ✓ | 只匹配 `name`/`campuses[].name`；搜「停用」「enabled」「disabled」不会误命中 |
| 不改原数组 / 不丢字段 | ✓ | `filter` 返回新数组、元素为原对象引用；测试 `:65-75` `strictEqual(campusHit[0], schools[1])`、`Object.keys`=`[campuses,id,multi_campus,name,status]`、`JSON.stringify` 前后一致、无重复、保后端原序 |
| 不静默截断 3231 条 | ✓ | 无 `slice`/`limit`/分页；空关键词原样全量（3231 所全可达），非空全量 `filter` 不过滤条数、不额外排序 |

判定：过滤逻辑正确，校区名关键路径生效。

## 4. 第 3 项：搜索框层级与计数同步 —— 通过（结构可证，浏览器观感属边界）

- **层级**：`SchoolManagePage.tsx:110-114` 中 `.school-manage__search`（`Input` + 计数 `<p>`）是 `.school-manage__list.admin-scroll-region` 的**兄弟节点且在其之前**，同为 `.school-manage` grid 行；列表 `admin-scroll-region`（`admin.css` `max-height` + `overflow:auto`）是纵向滚动容器。DOM 探针独立复跑实证：`closest('.admin-scroll-region') === null` = **true**、`list.contains(searchBar)` = false、`compareDocumentPosition` FOLLOWING = true、`搜索栏 overflow=visible`、`列表 overflow-y=auto`。列表内部滚动不带走搜索栏。
- **计数同步**：`:112` `共 {schools.length} 所学校，匹配 {visibleSchools.length} 所` 与 `:114` 渲染源 `visibleSchools.map` **同源**；`:34` `useMemo` 同步计算，**未用 `useDeferredValue`/`startTransition`**，受控 `value={keyword}` 与列表/计数在同一 render 快照，无「输入已变、列表还是旧值」错配。探针实证 5→1→0→5 全程 `共 5 所学校，匹配 5/1/0/5 所` 与卡片数一致。
- **空态与清空**：`:114` `visibleSchools.length === 0` → 「没有匹配的学校，试试其他关键词」+「清空关键词」按钮（`setKeyword('')`）；`Input allowClear` 的 × 亦触发 `onChange('')`。探针实证点击清空后卡片 5→5、计数回 5；`allowClear` 容器 `.ant-input-affix-wrapper` 存在、`aria-label="搜索学校名称或校区名称"` 存在。
- **焦点轮廓**：`SchoolManagePage.css:6` `.school-manage input:focus-visible { outline: var(--focus-outline) }`；搜索栏自身 `overflow=visible` 且不在滚动盒内，故**列表的 `overflow:auto` 不会裁它**。但 jsdom 不计算 `:focus-visible` 伪类（探针 `VirtualConsole` 过滤了 `getComputedStyle() ... with pseudo-elements`），antd affix-wrapper 内部布局亦非 jsdom 所能证明，焦点轮廓是否真的不被裁属浏览器视觉验收边界（第 12 节）。

判定：层级与计数同步通过；焦点轮廓视觉属未验收边界，如实声明。

## 5. 第 4 项：行为零回归 —— 通过（含显示态说明）

`git diff 3d264b16 c93e339 -- SchoolManagePage.tsx` 仅 6 处命中：`:1` 加 `useMemo` import、`:9` 引入 `filterSchools`、`:25` 新增 `keyword` state、`:34` 新增 `visibleSchools` useMemo、`:110-113` 新增搜索栏、`:114` 列表渲染源 `schools.map`→`visibleSchools.map` + 空态分支。`load()` / `useEffect` / `begin` / `showError` / `save` / `toggle` / `upload` / `Modal` / `Form` / `Form.List` / `merging` / `Switch` / 导入 Card / header / 重试按钮**一字未改**（父版本 `git show 3d264b16:...` 全文逐行核对）。`toggle(s,v)` / `begin(s)` 仍接收原 `School` 对象引用（`filter` 元素为原引用）。启停 Switch、批量导入、编辑弹窗、新增学校逻辑均未触碰。

- **`load()` 重载后关键词保持**：`keyword` 为独立局部 state，`load()` 只 `setSchools(list)`，不触碰 `setKeyword`；重载后 `useMemo([schools, keyword])` 用新 `schools` + 原 `keyword` 重算，筛选态保持。
- **编辑某校后可能「看不见」刚改的学校（可接受显示态，写清）**：若当前关键词（如「紫金港」）下编辑该校并改名/改校区名使其不再含该关键词，`save()` 调 `updateSchool` + `await load()` 后 `schools` 已更新但 `keyword` 不变，`visibleSchools` 不再包含该校（极端时整页空态）。数据已成功保存，清空关键词即可见；业务行为无回归，仅是过滤显示态。T1 `:209` 亦声明未逐一模拟增删改后的重载路径。

判定：通过。

## 6. 第 5 项：新增测试真实有效 —— 通过

- **真实加载**：`tests/b5-admin-school-search.mjs` `:9` `import { build } from 'vite'`；`:19` entry `export { filterSchools } from "<root>/src/pages/admin/schoolFilter.ts"` 指向**真实** `schoolFilter.ts`；`:20-23` `build({ lib: { entry, formats:['es'], fileName:'schoolFilter' } })`；`:24` 动态 `import(pathToFileURL(temp/schoolFilter.js))` 加载真实编译产物。**非**把逻辑复制进测试。
- **断言覆盖**：8 组断言，覆盖空/空白、校名大小写/空格/部分匹配、校区名匹配、中文、无匹配、不改原数组/不丢字段、防御判空、双向变异负控（`:86-102` 内置 `nameOnlyFilter`/`campusOnlyFilter` 退化实现对照）。
- **独立 /tmp 篡改负控（本审查自做）**：在 `/tmp/b5fe-r1-neg2/` 复制原测试（`root` 固定为真实 campus_frontend，仅把 vite 入口指向 /tmp 改坏文件）、建 /tmp `node_modules` 符号链接（未触碰仓库的 `campus_frontend/node_modules` 符号链接）。两个改坏变体：
  - **A 删掉校区名匹配（只按校名）**：`A_exit=1`，`AssertionError` 于 `neg.mjs:53`「仅校区名可命中」，actual `[]` vs expected `[2]`。
  - **B 恒返回全量**：`B_exit=1`，`AssertionError` 于 `neg.mjs:46`，actual `[1,2,3,4,5]` vs expected `[1]`。
  - 两者均 `AssertionError`、无 `ERR_MODULE_NOT_FOUND`，证明测试加载的是被测真函数、断言能翻红且非恒真。临时副本已 `rm -rf` 删除并核实。
  - 如实记录：首次尝试把 `root` 也改为 /tmp 目录时 vite 未产出 `schoolFilter.js`（翻红原因是 `ERR_MODULE_NOT_FOUND`），**不算干净负控**，已改用「root 与真实测试一致、仅入口指向改坏文件」重做，不拿首次结果充数。
- **既有六测试断言文件零改动**：`git diff --name-status 3d264b16 c93e339 -- campus_frontend/tests/` 仅 `A b5-admin-school-search.mjs`；六个 `.mjs` 逐项 `diff_lines=0`。

判定：通过。

## 7. 第 6 项：DOM 探针可信度 —— 通过（已独立复现）

- `/tmp/b5-school-search-dom.mjs`（9938B，**未提交**：`git ls-files | grep school-search-dom` 为空、`git status --porcelain` 无）确为真实 vite `build.ssr` + `stub-list-schools` 插件把 `listSchools()` 替换为 5 所样例（`:83-87` 断言替换目标命中）+ jsdom + `React.act` 挂载真实 `SchoolManagePage.tsx`（`:69` entry 指向真实组件），非静态伪造输出。
- **独立复跑**：`env -u NODE_OPTIONS node /tmp/b5-school-search-dom.mjs`，`node_exit=0`；输出 `cmp -s /tmp/b5-school-search-dom.log /tmp/b5-r1-dom-rerun.log` → **`OLD==NEW (完全一致)`**。关键行核对：卡片 `5→1→0→5`、计数 `共 5 所学校，匹配 5/1/0/5 所` 同步、`closest('.admin-scroll-region')===null`=true、`allowClear` 容器存在、空态文案/清空按钮出现、点击清空恢复 5。

判定：已复现，可信；脚本在 /tmp、未提交。

## 8. 第 7 项：S-4/S-5 尾巴与 T1 口径 —— 通过

- **S-4 `StatsPage.tsx`** diff：仅删 `lineStroke`/`lineStrokeOpacity` 两行、更新注释；`labelFill/labelOpacity`、`tickStroke/tickOpacity`、`gridStroke/gridStrokeOpacity` 全部保留。**独立读安装版链路复核**（非照抄 T1）：实测 `.pnpm` 下 `@ant-design/charts@2.6.7` → `@antv/g2@5.4.8`、`@antv/component@2.1.12` 及 5 个链路文件均存在：
  - `g2/lib/theme/create.js:191-210`：`axis.line=false`（`:203`）、`lineStroke=colorBlack`（`:205`）、`lineStrokeOpacity=alpha45`（`:206`），`tickStroke/tickOpacity`、`gridStroke/gridStrokeOpacity` 同处**独立**定义。
  - `g2/lib/component/axis.js:343` `internalAxisStyle = { ...defaultStyle, ...style, ...userDefinitions }`（用户 `axisStyle` 并入但未设 `line:true`）；`:361-363` 组装 `finalAxisStyle` 强制 `line: true`（注释 `Always showLine, make title could align the end of axis`）并注入 `(!internalAxisStyle.line ? { lineOpacity: 0 } : null)`。
  - `g2/lib/component/utils.js:137-162` `adaptor`：`line`→`showLine`，其余 `lineStroke`/`lineStrokeOpacity`/`lineOpacity` **原样保留**传给 component。
  - `component/lib/ui/axis/axis.js:21` `ifShow(showLine, lineGroup, renderAxisLine)`；`guides/line.js:217-222` `subStyleProps(attr,'line')` 把 `line*` 应用到轴线 shape（`lineOpacity`→`opacity:0`）。
  - 结论：轴线 shape 被创建但整条 `opacity:0` 不可见 → `lineStroke`/`lineStrokeOpacity` 是死键；这些是独立键，删除**不影响** `tick*`/`grid*`/`label*` 样式。T1 措辞「被 `lineOpacity:0` 透明化遮蔽」比「不渲染 shape」更准确，结论一致。
- **S-5 `ChatBubble.tsx`** diff 仅 `:97` `title={imageLinkLabel}` → `title="在新标签打开"`；`:98` `aria-label={imageLinkLabel}` 不变（`:58` 完整名称「查看我/对方发送的图片原图（在新标签打开）」）；`:65` `alt={imageOpenable ? '' : imageAlt}` 装饰语义不变；`imageLinkLabel`/`imageOpenable`/`isNewTabOpenableUrl`/图片失败 fallback 未改。读屏完整可读名称由 `aria-label` 独自承担，避免 `title` 同文复读两遍。
- **T1「轴线→刻度」口径订正**：`b5-fe-走查修复2-T1.md` diff 显示 6.3 标题/根因/修法代码块/键名出处/层次/新增 S-4 复核段、对比度表 3 行、修复前对照、说明、边界声明均把「轴线/刻度」→「刻度」，残留「轴线」仅在 S-4 元描述与根因括号说明（解释为何不可见），不再把轴线当作可见结构线。订正到位（S-2 建议仅指 6.1 历史清单 S-3 行未同步注记，不影响本项判定）。

判定：通过。

## 9. 第 8 项：独立复跑 —— 全绿

| 项 | 命令 | 结果 |
| --- | --- | --- |
| 六测试 | `env -u NODE_OPTIONS node tests/<f>.mjs`（cwd = `campus_frontend`） | 6/6 `exit=0`；各与 `/tmp/b5-search-base-<f>.log`、`/tmp/b5-search-after-<f>.log` 用 `cmp -s` **逐字节一致** |
| 新增搜索测试 | `env -u NODE_OPTIONS node tests/b5-admin-school-search.mjs` | `exit=0`，输出与 T1 `:114-116` 一致 |
| TypeScript | `env -u NODE_OPTIONS node_modules/.bin/tsc -b` | `exit=0`，无输出 |
| Lint | `env -u NODE_OPTIONS node_modules/.bin/oxlint src` | `Found 0 warnings and 0 errors`，103 files / 116 rules，`exit=0` |
| 空白 | `git diff --check`（工作树）、`git diff --check 3d264b16 c93e339` | 均 `exit=0` |

复跑后 `git status --short --branch` 仅 `## fix/fe/b5-admin-school-search`、`status --porcelain --untracked-files=all` 为空（tsc -b 构建产物被忽略），工作树未被审查动作污染。

## 10. 第 9 项：本轮新增测试强在哪 / 仍不能证明什么

**强在哪（相对前几轮「jsdom 测试全绿但完全不覆盖 CSS」）：**

1. **测真代码且能翻红**：单测用 vite build 加载真实 `schoolFilter.ts` 编译产物（非把逻辑复制进测试），双向变异负控 + 本审查额外的 /tmp 篡改源负控（两个变体均 `AssertionError` 翻红）证明断言非恒真、测试有效；比「全绿」多了可验证的测试有效性证据。
2. **覆盖组件层级与 React 状态联动**：DOM 探针用真实 vite build + jsdom + `React.act` 挂载 `SchoolManagePage`，验证搜索栏在滚动区之外、`role="status"` 计数与卡片数 `5→1→0→5` 同步、空态/清空恢复全量——前几轮纯逻辑测试完全没碰 DOM 结构与状态更新。
3. **触及 CSSOM**：探针注入 `tokens.css`/`admin.css`/`SchoolManagePage.css` 后 `getComputedStyle`，实得搜索栏 `overflow=visible`、列表 `overflow-y=auto`，比「完全不覆盖 CSS」多一层样式属性证据（仍非布局/绘制）。
4. **对准需求**：校区名匹配（用户「找不到学校在哪」主诉路径）、空关键词不截断 3231 条、防御判空均有断言。

**仍不能证明什么：**

1. **浏览器观感**：jsdom 不计算布局/绘制，无法证明搜索框在视口的视觉常驻位置、深浅色主题下可读性与配色、375/320 窄屏不溢出、`focus-visible` 焦点轮廓是否被 antd affix-wrapper/滚动盒裁切、`flex-wrap` 换行效果。
2. **3231 张卡片真实性能**：全量 Card + 数千 Tag/Switch 的 DOM 渲染、每键 `filter` + 整页重渲染的耗时/内存/输入卡顿未压测；`useMemo` 只缓存过滤数组、不缓存渲染结果（契约冻结不允许分页/虚拟列表/截断，本轮未引入）。
3. **真实后端数据**：未在真实 3231 条数据上跑匹配，中文不分词 / `toLowerCase` / `trim` 口径的实际命中率未知；`status`、拼音、简称不参与匹配（口径约定）。
4. **读屏体验**：`role="status"` 的 `aria-live=polite` 每次击键礼貌播报是否嘈杂，未用真实读屏验证。
5. **常驻回归**：DOM 探针是 /tmp 临时脚本、未提交、不进 CI；单测本身不渲染组件，层级/计数/空态仅靠该临时探针一次复现，非持续断言。

## 11. 残余风险

- 编辑学校改名/改校区名后，若当前关键词不再匹配，重载后该校从列表「消失」（数据已保存，清空关键词即可见；可接受显示态）。
- 3231 张卡片全量渲染 + 逐键过滤的浏览器性能未压测（契约冻结不允许分页/截断）。
- 中文不分词、未在真实后端 3231 条数据上验证匹配样例。
- 浏览器视觉验收（搜索框视觉位置、深浅色、375/320 窄屏不溢出、焦点轮廓不被裁、读屏 `aria-live` 播报体验）待用户在真实浏览器确认。
- S-4 为静态源码链路复核，未看图表深浅色实际观感；删除死键不改变可见渲染（轴线本就 `opacity:0`）。
- `role="status"` 每次击键礼貌播报的实际读屏体验待确认。

## 12. 边界声明

本轮为**独立代码/测试审查 + Node/jsdom 复现**，**未做浏览器视觉验收**。未安装/升级依赖，未改任何源码/测试/契约/接口/mock/后端/`package.json`/`pnpm-lock.yaml`/符号链接，未 reset/clean/stash/切分支，未写其它工作树；除本报告外不新增任何仓库文件。DOM 探针与负控副本均在 `/tmp`、未提交，负控临时副本已删除。第 10 节「仍不能证明什么」与第 11 节残余风险均为本轮明确未覆盖面。

## 13. 交付与结论

- **0 阻断 / 2 建议**（S-1、S-2，均文档自洽、不影响功能）。
- **建议并入 int5**：主项实现正确、契约零改动、业务零回归、新增测试真实有效且独立负控可翻红、DOM 探针已独立复现、六测试/静态检查全绿；2 条建议不影响功能，可并入时顺手订正或留作后续文档整理。
- 本报告单独一个 commit：`review(b5-fe): 学校管理搜索独立审查——0 阻断/2 建议`。
- `git status` 干净后**释放 `b5fe-school-search` 写入 owner**。

## 14. R2 复审：S-1/S-2 文档订正（针对 `66b4073`）

| 项 | 值 |
| --- | --- |
| 复审对象 | 提交 `66b40739457482dc2aabf8062102099d69d1216a`（父 `26ad404`），`docs(review): 学校管理搜索报告口径订正（审查 S-1/S-2）` |
| 角色与范围 | 同一独立审查员之 R2 复审；**只复审这一笔文档订正，不重开 R1 的 9 项** |
| 改动面 | 仅两份 `.md`，各 1 行（`2 files changed, 2 insertions(+), 2 deletions(-)`） |
| 结论 | **通过：0 阻断 / 0 建议**；可以并入 int5 |

### 14.1 第 1 点 · T1 报告 `:44` 的 S-1 订正 —— 通过

- **口径与 `git show --stat c93e339` 一致**：该提交为 `8 files changed, 391 insertions(+), 21 deletions(-)`；`git diff --name-status` 逐项为 **5 改**（`ChatBubble.tsx`、`SchoolManagePage.css`、`SchoolManagePage.tsx`、`StatsPage.tsx`、`b5-fe-走查修复2-T1.md`）+ **3 新增**（`schoolFilter.ts`、`tests/b5-admin-school-search.mjs`、`b5-fe-学校管理搜索-T1.md`）= 8。订正后文字「共 **8 个文件**（`git show --stat` 实证：5 改 + 3 新增）」逐项吻合，旧口径「仅 7 个」已消除。
- **「提交前 7 个 / 提交后 8 个」解释清楚**：订正文字按时点区分为——「提交前」工作树快照（本报告尚未落盘）变动 7 个（5 改 + 2 新增：`schoolFilter.ts`、`b5-admin-school-search.mjs`）；「计入本报告自身后」提交 `c93e339` 为 8 个。分类加总「源码/测试/样式/上一轮报告订正 7 个 + 本报告 1 个 = 8 个」核对无误：源码 4（`ChatBubble.tsx` / `SchoolManagePage.tsx` / `StatsPage.tsx` / `schoolFilter.ts`）+ 样式 1（`SchoolManagePage.css`）+ 测试 1（`b5-admin-school-search.mjs`）+ 上一轮报告订正 1（`走查修复2-T1.md`）= 7，+ 本报告 = 8，无重复无遗漏。
- **无新自相矛盾**：全文 Grep「7 个 / 8 个 / 变动文件 / 5 改 / 2 新增 / 3 新增 / 共 8 / 仅 7」仅命中 `:44` 一处，无残留旧口径数字；第 3 节改动清单恰为提交前 7 行（不含报告自身），第 10 节 `:216`「一个 commit（含本报告）」与「提交后 8 个含本报告」自洽；`:32-42` 的「零改动核对」（冻结路径 diff=0）与「变动文件数」是两件事，订正未把两者数字混为一谈。
- 备注（**非阻断、非建议、不构成矛盾**）：「上述『零改动核对』是提交前的工作树快照」把「零改动核对」与「变动文件快照」两个概念并称，措辞略不精确；但数字、分类与结论均正确，不影响判定，不另立建议以免扩大复审范围。

### 14.2 第 2 点 · `走查修复2-T1.md` 6.1 的 S-3 行 —— 通过

- **只追加、历史结论原文未改写**：diff 显示原行 `| S-3 | ... | \`title\` 与 \`aria-label\` 共用同一 \`imageLinkLabel\`；链接内 \`img alt=""\` |` 仅在句末**追加**括号注记「（第五轮 S-5，`c93e339`：…）」，`:139` 历史原文一字未动；体例与同表 S-1 行「加注 S-4 复核」一致。历史结论记录 R1 当时状态、注记标明后续变更，时序清楚，不构成自相矛盾。
- **注记内容与实际源码逐条一致**（当前 HEAD `66b4073` 实读 + `git show c93e339 -- ChatBubble.tsx` 复核）：
  - `title` 改短为「在新标签打开」→ `ChatBubble.tsx:97` `title="在新标签打开"`；`c93e339` 的 diff 正是 `title={imageLinkLabel}` → `title="在新标签打开"`，改动确在该提交。
  - `aria-label` 继续独自承担完整可读名称 → `:98` `aria-label={imageLinkLabel}` 不变；`:58` `imageLinkLabel` 为「查看我/对方发送的图片原图（在新标签打开）」完整名称。
  - 对应 `ChatBubble.tsx:97-98` → 行号属实；`img alt=""` 装饰语义不变 → `:65` `alt={imageOpenable ? '' : imageAlt}` 未改。
  - 第 3 节 `:55` 的 S-5 处置描述与注记相互印证。

### 14.3 第 3 点 · 范围与「无需重跑六测试」—— 通过

- `git show --stat 66b4073`：仅两份 md（`b5-fe-学校管理搜索-T1.md`、`b5-fe-走查修复2-T1.md`），各 1 行；`git diff --name-status 26ad404 66b4073` 无其它文件。
- 冻结路径 `git diff 26ad404 66b4073 -- <p>` 全为 0：`campus_frontend/src`=0、`campus_frontend/tests`=0、`docs/api`=0、`campus_backend`=0、`package.json`=0、`pnpm-lock.yaml`=0、`node_modules`=0；`66b4073` 亦未动 `ChatBubble.tsx`。源码/测试/契约/依赖零改动。
- `git diff --check`（工作树）与 `git diff --check 26ad404 66b4073` 均 `exit=0`；`git status --short --branch` 仅分支行，干净。
- **「无需重跑六测试」判断成立**：本笔只改 `docs/review/` 下两份 md，`campus_frontend/src` 与 `campus_frontend/tests` diff=0；Grep `campus_frontend/tests` 无 `docs/review` / 两份 md / `.md` 引用，测试不读审查报告；代码零改动 → 六测试结果不可能变化，R1 第 9 节「六测试与 base 日志逐字节一致」的结论继续有效。

### 14.4 R2 结论与交付

- **0 阻断 / 0 建议**：S-1（数字口径）、S-2（S-3 行注记）两条建议均已正确订正，范围、空白、工作树状态均合规。
- **可以并入 int5**：本笔为纯文档订正、零代码/契约/依赖改动，且订正后口径与提交事实完全一致。
- 本 R2 追加节单独一个 commit：`review(b5-fe): R2 复审报告订正——通过（0 阻断）`；`git status` 干净后**释放 `b5fe-school-search` 写入 owner**。
