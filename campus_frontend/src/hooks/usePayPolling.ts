import { useCallback, useEffect, useRef, useState } from 'react'
import { payStatus } from '../api/orders'
import type { PayStatusData } from '../types'

export interface PayPolling {
  /**
   * 启动轮询：立即首查 + 每秒一次，最多 maxAttempts 次。
   * 返回 Promise：任一次查询返回 paid 即 resolve；耗尽/出错 reject。
   * 轮询进行中重复调用返回同一 Promise（防重复点击叠加定时器）。
   */
  startPolling: () => Promise<PayStatusData>
  /** 剩余查询次数（轮询中递减；空闲态为满额） */
  attemptsLeft: number
  /** 已成功的支付状态结果 */
  result: PayStatusData | null
}

interface PayPollingOptions {
  intervalMs?: number
  maxAttempts?: number
}

/**
 * 支付状态轮询 hook（契约 AC-11 节奏：1 秒 × 最多 10 次）。
 * - in-flight 防重：上一轮查询未返回时跳过本轮触发（慢响应不叠加并发请求）；
 * - 卸载清理 interval 与挂起定时器（无悬挂定时器）；
 * - 卸载后 promise 不再 settle（调用方组件同步卸载，无后续副作用）；
 * - 9003（已取消/已关闭/未发起支付）作为错误 reject，由调用方区分终态文案。
 */
export function usePayPolling(
  orderId: number,
  options?: PayPollingOptions,
): PayPolling {
  const intervalMs = options?.intervalMs ?? 1000
  const maxAttempts = options?.maxAttempts ?? 10

  const [attemptsLeft, setAttemptsLeft] = useState(maxAttempts)
  const [result, setResult] = useState<PayStatusData | null>(null)

  const timerRef = useRef<number | null>(null)
  const mountedRef = useRef(true)
  const pollingRef = useRef(false)
  const inFlightRef = useRef(false)
  const promiseRef = useRef<Promise<PayStatusData> | null>(null)
  const resolveRef = useRef<((value: PayStatusData) => void) | null>(null)
  const rejectRef = useRef<((reason: unknown) => void) | null>(null)

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      if (timerRef.current != null) {
        window.clearTimeout(timerRef.current)
        timerRef.current = null
      }
      pollingRef.current = false
    }
  }, [])

  const startPolling = useCallback((): Promise<PayStatusData> => {
    // 轮询进行中：复用同一 Promise（重复点击不叠加定时器）
    if (pollingRef.current && promiseRef.current != null) {
      return promiseRef.current
    }
    let attempts = 0
    setAttemptsLeft(maxAttempts)
    pollingRef.current = true
    const promise = new Promise<PayStatusData>((resolve, reject) => {
      resolveRef.current = resolve
      rejectRef.current = reject

      const attempt = (): void => {
        if (!mountedRef.current) {
          return // 卸载后不再发起查询，promise 不 settle（调用方已同步卸载）
        }
        attempts += 1
        setAttemptsLeft(maxAttempts - attempts)
        if (inFlightRef.current) {
          return // 上一轮 pay-status 尚未返回：跳过本轮触发（防并发重复请求）；
          // 跳过轮仍消耗 attempt 计数，保持「每间隔一轮、最多 maxAttempts 轮」
          // 的时间上界（响应悬挂时依旧按时超时 reject）
        }
        inFlightRef.current = true
        payStatus(orderId)
          .then((data) => {
            inFlightRef.current = false
            if (!mountedRef.current) return
            pollingRef.current = false
            setResult(data)
            resolveRef.current?.(data)
          })
          .catch((err: unknown) => {
            inFlightRef.current = false
            if (!mountedRef.current) return
            pollingRef.current = false
            rejectRef.current?.(err)
          })
      }

      // 立即首查，其后按间隔轮询直至上限
      attempt()
      const scheduleNext = (): void => {
        if (!mountedRef.current || !pollingRef.current) return
        if (attempts >= maxAttempts) {
          pollingRef.current = false
          rejectRef.current?.(new Error('确认支付结果超时，请重试'))
          return
        }
        timerRef.current = window.setTimeout(() => {
          timerRef.current = null
          if (!mountedRef.current || !pollingRef.current) return
          attempt()
          scheduleNext()
        }, intervalMs)
      }
      scheduleNext()
    })
    promiseRef.current = promise
    return promise
  }, [intervalMs, maxAttempts, orderId])

  return { startPolling, attemptsLeft, result }
}
