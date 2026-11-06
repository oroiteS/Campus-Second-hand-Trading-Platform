import type { Role } from '../types'

/** 仅按冻结协议能确定的 operation/status/code/message 与角色归类。 */
export interface ErrorContext {
  operation: string
  status: number | undefined
  code: number
  message: string
  role: Role | null | undefined
}

const ORDER_WRITES = new Set(['createPayIntent', 'getPayStatus', 'completeOrder', 'cancelOrder', 'reviewOrder'])
const ADMIN_OPERATIONS = new Set(['listAdminCertifications', 'reviewAdminCertification', 'listAdminUsers',
  'setAdminUserStatus', 'revokeAdminUserCertification', 'listAdminProducts', 'takedownAdminProduct',
  'deleteAdminProduct', 'listAdminSchools', 'createAdminSchool', 'updateAdminSchool', 'importAdminSchools',
  'listAdminCategories', 'createAdminCategory', 'updateAdminCategory', 'getAdminStatsOverview',
  'getAdminStatsTrend', 'listAdminLogs'])
const ADMIN_DENIALS: Readonly<Record<string, readonly string[]>> = {
  createProduct: ['管理员无交易能力，不能发布商品'],
  updateProduct: ['管理员无交易能力，不能编辑商品'],
  favoriteProduct: ['管理员无交易能力，不能收藏商品'],
  unfavoriteProduct: ['管理员无交易能力，不能取消收藏'],
  listMyFavorites: ['管理员无交易能力，不能查看收藏列表'],
  uploadImage: ['管理员无交易能力，不能上传商品图片', '管理员无交易能力，不能上传聊天图片'],
  createOrder: ['管理员无交易能力，不能下单'],
  listOrders: ['管理员无交易能力，不能查看订单'],
  getOrderDetail: ['管理员无交易能力，不能查看订单'],
  listConversations: ['管理员无聊天能力，不能查看会话列表'],
  createConversation: ['管理员无聊天能力，不能发起会话'],
  listConversationMessages: ['管理员无聊天能力，不能查看聊天记录'],
  submitAuthApplication: ['管理员账号无需校园认证'],
}

/** 五订单入口优先固定冲突语义；其余仅明确管理员准入错误统一文案。 */
export function errorText({ operation, status, code, message, role }: ErrorContext): string {
  if (ORDER_WRITES.has(operation) && status === 409 && code === 9003) {
    if (message !== '订单当前不可操作，请稍后刷新重试') console.warn('订单冲突文案与冻结契约不一致')
    return '订单当前不可操作，请稍后刷新重试'
  }
  if (role === 'admin' && status === 403 && code === 1005 && message === '需要管理员权限' && ADMIN_OPERATIONS.has(operation)) {
    return '管理员账号无该操作权限'
  }
  if (role === 'admin' && status === 409 && code === 9003 && ADMIN_DENIALS[operation]?.includes(message)) {
    return '管理员账号无该操作权限'
  }
  return message
}
