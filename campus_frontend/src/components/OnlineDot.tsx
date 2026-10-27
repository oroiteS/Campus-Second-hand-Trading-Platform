import './OnlineDot.css'

interface OnlineDotProps {
  /** 在线态：true 在线 / false 离线 / null 未知（Redis 降级或尚未收到推送） */
  online: boolean | null
}

/**
 * 在线状态点（三态）：绿（在线）/ 灰（离线）/「?」（未知）。
 * 纯视觉指示器，文本替代经 aria-label 呈现（WCAG 1.1.1）。
 */
export function OnlineDot({ online }: OnlineDotProps) {
  const label = online === null ? '在线状态未知' : online ? '在线' : '离线'
  const variant =
    online === null
      ? 'online-dot--unknown'
      : online
        ? 'online-dot--online'
        : 'online-dot--offline'
  return (
    <span className={`online-dot ${variant}`} role="img" aria-label={label} title={label}>
      {online === null && <span aria-hidden="true">?</span>}
    </span>
  )
}
