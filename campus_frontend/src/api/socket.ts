import { io, type Socket } from 'socket.io-client'
import { useAuthStore } from '../stores/authStore'
import type { ChatContentType, ImageRef } from '../types'
import { USE_MOCK } from './config'
import { handleTokenInvalid } from './http'
import {
  connectMockSocket,
  disconnectMockSocket,
  emitMockSocketEvent,
  onMockSocketEvent,
} from './mock/socket'

/**
 * Socket.IO 客户端封装（websocket-事件.md v0.2.0 唯一事实源；与 REST 客户端同层）。
 * - 事件名常量唯一来源：组件零硬编码字符串事件名，一律引用 WS_EVENTS；
 * - `VITE_USE_MOCK=true` 时内部整体切换到本地回环对端（api/mock/socket.ts，决策点 14），
 *   对组件透明；
 * - 连接生命周期挂 authStore（initSocketLifecycle）：登录/持久化恢复 → connect；
 *   logout / 1001 / 1002 / 1003 → disconnect（接入既有 handleTokenInvalid 兜底链）。
 */

// ---- 事件名常量（与 websocket-事件.md v0.2.0 事件总表逐字一致） ----

export const WS_EVENTS = {
  JOIN: 'conversation:join',
  SEND: 'message:send',
  NEW: 'message:new',
  ACK: 'message:ack',
  ERROR: 'message:error',
  READ: 'message:read',
  READ_SYNC: 'conversation:read',
  PRESENCE: 'presence:update',
} as const

export type WsEventName = (typeof WS_EVENTS)[keyof typeof WS_EVENTS]

// ---- 事件载荷类型（websocket-事件.md v0.2.0「事件字段级 schema」节 TS 形态） ----

export interface WsJoinInput {
  conversation_id: number
}

export interface WsSendMessageInput {
  /** 客户端生成的去重标识（推荐 UUID，≤64 字符）；ack / error 原样回带 */
  client_msg_id: string
  conversation_id: number
  content: string | null
  content_type: ChatContentType
  image_id: number | null
}

export interface WsReadInput {
  conversation_id: number
  /** null = 该会话最新消息 */
  last_message_id: number | null
}

export interface WsNewMessagePayload {
  conversation_id: number
  message_id: number
  sender_id: number
  content: string | null
  content_type: ChatContentType
  image: ImageRef | null
  created_at: string
}

export interface WsAckPayload {
  client_msg_id: string
  message_id: number
  conversation_id: number
  created_at: string
}

export interface WsErrorPayload {
  code: number
  message: string
  client_msg_id?: string
  conversation_id?: number
}

export interface WsReadSyncPayload {
  conversation_id: number
  reader_id: number
  last_read_message_id: number
  read_at: string
}

export interface WsPresencePayload {
  user_id: number
  online: boolean
}

/** S → C 事件载荷映射（onSocketEvent 可订阅集合） */
export type WsServerPayloads = {
  [WS_EVENTS.NEW]: WsNewMessagePayload
  [WS_EVENTS.ACK]: WsAckPayload
  [WS_EVENTS.ERROR]: WsErrorPayload
  [WS_EVENTS.READ_SYNC]: WsReadSyncPayload
  [WS_EVENTS.PRESENCE]: WsPresencePayload
}

/** C → S 事件载荷映射（emitSocketEvent 可发送集合） */
export type WsClientPayloads = {
  [WS_EVENTS.JOIN]: WsJoinInput
  [WS_EVENTS.SEND]: WsSendMessageInput
  [WS_EVENTS.READ]: WsReadInput
}

// ---- 真实连接（单例） ----

let socket: Socket | null = null

/** connect_error 载荷（服务端拒连时携带契约业务码，websocket-事件.md 连接规范） */
interface ConnectErrorPayload {
  code?: number
  message?: string
}

function teardownRealSocket(): void {
  if (!socket) return
  socket.removeAllListeners()
  socket.disconnect()
  socket = null
}

function connectRealSocket(token: string): void {
  teardownRealSocket()
  socket = io('/', {
    auth: { token },
    reconnection: true,
    reconnectionDelay: 1000,
    reconnectionDelayMax: 10_000,
  })
  socket.on('connect_error', (err: Error & { data?: ConnectErrorPayload }) => {
    const code = err.data?.code
    if (code === 1001 || code === 1002 || code === 1003) {
      // 令牌失效：断开连接并接入既有兜底链（清令牌 + 引导登录）
      disconnectSocket()
      handleTokenInvalid()
    }
    // 其余拒连码（2006 封禁 / 9003 管理员 / 1004 未认证）由页面守卫与登录链路负责
  })
}

// ---- 对外 API（mock / real 透明切换） ----

/** 建立连接（幂等：已连接先 disconnect 再重建，避免多重连接导致消息重复推送） */
export function connectSocket(token: string): void {
  if (USE_MOCK) {
    connectMockSocket(token)
    return
  }
  connectRealSocket(token)
}

/** 断开连接并清理全部监听（logout / 令牌失效统一路径） */
export function disconnectSocket(): void {
  if (USE_MOCK) {
    disconnectMockSocket()
    return
  }
  teardownRealSocket()
}

/** 订阅 S→C 事件；返回解绑函数（组件卸载必须执行，防悬挂监听） */
export function onSocketEvent<E extends keyof WsServerPayloads>(
  event: E,
  handler: (payload: WsServerPayloads[E]) => void,
): () => void {
  if (USE_MOCK) {
    return onMockSocketEvent(event, handler)
  }
  if (!socket) {
    return () => {}
  }
  // socket.io 类型对自定义事件的监听器为 (...args: any[])；此处事件与载荷已由
  // WsServerPayloads 映射约束，cast 仅过库类型边界
  socket.on(event as string, handler as (...args: unknown[]) => void)
  return () => {
    socket?.off(event as string, handler as (...args: unknown[]) => void)
  }
}

/** 发送 C→S 事件 */
export function emitSocketEvent<E extends keyof WsClientPayloads>(
  event: E,
  payload: WsClientPayloads[E],
): void {
  if (USE_MOCK) {
    emitMockSocketEvent(event, payload)
    return
  }
  socket?.emit(event, payload)
}

// ---- authStore 生命周期接线（应用布局挂载时调用一次） ----

let lifecycleStarted = false

/**
 * 连接生命周期挂 authStore：
 * - 持久化恢复（页面刷新后 token 已在）→ 立即 connect；
 * - 登录成功（token 从无到有 / 换号重登）→ connect（幂等重建）；
 * - logout / 令牌失效（token 清空，含 http 层与 connect_error 兜底链）→ disconnect。
 */
export function initSocketLifecycle(): void {
  if (lifecycleStarted) {
    return
  }
  lifecycleStarted = true
  const { token } = useAuthStore.getState()
  if (token) {
    connectSocket(token)
  }
  useAuthStore.subscribe((state, prev) => {
    if (state.token === prev.token) {
      return
    }
    if (state.token) {
      connectSocket(state.token)
    } else {
      disconnectSocket()
    }
  })
}
