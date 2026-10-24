import { Timeline } from 'antd'
import type { OrderStatusLogItem } from '../types'
import { formatDateTime } from '../utils/format'
import { ORDER_STATUS_TEXT } from '../utils/statusText'
import './OrderTimeline.css'

/** 流转节点色（antd 语义预设，无硬编码色值） */
const DOT_COLOR: Record<string, string> = {
  pending_payment: 'warning',
  paid: 'processing',
  completed: 'success',
  cancelled: 'default',
  closed: 'error',
}

interface OrderTimelineProps {
  timeline: OrderStatusLogItem[]
}

/**
 * 订单状态时间线（antd Timeline；items 模式渲染为 ul>li 语义化列表结构）。
 * 每条流水：from → to 中文状态 + 流转备注 + 操作人展示名 + 时间。
 */
export function OrderTimeline({ timeline }: OrderTimelineProps) {
  return (
    <Timeline
      className="order-timeline"
      aria-label="订单状态时间线"
      items={timeline.map((item, index) => ({
        key: `${item.created_at}-${index}`,
        color: DOT_COLOR[item.to_status] ?? 'default',
        children: (
          <div className="order-timeline__item">
            <p className="order-timeline__title">
              {item.from_status == null
                ? ORDER_STATUS_TEXT[item.to_status]
                : `${ORDER_STATUS_TEXT[item.from_status]} → ${ORDER_STATUS_TEXT[item.to_status]}`}
            </p>
            <p className="order-timeline__meta">
              {item.note} · {item.operator.display_name}
            </p>
            <p className="order-timeline__time">{formatDateTime(item.created_at)}</p>
          </div>
        ),
      }))}
    />
  )
}
