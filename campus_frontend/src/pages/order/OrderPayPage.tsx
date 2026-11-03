import { Button, Result } from 'antd'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Navigate, useLocation, useNavigate, useParams } from 'react-router-dom'
import { ApiError } from '../../api/http'
import { getOrder, payIntent } from '../../api/orders'
import { PAY_SUCCESS_ANIM_MS, QrPayPanel, type PayPanelPhase } from '../../components/QrPayPanel'
import { PageHeader } from '../../components/PageHeader'
import { StateView } from '../../components/StateView'
import { usePayPolling } from '../../hooks/usePayPolling'
import { useAuthPhase, useAuthStore, usePrivacyReadAllowed } from '../../stores/authStore'
import type { OrderDetail, PayIntentData } from '../../types'
import { errorMessage, isTokenInvalidError } from '../../utils/apiError'
import { errorText } from '../../utils/errors'
import { ORDER_STATUS_TEXT } from '../../utils/statusText'
import './order.css'

/** 支付成功态停留时长（ms）：role="status" 播报可感知后再自动跳详情 */
const SUCCESS_REDIRECT_DELAY_MS = 900

/**
 * 订单支付页（/orders/:id/pay）：
 * - 进入即 payIntent（严格前置：无支付记录后续 pay-status 会 9003）→ QrPayPanel；
 * - 「已完成支付」→ usePayPolling（1s × ≤10 次）与成功动画（PAY_SUCCESS_ANIM_MS）
 *   Promise.all 并行计时 → 「支付成功」role="status" → 自动跳订单详情；
 * - 轮询耗尽给重试引导；9003（订单已取消/已关闭/非待支付）→ 终态提示。
 */
export function OrderPayPage() {
  return (
    <>
      <p className="page-container">订单操作需双方满足订单所属学校的认证条件；条件满足且订单状态允许时可重试</p>
      <OrderPayRoute />
    </>
  )
}

function OrderPayRoute() {
  const phase = useAuthPhase()
  const privacyAllowed = usePrivacyReadAllowed()
  const identityVersion = useAuthStore((state) => state.identityVersion)
  const location = useLocation()
  const { id } = useParams()

  // 页面入口守卫（与路由层 RequireStudent 双层拦截）
  if (phase === 'guest') {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }
  if (phase === 'unverified') {
    return <Navigate to="/certification" replace state={{ from: location.pathname }} />
  }
  if (phase === 'admin') {
    return <Navigate to="/" replace />
  }

  const orderId = Number(id)
  if (!Number.isInteger(orderId) || orderId <= 0) {
    return (
      <div className="page-container">
        <Result status="404" title="404" subTitle="订单不存在或无权访问" />
      </div>
    )
  }

  if (!privacyAllowed) return <Result status="warning" title="浏览器缓存控制器未验证" subTitle="请停止读取并关闭此页面，在安全环境重开。" />
  return <OrderPay key={`${identityVersion}-${orderId}`} orderId={orderId} />
}

/** 终态（非待支付）：{ status, message } —— 9003 中断轮询 / payIntent 拒绝时呈现 */
interface TerminalState {
  title: string
  message: string
}

function OrderPay({ orderId }: { orderId: number }) {
  const navigate = useNavigate()

  const [order, setOrder] = useState<OrderDetail | null>(null)
  const [intent, setIntent] = useState<PayIntentData | null>(null)
  const [loading, setLoading] = useState(true)
  const [notFound, setNotFound] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [terminal, setTerminal] = useState<TerminalState | null>(null)

  const [panelPhase, setPanelPhase] = useState<PayPanelPhase>('idle')
  const redirectTimerRef = useRef<number | null>(null)
  /** 成功动画定时器句柄（与跳转定时器同款模式，随卸载统一清理） */
  const animTimerRef = useRef<number | null>(null)
  /** 挂载标记：卸载后拦截 then 链续行与二次定时器赋值（no-op 之外不再产生副作用） */
  const mountedRef = useRef(true)

  const { startPolling, attemptsLeft } = usePayPolling(orderId)

  /** 9003 终态文案区分：已支付给入口，已取消/已关闭给终态提示 */
  const resolveTerminal = useCallback(
    (message: string): void => {
      const identityVersion = useAuthStore.getState().identityVersion
      getOrder(orderId)
        .then((orderData) => {
          if (!mountedRef.current || useAuthStore.getState().identityVersion !== identityVersion) return
          setOrder(orderData)
          if (orderData.status === 'paid') {
            setTerminal({ title: '订单已支付', message })
          } else {
            setTerminal({
              title: `订单当前为「${ORDER_STATUS_TEXT[orderData.status]}」`,
              message: message || '该订单不允许发起支付',
            })
          }
        })
        .catch(() => {
          if (!mountedRef.current || useAuthStore.getState().identityVersion !== identityVersion) return
          setTerminal({ title: '订单不可支付', message: message || '该订单不允许发起支付' })
        })
    },
    [orderId],
  )

  /** 发起支付请求（payIntent 创建 pending 支付记录）；effect 与重试共用，不同步置态 */
  const loadPayRequest = useCallback((): void => {
    const identityVersion = useAuthStore.getState().identityVersion
    const current = () => mountedRef.current && useAuthStore.getState().identityVersion === identityVersion
    Promise.all([getOrder(orderId), payIntent(orderId)])
      .then(([orderData, intentData]) => {
        if (!current()) return
        setOrder(orderData)
        setIntent(intentData)
      })
      .catch((err: unknown) => {
        if (!current()) return
        if (err instanceof ApiError && err.code === 9002) {
          setNotFound(true)
        } else if (err instanceof ApiError && err.code === 9003) {
          resolveTerminal(errorText({ operation: 'createPayIntent', status: err.status, code: err.code,
            message: err.message, role: useAuthStore.getState().user?.role }))
        } else if (!isTokenInvalidError(err)) {
          setLoadError(errorMessage(err, '支付发起失败，请稍后重试'))
        }
      })
      .finally(() => {
        if (current()) setLoading(false)
      })
  }, [orderId, resolveTerminal])

  // 进入页面即发起支付（严格前置：无支付记录后续 pay-status 会 9003）；初始 loading 即 true
  useEffect(() => {
    loadPayRequest()
  }, [loadPayRequest])

  /** 手动重试：事件回调中同步清错复位再发请求 */
  function retryLoad(): void {
    setLoading(true)
    setNotFound(false)
    setLoadError(null)
    setTerminal(null)
    loadPayRequest()
  }

  // 卸载清理：成功动画定时器 + 成功跳转定时器（无悬挂定时器）
  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      if (animTimerRef.current != null) {
        window.clearTimeout(animTimerRef.current)
        animTimerRef.current = null
      }
      if (redirectTimerRef.current != null) {
        window.clearTimeout(redirectTimerRef.current)
        redirectTimerRef.current = null
      }
    }
  }, [])

  /**
   * 「已完成支付」：按钮立即转圈（phase=polling）；轮询结果与成功动画
   * （PAY_SUCCESS_ANIM_MS）Promise.all 并行计时——不 sleep 后端、不阻塞 UI 线程。
   */
  function handleConfirm(): void {
    if (panelPhase === 'polling' || panelPhase === 'success') return
    setPanelPhase('polling')
    // 成功动画：句柄入 ref，卸载时随清理 effect 一并 clear（无悬挂定时器）
    const animation = new Promise<void>((resolve) => {
      animTimerRef.current = window.setTimeout(() => {
        animTimerRef.current = null
        resolve()
      }, PAY_SUCCESS_ANIM_MS)
    })
    // 卸载守卫：清理 effect 先于 then 链续行执行时为 false，直接终止续链
    const identityVersion = useAuthStore.getState().identityVersion
    const alive = (): boolean => mountedRef.current && useAuthStore.getState().identityVersion === identityVersion
    startPolling()
      .then(() => animation.then())
      .then(() => {
        if (!alive()) return
        setPanelPhase('success')
        redirectTimerRef.current = window.setTimeout(() => {
          redirectTimerRef.current = null
          navigate(`/orders/${orderId}`, { replace: true })
        }, SUCCESS_REDIRECT_DELAY_MS)
      })
      .catch((err: unknown) => {
        animation.then(() => {
          if (!alive()) return
          if (err instanceof ApiError && err.code === 9003) {
            // 订单已取消/已关闭/未发起支付：终态提示，中断轮询
            setPanelPhase('idle')
            resolveTerminal(errorText({ operation: 'getPayStatus', status: err.status, code: err.code,
              message: err.message, role: useAuthStore.getState().user?.role }))
            return
          }
          setPanelPhase('exhausted')
        })
      })
  }

  function retryPolling(): void {
    setPanelPhase('idle')
    handleConfirm()
  }

  if (notFound) {
    return (
      <div className="page-container">
        <Result
          status="404"
          title="404"
          subTitle="订单不存在或无权访问"
          extra={
            <Button type="primary" onClick={() => navigate('/orders', { replace: true })}>
              返回我的订单
            </Button>
          }
        />
      </div>
    )
  }

  if (terminal) {
    return (
      <div className="page-container">
        <PageHeader title="订单支付" />
        <Result
          status={order?.status === 'paid' ? 'success' : 'info'}
          title={terminal.title}
          subTitle={terminal.message}
          extra={
            <div className="order-detail__actions order-detail__actions--center">
              <Button type="primary" onClick={() => navigate(`/orders/${orderId}`)}>
                前往订单详情
              </Button>
              <Button onClick={() => navigate('/orders')}>返回我的订单</Button>
            </div>
          }
        />
      </div>
    )
  }

  return (
    <div className="page-container">
      <PageHeader title="订单支付" description="模拟支付：扫码内容为固定文案，不具备真实支付能力" />

      <StateView
        loading={loading}
        error={loadError}
        onRetry={retryLoad}
        empty={!loading && !loadError && intent == null}
        emptyDescription="支付信息不可用"
      >
        {intent && order && (
          <QrPayPanel
            amount={intent.amount}
            channel={intent.channel}
            qrContent={intent.qr_content}
            payDeadline={intent.pay_deadline}
            phase={panelPhase}
            attemptsLeft={attemptsLeft}
            onConfirm={handleConfirm}
            onRetryPolling={retryPolling}
          />
        )}
      </StateView>
    </div>
  )
}
