import type {
  ChatMessage,
  ConversationSummary,
  MarkReadData,
  Paginated,
} from '../types'
import { USE_MOCK } from './config'
import { http } from './http'
import {
  mockCreateConversation,
  mockListConversations,
  mockListMessages,
  mockMarkRead,
} from './mock/conversations'

/**
 * 聊天域客户端（契约 0.5.0 conversations tag 4 接口；发消息走 WebSocket，
 * 见 api/socket.ts）。参数与返回类型全部引用 types.ts 生成类型；
 * VITE_USE_MOCK=true 时切换契约同构 mock。
 */

/** GET /api/conversations：会话列表（最后消息倒序，空会话恒排最后） */
export function listConversations(page = 1, pageSize = 20): Promise<Paginated<ConversationSummary>> {
  if (USE_MOCK) {
    return mockListConversations(page, pageSize)
  }
  return http
    .get<Paginated<ConversationSummary>>('/conversations', { params: { page, page_size: pageSize } })
    .then((res) => res.data)
}

/** POST /api/conversations：创建或复用会话（幂等；跨校/不存在对端 404/9002 防探测） */
export function createConversation(peerId: number): Promise<ConversationSummary> {
  if (USE_MOCK) {
    return mockCreateConversation(peerId)
  }
  return http
    .post<ConversationSummary>('/conversations', { peer_id: peerId })
    .then((res) => res.data)
}

/** GET /api/conversations/{id}/messages：历史消息分页（新→旧，第一页为最新一页，前端反转渲染） */
export function listMessages(
  conversationId: number,
  page = 1,
  pageSize = 20,
): Promise<Paginated<ChatMessage>> {
  if (USE_MOCK) {
    return mockListMessages(conversationId, page, pageSize)
  }
  return http
    .get<Paginated<ChatMessage>>(`/conversations/${conversationId}/messages`, {
      params: { page, page_size: pageSize },
    })
    .then((res) => res.data)
}

/** POST /api/conversations/{id}/read：上报已读（lastMessageId 缺省 = 该会话最新消息） */
export function markRead(conversationId: number, lastMessageId?: number): Promise<MarkReadData> {
  if (USE_MOCK) {
    return mockMarkRead(conversationId, lastMessageId)
  }
  const body =
    lastMessageId != null ? { last_message_id: lastMessageId } : undefined
  return http.post<MarkReadData>(`/conversations/${conversationId}/read`, body).then((res) => res.data)
}
