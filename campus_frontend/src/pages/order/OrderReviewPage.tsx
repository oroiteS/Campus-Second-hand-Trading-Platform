import { Button, Input, Result } from 'antd'
import { useCallback, useEffect, useReducer, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate, useParams } from 'react-router-dom'
import { getOrder, reviewOrder } from '../../api/orders'
import { ApiError } from '../../api/http'
import { OrderStatusTag } from '../../components/OrderStatusTag'
import { PageHeader } from '../../components/PageHeader'
import { StateView } from '../../components/StateView'
import { useAuthPhase, useAuthStore, usePrivacyReadAllowed } from '../../stores/authStore'
import type { OrderDetail } from '../../types'
import { errorMessage, extractFieldErrors, isTokenInvalidError } from '../../utils/apiError'
import { errorText } from '../../utils/errors'
import { formatDateTime, formatPrice } from '../../utils/format'
import { validateReviewContentOptional } from '../../utils/validators'
import './order.css'

const CONTENT_MAX = 500
const RATING_STARS = [1, 2, 3, 4, 5]

function needsReviewValidationNotice(fields: Record<string, string>): boolean {
  const keys = Object.keys(fields)
  return keys.length === 0 || keys.some((key) =>
    !['rating', 'content'].includes(key) || !fields[key].trim(),
  )
}

/**
 * 订单评价页（/orders/:id/review）：
 * - W3C Radio Group 语义五星单选组 1–5 必填（键盘方向键可达、仅当前分值唯一 checked）+ content ≤500 计数；成功跳订单详情；
 * - 4001（评价期已过）与 9003（重复评价/状态不允许）分别文案；非买家 → 404 语义。
 */
export function OrderReviewPage() {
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
  return <OrderReview key={`${identityVersion}-${orderId}`} orderId={orderId} />
}

/** 评价窗口态：completed+未评 可评；其余分别文案 */
function reviewBlockReason(order: OrderDetail): string | null {
  if (order.viewer_role !== 'buyer') {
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

type ReviewLoadState = { order: OrderDetail | null; loading: boolean; notFound: boolean; error: string | null }
type ReviewLoadAction = { type: 'start' | 'notFound' | 'invalidIdentity' } | { type: 'success'; order: OrderDetail } | { type: 'failure'; error: string }
function reviewLoadReducer(state: ReviewLoadState, action: ReviewLoadAction): ReviewLoadState {
  switch (action.type) {
    case 'start': return { ...state, loading: true, notFound: false, error: null }
    case 'success': return { order: action.order, loading: false, notFound: false, error: null }
    case 'notFound': return { order: null, loading: false, notFound: true, error: null }
    case 'invalidIdentity': return { order: null, loading: false, notFound: false, error: null }
    case 'failure': return { order: null, loading: false, notFound: false, error: action.error }
  }
}

// 同一页面的读取与提交共用世代；切号、路由卸载或新请求都会使旧回包失效。
function createReviewRequestScope(identity: () => number) {
  const owner = identity()
  let generation = 0
  return {
    invalidate: () => { generation += 1 },
    next: () => {
      const request = ++generation
      return () => generation === request && identity() === owner
    },
  }
}

function OrderReview({ orderId }: { orderId: number }) {
  const navigate = useNavigate()

  const [{ order, loading, notFound, error }, dispatchLoad] = useReducer(reviewLoadReducer, {
    order: null, loading: true, notFound: false, error: null,
  })

  const [rating, setRating] = useState(0)
  const [content, setContent] = useState('')
  const [ratingError, setRatingError] = useState<string | null>(null)
  const [contentError, setContentError] = useState<string | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const starRefs = useRef<Array<HTMLButtonElement | null>>([])

  function selectRating(next: number, moveFocus = false): void {
    setRating(next)
    setRatingError(null)
    if (moveFocus) {
      starRefs.current[next - 1]?.focus()
    }
  }

  function handleStarKeyDown(star: number, event: KeyboardEvent<HTMLButtonElement>): void {
    if (event.key === 'ArrowRight' || event.key === 'ArrowDown') {
      event.preventDefault()
      selectRating(star === 5 ? 1 : star + 1, true)
    } else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') {
      event.preventDefault()
      selectRating(star === 1 ? 5 : star - 1, true)
    } else if (event.key === 'Home') {
      event.preventDefault()
      selectRating(1, true)
    } else if (event.key === 'End') {
      event.preventDefault()
      selectRating(5, true)
    }
  }
  const submitLock = useRef(false)
  const [scope] = useState(() => createReviewRequestScope(() => useAuthStore.getState().identityVersion))

  const load = useCallback((): void => {
    const current = scope.next()
    dispatchLoad({ type: 'start' })
    getOrder(orderId)
      .then((data) => {
        if (current()) dispatchLoad({ type: 'success', order: data })
      })
      .catch((err: unknown) => {
        if (!current()) return
        if (err instanceof ApiError && err.code === 9002) {
          dispatchLoad({ type: 'notFound' })
        } else if (isTokenInvalidError(err)) {
          dispatchLoad({ type: 'invalidIdentity' })
        } else {
          dispatchLoad({ type: 'failure', error: errorMessage(err, '订单加载失败，请稍后重试') })
        }
      })
  }, [orderId, scope])

  useEffect(() => {
    load()
    return () => scope.invalidate()
  }, [load, scope])

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault()
    if (submitLock.current || submitting || loading || !order || reviewBlockReason(order) != null) return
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
    submitLock.current = true
    const current = scope.next()
    setSubmitting(true)
    reviewOrder(orderId, {
      rating,
      ...(content !== '' ? { content } : {}),
    })
      .then(() => {
        if (current()) navigate(`/orders/${orderId}`, { replace: true })
      })
      .catch((err: unknown) => {
        if (!current()) return
        if (err instanceof ApiError && err.code === 9001 && (err.status == null || err.status < 500)) {
          const fields = extractFieldErrors(err) ?? {}
          if (fields.rating != null) setRatingError(fields.rating)
          if (fields.content != null) setContentError(fields.content)
          if (needsReviewValidationNotice(fields)) setFormError('提交信息有误，请检查后重试')
        } else if (err instanceof ApiError && err.code === 4001) {
          // 评价期已过：终态提示（区分于状态冲突）
          setFormError('评价期已过：订单完成已超过 30 天，无法再提交评价')
        } else if (err instanceof ApiError && err.code === 9003) {
          setFormError(errorText({ operation: 'reviewOrder', status: err.status, code: err.code,
            message: err.message, role: useAuthStore.getState().user?.role }))
          if (err.status === 409) { submitLock.current = false; setSubmitting(false); load() }
        } else if (!isTokenInvalidError(err)) {
          setFormError(errorMessage(err, '评价提交失败，请稍后重试'))
        }
      })
      .finally(() => {
        if (current()) { submitLock.current = false; setSubmitting(false) }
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

  const blockReason = order ? reviewBlockReason(order) : null

  return (
    <div className="page-container">
      <PageHeader title="评价订单" description="评价卖家本次交易；一单一评，提交后不可修改" />
      <p>订单操作需双方满足订单所属学校的认证条件；条件满足且订单状态允许时可重试</p>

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
                {order.product.title ?? '历史快照不可用'} · {formatPrice(order.amount)}
              </p>
              <p className="product-detail__seller-sub">评价对象：卖家</p>
            </section>

            <form className="order-review__form" onSubmit={handleSubmit} noValidate>
              <div className="form-field">
                <span className="form-field__label" id="review-rating-label">
                  评分（必填）
                </span>
                <div
                  className="rating-group"
                  role="radiogroup"
                  aria-labelledby="review-rating-label"
                  aria-required="true"
                  aria-invalid={ratingError ? true : undefined}
                  aria-describedby={ratingError ? 'review-rating-error' : undefined}
                >
                  {RATING_STARS.map((star) => {
                    const checked = rating === star
                    const filled = star <= rating
                    const tabIndex = (rating === 0 ? star === 1 : checked) ? 0 : -1
                    return (
                      <button
                        key={star}
                        ref={(el) => {
                          starRefs.current[star - 1] = el
                        }}
                        type="button"
                        role="radio"
                        aria-checked={checked}
                        aria-label={`${star} 星`}
                        tabIndex={tabIndex}
                        className={`rating-group__star${filled ? ' rating-group__star--active' : ''}`}
                        onClick={() => selectRating(star)}
                        onKeyDown={(event) => handleStarKeyDown(star, event)}
                      >
                        <svg
                          viewBox="0 0 24 24"
                          width="22"
                          height="22"
                          aria-hidden="true"
                          focusable="false"
                        >
                          <path d="M12 2.5l2.92 5.92 6.53.95-4.72 4.6 1.11 6.51L12 17.4l-5.84 3.08 1.11-6.51-4.72-4.6 6.53-.95L12 2.5z" />
                        </svg>
                      </button>
                    )
                  })}
                </div>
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
                  onChange={(e) => {
                    setContent(e.target.value)
                    setContentError(null)
                  }}
                  aria-invalid={contentError ? true : undefined}
                  aria-describedby={
                    contentError ? 'review-content-hint review-content-error' : 'review-content-hint'
                  }
                  status={contentError ? 'error' : undefined}
                />
                <p id="review-content-hint" className="form-field__hint">
                  0–{CONTENT_MAX} 字符（{Array.from(content).length}/{CONTENT_MAX}），可描述商品成色与交易体验。请勿填写个人敏感信息。
                </p>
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
