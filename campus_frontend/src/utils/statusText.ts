import type { components } from '../api/types'
import type {
  AuthStatus,
  EmbeddingHealth,
  OrderStatus,
  PaymentChannel,
  PaymentStatus,
  ProductCondition,
  ProductStatus,
  Role,
} from '../types'

/**
 * 枚举值一律英文小写（契约值域），中文仅做展示映射，不得改写值本身。
 */
export const AUTH_STATUS_TEXT: Record<AuthStatus, string> = {
  unverified: '未认证',
  pending: '审核中',
  approved: '已通过',
  rejected: '已驳回',
}

export const ROLE_TEXT: Record<Role, string> = {
  student: '学生',
  admin: '管理员',
}

export const EMBEDDING_MODE_TEXT: Record<Exclude<EmbeddingHealth['mode'], null>, string> = {
  cloud: '云端模式',
  local: '本地兜底',
}

/** 成色 5 档（契约 ProductCondition description 中文文案） */
export const CONDITION_TEXT: Record<ProductCondition, string> = {
  brand_new: '全新',
  as_new: '99 新',
  excellent: '九成新',
  good: '八成新',
  fair: '七成新及以下',
}

/** 商品状态（契约 ProductStatus；deleted 仅内部态，界面不展示已删条目） */
export const PRODUCT_STATUS_TEXT: Record<ProductStatus, string> = {
  on_sale: '在售',
  trading: '交易中',
  sold: '已售',
  off_sale: '已下架',
  deleted: '已删除',
}

export const MODERATION_STATUS_TEXT: Record<components['schemas']['ModerationStatus'], string> = {
  normal: '正常', pending_review: '待复核', handled: '已处置',
}

export const USER_ACCOUNT_STATUS_TEXT: Record<components['schemas']['UserAccountStatus'], string> = {
  active: '正常', banned: '已封禁',
}

export const ADMIN_LOG_TARGET_TEXT: Record<components['schemas']['AdminLogItem']['target_type'], string> = {
  certification: '认证', user: '用户', product: '商品', school: '学校', category: '分类', import: '学校导入',
}

export const ADMIN_LOG_ACTION_TEXT: Record<components['schemas']['AdminLogItem']['action'], string> = {
  approve: '通过', reject: '驳回', ban: '封禁', unban: '解封', revoke_cert: '撤销认证',
  force_off: '强制下架', restore: '恢复', dismiss: '误报放行', delete_product: '删除商品',
  school_create: '新建学校', school_update: '更新学校', category_create: '新建分类',
  category_update: '更新分类', import_schools: '导入学校',
}

// ---- 交易域（b3 · 契约 0.4.0；中文仅展示映射，不得改写枚举值） ----

/** 订单状态（契约 OrderStatus description 中文文案；页面一律引用本映射，不得散落硬编码） */
export const ORDER_STATUS_TEXT: Record<OrderStatus, string> = {
  pending_payment: '待支付',
  paid: '已支付',
  completed: '已完成',
  cancelled: '已取消',
  closed: '已关闭',
}

/** 支付渠道（契约 PaymentChannel） */
export const PAYMENT_CHANNEL_TEXT: Record<PaymentChannel, string> = {
  wechat: '微信支付',
  alipay: '支付宝',
}

/** 支付记录状态（契约 PaymentStatus） */
export const PAYMENT_STATUS_TEXT: Record<PaymentStatus, string> = {
  pending: '待支付',
  paid: '已支付',
  refunded: '已退款',
}
