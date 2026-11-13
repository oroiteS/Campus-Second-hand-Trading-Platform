# b5 前端管理端滚动修复 · T1（b5fe-scroll）

- 工作树：`.worktree/b5fe-scroll`
- 分支：`fix/fe/b5-admin-scroll`
- 基线：`7ed414095f88c2987a4b169013cafa16e6fb8dd7`（= `integration/b5-admin`）
- 范围：管理端长内容纵向滚动、保留横向滚动、粘性表头、桌面侧栏固定。
- 未改业务逻辑、接口、分页参数、mock、测试及断言；未安装/升级依赖，未改 `package.json`、`pnpm-lock.yaml`、`node_modules` 符号链接或其他工作树。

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

jsdom 不实现布局，上述测试不加载或计算这些 CSS；全绿只证明本轮 JS/TS 零回归，不能证明滚动条外观、sticky 表头叠层、焦点环或侧栏实际视觉效果。盒模型算术也只是静态推导。

**未做浏览器视觉验收，最终观感由用户确认。** 建议重点确认：188 类时表头与横向滚动、学校导入结果与学校卡片双滚动区、统计 details 展开后的高度，以及 767/768px 临界宽度下侧栏形态。
