import { useSyncExternalStore } from 'react'
import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type { UserProfile } from '../types'

/**
 * 路由四态（权限矩阵界面落点）：
 * - guest       游客：未持有令牌
 * - unverified  未认证用户：已登录且 auth_status != approved（学生）
 * - student     认证学生：已登录且 approved（学生）
 * - admin       管理员：role = admin
 */
export type AuthPhase = 'guest' | 'unverified' | 'student' | 'admin'

interface AuthState {
  token: string | null
  user: UserProfile | null
  identityVersion: number
  /** 登录成功：写入 access_token 与用户完整资料（LoginData.user） */
  setAuth: (token: string, user: UserProfile) => void
  /** 登录后局部刷新资料（改资料/头像/认证状态流转），令牌不变 */
  setUser: (user: UserProfile) => void
  clearAuth: () => void
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      token: null,
      user: null,
      identityVersion: 0,
      setAuth: (token, user) => set((state) => ({ token, user, identityVersion: state.identityVersion + 1 })),
      setUser: (user) => set((state) => ({ user,
        identityVersion: state.user?.id !== user.id || state.user?.role !== user.role
          ? state.identityVersion + 1 : state.identityVersion,
      })),
      clearAuth: () => set((state) => ({ token: null, user: null, identityVersion: state.identityVersion + 1 })),
    }),
    { name: 'campus-auth' },
  ),
)

function phaseOf(token: string | null, user: UserProfile | null): AuthPhase {
  if (!token || !user) return 'guest'
  if (user.role === 'admin') return 'admin'
  return user.auth_status === 'approved' ? 'student' : 'unverified'
}

/** 派生四态；认证状态与角色以接口返回的用户信息为准，不本地推测 */
const ORDER_CHECK_KEY = 'campus-order-manual-check'
const ORDER_CHECK_EVENT = 'campus-order-check-change'
/** 不记录账号、订单或商品，只保留中性的人工核查提醒。 */
export function setOrderCheckRequired(required: boolean): boolean {
  try {
    if (required) window.sessionStorage.setItem(ORDER_CHECK_KEY, '1')
    else window.sessionStorage.removeItem(ORDER_CHECK_KEY)
    window.dispatchEvent(new Event(ORDER_CHECK_EVENT))
    return true
  } catch { return false }
}
export function isOrderCheckRequired(): boolean {
  try { return window.sessionStorage.getItem(ORDER_CHECK_KEY) === '1' } catch { return true }
}
function subscribeOrderCheck(onChange: () => void): () => void {
  window.addEventListener(ORDER_CHECK_EVENT, onChange)
  return () => window.removeEventListener(ORDER_CHECK_EVENT, onChange)
}
export function useOrderCheckRequired(): boolean {
  return useSyncExternalStore(subscribeOrderCheck, isOrderCheckRequired, () => false)
}

let controllerChanged = false
if (typeof navigator !== 'undefined') {
  navigator.serviceWorker?.addEventListener('controllerchange', () => { controllerChanged = true })
}
function subscribeController(onChange: () => void): () => void {
  const listener = () => { controllerChanged = true; onChange() }
  navigator.serviceWorker?.addEventListener('controllerchange', listener)
  return () => navigator.serviceWorker?.removeEventListener('controllerchange', listener)
}

/** 保守门禁：不验证任何已有控制器；发生变更的页面必须关闭后重开。 */
export function usePrivacyReadAllowed(): boolean {
  return useSyncExternalStore(subscribeController, () => !controllerChanged && !navigator.serviceWorker?.controller, () => false)
}

export function useAuthPhase(): AuthPhase {
  const token = useAuthStore((s) => s.token)
  const user = useAuthStore((s) => s.user)
  return phaseOf(token, user)
}
