import dayjs from 'dayjs'
import type {
  ChatContentType,
  ChatMessage,
  ChatMessagePreview,
  ConversationSummary,
  MarkReadData,
  Paginated,
  UserProfile,
  UserSummary,
} from '../../types'
import { delay } from '../../utils/delay'
import { ApiError } from '../http'
import { svgDataUrl } from './imageData'
import { paginate } from './paginate'
import { registerMockUploadResolver } from './uploads'
import { lookupProfileForPublic, nowIso, requireVerifiedSession, toUserSummary } from './users'

/**
 * 聊天域 mock（conversations tag 4 接口，契约 0.5.0 字段级同构）。
 *
 * 种子绑定演示账号 student02（id 1002，approved）：
 * - conv 501 ↔ 小红（3001）：text / image / read_at 三态消息往来（未读 2 条演示）；
 * - conv 502 ↔ 小强（3004）：空会话（last_message: null，列表恒排末位）。
 * 其他登录用户会话列表为空（空态演示），可经 createConversation / 入口按钮新建。
 *
 * mock/socket.ts（本地回环对端）与本模块**共享同一会话池**：SEND 落库、READ 置已读、
 * READ_SYNC 回环均经此处导出的内部操作完成；依赖方向单向 socket → conversations，
 * READ_SYNC 推送经 registerReadSyncEmitter 注册回调（同 products 的 lookup 注入先例）。
 */

/** 会话池内部形态（响应时逐字段映射为契约 ConversationSummary / ChatMessage） */
export interface MockConversation {
  id: number
  /** 规范化用户对：userAId < userBId（uk_user_pair 同构） */
  userAId: number
  userBId: number
  schoolId: number
  historyAuditState: 'pending' | 'verified'
  invalidated: boolean
  createdAt: string
  /** 正序 append（id 与时间递增）；last_message_at 即末位消息时间 */
  messages: MockChatMessage[]
}

interface MockChatMessage {
  id: number
  conversationId: number
  senderId: number
  contentType: ChatContentType
  /** 图片消息为 null（图片走 image 字段，契约双字段口径） */
  content: string | null
  image: { id: number; url: string } | null
  createdAt: string
  /** 对方已读时间；未读为 null（发送方据此渲染已读态） */
  readAt: string | null
}

const CONVERSATIONS: MockConversation[] = []

let nextConversationIdSeed = 502

function nextConversationId(): number {
  nextConversationIdSeed += 1
  return nextConversationIdSeed
}

let nextMessageIdSeed = 9004

function nextMessageId(): number {
  nextMessageIdSeed += 1
  return nextMessageIdSeed
}

/** 聊天图片占位图（mock 图源内容色，与商品池口径一致，非 UI 设计令牌） */
function chatImagePlaceholder(label: string, fill: string): { id: number; url: string } {
  return {
    id: 88,
    url: svgDataUrl({ width: 600, height: 450, fill, lines: [label], fontSize: 40 }),
  }
}

/** 种子：conv 501（小明 ↔ 小红，消息往来覆盖三态）+ conv 502（空会话，末位排序） */
;(function seedChats(): void {
  const base = dayjs()
  const at = (minutesAgo: number): string =>
    base.subtract(minutesAgo, 'minute').format('YYYY-MM-DDTHH:mm:ssZ')

  const conv501: MockConversation = {
    id: 501,
    userAId: 1002,
    userBId: 3001,
    schoolId: 1,
    historyAuditState: 'verified',
    invalidated: false,
    createdAt: at(60 * 24 * 2),
    messages: [
      {
        id: 9001,
        conversationId: 501,
        senderId: 3001,
        contentType: 'text',
        content: '同学你好，看到你收藏了我的键盘，随时可以聊～',
        image: null,
        createdAt: at(60 * 24 * 2 - 10),
        readAt: at(60 * 24 * 2 - 5),
      },
      {
        id: 9002,
        conversationId: 501,
        senderId: 1002,
        contentType: 'text',
        content: '你好！罗技 K845 还在吗？可以周末在东门面交吗？',
        image: null,
        createdAt: at(60 * 24),
        readAt: at(60 * 24 - 3),
      },
      {
        // 图片消息：content 为 null、image 携带 ImageRef（契约双字段口径）
        id: 9003,
        conversationId: 501,
        senderId: 3001,
        contentType: 'image',
        content: null,
        image: chatImagePlaceholder('键盘实拍图', '#4c6ef5'),
        createdAt: at(55),
        readAt: null,
      },
      {
        id: 9004,
        conversationId: 501,
        senderId: 3001,
        contentType: 'text',
        content: '这是实拍图，98 新红轴，附原包装，周末东门没问题。',
        image: null,
        createdAt: at(40),
        readAt: null,
      },
    ],
  }

  const conv502: MockConversation = {
    id: 502,
    userAId: 1002,
    userBId: 3004,
    schoolId: 1,
    historyAuditState: 'pending',
    invalidated: false,
    createdAt: at(30),
    messages: [],
  }

  CONVERSATIONS.push(conv501, conv502)
})()

// ---- 会话 / 校验辅助（供 REST mock 与 socket mock 共用） ----

/** 聊天域准入（契约：verified 学生；管理员一律 409/9003「管理员无聊天能力」） */
export function requireChatStudent(action: string): UserProfile {
  const user = requireVerifiedSession()
  if (user.role === 'admin') {
    throw new ApiError(9003, `管理员无聊天能力，不能${action}`, null, 409)
  }
  return user
}

export function findMockConversation(id: number): MockConversation | undefined {
  return CONVERSATIONS.find((conv) => conv.id === id)
}

export function isParticipant(conv: MockConversation, userId: number): boolean {
  return conv.userAId === userId || conv.userBId === userId
}

/** 四态计算：认证通过后迁校形成不可逆墓碑，未知身份保守不可读。 */
/** 认证审核落地时，未知历史且有消息的会话进入待核验；已知迁校形成墓碑。 */
export function onMockCertificationApproved(userId: number, schoolId: number, lastSchoolId: number | undefined, historyKnown: boolean): void {
  for (const conv of CONVERSATIONS) {
    if (!isParticipant(conv, userId) || conv.invalidated) continue
    if (conv.schoolId !== schoolId || (historyKnown && lastSchoolId !== undefined && lastSchoolId !== schoolId)) {
      conv.invalidated = true
    } else if (!historyKnown) {
      conv.historyAuditState = 'pending'
    }
  }
}

export function mockConversationState(conv: MockConversation): 'invalidated' | 'suspended' | 'pending' | 'verified' {
  if (conv.invalidated) return 'invalidated'
  const a = lookupProfileForPublic(conv.userAId)
  const b = lookupProfileForPublic(conv.userBId)
  if (!a || !b) return 'suspended'
  if ((a.auth_status === 'approved' && a.school?.id !== conv.schoolId) ||
      (b.auth_status === 'approved' && b.school?.id !== conv.schoolId)) {
    conv.invalidated = true
    return 'invalidated'
  }
  if (a.auth_status !== 'approved' || b.auth_status !== 'approved') return 'suspended'
  return conv.historyAuditState
}

/** 当前用户参与的会话（任意用户视角通用） */
function conversationsOf(userId: number): MockConversation[] {
  return CONVERSATIONS.filter((conv) => isParticipant(conv, userId))
}

/** 我全部会话的对端用户 id 去重列表（socket mock 的 presence 推送范围同构） */
export function peerIdsOfUser(userId: number): number[] {
  const ids = conversationsOf(userId).filter((conv) => mockConversationState(conv) === 'verified').map((conv) => peerIdOf(conv, userId))
  return [...new Set(ids)]
}
export function mayMockDeliverPresence(userId: number, peerId: number): boolean {
  return conversationsOf(userId).some((conv) => peerIdOf(conv, userId) === peerId && mockConversationState(conv) === 'verified')
}
registerMockUploadResolver('image_message', (imageId, viewer) => {
  if (viewer.role !== 'student') return false
  return conversationsOf(viewer.id).some((conv) => {
    const state = mockConversationState(conv)
    return (state === 'pending' || state === 'verified') && conv.messages.some((message) => message.image?.id === imageId)
  })
})

/** 对端用户 id */
function peerIdOf(conv: MockConversation, viewerId: number): number {
  return conv.userAId === viewerId ? conv.userBId : conv.userAId
}

/** 对端 UserSummary 装配：账号仓库 → 卖家池 → 兜底占位（不泄露存在性） */
function peerSummary(peerId: number): UserSummary {
  const profile = lookupProfileForPublic(peerId)
  if (profile) {
    return toUserSummary(profile)
  }
  return {
    id: peerId,
    display_name: `用户 ${peerId}`,
    nickname: `用户 ${peerId}`,
    credit_score: null,
    auth_status: 'approved',
    role: 'student',
  }
}

/** 未读数：我作为接收方且未读的消息数（Redis meta / MySQL COUNT 同口径） */
function unreadCountOf(conv: MockConversation, viewerId: number): number {
  return conv.messages.filter((m) => m.senderId !== viewerId && m.readAt === null).length
}

function toPreview(message: MockChatMessage): ChatMessagePreview {
  return {
    message_id: message.id,
    sender_id: message.senderId,
    content_type: message.contentType,
    content: message.content,
    image: message.image ? { ...message.image } : null,
    created_at: message.createdAt,
  }
}

export function toChatMessage(message: MockChatMessage): ChatMessage {
  return {
    id: message.id,
    conversation_id: message.conversationId,
    sender_id: message.senderId,
    content_type: message.contentType,
    content: message.content,
    image: message.image ? { ...message.image } : null,
    created_at: message.createdAt,
    read_at: message.readAt,
  }
}

export function lastMessageOf(conv: MockConversation): MockChatMessage | undefined {
  return conv.messages.at(-1)
}

/** 会话列表三键排序：last_message_at IS NULL ASC, last_message_at DESC, id DESC */
function byListOrder(a: MockConversation, b: MockConversation): number {
  const la = lastMessageOf(a)?.createdAt ?? null
  const lb = lastMessageOf(b)?.createdAt ?? null
  if (la === null && lb === null) return b.id - a.id
  if (la === null) return 1
  if (lb === null) return -1
  return lb.localeCompare(la) || b.id - a.id
}

function toSummary(conv: MockConversation, viewerId: number): ConversationSummary {
  const last = lastMessageOf(conv)
  return {
    id: conv.id,
    peer: peerSummary(peerIdOf(conv, viewerId)),
    last_message: last ? toPreview(last) : null,
    unread_count: unreadCountOf(conv, viewerId),
    created_at: conv.createdAt,
  }
}

// ---- READ_SYNC 回环注入（mock/socket 注册；REST markRead 与 WS message:read 共用） ----

type ReadSyncEmitter = (
  conversationId: number,
  readerId: number,
  lastReadMessageId: number,
  readAt: string,
) => void

let readSyncEmitter: ReadSyncEmitter = () => {}

export function registerReadSyncEmitter(fn: ReadSyncEmitter): void {
  readSyncEmitter = fn
}

/**
 * 置已读共享语义（REST /read 与 WS message:read 同源）：
 * 「对方发给我」且 id ≤ lastMessageId 且未读 → read_at = now；随后向会话房间
 * emit conversation:read（READ_SYNC 回环，对端据此渲染已读勾选）。
 */
export function markReadUpTo(
  conv: MockConversation,
  readerId: number,
  lastMessageId: number | null,
): { lastReadMessageId: number; readAt: string } {
  const cutoff = lastMessageId ?? lastMessageOf(conv)?.id ?? 0
  const readAt = nowIso()
  for (const message of conv.messages) {
    if (message.senderId !== readerId && message.id <= cutoff && message.readAt === null) {
      message.readAt = readAt
    }
  }
  readSyncEmitter(conv.id, readerId, cutoff, readAt)
  return { lastReadMessageId: cutoff, readAt }
}

/** 消息落库（socket mock 的 SEND 落库与对端自动回复共用） */
export function appendMockMessage(
  conv: MockConversation,
  senderId: number,
  contentType: ChatContentType,
  content: string | null,
  image: { id: number; url: string } | null,
): MockChatMessage {
  const message: MockChatMessage = {
    id: nextMessageId(),
    conversationId: conv.id,
    senderId,
    contentType,
    content,
    image: image ? { ...image } : null,
    createdAt: nowIso(),
    readAt: null,
  }
  conv.messages.push(message)
  return message
}

// ---- REST 4 接口（契约 0.5.0 conversations tag） ----

/** 会话存在且当前用户为双方，否则 404/9002（防探测） */
function requireParticipantConversation(id: number, action: string): {
  me: UserProfile
  conv: MockConversation
} {
  const me = requireChatStudent(action)
  const conv = findMockConversation(id)
  if (!conv || !isParticipant(conv, me.id) || ['invalidated', 'suspended'].includes(mockConversationState(conv))) {
    throw new ApiError(9002, '会话不存在', null, 404)
  }
  return { me, conv }
}

/** GET /api/conversations：会话列表（最后消息倒序，空会话恒排最后） */
export function mockListConversations(page = 1, pageSize = 20): Promise<Paginated<ConversationSummary>> {
  return delay(300).then(() => {
    const me = requireChatStudent('查看会话列表')
    const sorted = conversationsOf(me.id).filter((conv) => {
      const state = mockConversationState(conv)
      return state === 'verified' || state === 'pending'
    }).sort(byListOrder)
    const paged = paginate(sorted.map((conv) => toSummary(conv, me.id)), page, pageSize)
    return paged
  })
}

/**
 * POST /api/conversations：创建或复用会话（幂等）。
 * 校验链对齐契约：管理员 9003 → 对端存在/本校/approved 学生（否则 9002 防探测）
 * → 与自己 9001（fields.peer_id）→ uk_user_pair 复用或新建。
 */
export function mockCreateConversation(peerId: number): Promise<ConversationSummary> {
  return delay(400).then(() => {
    const me = requireChatStudent('发起会话')
    const peer = lookupProfileForPublic(peerId)
    const peerEligible =
      peer != null &&
      peer.role === 'student' &&
      peer.auth_status === 'approved' &&
      peer.school != null &&
      me.school != null &&
      peer.school.id === me.school.id
    if (!peerEligible) {
      throw new ApiError(9002, '对方不存在或不可发起会话', null, 404)
    }
    if (peerId === me.id) {
      throw new ApiError(9001, '参数校验失败', { fields: { peer_id: '不能与自己发起会话' } }, 422)
    }
    const userAId = Math.min(me.id, peerId)
    const userBId = Math.max(me.id, peerId)
    const existing = CONVERSATIONS.find(
      (conv) => conv.userAId === userAId && conv.userBId === userBId,
    )
    if (existing) {
      const state = mockConversationState(existing)
      if (state === 'invalidated' || state === 'suspended') throw new ApiError(9002, '会话不存在', null, 404)
      return toSummary(existing, me.id)
    }
    const conv: MockConversation = {
      id: nextConversationId(),
      userAId,
      userBId,
      schoolId: me.school?.id ?? 1,
      historyAuditState: 'verified',
      invalidated: false,
      createdAt: nowIso(),
      messages: [],
    }
    CONVERSATIONS.push(conv)
    return toSummary(conv, me.id)
  })
}

/** GET /api/conversations/{id}/messages：历史消息（created_at DESC, id DESC，第一页为最新一页） */
export function mockListMessages(
  conversationId: number,
  page = 1,
  pageSize = 20,
): Promise<Paginated<ChatMessage> & { can_write: boolean }> {
  return delay(300).then(() => {
    const { conv } = requireParticipantConversation(conversationId, '查看聊天记录')
    const desc = [...conv.messages].sort((a, b) => b.id - a.id)
    const paged = paginate(desc, page, pageSize)
    return { ...paged, items: paged.items.map(toChatMessage), can_write: mockConversationState(conv) === 'verified' }
  })
}

/** POST /api/conversations/{id}/read：上报已读（unread_count 恒回 0；触发 READ_SYNC 回环） */
export function mockMarkRead(
  conversationId: number,
  lastMessageId?: number,
): Promise<MarkReadData> {
  return delay(250).then(() => {
    const { me, conv } = requireParticipantConversation(conversationId, '上报已读')
    if (mockConversationState(conv) !== 'verified') throw new ApiError(9003, '会话当前不可操作，请稍后刷新重试', null, 409)
    if (lastMessageId != null && !conv.messages.some((m) => m.id === lastMessageId)) {
      throw new ApiError(9001, '参数校验失败', {
        fields: { last_message_id: '已读截止消息 id 须为该会话内已存在的消息' },
      }, 422)
    }
    const { lastReadMessageId } = markReadUpTo(conv, me.id, lastMessageId ?? null)
    return {
      conversation_id: conv.id,
      unread_count: 0,
      last_read_message_id: lastReadMessageId,
    }
  })
}
