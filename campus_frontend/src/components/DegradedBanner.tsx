import './DegradedBanner.css'

interface DegradedBannerProps {
  reason?: string
  fallback: string
}

/**
 * 降级提示条（契约消费纪律第 5 条：data.degraded = true 时用户可见，
 * 不阻断页面可用）。role="status"：降级是状态信息而非紧急告警。
 */
export function DegradedBanner({ reason, fallback }: DegradedBannerProps) {
  return (
    <div className="degraded-banner" role="status">
      <span className="degraded-banner__icon" aria-hidden="true">
        ⚠
      </span>
      <p className="degraded-banner__text">
        {reason?.trim() || fallback}
      </p>
    </div>
  )
}
