# b5 走查第五轮 · 学校管理增加本地搜索 · 前端自检报告（T1）

## 0. 基本信息

| 项 | 值 |
| --- | --- |
| 工作树 | `.worktree/b5fe-school-search`（独立工作树，交付后释放写入 owner） |
| 分支 | `fix/fe/b5-admin-school-search` |
| 基线 | `3d264b16`（= `integration/b5-admin`），开工前 `git status` 干净 |
| 本轮角色 | 第五轮前端 owner，只负责此工作树 |
| 用户需求（原话） | 「学校管理加一个搜索功能？不然根本找不到学校在哪。」 |
| 现场 | 学校管理页为卡片网格（每卡编辑按钮 / 多校区 / 启用状态 / 校区 Tag / 启停 Switch），页面无任何搜索/筛选控件；int5 库 3231 所学校，用户找不到目标学校 |
| 本 commit | `feat(admin): 学校管理增加本地搜索（校名/校区名）+ 过滤回归测试` |
| 测试命令口径 | 统一 `env -u NODE_OPTIONS node tests/<f>.mjs`（在 `campus_frontend/` 下） |
| 依赖 | `campus_frontend/node_modules` 为指向 int5 的符号链接；全程未安装/升级，未改 `package.json` / `pnpm-lock.yaml` / 符号链接 |

## 1. 结论摘要

在 `listSchools()` 一次性返回的全量数组上新增**前端本地过滤**：搜索框常驻在纵向滚动列表之外，按「学校名 或 任一校区名」大小写不敏感匹配，带计数 / 空态 / 清空操作。过滤逻辑抽成纯函数 `filterSchools` 并补真实回归测试（含双向变异负控），另用 vite build + jsdom 真实挂载 `SchoolManagePage` 打印 DOM 证据。契约文件、接口签名、mock、后端、数据库零改动。另清理 S-4 / S-5 两条小尾巴（单列第 8 节）。

## 2. 契约约束（本轮第一原则）如何遵守

冻结契约 `docs/api/openapi.yaml:5406` 的 `GET /admin/schools` 明确写：**「无业务 query；全量含停用及校区，不分页；排序按学校名、校区名升序（候选）」**。据此：

- 搜索**只做前端本地过滤**，在 `listSchools()` 一次性返回的全量数组上过滤（`schoolFilter.ts` + 组件 `useMemo`）。
- **未**给接口加 `keyword`/`q` 等任何 query；**未**改 `src/api/admin.ts` 的 `listSchools()` 签名（仍为无参、`http.get('/admin/schools')` 无 params）；**未**改 `src/api/mock/admin.ts` 的 `listSchools()` 返回；**未**改后端路由；**未**改 `docs/api/openapi.yaml` 或任何契约文件。
- **未**引入分页 / 虚拟列表；**未**静默截断或隐藏学校：关键词为空时 `filterSchools` 原样返回全量数组（3231 所全量仍可达），`Array.prototype.filter` 保序、**不额外排序**（排序保持后端原序）。
- 过滤只影响显示：`load()` / `createSchool` / `updateSchool` / `toggle` / `importSchools` / 编辑弹窗 / 启停 Switch 的业务行为一字未改（见第 4 节 diff 证据）；`keyword` 是组件局部 state，`load()` 重载不触碰它，筛选态在重载后保持（DOM 探针已验证清空/输入态与列表同步）。

**零改动验证证据**（开工后、交付前实跑）：

```
=== 契约/接口/依赖/后端 显式零改动核对（diff/untracked 均应为 0）===
docs/api/openapi.yaml: diff=0 untracked=0
campus_frontend/src/api/admin.ts: diff=0 untracked=0
campus_frontend/src/api/mock/admin.ts: diff=0 untracked=0
campus_frontend/package.json: diff=0 untracked=0
campus_frontend/pnpm-lock.yaml: diff=0 untracked=0
campus_backend: diff=0 untracked=0
=== node_modules 链接目标（应仍指向 int5）===
campus_frontend/node_modules -> /Users/syn/my/projects/Campus-Second-hand-Trading-Platform/.worktree/int5/campus_frontend/node_modules
```

上述「零改动核对」是**提交前**的工作树快照：当时变动 7 个文件（5 改 + 2 新增：`schoolFilter.ts`、`b5-admin-school-search.mjs`），本报告当时尚未落盘。计入本报告自身后，提交 `c93e339` 共 **8 个文件**（`git show --stat` 实证：5 改 + 3 新增）——即源码/测试/样式/上一轮报告订正 7 个 + 本报告 1 个 = 8 个；全部为前端页面/组件/CSS/纯函数/测试/文档，无契约、接口、mock、依赖、后端、数据库文件。

## 3. 改动清单（文件:行）

| 文件 | 行 | 改动 |
| --- | --- | --- |
| `campus_frontend/src/pages/admin/schoolFilter.ts` | 新增，`:17-30` | 纯函数 `filterSchools(schools, keyword)`：`:19` 空关键词原样返回；`:20-28` `filter` 校名/校区名匹配、`Array.isArray` 与 `campus.name` 防御式判空 |
| `campus_frontend/src/pages/admin/SchoolManagePage.tsx` | `:1` `:9` `:25` `:34` `:110-112` `:114` | `:1` 加 `useMemo`、`:9` 引入纯函数；`:25` `keyword` 局部 state；`:34` `useMemo` 缓存 `visibleSchools`；`:110-112` 常驻搜索栏（`Input allowClear` + `aria-label` + `role="status"` 计数）；`:114` 列表渲染源 `schools.map`→`visibleSchools.map` + 空态/清空按钮 |
| `campus_frontend/src/pages/admin/SchoolManagePage.css` | `:9-12` | 新增 `.school-manage__search` / `.school-manage__count` / `.school-manage__empty` 样式（token、flex-wrap、min-width:0） |
| `campus_frontend/tests/b5-admin-school-search.mjs` | 新增，`:1-106` | 回归测试：vite build 加载纯函数 + 8 组断言 + 双向变异负控 |
| `campus_frontend/src/pages/admin/StatsPage.tsx` | `:32-44` | **S-4**：删 `lineStroke`/`lineStrokeOpacity` 两死键、更新注释（详见第 8 节） |
| `campus_frontend/src/components/ChatBubble.tsx` | `:97`（`:98`、`:65` 不变） | **S-5**：`title` 改短为「在新标签打开」；`aria-label` 仍独自承担完整可读名称；`img alt=""` 装饰语义不变 |
| `docs/review/b5-fe-走查修复2-T1.md` | `:129` `:137` `:159-173` `:196` `:200` `:204` `:207` `:209` `:220` | 「轴线」口径统一订正为「刻度」；6.3 节补 S-4 复核出处与结论 |

未改动：header（标题 + 新增学校按钮）、批量导入 Card、`load`/`createSchool`/`updateSchool`/`toggle`/`importSchools`/编辑弹窗/启停 Switch 的业务逻辑（`git diff` 仅命中 `:1`、`:9`、`:25`、`:34`、`:104` 附近渲染行）。

## 4. 主项实现说明

### 4.1 搜索框放在哪一层、为什么不会被滚走

- `.school-manage` 是 `display: grid; gap`（`SchoolManagePage.css:1`），其直接子项依次是 `header`、导入 `Card`、`.school-manage__search`、`.school-manage__list.admin-scroll-region` —— 四个独立 grid 行，天然不与 header 挤在一起。
- `.school-manage__list` 带 `admin-scroll-region`（`admin.css:27-32`：`max-height: calc(100svh - 20rem); overflow: auto`），是**纵向滚动容器**。
- 搜索栏是列表 div 的**兄弟节点、位于其前**，且不在任何 `.admin-scroll-region` 内（DOM 探针实证：`closest('.admin-scroll-region') === null` = true、被列表容器包含 = false、列表位于搜索栏之后 = true）。列表内部滚动只滚动 list div 自身内容，搜索栏作为外层 grid 行常驻可见，不会被滚走。
- 搜索栏自身 `getComputedStyle overflow = visible`（探针），不在滚动盒内，因此 `Input` 的焦点轮廓（既有 `.school-manage input:focus-visible { outline: var(--focus-outline) }`）不会被 `overflow: auto` 裁掉。

### 4.2 匹配口径

`filterSchools`：`keyword.trim().toLowerCase()`；命中 `s.name` **或** `s.campuses[].name` 任一即保留；中文不分词（`String.includes`）；关键词为空/纯空白返回全部；`campuses` 按类型是必填数组，仍做 `Array.isArray` + 元素 `name` 类型防御式判空。返回元素为原对象引用，不改动入参、不复制、不丢 `status`/`campuses` 等字段。

### 4.3 结果反馈

`role="status"` 常驻计数「共 N 所学校，匹配 M 所」（N=`schools.length` 全量、M=`visibleSchools.length`）；匹配为 0 时列表区给空态「没有匹配的学校，试试其他关键词」+「清空关键词」按钮；`Input` 用 antd `allowClear`、`aria-label="搜索学校名称或校区名称"`、键盘可达。不使用 `alert`，不每次击键弹窗。

### 4.4 过滤只影响显示 / 筛选态保持

`git diff` 证明 `load`/`createSchool`/`updateSchool`/`toggle`/`importSchools`/`Modal`/`Switch` 业务代码一字未改，仅把列表渲染源从 `schools` 换成 `visibleSchools`（`toggle(s,v)`/`begin(s)` 仍接收原 `School` 对象引用）。`keyword` 为组件局部 state，除 `Input onChange` / `allowClear` / 空态清空按钮外无任何写入，`load()` 重载不重置它。

### 4.5 性能与同步

`visibleSchools = useMemo(() => filterSchools(schools, keyword), [schools, keyword])` 缓存过滤结果，避免无关渲染重算；计数与列表**同源** `visibleSchools`，不会出现「输入已变、列表还是旧的」错配。**未使用 `useDeferredValue`**（React 19.2.8 支持，但会让输入框即时值与延迟值分两路；为保证计数/列表绝对同步、且 3231 条 `filter` 成本可接受，取舍为不用）。**未**以性能为由静默限制显示条数。

### 4.6 样式

使用 token：`--space-3`、`--text-sm`、`--color-text-secondary`（深浅由 `tokens.css` 的 `prefers-color-scheme: dark` 覆盖同名令牌），antd `Input`/`Button` 经 ConfigProvider 跟随主题；`flex-wrap` + `min-width: 0` + `max-width: 24rem` 保证 375/320 窄屏不溢出、与 header 分行；不新增第三方依赖。

## 5. 纯函数与回归测试

### 5.1 纯函数

`src/pages/admin/schoolFilter.ts` 只有 `import type`（运行时擦除），不依赖 antd / React / DOM，可被 vite build 打成独立 ESM 后在 Node 直接 `import` 断言。组件只负责渲染与状态。

### 5.2 测试用例表（`tests/b5-admin-school-search.mjs`）

| # | 行 | 断言 | 预期 |
| --- | --- | --- | --- |
| 1 | `:40-43` | 空关键词 / 纯空白关键词 | 原样返回全量、顺序不变；空关键词零拷贝（`strictEqual` 原引用） |
| 2 | `:45-50` | 校名大小写不敏感（`int5a`/`INT5`/`INT5B`）、前后空格 trim、部分匹配 `大学` | `[1]`/`[1,2]`/`[2]`/`[3]`/`[1,2,3,5]`，保后端原序 |
| 3 | `:52-56` | **校区名匹配**（用户关键路径）：`紫金港`/`yuquan`/`燕园`/`深圳` | `[2]`/`[4]`/`[5]`/`[3]`（仅校区名含、校名不含） |
| 4 | `:58-60` | 中文关键词 `清华`/`北京` | `[3]`/`[5]` |
| 5 | `:62-63` | 无匹配 | `[]` |
| 6 | `:65-75` | 不改变原数组、`strictEqual` 原对象引用、`Object.keys` 字段齐全、不重复、顺序不变 | `JSON.stringify` 前后一致；含 `campuses`/`id`/`multi_campus`/`name`/`status` |
| 7 | `:77-84` | 防御式判空：`campuses` 缺失 / `null` / 元素缺 `name` / `null` 元素 | 不崩；按校名命中 `[90,91,92]`；有效校区名命中 `[92]` |
| 8 | `:86-102` | **双向变异负控**（证明断言不是恒真） | 见下 |

负控设计：`nameOnlyFilter`（只按学校名的旧口径）在 `campusOnlySample`（校名「浙大城市学院」、校区「紫金港校区」、关键词「紫金港」）上返回 `[]`（漏），而 `filterSchools` 命中 `[80]` → 证明「校区名匹配」分支不是恒真；`campusOnlyFilter`（只按校区名的退化口径）在「按学校名匹配但校区名不匹配」样例（校名「复旦大学」、校区「邯郸路校区」、关键词「复旦」）上返回 `[]`（漏），而 `filterSchools` 命中 `[81]` → 证明校名匹配分支不是恒真。若被测实现退化为任一单字段口径，对应断言即翻红。

### 5.3 命令与输出（原样）

```
$ cd campus_frontend && env -u NODE_OPTIONS node tests/b5-admin-school-search.mjs
学校管理本地搜索纯函数：空/空白关键词、校名大小写/空格/部分匹配、校区名匹配、中文、无匹配、防御判空、不改动/不重复/不丢字段、双向变异负控测试通过。
说明：Vite 构建加载 schoolFilter.ts 后在 Node 直接断言；不渲染组件、不验证浏览器布局或深浅色观感。
exit=0
```

（改后再跑一次仍 `exit=0`，日志 `/tmp/b5-school-search-test.log`。测试未修改既有六个测试的断言，为新增文件。）

## 6. DOM 探针（/tmp，不提交）

`/tmp/b5-school-search-dom.mjs`：参考 `/tmp/b5-scroll-dom-check.mjs`，用 vite `build.ssr` + `stub-list-schools` 插件把 `listSchools()` 替换为 5 所样例学校、jsdom 初始化、`React.act` 真实挂载 `SchoolManagePage`，原生 setter + `input` 事件模拟键盘输入，点击清空按钮。**成功挂载（exit=0）**，未因 antd / `?url` 资源导入失败，无需退回静态核对。

原始输出（`/tmp/b5-school-search-dom.log`，原样）：

```
=== 搜索框结构 ===
搜索框 tagName=INPUT aria-label=搜索学校名称或校区名称
搜索框 placeholder=搜索学校名称或校区名称
allowClear 容器 .ant-input-affix-wrapper 存在=true
搜索栏 className=school-manage__search
列表 .school-manage__list.admin-scroll-region 存在=true
=== 搜索框与滚动容器的位置关系 ===
搜索栏 .closest('.admin-scroll-region') === null（在滚动区之外）=true
搜索栏被列表容器包含（应为 false）=false
列表位于搜索栏之后（DOM 顺序）=true
搜索栏 getComputedStyle overflow=visible（不应为 auto/hidden，焦点轮廓不被裁）
列表 getComputedStyle overflow-y=auto（滚动由列表承担）
=== 输入前 ===
可见卡片数=5
role="status" 计数文本=共 5 所学校，匹配 5 所
全部 role="status" 文本=["共 5 所学校，匹配 5 所"]
=== 输入「紫金港」（校区名匹配，仅 int5B大学命中）后 ===
可见卡片数=1
role="status" 计数文本=共 5 所学校，匹配 1 所
=== 输入无匹配关键词后（空态）===
可见卡片数=0
role="status" 计数文本=共 5 所学校，匹配 0 所
空态文案出现=true
空态清空按钮文本=["清空关键词"]
=== 点击清空关键词按钮后 ===
可见卡片数=5（应恢复 5）
role="status" 计数文本=共 5 所学校，匹配 5 所
说明=jsdom 不计算布局；以上为真实 DOM 结构与 React 状态更新，不代表浏览器里搜索框视觉位置/深浅色观感。
```

要点：搜索框 `<INPUT aria-label="搜索学校名称或校区名称">`；在 `.admin-scroll-region` **之外**（`closest` 为 null、不被列表包含、DOM 顺序在列表之前）；输入「紫金港」后卡片 5→1（校区名关键路径生效）、计数 5→1；无匹配 5→0 且出现空态 + 清空按钮；点击清空恢复 5 → 5，`role="status"` 计数全程与列表同步。

## 7. 验证结果

### 7.1 六个既有测试：改前 / 改后对比

命令（逐个）：`env -u NODE_OPTIONS node tests/<f>.mjs`，输出分别存 `/tmp/b5-search-before-<f>.log`、`/tmp/b5-search-after-<f>.log`，与基线 `/tmp/b5-search-base-<f>.log` 用 `cmp -s` 逐字节对比。

| 测试 | 改前 exit | 改后 exit | base=before | base=after | before=after |
| --- | --- | --- | --- | --- | --- |
| `b5-text-roundtrip` | 0 | 0 | OK | OK | OK |
| `b5-order-privacy` | 0 | 0 | OK | OK | OK |
| `b5-mock-contract` | 0 | 0 | OK | OK | OK |
| `b5-error-mapping` | 0 | 0 | OK | OK | OK |
| `b5-chat-capability` | 0 | 0 | OK | OK | OK |
| `b5-order-checkout` | 0 | 0 | OK | OK | OK |

六个测试改前、改后均与基线日志逐字节一致，全 exit 0；新增 `b5-admin-school-search` 改后 exit 0。

### 7.2 静态检查

| 项 | 命令 | 结果 |
| --- | --- | --- |
| TypeScript | `env -u NODE_OPTIONS node_modules/.bin/tsc -b` | `exit=0`，无输出（零错误） |
| Lint | `env -u NODE_OPTIONS node_modules/.bin/oxlint src` | `Found 0 warnings and 0 errors. Finished in 35ms on 103 files with 116 rules using 10 threads.`，`exit=0` |
| 空白 | `git diff --check` | `exit=0` |

## 8. S-4 / S-5 小尾巴（单列一节，不与主项混写）

### 8.1 S-4：`StatsPage.tsx` 的 `lineStroke`/`lineStrokeOpacity` 死键

**自行复核安装版本配置链路**（不是照抄审查结论）。实际安装：`@ant-design/charts@2.6.7` → `@antv/g2@5.4.8`、`@antv/component@2.1.12`（pnpm `.pnpm` 路径）。证据链：

1. `@antv/g2@5.4.8` `lib/theme/create.js:191-210`：axis 主题默认 `line: false`（`:203`），`lineStroke: colorBlack`（`:205`）、`lineStrokeOpacity: alpha45`（`:206`）；`tickStroke`/`tickOpacity`/`gridStroke`/`gridStrokeOpacity` 同处定义。
2. `@antv/g2@5.4.8` `lib/component/axis.js:343` `internalAxisStyle = { ...defaultStyle, ...style, ...userDefinitions }`（用户 `axisStyle` 并入，但未设 `line: true`，故 `internalAxisStyle.line` 仍为 `false`）；`:361-363` 组装 `finalAxisStyle` 时**强制 `line: true`**（注释 `Always showLine, make title could align the end of axis`），同时 `(!internalAxisStyle.line ? { lineOpacity: 0 } : null)` **注入 `lineOpacity: 0`**。
3. `@antv/g2@5.4.8` `lib/component/utils.js:137-162` `adaptor`：`line` 保留键→`showLine`，其余 `lineStroke`/`lineStrokeOpacity`/`lineOpacity` 等**原样保留**传给 component。
4. `@antv/component@2.1.12` `lib/ui/axis/axis.js:21` `ifShow(showLine, lineGroup, renderAxisLine)`（因 G2 强制 `showLine:true` 会渲染轴线 shape）；`lib/ui/axis/guides/line.js:217-222` `subStyleProps(attr,'line')` 把 `line*` 样式应用到该 shape（`lineOpacity` → `opacity: 0`）。

**结论**：轴线 shape 虽被创建，但 `lineOpacity: 0` 使整条轴线完全透明不可见；`lineStroke`/`lineStrokeOpacity` 配上去也无任何可见效果 = **审查定性正确（死键）**。措辞上更准确是「被 `lineOpacity:0` 透明化遮蔽」而非「不渲染 shape」，但结论一致。`tickStroke`/`tickOpacity`、`gridStroke`/`gridStrokeOpacity`、`labelFill`/`labelOpacity` 不受影响，仍有效。

**处置**：`StatsPage.tsx:32-44` 从 `axisStyle` 删除 `lineStroke`/`lineStrokeOpacity` 两行，并更新注释（点明 `line:false`→`lineOpacity:0` 的链路，说明可见结构线只有刻度与网格）。`docs/review/b5-fe-走查修复2-T1.md` 里把「轴线」作为可见元素的口径统一订正为「刻度」（`:129`/`:137`/`:159`/`:161`/`:166`/`:171`/`:173`/`:196`/`:200`/`:204`/`:207`/`:209`/`:220`），6.3 节补入上述类型/运行时出处与删除原因；残留的「轴线」字样仅存在于「为什么订正」与「死键」的元描述中，不再把轴线当作可见结构线。

### 8.2 S-5：`ChatBubble.tsx` 的 `title` 与 `aria-label` 同文

`ChatBubble.tsx:97-98` 原 `<a title={imageLinkLabel} aria-label={imageLinkLabel}>` 两处完全同文（「查看我/对方发送的图片原图（在新标签打开）」），读屏可能把完整名称复读两遍。**处置**：`title` 改短为 `title="在新标签打开"`（`:97`），`aria-label` 继续独自承担完整可读名称（`:98` 不变）；`img alt={imageOpenable ? '' : imageAlt}`（`:65`）装饰语义不变。未改 `imageLinkLabel`、`imageOpenable`、`isNewTabOpenableUrl` 与图片失败 fallback。

## 9. 边界声明 / 残余风险 / 浏览器待确认项

- **jsdom 不算布局**：测试通过只证明过滤逻辑正确与 JS 零回归；DOM 探针证明的是真实 DOM 结构与 React 状态更新（搜索栏在滚动区外、计数/空态/卡片数联动），**不代表浏览器里搜索框视觉位置、深浅色观感、375/320 窄屏不溢出、焦点轮廓不被裁**。这些最终由用户在浏览器确认。
- 未在真实 3231 所学校数据上压测全量 Card 渲染 + 逐键过滤的浏览器性能；`useMemo` 只缓存过滤结果，全量 DOM 渲染成本为既有行为，本轮未引入分页/虚拟列表/截断（契约约束）。
- 中文不分词、`toLowerCase` / `trim` 口径按约定；未在真实后端 3231 条数据上跑全量匹配样例。
- 筛选态在 `load()` 重载后保持由局部 state 保证、并经清空/输入探针间接验证；未逐一模拟 `createSchool`/`updateSchool`/`toggle`/`importSchools` 后的重载路径（相关业务代码未改）。
- S-4 为静态源码链路复核，未在真实浏览器看图表深浅色实际观感；删除死键不改变可见渲染（轴线本就不可见）。
- 计数 `role="status"` 为 `aria-live="polite"`，每次击键变化会被读屏礼貌播报（符合「不弹 alert」要求），实际读屏体验待确认。
- 既有六个测试、新增测试、DOM 探针均为 Node/jsdom，不替代真实浏览器与真实后端验收。

## 10. 交付

- 一个 commit：`feat(admin): 学校管理增加本地搜索（校名/校区名）+ 过滤回归测试`（含本报告）。
- `git status` 交付时干净；DOM 探针仅存 `/tmp`，未提交。
- 明确声明：**已释放 `b5fe-school-search` 写入 owner**。
