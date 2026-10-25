import { Tag } from 'antd'
import type { OrderStatus } from '../types'
import { ORDER_STATUS_TEXT } from '../utils/statusText'

/** 状态 → antd 语义色（预设语义令牌，随 ConfigProvider 主题，无硬编码色值） */
const STATUS_COLOR: Record<OrderStatus, 'warning' | 'processing' | 'success' | 'default' | 'error'> = {
  pending_payment: 'warning',
  paid: 'processing',
  completed: 'success',
  cancelled: 'default',
  closed: 'error',
}

interface OrderStatusTagProps {
  status: OrderStatus
}

/** 订单状态语义色标签：中文映射统一取自 utils/statusText，页面不得散落硬编码 */
export function OrderStatusTag({ status }: OrderStatusTagProps) {
  return <Tag color={STATUS_COLOR[status]}>{ORDER_STATUS_TEXT[status]}</Tag>
}
