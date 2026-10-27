import dayjs from 'dayjs'
import relativeTime from 'dayjs/plugin/relativeTime'

// 相对时间插件注册（dayjs.extend 幂等；main.tsx 已设 zh-cn locale，此处仅补插件）
dayjs.extend(relativeTime)

/** ISO 8601（+08:00）→ 中文相对时间（如「3 分钟前」） */
export function formatRelativeTime(iso: string): string {
  return dayjs(iso).fromNow()
}
