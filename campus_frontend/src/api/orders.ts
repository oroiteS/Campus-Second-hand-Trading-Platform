import { useEffect, useMemo, useState } from 'react'
import type {
  OrderCreateInput,
  OrderDetail,
  OrderListQuery,
  OrderSummary,
  Paginated,
  PayIntentData,
  PaymentChannel,
  PayStatusData,
  ReviewCreateInput,
  OrderReview,
} from '../types'
import { useAuthStore } from '../stores/authStore'
import { USE_MOCK } from './config'
import { http } from './http'
import {
  mockCancelOrder,
  mockCompleteOrder,
  mockCreateOrder,
  mockGetOrder,
  mockListOrders,
  mockPayIntent,
  mockPayStatus,
  mockReviewOrder,
  mockReadOrderCover,
} from './mock/orders'

/**
 * 交易域客户端（契约 0.4.0 orders tag 8 接口）。
 * 参数与返回类型全部引用 types.ts 生成类型；VITE_USE_MOCK=true 时切换契约同构 mock。
 */

/** 真实模式仍交浏览器请求服务端路径；mock 只在当前身份授权后解析展示数据。 */
export type OrderCoverState = { status: 'loading' } | { status: 'ready'; url: string } | { status: 'unavailable' }

export function useOrderCover(orderId: number, path: string | null): OrderCoverState {
  const version = useAuthStore((state) => state.identityVersion)
  const token = useAuthStore((state) => state.token)
  const user = useAuthStore((state) => state.user)
  const allowed = !!token && user?.role === 'student' && user.auth_status === 'approved' && user.status === 'active'
  const valid = Number.isSafeInteger(orderId) && orderId > 0 && path === `/api/images/order-covers/${orderId}`
  // 每次输入变化都得到新桶，旧结果即刻不可见；即使 A→B→A 也不会复用旧桶。
  const bucket = useMemo(() => ({ version, token, user, allowed, valid, path }), [version, token, user, allowed, valid, path])
  const [resolved, setResolved] = useState<{ bucket: object; result: OrderCoverState } | null>(null)
  useEffect(() => {
    if (!USE_MOCK || !allowed || !valid || !path || !token) return
    let current = true
    const isCurrent = () => {
      const state = useAuthStore.getState()
      return current && state.identityVersion === version && state.token === token && state.user === user && state.user?.auth_status === 'approved' && state.user.status === 'active'
    }
    void mockReadOrderCover(path).then((url) => {
      if (isCurrent()) setResolved({ bucket, result: { status: 'ready', url } })
    }).catch(() => { if (isCurrent()) setResolved({ bucket, result: { status: 'unavailable' } }) })
    return () => { current = false }
  }, [bucket, version, token, user, allowed, valid, path])
  if (!allowed || !valid || !path) return { status: 'unavailable' }
  if (!USE_MOCK) return { status: 'ready', url: path }
  return resolved?.bucket === bucket ? resolved.result : { status: 'loading' }
}

/** POST /api/orders：创建订单（下单即锁商品；自家/非 on_sale → 9003/3001） */
export function createOrder(body: OrderCreateInput): Promise<OrderDetail> {
  if (USE_MOCK) {
    return mockCreateOrder(body)
  }
  return http.post<OrderDetail>('/orders', body).then((res) => res.data)
}

/** GET /api/orders：订单列表（role=bought/sold 视角 + status 筛选分页） */
export function listOrders(query: OrderListQuery): Promise<Paginated<OrderSummary>> {
  if (USE_MOCK) {
    return mockListOrders(query)
  }
  return http
    .get<Paginated<OrderSummary>>('/orders', { params: query })
    .then((res) => res.data)
}

/** GET /api/orders/{id}：订单详情与状态时间线（买卖双方） */
export function getOrder(id: number): Promise<OrderDetail> {
  if (USE_MOCK) {
    return mockGetOrder(id)
  }
  return http.get<OrderDetail>(`/orders/${id}`).then((res) => res.data)
}

// 仅合并同身份同参数的并发请求，不声称服务端幂等或重放保证。
const pendingPayIntents = new Map<string, Promise<PayIntentData>>()
/** POST /api/orders/{id}/pay-intent：发起模拟支付（channel 缺省 wechat；body 可省略） */
export function payIntent(id: number, channel?: PaymentChannel): Promise<PayIntentData> {
  const key = `${useAuthStore.getState().identityVersion}:${id}:${channel ?? 'wechat'}`
  const pending = pendingPayIntents.get(key)
  if (pending) return pending
  const body: Record<string, PaymentChannel> | undefined = channel != null ? { channel } : undefined
  const request = (USE_MOCK ? mockPayIntent(id, channel ?? 'wechat') :
    http.post<PayIntentData>(`/orders/${id}/pay-intent`, body).then((res) => res.data))
    .finally(() => { pendingPayIntents.delete(key) })
  pendingPayIntents.set(key, request)
  return request
}

/** GET /api/orders/{id}/pay-status：查询支付状态（模拟支付恒 paid；轮询 1s × ≤10 次） */
export function payStatus(id: number): Promise<PayStatusData> {
  if (USE_MOCK) {
    return mockPayStatus(id)
  }
  return http.get<PayStatusData>(`/orders/${id}/pay-status`).then((res) => res.data)
}

/** POST /api/orders/{id}/complete：确认交易完成（仅买家、仅 paid） */
export function completeOrder(id: number): Promise<OrderDetail> {
  if (USE_MOCK) {
    return mockCompleteOrder(id)
  }
  return http.post<OrderDetail>(`/orders/${id}/complete`).then((res) => res.data)
}

/** POST /api/orders/{id}/cancel：取消订单（按状态分叉；已支付协商取消置 refunded） */
export function cancelOrder(id: number): Promise<OrderDetail> {
  if (USE_MOCK) {
    return mockCancelOrder(id)
  }
  return http.post<OrderDetail>(`/orders/${id}/cancel`).then((res) => res.data)
}

/** POST /api/orders/{id}/review：提交评价（rating 1–5 必填；重复 9003 / 超窗 4001） */
export function reviewOrder(id: number, body: ReviewCreateInput): Promise<OrderReview> {
  if (USE_MOCK) {
    return mockReviewOrder(id, body)
  }
  return http.post<OrderReview>(`/orders/${id}/review`, body).then((res) => res.data)
}
