import dayjs from 'dayjs'
import { useAuthStore } from '../../stores/authStore'
import type {
  OrderCreateInput,
  OrderDetail,
  OrderListQuery,
  OrderReview,
  OrderStatus,
  OrderStatusLogItem,
  OrderSummary,
  Paginated,
  PayIntentData,
  PaymentChannel,
  PaymentStatus,
  PayStatusData,
  ReviewCreateInput,
  ReviewItem,
  UserSummary,
} from '../../types'
import { delay } from '../../utils/delay'
import { ApiError } from '../http'
import { paginate } from './paginate'
import {
  addFavoriteRecord,
  findProduct,
  findProductByTitle,
  requireVerifiedStudentFor,
  setTradingBuyer,
} from './products'
import {
  MOCK_ACCOUNTS,
  MOCK_SELLERS,
  creditScoreOf,
  requireMockCurrentUser,
  requireVerifiedSession,
  lookupProfileForPublic,
  reviewsByUser,
  toUserSummary,
} from './users'

/**
 * 交易域 mock（orders tag 8 接口，消费冻结契约 0.6.0）。
 *
 * 订单池种子覆盖五状态 × 买卖两视角（演示账号 student02 / id 1002）：
 * - 买家视角：pending_payment / paid / completed（未评 / 已评 / 超窗）/ cancelled / closed；
 * - 卖家视角：pending_payment / paid / completed（等待买家评价）/ cancelled / closed。
 *
 * 新订单保存不可变匿名商品快照；旧种子不可用时不从当前商品回填。
 * 下单锁定 / 取消回架 / 完成转售仍联动商品权威池。
 *
 * 支付链路（AC-11 口径）：pay-intent 创建 pending 支付记录 → pay-status **查询即推进**
 * （首查置 paid、订单转 paid、写流水；已 paid 幂等；未发起支付 → 9003 不自动补建）。
 *
 * qr_content 为固定文案常量（与契约示例逐字一致）。
 */

const QR_CONTENT = '校园二手交易平台模拟支付：本二维码不具备真实支付能力'

/** 延时 mock 在执行时不得借用切换后的账号。 */
function captureIdentity(): () => void {
  const version = useAuthStore.getState().identityVersion
  return () => {
    if (useAuthStore.getState().identityVersion !== version) throw new ApiError(-1, '请求已失效', null)
  }
}

/** 支付超时窗口（分钟；契约 OrderDetail.pay_deadline = created_at + 30 分钟） */
const PAY_TIMEOUT_MINUTES = 30

/** 评价窗口（天；REVIEW_WINDOW_DAYS 联调默认 30） */
const REVIEW_WINDOW_DAYS = 30

const ORDER_CONFLICT_MESSAGE = '订单当前不可操作，请稍后刷新重试'

/** 订单池内部形态（响应时逐字段映射为契约 OrderSummary / OrderDetail） */
export interface MockOrder {
  id: number
  orderNo: string
  status: OrderStatus
  amount: number
  productId: number
  schoolId: number
  snapshot: OrderSummary['product']
  buyerId: number
  sellerId: number
  dealPlace: string | null
  buyerRemark: string | null
  createdAt: string
  payDeadline: string
  /** 支付记录（pay-intent 创建；null = 未发起支付） */
  payment: {
    channel: PaymentChannel
    status: PaymentStatus
    transactionNo: string
    paidAt: string | null
  } | null
  logs: OrderStatusLogItem[]
  review: ReviewItem | null
  /** 评价截止（completed_at + 30 天；仅 completed 后有评价窗口） */
  completedAt: string | null
}

const ORDERS: MockOrder[] = []
// 模拟的每单独立字节副本；绝不在订单 JSON 中交付 data URI。
const ORDER_COVERS = new Map<number, string>()
const coverPath = (id: number) => `/api/images/order-covers/${id}`
function copyCover(id: number, source: string): boolean {
  // 只接受本地 mock 图，绝不跟随商品 URL 发网络请求。
  if (!/^data:image\/(?:png|jpeg|gif|webp|svg\+xml)[;,]/i.test(source)) return false
  ORDER_COVERS.set(id, source)
  return true
}

/** 仅模拟展示桥：已交付的 data URI 无法撤回，不代表真实源站鉴权。 */
export function mockReadOrderCover(path: string): Promise<string> {
  const checkIdentity = captureIdentity()
  return delay(100).then(() => {
    checkIdentity()
    const user = requireVerifiedSession()
    const match = /^\/api\/images\/order-covers\/([1-9][0-9]*)$/.exec(path)
    const id = match ? Number(match[1]) : NaN
    if (user.role !== 'student' || !Number.isSafeInteger(id)) throw new ApiError(9002, '图片不存在', null, 404)
    const order = ORDERS.find((item) => item.id === id && (item.buyerId === user.id || item.sellerId === user.id))
    const bytes = order && ORDER_COVERS.get(id)
    if (!bytes) throw new ApiError(9002, '图片不存在', null, 404)
    return bytes
  })
}

/** 仅供缺图场景测试，模拟已保存文件丢失。 */
export function removeMockOrderCoverForTest(id: number): void { ORDER_COVERS.delete(id) }
export function allMockOrders(): readonly MockOrder[] { return ORDERS }

/** 管理统计直接读取订单权威池。 */
export function orderCountOf(userId: number): number {
  return ORDERS.filter((order) => order.buyerId === userId || order.sellerId === userId).length
}
export function activeOrderCountOf(productId: number): number {
  return ORDERS.filter((order) => order.productId === productId &&
    (order.status === 'pending_payment' || order.status === 'paid')).length
}

let orderSeed = 1100

function nextOrderId(): number {
  orderSeed += 1
  return orderSeed
}

/** order_no 生成：ORD + yyyyMMddHHMMSS + 6 位随机大写十六进制（契约口径） */
function generateOrderNo(at: dayjs.Dayjs): string {
  const random = Array.from({ length: 6 }, () =>
    '0123456789ABCDEF'.charAt(Math.floor(Math.random() * 16)),
  ).join('')
  return `ORD${at.format('YYYYMMDDHHmmss')}${random}`
}

/** 模拟支付流水号（PAY + 时间戳 + 6 位随机大写十六进制） */
function generateTransactionNo(at: dayjs.Dayjs): string {
  const random = Array.from({ length: 6 }, () =>
    '0123456789ABCDEF'.charAt(Math.floor(Math.random() * 16)),
  ).join('')
  return `PAY${at.format('YYYYMMDDHHmmss')}${random}`
}

/** 订单内 buyer/seller UserSummary 解析：mock 账号仓库 → 静态卖家池 → 兜底占位（防探测不泄露） */
function userSummaryById(userId: number): UserSummary {
  const account = MOCK_ACCOUNTS.find((item) => item.profile.id === userId)
  if (account) {
    return toUserSummary(account.profile)
  }
  const seller = MOCK_SELLERS[userId]
  if (seller) {
    return toUserSummary(seller)
  }
  return {
    id: userId,
    display_name: `用户 ${userId}`,
    nickname: `用户 ${userId}`,
    credit_score: null,
    auth_status: 'approved',
    role: 'student',
  }
}

function logItem(
  fromStatus: OrderStatus | null,
  toStatus: OrderStatus,
  operatorId: number,
  note: string,
  at: dayjs.Dayjs,
): OrderStatusLogItem {
  void operatorId
  void note
  return {
    from_status: fromStatus,
    to_status: toStatus,
    operator: { label: '操作方不可确定' },
    note: '订单状态已更新',
    created_at: at.format('YYYY-MM-DDTHH:mm:ssZ'),
  }
}

/** 订单概要（契约 OrderSummary：商品快照实时关联，deleted → null） */
function toOrderSummary(order: MockOrder): OrderSummary {
  const viewer = requireMockCurrentUser()
  return {
    id: order.id,
    order_no: order.orderNo,
    status: order.status,
    amount: order.amount,
    product: structuredClone(order.snapshot),
    viewer_role: viewer.id === order.buyerId ? 'buyer' : 'seller',
    created_at: order.createdAt,
  }
}

/** 订单详情（契约 OrderDetail：allOf 展开 + timeline/payment/review 全装配） */
function toOrderDetail(order: MockOrder): OrderDetail {
  return {
    ...toOrderSummary(order),
    deal_place: order.dealPlace,
    buyer_remark: order.buyerRemark,
    pay_deadline: order.payDeadline,
    timeline: order.logs.map((item) => ({ ...item, operator: { ...item.operator } })),
    payment: order.payment
      ? {
          channel: order.payment.channel,
          status: order.payment.status,
          transaction_no: order.payment.transactionNo,
          paid_at: order.payment.paidAt,
        }
      : null,
    review: order.review ? {
      id: order.review.id,
      order_id: order.id,
      rating: order.review.rating,
      content: order.review.content ?? null,
      reviewer: { label: '买家' },
      created_at: order.review.created_at,
      product_title: order.snapshot.title,
    } : null,
  }
}

// ---- 种子装配（模块加载时一次；商品状态直接联动商品池演示状态机） ----

interface SeedSpec {
  id: number
  /** 商品定位：池内既有商品标题 */
  productTitle: string
  buyerId: number
  sellerId: number
  status: OrderStatus
  /** 状态前置偏移（分钟/天等，相对模块加载时刻） */
  createdAtOffsetMinutes: number
  /** paid 相对 created 的分钟数（无支付流程的 cancelled/closed 直接取消） */
  paidAfterMinutes: number | null
  /** completed/cancelled/closed 相对 created 的分钟数 */
  settledAfterMinutes: number | null
  /** 完成后是否已评价（买家视角 completed 订单） */
  reviewed?: boolean
  dealPlace: string | null
  buyerRemark: string | null
  /** 买家视角种子评价内容（reviewed = true 时装配 ReviewItem） */
  reviewContent?: string
}

const BUYER_ID = 1002 // 演示账号 student02（小明）

const SEEDS: SeedSpec[] = [
  // ---- 买家视角（1002 买他人商品） ----
  {
    id: 1001, productTitle: '罗技 K845 机械键盘 98 新', buyerId: BUYER_ID, sellerId: 3001,
    status: 'pending_payment', createdAtOffsetMinutes: -5, paidAfterMinutes: null, settledAfterMinutes: null,
    dealPlace: '东校区图书馆北侧单车棚', buyerRemark: '周末中午方便线下交易',
  },
  {
    id: 1002, productTitle: 'iPhone 13 128G 国行双卡', buyerId: BUYER_ID, sellerId: 3002,
    status: 'paid', createdAtOffsetMinutes: -60, paidAfterMinutes: 6, settledAfterMinutes: null,
    dealPlace: '西校区南门快递驿站旁', buyerRemark: null,
  },
  {
    id: 1003, productTitle: '小米真无线蓝牙耳机 Air2', buyerId: BUYER_ID, sellerId: 3003,
    status: 'completed', createdAtOffsetMinutes: -3 * 24 * 60, paidAfterMinutes: 10, settledAfterMinutes: 2 * 24 * 60,
    dealPlace: '东校区第二食堂门口', buyerRemark: '希望配件齐全',
  },
  {
    id: 1004, productTitle: 'iPad 第九代 64G WiFi 版', buyerId: BUYER_ID, sellerId: 3004,
    status: 'completed', createdAtOffsetMinutes: -10 * 24 * 60, paidAfterMinutes: 8, settledAfterMinutes: 9 * 24 * 60,
    reviewed: true, reviewContent: '键盘成色与描述一致，卖家很爽快，线下交接顺利。',
    dealPlace: '东校区图书馆北侧单车棚', buyerRemark: null,
  },
  {
    // 超窗演示单：75 天前下单、44 天后确认（完成于 31 天前）→ 评价 4001（窗口 30 天）
    id: 1005, productTitle: 'Kindle Paperwhite 4 8G', buyerId: BUYER_ID, sellerId: 3001,
    status: 'completed', createdAtOffsetMinutes: -75 * 24 * 60, paidAfterMinutes: 15, settledAfterMinutes: 44 * 24 * 60,
    dealPlace: null, buyerRemark: null,
  },
  {
    id: 1006, productTitle: '客制化键帽套装 108 键', buyerId: BUYER_ID, sellerId: 3002,
    status: 'cancelled', createdAtOffsetMinutes: -2 * 24 * 60, paidAfterMinutes: null, settledAfterMinutes: 30,
    dealPlace: '东校区 5 号教学楼大厅', buyerRemark: '临时有事，先取消',
  },
  {
    id: 1007, productTitle: '屏幕清洁套装（清洁泥+软刷）', buyerId: BUYER_ID, sellerId: 3003,
    status: 'closed', createdAtOffsetMinutes: -5 * 24 * 60, paidAfterMinutes: null, settledAfterMinutes: PAY_TIMEOUT_MINUTES,
    dealPlace: null, buyerRemark: null,
  },
  // ---- 卖家视角（他人买 1002 发布的商品） ----
  {
    id: 1008, productTitle: '显示器桌面支架臂', buyerId: 3001, sellerId: BUYER_ID,
    status: 'pending_payment', createdAtOffsetMinutes: -12, paidAfterMinutes: null, settledAfterMinutes: null,
    dealPlace: '西校区生活区篮球场', buyerRemark: '晚上 8 点后方便取',
  },
  {
    id: 1009, productTitle: 'iPad Air 5 保护壳 带笔槽', buyerId: 3004, sellerId: BUYER_ID,
    status: 'paid', createdAtOffsetMinutes: -90, paidAfterMinutes: 20, settledAfterMinutes: null,
    dealPlace: '东校区快递中心', buyerRemark: null,
  },
  {
    id: 1010, productTitle: '宿舍床头小台灯 触摸调光', buyerId: 3002, sellerId: BUYER_ID,
    status: 'completed', createdAtOffsetMinutes: -4 * 24 * 60, paidAfterMinutes: 5, settledAfterMinutes: 3 * 24 * 60,
    dealPlace: '西校区南门', buyerRemark: '台灯成色很好，谢谢',
  },
  {
    // 已支付协商取消（contract：payment 置 refunded、商品回架；买家/卖家两视角均可见）
    id: 1011, productTitle: '考研政治全套资料 肖四肖八', buyerId: 3003, sellerId: BUYER_ID,
    status: 'cancelled', createdAtOffsetMinutes: -6 * 24 * 60, paidAfterMinutes: 20, settledAfterMinutes: 60,
    dealPlace: null, buyerRemark: null,
  },
  {
    id: 1012, productTitle: '罗技 M330 静音蓝牙鼠标', buyerId: 3004, sellerId: BUYER_ID,
    status: 'closed', createdAtOffsetMinutes: -7 * 24 * 60, paidAfterMinutes: null, settledAfterMinutes: PAY_TIMEOUT_MINUTES,
    dealPlace: null, buyerRemark: null,
  },
]

/**
 * 订单种子装配：按标题定位商品池商品并联动其状态；指定新单保存快照，旧单不可用。
 * 商品状态即订单生命周期的商品侧投影：pending/paid → trading、completed → sold、
 * cancelled/closed → on_sale。
 */
function initOrders(): void {
  const now = dayjs()
  for (const seed of SEEDS) {
    const product = findProductByTitle(seed.productTitle)
    if (!product) {
      continue
    }
    const createdAt = now.add(seed.createdAtOffsetMinutes, 'minute')
    const payDeadline = createdAt.add(PAY_TIMEOUT_MINUTES, 'minute')
    const logs: OrderStatusLogItem[] = [
      logItem(null, 'pending_payment', seed.buyerId, '创建订单，锁定商品', createdAt),
    ]
    let payment: MockOrder['payment'] = null
    let completedAt: string | null = null
    let review: ReviewItem | null = null

    // 商品状态联动（与后端状态机流入边一致）；trading 商品的买方映射同步维护
    if (seed.status === 'pending_payment' || seed.status === 'paid') {
      product.status = 'trading'
      setTradingBuyer(product.id, seed.buyerId)
    } else if (seed.status === 'completed') {
      product.status = 'sold'
      setTradingBuyer(product.id, null)
    } else {
      product.status = 'on_sale'
      setTradingBuyer(product.id, null)
    }

    if (seed.paidAfterMinutes != null) {
      const paidAt = createdAt.add(seed.paidAfterMinutes, 'minute')
      logs.push(logItem('pending_payment', 'paid', seed.buyerId, '模拟支付成功', paidAt))
      payment = {
        channel: 'wechat',
        status: 'paid',
        transactionNo: generateTransactionNo(paidAt),
        paidAt: paidAt.format('YYYY-MM-DDTHH:mm:ssZ'),
      }
    }

    if (seed.settledAfterMinutes != null) {
      const settledAt = createdAt.add(seed.settledAfterMinutes, 'minute')
      if (seed.status === 'completed') {
        logs.push(logItem('paid', 'completed', seed.buyerId, '买家确认交易完成', settledAt))
        completedAt = settledAt.format('YYYY-MM-DDTHH:mm:ssZ')
        if (seed.reviewed) {
          const reviewAt = settledAt.add(2, 'hour')
          review = {
            id: 10,
            order_id: seed.id,
            product_id: product.id,
            product_title: product.title,
            rating: 5,
            content: seed.reviewContent ?? null,
            reviewer: userSummaryById(seed.buyerId),
            created_at: reviewAt.format('YYYY-MM-DDTHH:mm:ssZ'),
          }
          // 已评订单的评价进入评价存储（用户主页评价列表与信誉分同源）
          const existing = reviewsByUser.get(seed.sellerId) ?? []
          existing.push(review)
          reviewsByUser.set(seed.sellerId, existing)
        }
      } else if (seed.status === 'cancelled') {
        if (seed.paidAfterMinutes != null) {
          logs.push(
            logItem('paid', 'cancelled', seed.buyerId, '协商取消，支付退款，商品重新上架', settledAt),
          )
          payment = payment
            ? { ...payment, status: 'refunded' }
            : null
        } else {
          logs.push(logItem('pending_payment', 'cancelled', seed.buyerId, '买家取消订单，商品重新上架', settledAt))
        }
      } else if (seed.status === 'closed') {
        logs.push(logItem('pending_payment', 'closed', seed.sellerId, '支付超时自动关闭', settledAt))
      }
    }

    const hasSeedCover = seed.id === 1001 && !!product.images[0] && copyCover(seed.id, product.images[0].url)
    ORDERS.push({
      id: seed.id,
      orderNo: generateOrderNo(createdAt),
      status: seed.status,
      amount: product.price,
      productId: product.id,
      schoolId: product.schoolId,
      snapshot: hasSeedCover
        ? { snapshot_state: 'available', title: product.title, condition: product.condition, cover: { url: coverPath(seed.id) } }
        : { snapshot_state: 'unavailable', title: null, condition: null, cover: null },
      buyerId: seed.buyerId,
      sellerId: seed.sellerId,
      dealPlace: seed.dealPlace,
      buyerRemark: seed.buyerRemark,
      createdAt: createdAt.format('YYYY-MM-DDTHH:mm:ssZ'),
      payDeadline: payDeadline.format('YYYY-MM-DDTHH:mm:ssZ'),
      payment,
      logs,
      review,
      completedAt,
    })
  }

  // 收藏列表「交易中/已售」置灰与可点入演示（遗留 #7 前端半）：
  // 买家待支付订单的商品（trading）与已完成订单的商品（sold）各补一条收藏记录
  const pending = ORDERS.find((order) => order.id === 1001)
  const sold = ORDERS.find((order) => order.id === 1003)
  const favTime = dayjs().subtract(4, 'hour').format('YYYY-MM-DDTHH:mm:ssZ')
  if (pending) {
    addFavoriteRecord(BUYER_ID, pending.productId, favTime)
  }
  if (sold) {
    addFavoriteRecord(BUYER_ID, sold.productId, dayjs().subtract(2, 'day').format('YYYY-MM-DDTHH:mm:ssZ'))
  }
}

initOrders()

// trading 商品的买方可见映射：存储与种子声明收敛于 mock/products（tradingBuyers），
// 本模块运行时在状态流转处维护（createOrder 置 trading / cancel·complete 退出 trading）。

// ---- 会话与校验 ----

/** 交易域准入：认证学生（管理员无交易能力 → 9003，与契约复用矩阵一致） */
function requireTrader(action: string) {
  try { return requireVerifiedStudentFor(action) } catch (error) {
    if (error instanceof ApiError && error.code === 9003 &&
        ['发起支付', '查询支付', '确认完成', '取消订单', '评价'].includes(action)) {
      throw new ApiError(9003, ORDER_CONFLICT_MESSAGE, null, 409)
    }
    throw error
  }
}

function requireOrderWritable(order: MockOrder, payment = false): void {
  const participants = [lookupProfileForPublic(order.buyerId), lookupProfileForPublic(order.sellerId)]
  if (participants.some((profile) => !profile || profile.auth_status !== 'approved' || profile.school?.id !== order.schoolId)) {
    throw new ApiError(9003, ORDER_CONFLICT_MESSAGE, null, 409)
  }
  if (payment && findProduct(order.productId)?.forcedOff) throw new ApiError(9003, ORDER_CONFLICT_MESSAGE, null, 409)
}

/** 订单解析：仅买卖双方可见；不存在 / 非双方 → 404/9002（防探测，不区分） */
function findOrderForViewer(id: number, userId: number): MockOrder {
  const order = ORDERS.find((item) => item.id === id)
  if (!order || (order.buyerId !== userId && order.sellerId !== userId)) {
    throw new ApiError(9002, '订单不存在', null, 404)
  }
  return order
}

/** 订单解析（仅买家本人；卖家 / 第三人 → 9002，防探测） */
function findOrderForBuyer(id: number, userId: number): MockOrder {
  const order = ORDERS.find((item) => item.id === id)
  if (!order || order.buyerId !== userId) {
    throw new ApiError(9002, '订单不存在', null, 404)
  }
  return order
}

/** 使用序列化后十进制数字判断是否为整数分，不经二进制浮点舍入。 */
function isWholeCent(value: number): boolean {
  const match = /^(\d+)(?:\.(\d+))?(?:e([+-]?\d+))?$/i.exec(String(value))
  if (!match) return false
  const digits = BigInt(`${match[1]}${match[2] ?? ''}`)
  const scale = (match[2]?.length ?? 0) - Number(match[3] ?? 0) - 2
  return scale <= 0 || digits % (10n ** BigInt(scale)) === 0n
}

/** 校验创建订单请求体（契约 3.0 字段校验对照表；9001 data.fields 字段级） */
function validateOrderInput(body: OrderCreateInput): void {
  const fields: Record<string, string> = {}
  const price = body.expected_price
  if (typeof price !== 'number' || !Number.isFinite(price) || price < 0.01 || price > 99999.99 || !isWholeCent(price)) {
    fields.expected_price = '请提供有效的确认价格'
  }
  if (body.deal_place != null && (typeof body.deal_place !== 'string' || Array.from(body.deal_place).length > 50)) {
    fields.deal_place = '交易地点不得超过 50 字符'
  }
  if (body.buyer_remark != null && (typeof body.buyer_remark !== 'string' || Array.from(body.buyer_remark).length > 200)) {
    fields.buyer_remark = '买家备注不得超过 200 字符'
  }
  if (Object.keys(fields).length > 0) {
    throw new ApiError(9001, '参数校验失败', { fields }, 422)
  }
}

/** 校验评价请求体（rating 1–5 必填、content ≤500；9001 data.fields） */
function validateReviewInput(body: ReviewCreateInput): void {
  if (body == null || typeof body !== 'object' || Array.isArray(body)) {
    throw new ApiError(9001, '参数校验失败', { fields: { body: '请提供有效的请求体' } }, 422)
  }
  const fields: Record<string, string> = {}
  if (!Number.isInteger(body.rating) || body.rating < 1 || body.rating > 5) {
    fields.rating = '评分须为 1–5 的整数'
  }
  if (body.content != null && typeof body.content !== 'string') {
    fields.content = '评价内容须为字符串'
  } else if (body.content != null && Array.from(body.content).length > 500) {
    fields.content = '评价内容不得超过 500 字符'
  }
  if (Object.keys(fields).length > 0) {
    throw new ApiError(9001, '参数校验失败', { fields }, 422)
  }
}

// ---- 接口实现（orders tag 8 接口） ----

/**
 * POST /api/orders：创建订单（下单即锁商品）。
 * 校验链对齐契约：管理员 9003 → 存在且本校否则 9002 → 非 on_sale 3001（message 区分
 * 已被锁定 / 已售 / 已下架）→ 自家商品 9003 → 字段 9001。
 */
export function mockCreateOrder(body: OrderCreateInput): Promise<OrderDetail> {
  const checkIdentity = captureIdentity()
  return delay(500).then(() => {
    checkIdentity()
    const user = requireTrader('下单')
    let request: unknown
    try { request = JSON.parse(JSON.stringify(body)) } catch { request = null }
    if (!request || typeof request !== 'object' || Array.isArray(request)) {
      throw new ApiError(9001, '参数校验失败', { fields: { body: '请提供有效的请求体' } }, 422)
    }
    body = request as OrderCreateInput
    if (!Number.isInteger(body.product_id)) {
      throw new ApiError(9001, '参数校验失败', { fields: { product_id: '请提供有效的商品 ID' } }, 422)
    }
    const product = findProduct(body.product_id)
    if (!product || product.status === 'deleted' || user.school?.id !== product.schoolId) {
      throw new ApiError(9002, '商品不存在', null, 404)
    }
    if (product.status === 'trading') {
      throw new ApiError(3001, '商品已被锁定，请稍后重试', null, 409)
    }
    if (product.status === 'sold') {
      throw new ApiError(3001, '商品已售出，无法下单', null, 409)
    }
    if (product.status === 'off_sale') {
      throw new ApiError(3001, '商品已下架，无法下单', null, 409)
    }
    if (product.sellerId === user.id) {
      throw new ApiError(9003, '不能购买自己发布的商品', null, 409)
    }
    // 字段校验在状态检查之后（对齐后端 order_service.create 校验链顺序，
    // b2 收藏先例：自家商品 + 非法字段 → 9003 而非 9001）
    validateOrderInput(body)
    if (body.expected_price !== product.price) {
      throw new ApiError(9003, '商品价格已变化，请刷新后重新确认', null, 409)
    }
    const cover = product.images[0]
    if (!cover) throw new ApiError(9004, '商品封面暂不可用', null, 503)
    const id = orderSeed + 1
    if (!copyCover(id, cover.url)) throw new ApiError(9004, '商品封面暂不可用', null, 503)
    const now = dayjs()
    const order: MockOrder = {
      id: nextOrderId(),
      orderNo: generateOrderNo(now),
      status: 'pending_payment',
      amount: product.price,
      productId: product.id,
      schoolId: product.schoolId,
      snapshot: { snapshot_state: 'available', title: product.title, condition: product.condition, cover: { url: coverPath(id) } },
      buyerId: user.id,
      sellerId: product.sellerId,
      dealPlace: body.deal_place ?? null,
      buyerRemark: body.buyer_remark ?? null,
      createdAt: now.format('YYYY-MM-DDTHH:mm:ssZ'),
      payDeadline: now.add(PAY_TIMEOUT_MINUTES, 'minute').format('YYYY-MM-DDTHH:mm:ssZ'),
      payment: null,
      logs: [logItem(null, 'pending_payment', user.id, '创建订单，锁定商品', now)],
      review: null,
      completedAt: null,
    }
    // 下单即锁商品（DB 条件更新语义：on_sale → trading；并发拦截由 3001 前置校验演示）
    product.status = 'trading'
    setTradingBuyer(product.id, user.id)
    ORDERS.push(order)
    return toOrderDetail(order)
  })
}

/** GET /api/orders：订单列表（role 视角 + status 筛选，created_at 倒序分页） */
export function mockListOrders(query: OrderListQuery): Promise<Paginated<OrderSummary>> {
  const checkIdentity = captureIdentity()
  return delay(350).then(() => {
    checkIdentity()
    const user = requireTrader('查看订单')
    const role = query.role ?? 'bought'
    let items = ORDERS.filter((order) =>
      role === 'sold' ? order.sellerId === user.id : order.buyerId === user.id,
    )
    if (query.status != null) {
      items = items.filter((order) => order.status === query.status)
    }
    items = [...items].sort((a, b) => b.createdAt.localeCompare(a.createdAt))
    const page = paginate(items, query.page ?? 1, query.page_size ?? 20)
    return { ...page, items: page.items.map(toOrderSummary) }
  })
}

/** GET /api/orders/{id}：订单详情与状态时间线（买卖双方） */
export function mockGetOrder(id: number): Promise<OrderDetail> {
  const checkIdentity = captureIdentity()
  return delay(400).then(() => {
    checkIdentity()
    const user = requireTrader('查看订单')
    const order = findOrderForViewer(id, user.id)
    return toOrderDetail(order)
  })
}

/**
 * POST /api/orders/{id}/pay-intent：发起模拟支付（仅买家、仅 pending_payment；
 * 创建（或复用）pending 支付记录并返回固定文案二维码内容）。
 */
export function mockPayIntent(id: number, channel: PaymentChannel = 'wechat'): Promise<PayIntentData> {
  const checkIdentity = captureIdentity()
  return delay(400).then(() => {
    checkIdentity()
    const user = requireTrader('发起支付')
    const order = findOrderForBuyer(id, user.id)
    requireOrderWritable(order, true)
    if (order.status !== 'pending_payment') {
      throw new ApiError(9003, ORDER_CONFLICT_MESSAGE, null, 409)
    }
    if (order.payment == null) {
      order.payment = {
        channel,
        status: 'pending',
        transactionNo: generateTransactionNo(dayjs()),
        paidAt: null,
      }
    }
    return {
      order_id: order.id,
      order_no: order.orderNo,
      amount: order.amount,
      channel: order.payment.channel,
      qr_content: QR_CONTENT,
      pay_deadline: order.payDeadline,
    }
  })
}

/**
 * GET /api/orders/{id}/pay-status：查询支付状态（模拟支付恒成功）。
 * 严格前置：未发起支付 → 9003（不自动补建）；cancelled/closed → 9003；
 * pending_payment 查询即推进（支付记录置 paid、订单转 paid、写流水）；已 paid 幂等返回。
 */
export function mockPayStatus(id: number): Promise<PayStatusData> {
  const checkIdentity = captureIdentity()
  return delay(200).then(() => {
    checkIdentity()
    const user = requireTrader('查询支付')
    const order = findOrderForBuyer(id, user.id)
    requireOrderWritable(order, true)
    if (order.status === 'cancelled' || order.status === 'closed') {
      throw new ApiError(9003, ORDER_CONFLICT_MESSAGE, null, 409)
    }
    if (order.payment == null) {
      throw new ApiError(9003, ORDER_CONFLICT_MESSAGE, null, 409)
    }
    if (order.status === 'pending_payment') {
      // 查询即推进（同一事务语义在 mock 中表现为同步连续变更）
      const now = dayjs()
      order.payment.status = 'paid'
      order.payment.paidAt = now.format('YYYY-MM-DDTHH:mm:ssZ')
      order.status = 'paid'
      order.logs.push(logItem('pending_payment', 'paid', user.id, '模拟支付成功', now))
    }
    return {
      order_id: order.id,
      status: 'paid',
      paid_at: order.payment.paidAt ?? order.createdAt,
      transaction_no: order.payment.transactionNo,
    }
  })
}

/** POST /api/orders/{id}/complete：确认交易完成（仅买家、仅 paid；商品转 sold） */
export function mockCompleteOrder(id: number): Promise<OrderDetail> {
  const checkIdentity = captureIdentity()
  return delay(450).then(() => {
    checkIdentity()
    const user = requireTrader('确认完成')
    const order = findOrderForBuyer(id, user.id)
    requireOrderWritable(order)
    if (order.status === 'completed') {
      throw new ApiError(9003, ORDER_CONFLICT_MESSAGE, null, 409)
    }
    if (order.status !== 'paid') {
      throw new ApiError(9003, ORDER_CONFLICT_MESSAGE, null, 409)
    }
    const now = dayjs()
    order.status = 'completed'
    order.completedAt = now.format('YYYY-MM-DDTHH:mm:ssZ')
    order.logs.push(logItem('paid', 'completed', user.id, '买家确认交易完成', now))
    const product = findProduct(order.productId)
    if (product) {
      product.status = 'sold'
      setTradingBuyer(product.id, null)
    }
    return toOrderDetail(order)
  })
}

/**
 * POST /api/orders/{id}/cancel：取消订单（按状态分叉）。
 * pending_payment → 直接取消；paid → 协商取消（支付记录置 refunded）；其余 → 9003。
 * 商品均回 on_sale。
 */
export function mockCancelOrder(id: number): Promise<OrderDetail> {
  const checkIdentity = captureIdentity()
  return delay(450).then(() => {
    checkIdentity()
    const user = requireTrader('取消订单')
    const order = findOrderForBuyer(id, user.id)
    requireOrderWritable(order)
    if (order.status === 'completed') {
      throw new ApiError(9003, ORDER_CONFLICT_MESSAGE, null, 409)
    }
    if (order.status === 'cancelled' || order.status === 'closed') {
      throw new ApiError(9003, ORDER_CONFLICT_MESSAGE, null, 409)
    }
    const now = dayjs()
    const wasPaid = order.status === 'paid'
    order.status = 'cancelled'
    if (wasPaid && order.payment) {
      order.payment.status = 'refunded'
      order.logs.push(
        logItem('paid', 'cancelled', user.id, '协商取消，支付退款，商品重新上架', now),
      )
    } else {
      order.logs.push(logItem('pending_payment', 'cancelled', user.id, '买家取消订单，商品重新上架', now))
    }
    const product = findProduct(order.productId)
    if (product) {
      product.status = product.forcedOff ? 'off_sale' : 'on_sale'
      setTradingBuyer(product.id, null)
    }
    return toOrderDetail(order)
  })
}

/**
 * POST /api/orders/{id}/review：提交评价（买家评卖家）。
 * 校验链对齐后端（G2 方案A·联调-L1）：仅 completed 可评（9003）→ 字段
 * （9001 data.fields）→ 一单一评（9003）→ 完成超窗（4001）；
 * 写评价 + 重算卖家信誉分（AVG 两位小数）联动评价存储与静态底值。
 */
export function mockReviewOrder(id: number, body: ReviewCreateInput): Promise<OrderReview> {
  const checkIdentity = captureIdentity()
  return delay(450).then(() => {
    checkIdentity()
    const user = requireTrader('评价')
    const order = findOrderForBuyer(id, user.id)
    requireOrderWritable(order)
    if (order.status !== 'completed') {
      throw new ApiError(9003, ORDER_CONFLICT_MESSAGE, null, 409)
    }
    validateReviewInput(body)
    if (order.review != null) {
      throw new ApiError(9003, ORDER_CONFLICT_MESSAGE, null, 409)
    }
    if (order.completedAt != null) {
      const deadline = dayjs(order.completedAt).add(REVIEW_WINDOW_DAYS, 'day')
      if (dayjs().isAfter(deadline)) {
        throw new ApiError(4001, '评价期已过', null, 409)
      }
    }
    const product = findProduct(order.productId)
    const review: ReviewItem = {
      id: order.id + 50,
      order_id: order.id,
      product_id: product?.id ?? null,
      product_title: product?.title ?? null,
      rating: body.rating,
      content: body.content != null && body.content !== '' ? body.content : null,
      reviewer: userSummaryById(user.id),
      created_at: dayjs().format('YYYY-MM-DDTHH:mm:ssZ'),
    }
    order.review = review
    // 重算卖家信誉分（全量 AVG 两位小数）并写回静态底值（creditScoreOf 评价优先，双通道一致）
    const existing = reviewsByUser.get(order.sellerId) ?? []
    existing.push(review)
    reviewsByUser.set(order.sellerId, existing)
    const account = MOCK_ACCOUNTS.find((item) => item.profile.id === order.sellerId)
    if (account) {
      account.profile.credit_score = creditScoreOf(account.profile)
    }
    const seller = MOCK_SELLERS[order.sellerId]
    if (seller) {
      seller.credit_score = creditScoreOf(seller)
    }
    return { id: review.id, order_id: order.id, rating: review.rating, content: review.content ?? null,
      reviewer: { label: '买家' }, created_at: review.created_at, product_title: order.snapshot.title }
  })
}
