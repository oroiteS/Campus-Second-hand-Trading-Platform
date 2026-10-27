import type { IncomingMessage, ServerResponse } from 'node:http'
import type * as net from 'node:net'
import type { HttpProxy } from 'vite'

import { debuglog } from 'node:util'

import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// 客户端主动断开的静默通道：Node 无分级 logger，debuglog 即 debug 开关
// （仅 NODE_DEBUG 显式开启时输出；console.debug 实为 console.log，静不了默）
const wsProxyDebug = debuglog('vite-ws-proxy')

// b4 联调 F4 / R2 F7（用户裁定授权改动，仅限本文件 /socket.io 代理项）：
// vite dev server 的 ws 代理对客户端主动断开（socket.io 客户端 disconnect()、
// 页面刷新）会向终端刷日志——经 'error' 事件的 `ws proxy error: read
// ECONNRESET` / `write EPIPE`（F4），以及经 proxyReqWs 钩子对客户端 socket
// 独立挂载的 error 监听刷出的 `ws proxy socket error: …`（F7，vite 8.3.4
// proxyMiddleware node.js:19945）——功能零影响、纯日志噪声。vite 在本
// configure 之后才注册这些监听（固定 logger.error，无法按错误类别抑制），
// 故统一推迟到监听就位后摘除再接管：客户端主动断开类（ECONNRESET/EPIPE）
// 静默，其余错误保留 vite 同款输出与兜底行为。
// 仅 dev server 生效——本文件不参与 vite build 产物（`tsc -b` 仅类型检查），
// 不进任何构建输出。
const takeoverWsProxyErrors = (proxy: HttpProxy.ProxyServer): void => {
  const isClientDisconnect = (err: Error): boolean => {
    const code = (err as NodeJS.ErrnoException).code
    return code === 'ECONNRESET' || code === 'EPIPE'
  }
  const onError = (
    err: Error,
    _req: IncomingMessage,
    res: ServerResponse | net.Socket,
  ): void => {
    if (isClientDisconnect(err)) {
      wsProxyDebug('ws proxy: client disconnected (%s)', (err as NodeJS.ErrnoException).code)
      return
    }
    if ('req' in res) {
      // 轮询等普通 HTTP 代理错误：保留 vite 默认行为（error 输出 + 502 兜底）
      console.error(`http proxy error: ${res.req.url}\n${err.stack}`)
      if (!res.headersSent && !res.writableEnded)
        res.writeHead(502, { 'Content-Type': 'text/plain' }).end()
    } else {
      console.error(`ws proxy error:\n${err.stack}`)
      res.end()
    }
  }
  // F7：proxyReqWs 通道。vite 在自己的 proxyReqWs 钩子里对客户端 socket 另挂
  // 独立 error 监听（logger.error，每次 ws 升级一个）。本监听经 configure 注册
  // 在 vite 之前，触发时序（http-proxy ws stream）：先挂功能清理监听（error →
  // cleanUpProxySockets）→ emit proxyReqWs → [本钩子] → [vite 钩子挂日志监听]。
  // 故快照既有监听、同一 setImmediate 延迟手法（与 F4 一致）在 vite 挂完后
  // 仅摘除新增监听再换成静默口径——http-proxy 的功能清理不动（且 socket 流
  // 语义 error 后必跟 close，清理路径另有 close 兜底）；socket 通道非断连
  // 错误保留 vite 同款输出（该通道 vite 原行为仅日志、无其他兜底动作）。
  proxy.on('proxyReqWs', (_proxyReq, _req, socket) => {
    const existing = socket.listeners('error').slice()
    setImmediate(() => {
      // node 类型把 listeners() 声明为 Function[]，removeListener 需具体签名
      type ErrorListener = (...args: unknown[]) => void
      for (const listener of socket.listeners('error')) {
        if (!existing.includes(listener))
          socket.removeListener('error', listener as ErrorListener)
      }
      socket.on('error', (err) => {
        if (isClientDisconnect(err)) {
          wsProxyDebug('ws proxy socket: client disconnected (%s)', (err as NodeJS.ErrnoException).code)
          return
        }
        console.error(`ws proxy socket error:\n${err.stack}`)
      })
    })
  })
  // 轮询 HTTP 请求的客户端断开走 http-proxy 专用事件（vite 未挂监听、本就
  // 无输出，此处挂 debug 监听仅为语义显式），静默口径与 ws 一致
  proxy.on('econnreset', (err) =>
    wsProxyDebug('proxy: client reset (%s)', (err as NodeJS.ErrnoException).code),
  )
  setImmediate(() => {
    proxy.removeAllListeners('error') // 摘 http-proxy 兜底与 vite 自带日志监听
    proxy.on('error', onError)
  })
}

// 本任务卡（b0fe）环境参数：
// - dev server 端口 5180（worktree 开发槽位 A），显式绑定 127.0.0.1
//   （联调一律用 127.0.0.1 字面地址；不显式绑定则 Node 可能只听 [::1]，127.0.0.1 连接被拒）
// - /api 与 /socket.io 代理到本批次后端 http://127.0.0.1:5010
//   代理目标只由 VITE_PROXY_TARGET 覆盖（loadEnv 读取），未设置时用批次默认值。
//   注意：VITE_API_BASE 是 axios baseURL（含 /api 后缀），不是代理目标，此处不得读取。
// - strictPort: true —— 端口被占用时直接失败，不静默漂移到 5181；
//   否则联调按固定端口 curl 会连到错误的进程（或连不上）。
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const proxyTarget = env.VITE_PROXY_TARGET || 'http://127.0.0.1:5010'

  return {
    plugins: [react()],
    server: {
      host: '127.0.0.1',
      port: 5180,
      strictPort: true,
      proxy: {
        '/api': {
          target: proxyTarget,
          changeOrigin: true,
        },
        '/socket.io': {
          target: proxyTarget,
          changeOrigin: true,
          ws: true,
          configure: takeoverWsProxyErrors,
        },
      },
    },
  }
})
