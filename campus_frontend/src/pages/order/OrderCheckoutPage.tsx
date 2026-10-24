import { Button, Input, Result } from 'antd'
import { useCallback, useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { createOrder } from '../../api/orders'
import { getProduct } from '../../api/products'
import { ApiError } from '../../api/http'
import { PageHeader } from '../../components/PageHeader'
import { StateView } from '../../components/StateView'
import { useQueryList } from '../../hooks/useQueryList'
import { useAuthPhase, useAuthStore } from '../../stores/authStore'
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

/**
 * 下单确认页（/orders/checkout?productId=）：
 * - 读取商品概要 → deal_place(≤50) / buyer_remark(≤200) 表单（客户端预检 + 9001 字段级内联）；
 * - 成功跳订单详情；自家商品 / 非 on_sale 商品在详情页已挡入口，直连 URL 落
 *   3001（锁定 / 已售 / 已下架）或 9003（自家）错误态（role="alert"）。
 */
export function OrderCheckoutPage() {
  const phase = useAuthPhase()
  const location = useLocation()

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

  return <OrderCheckout />
}

function OrderCheckout() {
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const currentUser = useAuthStore((s) => s.user)

  const productId = Number(searchParams.get('productId'))
  const validId = Number.isInteger(productId) && productId > 0

  // fetcher 按 productId memoize（useQueryList 以引用为依赖；非法 id 时 enabled=false 不发请求）
  const fetchProduct = useCallback(() => getProduct(productId), [productId])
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
          product && <CheckoutForm key={product.id} product={product} />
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
    if (submitting) return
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
    setSubmitting(true)
    createOrder({
      product_id: product.id,
      ...(dealPlace.trim() !== '' ? { deal_place: dealPlace } : {}),
      ...(buyerRemark.trim() !== '' ? { buyer_remark: buyerRemark } : {}),
    })
      .then((order) => {
        navigate(`/orders/${order.id}`, { replace: true })
      })
      .catch((err: unknown) => {
        if (err instanceof ApiError && err.code === 9001) {
          setFieldErrors(extractFieldErrors(err) ?? {})
        } else if (!isTokenInvalidError(err)) {
          setFormError(errorMessage(err, '下单失败，请稍后重试'))
        }
      })
      .finally(() => {
        setSubmitting(false)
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
          <p className="order-checkout__product-price">{formatPrice(product.price)}</p>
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
              fieldErrors.deal_place ? 'checkout-deal-place-error' : 'checkout-deal-place-hint'
            }
            status={fieldErrors.deal_place ? 'error' : undefined}
          />
          <p id="checkout-deal-place-hint" className="form-field__hint">
            线下面交地点，0–{DEAL_PLACE_MAX} 字符（{dealPlace.length}/{DEAL_PLACE_MAX}）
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
                ? 'checkout-buyer-remark-error'
                : 'checkout-buyer-remark-hint'
            }
            status={fieldErrors.buyer_remark ? 'error' : undefined}
          />
          <p id="checkout-buyer-remark-hint" className="form-field__hint">
            给卖家的留言，0–{BUYER_REMARK_MAX} 字符（{buyerRemark.length}/{BUYER_REMARK_MAX}）
          </p>
          {fieldErrors.buyer_remark && (
            <p id="checkout-buyer-remark-error" className="form-field__error" role="alert">
              {fieldErrors.buyer_remark}
            </p>
          )}
        </div>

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
            aria-busy={submitting}
          >
            提交订单（{formatPrice(product.price)}）
          </Button>
          <Link to={`/products/${product.id}`}>返回商品详情</Link>
        </div>
      </form>
    </div>
  )
}
