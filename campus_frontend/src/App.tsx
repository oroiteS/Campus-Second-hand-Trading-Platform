import { App as AntdApp, ConfigProvider, theme } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import { RouterProvider } from 'react-router-dom'
import { router } from './router'
import { createAntdTheme } from './styles/theme'

/** 应用根：固定白色打底 + 浅灰点缀的极简明亮风格，antd 主题与 tokens.css 严格对齐 */
export default function App() {
  return (
    <ConfigProvider
      locale={zhCN}
      theme={{
        ...createAntdTheme(),
        algorithm: theme.defaultAlgorithm,
      }}
    >
      <AntdApp component={false}>
        <RouterProvider router={router} />
      </AntdApp>
    </ConfigProvider>
  )
}
