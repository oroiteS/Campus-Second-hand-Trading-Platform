import { QRCodeSVG } from 'qrcode.react'
import { Alert, Button } from 'antd'
import { useEffect, useState } from 'react'
import type { PaymentChannel } from '../types'
import { formatPrice } from '../utils/format'
import { PAYMENT_CHANNEL_TEXT } from '../utils/statusText'
import './QrPayPanel.css'

/**
 * 支付成功动画最短累计时长（ms）：点击「已完成支付」后按钮保持转圈至
 * 「轮询结果」与「本时长」并行就绪（Promise.all 并行计时，不 sleep 后端）。
 */
export const PAY_SUCCESS_ANIM_MS = 1500

/** 轮询间隔（ms）：契约 AC-11 节奏 1 秒 × 最多 10 次 */
export const PAY_POLL_INTERVAL_MS = 1000

/** 轮询最大次数 */
export const PAY_POLL_MAX_ATTEMPTS = 10

export type PayPanelPhase = 'idle' | 'polling' | 'success' | 'exhausted'

interface QrPayPanelProps {
  amount: number
  channel: PaymentChannel
  qrContent: string
  payDeadline: string
  phase: PayPanelPhase
  /** 轮询剩余次数（polling 态展示） */
  attemptsLeft: number
  /** 点击「已完成支付」：触发轮询（页面侧协调 PAY_SUCCESS_ANIM_MS 与跳转） */
  onConfirm: () => void
  /** 轮询耗尽后的重试 */
  onRetryPolling: () => void
}

function remainingText(deadline: string, now: number): string {
  const diff = Math.max(0, Math.floor((new Date(deadline).getTime() - now) / 1000))
  const minutes = Math.floor(diff / 60)
  const seconds = diff % 60
  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`
}

/**
 * 模拟支付面板：qrcode.react 渲染 qr_content 固定文案（纯前端生成、无网络请求）+
 * 渠道/金额信息 + pay_deadline 秒级倒计时 + 「已完成支付」按钮。
 * 可达性：轮询态 aria-busy；成功态 role="status" 播报；按钮触控目标 ≥44px。
 */
export function QrPayPanel({
  amount,
  channel,
  qrContent,
  payDeadline,
  phase,
  attemptsLeft,
  onConfirm,
  onRetryPolling,
}: QrPayPanelProps) {
  const [now, setNow] = useState(() => Date.now())

  // pay_deadline 秒级倒计时：轮询/成功后停止走表，卸载清理定时器（无悬挂）
  const counting = phase === 'idle' || phase === 'polling'
  useEffect(() => {
    if (!counting) {
      return
    }
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [counting])

  const expired = counting && new Date(payDeadline).getTime() <= now

  return (
    <div className="qr-pay" aria-busy={phase === 'polling' || undefined}>
      <p className="qr-pay__amount">
        应付金额 <strong>{formatPrice(amount)}</strong>
      </p>
      <p className="qr-pay__channel">
        {PAYMENT_CHANNEL_TEXT[channel]} · 向卖家付款（模拟）
      </p>

      <div className="qr-pay__qr" role="img" aria-label={`模拟支付二维码，内容：${qrContent}`}>
        <QRCodeSVG value={qrContent} size={184} marginSize={2} />
      </div>
      <p className="qr-pay__qr-note">
        扫码内容为固定文案（模拟支付，不具备真实支付能力）
      </p>

      {counting && !expired && (
        <p className="qr-pay__countdown" role="timer" aria-live="off">
          支付截止倒计时 <strong>{remainingText(payDeadline, now)}</strong>，超时订单将自动关闭
        </p>
      )}
      {expired && (
        <p className="qr-pay__countdown qr-pay__countdown--expired" role="alert">
          支付已超时，订单可能已被自动关闭；如已关闭请返回订单详情查看
        </p>
      )}

      {phase === 'success' && (
        <p className="qr-pay__success" role="status">
          支付成功，正在跳转订单详情…
        </p>
      )}

      {phase === 'exhausted' ? (
        <div className="qr-pay__actions">
          <p className="qr-pay__exhausted" role="alert">
            确认支付结果超时，请重试或稍后在订单详情查看
          </p>
          <Button type="primary" onClick={onRetryPolling} className="qr-pay__button">
            重试确认
          </Button>
        </div>
      ) : (
        <div className="qr-pay__actions">
          {phase !== 'success' && (
            <Button
              type="primary"
              onClick={onConfirm}
              loading={phase === 'polling'}
              aria-busy={phase === 'polling'}
              disabled={expired}
              className="qr-pay__button"
            >
              {phase === 'polling' ? '正在确认支付结果…' : '已完成支付'}
            </Button>
          )}
          {phase === 'polling' && (
            <p className="qr-pay__attempts" aria-live="polite">
              正在查询支付状态，剩余 {attemptsLeft} 次
            </p>
          )}
        </div>
      )}

      <Alert
        className="qr-pay__notice"
        type="info"
        showIcon
        message="本页为模拟支付演示，不会产生任何真实扣款"
      />
    </div>
  )
}
