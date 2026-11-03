import { create } from 'zustand'
import type { ConversationSummary, Paginated } from '../types'
import type { WsNewMessagePayload } from '../api/socket'

/**
 * 聊天未读角标（客户端全局态，非接口缓存）：
 * - 全量路径：登录后 Layout 拉会话列表，按版本校验后提交聚合；
 * - 增量路径：message:new（对端发送且不在该会话窗口）addOne；
 * - 清零路径：进入会话窗口 markRead 成功后 clearOne；登出 reset。
 * 两条路径最终一致（列表重拉/重挂载全量覆盖）。
 */
const pendingReadableChecks = new Map<number, symbol>()

interface ChatUnreadState {
  /** conversationId → 未读数 */
  counts: Record<number, number>
  readable: Record<number, boolean>
  /** 未读全量快照版本，包括计数变化与可读资格变化。 */
  revision: number
  /** 列表及历史观测的可读资格版本，不因未读计数变化而失效。 */
  readableRevision: number
  conversationEpochs: Record<number, number>
  lifecycleEpoch: number
  authorize: (conversationId: number) => void
  suspend: () => void
  deny: (conversationId: number) => void
  applySnapshot: (revision: number, counts: Record<number, number>) => boolean
  addOne: (conversationId: number) => void
  clearOne: (conversationId: number) => void
  reset: () => void
}

export const useChatUnreadStore = create<ChatUnreadState>()((set) => ({
  counts: {},
  readable: {},
  revision: 0,
  readableRevision: 0,
  conversationEpochs: {},
  lifecycleEpoch: 0,
  authorize: (conversationId) => set((state) => state.readable[conversationId] === true ? state : ({
    readable: { ...state.readable, [conversationId]: true }, revision: state.revision + 1, readableRevision: state.readableRevision + 1,
    conversationEpochs: { ...state.conversationEpochs, [conversationId]: (state.conversationEpochs[conversationId] ?? 0) + 1 },
  })),
  suspend: () => {
    pendingReadableChecks.clear()
    set((state) => ({ counts: {}, readable: Object.fromEntries(
      Object.entries(state.readable).filter(([, allowed]) => !allowed),
    ), revision: state.revision + 1, readableRevision: state.readableRevision + 1, lifecycleEpoch: state.lifecycleEpoch + 1, conversationEpochs: {} }))
  },
  deny: (conversationId) => set((state) => {
    const counts = { ...state.counts }
    delete counts[conversationId]
    return { counts, readable: { ...state.readable, [conversationId]: false }, revision: state.revision + 1, readableRevision: state.readableRevision + 1,
      conversationEpochs: { ...state.conversationEpochs, [conversationId]: (state.conversationEpochs[conversationId] ?? 0) + 1 } }
  }),
  applySnapshot: (revision, counts) => {
    let applied = false
    set((state) => {
      if (revision !== state.revision) return state
      applied = true
      return { counts: Object.fromEntries(Object.entries(counts).filter(([id]) => state.readable[Number(id)] !== false)) }
    })
    return applied
  },
  addOne: (conversationId) =>
    set((state) => state.readable[conversationId] !== true ? state : ({
      counts: { ...state.counts, [conversationId]: (state.counts[conversationId] ?? 0) + 1 },
      revision: state.revision + 1,
    })),
  clearOne: (conversationId) =>
    set((state) => {
      const next = { ...state.counts }
      delete next[conversationId]
      // 即使本地没有该项，在途全量快照也可能含有已读前的值。
      return { counts: next, revision: state.revision + 1 }
    }),
  reset: () => {
    pendingReadableChecks.clear()
    set((state) => ({ counts: {}, readable: {}, revision: state.revision + 1, readableRevision: state.readableRevision + 1, lifecycleEpoch: state.lifecycleEpoch + 1, conversationEpochs: {} }))
  },
}))

/** 未知会话只做权威历史重查；已拒绝会话不能由迟到帧重新授予资格。 */
export function recheckUnknownConversation(
  conversationId: number,
  readHistory: () => Promise<'readable' | 'not-found'>,
  isCurrent: () => boolean,
  afterAuthorized: () => void,
): void {
  const state = useChatUnreadStore.getState()
  if (state.readable[conversationId] !== undefined || pendingReadableChecks.has(conversationId)) return
  const ticket = Symbol()
  pendingReadableChecks.set(conversationId, ticket)
  void Promise.resolve().then(readHistory).then((result) => {
    // 仅同一会话的状态变更使重查失效；断线和切号的 suspend/reset 会清除票据。
    // 其他会话授权或拒绝不得使本次合法结果静默丢失。
    if (!isCurrent() || useChatUnreadStore.getState().readable[conversationId] !== undefined || pendingReadableChecks.get(conversationId) !== ticket) return
    if (result === 'readable') {
      useChatUnreadStore.getState().authorize(conversationId)
      afterAuthorized()
    } else useChatUnreadStore.getState().deny(conversationId)
  }).catch(() => {
    // 普通网络错误不等于 404，保持未知且留给后续重试。
  }).finally(() => {
    if (pendingReadableChecks.get(conversationId) === ticket) pendingReadableChecks.delete(conversationId)
  })
}

type ListScope = Pick<ChatUnreadState, 'readable' | 'conversationEpochs' | 'lifecycleEpoch'>
type ListTicket = { sequence: number; lifecycle: number; epochs: Record<number, number> }
type ListLive = { item: ConversationSummary; epoch: number; order: number }
type ListPresence = { peerId: number; online: boolean; observedAt: number; epoch: number }

/** 会话列表的私有数据协调器；调用者须在 store 变化时同步 reconcile。 */
export function createConversationListCoordinator() {
  let sequence = 0
  let liveOrder = 0
  let lifecycle: number | null = null
  let data: Paginated<ConversationSummary> | null = null
  let dataEpochs: Record<number, number> = {}
  let live: Record<number, ListLive> = {}
  let presence: Record<number, ListPresence> = {}
  const epoch = (scope: ListScope, id: number) => scope.conversationEpochs[id] ?? 0
  const permitted = (scope: ListScope, id: number, expected: number) => scope.readable[id] !== false && epoch(scope, id) === expected
  function reconcile(scope: ListScope): void {
    if (lifecycle !== scope.lifecycleEpoch) {
      lifecycle = scope.lifecycleEpoch
      sequence += 1
      data = null; dataEpochs = {}; live = {}; presence = {}
      return
    }
    if (data) {
      const kept = data.items.filter((item) => permitted(scope, item.id, dataEpochs[item.id] ?? 0))
      if (kept.length !== data.items.length) data = { ...data, items: kept }
      dataEpochs = Object.fromEntries(kept.map((item) => [item.id, dataEpochs[item.id] ?? 0]))
    }
    live = Object.fromEntries(Object.entries(live).filter(([id, entry]) => permitted(scope, Number(id), entry.epoch)))
    presence = Object.fromEntries(Object.entries(presence).filter(([id, entry]) => scope.readable[Number(id)] === true && permitted(scope, Number(id), entry.epoch)))
  }
  const current = (ticket: ListTicket, scope: ListScope) => ticket.sequence === sequence && ticket.lifecycle === scope.lifecycleEpoch && lifecycle === scope.lifecycleEpoch
  return {
    reconcile,
    begin(scope: ListScope): ListTicket {
      reconcile(scope)
      return { sequence: ++sequence, lifecycle: scope.lifecycleEpoch, epochs: { ...scope.conversationEpochs } }
    },
    resolve(ticket: ListTicket, result: Paginated<ConversationSummary>, scope: ListScope): boolean {
      if (!current(ticket, scope)) return false
      const items = result.items.filter((item) => permitted(scope, item.id, ticket.epochs[item.id] ?? 0))
      data = { ...result, items }
      dataEpochs = Object.fromEntries(items.map((item) => [item.id, ticket.epochs[item.id] ?? 0]))
      // 新响应已包含同一或更晚消息时才丢增量；未包含时保留独立会话的在途补丁。
      for (const item of items) {
        const patch = live[item.id]?.item.last_message
        if (patch && item.last_message && item.last_message.message_id >= patch.message_id) delete live[item.id]
      }
      reconcile(scope)
      return true
    },
    fail(ticket: ListTicket, scope: ListScope): boolean { return current(ticket, scope) },
    clear(scope: ListScope): void { lifecycle = scope.lifecycleEpoch; sequence += 1; data = null; dataEpochs = {}; live = {}; presence = {} },
    clearLive(): void { live = {} },
    message(payload: WsNewMessagePayload, scope: ListScope): boolean {
      reconcile(scope)
      const id = payload.conversation_id
      if (scope.readable[id] !== true) return false
      const source = data?.items.find((item) => item.id === id)
      if (!source) return false
      const target = live[id]?.item ?? source
      live = { ...live, [id]: { epoch: epoch(scope, id), order: ++liveOrder, item: { ...target,
        last_message: { message_id: payload.message_id, sender_id: payload.sender_id, content_type: payload.content_type,
          content: payload.content, image: payload.image, created_at: payload.created_at }, unread_count: target.unread_count + 1 } } }
      return true
    },
    observe(peerId: number, online: boolean, observedAt: number, scope: ListScope): void {
      reconcile(scope)
      for (const item of data?.items ?? []) {
        if (item.peer.id === peerId && scope.readable[item.id] === true) {
          presence = { ...presence, [item.id]: { peerId, online, observedAt, epoch: epoch(scope, item.id) } }
        }
      }
    },
    view() { return { data, live, presence } },
  }
}

/** 未读总数（角标展示值） */
export function totalUnreadOf(counts: Record<number, number>): number {
  return Object.values(counts).reduce((acc, count) => acc + count, 0)
}
