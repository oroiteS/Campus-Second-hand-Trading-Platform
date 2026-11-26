# b6 第 6 步前端 B4 同源聚焦复核

**0 项阻断，保持 G2 前端准入。** 2026-11-26 在 `integration/b6-release` 的 `9b6e53ce` 复核。B06 回归用例确认，恢复会话的 mock 实例登出成功后，原实例用同一令牌再次登出或查询当前用户均返回 401/1003。游客与无效令牌的 401/1001 文案已与后端对齐为“未登录或令牌无效，请重新登录”。见 `campus_frontend/tests/b6-page-states.mjs:436–450`、`campus_backend/src/common/errors.py:15–17`。测试日志（`/tmp/b6-batch-review/fe-b4/b6-page-states.log`）

| 检查项 | 独立复核结果 |
|---|---|
| 提交范围与契约 | ✅ 通过。提交只修改前端 mock/users.ts 和 b5-mock-contract、b5-order-privacy、b6-page-states 三份测试。对批次基线核对 package.json、pnpm-lock.yaml、OpenAPI 和生成类型，均无变更。用 openapi-typescript 7.13.0 从当前契约重生成后，diff -u 退出 0，输出 0 字节。提交清单（`/tmp/b6-batch-review/fe-b4/scope.txt`） · 生成日志（`/tmp/b6-batch-review/fe-b4/openapi.log`） |
| lint | ✅ 通过。pnpm lint src 为 0 errors / 0 warnings，pnpm lint 为 0 errors / 2 warnings，均退出 0。两条为 b5-order-privacy.mjs 第 333–334 行既有的数值精度提示。源码 lint（`/tmp/b6-batch-review/fe-b4/lint-src.log`） · 全量 lint（`/tmp/b6-batch-review/fe-b4/lint.log`） |
| 生产构建 | ✅ 通过。在当前源码与既有依赖的临时副本执行 `pnpm build --outDir /tmp/b6-batch-review/fe-b4/dist --emptyOutDir`，退出 0。141 个产物中，.map、内联 sourcemap、本机路径、VITE_PROXY_TARGET 名称及配置和默认代理值均为 0 命中。StatsPage 仍有既有的 1,467.03 kB 分块体积提示。构建日志（`/tmp/b6-batch-review/fe-b4/build.log`） · 扫描结果（`/tmp/b6-batch-review/fe-b4/bundle.json`） |
| 全量测试 | ✅ 通过。在 int6 前端目录分别用 Node 运行 tests 下全部 8 份测试脚本，跳过辅助预加载器 _env.mjs，8/8 退出 0。各脚本退出码（`/tmp/b6-batch-review/fe-b4/test-exits.tsv`） |
| 收尾 | ✅ 通过。全仓 `git diff --check 015346d4..9b6e53ce` 退出 0。收尾 `git status --short` 输出为空，前端 .env 的 MD5 始终为 `fd13a5e4732bfaa8988b1b92b273f2dd`，报告以单个 LF 结束。收尾记录（`/tmp/b6-batch-review/fe-b4/final.txt`） |
