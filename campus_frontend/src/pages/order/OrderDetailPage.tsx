import { Button, Modal, Result } from 'antd'
import { useEffect, useMemo, useState } from 'react'
import { Navigate, useLocation, useNavigate, useParams } from 'react-router-dom'
import { cancelOrder, completeOrder, getOrder, useOrderCover } from '../../api/orders'
import { ApiError } from '../../api/http'
import { OrderStatusTag } from '../../components/OrderStatusTag'
import { OrderTimeline } from '../../components/OrderTimeline'
import { PageHeader } from '../../components/PageHeader'
import { StateView } from '../../components/StateView'
import { useAuthPhase, useAuthStore, usePrivacyReadAllowed } from '../../stores/authStore'
import type { OrderDetail } from '../../types'
import { errorMessage, isTokenInvalidError } from '../../utils/apiError'
import { errorText } from '../../utils/errors'
import { formatDateTime, formatPrice } from '../../utils/format'
import {
  CONDITION_TEXT,
  PAYMENT_CHANNEL_TEXT,
  PAYMENT_STATUS_TEXT,
} from '../../utils/statusText'
import '../product/product.css'
import './order.css'

/**
 * 订单详情页（/orders/:id）：
 * - 快照 + 金额 + 交易地点/备注 + 状态时间线 + 支付信息 + pay_deadline 倒计时；
 * - 动作矩阵按 role×status（买家：待支付→去支付/取消；已支付→确认完成/协商取消；
 *   已完成未评→去评价，review 内嵌时隐藏；卖家全程只读展示等待态）；
 * - 9003/4001 动作错误 role="alert" 消费；非买卖双方 → 404/9002 防探测语义。
 */
export function OrderDetailPage() {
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

  // key = orderId：路由内切换订单时整组件重挂载，状态零残留
  return <OrderDetail key={`${identityVersion}-${orderId}`} orderId={orderId} />
}

// 将首次读取和重试共用同一请求世代；结果不得跨身份或失效的组件提交。
function createOrderDetailLoader<T>(load: () => Promise<T>, identity: () => number, start: () => void, success: (data: T) => void, failure: (error: unknown) => void, finish: () => void) {
  let sequence = 0
  const owner = identity()
  return {
    invalidate: () => { sequence += 1 },
    ticket: () => { const request = sequence; return () => request === sequence && identity() === owner },
    reload: async () => {
      const request = ++sequence
      const current = () => request === sequence && identity() === owner
      start()
      try {
        const data = await load()
        if (current()) success(data)
      } catch (error) {
        if (current()) failure(error)
      } finally {
        if (current()) finish()
      }
    },
  }
}

function OrderDetail({ orderId }: { orderId: number }) {
  const navigate = useNavigate()

  const [order, setOrder] = useState<OrderDetail | null>(null)
  const [coverFailed, setCoverFailed] = useState(false)
  const cover = useOrderCover(orderId, order?.product.cover?.url ?? null)
  const [loading, setLoading] = useState(true)
  const [notFound, setNotFound] = useState(false)
  const [error, setError] = useState<string | null>(null)

  /** 动作错误（9003/4001 等，role="alert" 用户可见） */
  const [actionError, setActionError] = useState<string | null>(null)
  /** 动作成功回执（role="status"，与错误样式区分——不复用错误样式表达成功） */
  const [actionNotice, setActionNotice] = useState<string | null>(null)
  const [actionBusy, setActionBusy] = useState<'cancel' | 'complete' | null>(null)
  const [confirmAction, setConfirmAction] = useState<'cancel' | 'complete' | null>(null)

  const loader = useMemo(() => createOrderDetailLoader(
    () => getOrder(orderId),
    () => useAuthStore.getState().identityVersion,
    () => { setLoading(true); setError(null); setNotFound(false) },
    (data) => { setOrder(data); setError(null); setNotFound(false) },
    (err) => {
      setOrder(null)
      if (err instanceof ApiError && err.code === 9002) setNotFound(true)
      else if (!isTokenInvalidError(err)) setError(errorMessage(err, '订单加载失败，请稍后重试'))
    },
    () => setLoading(false),
  ), [orderId])

  useEffect(() => {
    void loader.reload()
    return () => loader.invalidate()
  }, [loader])

  function reload(): void { void loader.reload() }

  /** 通用动作执行：成功回执 + 重载详情；错误 role="alert" 消费（9003/4001 文案区分） */
  function runAction(kind: 'cancel' | 'complete'): void {
    if (actionBusy != null) return
    setConfirmAction(null)
    setActionError(null)
    setActionNotice(null)
    setActionBusy(kind)
    loader.invalidate()
    const current = loader.ticket()
    const request = kind === 'cancel' ? cancelOrder(orderId) : completeOrder(orderId)
    request
      .then((next) => {
        if (!current()) return
        setOrder(next)
        setActionNotice(
          kind === 'cancel'
            ? '订单已取消'
            : '交易已完成，商品已标记为已售',
        )
      })
      .catch((err: unknown) => {
        if (!current()) return
        if (err instanceof ApiError && err.status === 409 && err.code === 9003) { setActionBusy(null); reload() }
        if (!isTokenInvalidError(err)) {
          setActionError(err instanceof ApiError ? errorText({ operation: kind === 'cancel' ? 'cancelOrder' : 'completeOrder',
            status: err.status, code: err.code, message: err.message, role: useAuthStore.getState().user?.role })
            : errorMessage(err, '操作失败，请稍后重试'))
        }
      })
      .finally(() => {
        if (current()) setActionBusy(null)
      })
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

  const isBuyer = order?.viewer_role === 'buyer'
  const isSeller = order?.viewer_role === 'seller'

  // ---- 动作矩阵（role × status）：买家可操作，卖家只读 ----
  const showPayEntry = isBuyer && order?.status === 'pending_payment'
  const showCancelEntry = isBuyer && (order?.status === 'pending_payment' || order?.status === 'paid')
  const showCompleteEntry = isBuyer && order?.status === 'paid'
  // review 内嵌时隐藏评价入口（契约：前端据此隐藏）
  const showReviewEntry = isBuyer && order?.status === 'completed' && order.review == null

  const sellerWaitingText =
    isSeller && order != null
      ? order.status === 'pending_payment'
        ? '等待买家付款（超时订单将自动关闭）'
        : order.status === 'paid'
          ? '买家已付款，等待买家确认完成'
          : order.status === 'completed'
            ? order.review == null
              ? '交易已完成，等待买家评价'
              : '交易已完成，买家已评价'
            : null
      : null

  return (
    <div className="page-container">
      <PageHeader title="订单详情" />
      <p>订单操作需双方满足订单所属学校的认证条件；条件满足且订单状态允许时可重试</p>

      <StateView
        loading={loading}
        error={error}
        onRetry={() => reload()}
        empty={!loading && !error && order == null}
        emptyDescription="订单不存在或无权访问"
      >
        {order && (
          <div className="order-detail">
            <section className="order-detail__card" aria-label="订单状态">
              <div className="order-detail__head-row">
                <OrderStatusTag status={order.status} />
                <span className="order-detail__no">订单号 {order.order_no}</span>
              </div>
              <p className="order-detail__no">下单时间 {formatDateTime(order.created_at)}</p>
              <p className="order-detail__amount">{formatPrice(order.amount)}</p>
              <PayDeadlineCountdown
                status={order.status}
                payDeadline={order.pay_deadline ?? null}
              />
              {actionError && (
                <p className="form-field__error order-detail__notice" role="alert">
                  {actionError}
                </p>
              )}
              {actionNotice && (
                <p className="form-field__success order-detail__notice" role="status">
                  {actionNotice}
                </p>
              )}
              <div className="order-detail__actions">
                {showPayEntry && (
                  <Button type="primary" onClick={() => navigate(`/orders/${order.id}/pay`)}>
                    去支付
                  </Button>
                )}
                {showCompleteEntry && (
                  <Button
                    type="primary"
                    loading={actionBusy === 'complete'}
                    aria-busy={actionBusy === 'complete'}
                    onClick={() => setConfirmAction('complete')}
                  >
                    确认完成
                  </Button>
                )}
                {showCancelEntry && (
                  <Button
                    danger
                    loading={actionBusy === 'cancel'}
                    aria-busy={actionBusy === 'cancel'}
                    onClick={() => setConfirmAction('cancel')}
                  >
                    {order.status === 'paid' ? '协商取消' : '取消订单'}
                  </Button>
                )}
                {showReviewEntry && (
                  <Button type="primary" onClick={() => navigate(`/orders/${order.id}/review`)}>
                    去评价
                  </Button>
                )}
              </div>
              {sellerWaitingText && (
                <p className="product-detail__seller-sub order-detail__notice" role="status">
                  {sellerWaitingText}
                </p>
              )}
            </section>

            <section className="order-detail__card" aria-label="商品快照">
              <h2>商品信息</h2>
              {order.product.snapshot_state === 'available' ? (
                <div className="order-detail__product-link">
                  {cover.status === 'loading'
                    ? <span role="status">封面加载中…</span>
                    : cover.status === 'ready' && !coverFailed
                      ? <img className="order-detail__cover" src={cover.url} alt={order.product.title ?? '订单封面'} loading="lazy" decoding="async" onError={() => setCoverFailed(true)} />
                      : <span>历史封面不可用</span>}
                  <div className="order-detail__product-info">
                    <p className="order-detail__product-title">{order.product.title}</p>
                    {order.product.condition && <p>{CONDITION_TEXT[order.product.condition]}</p>}
                    <p className="order-detail__product-price">{formatPrice(order.amount)}</p>
                  </div>
                </div>
              ) : <p className="order-detail__product-deleted">历史快照不可用</p>}
            </section>

            <section className="order-detail__card" aria-label="交易信息">
              <h2>交易信息</h2>
              <dl className="product-detail__facts">
                <div><dt>本人角色</dt><dd>{isBuyer ? '买家' : '卖家'}</dd></div>
                <div>
                  <dt>交易地点</dt>
                  <dd>{order.deal_place ?? '—'}</dd>
                </div>
                <div>
                  <dt>买家备注</dt>
                  <dd>{order.buyer_remark ?? '—'}</dd>
                </div>
              </dl>
            </section>

            <section className="order-detail__card" aria-label="支付信息">
              <h2>支付信息</h2>
              {order.payment ? (
                <dl className="product-detail__facts">
                  <div>
                    <dt>支付渠道</dt>
                    <dd>{PAYMENT_CHANNEL_TEXT[order.payment.channel]}</dd>
                  </div>
                  <div>
                    <dt>支付状态</dt>
                    <dd>{PAYMENT_STATUS_TEXT[order.payment.status]}</dd>
                  </div>
                  <div>
                    <dt>支付流水号</dt>
                    <dd>{order.payment.transaction_no}</dd>
                  </div>
                  <div>
                    <dt>支付时间</dt>
                    <dd>
                      {order.payment.paid_at ? formatDateTime(order.payment.paid_at) : '—'}
                    </dd>
                  </div>
                </dl>
              ) : (
                <p className="product-detail__seller-sub">未发起支付</p>
              )}
            </section>

            {order.review && (
              <section className="order-detail__card" aria-label="买家评价">
                <h2>买家评价</h2>
                <p className="product-detail__seller-sub">
                  评分 {order.review.rating} / 5 · {formatDateTime(order.review.created_at)}
                </p>
                {order.review.content && (
                  <p className="product-detail__description">{order.review.content}</p>
                )}
              </section>
            )}

            <section className="order-detail__card" aria-label="状态时间线">
              <h2>状态时间线</h2>
              <OrderTimeline timeline={order.timeline} />
            </section>
          </div>
        )}
      </StateView>

      <Modal
        open={confirmAction === 'cancel'}
        title={order?.status === 'paid' ? '协商取消订单' : '取消订单'}
        okText={order?.status === 'paid' ? '确认协商取消' : '确认取消'}
        cancelText="再想想"
        onOk={() => runAction('cancel')}
        okButtonProps={{ danger: true, loading: actionBusy === 'cancel' }}
        onCancel={() => setConfirmAction(null)}
      >
        {order?.status === 'paid'
          ? '已支付订单取消需与卖家协商，支付款项将按已退款处理。'
          : '确认取消此订单？'}
      </Modal>

      <Modal
        open={confirmAction === 'complete'}
        title="确认交易完成"
        okText="确认完成"
        cancelText="再想想"
        onOk={() => runAction('complete')}
        okButtonProps={{ loading: actionBusy === 'complete' }}
        onCancel={() => setConfirmAction(null)}
      >
        确认后订单完成、商品标记为已售，并对卖家开放评价窗口。请务必在当面验收后再确认。
      </Modal>
    </div>
  )
}

/** pay_deadline 秒级倒计时（仅待支付时展示；卸载清理定时器） */
function PayDeadlineCountdown({
  status,
  payDeadline,
}: {
  status: OrderDetail['status']
  payDeadline: string | null
}) {
  const [now, setNow] = useState(() => Date.now())

  const counting = status === 'pending_payment' && payDeadline != null
  useEffect(() => {
    if (!counting) {
      return
    }
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [counting])

  if (!counting || payDeadline == null) {
    return null
  }
  const diff = Math.max(0, Math.floor((new Date(payDeadline).getTime() - now) / 1000))
  const minutes = Math.floor(diff / 60)
  const seconds = diff % 60
  const expired = diff <= 0
  return (
    <p
      className={
        expired
          ? 'order-detail__countdown order-detail__countdown--expired'
          : 'order-detail__countdown'
      }
      role="timer"
      aria-live="off"
    >
      {expired
        ? `支付已超时，订单可能已被自动关闭（截止 ${formatDateTime(payDeadline)}）`
        : `请在 ${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')} 内完成支付（截止 ${formatDateTime(payDeadline)}），超时订单将自动关闭`}
    </p>
  )
}
