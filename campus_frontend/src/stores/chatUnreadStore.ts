import { create } from 'zustand'

/**
 * 聊天未读角标（客户端全局态，非接口缓存）：
 * - 全量路径：登录后 Layout 拉一次会话列表聚合 setCounts；
 * - 增量路径：message:new（对端发送且不在该会话窗口）addOne；
 * - 清零路径：进入会话窗口 markRead 成功后 clearOne；登出 reset。
 * 两条路径最终一致（列表重拉/重挂载全量覆盖）。
 */
const pendingReadableChecks = new Map<number, symbol>()

interface ChatUnreadState {
  /** conversationId → 未读数 */
  counts: Record<number, number>
  readable: Record<number, boolean>
  revision: number
  authorize: (conversationId: number) => void
  suspend: () => void
  deny: (conversationId: number) => void
  setCounts: (counts: Record<number, number>) => void
  addOne: (conversationId: number) => void
  clearOne: (conversationId: number) => void
  reset: () => void
}

export const useChatUnreadStore = create<ChatUnreadState>()((set) => ({
  counts: {},
  readable: {},
  revision: 0,
  authorize: (conversationId) => set((state) => ({ readable: { ...state.readable, [conversationId]: true }, revision: state.revision + 1 })),
  suspend: () => {
    pendingReadableChecks.clear()
    set((state) => ({ counts: {}, readable: Object.fromEntries(
      Object.entries(state.readable).filter(([, allowed]) => !allowed),
    ), revision: state.revision + 1 }))
  },
  deny: (conversationId) => set((state) => {
    const counts = { ...state.counts }
    delete counts[conversationId]
    return { counts, readable: { ...state.readable, [conversationId]: false }, revision: state.revision + 1 }
  }),
  setCounts: (counts) => set((state) => ({ counts: Object.fromEntries(
    Object.entries(counts).filter(([id]) => state.readable[Number(id)] !== false),
  ) })),
  addOne: (conversationId) =>
    set((state) => state.readable[conversationId] !== true ? state : ({
      counts: { ...state.counts, [conversationId]: (state.counts[conversationId] ?? 0) + 1 },
    })),
  clearOne: (conversationId) =>
    set((state) => {
      if (!(conversationId in state.counts)) {
        return state
      }
      const next = { ...state.counts }
      delete next[conversationId]
      return { counts: next }
    }),
  reset: () => {
    pendingReadableChecks.clear()
    set((state) => ({ counts: {}, readable: {}, revision: state.revision + 1 }))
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
  const revision = state.revision
  const ticket = Symbol()
  pendingReadableChecks.set(conversationId, ticket)
  void Promise.resolve().then(readHistory).then((result) => {
    if (!isCurrent() || useChatUnreadStore.getState().revision !== revision || pendingReadableChecks.get(conversationId) !== ticket) return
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
