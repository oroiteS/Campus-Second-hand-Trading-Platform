import { create } from 'zustand'

/**
 * 聊天未读角标（客户端全局态，非接口缓存）：
 * - 全量路径：登录后 Layout 拉一次会话列表聚合 setCounts；
 * - 增量路径：message:new（对端发送且不在该会话窗口）addOne；
 * - 清零路径：进入会话窗口 markRead 成功后 clearOne；登出 reset。
 * 两条路径最终一致（列表重拉/重挂载全量覆盖）。
 */
interface ChatUnreadState {
  /** conversationId → 未读数 */
  counts: Record<number, number>
  setCounts: (counts: Record<number, number>) => void
  addOne: (conversationId: number) => void
  clearOne: (conversationId: number) => void
  reset: () => void
}

export const useChatUnreadStore = create<ChatUnreadState>()((set) => ({
  counts: {},
  setCounts: (counts) => set({ counts }),
  addOne: (conversationId) =>
    set((state) => ({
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
  reset: () => set({ counts: {} }),
}))

/** 未读总数（角标展示值） */
export function totalUnreadOf(counts: Record<number, number>): number {
  return Object.values(counts).reduce((acc, count) => acc + count, 0)
}
