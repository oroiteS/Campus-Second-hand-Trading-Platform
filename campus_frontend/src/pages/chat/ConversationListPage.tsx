import { Pagination } from 'antd'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { listConversations } from '../../api/conversations'
import { isSocketConnected, onSocketConnect, onSocketDisconnect, onSocketEvent, presenceLabel, WS_EVENTS, type WsNewMessagePayload } from '../../api/socket'
import { OnlineDot } from '../../components/OnlineDot'
import { PageHeader } from '../../components/PageHeader'
import { StateView } from '../../components/StateView'
import { ForbiddenPage } from '../../pages/ForbiddenPage'
import { useQueryList } from '../../hooks/useQueryList'
import { useAuthPhase, useAuthStore } from '../../stores/authStore'
import { useChatUnreadStore } from '../../stores/chatUnreadStore'
import type { ConversationSummary, Paginated } from '../../types'
import { formatRelativeTime } from './chatTime'
import './chat.css'

const PAGE_SIZE = 20

/**
 * 会话列表页（/chat，FR-CHT-07）：
 * - 卡片：对方展示名 + 最后一条摘要（文本单行截断 / 图片「[图片]」）+ 相对时间
 *   + 未读数角标 + 在线点（presence:update 实时，null 未知灰「?」）；
 * - `message:new` 未在窗口时角标 +1 并置顶（增量路径；分页/重挂载走全量刷新，两路最终一致）；
 * - 空会话排最后（mock 同构三键排序）；空态引导去商品页联系卖家。
 */
export function ConversationListPage() {
  const phase = useAuthPhase()
  const identityVersion = useAuthStore((state) => state.identityVersion)
  const readableRevision = useChatUnreadStore((state) => state.readableRevision)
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

  return <ConversationList key={`${identityVersion}-${readableRevision}`} />
}

function ConversationList() {
  const [page, setPage] = useState(1)
  const meId = useAuthStore((s) => s.user?.id ?? null)
  const readable = useChatUnreadStore((state) => state.readable)
  const readableRevision = useChatUnreadStore((state) => state.readableRevision)

  const fetchPage = useCallback((): Promise<Paginated<ConversationSummary>> => {
    return listConversations(page, PAGE_SIZE)
  }, [page])

  const { data, loading, error, fetching, retry } = useQueryList(fetchPage)

  // 实时层：以「增量补丁」承接 NEW（键 = 所基于的全量响应引用；翻页/刷新后引用
  // 变化即自动回落全量数据，增量与全量两条路径最终一致）
  const [live, setLive] = useState<{
    source: Paginated<ConversationSummary> | null
    items: ConversationSummary[]
  } | null>(null)
  const [presence, setPresence] = useState<Record<number, { online: boolean; observedAt: number; revision: number }>>({})
  const observation = (id: number) => presence[id]?.revision === readableRevision ? presence[id] : undefined

  const dataRef = useRef<Paginated<ConversationSummary> | null>(null)
  const effectiveItemsRef = useRef<ConversationSummary[]>([])
  useEffect(() => {
    dataRef.current = data
  }, [data])

  const items = (live && live.source === data ? live.items : (data?.items ?? []))
    .filter((item) => readable[item.id] !== false)

  useEffect(() => {
    effectiveItemsRef.current = items
  })

  useEffect(() => {
    if (meId == null) {
      return
    }
    const unsubNew = onSocketEvent(WS_EVENTS.NEW, (payload: WsNewMessagePayload) => {
      if (!isSocketConnected() || payload.sender_id === meId) {
        // 自己发送的消息不计入自己的未读（sender 维度判定）
        return
      }
      if (useChatUnreadStore.getState().readable[payload.conversation_id] !== true) {
        retry()
        return
      }
      const known = effectiveItemsRef.current.some((conv) => conv.id === payload.conversation_id)
      if (!known) {
        // 未知会话（如新会话来了首条消息）→ 全量刷新兜底，与增量路径最终一致
        retry()
        return
      }
      const source = dataRef.current
      setLive((prev) => {
        const base = prev && prev.source === source ? prev.items : effectiveItemsRef.current
        const index = base.findIndex((conv) => conv.id === payload.conversation_id)
        if (index === -1) {
          return prev && prev.source === source
            ? prev
            : { source, items: base }
        }
        const target = base[index]
        if (!target) {
          return { source, items: base }
        }
        const updated: ConversationSummary = {
          ...target,
          last_message: {
            message_id: payload.message_id,
            sender_id: payload.sender_id,
            content_type: payload.content_type,
            content: payload.content,
            image: payload.image,
            created_at: payload.created_at,
          },
          unread_count: target.unread_count + 1,
        }
        const next = [...base]
        next.splice(index, 1)
        next.unshift(updated)
        return { source, items: next }
      })
    })
    const unsubPresence = onSocketEvent(WS_EVENTS.PRESENCE, (payload) => {
      if (!isSocketConnected() || !effectiveItemsRef.current.some((conv) => conv.peer.id === payload.user_id &&
          useChatUnreadStore.getState().readable[conv.id] === true)) return
      const received = { online: payload.online, observedAt: Date.now(), revision: useChatUnreadStore.getState().readableRevision }
      setPresence((prev) => ({ ...prev, [payload.user_id]: received }))
    })
    const offDisconnect = onSocketDisconnect(() => { setPresence({}); setLive(null) })
    const offConnect = onSocketConnect(() => { setLive(null); retry() })
    const onVisible = () => { if (document.visibilityState === 'visible') { setLive(null); retry() } }
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      unsubNew()
      unsubPresence()
      offDisconnect()
      offConnect()
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [meId, retry])

  return (
    <div className="page-container">
      <PageHeader title="消息" description="与本校同学的会话，支持未读提醒与在线状态" />

      <StateView
        loading={loading}
        error={error}
        onRetry={retry}
        empty={items.length === 0 && !fetching}
        emptyDescription="暂无会话，去商品页联系卖家吧"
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
                    `，${presenceLabel(observation(conv.peer.id)?.online ?? null, observation(conv.peer.id)?.observedAt)}`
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
                    <OnlineDot online={observation(conv.peer.id)?.online ?? null} observedAt={observation(conv.peer.id)?.observedAt} />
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
