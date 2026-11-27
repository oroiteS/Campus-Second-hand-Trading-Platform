import { Button, Input, Result } from 'antd'
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { createOrder } from '../../api/orders'
import { getProduct } from '../../api/products'
import { ApiError } from '../../api/http'
import { PageHeader } from '../../components/PageHeader'
import { StateView } from '../../components/StateView'
import { useQueryList } from '../../hooks/useQueryList'
import { isOrderCheckRequired, setOrderCheckRequired, useAuthPhase, useAuthStore, usePrivacyReadAllowed } from '../../stores/authStore'
import type { ProductDetail } from '../../types'
import { errorMessage, extractFieldErrors, isTokenInvalidError } from '../../utils/apiError'
import { formatPrice } from '../../utils/format'
import { CONDITION_TEXT } from '../../utils/statusText'
import {
  validateBuyerRemarkOptional,
  validateDealPlaceOptional,
} from '../../utils/validators'
import '../product/product.css'
import './order.css'

const DEAL_PLACE_MAX = 50
const BUYER_REMARK_MAX = 200

function needsCheckoutValidationNotice(fields: Record<string, string>): boolean {
  const keys = Object.keys(fields)
  return keys.length === 0 || keys.some((key) =>
    !['deal_place', 'buyer_remark'].includes(key) || !fields[key].trim(),
  )
}

/**
 * 下单确认页（/orders/checkout?productId=）：
 * - 读取商品概要 → deal_place(≤50) / buyer_remark(≤200) 表单（客户端预检 + 9001 字段级内联）；
 * - 成功跳订单详情；自家商品 / 非 on_sale 商品在详情页已挡入口，直连 URL 落
 *   3001（锁定 / 已售 / 已下架）或 9003（自家）错误态（role="alert"）。
 */
export function OrderCheckoutPage() {
  const phase = useAuthPhase()
  const privacyAllowed = usePrivacyReadAllowed()
  const identityVersion = useAuthStore((state) => state.identityVersion)
  const location = useLocation()
  const [searchParams] = useSearchParams()

  // 页面入口守卫（与路由层 RequireStudent 双层拦截）
  if (phase === 'guest') {
    return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />
  }
  if (phase === 'unverified') {
    return <Navigate to="/certification" replace state={{ from: location.pathname + location.search }} />
  }
  if (phase === 'admin') {
    return <Navigate to="/" replace />
  }

  if (!privacyAllowed) return <Result status="warning" title="浏览器缓存控制器未验证" subTitle="请停止读取并关闭此页面；若曾提交订单，请用原账号认证后查看我买到的订单，勿重复提交。" />
  return <OrderCheckout key={`${identityVersion}:${searchParams.get('productId') ?? ''}`} />
}

function OrderCheckout() {
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const currentUser = useAuthStore((s) => s.user)
  const identityVersion = useAuthStore((s) => s.identityVersion)

  const productId = Number(searchParams.get('productId'))
  const validId = Number.isInteger(productId) && productId > 0

  // fetcher 按 productId memoize（useQueryList 以引用为依赖；非法 id 时 enabled=false 不发请求）
  const fetchProduct = useCallback(async () => {
    if (navigator.serviceWorker?.controller) throw new Error('浏览器缓存控制器未验证，已停止读取')
    const result = await getProduct(productId, { fresh: true })
    if (result.id !== productId || !Number.isFinite(result.price) || navigator.serviceWorker?.controller) throw new Error('商品信息无效，请重试')
    return result
  }, [productId])
  const { data: product, loading, error, retry } = useQueryList(fetchProduct, validId)

  // 非法 id（缺参/非正整数）：直接 404 语义
  if (!validId) {
    return (
      <div className="page-container">
        <PageHeader title="确认下单" />
        <Result
          status="404"
          title="404"
          subTitle="缺少商品参数，无法下单"
          extra={<Button type="primary" onClick={() => navigate('/products')}>去商品列表</Button>}
        />
      </div>
    )
  }

  const isOwnProduct = product?.seller != null && currentUser != null && product.seller.id === currentUser.id
  const notOnSale = product != null && product.status !== 'on_sale'

  return (
    <div className="page-container">
      <PageHeader title="确认下单" description="下单后商品将锁定为交易中，请在 30 分钟内完成支付" />

      <StateView
        loading={loading}
        error={error}
        onRetry={retry}
        empty={!loading && !error && product == null}
        emptyDescription="商品不存在或无权访问"
      >
        {(notOnSale || isOwnProduct) && product ? (
          <div role="alert">
            <Result
              status="error"
              title={isOwnProduct ? '不能购买自己发布的商品' : '商品当前不可购买'}
              subTitle={
                isOwnProduct
                  ? '下单入口仅对他人在售商品开放'
                  : '商品已被锁定、已售出或已下架，无法下单'
              }
              extra={<Button type="primary" onClick={() => navigate('/products')}>去商品列表</Button>}
            />
          </div>
        ) : (
          product && <CheckoutForm key={`${identityVersion}-${currentUser?.id}-${product.id}`} product={product} />
        )}
      </StateView>
    </div>
  )
}

/** 下单表单（key = 商品 id 重挂载：路由内切换商品时表单与错误零残留，无需 effect 同步） */
function CheckoutForm({ product }: { product: ProductDetail }) {
  const navigate = useNavigate()
  const [dealPlace, setDealPlace] = useState('')
  const [buyerRemark, setBuyerRemark] = useState('')
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [confirmed, setConfirmed] = useState<ProductDetail | null>(product)
  const [refreshing, setRefreshing] = useState(false)
  const [unknown, setUnknown] = useState(isOrderCheckRequired)
  const [blocked, setBlocked] = useState(!!navigator.serviceWorker?.controller)
  const requestSeq = useRef(0)
  const submitLock = useRef(false)

  useEffect(() => {
    const onControllerChange = () => {
      requestSeq.current += 1
      setConfirmed(null)
      setBlocked(true)
      if (submitLock.current) setUnknown(true)
    }
    navigator.serviceWorker?.addEventListener('controllerchange', onControllerChange)
    return () => {
      requestSeq.current += 1
      navigator.serviceWorker?.removeEventListener('controllerchange', onControllerChange)
    }
  }, [])

  async function refreshPrice(): Promise<void> {
    if (unknown || submitting || refreshing) return
    const sequence = ++requestSeq.current
    const token = useAuthStore.getState().token
    setConfirmed(null)
    if (navigator.serviceWorker?.controller) {
      setBlocked(true)
      return
    }
    setRefreshing(true)
    setFormError(null)
    try {
      const result = await getProduct(product.id, { fresh: true })
      if (sequence !== requestSeq.current || token !== useAuthStore.getState().token || navigator.serviceWorker?.controller) return
      if (result.id !== product.id || result.status !== 'on_sale' || !Number.isFinite(result.price) ||
          result.seller?.id === useAuthStore.getState().user?.id) {
        throw new Error('商品当前不可购买')
      }
      setConfirmed(result)
    } catch (err) {
      if (sequence === requestSeq.current && token === useAuthStore.getState().token) setFormError(errorMessage(err, '刷新失败，请重试'))
    } finally {
      if (sequence === requestSeq.current) setRefreshing(false)
    }
  }

  function clearFieldError(field: string): void {
    setFieldErrors((prev) => {
      if (!(field in prev)) {
        return prev
      }
      const next = { ...prev }
      delete next[field]
      return next
    })
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault()
    if (submitLock.current || submitting || refreshing || unknown || blocked || !confirmed || navigator.serviceWorker?.controller) return
    const sequence = requestSeq.current
    const token = useAuthStore.getState().token
    // 客户端预检（validators 同源；非法拦截不发请求）
    const nextErrors: Record<string, string> = {}
    const placeError = validateDealPlaceOptional(dealPlace)
    if (placeError) nextErrors.deal_place = placeError
    const remarkError = validateBuyerRemarkOptional(buyerRemark)
    if (remarkError) nextErrors.buyer_remark = remarkError
    if (Object.keys(nextErrors).length > 0) {
      setFieldErrors(nextErrors)
      return
    }
    setFieldErrors({})
    setFormError(null)
    if (!setOrderCheckRequired(true)) {
      setUnknown(true)
      setFormError('无法保存人工核查提醒，请停止下单')
      return
    }
    submitLock.current = true
    setSubmitting(true)
    createOrder({
      product_id: product.id,
      expected_price: confirmed.price,
      ...(dealPlace !== '' ? { deal_place: dealPlace } : {}),
      ...(buyerRemark !== '' ? { buyer_remark: buyerRemark } : {}),
    })
      .then((order) => {
        if (sequence !== requestSeq.current || token !== useAuthStore.getState().token) return
        const snapshot = order?.product
        const validResponse = order && Number.isInteger(order.id) && order.id > 0 &&
          typeof order.order_no === 'string' && order.order_no.length > 0 &&
          order.viewer_role === 'buyer' && order.status === 'pending_payment' &&
          typeof order.amount === 'number' && Number.isFinite(order.amount) && order.amount === confirmed.price &&
          typeof order.created_at === 'string' && Number.isFinite(Date.parse(order.created_at)) &&
          snapshot?.snapshot_state === 'available' && typeof snapshot.title === 'string' &&
          typeof snapshot.condition === 'string' && typeof snapshot.cover?.url === 'string' &&
          (order.deal_place === null || typeof order.deal_place === 'string') &&
          (order.buyer_remark === null || typeof order.buyer_remark === 'string') &&
          (order.pay_deadline === null || typeof order.pay_deadline === 'string') &&
          Array.isArray(order.timeline) && order.timeline.every((item) => item && item.operator?.label === '操作方不可确定' && item.note === '订单状态已更新') &&
          order.payment === null && order.review === null && !('buyer' in order) && !('seller' in order)
        if (!validResponse) {
          setUnknown(true)
          setConfirmed(null)
          return
        }
        setOrderCheckRequired(false)
        navigate(`/orders/${order.id}`, { replace: true })
      })
      .catch((err: unknown) => {
        if (sequence !== requestSeq.current || token !== useAuthStore.getState().token) return
        if (!(err instanceof ApiError) || err.status == null || err.status >= 500 || err.code === -1) {
          setUnknown(true)
          setConfirmed(null)
        } else if (err.status === 409 && err.code === 9003 && err.message === '商品价格已变化，请刷新后重新确认') {
          setOrderCheckRequired(false)
          setConfirmed(null)
          setFormError(err.message)
        } else if (err.code === 9001) {
          setOrderCheckRequired(false)
          const fields = extractFieldErrors(err) ?? {}
          setFieldErrors(fields)
          if (needsCheckoutValidationNotice(fields)) setFormError('提交信息有误，请检查后重试')
        } else if (!isTokenInvalidError(err)) {
          setOrderCheckRequired(false)
          setFormError(errorMessage(err, '下单失败，请稍后重试'))
        }
      })
      .finally(() => {
        submitLock.current = false
        if (sequence === requestSeq.current && token === useAuthStore.getState().token) setSubmitting(false)
      })
  }

  return (
    <div className="order-checkout">
      <section className="order-checkout__product" aria-label="商品信息">
        {product.cover ? (
          <img
            className="order-checkout__cover"
            src={product.cover.url}
            alt={product.title}
            loading="lazy"
            decoding="async"
          />
        ) : (
          <span className="order-checkout__cover" aria-hidden="true" />
        )}
        <div className="order-checkout__product-info">
          <h2 className="order-checkout__product-title">{product.title}</h2>
          <p className="order-checkout__product-price">{confirmed ? formatPrice(confirmed.price) : '价格待确认'}</p>
          <p className="order-checkout__product-meta">
            {CONDITION_TEXT[product.condition]}
            {product.campus ? ` · ${product.campus.name}` : ''}
            {` · 卖家 ${product.seller?.display_name ?? '—'}`}
          </p>
        </div>
      </section>

      <form className="order-checkout__form" onSubmit={handleSubmit} noValidate>
        <div className="form-field">
          <label htmlFor="checkout-deal-place" className="form-field__label">
            交易地点（可选）
          </label>
          <Input
            id="checkout-deal-place"
            allowClear
            value={dealPlace}
            onChange={(e) => {
              setDealPlace(e.target.value)
              clearFieldError('deal_place')
            }}
            aria-invalid={fieldErrors.deal_place ? true : undefined}
            aria-describedby={
              fieldErrors.deal_place ? 'checkout-deal-place-hint checkout-deal-place-error' : 'checkout-deal-place-hint'
            }
            status={fieldErrors.deal_place ? 'error' : undefined}
          />
          <p id="checkout-deal-place-hint" className="form-field__hint">
            线下面交地点，0–{DEAL_PLACE_MAX} 字符（{Array.from(dealPlace).length}/{DEAL_PLACE_MAX}）。请勿填写个人敏感信息。
          </p>
          {fieldErrors.deal_place && (
            <p id="checkout-deal-place-error" className="form-field__error" role="alert">
              {fieldErrors.deal_place}
            </p>
          )}
        </div>

        <div className="form-field">
          <label htmlFor="checkout-buyer-remark" className="form-field__label">
            买家备注（可选）
          </label>
          <Input.TextArea
            id="checkout-buyer-remark"
            rows={3}
            value={buyerRemark}
            onChange={(e) => {
              setBuyerRemark(e.target.value)
              clearFieldError('buyer_remark')
            }}
            aria-invalid={fieldErrors.buyer_remark ? true : undefined}
            aria-describedby={
              fieldErrors.buyer_remark
                ? 'checkout-buyer-remark-hint checkout-buyer-remark-error'
                : 'checkout-buyer-remark-hint'
            }
            status={fieldErrors.buyer_remark ? 'error' : undefined}
          />
          <p id="checkout-buyer-remark-hint" className="form-field__hint">
            给卖家的留言，0–{BUYER_REMARK_MAX} 字符（{Array.from(buyerRemark).length}/{BUYER_REMARK_MAX}）。请勿填写个人敏感信息。
          </p>
          {fieldErrors.buyer_remark && (
            <p id="checkout-buyer-remark-error" className="form-field__error" role="alert">
              {fieldErrors.buyer_remark}
            </p>
          )}
        </div>

        {unknown && <p role="alert">下单结果未确定，请勿重复提交；使用原账号重新登录并完成所需认证后查看我买到的订单</p>}
        {blocked && <p role="alert">浏览器缓存控制器未验证，请停止操作并关闭此页面。</p>}
        {formError && (
          <p className="form-field__error" role="alert">
            {formError}
          </p>
        )}

        <div className="order-detail__actions">
          <Button
            type="primary"
            htmlType="submit"
            loading={submitting}
            disabled={!confirmed || refreshing || unknown || blocked}
            aria-busy={submitting}
          >
            提交订单{confirmed ? `（${formatPrice(confirmed.price)}）` : ''}
          </Button>
          <Button onClick={() => void refreshPrice()} disabled={submitting || refreshing || unknown || blocked} loading={refreshing} aria-busy={refreshing}>刷新价格</Button>
          <Link to={`/products/${product.id}`}>返回商品详情</Link>
        </div>
      </form>
    </div>
  )
}
