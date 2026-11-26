import type {
  Paginated,
  ProfileUpdateInput,
  PublicReviewItem,
  ReviewItem,
  ReviewStats,
  UserPublicProfile,
  UserProfile,
  UserSummary,
} from '../../types'
import { useAuthStore } from '../../stores/authStore'
import { delay } from '../../utils/delay'
import {
  validateEmail,
  validateLength,
  validatePassword,
  validatePhoneOptional,
  validateUploadFile,
} from '../../utils/validators'
import { ApiError, handleBannedUser, handleCertificationRequired, handleTokenInvalid } from '../http'
import { paginate } from './paginate'
import { readFileAsDataUrl, svgDataUrl } from './imageData'
import { MOCK_SCHOOLS } from './schools'

/**
 * mock 会话：内存态的「当前登录用户」。
 * mock 登录成功时由 mock/auth 写入；页面刷新后内存丢失，由 getMockCurrentUser
 * 从 authStore 持久化登录态惰性恢复（对齐真实后端「凭持久化令牌重建会话」的刷新体验）。
 */
let currentUser: UserProfile | null = null
const REVOKED_TOKENS_KEY = 'campus_mock_revoked_tokens_v1'
const INVALID_TOKEN_MESSAGE = '未登录或令牌无效，请重新登录'
const revokedTokens = new Set<string>()
const blockedTokens = new Set<string>()
const tokenOwners = new Map<string, number>()

function syncRevokedTokens(): void {
  try {
    const stored = globalThis.window?.localStorage?.getItem(REVOKED_TOKENS_KEY)
    if (!stored) return
    const tokens: unknown = JSON.parse(stored)
    if (!Array.isArray(tokens)) return
    for (const token of tokens) {
      if (typeof token === 'string') revokedTokens.add(token)
    }
  } catch {
    // 存储不可用或记录损坏时保留内存中的注销记录。
  }
}

function isMockTokenBlocked(token: string): boolean {
  syncRevokedTokens()
  return revokedTokens.has(token) || blockedTokens.has(token)
}

function revokeMockToken(token: string): void {
  syncRevokedTokens()
  revokedTokens.add(token)
  try {
    globalThis.window?.localStorage?.setItem(REVOKED_TOKENS_KEY, JSON.stringify([...revokedTokens]))
  } catch {
    // 存储写入失败时，当前实例仍能识别已注销令牌。
  }
}

syncRevokedTokens()

// 页面刷新后，恢复 authStore 已持久化的、格式与用户 ID 均匹配的 mock 令牌。
const { token: restoredToken, user: restoredUser } = useAuthStore.getState()
const restoredTokenOwner = restoredToken?.match(/^mock-token-(\d+)-[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/)?.[1]
if (restoredToken && restoredUser && restoredTokenOwner === String(restoredUser.id)) {
  tokenOwners.set(restoredToken, restoredUser.id)
}

export function registerMockToken(token: string, userId: number): void { tokenOwners.set(token, userId) }
export function invalidateMockUserTokens(userId: number): void {
  for (const [token, owner] of tokenOwners) if (owner === userId) blockedTokens.add(token)
}

/** 供 DEV 造场桥改变权威 mock 账号，不直接改持久化客户端资料。 */
export function setMockAccountStatus(userId: number, status: 'active' | 'banned'): void {
  const profile = lookupProfileForPublic(userId)
  if (!profile) throw new Error('mock user not found')
  profile.status = status
  if (status === 'banned') {
    const { token, user } = useAuthStore.getState()
    // 模拟未登记令牌的 status 先于 tv 判定。
    if (user?.id === userId && token) blockedTokens.delete(token)
  }
}

export function setMockAuthStatus(userId: number, status: UserProfile['auth_status']): void {
  const profile = lookupProfileForPublic(userId)
  if (!profile) throw new Error('mock user not found')
  const account = MOCK_ACCOUNTS.find((item) => item.profile.id === userId)
  if (account && profile.auth_status === 'approved' && profile.school) {
    account.lastApprovedSchoolId = profile.school.id
    account.approvalHistoryKnown = true
  }
  profile.auth_status = status
  profile.display_name = displayNameOf(profile)
}

export function blocklistMockCurrentToken(): void {
  const token = useAuthStore.getState().token
  if (token) blockedTokens.add(token)
}

export function mockSetSession(profile: UserProfile): void {
  currentUser = profile
}

/** 登出校验当前令牌，并在等待响应期间阻止同一会话再次登出。 */
export function endMockSession(): void {
  const { token, user } = useAuthStore.getState()
  if (!token || !user || tokenOwners.get(token) !== user.id) {
    throw new ApiError(1001, INVALID_TOKEN_MESSAGE, null, 401)
  }
  if (isMockTokenBlocked(token)) {
    throw new ApiError(1003, '登录已注销，请重新登录', null, 401)
  }
  const profile = lookupProfileForPublic(user.id) ?? user
  if (profile.status !== 'active') {
    throw new ApiError(2006, '账号已被封禁', null, 403)
  }
  revokeMockToken(token)
  currentUser = null
}

export function getMockCurrentUser(): UserProfile | null {
  const { token, user } = useAuthStore.getState()
  if (!token || !user) { currentUser = null; return null }
  if (currentUser && currentUser.id !== user.id) currentUser = null
  if (!currentUser) {
    // persist 恢复的登录态（token+user 齐备）才等价重建会话
    const { token, user } = useAuthStore.getState()
    if (token && user) {
      currentUser = cloneProfile(user)
    }
  }
  return currentUser
}

/**
 * 会话缺失统一兜底：与 http 层令牌失效引导同源——清令牌并引导重新登录（非游客页整页跳转），
 * 再抛 1001 供调用链感知。避免 mock 直接 throw ApiError 绕过拦截器导致错误墙死局
 * （GuestOnly 因持久化令牌仍在而放行 /login 之外的路径，用户无法自行恢复）。
 */
function sessionMissing(): never {
  handleTokenInvalid()
  throw new ApiError(1001, INVALID_TOKEN_MESSAGE, null, 401)
}

/** 深拷贝用户资料（含嵌套可空对象），避免 mock 内部状态被外部改动 */
export function cloneProfile(profile: UserProfile): UserProfile {
  return {
    ...profile,
    avatar: profile.avatar ? { ...profile.avatar } : null,
    school: profile.school ? { ...profile.school } : null,
    campus: profile.campus ? { ...profile.campus } : null,
  }
}

/** 展示名规则（FR-USR-10）：approved 后「昵称-学校(校区)」，多校区带括号；未认证为昵称 */
export function displayNameOf(profile: UserProfile): string {
  if (profile.auth_status !== 'approved' || !profile.school) {
    return profile.nickname
  }
  const school = MOCK_SCHOOLS.find((item) => item.id === profile.school?.id)
  if (!school) return profile.nickname
  const campus = school.campuses.find((item) => item.id === profile.campus?.id && item.school_id === school.id)
  return school.multi_campus && campus && profile.campus?.school_id === school.id
    ? `${profile.nickname}-${school.name}(${campus.name})`
    : `${profile.nickname}-${school.name}`
}

/** ISO 8601（+08:00）当前时间，与契约时间约定一致 */
export function nowIso(): string {
  return `${new Date(Date.now() + 8 * 60 * 60 * 1000).toISOString().slice(0, 19)}+08:00`
}

function requireSession(): UserProfile {
  const session = getMockCurrentUser() ?? sessionMissing()
  const token = useAuthStore.getState().token
  if (token && isMockTokenBlocked(token)) {
    handleTokenInvalid('登录已注销，请重新登录')
    throw new ApiError(1003, '登录已注销，请重新登录', null, 401)
  }
  const authoritative = lookupProfileForPublic(session.id)
  if ((authoritative ?? session).status !== 'active') {
    handleBannedUser()
    throw new ApiError(2006, '账号已被封禁', null, 403)
  }
  if (authoritative) {
    session.status = authoritative.status
    session.auth_status = authoritative.auth_status
    session.display_name = authoritative.display_name
    session.school = authoritative.school ? { ...authoritative.school } : null
    session.campus = authoritative.campus ? { ...authoritative.campus } : null
  }
  return session
}

/** 供其他 mock 模块获取当前会话；缺失时同样走「清令牌 + 引导登录」兜底，不静默 */
export function requireMockCurrentUser(): UserProfile {
  return requireSession()
}

/**
 * verified 准入允许在用管理员与已通过校园认证的学生。
 * 未认证学生触发认证引导，并抛出 403/1004 供页面反馈。
 */
let certificationProbe: { version: number; promise: Promise<void> } | null = null
function refreshMockCertificationIdentity(): void {
  const { token, identityVersion } = useAuthStore.getState()
  if (certificationProbe?.version === identityVersion) return
  const current = () => useAuthStore.getState().token === token && useAuthStore.getState().identityVersion === identityVersion
  const promise = mockGetMe({ callerHandlesIdentityErrors: true }).then((profile) => {
    if (!current()) return
    useAuthStore.getState().setUser(profile)
    handleCertificationRequired()
  }).catch((error: unknown) => {
    if (!current()) return
    if (error instanceof ApiError && error.status === 403 && error.code === 2006) handleBannedUser()
    else if (error instanceof ApiError && error.status === 401 && error.code === 1003) handleTokenInvalid('登录已注销，请重新登录')
    else handleTokenInvalid()
  }).finally(() => {
    if (certificationProbe?.promise === promise) certificationProbe = null
  })
  certificationProbe = { version: identityVersion, promise }
}

export function requireVerifiedSession(): UserProfile {
  const user = requireSession()
  if (user.role !== 'admin' && user.auth_status !== 'approved') {
    refreshMockCertificationIdentity()
    throw new ApiError(1004, '请先完成校园认证', null, 403)
  }
  return user
}

/** UserProfile → 契约 UserSummary 概要（商品池卖家 / 详情卖家卡片） */
export function toUserSummary(profile: UserProfile): UserSummary {
  return {
    id: profile.id,
    display_name: profile.display_name,
    nickname: profile.nickname,
    ...(profile.avatar ? { avatar: { ...profile.avatar } } : {}),
    credit_score: creditScoreOf(profile),
    auth_status: profile.auth_status,
    role: profile.role,
  }
}

/** GET /api/users/me：当前登录用户完整资料 */
export function mockGetMe(options?: { callerHandlesIdentityErrors?: boolean }): Promise<UserProfile> {
  const requestedToken = useAuthStore.getState().token
  const identityVersion = useAuthStore.getState().identityVersion
  return delay(300).then(() => {
    if (requestedToken !== useAuthStore.getState().token || identityVersion !== useAuthStore.getState().identityVersion) {
      throw new ApiError(-1, '请求已失效', null, 401)
    }
    const session = getMockCurrentUser()
    if (!session) {
      if (!options?.callerHandlesIdentityErrors) handleTokenInvalid()
      throw new ApiError(1001, INVALID_TOKEN_MESSAGE, null, 401)
    }
    const token = useAuthStore.getState().token
    if (token && isMockTokenBlocked(token)) {
      if (!options?.callerHandlesIdentityErrors) handleTokenInvalid('登录已注销，请重新登录')
      throw new ApiError(1003, '登录已注销，请重新登录', null, 401)
    }
    const profile = lookupProfileForPublic(session.id)
    if (!profile) {
      if (!options?.callerHandlesIdentityErrors) handleTokenInvalid('登录已注销，请重新登录')
      throw new ApiError(1003, '登录已注销，请重新登录', null, 401)
    }
    if (profile.status !== 'active') {
      if (!options?.callerHandlesIdentityErrors) handleBannedUser()
      throw new ApiError(2006, '账号已被封禁', null, 403)
    }
    return cloneProfile(profile)
  })
}

/**
 * PUT /api/users/me：仅更新请求体中出现的字段；
 * phone 空串 = 清除（置 null）；展示名按认证状态联动重算（AC-04）。
 * 模拟后端 9001 复验（与 utils/validators 同源），含 phone 非法样例。
 */
export function mockUpdateMe(body: ProfileUpdateInput): Promise<UserProfile> {
  return delay(400).then(() => {
    const user = requireSession()
    const fields: Record<string, string> = {}
    if ('nickname' in body) {
      const error = validateLength(body.nickname ?? '', '昵称', 1, 32)
      if (error) fields.nickname = error
    }
    if ('email' in body) {
      const error = validateEmail(body.email ?? '')
      if (error) fields.email = error
    }
    if ('phone' in body) {
      const error = validatePhoneOptional(body.phone ?? '')
      if (error) fields.phone = error
    }
    if (Object.keys(fields).length > 0) {
      throw new ApiError(9001, '参数校验失败', { fields }, 422)
    }
    if ('nickname' in body && body.nickname !== undefined) {
      user.nickname = body.nickname
    }
    if ('email' in body && body.email !== undefined) {
      user.email = body.email
    }
    if ('phone' in body) {
      user.phone = body.phone === '' || body.phone == null ? null : body.phone
    }
    user.display_name = displayNameOf(user)
    const authoritative = lookupProfileForPublic(user.id)
    if (authoritative) Object.assign(authoritative, { nickname: user.nickname, email: user.email, phone: user.phone, display_name: user.display_name })
    return cloneProfile(user)
  })
}

/** PUT /api/users/me/password：校验原密码后更新 mock 账号密码（后续登录用新密码） */
export function mockChangePassword(oldPassword: string, newPassword: string): Promise<void> {
  return delay(400).then(() => {
    const user = requireSession()
    const passwordError = validatePassword(newPassword)
    if (passwordError) {
      throw new ApiError(9001, '参数校验失败', { fields: { new_password: passwordError } }, 422)
    }
    const account = requireMockAccount(user.id)
    if (account.password !== oldPassword) {
      throw new ApiError(2003, '原密码错误', null, 400)
    }
    account.password = newPassword
  })
}

let nextImageIdSeed = 43

/** 生成 mock 图片 id */
export function nextImageId(): number {
  nextImageIdSeed += 1
  return nextImageIdSeed
}

/** 头像占位图配色（mock 图片内容色，非 UI 设计令牌） */
const AVATAR_COLORS = ['#4c6ef5', '#2f9e44', '#e8590c', '#1098ad', '#ae3ec9']

/** 按 id 生成的头像占位图：读取失败/体积过大时兜底，`<img>` 不裂图 */
function avatarPlaceholder(id: number): string {
  return svgDataUrl({
    width: 120,
    height: 120,
    fill: AVATAR_COLORS[id % AVATAR_COLORS.length] ?? '#4c6ef5',
    lines: ['头'],
    fontSize: 48,
  })
}

/**
 * 本地 avatar 持久化上限（字符数）：头像随 authStore 落 localStorage（约 5MB 配额），
 * 超大图转 data URI 会超限并连带整个登录态写失败，故超限改走 id 占位图。
 */
const AVATAR_INLINE_MAX_CHARS = 600_000

/**
 * POST /api/users/me/avatar：文件预检（类型/大小）→ 转 data URI → 更新 avatar 字段。
 * mock 无服务端图床，url 一律为本地 data URI（同 mock 上传/商品图口径，零外网、不裂图）。
 */
export function mockUploadAvatar(file: File): Promise<UserProfile> {
  return delay(500).then(async () => {
    const user = requireSession()
    const fileError = validateUploadFile(file, '头像')
    if (fileError) {
      throw new ApiError(9001, '参数校验失败', { fields: { file: fileError } }, 422)
    }
    const id = nextImageId()
    const fallback = (): string => avatarPlaceholder(id)
    const dataUrl = await readFileAsDataUrl(file, fallback)
    user.avatar = { id, url: dataUrl.length > AVATAR_INLINE_MAX_CHARS ? fallback() : dataUrl }
    const authoritative = lookupProfileForPublic(user.id)
    if (authoritative) authoritative.avatar = { ...user.avatar }
    return cloneProfile(user)
  })
}

// ---- 与 mock/auth 的账号仓库衔接（避免循环依赖：auth → users 单向） ----

export interface MockAccount {
  profile: UserProfile
  lastApprovedSchoolId?: number
  approvalHistoryKnown?: boolean
  /** mock 明文密码仅存内存演示登录校验，真实后端为 bcrypt 哈希（NFR-05） */
  password: string
}

export const MOCK_ACCOUNTS: MockAccount[] = []

export function requireMockAccount(userId: number): MockAccount {
  const account = MOCK_ACCOUNTS.find((item) => item.profile.id === userId)
  if (!account) {
    // 令牌指向的账号不存在（如刷新后注册账号丢失）→ 与契约一致按令牌失效引导重登
    sessionMissing()
  }
  return account
}

// ============================================================
// ---- 用户主页（b3 · 契约 0.4.0：UserPublicProfile / ReviewItem / ReviewStats） ----
// ============================================================

/**
 * 静态卖家池（approved 学生，UserProfile 同构；商品池卖家与用户主页共用同一份，
 * 避免「商品详情卖家卡」与「用户主页」两处数据漂移）：
 * - 3001 小红 / 3003 小丽：无评价 → credit_score null（主页「暂无」演示）；
 * - 3002 小刚：2 条评价（4+5 星）→ 4.50（主页「有值」演示）；
 * - 3004 小强：1 条 5 星评价 → 5.00（与评价种子一致，供订单已评态演示）。
 * 头像与商品图同口径省略（null → 页面首字占位），零外网依赖。
 */
export const MOCK_SELLERS: Record<number, UserProfile> = {
  3001: {
    id: 3001, username: 'seller01', student_no: '2024010201', email: 'xiaohong@example.edu.cn',
    nickname: '小红', display_name: '小红-示例大学(东校区)', phone: null, avatar: null,
    school: { id: 1, name: '示例大学', multi_campus: true },
    campus: { id: 1, school_id: 1, name: '东校区' },
    role: 'student', auth_status: 'approved', status: 'active', credit_score: null,
    created_at: '2026-09-02T09:00:00+08:00',
  },
  3002: {
    id: 3002, username: 'seller02', student_no: '2024010202', email: 'xiaogang@example.edu.cn',
    nickname: '小刚', display_name: '小刚-示例大学(西校区)', phone: null, avatar: null,
    school: { id: 1, name: '示例大学', multi_campus: true },
    campus: { id: 2, school_id: 1, name: '西校区' },
    role: 'student', auth_status: 'approved', status: 'active', credit_score: 4.5,
    created_at: '2026-09-02T09:10:00+08:00',
  },
  3003: {
    id: 3003, username: 'seller03', student_no: '2024010203', email: 'xiaoli@example.edu.cn',
    nickname: '小丽', display_name: '小丽-示例大学(东校区)', phone: null, avatar: null,
    school: { id: 1, name: '示例大学', multi_campus: true },
    campus: { id: 1, school_id: 1, name: '东校区' },
    role: 'student', auth_status: 'approved', status: 'active', credit_score: null,
    created_at: '2026-09-02T09:20:00+08:00',
  },
  3004: {
    id: 3004, username: 'seller04', student_no: '2024010204', email: 'xiaoqiang@example.edu.cn',
    nickname: '小强', display_name: '小强-示例大学(西校区)', phone: null, avatar: null,
    school: { id: 1, name: '示例大学', multi_campus: true },
    campus: { id: 2, school_id: 1, name: '西校区' },
    role: 'student', auth_status: 'approved', status: 'active', credit_score: 5.0,
    created_at: '2026-09-02T09:30:00+08:00',
  },
}

/**
 * 评价存储：被评人 id → ReviewItem[]（mock/orders 写入，主页 / 评价列表读取）。
 * 放在最底层的 users mock（被 orders mock 单向依赖），避免 users↔orders 循环引用。
 */
export const reviewsByUser = new Map<number, ReviewItem[]>()

/** 评价种子：3002 两条（4/5 星 → 4.50）、3004 一条（5 星 → 5.00），与 MOCK_SELLERS 静态信誉分一致 */
export function seedPublicReviews(): void {
  const reviewerOf3001 = toUserSummary(MOCK_SELLERS[3001])
  const reviewerOf1002: UserSummary = {
    // 演示账号 student02（小明，mock/auth INITIAL_ACCOUNTS 同源数据；users mock 模块加载早于 auth，此处静态对齐）
    id: 1002,
    display_name: '小明-示例大学(东校区)',
    nickname: '小明',
    auth_status: 'approved',
    role: 'student',
  }
  reviewsByUser.set(3002, [
    {
      id: 7,
      order_id: 2001,
      product_id: null,
      product_title: '斯伯丁 7 号 PU 篮球',
      rating: 4,
      content: '篮球气密性不错，卖家回复及时，线下交接顺利。',
      reviewer: reviewerOf3001,
      created_at: '2026-10-12T14:30:00+08:00',
    },
    {
      id: 8,
      order_id: 2002,
      product_id: null,
      product_title: '捷安特 ATX 660 山地车',
      rating: 5,
      content: '车况与描述一致，变速顺畅，好评！',
      reviewer: reviewerOf1002,
      created_at: '2026-10-05T19:05:00+08:00',
    },
  ])
  reviewsByUser.set(3004, [
    {
      id: 9,
      order_id: 2003,
      product_id: null,
      product_title: '优衣库摇粒绒外套 M 码',
      rating: 5,
      content: '成色很新，卖家爽快，推荐！',
      reviewer: reviewerOf1002,
      created_at: '2026-09-28T12:40:00+08:00',
    },
  ])
}

seedPublicReviews()

/** 全部评价 AVG(rating) 两位小数（FR-ORD-09 重算口径）；无评价为 null（前端展示「暂无」） */
export function creditScoreOf(profile: UserProfile): number | null {
  const reviews = reviewsByUser.get(profile.id)
  if (reviews && reviews.length > 0) {
    return averageRating(reviews)
  }
  return profile.credit_score ?? null
}

/** 某用户收到的评价（created_at 倒序副本；无评价返回空数组） */
export function reviewsOfUser(userId: number): ReviewItem[] {
  return [...(reviewsByUser.get(userId) ?? [])].sort((a, b) =>
    b.created_at.localeCompare(a.created_at),
  )
}

/** 评价统计（契约 ReviewStats：count / average / distribution，键为字符串 "1".."5"） */
export function reviewStatsOf(userId: number): ReviewStats {
  const reviews = reviewsByUser.get(userId) ?? []
  const distribution: ReviewStats['distribution'] = { '1': 0, '2': 0, '3': 0, '4': 0, '5': 0 }
  for (const review of reviews) {
    // 生成类型键为数字字面量 1–5（契约 YAML 字符串键 "1".."5" 的等价 TS 形态）
    const key = review.rating as keyof ReviewStats['distribution']
    distribution[key] = (distribution[key] ?? 0) + 1
  }
  return {
    count: reviews.length,
    average: reviews.length > 0 ? averageRating(reviews) : null,
    distribution,
  }
}

/** 全部评价 AVG(rating) 两位小数（FR-ORD-09 全量重算口径） */
function averageRating(reviews: ReviewItem[]): number {
  const sum = reviews.reduce((acc, review) => acc + review.rating, 0)
  return Math.round((sum / reviews.length) * 100) / 100
}

/** 主页可见账号解析：mock 账号仓库 → 静态卖家池 → null（9002 由调用方抛出） */
export function lookupProfileForPublic(id: number): UserProfile | null {
  const account = MOCK_ACCOUNTS.find((item) => item.profile.id === id)
  if (account) {
    return account.profile
  }
  return MOCK_SELLERS[id] ?? null
}

// on_sale_count 统计口：商品池在 mock/products（上层），经注册注入避免循环依赖
let onSaleCountLookup: (sellerId: number) => number = () => 0

export function registerOnSaleCountLookup(fn: (sellerId: number) => number): void {
  onSaleCountLookup = fn
}

/** GET /api/users/{id}：同校用户主页（契约 0.4.0 UserPublicProfile） */
export function mockGetPublicProfile(id: number): Promise<UserPublicProfile> {
  return delay(350).then(() => {
    const viewer = requireVerifiedSession()
    const profile = lookupProfileForPublic(id)
    if (!profile) {
      throw new ApiError(9002, '用户不存在', null, 404)
    }
    // 可见性：本人查看允许；管理员跨校可见；学生须与目标同校（非本校 → 404/9002 防探测）
    const sameSchool =
      viewer.role === 'admin' ||
      (viewer.school != null && profile.school != null && viewer.school.id === profile.school.id)
    if (!sameSchool) {
      throw new ApiError(9002, '用户不存在', null, 404)
    }
    return {
      id: profile.id,
      display_name: profile.display_name,
      nickname: profile.nickname,
      ...(profile.avatar ? { avatar: { ...profile.avatar } } : { avatar: null }),
      credit_score: creditScoreOf(profile),
      review_stats: reviewStatsOf(profile.id),
      on_sale_count: onSaleCountLookup(profile.id),
    }
  })
}

/** GET /api/users/{id}/reviews：收到的评价（created_at 倒序分页；可见性同主页） */
export function mockListUserReviews(id: number, page = 1, pageSize = 20): Promise<Paginated<PublicReviewItem>> {
  return delay(300).then(() => {
    const viewer = requireVerifiedSession()
    const profile = lookupProfileForPublic(id)
    if (!profile) {
      throw new ApiError(9002, '用户不存在', null, 404)
    }
    const sameSchool =
      viewer.role === 'admin' ||
      (viewer.school != null && profile.school != null && viewer.school.id === profile.school.id)
    if (!sameSchool) {
      throw new ApiError(9002, '用户不存在', null, 404)
    }
    const selected = paginate(reviewsOfUser(id), page, pageSize)
    return { ...selected, items: selected.items.map((item) => ({
      rating: item.rating, content: item.content ?? null, created_at: item.created_at, reviewer: '买家' as const,
    })) }
  })
}
