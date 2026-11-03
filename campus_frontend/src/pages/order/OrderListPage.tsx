import { Pagination, Result, Segmented, Select } from 'antd'
import { useCallback, useState } from 'react'
import { Link, Navigate, useLocation, useSearchParams } from 'react-router-dom'
import { listOrders, useOrderCover } from '../../api/orders'
import { OrderStatusTag } from '../../components/OrderStatusTag'
import { PageHeader } from '../../components/PageHeader'
import { StateView } from '../../components/StateView'
import { useQueryList } from '../../hooks/useQueryList'
import { useAuthPhase, useAuthStore, usePrivacyReadAllowed } from '../../stores/authStore'
import type { OrderStatus, OrderSummary, Paginated } from '../../types'
import { formatDateTime, formatPrice } from '../../utils/format'
import { CONDITION_TEXT, ORDER_STATUS_TEXT } from '../../utils/statusText'
import './order.css'

const PAGE_SIZE = 20

const ORDER_STATUSES: readonly OrderStatus[] = [
  'pending_payment',
  'paid',
  'completed',
  'cancelled',
  'closed',
]

const STATUS_OPTIONS: Array<{ label: string; value: OrderStatus }> = ORDER_STATUSES.map(
  (status) => ({ label: ORDER_STATUS_TEXT[status], value: status }),
)

type OrderRole = 'bought' | 'sold'

const ROLES: readonly OrderRole[] = ['bought', 'sold']

const ROLE_OPTIONS: Array<{ label: string; value: OrderRole }> = [
  { label: '我买到的', value: 'bought' },
  { label: '我卖出的', value: 'sold' },
]

function parseRole(value: string | null): OrderRole {
  return ROLES.find((role) => role === value) ?? 'bought'
}

function parseStatus(value: string | null): OrderStatus | null {
  return ORDER_STATUSES.find((status) => status === value) ?? null
}

function parsePositiveInt(value: string | null): number | null {
  if (value == null || value === '') return null
  const num = Number(value)
  return Number.isInteger(num) && num > 0 ? num : null
}

/**
 * 订单列表页（/orders?role=&status=&page=）：
 * - 「我买到的 / 我卖出的」视角切换 + 状态筛选 + 分页，全部同步 URL（replace:true，
 *   视角/筛选变更不压历史，回退不残留）；
 * - OrderSummary 卡片：快照商品、金额、状态、对方展示名；整卡链接进详情。
 */
export function OrderListPage() {
  const phase = useAuthPhase()
  const privacyAllowed = usePrivacyReadAllowed()
  const identityVersion = useAuthStore((state) => state.identityVersion)
  const location = useLocation()

  // 页面入口守卫（与路由层 RequireStudent 双层拦截；管理员无交易能力）
  if (phase === 'guest') {
    return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />
  }
  if (phase === 'unverified') {
    return <Navigate to="/certification" replace state={{ from: location.pathname + location.search }} />
  }
  if (phase === 'admin') {
    return <Navigate to="/" replace />
  }

  if (!privacyAllowed) return <Result status="warning" title="浏览器缓存控制器未验证" subTitle="请停止读取并关闭此页面，在安全环境重开。" />
  return <OrderList key={identityVersion} />
}

function OrderList() {
  const [searchParams, setSearchParams] = useSearchParams()

  const role = parseRole(searchParams.get('role'))
  const status = parseStatus(searchParams.get('status'))
  const page = parsePositiveInt(searchParams.get('page')) ?? 1

  /** 视角/筛选/页码变更：URL 为唯一真值（replace:true，回退不残留） */
  const navigateTo = useCallback(
    (patch: { role?: OrderRole; status?: OrderStatus | null; page?: number | null }): void => {
      const params = new URLSearchParams(searchParams)
      if ('role' in patch) {
        const nextRole = patch.role ?? 'bought'
        // role 缺省即 bought：写回 URL 保持书签语义明确
        params.set('role', nextRole)
      }
      if ('status' in patch) {
        if (patch.status == null) {
          params.delete('status')
        } else {
          params.set('status', patch.status)
        }
      }
      if ('page' in patch) {
        if (patch.page == null || patch.page <= 1) {
          params.delete('page')
        } else {
          params.set('page', String(patch.page))
        }
      }
      setSearchParams(params, { replace: true })
    },
    [searchParams, setSearchParams],
  )

  const fetchPage = useCallback((): Promise<Paginated<OrderSummary>> => {
    return listOrders({
      role,
      ...(status != null ? { status } : {}),
      page,
      page_size: PAGE_SIZE,
    })
  }, [role, status, page])

  const { data, loading, fetching, error, retry } = useQueryList(fetchPage)

  return (
    <div className="page-container">
      <PageHeader
        title="我的订单"
        description="我买到的与我卖出的订单，支持按状态筛选"
      />

      <div className="order-list__toolbar">
        <Segmented
          aria-label="订单视角"
          options={ROLE_OPTIONS}
          value={role}
          onChange={(value) => {
            const next = ROLES.find((item) => item === value)
            if (next) {
              navigateTo({ role: next, page: null })
            }
          }}
        />
        <Select
          id="order-list-status"
          aria-label="按状态筛选"
          className="order-list__status-select"
          placeholder="全部状态"
          allowClear
          options={STATUS_OPTIONS}
          value={status}
          onChange={(value) => navigateTo({ status: value ?? null, page: null })}
        />
      </div>

      <StateView
        loading={loading}
        error={error}
        onRetry={retry}
        empty={(data?.items.length ?? 0) === 0 && !fetching}
        emptyDescription={
          role === 'bought' ? '还没有买过商品，去逛逛吧' : '还没有卖出商品，去发布吧'
        }
      >
        {data && (
          <>
            <p className="product-list__meta" aria-live="polite">
              共 {data.total} 单
              {data.total > 0 ? ` · 第 ${data.page} / ${Math.max(data.pages, 1)} 页` : ''}
              {fetching ? ' · 更新中…' : ''}
            </p>
            <ul className="order-list__list" aria-label="订单列表" aria-busy={fetching || undefined}>
              {data.items.map((order) => (
                <li key={order.id}>
                  <OrderCard order={order} />
                </li>
              ))}
            </ul>
            <Pagination
              className="product-list__pagination"
              current={data.page}
              total={data.total}
              pageSize={data.page_size}
              showSizeChanger={false}
              hideOnSinglePage
              onChange={(next) => navigateTo({ page: next })}
            />
          </>
        )}
      </StateView>
    </div>
  )
}

/** 订单概要卡：快照商品 + 金额 + 状态 + 对方展示名；整卡链接进详情（键盘可达） */
function OrderCard({ order }: { order: OrderSummary }) {
  const [coverFailed, setCoverFailed] = useState(false)
  const cover = useOrderCover(order.id, order.product.cover?.url ?? null)
  return (
    <Link
      to={`/orders/${order.id}`}
      className="order-card"
      aria-label={`订单 ${order.order_no}，${ORDER_STATUS_TEXT[order.status]}，金额 ${formatPrice(order.amount)}`}
    >
      <div className="order-card__head">
        <OrderStatusTag status={order.status} />
        <span className="order-card__no">{order.order_no}</span>
        <span className="order-card__no">{formatDateTime(order.created_at)}</span>
      </div>
      <div className="order-card__body">
        {cover.status === 'loading' ? (
          <span className="order-card__cover-fallback" role="status">封面加载中…</span>
        ) : cover.status === 'ready' && !coverFailed ? (
          <img
            className="order-card__cover"
            src={cover.url}
            alt={order.product.title ?? '订单封面'}
            loading="lazy"
            decoding="async"
            onError={() => setCoverFailed(true)}
          />
        ) : (
          <span className="order-card__cover-fallback">
            历史封面不可用
          </span>
        )}
        <div className="order-card__info">
          <h3 className="order-card__title">{order.product.title ?? '历史快照不可用'}</h3>
          {order.product.condition && <p>{CONDITION_TEXT[order.product.condition]}</p>}
          <p className="order-card__counterpart">本人角色：{order.viewer_role === 'buyer' ? '买家' : '卖家'}</p>
        </div>
        <p className="order-card__amount">{formatPrice(order.amount)}</p>
      </div>
    </Link>
  )
}
