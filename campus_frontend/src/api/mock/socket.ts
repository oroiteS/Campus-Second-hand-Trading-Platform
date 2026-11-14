import { useAuthStore } from '../../stores/authStore'
import type { UserProfile } from '../../types'
import type { WsClientPayloads, WsServerPayloads } from '../socket'
import { WS_EVENTS } from '../socket'
import {
  appendMockMessage,
  findMockConversation,
  isParticipant,
  markReadUpTo,
  mayMockDeliverPresence,
  mockConversationState,
  peerIdsOfUser,
  registerReadSyncEmitter,
} from './conversations'
import { findMockUpload, markMockUploadConsumed } from './uploads'
import { nowIso, requireMockCurrentUser } from './users'

/**
 * Socket.IO 本地回环对端 mock（决策点 14；websocket-事件.md v0.3.0 事件语义同构）。
 *
 * - `message:send` 校验失败 → 300ms 回 `message:error`（不落库不推送对端）；
 *   成功 → 落库 → 300ms 回 `message:ack` → 800ms 由「对端」回 `message:new`
 *   （种子文案池循环取用）→ 约 1.6s 对端已读回执 `conversation:read`（已读勾选闭环）；
 * - `message:read`（WS）与 REST `/read` 经共享 markReadUpTo 置已读并回环
 *   `conversation:read`（reader_id = 上报人）；
 * - presence 模拟：连接后向全部会话对端推 `presence:update`（初始在线态交错），
 *   周期轮转切换一个对端的在线态；断开时在线对端全部下线；
 * - 事件名常量消费 api/socket.ts 的 WS_EVENTS（唯一来源），本模块不在组件层。
 */

/** 回环时序（任务卡定稿：ACK 300ms / 对端 NEW 800ms / 已读回执随后） */
const ACK_DELAY_MS = 300
const NEW_DELAY_MS = 800
const READ_SYNC_DELAY_MS = 1_600
/** 校验失败回执延迟（与 ACK 同拍，演示「发送中 → 失败」两态） */
const ERROR_DELAY_MS = 300
/** presence 周期切换间隔 */
const PRESENCE_TOGGLE_MS = 24_000

/** 对端自动回复文案池（循环取用，可复现） */
const REPLY_POOL = [
  '好的，收到～',
  '嗯嗯，没问题！',
  '我再确认一下，稍等哈',
  '可以的话我们就约周末面交？',
  '行，那就这么说定了 🙂',
] as const

let replyCursor = 0

function nextReply(): string {
  const reply = REPLY_POOL[replyCursor % REPLY_POOL.length] ?? REPLY_POOL[0]
  replyCursor += 1
  return reply
}

// ---- 订阅表与调度 ----

/** 统一 handler 存储：具体载荷类型的 handler 经逆变安全存取 */
type EventHandler = (payload: never) => void

const handlers = new Map<string, Set<EventHandler>>()

const timers = new Set<ReturnType<typeof setTimeout>>()

function schedule(fn: () => void, ms: number): void {
  const timer = setTimeout(() => {
    timers.delete(timer)
    fn()
  }, ms)
  timers.add(timer)
}

function dispatch<E extends keyof WsServerPayloads>(event: E, payload: WsServerPayloads[E]): void {
  schedule(() => {
    const set = handlers.get(event)
    if (!set) {
      return
    }
    for (const handler of [...set]) {
      handler(payload as never)
    }
  }, 0)
}

function dispatchError(
  code: number,
  message: string,
  clientMsgId?: string,
  conversationId?: number,
): void {
  schedule(() => {
    const set = handlers.get(WS_EVENTS.ERROR)
    if (!set) {
      return
    }
    const payload = {
      code,
      message,
      ...(clientMsgId != null ? { client_msg_id: clientMsgId } : {}),
      ...(conversationId != null ? { conversation_id: conversationId } : {}),
    }
    for (const handler of [...set]) {
      handler(payload as never)
    }
  }, ERROR_DELAY_MS)
}

// ---- 按用户登记的连接态 ----

interface MockConnection {
  userId: number
  connected: boolean
}

const connections = new Map<number, MockConnection>()
let currentConnection: MockConnection | null = null
let connected = false
let disconnectListener: ((reason: string) => void) | null = null
let presenceInterval: ReturnType<typeof setInterval> | null = null

/** 由 socket.ts 注入与真实连接共用的断连分发入口。 */
export function registerMockDisconnectListener(listener: (reason: string) => void): void {
  disconnectListener = listener
}

/** 只断开已登记的指定连接；管理员业务操作不直接调用此造场入口。 */
export function serverDisconnect(
  userId: number,
  reason: 'io server disconnect' | 'io client disconnect' = 'io server disconnect',
): boolean {
  const connection = connections.get(userId)
  if (!connection || !connection.connected) {
    console.warn('mock connection not registered', userId)
    return false
  }
  connection.connected = false
  connections.delete(userId)
  if (currentConnection === connection) {
    clearCurrentConnection()
    disconnectListener?.(reason)
  }
  return true
}
let presenceCursor = 0
const onlinePeers = new Set<number>()

function pushPresence(userId: number, online: boolean): void {
  const connection = currentConnection
  if (!connection?.connected || !mayMockDeliverPresence(connection.userId, userId)) return
  dispatch(WS_EVENTS.PRESENCE, { user_id: userId, online })
}

/** 确定性测试专用：分离服务端提交与传输层交付，不新增 socket 协议。 */
export function createMockPresenceProbe(peerId: number, online: boolean): { submit: () => boolean; deliver: () => boolean } {
  const connection = currentConnection
  const identityVersion = useAuthStore.getState().identityVersion
  let committed = false
  let delivered = false
  const sameConnection = () => !!connection && currentConnection === connection && connection.connected &&
    useAuthStore.getState().identityVersion === identityVersion
  return {
    submit: () => {
      if (committed || !sameConnection() || !connection || !mayMockDeliverPresence(connection.userId, peerId)) return false
      committed = true
      return true
    },
    deliver: () => {
      if (!committed || delivered || !sameConnection()) return false
      delivered = true
      const listeners = handlers.get(WS_EVENTS.PRESENCE)
      for (const handler of [...(listeners ?? [])]) handler({ user_id: peerId, online } as never)
      return true
    },
  }
}

/** image_id → ImageRef 装配（上传注册表 url；失效引用由校验前置拦截，此处兜底占位） */
function imageRefOf(imageId: number): { id: number; url: string } {
  const upload = findMockUpload(imageId)
  return { id: imageId, url: upload?.url ?? '' }
}

export function connectMockSocket(token: string): boolean {
  void token // 握手令牌不参与回环逻辑（会话以内存 mock 用户为准）
  // 幂等：重复连接先清理旧连接态（StrictMode 双挂载防御，不产生双定时器）
  if (connected) {
    disconnectMockSocket()
  }
  // 握手校验链 mock：会话缺失（1001）/ 管理员（9003）/ 未认证（1004）一律不建立连接
  const me = requireMockCurrentUser()
  if (!me || me.role !== 'student' || me.auth_status !== 'approved' || me.status !== 'active') {
    return false
  }
  const connection: MockConnection = { userId: me.id, connected: true }
  currentConnection = connection
  connections.set(me.id, connection)
  connected = true
  if (import.meta.env.DEV) {
    void import('./devBridge').then(({ installDevBridge }) => installDevBridge())
  }

  // presence 初始推送：全部会话对端交错在线/离线（在线点三态演示）
  const peers = peerIdsOfUser(me.id)
  peers.forEach((peerId, index) => {
    schedule(() => {
      if (!connected) {
        return
      }
      const online = index % 3 !== 1
      if (online) {
        onlinePeers.add(peerId)
      }
      pushPresence(peerId, online)
    }, 600 + index * 400)
  })

  // presence 周期切换：轮转一个对端的在线态
  presenceInterval = setInterval(() => {
    if (!connected || peers.length === 0) {
      return
    }
    const target = peers[presenceCursor % peers.length] ?? peers[0]
    presenceCursor += 1
    const nextOnline = !onlinePeers.has(target)
    if (nextOnline) {
      onlinePeers.add(target)
    } else {
      onlinePeers.delete(target)
    }
    pushPresence(target, nextOnline)
  }, PRESENCE_TOGGLE_MS)
  return true
}

function clearCurrentConnection(): void {
  connected = false
  currentConnection = null
  for (const timer of timers) {
    clearTimeout(timer)
  }
  timers.clear()
  if (presenceInterval != null) {
    clearInterval(presenceInterval)
    presenceInterval = null
  }
  // 本机断连并不证明对端离线。
  onlinePeers.clear()
}

export function disconnectMockSocket(): void {
  if (currentConnection) {
    currentConnection.connected = false
    connections.delete(currentConnection.userId)
  }
  clearCurrentConnection()
}

export function onMockSocketEvent<E extends keyof WsServerPayloads>(
  event: E,
  handler: (payload: WsServerPayloads[E]) => void,
): () => void {
  let set = handlers.get(event)
  if (!set) {
    set = new Set()
    handlers.set(event, set)
  }
  const stored = handler as EventHandler
  set.add(stored)
  return () => {
    set?.delete(stored)
  }
}

// ---- C → S 事件回环处理 ----

function handleSend(me: UserProfile, payload: WsClientPayloads[typeof WS_EVENTS.SEND]): void {
  const conversationId = payload.conversation_id
  if (me.role === 'admin') {
    dispatchError(9003, '管理员无聊天能力，不能发送消息', payload.client_msg_id, conversationId)
    return
  }
  const conv = findMockConversation(conversationId)
  if (!conv || !isParticipant(conv, me.id) || ['invalidated', 'suspended'].includes(mockConversationState(conv))) {
    dispatchError(9002, '会话不存在', payload.client_msg_id, conversationId)
    return
  }
  if (mockConversationState(conv) !== 'verified') {
    dispatchError(9003, '会话当前不可操作，请稍后刷新重试', payload.client_msg_id, conversationId)
    return
  }
  // 消息体校验（9001 与 REST 同码同文案口径；WS 回执仅 code+message+定位字段，无 fields）
  if (!payload.client_msg_id || payload.client_msg_id.length > 64) {
    dispatchError(9001, '参数校验失败', payload.client_msg_id, conversationId)
    return
  }
  if (payload.content_type === 'text') {
    const text = payload.content ?? ''
    if (text.length < 1 || text.length > 2000 || payload.image_id != null) {
      dispatchError(9001, '消息内容须为 1–2000 字符', payload.client_msg_id, conversationId)
      return
    }
  } else if (payload.content_type === 'image') {
    if (
      payload.content != null ||
      payload.image_id == null ||
      !isMockOwnedChatImage(payload.image_id, me.id)
    ) {
      dispatchError(9001, '图片引用无效，须为本人上传的聊天图片', payload.client_msg_id, conversationId)
      return
    }
  } else {
    dispatchError(9001, '消息类型无效', payload.client_msg_id, conversationId)
    return
  }

  // 落库（MySQL 权威语义）→ ACK → 对端 NEW → 对端已读回执
  if (payload.content_type === 'image' && payload.image_id != null) markMockUploadConsumed(payload.image_id, me.id, 'image_message')
  const message = appendMockMessage(
    conv,
    me.id,
    payload.content_type,
    payload.content,
    payload.content_type === 'image' && payload.image_id != null ? imageRefOf(payload.image_id) : null,
  )
  schedule(() => {
    dispatch(WS_EVENTS.ACK, {
      client_msg_id: payload.client_msg_id,
      message_id: message.id,
      conversation_id: conv.id,
      created_at: message.createdAt,
    })
  }, ACK_DELAY_MS)

  const peerId = conv.userAId === me.id ? conv.userBId : conv.userAId
  schedule(() => {
    if (!connected || currentConnection?.userId !== me.id || mockConversationState(conv) !== 'verified') {
      return
    }
    const reply = appendMockMessage(conv, peerId, 'text', nextReply(), null)
    dispatch(WS_EVENTS.NEW, {
      conversation_id: conv.id,
      message_id: reply.id,
      sender_id: peerId,
      content: reply.content,
      content_type: 'text',
      image: null,
      created_at: reply.createdAt,
    })
  }, NEW_DELAY_MS)

  schedule(() => {
    if (!connected || currentConnection?.userId !== me.id || mockConversationState(conv) !== 'verified') {
      return
    }
    const readAt = nowIso()
    for (const item of conv.messages) {
      if (item.senderId === me.id && item.id <= message.id && item.readAt === null) {
        item.readAt = readAt
      }
    }
    dispatch(WS_EVENTS.READ_SYNC, {
      conversation_id: conv.id,
      reader_id: peerId,
      last_read_message_id: message.id,
      read_at: readAt,
    })
  }, READ_SYNC_DELAY_MS)
}

export function emitMockSocketEvent<E extends keyof WsClientPayloads>(
  event: E,
  payload: WsClientPayloads[E],
): void {
  const me = requireMockCurrentUser()
  if (!me || !connected) {
    // 未建立连接（游客/管理员/未认证）：真实客户端不会走到此分支，静默防御
    return
  }
  if (event === WS_EVENTS.JOIN) {
    // 幂等 no-op：房间模型下 connect 已自动 join 全部会话房间
    const conv = findMockConversation(payload.conversation_id)
    if (!conv || !isParticipant(conv, me.id) || ['invalidated', 'suspended'].includes(mockConversationState(conv))) {
      dispatchError(9002, '会话不存在', undefined, payload.conversation_id)
    } else if (mockConversationState(conv) !== 'verified') {
      dispatchError(9003, '会话当前不可操作，请稍后刷新重试', undefined, payload.conversation_id)
    }
    return
  }
  if (event === WS_EVENTS.SEND) {
    handleSend(me, payload as WsClientPayloads[typeof WS_EVENTS.SEND])
    return
  }
  if (event === WS_EVENTS.READ) {
    const readPayload = payload as WsClientPayloads[typeof WS_EVENTS.READ]
    const conv = findMockConversation(readPayload.conversation_id)
    if (!conv || !isParticipant(conv, me.id) || ['invalidated', 'suspended'].includes(mockConversationState(conv))) {
      dispatchError(9002, '会话不存在', undefined, readPayload.conversation_id)
      return
    }
    if (mockConversationState(conv) !== 'verified') {
      dispatchError(9003, '会话当前不可操作，请稍后刷新重试', undefined, readPayload.conversation_id)
      return
    }
    // 置已读 + READ_SYNC 回环（reader_id = 上报人；房间内本人与对端均可见）
    markReadUpTo(conv, me.id, readPayload.last_message_id)
  }
}

// ---- READ_SYNC 回环注入（REST mockMarkRead 与 WS message:read 共用） ----

registerReadSyncEmitter((conversationId, readerId, lastReadMessageId, readAt) => {
  dispatch(WS_EVENTS.READ_SYNC, {
    conversation_id: conversationId,
    reader_id: readerId,
    last_read_message_id: lastReadMessageId,
    read_at: readAt,
  })
})

/** image_id 归属校验本地转发（避免与 uploads mock 直接耦合导入顺序） */
function isMockOwnedChatImage(imageId: number, ownerId: number): boolean {
  const upload = findMockUpload(imageId)
  return upload != null && upload.ownerId === ownerId && upload.purpose === 'image_message'
}
