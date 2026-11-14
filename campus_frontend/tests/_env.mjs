// 测试预加载：必须在测试文件所有 import 之前引入，先于 vite/react-dom 加载固定 NODE_ENV 默认值（vite build 在未预设时会改写 NODE_ENV 为 'production' 且不恢复）。
process.env.NODE_ENV ??= 'development'
