import type {
  ChatMessage,
  ConversationSummary,
  MarkReadData,
  Paginated,
  operations,
} from '../types'

export type MessagePage = Paginated<ChatMessage> & Pick<NonNullable<operations['listConversationMessages']['responses'][200]['content']['application/json']['data']>, 'can_write'>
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

/**
 * 「近似全量」会话拉取页容量（审查建议项 S-1 登记口径）：
 * 契约无会话详情单接口，跨会话取数（聊天窗口 peer 摘要定位、布局未读角标聚合）
 * 只能以首页大页容量一次拉取近似全量。>100 会话时降级：peer 摘要头部退化为「会话」，
 * 第 101+ 会话的未读不进角标全量基线（message:new 增量路径仍会补齐）。
 * 依据：课程量级单人会话数 <100（批次计划风险提示②同口径），联调/演示不触发。
 */
export const CONVERSATIONS_FULL_SCAN_PAGE_SIZE = 100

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
): Promise<MessagePage> {
  if (USE_MOCK) {
    return mockListMessages(conversationId, page, pageSize)
  }
  return http
    .get<MessagePage>(`/conversations/${conversationId}/messages`, {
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
