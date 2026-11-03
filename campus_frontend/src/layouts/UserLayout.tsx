import { Suspense, useEffect, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import {
  listConversations,
  listMessages,
  CONVERSATIONS_FULL_SCAN_PAGE_SIZE,
} from '../api/conversations'
import { ApiError } from '../api/http'
import { initSocketLifecycle, isSocketConnected, onSocketConnect, onSocketDisconnect, onSocketEvent, WS_EVENTS } from '../api/socket'
import { RouteLoading } from '../components/RouteLoading'
import { useAuthPhase, useAuthStore, useOrderCheckRequired, usePrivacyReadAllowed } from '../stores/authStore'
import { recheckUnknownConversation, totalUnreadOf, useChatUnreadStore } from '../stores/chatUnreadStore'
import './UserLayout.css'

/**
 * 前台布局：语义 landmark（header / main / footer）+ skip link。
 * 主内容锚点 <main id="main-content">，供跳过导航与 hash 定位。
 * 导航按四态收敛：登录后可见商品浏览入口；学生独占发布/我的商品/我的订单/收藏/消息。
 *
 * b4 聊天域：布局挂载即初始化 socket 生命周期（登录/恢复连接、登出断开）；
 * 「消息」导航携带未读总数角标（登录后全量拉取一次 + message:new 增量 + 读完清零）。
 */
export function UserLayout() {
  const phase = useAuthPhase()
  const { pathname } = useLocation()
  const privacyReadAllowed = usePrivacyReadAllowed()
  const orderCheckRequired = useOrderCheckRequired()
  const user = useAuthStore((s) => s.user)
  const identityVersion = useAuthStore((s) => s.identityVersion)
  const [unreadPending, setUnreadPending] = useState(false)
  const refreshUnreadRef = useRef<(() => void) | null>(null)
  const unreadCounts = useChatUnreadStore((s) => s.counts)
  const setUnreadCounts = useChatUnreadStore((s) => s.setCounts)
  const addUnreadOne = useChatUnreadStore((s) => s.addOne)
  const resetUnread = useChatUnreadStore((s) => s.reset)
  const isLoggedIn = phase !== 'guest'
  const isStudent = phase === 'student'
  const isAdmin = phase === 'admin'
  // 只拦截会渲染普通图片、订单或公开评价的已授权页面；登录及认证入口仍可用。
  const verifiedContent = isStudent || isAdmin
  const sensitivePath = pathname === '/profile' ? isLoggedIn : verifiedContent &&
    (pathname === '/' || /^\/(products|search|publish|my|orders|chat|users)(\/|$)/.test(pathname))
  const totalUnread = totalUnreadOf(unreadCounts)
  const meId = user?.id ?? null

  // socket 生命周期挂 authStore（幂等，仅初始化一次；页面刷新后的持久化恢复即重连）
  useEffect(() => {
    initSocketLifecycle()
  }, [])

  // 未读角标全量路径：登录学生拉一次会话列表聚合；登出/管理员态清零
  useEffect(() => {
    resetUnread()
    if (!isStudent) return
    let cancelled = false
    let sequence = 0
    const refresh = () => {
      const request = ++sequence
      const revision = useChatUnreadStore.getState().revision
      setUnreadPending(true)
      listConversations(1, CONVERSATIONS_FULL_SCAN_PAGE_SIZE).then((data) => {
        if (cancelled || request !== sequence) return
        if (revision !== useChatUnreadStore.getState().revision) { refresh(); return }
        const counts: Record<number, number> = {}
        for (const conv of data.items) if (conv.unread_count > 0) counts[conv.id] = conv.unread_count
        setUnreadCounts(counts)
        setUnreadPending(false)
      }).catch(() => { if (!cancelled && request === sequence) setUnreadPending(true) })
    }
    refreshUnreadRef.current = refresh
    refresh()
    const offConnect = onSocketConnect(refresh)
    const offDisconnect = onSocketDisconnect(() => { sequence += 1; useChatUnreadStore.getState().suspend(); setUnreadPending(true) })
    const onVisible = () => { if (document.visibilityState === 'visible') refresh() }
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      cancelled = true
      if (refreshUnreadRef.current === refresh) refreshUnreadRef.current = null
      offConnect(); offDisconnect(); document.removeEventListener('visibilitychange', onVisible)
    }
  }, [isStudent, identityVersion, setUnreadCounts, resetUnread])

  // 未读角标增量路径：对端新消息 +1（会话窗口内时由窗口 markRead 后清零，两路最终一致）
  useEffect(() => {
    if (meId == null) {
      return
    }
    const unsub = onSocketEvent(WS_EVENTS.NEW, (payload) => {
      if (useAuthStore.getState().identityVersion !== identityVersion || !isSocketConnected() || payload.sender_id === meId) {
        // 自己发送的消息不计入自己的未读
        return
      }
      const id = payload.conversation_id
      const state = useChatUnreadStore.getState()
      if (state.readable[id] === true) { addUnreadOne(id); return }
      // 明确关闭后不能由帧自行复活；未知会话只进行权威历史重查。
      recheckUnknownConversation(id, async () => {
        try {
          const data = await listMessages(id, 1, 1)
          if (!data || !Array.isArray(data.items)) throw new Error('消息响应无效')
          return 'readable'
        } catch (error) {
          if (error instanceof ApiError && error.status === 404 && error.code === 9002) return 'not-found'
          throw error
        }
      }, () => useAuthStore.getState().identityVersion === identityVersion && isSocketConnected(),
      () => refreshUnreadRef.current?.())
    })
    return () => {
      unsub()
    }
  }, [meId, identityVersion, addUnreadOne])

  return (
    <div className="user-layout">
      <a className="skip-link" href="#main-content">
        跳到主内容
      </a>

      <header className="user-layout__header">
        <div className="user-layout__header-inner">
          <Link to="/" className="user-layout__brand">
            <img src="/favicon.svg" alt="" width="28" height="28" />
            <span>校园二手交易平台</span>
          </Link>

          <nav className="user-layout__nav" aria-label="主导航">
            <ul>
              <li>
                <NavLink to="/" end>
                  首页
                </NavLink>
              </li>
              {isLoggedIn && (
                <li>
                  <NavLink to="/products">商品列表</NavLink>
                </li>
              )}
              {isLoggedIn && (
                <li>
                  <NavLink to="/search">搜索</NavLink>
                </li>
              )}
              {isStudent && (
                <li>
                  <NavLink to="/publish">发布</NavLink>
                </li>
              )}
              {isStudent && (
                <li>
                  <NavLink to="/my/products">我的商品</NavLink>
                </li>
              )}
              {isStudent && (
                <li>
                  <NavLink to="/orders">我的订单</NavLink>
                </li>
              )}
              {isStudent && (
                <li>
                  <NavLink to="/my/favorites">收藏</NavLink>
                </li>
              )}
              {isStudent && (
                <li>
                  <NavLink to="/chat">
                    消息
                    {unreadPending && <span>（未读待更新）</span>}
                    {totalUnread > 0 && (
                      <span className="user-layout__badge">
                        {totalUnread > 99 ? '99+' : totalUnread}
                      </span>
                    )}
                  </NavLink>
                </li>
              )}
              {isLoggedIn && !isStudent && (
                <li>
                  <NavLink to="/certification">校园认证</NavLink>
                </li>
              )}
              {isLoggedIn && (
                <li>
                  <NavLink to="/profile">个人中心</NavLink>
                </li>
              )}
              {isAdmin && (
                <li>
                  <NavLink to="/admin">管理后台</NavLink>
                </li>
              )}
            </ul>
          </nav>

          <div className="user-layout__actions">
            {isLoggedIn ? (
              <span className="user-layout__user">{user?.nickname}</span>
            ) : (
              <Link to="/login" className="user-layout__login">
                登录
              </Link>
            )}
          </div>
        </div>
      </header>

      <main id="main-content" className="user-layout__main" tabIndex={-1}>
        {orderCheckRequired && <p role="alert">若下单结果未确定，请勿重复提交；请使用原账号重新登录并完成所需认证后查看我买到的订单。</p>}
        {sensitivePath && !privacyReadAllowed ? (
          <section role="alert">
            <h1>暂无法安全读取页面</h1>
            <p>当前页面存在不受信任的离线控制或控制器已变化，请关闭此页面并使用无离线控制的新页面重试。</p>
          </section>
        ) : (
          <Suspense fallback={<RouteLoading />}>
            <Outlet key={identityVersion} />
          </Suspense>
        )}
      </main>

      <footer className="user-layout__footer">
        <p>校园二手交易平台 · 本校学生二手好物集市</p>
      </footer>
    </div>
  )
}
