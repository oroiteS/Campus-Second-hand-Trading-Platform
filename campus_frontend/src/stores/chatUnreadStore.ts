import { create } from 'zustand'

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
  authorize: (conversationId) => set((state) => state.readable[conversationId] === true ? state : ({ readable: { ...state.readable, [conversationId]: true }, revision: state.revision + 1, readableRevision: state.readableRevision + 1 })),
  suspend: () => {
    pendingReadableChecks.clear()
    set((state) => ({ counts: {}, readable: Object.fromEntries(
      Object.entries(state.readable).filter(([, allowed]) => !allowed),
    ), revision: state.revision + 1, readableRevision: state.readableRevision + 1 }))
  },
  deny: (conversationId) => set((state) => {
    const counts = { ...state.counts }
    delete counts[conversationId]
    return { counts, readable: { ...state.readable, [conversationId]: false }, revision: state.revision + 1, readableRevision: state.readableRevision + 1 }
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
    set((state) => ({ counts: {}, readable: {}, revision: state.revision + 1, readableRevision: state.readableRevision + 1 }))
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

/** 未读总数（角标展示值） */
export function totalUnreadOf(counts: Record<number, number>): number {
  return Object.values(counts).reduce((acc, count) => acc + count, 0)
}
