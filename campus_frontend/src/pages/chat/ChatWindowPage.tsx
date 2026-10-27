import { Button, Result } from 'antd'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, Navigate, useLocation, useNavigate, useParams } from 'react-router-dom'
import {
  listConversations,
  listMessages,
  markRead,
  CONVERSATIONS_FULL_SCAN_PAGE_SIZE,
} from '../../api/conversations'
import { ApiError } from '../../api/http'
import {
  emitSocketEvent,
  onSocketEvent,
  WS_EVENTS,
  type WsAckPayload,
  type WsErrorPayload,
  type WsNewMessagePayload,
  type WsPresencePayload,
  type WsReadSyncPayload,
} from '../../api/socket'
import { uploadImage } from '../../api/uploads'
import { ChatBubble, type ChatDeliveryStatus } from '../../components/ChatBubble'
import { OnlineDot } from '../../components/OnlineDot'
import { StateView } from '../../components/StateView'
import { useAuthPhase, useAuthStore } from '../../stores/authStore'
import { useChatUnreadStore } from '../../stores/chatUnreadStore'
import type { ChatMessage, ChatContentType, ConversationSummary, ImageRef } from '../../types'
import { errorMessage, isTokenInvalidError } from '../../utils/apiError'
import { ForbiddenPage } from '../../pages/ForbiddenPage'
import './chat.css'

const PAGE_SIZE = 20
const MAX_TEXT_LENGTH = 2000
/** 距底部小于该值视为「贴底」，新消息自动滚动；上翻即暂停 */
const STICK_BOTTOM_THRESHOLD = 80

/** 窗口内消息（历史消息 + 乐观占位统一形态，正序渲染） */
interface WindowMessage {
  key: string
  /** 服务端消息 id；乐观占位为 null */
  id: number | null
  clientMsgId: string | null
  senderId: number
  contentType: ChatContentType
  content: string | null
  image: ImageRef | null
  createdAt: string
  readAt: string | null
  status: ChatDeliveryStatus
  errorText: string | null
}

/**
 * 聊天窗口页（/chat/:id）：
 * - 进窗即 conversation:join（幂等）+ markRead 上报（未读清零）；
 * - 历史分页倒序数据反转为正序渲染，「加载更早消息」向上翻页且保持视口位置不跳动；
 * - 发送：client_msg_id = crypto.randomUUID() 乐观占位三态（pending → ACK 落定 /
 *   message:error 就地标红 role="alert"），连续发送一一对应；
 * - conversation:read（READ_SYNC）→ 自己发送且 ≤ 已读截止的消息勾选已读；
 * - message:new 自动滚动到底部（用户上翻时暂停，scrollTop 阈值判定）；
 * - Enter 发送 / Shift+Enter 换行；卸载清理全部 socket 绑定与滚动监听。
 */
export function ChatWindowPage() {
  const phase = useAuthPhase()
  const location = useLocation()
  const { id } = useParams()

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

  const conversationId = Number(id)
  if (!Number.isInteger(conversationId) || conversationId <= 0) {
    return (
      <div className="page-container">
        <Result status="404" title="404" subTitle="会话不存在或无权访问" />
      </div>
    )
  }

  // key = conversationId：路由内切换会话时整组件重挂载，乐观状态零残留（不串会话）
  return <ChatWindow key={conversationId} conversationId={conversationId} />
}

function ChatWindow({ conversationId }: { conversationId: number }) {
  const navigate = useNavigate()
  const meId = useAuthStore((s) => s.user?.id ?? null)
  const clearUnread = useChatUnreadStore((s) => s.clearOne)

  const [messages, setMessages] = useState<WindowMessage[] | null>(null)
  const [loading, setLoading] = useState(true)
  const [notFound, setNotFound] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [page, setPage] = useState(1)
  const [pages, setPages] = useState(1)
  const [loadingEarlier, setLoadingEarlier] = useState(false)

  const [peer, setPeer] = useState<ConversationSummary | null>(null)
  const [peerPresence, setPeerPresence] = useState<boolean | null>(null)

  const [input, setInput] = useState('')
  const [uploadBusy, setUploadBusy] = useState(false)
  /** 输入区上方就地提示（上传失败 / 已读上报失败；role="alert"） */
  const [notice, setNotice] = useState<string | null>(null)

  const listRef = useRef<HTMLOListElement>(null)
  const stickToBottomRef = useRef(true)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const initialMarkReadDoneRef = useRef(false)

  /** 上报已读并清零导航角标；initial = 进窗首次（失败用户可见） */
  const reportRead = useCallback(
    (initial: boolean) => {
      markRead(conversationId)
        .then(() => {
          clearUnread(conversationId)
        })
        .catch((err: unknown) => {
          if (isTokenInvalidError(err)) {
            return
          }
          if (initial) {
            setNotice(errorMessage(err, '已读上报失败，未读数将在下次进入时同步'))
          }
        })
    },
    [conversationId, clearUnread],
  )

  // ---- 初始加载：JOIN + 首页历史（反转正序）+ markRead + 会话摘要（peer 展示） ----
  useEffect(() => {
    // 进窗即加入房间（幂等 no-op；重复挂载无害）
    emitSocketEvent(WS_EVENTS.JOIN, { conversation_id: conversationId })

    let cancelled = false
    listMessages(conversationId, 1, PAGE_SIZE)
      .then((data) => {
        if (cancelled) {
          return
        }
        setPage(data.page)
        setPages(data.pages)
        setMessages(data.items.slice().reverse().map(toWindowMessage))
        // 历史就绪后上报已读（缺省 = 最新消息；空会话无消息可报，对端首条回复经 NEW 增量路径覆盖）
        if (data.items.length > 0 && !initialMarkReadDoneRef.current) {
          initialMarkReadDoneRef.current = true
          reportRead(true)
        }
      })
      .catch((err: unknown) => {
        if (cancelled) {
          return
        }
        if (err instanceof ApiError && err.code === 9002) {
          setNotFound(true)
        } else if (!isTokenInvalidError(err)) {
          setError(errorMessage(err, '消息加载失败，请稍后重试'))
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false)
        }
      })

    // peer 摘要（头部展示名/头像/在线点）：契约无会话详情单接口，以「近似全量」首页一次定位
    // （CONVERSATIONS_FULL_SCAN_PAGE_SIZE 登记降级口径：>100 会话时头部降级「会话」，收发不受影响）
    listConversations(1, CONVERSATIONS_FULL_SCAN_PAGE_SIZE)
      .then((data) => {
        if (cancelled) {
          return
        }
        setPeer(data.items.find((conv) => conv.id === conversationId) ?? null)
      })
      .catch(() => {
        // peer 未知时头部降级展示「会话」，消息收发不受影响
      })

    return () => {
      cancelled = true
    }
  }, [conversationId, reportRead])

  // ---- socket 事件订阅（卸载全部解绑） ----
  useEffect(() => {
    if (meId == null) {
      return
    }
    const unsubs: Array<() => void> = []

    unsubs.push(
      onSocketEvent(WS_EVENTS.ACK, (payload: WsAckPayload) => {
        if (payload.conversation_id !== conversationId) {
          return
        }
        setMessages((prev) =>
          (prev ?? []).map((item) =>
            item.clientMsgId === payload.client_msg_id && item.status === 'pending'
              ? {
                  ...item,
                  // key 保持 local-${clientMsgId} 不随落定更换（client_msg_id 发送即存在、
                  // 全生命周期不变）：落定只更新数据不换 key，气泡组件不卸载重建
                  // （图片消息 <img> 不闪重载）；UUID 天然唯一，连续发送 key 不冲突
                  id: payload.message_id,
                  createdAt: payload.created_at,
                  status: 'confirmed',
                }
              : item,
          ),
        )
      }),
    )

    unsubs.push(
      onSocketEvent(WS_EVENTS.ERROR, (payload: WsErrorPayload) => {
        if (payload.client_msg_id == null || payload.conversation_id !== conversationId) {
          return
        }
        // 只标红 client_msg_id 对应的一条（连续发送竞态一一对应）
        setMessages((prev) =>
          (prev ?? []).map((item) =>
            item.clientMsgId === payload.client_msg_id && item.status === 'pending'
              ? { ...item, status: 'failed', errorText: payload.message }
              : item,
          ),
        )
      }),
    )

    unsubs.push(
      onSocketEvent(WS_EVENTS.NEW, (payload: WsNewMessagePayload) => {
        if (payload.conversation_id !== conversationId || payload.sender_id === meId) {
          return
        }
        setMessages((prev) => [
          ...(prev ?? []),
          {
            key: `server-${payload.message_id}`,
            id: payload.message_id,
            clientMsgId: null,
            senderId: payload.sender_id,
            contentType: payload.content_type,
            content: payload.content,
            image: payload.image,
            createdAt: payload.created_at,
            readAt: null,
            status: 'confirmed',
            errorText: null,
          },
        ])
        // 窗口内新到消息立即上报已读（含空会话首条对端回复：进窗时无历史可报，
        // 此处不设闸门条件，否则空会话场景角标 +1 永不清零；增量失败静默，下次进入自愈）
        reportRead(false)
      }),
    )

    unsubs.push(
      onSocketEvent(WS_EVENTS.READ_SYNC, (payload: WsReadSyncPayload) => {
        if (payload.conversation_id !== conversationId || payload.reader_id === meId) {
          return
        }
        // 对端已读：自己发送且 id ≤ 已读截止 → 勾选已读
        setMessages((prev) =>
          (prev ?? []).map((item) =>
            item.senderId === meId &&
            item.id != null &&
            item.id <= payload.last_read_message_id &&
            item.readAt == null
              ? { ...item, readAt: payload.read_at }
              : item,
          ),
        )
      }),
    )

    const peerId = peer?.peer.id ?? null
    unsubs.push(
      onSocketEvent(WS_EVENTS.PRESENCE, (payload: WsPresencePayload) => {
        if (peerId == null || payload.user_id !== peerId) {
          return
        }
        setPeerPresence(payload.online)
      }),
    )

    return () => {
      for (const unsub of unsubs) {
        unsub()
      }
    }
  }, [meId, conversationId, peer?.peer.id, reportRead])

  // ---- 滚动：贴底判定监听 + 新消息自动滚动（上翻暂停） ----
  // 消息列表随 StateView 条件渲染（loading / error / 空态期间 children 不挂载，listRef 为 null），
  // 依赖这些条件：loading 结束或空态解除后重试挂载；依赖 [] 时首挂载拿不到 listRef 且不再重试，
  // 监听永不挂载 → stick 恒 true → 上翻被强制拉底
  const listEmpty = messages == null || messages.length === 0
  useEffect(() => {
    const element = listRef.current
    if (!element) {
      return
    }
    const onScroll = () => {
      stickToBottomRef.current =
        element.scrollHeight - element.scrollTop - element.clientHeight < STICK_BOTTOM_THRESHOLD
    }
    element.addEventListener('scroll', onScroll, { passive: true })
    return () => {
      element.removeEventListener('scroll', onScroll)
    }
  }, [loading, listEmpty])

  const scrollToBottom = () => {
    const element = listRef.current
    if (element) {
      element.scrollTop = element.scrollHeight
    }
  }

  // messages 变化且贴底 → 自动滚到底（初始加载后首次到底；上翻中不打扰）
  useEffect(() => {
    if (messages != null && stickToBottomRef.current) {
      scrollToBottom()
    }
  }, [messages])

  // ---- 发送（文本 Enter / 图片经上传） ----
  function pushOptimistic(
    clientMsgId: string,
    contentType: ChatContentType,
    content: string | null,
    image: ImageRef | null,
  ): void {
    setMessages((prev) => [
      ...(prev ?? []),
      {
        key: `local-${clientMsgId}`,
        id: null,
        clientMsgId,
        senderId: meId ?? -1,
        contentType,
        content,
        image,
        createdAt: new Date().toISOString(),
        readAt: null,
        status: 'pending',
        errorText: null,
      },
    ])
    setNotice(null)
  }

  function sendText(): void {
    const text = input.trim()
    if (!text || text.length > MAX_TEXT_LENGTH) {
      return
    }
    const clientMsgId = crypto.randomUUID()
    pushOptimistic(clientMsgId, 'text', text, null)
    emitSocketEvent(WS_EVENTS.SEND, {
      client_msg_id: clientMsgId,
      conversation_id: conversationId,
      content: text,
      content_type: 'text',
      image_id: null,
    })
    setInput('')
  }

  function handleKeyDown(event: React.KeyboardEvent<HTMLTextAreaElement>): void {
    // Enter 发送 / Shift+Enter 换行；输入法选字回车不触发
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      sendText()
    }
  }

  function handlePickImage(event: React.ChangeEvent<HTMLInputElement>): void {
    const file = event.target.files?.[0]
    event.target.value = '' // 允许重复选择同一文件
    if (!file || uploadBusy) {
      return
    }
    setUploadBusy(true)
    uploadImage(file, 'image_message')
      .then((imageRef) => {
        const clientMsgId = crypto.randomUUID()
        pushOptimistic(clientMsgId, 'image', null, imageRef)
        emitSocketEvent(WS_EVENTS.SEND, {
          client_msg_id: clientMsgId,
          conversation_id: conversationId,
          content: null,
          content_type: 'image',
          image_id: imageRef.id,
        })
      })
      .catch((err: unknown) => {
        if (!isTokenInvalidError(err)) {
          setNotice(errorMessage(err, '图片上传失败，请稍后重试'))
        }
      })
      .finally(() => {
        setUploadBusy(false)
      })
  }

  // ---- 加载更早消息（向上翻页；保持视口位置不跳动） ----
  function loadEarlier(): void {
    if (loadingEarlier || page >= pages) {
      return
    }
    setLoadingEarlier(true)
    const element = listRef.current
    const prevHeight = element?.scrollHeight ?? 0
    const prevTop = element?.scrollTop ?? 0
    listMessages(conversationId, page + 1, PAGE_SIZE)
      .then((data) => {
        setPage(data.page)
        setPages(data.pages)
        // 窗口期间新到消息会使倒序分页边界右移：prepend 前按服务端 id 去重，避免与已加载头部重叠
        setMessages((prev) => {
          const prevIds = new Set(
            (prev ?? []).map((item) => item.id).filter((id): id is number => id != null),
          )
          const earlier = data.items
            .filter((message) => !prevIds.has(message.id))
            .slice()
            .reverse()
            .map(toWindowMessage)
          return [...earlier, ...(prev ?? [])]
        })
        // prepend 后恢复视口锚点（新增内容高度差）
        requestAnimationFrame(() => {
          const el = listRef.current
          if (el) {
            el.scrollTop = el.scrollHeight - prevHeight + prevTop
          }
        })
      })
      .catch((err: unknown) => {
        if (!isTokenInvalidError(err)) {
          setNotice(errorMessage(err, '更早消息加载失败，请稍后重试'))
        }
      })
      .finally(() => {
        setLoadingEarlier(false)
      })
  }

  if (notFound) {
    return (
      <div className="page-container">
        <Result
          status="404"
          title="404"
          subTitle="会话不存在或无权访问"
          extra={
            <Button type="primary" onClick={() => navigate('/chat', { replace: true })}>
              返回会话列表
            </Button>
          }
        />
      </div>
    )
  }

  const items = messages ?? []
  const canSend = input.trim().length > 0 && input.length <= MAX_TEXT_LENGTH

  return (
    <div className="page-container">
      <header className="chat-window__header">
        <Link to="/chat" className="chat-window__back">
          ← 消息
        </Link>
        <span className="chat-window__peer">
          {peer?.peer.avatar ? (
            <img
              className="chat-window__peer-avatar"
              src={peer.peer.avatar.url}
              alt={`${peer.peer.nickname}的头像`}
              loading="lazy"
              decoding="async"
            />
          ) : (
            <span className="chat-window__peer-fallback" aria-hidden="true">
              {(peer?.peer.nickname ?? '会').slice(0, 1)}
            </span>
          )}
          <span className="chat-window__peer-name">{peer?.peer.display_name ?? '会话'}</span>
          <OnlineDot online={peerPresence} />
        </span>
      </header>

      <StateView
        loading={loading}
        error={error}
        onRetry={() => {
          setLoading(true)
          setError(null)
          listMessages(conversationId, 1, PAGE_SIZE)
            .then((data) => {
              setPage(data.page)
              setPages(data.pages)
              setMessages(data.items.slice().reverse().map(toWindowMessage))
            })
            .catch((err: unknown) => {
              if (err instanceof ApiError && err.code === 9002) {
                setNotFound(true)
              } else if (!isTokenInvalidError(err)) {
                setError(errorMessage(err, '消息加载失败，请稍后重试'))
              }
            })
            .finally(() => {
              setLoading(false)
            })
        }}
        empty={!loading && !error && items.length === 0}
        emptyDescription="还没有聊天记录，发送第一条消息吧"
      >
        <div className="chat-window">
          {page < pages && (
            <div className="chat-window__earlier">
              <Button size="small" loading={loadingEarlier} onClick={loadEarlier}>
                加载更早消息
              </Button>
            </div>
          )}
          <ol
            className="chat-window__list"
            ref={listRef}
            role="log"
            aria-live="polite"
            aria-relevant="additions"
            aria-label={`与 ${peer?.peer.display_name ?? '对方'} 的消息记录`}
          >
            {items.map((item) => (
              <ChatBubble
                key={item.key}
                mine={item.senderId === meId}
                contentType={item.contentType}
                content={item.content}
                image={item.image}
                createdAt={item.createdAt}
                status={item.status}
                read={item.readAt != null}
                failureText={item.errorText}
              />
            ))}
          </ol>

          <div className="chat-window__composer">
            {notice && (
              <p className="form-field__error" role="alert">
                {notice}
              </p>
            )}
            <div className="chat-window__input-row">
              <label className="chat-window__label" htmlFor="chat-window-input">
                消息输入
              </label>
              <textarea
                id="chat-window-input"
                className="chat-window__input"
                value={input}
                maxLength={MAX_TEXT_LENGTH}
                rows={2}
                placeholder="输入消息，Enter 发送 / Shift+Enter 换行"
                onChange={(event) => {
                  setInput(event.target.value)
                }}
                onKeyDown={handleKeyDown}
                aria-describedby="chat-window-counter"
              />
              <div className="chat-window__actions">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  hidden
                  onChange={handlePickImage}
                />
                <Button onClick={() => fileInputRef.current?.click()} loading={uploadBusy}>
                  图片
                </Button>
                <Button
                  type="primary"
                  className="chat-window__send"
                  disabled={!canSend}
                  onClick={sendText}
                >
                  发送
                </Button>
              </div>
            </div>
            <p className="chat-window__counter" id="chat-window-counter">
              {input.length}/{MAX_TEXT_LENGTH}
            </p>
          </div>
        </div>
      </StateView>
    </div>
  )
}

/** 契约 ChatMessage（倒序页内元素）→ 窗口消息形态 */
function toWindowMessage(message: ChatMessage): WindowMessage {
  return {
    key: `server-${message.id}`,
    id: message.id,
    clientMsgId: null,
    senderId: message.sender_id,
    contentType: message.content_type,
    content: message.content ?? null,
    image: message.image ?? null,
    createdAt: message.created_at,
    readAt: message.read_at ?? null,
    status: 'confirmed',
    errorText: null,
  }
}
