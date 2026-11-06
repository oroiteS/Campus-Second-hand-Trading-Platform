import { presenceLabel } from '../api/socket'
import './OnlineDot.css'

interface OnlineDotProps {
  online: boolean | null
  observedAt?: number | null
}

export function OnlineDot({ online, observedAt }: OnlineDotProps) {
  return <span className="online-dot online-dot--unknown">{presenceLabel(online, observedAt)}</span>
}
