import { serverDisconnect } from './socket'
import { blocklistMockCurrentToken, setMockAccountStatus, setMockAuthStatus } from './users'
import type { UserProfile } from '../../types'

/** 仅在开发构建的 mock 连接中安装；不是业务协议。 */
export function installDevBridge(): void {
  if (!import.meta.env.DEV) return
  Object.assign(window, {
    __b5mock: {
      ban: (userId: number) => setMockAccountStatus(userId, 'banned'),
      unban: (userId: number) => setMockAccountStatus(userId, 'active'),
      setAuthStatus: (userId: number, status: UserProfile['auth_status']) =>
        setMockAuthStatus(userId, status),
      blocklistCurrentToken: blocklistMockCurrentToken,
      serverDisconnect,
    },
  })
}
