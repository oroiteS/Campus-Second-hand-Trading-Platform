import { Button, Input, Rate, Result } from 'antd'
import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate, useParams } from 'react-router-dom'
import { getOrder, reviewOrder } from '../../api/orders'
import { ApiError } from '../../api/http'
import { OrderStatusTag } from '../../components/OrderStatusTag'
import { PageHeader } from '../../components/PageHeader'
import { StateView } from '../../components/StateView'
import { useAuthPhase, useAuthStore } from '../../stores/authStore'
import type { OrderDetail } from '../../types'
import { errorMessage, extractFieldErrors, isTokenInvalidError } from '../../utils/apiError'
import { formatDateTime, formatPrice } from '../../utils/format'
import { validateReviewContentOptional } from '../../utils/validators'
import './order.css'

const CONTENT_MAX = 500

/**
 * 订单评价页（/orders/:id/review）：
 * - antd Rate 1–5 必填（键盘可达）+ content ≤500 计数；成功跳订单详情；
 * - 4001（评价期已过）与 9003（重复评价/状态不允许）分别文案；非买家 → 404 语义。
 */
export function OrderReviewPage() {
  const phase = useAuthPhase()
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

  return <OrderReview key={orderId} orderId={orderId} />
}

/** 评价窗口态：completed+未评 可评；其余分别文案 */
function reviewBlockReason(order: OrderDetail, currentUserId: number | null): string | null {
  if (order.buyer.id !== currentUserId) {
    return 'NOT_BUYER'
  }
  if (order.review != null) {
    return 'REVIEWED'
  }
  if (order.status !== 'completed') {
    return 'NOT_COMPLETED'
  }
  return null
}

function OrderReview({ orderId }: { orderId: number }) {
  const navigate = useNavigate()
  const currentUser = useAuthStore((s) => s.user)

  const [order, setOrder] = useState<OrderDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [notFound, setNotFound] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [rating, setRating] = useState(0)
  const [content, setContent] = useState('')
  const [ratingError, setRatingError] = useState<string | null>(null)
  const [contentError, setContentError] = useState<string | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const load = useCallback((): void => {
    getOrder(orderId)
      .then((data) => {
        setOrder(data)
      })
      .catch((err: unknown) => {
        if (err instanceof ApiError && err.code === 9002) {
          setNotFound(true)
        } else if (!isTokenInvalidError(err)) {
          setError(errorMessage(err, '订单加载失败，请稍后重试'))
        }
      })
      .finally(() => {
        setLoading(false)
      })
  }, [orderId])

  useEffect(() => {
    load()
  }, [load])

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault()
    if (submitting) return
    // rating 1–5 必填（客户端预检）；content ≤500
    if (rating < 1 || rating > 5) {
      setRatingError('请先选择 1–5 星评分')
      return
    }
    const contentErrorLocal = validateReviewContentOptional(content)
    if (contentErrorLocal) {
      setContentError(contentErrorLocal)
      return
    }
    setRatingError(null)
    setContentError(null)
    setFormError(null)
    setSubmitting(true)
    reviewOrder(orderId, {
      rating,
      ...(content.trim() !== '' ? { content: content } : {}),
    })
      .then(() => {
        navigate(`/orders/${orderId}`, { replace: true })
      })
      .catch((err: unknown) => {
        if (err instanceof ApiError && err.code === 9001) {
          const fields = extractFieldErrors(err) ?? {}
          if (fields.rating != null) setRatingError(fields.rating)
          if (fields.content != null) setContentError(fields.content)
        } else if (err instanceof ApiError && err.code === 4001) {
          // 评价期已过：终态提示（区分于状态冲突）
          setFormError('评价期已过：订单完成已超过 30 天，无法再提交评价')
        } else if (err instanceof ApiError && err.code === 9003) {
          setFormError(err.message || '该订单已评价过，或当前状态不允许评价')
        } else if (!isTokenInvalidError(err)) {
          setFormError(errorMessage(err, '评价提交失败，请稍后重试'))
        }
      })
      .finally(() => {
        setSubmitting(false)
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

  const blockReason = order ? reviewBlockReason(order, currentUser?.id ?? null) : null

  return (
    <div className="page-container">
      <PageHeader title="评价订单" description="评价卖家本次交易；一单一评，提交后不可修改" />

      <StateView
        loading={loading}
        error={error}
        onRetry={load}
        empty={!loading && !error && order == null}
        emptyDescription="订单不存在或无权访问"
      >
        {blockReason === 'NOT_BUYER' && (
          <Result status="404" title="404" subTitle="仅买家本人可评价该订单" />
        )}
        {blockReason === 'REVIEWED' && order && (
          <Result
            status="info"
            title="该订单已评价过"
            subTitle="一单一评，提交后不可修改"
            extra={<Button type="primary" onClick={() => navigate(`/orders/${orderId}`)}>查看订单详情</Button>}
          />
        )}
        {blockReason === 'NOT_COMPLETED' && order && (
          <Result
            status="info"
            title="订单完成后才能评价"
            subTitle="确认交易完成后再来评价本次交易吧"
            extra={<Button type="primary" onClick={() => navigate(`/orders/${orderId}`)}>查看订单详情</Button>}
          />
        )}
        {order && blockReason == null && (
          <div className="order-review">
            <section className="order-detail__card" aria-label="订单概要">
              <div className="order-detail__head-row">
                <OrderStatusTag status={order.status} />
                <span className="order-detail__no">订单号 {order.order_no}</span>
                <span className="order-detail__no">{formatDateTime(order.created_at)}</span>
              </div>
              <p className="order-detail__product-title">
                {order.product?.title ?? '商品信息已删除'} · {formatPrice(order.amount)}
              </p>
              <p className="product-detail__seller-sub">评价对象（卖家）：{order.seller.display_name}</p>
            </section>

            <form className="order-review__form" onSubmit={handleSubmit} noValidate>
              <div className="form-field">
                <span className="form-field__label" id="review-rating-label">
                  评分（必填）
                </span>
                <Rate
                  aria-labelledby="review-rating-label"
                  aria-invalid={ratingError ? true : undefined}
                  aria-describedby={ratingError ? 'review-rating-error' : undefined}
                  value={rating}
                  onChange={(value) => {
                    setRating(value)
                    setRatingError(null)
                  }}
                />
                {ratingError && (
                  <p id="review-rating-error" className="form-field__error" role="alert">
                    {ratingError}
                  </p>
                )}
                <p className="form-field__hint">1–5 星；点击或用键盘方向键选择</p>
              </div>

              <div className="form-field">
                <label htmlFor="review-content" className="form-field__label">
                  评价内容（可选）
                </label>
                <Input.TextArea
                  id="review-content"
                  rows={4}
                  value={content}
                  maxLength={CONTENT_MAX}
                  showCount
                  onChange={(e) => {
                    setContent(e.target.value)
                    setContentError(null)
                  }}
                  aria-invalid={contentError ? true : undefined}
                  aria-describedby={
                    contentError ? 'review-content-error' : 'review-content-hint'
                  }
                  status={contentError ? 'error' : undefined}
                />
                {!contentError && (
                  <p id="review-content-hint" className="form-field__hint">
                    0–{CONTENT_MAX} 字符，可描述商品成色与交易体验
                  </p>
                )}
                {contentError && (
                  <p id="review-content-error" className="form-field__error" role="alert">
                    {contentError}
                  </p>
                )}
              </div>

              {formError && (
                <p className="form-field__error" role="alert">
                  {formError}
                </p>
              )}

              <div className="order-detail__actions">
                <Button type="primary" htmlType="submit" loading={submitting} aria-busy={submitting}>
                  提交评价
                </Button>
                <Link to={`/orders/${orderId}`}>返回订单详情</Link>
              </div>
            </form>
          </div>
        )}
      </StateView>
    </div>
  )
}
