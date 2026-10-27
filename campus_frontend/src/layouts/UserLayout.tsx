import { Suspense, useEffect } from 'react'
import { Link, NavLink, Outlet } from 'react-router-dom'
import {
  listConversations,
  CONVERSATIONS_FULL_SCAN_PAGE_SIZE,
} from '../api/conversations'
import { initSocketLifecycle, onSocketEvent, WS_EVENTS } from '../api/socket'
import { RouteLoading } from '../components/RouteLoading'
import { useAuthPhase, useAuthStore } from '../stores/authStore'
import { totalUnreadOf, useChatUnreadStore } from '../stores/chatUnreadStore'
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
  const user = useAuthStore((s) => s.user)
  const unreadCounts = useChatUnreadStore((s) => s.counts)
  const setUnreadCounts = useChatUnreadStore((s) => s.setCounts)
  const addUnreadOne = useChatUnreadStore((s) => s.addOne)
  const resetUnread = useChatUnreadStore((s) => s.reset)
  const isLoggedIn = phase !== 'guest'
  const isStudent = phase === 'student'
  const isAdmin = phase === 'admin'
  const totalUnread = totalUnreadOf(unreadCounts)
  const meId = user?.id ?? null

  // socket 生命周期挂 authStore（幂等，仅初始化一次；页面刷新后的持久化恢复即重连）
  useEffect(() => {
    initSocketLifecycle()
  }, [])

  // 未读角标全量路径：登录学生拉一次会话列表聚合；登出/管理员态清零
  useEffect(() => {
    if (!isStudent) {
      resetUnread()
      return
    }
    let cancelled = false
    // 「近似全量」首页聚合（CONVERSATIONS_FULL_SCAN_PAGE_SIZE 登记降级口径：
    // >100 会话时第 101+ 会话未读不进全量基线，message:new 增量路径仍会补齐）
    listConversations(1, CONVERSATIONS_FULL_SCAN_PAGE_SIZE)
      .then((data) => {
        if (cancelled) {
          return
        }
        const counts: Record<number, number> = {}
        for (const conv of data.items) {
          if (conv.unread_count > 0) {
            counts[conv.id] = conv.unread_count
          }
        }
        setUnreadCounts(counts)
      })
      .catch(() => {
        // 角标全量拉取失败不阻塞布局；增量路径仍可用，下次进入页面自愈
      })
    return () => {
      cancelled = true
    }
  }, [isStudent, setUnreadCounts, resetUnread])

  // 未读角标增量路径：对端新消息 +1（会话窗口内时由窗口 markRead 后清零，两路最终一致）
  useEffect(() => {
    if (meId == null) {
      return
    }
    const unsub = onSocketEvent(WS_EVENTS.NEW, (payload) => {
      if (payload.sender_id === meId) {
        // 自己发送的消息不计入自己的未读
        return
      }
      addUnreadOne(payload.conversation_id)
    })
    return () => {
      unsub()
    }
  }, [meId, addUnreadOne])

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
        <Suspense fallback={<RouteLoading />}>
          <Outlet />
        </Suspense>
      </main>

      <footer className="user-layout__footer">
        <p>校园二手交易平台 · 本校学生二手好物集市</p>
      </footer>
    </div>
  )
}
