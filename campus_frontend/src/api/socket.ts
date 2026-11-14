import { io, type Socket } from 'socket.io-client'
import { useAuthStore } from '../stores/authStore'
import type { ChatContentType, ImageRef } from '../types'
import { USE_MOCK } from './config'
import { ApiError, handleBannedUser, handleCertificationRequired, handleTokenInvalid } from './http'
import { getMe } from './users'
import {
  connectMockSocket,
  disconnectMockSocket,
  emitMockSocketEvent,
  onMockSocketEvent,
  registerMockDisconnectListener,
} from './mock/socket'

/**
 * Socket.IO 客户端封装（websocket-事件.md v0.3.0 唯一事实源；与 REST 客户端同层）。
 * - 事件名常量唯一来源：组件零硬编码字符串事件名，一律引用 WS_EVENTS；
 * - `VITE_USE_MOCK=true` 时内部整体切换到本地回环对端（api/mock/socket.ts，决策点 14），
 *   对组件透明；
 * - 连接生命周期挂 authStore（initSocketLifecycle）：登录/持久化恢复 → connect；
 *   logout / 1001 / 1002 / 1003 → disconnect（接入既有 handleTokenInvalid 兜底链）。
 */

// ---- 事件名常量（与 websocket-事件.md v0.3.0 事件总表逐字一致；v0.3.0 沿用 v0.2.0 事件名与载荷） ----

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

/** 收包时间仅为本机历史观测，不代表实时状态。 */
export function presenceLabel(online: boolean | null, observedAt?: number | null): string {
  if (online == null || observedAt == null || !Number.isFinite(observedAt)) return '当前状态未知'
  const time = new Date(observedAt).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
  return `最近收到${online ? '在线' : '离线'}信号：本机 ${time}（历史观测，当前状态未知）`
}

// ---- 事件载荷类型（websocket-事件.md v0.3.0「事件字段级 schema」节 TS 形态） ----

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

// ---- 真实连接（单例）+ 订阅注册表 ----

let socket: Socket | null = null
let connectionGeneration = 0
let probing = false
let requiresIdentityProbe = false
let identityReconnectAttempted = false
let connected = false
const disconnectHandlers = new Set<(reason: string) => void>()
const connectHandlers = new Set<() => void>()

export function isSocketConnected(): boolean { return connected }
export function onSocketDisconnect(handler: (reason: string) => void): () => void {
  disconnectHandlers.add(handler)
  return () => { disconnectHandlers.delete(handler) }
}
export function onSocketConnect(handler: () => void): () => void {
  connectHandlers.add(handler)
  return () => { connectHandlers.delete(handler) }
}
function connectedNow(): void {
  connected = true
  requiresIdentityProbe = false
  identityReconnectAttempted = false
  for (const handler of connectHandlers) handler()
}
function disconnectedNow(reason: string): void {
  connected = false
  if (reason === 'io server disconnect') requiresIdentityProbe = true
  for (const handler of disconnectHandlers) handler(reason)
  if (reason === 'io server disconnect') void probeIdentity()
}
registerMockDisconnectListener(disconnectedNow)

export function canRetrySocketIdentity(): boolean { return requiresIdentityProbe }
export function retrySocketIdentityProbe(): void {
  if (requiresIdentityProbe && !probing) {
    identityReconnectAttempted = false
    void probeIdentity()
  }
}

async function probeIdentity(): Promise<void> {
  if (probing) return
  const { token, user } = useAuthStore.getState()
  if (!token || !user || user.role !== 'student') return
  const generation = connectionGeneration
  probing = true
  try {
    const profile = await getMe({ callerHandlesIdentityErrors: true })
    if (generation !== connectionGeneration || useAuthStore.getState().token !== token) return
    if (!profile || profile.id !== user.id || profile.role !== 'student' || profile.status !== 'active' ||
        !['unverified', 'pending', 'approved', 'rejected'].includes(profile.auth_status) ||
        typeof profile.username !== 'string' || typeof profile.student_no !== 'string' ||
        typeof profile.email !== 'string' || typeof profile.nickname !== 'string' ||
        typeof profile.display_name !== 'string' || typeof profile.created_at !== 'string' ||
        !Number.isFinite(Date.parse(profile.created_at)) ||
        (profile.auth_status === 'approved' && (!profile.school || !Number.isInteger(profile.school.id) ||
          typeof profile.school.name !== 'string' || typeof profile.school.multi_campus !== 'boolean'))) {
      throw new Error('身份信息无效')
    }
    useAuthStore.getState().setUser(profile)
    if (profile.auth_status !== 'approved') {
      handleCertificationRequired()
      return
    }
    if (identityReconnectAttempted) {
      window.alert('连接未恢复，请稍后手动重试')
      return
    }
    identityReconnectAttempted = true
    connectSocket(token)
  } catch (error) {
    if (generation !== connectionGeneration || useAuthStore.getState().token !== token) return
    if (error instanceof ApiError && error.status === 401 && error.code === 1003) handleTokenInvalid('登录已注销，请重新登录')
    else if (error instanceof ApiError && error.status === 403 && error.code === 2006) handleBannedUser()
    else window.alert('连接已中断，身份核验失败，请稍后重试')
  } finally {
    probing = false
  }
}

/** 统一 handler 存储：具体载荷类型的 handler 经逆变安全存取 */
type RealEventHandler = (payload: never) => void

/**
 * S→C 订阅注册表（审查建议项 S-4）：connectSocket 幂等重建（先 disconnect 再建）会经
 * removeAllListeners 丢弃旧 socket 实例上的全部监听。组件侧订阅以本表桥接——
 * 重建连接后自动重挂全部活跃订阅；断连期间（socket 为 null）新订阅同样登记，重连后生效。
 * 组件侧 onSocketEvent 返回的解绑函数语义不变（登记与实例绑定对称移除，可重复调用）。
 * 事件名为 WS_EVENTS 固定 5 个 S→C 事件，空集合保留不回收（内存可忽略）；
 * mock 路径 handlers Map（api/mock/socket.ts）天然跨连接保留，语义同构，不经本表。
 */
const realHandlers = new Map<string, Set<RealEventHandler>>()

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
  // 幂等重建后按注册表重挂全部活跃订阅（不会双份：teardownRealSocket 已清空实例监听）
  for (const [event, set] of realHandlers) {
    for (const handler of set) {
      socket.on(event, handler as (...args: unknown[]) => void)
    }
  }
  socket.on('connect', connectedNow)
  socket.on('disconnect', disconnectedNow)
  socket.on('connect_error', (err: Error & { data?: ConnectErrorPayload }) => {
    const code = err.data?.code
    if (code === 1001 || code === 1002 || code === 1003) {
      disconnectSocket()
      handleTokenInvalid(code === 1003 ? '登录已注销，请重新登录' : undefined)
    } else if (code === 2006) {
      disconnectSocket()
      handleBannedUser()
    } else if (code === 1004) {
      teardownRealSocket()
      requiresIdentityProbe = true
      disconnectedNow('identity required')
      void probeIdentity()
    } else if (code === 9003) {
      disconnectSocket()
    }
  })
}

// ---- 对外 API（mock / real 透明切换） ----

/**
 * 建立连接（幂等：已连接先 disconnect 再重建，避免多重连接导致消息重复推送）。
 * 重建会丢弃旧实例监听，活跃订阅经 realHandlers 注册表在新连接上自动重挂（S-4）。
 */
export function connectSocket(token: string): void {
  const user = useAuthStore.getState().user
  if (!user || user.role !== 'student' || user.auth_status !== 'approved') return
  connectionGeneration += 1
  if (USE_MOCK) {
    if (connectMockSocket(token)) connectedNow()
    return
  }
  connectRealSocket(token)
}

/** 断开连接并清理全部监听（logout / 令牌失效统一路径） */
export function disconnectSocket(): void {
  requiresIdentityProbe = false
  identityReconnectAttempted = false
  connectionGeneration += 1
  if (connected) disconnectedNow('io client disconnect')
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
  // 先登记注册表：断连期间（socket 为 null）订阅同样生效语义——重连后自动重挂；
  // 幂等重建后由 connectRealSocket 按表恢复，不再依赖订阅动作当时的连接态
  const stored = handler as RealEventHandler
  let set = realHandlers.get(event)
  if (!set) {
    set = new Set()
    realHandlers.set(event, set)
  }
  set.add(stored)
  if (socket) {
    // socket.io 类型对自定义事件的监听器为 (...args: any[])；此处事件与载荷已由
    // WsServerPayloads 映射约束，cast 仅过库类型边界
    socket.on(event as string, stored as (...args: unknown[]) => void)
  }
  return () => {
    // 空集合保留不回收（见 realHandlers 注释），set 引用恒为注册表活集合；
    // 重复调用幂等（Set.delete 与 emitter.off 均为 no-op）
    set.delete(stored)
    socket?.off(event as string, stored as (...args: unknown[]) => void)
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
    if (state.token === prev.token && state.user?.id === prev.user?.id &&
        state.user?.role === prev.user?.role && state.user?.auth_status === prev.user?.auth_status) return
    if (state.token && state.user?.role === 'student' && state.user.auth_status === 'approved') {
      connectSocket(state.token)
    } else {
      disconnectSocket()
    }
  })
}
