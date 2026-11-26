import { Pagination } from 'antd'
import { useCallback, useEffect, useState } from 'react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { listConversations } from '../../api/conversations'
import { isSocketConnected, onSocketConnect, onSocketDisconnect, onSocketEvent, presenceLabel, WS_EVENTS, type WsNewMessagePayload } from '../../api/socket'
import { OnlineDot } from '../../components/OnlineDot'
import { PageHeader } from '../../components/PageHeader'
import { StateView } from '../../components/StateView'
import { ForbiddenPage } from '../../pages/ForbiddenPage'
import { useAuthPhase, useAuthStore } from '../../stores/authStore'
import { createConversationListCoordinator, useChatUnreadStore } from '../../stores/chatUnreadStore'
import type { ConversationSummary } from '../../types'
import { formatRelativeTime } from './chatTime'
import './chat.css'

const PAGE_SIZE = 20

/**
 * 会话列表页（/chat，FR-CHT-07）：
 * - 卡片：对方展示名 + 最后一条摘要（文本单行截断 / 图片「[图片]」）+ 相对时间
 *   + 未读数角标 + 在线点（presence:update 历史观测信号：本机接收时间、非实时在线态，不作状态或授权依据；null 未知灰「?」）；
 * - `message:new` 未在窗口时角标 +1 并置顶（增量路径；分页/重挂载走全量刷新，两路最终一致）；
 * - 空会话排最后（mock 同构三键排序）；空态引导去商品页联系卖家。
 */
export function ConversationListPage() {
  const phase = useAuthPhase()
  const identityVersion = useAuthStore((state) => state.identityVersion)
  const lifecycleEpoch = useChatUnreadStore((state) => state.lifecycleEpoch)
  const location = useLocation()

  // 页面入口守卫（与路由层 RequireStudent 双层拦截；管理员无聊天能力 → 403）
  if (phase === 'guest') {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }
  if (phase === 'unverified') {
    return <Navigate to="/certification" replace state={{ from: location.pathname }} />
  }
  if (phase === 'admin') {
    return <ForbiddenPage />
  }

  return <ConversationList key={`${identityVersion}-${lifecycleEpoch}`} identityVersion={identityVersion} lifecycleEpoch={lifecycleEpoch} />
}

function ConversationList({ identityVersion, lifecycleEpoch }: { identityVersion: number; lifecycleEpoch: number }) {
  const [page, setPage] = useState(1)
  const meId = useAuthStore((s) => s.user?.id ?? null)
  const [coordinator] = useState(createConversationListCoordinator)
  const [, setRender] = useState(0)
  const [tick, setTick] = useState(0)
  const [settled, setSettled] = useState<{ page: number; tick: number; error: string | null } | null>(null)
  const retry = useCallback(() => setTick((value) => value + 1), [])
  const current = useCallback(() => useAuthStore.getState().identityVersion === identityVersion && useChatUnreadStore.getState().lifecycleEpoch === lifecycleEpoch, [identityVersion, lifecycleEpoch])

  // store 同步发布时立即清除该会话缓存；全局身份/连接世代变化由外层 key 隔离。
  useEffect(() => useChatUnreadStore.subscribe((state, previous) => {
    if (state.readableRevision === previous.readableRevision) return
    coordinator.reconcile(state)
    setRender((value) => value + 1)
    if (state.lifecycleEpoch === lifecycleEpoch) retry()
  }), [coordinator, lifecycleEpoch, retry])

  useEffect(() => {
    let cancelled = false
    if (!current()) return
    const ticket = coordinator.begin(useChatUnreadStore.getState())
    listConversations(page, PAGE_SIZE).then((result) => {
      if (cancelled || !current() || !coordinator.resolve(ticket, result, useChatUnreadStore.getState())) return
      setSettled({ page, tick, error: null })
    }).catch((err: unknown) => {
      if (cancelled || !current() || !coordinator.fail(ticket, useChatUnreadStore.getState())) return
      setSettled({ page, tick, error: err instanceof Error && err.message ? err.message : '请求失败，请稍后重试' })
    })
    return () => { cancelled = true }
  }, [coordinator, page, tick, current])

  useEffect(() => {
    if (meId == null) return
    const unsubNew = onSocketEvent(WS_EVENTS.NEW, (payload: WsNewMessagePayload) => {
      if (!current() || !isSocketConnected() || payload.sender_id === meId) return
      if (!coordinator.message(payload, useChatUnreadStore.getState())) { retry(); return }
      setRender((value) => value + 1)
    })
    const unsubPresence = onSocketEvent(WS_EVENTS.PRESENCE, (payload) => {
      if (!current() || !isSocketConnected()) return
      coordinator.observe(payload.user_id, payload.online, Date.now(), useChatUnreadStore.getState())
      setRender((value) => value + 1)
    })
    const offDisconnect = onSocketDisconnect(() => {
      if (!current()) return
      coordinator.clear(useChatUnreadStore.getState())
      setRender((value) => value + 1); setSettled(null)
    })
    const offConnect = onSocketConnect(() => { if (current()) { coordinator.clearLive(); retry() } })
    const onVisible = () => { if (current() && document.visibilityState === 'visible') { coordinator.clearLive(); retry() } }
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      unsubNew(); unsubPresence(); offDisconnect(); offConnect(); document.removeEventListener('visibilitychange', onVisible)
    }
  }, [coordinator, current, meId, retry])

  coordinator.reconcile(useChatUnreadStore.getState())
  const { data, live, presence } = coordinator.view()
  const fetching = settled?.page !== page || settled.tick !== tick
  const loading = fetching && data == null
  const error = fetching ? null : settled?.error ?? null
  const items = (data?.items ?? []).map((item) => live[item.id]?.item ?? item)
    .sort((a, b) => (live[b.id]?.order ?? 0) - (live[a.id]?.order ?? 0))
  const observation = (conversationId: number, peerId: number) => presence[conversationId]?.peerId === peerId ? presence[conversationId] : undefined

  return (
    <div className="page-container">
      <PageHeader title="消息" description="与本校同学的会话，支持未读提醒与在线状态" />

      <StateView
        loading={loading}
        error={error}
        onRetry={retry}
        empty={items.length === 0 && !fetching}
        emptyDescription={<span>暂无会话，<Link to="/products">浏览商品并联系卖家</Link></span>}
      >
        <>
          <p className="chat-list__meta" aria-live="polite">
            共 {data?.total ?? items.length} 个会话
            {data && data.total > 0 ? ` · 第 ${data.page} / ${Math.max(data.pages, 1)} 页` : ''}
            {fetching ? ' · 更新中…' : ''}
          </p>
          <ul className="chat-list" aria-label="会话列表" aria-busy={fetching || undefined}>
            {items.map((conv) => (
              <li key={conv.id}>
                <Link
                  to={`/chat/${conv.id}`}
                  className="chat-list__card"
                  aria-label={
                    `打开与 ${conv.peer.display_name} 的会话` +
                    (conv.unread_count > 0 ? `，${conv.unread_count} 条未读` : '') +
                    `，${presenceLabel(observation(conv.id, conv.peer.id)?.online ?? null, observation(conv.id, conv.peer.id)?.observedAt)}`
                  }
                >
                  <span className="chat-list__avatar-wrap">
                    {conv.peer.avatar ? (
                      <img
                        className="chat-list__avatar"
                        src={conv.peer.avatar.url}
                        alt={`${conv.peer.nickname}的头像`}
                        loading="lazy"
                        decoding="async"
                      />
                    ) : (
                      <span className="chat-list__avatar-fallback" aria-hidden="true">
                        {conv.peer.nickname.slice(0, 1)}
                      </span>
                    )}
                    <OnlineDot online={observation(conv.id, conv.peer.id)?.online ?? null} observedAt={observation(conv.id, conv.peer.id)?.observedAt} />
                  </span>
                  <span className="chat-list__main">
                    <span className="chat-list__name">{conv.peer.display_name}</span>
                    <span className="chat-list__summary">{summaryOf(conv, meId)}</span>
                  </span>
                  <span className="chat-list__side">
                    <time className="chat-list__time">
                      {formatRelativeTime(conv.last_message?.created_at ?? conv.created_at)}
                    </time>
                    {conv.unread_count > 0 && (
                      <span className="chat-list__badge" aria-hidden="true">
                        {conv.unread_count > 99 ? '99+' : conv.unread_count}
                      </span>
                    )}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
          <Pagination
            className="chat-list__pagination"
            current={data?.page ?? page}
            total={data?.total ?? 0}
            pageSize={PAGE_SIZE}
            showSizeChanger={false}
            hideOnSinglePage
            onChange={setPage}
          />
        </>
      </StateView>
    </div>
  )
}

/** 摘要：空会话引导文案；图片「[图片]」；自己发送前缀「我：」 */
function summaryOf(conv: ConversationSummary, meId: number | null): string {
  const last = conv.last_message
  if (!last) {
    return '暂无消息，打个招呼吧'
  }
  const body = last.content_type === 'image' ? '[图片]' : (last.content ?? '')
  return last.sender_id === meId ? `我：${body}` : body
}
