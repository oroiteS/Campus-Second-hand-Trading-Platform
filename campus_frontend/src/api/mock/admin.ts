import { useAuthStore } from '../../stores/authStore'
import type { components, operations, Paginated } from '../../types'
import './auth'
import { USE_MOCK } from '../config'
import { ApiError } from '../http'
import { MOCK_CATEGORIES } from './categories'
import { getMockApplicationReviewer, mockAllApplications, setMockApplicationReviewer } from './certification'
import { onMockCertificationApproved } from './conversations'
import { activeOrderCountOf, allMockOrders, orderCountOf } from './orders'
import { allMockProducts, categoryCounts, findProduct, productCountOf, type MockProduct } from './products'
import { MOCK_SCHOOLS, type MockSchool } from './schools'
import {
  MOCK_ACCOUNTS, MOCK_SELLERS, displayNameOf, invalidateMockUserTokens, lookupProfileForPublic,
  nowIso, requireMockCurrentUser, setMockAccountStatus, setMockAuthStatus, toUserSummary,
} from './users'

type S = components['schemas']
type Query<K extends keyof operations> = operations[K] extends { parameters: { query?: infer Q } } ? NonNullable<Q> : never

const logs: S['AdminLogItem'][] = []
let logId = 1
const seededAdmin = MOCK_ACCOUNTS.find((account) => account.profile.role === 'admin')?.profile
if (seededAdmin) {
  for (let index = 0; index < 12; index += 1) {
    logs.push({ id: logId++, operator: toUserSummary(seededAdmin), target_type: 'school', target_id: 1,
      target_label: '示例大学', action: 'school_update', reason: null,
      created_at: `2026-10-${String(29 - Math.floor(index / 3)).padStart(2, '0')}T${String(index % 3 + 8).padStart(2, '0')}:00:00+08:00` })
  }
}

function requireAdmin(): S['UserProfile'] {
  const user = requireMockCurrentUser()
  if (user.role !== 'admin') throw new ApiError(1005, '需要管理员权限', null, 403)
  return user
}
function notFound(): never { throw new ApiError(9002, '资源不存在', null, 404) }
function conflict(message = '当前状态不允许该操作'): never { throw new ApiError(9003, message, null, 409) }
function invalid(field: string, message: string): never {
  throw new ApiError(9001, '参数校验失败', { fields: { [field]: message } }, 422)
}
function pageOf<T>(items: T[], rawPage: unknown = 1, rawSize: unknown = 20): Paginated<T> {
  const parse = (value: unknown, fallback: number, field: 'page' | 'page_size'): number => {
    if (value === '' || value === undefined || value === null) return fallback
    if ((typeof value !== 'number' && typeof value !== 'string') ||
        (typeof value === 'string' && !/^[+-]?\d+$/u.test(value.trim())) || !Number.isInteger(Number(value))) {
      return invalid(field, field === 'page' ? '页码必须为整数' : '每页条数必须为整数')
    }
    const number = Number(value)
    if (number < 1) return invalid(field, field === 'page' ? '页码不得小于 1' : '每页条数不得小于 1')
    if (field === 'page_size' && number > 100) return invalid(field, '每页条数不得大于 100')
    return number
  }
  const page = parse(rawPage, 1, 'page')
  const size = parse(rawSize, 20, 'page_size')
  return { items: items.slice((page - 1) * size, page * size), page, page_size: size, total: items.length, pages: Math.ceil(items.length / size) }
}
function log(targetType: S['AdminLogItem']['target_type'], id: number, label: string, action: S['AdminLogItem']['action'], reason: string | null = null): void {
  const operator = requireAdmin()
  logs.unshift({ id: logId++, operator: toUserSummary(operator), target_type: targetType, target_id: id, target_label: label, action, reason, created_at: nowIso() })
}
function schoolRef(id: number): S['SchoolRef'] {
  const school = MOCK_SCHOOLS.find((item) => item.id === id)
  if (!school) return notFound()
  return { id: school.id, name: school.name, multi_campus: school.multi_campus }
}
function userItem(profile: S['UserProfile']): S['AdminUserItem'] {
  return { id: profile.id, username: profile.username, student_no: profile.student_no, nickname: profile.nickname,
    display_name: profile.display_name, school: profile.school ?? null, campus: profile.campus ?? null, role: profile.role,
    auth_status: profile.auth_status, status: profile.status, product_count: productCountOf(profile.id),
    order_count: orderCountOf(profile.id), created_at: profile.created_at }
}
function allProfiles(): S['UserProfile'][] {
  const unique = new Map<number, S['UserProfile']>()
  for (const account of MOCK_ACCOUNTS) unique.set(account.profile.id, account.profile)
  for (const profile of Object.values(MOCK_SELLERS)) if (!unique.has(profile.id)) unique.set(profile.id, profile)
  return [...unique.values()]
}
function adminProduct(product: MockProduct): S['AdminProductItem'] {
  const seller = lookupProfileForPublic(product.sellerId)
  if (!seller) return notFound()
  return { id: product.id, title: product.title, price: product.price, condition: product.condition,
    status: product.status, moderation_status: product.moderationStatus, forced_off: product.forcedOff,
    active_order_count: activeOrderCountOf(product.id), school: schoolRef(product.schoolId),
    seller: toUserSummary(seller), cover_image: product.images[0] ? { ...product.images[0] } : null,
    favorite_count: product.favoriteCount, created_at: product.createdAt }
}
function certificationItem(userId: number, application: S['AuthApplication']): S['CertificationAdminItem'] {
  const applicant = lookupProfileForPublic(userId)
  if (!applicant || application.status === 'unverified') return notFound()
  return { id: application.id, applicant: toUserSummary(applicant), school: application.school,
    campus: application.campus ?? null, student_no: application.student_no, real_name: application.real_name,
    student_card_image: application.student_card, status: application.status, reject_reason: application.reject_reason ?? null,
    reviewer: getMockApplicationReviewer(application.id), reviewed_at: application.reviewed_at ?? null, created_at: application.created_at }
}

export async function listCertifications(query: Query<'listAdminCertifications'>): Promise<Paginated<S['CertificationAdminItem']>> {
  requireAdmin()
  if (query.status !== undefined && !['pending', 'approved', 'rejected'].includes(query.status)) invalid('status', 'status 取值非法')
  const status = query.status ?? 'pending'
  const rows = mockAllApplications().filter(({ application }) => application.status === status)
    .map(({ userId, application }) => certificationItem(userId, application))
    .sort((a, b) => a.created_at.localeCompare(b.created_at) || a.id - b.id)
  return pageOf(rows, query.page, query.page_size)
}
export async function reviewCertification(id: number, body: S['CertificationReviewInput']): Promise<S['CertificationAdminItem']> {
  requireAdmin()
  if (!body || typeof body !== 'object' || Array.isArray(body)) return invalid('body', '请求体必须是 JSON 对象')
  if (body.action !== 'approve' && body.action !== 'reject') return invalid('action', 'action 取值非法')
  if ((body.action === 'reject' || body.reason !== undefined) &&
      (typeof body.reason !== 'string' || !body.reason.trim() || Array.from(body.reason).length > 200)) return invalid('reason', '请填写原因（1–200 字符）')
  const row = mockAllApplications().find(({ application }) => application.id === id)
  if (!row) return notFound()
  if (row.application.status !== 'pending') return conflict()
  const profile = lookupProfileForPublic(row.userId)
  if (!profile || profile.role !== 'student') return notFound()
  row.application.status = body.action === 'approve' ? 'approved' : 'rejected'
  row.application.reject_reason = body.action === 'reject' ? body.reason : null
  row.application.reviewed_at = nowIso()
  setMockApplicationReviewer(id, toUserSummary(requireAdmin()))
  profile.auth_status = row.application.status
  if (body.action === 'approve') {
    const account = MOCK_ACCOUNTS.find((item) => item.profile.id === row.userId)
    onMockCertificationApproved(row.userId, row.application.school.id, account?.lastApprovedSchoolId, account?.approvalHistoryKnown === true)
    if (account) {
      account.lastApprovedSchoolId = row.application.school.id
      account.approvalHistoryKnown = true
    }
    profile.school = { ...row.application.school }
    profile.campus = row.application.campus ? { ...row.application.campus } : null
  }
  profile.display_name = displayNameOf(profile)
  log('certification', id, profile.nickname, body.action, body.action === 'reject' ? body.reason : null)
  return certificationItem(row.userId, row.application)
}
export async function listAdminUsers(query: Query<'listAdminUsers'>): Promise<Paginated<S['AdminUserItem']>> {
  requireAdmin()
  if (query.school_id !== undefined && (!Number.isSafeInteger(query.school_id) || query.school_id < 1)) invalid('school_id', 'school_id 必须为正整数')
  if (query.auth_status !== undefined && !['unverified', 'pending', 'approved', 'rejected'].includes(query.auth_status)) invalid('auth_status', 'auth_status 取值非法')
  if (query.status !== undefined && !['active', 'banned'].includes(query.status)) invalid('status', 'status 取值非法')
  if (query.keyword !== undefined && (typeof query.keyword !== 'string' || query.keyword.length > 100)) invalid('keyword', '关键词长度不得超过 100 字符')
  const rows = allProfiles().filter((profile) => (!query.school_id || profile.school?.id === query.school_id) &&
    (!query.auth_status || profile.auth_status === query.auth_status) && (!query.status || profile.status === query.status) &&
    (!query.keyword || [profile.display_name, profile.username, profile.student_no].some((value) => value.includes(query.keyword!))))
    .map(userItem)
    .sort((a, b) => b.created_at.localeCompare(a.created_at) || b.id - a.id)
  return pageOf(rows, query.page, query.page_size)
}
export async function setUserStatus(id: number, body: S['UserStatusInput']): Promise<S['AdminUserItem']> {
  const admin = requireAdmin()
  if (!body || typeof body !== 'object' || Array.isArray(body)) return invalid('body', '请求体必须是 JSON 对象')
  if (body.action !== 'ban' && body.action !== 'unban') return invalid('action', 'action 取值非法')
  const profile = lookupProfileForPublic(id)
  if (!profile) return notFound()
  if (id === admin.id) return conflict()
  if (profile.role !== 'student') return notFound()
  const status = body.action === 'ban' ? 'banned' : 'active'
  if (profile.status === status) return conflict()
  setMockAccountStatus(id, status)
  if (body.action === 'ban') invalidateMockUserTokens(id)
  log('user', id, profile.nickname, body.action)
  return userItem(profile)
}
export async function revokeCertification(id: number): Promise<S['AdminUserItem']> {
  requireAdmin()
  const profile = lookupProfileForPublic(id)
  if (!profile || profile.role !== 'student') return notFound()
  if (profile.auth_status !== 'approved') return conflict()
  setMockAuthStatus(id, 'unverified')
  profile.school = null
  profile.campus = null
  profile.display_name = displayNameOf(profile)
  for (const product of allMockProducts()) if (product.sellerId === id && product.status === 'on_sale') product.status = 'off_sale'
  log('user', id, profile.nickname, 'revoke_cert')
  return userItem(profile)
}
export async function listAdminProducts(query: Query<'listAdminProducts'>): Promise<Paginated<S['AdminProductItem']>> {
  requireAdmin()
  if (query.school_id !== undefined && (!Number.isSafeInteger(query.school_id) || query.school_id < 1)) invalid('school_id', 'school_id 必须为正整数')
  if (query.status !== undefined && !['on_sale', 'trading', 'sold', 'off_sale'].includes(query.status)) invalid('status', 'status 取值非法')
  if (query.moderation_status !== undefined && !['normal', 'pending_review', 'handled'].includes(query.moderation_status)) invalid('moderation_status', 'moderation_status 取值非法')
  if (query.keyword !== undefined && (typeof query.keyword !== 'string' || query.keyword.length > 100)) invalid('keyword', '关键词长度不得超过 100 字符')
  const rows = allMockProducts().filter((product) => product.status !== 'deleted' &&
    (!query.school_id || product.schoolId === query.school_id) && (!query.status || product.status === query.status) &&
    (!query.moderation_status || product.moderationStatus === query.moderation_status) &&
    (!query.keyword || product.title.includes(query.keyword))).map(adminProduct)
    .sort((a, b) => b.created_at.localeCompare(a.created_at) || b.id - a.id)
  return pageOf(rows, query.page, query.page_size)
}
export async function takedownProduct(id: number, body: S['TakedownInput']): Promise<S['AdminProductItem']> {
  requireAdmin()
  if (!body || typeof body !== 'object' || Array.isArray(body)) return invalid('body', '请求体必须是 JSON 对象')
  if (body.action !== 'force_off' && body.action !== 'restore' && body.action !== 'dismiss') return invalid('action', 'action 取值非法')
  if (body.reason !== undefined && (typeof body.reason !== 'string' || Array.from(body.reason).length > 200)) return invalid('reason', '请填写原因（1–200 字符）')
  if (body.action === 'force_off' && (typeof body.reason !== 'string' || !body.reason.trim())) return invalid('reason', '请填写原因（1–200 字符）')
  const product = findProduct(id)
  if (!product || product.status === 'deleted') return notFound()
  if (body.action === 'force_off') {
    if (product.forcedOff || !['on_sale', 'trading'].includes(product.status)) return conflict()
    product.forcedOff = true
    product.status = 'off_sale'
    if (product.moderationStatus === 'pending_review') product.moderationStatus = 'handled'
  } else if (body.action === 'dismiss') {
    if (product.moderationStatus !== 'pending_review') return conflict()
    product.moderationStatus = 'normal'
  } else if (body.action === 'restore') {
    if (!product.forcedOff || product.status !== 'off_sale') return conflict()
    product.forcedOff = false
    product.moderationStatus = 'normal'
    const seller = lookupProfileForPublic(product.sellerId)
    product.status = activeOrderCountOf(id) ? 'trading' : seller?.auth_status === 'approved' && seller.school?.id === product.schoolId ? 'on_sale' : 'off_sale'
  } else return invalid('action', 'action 取值非法')
  log('product', id, product.title, body.action, body.reason ?? null)
  return adminProduct(product)
}
export async function deleteAdminProduct(id: number, body: S['AdminProductDeleteInput']): Promise<S['AdminDeletedResult']> {
  requireAdmin()
  if (!body || typeof body !== 'object' || Array.isArray(body)) return invalid('body', '请求体必须是 JSON 对象')
  if (typeof body.reason !== 'string' || !body.reason.trim() || Array.from(body.reason).length > 200) return invalid('reason', '请填写原因（1–200 字符）')
  const product = findProduct(id)
  if (!product || product.status === 'deleted') return notFound()
  if (product.status === 'sold' || activeOrderCountOf(id)) return conflict()
  product.status = 'deleted'
  log('product', id, product.title, 'delete_product', body.reason)
  return { id, deleted: true }
}

function schoolItem(school: MockSchool): S['SchoolManageItem'] {
  return { id: school.id, name: school.name, multi_campus: school.multi_campus, status: school.status,
    campuses: school.campuses.map(({ id, name, status }) => ({ id, name, status })) }
}
function checkSchool(body: S['SchoolUpsertInput'], existing?: MockSchool): void {
  if (!body || typeof body !== 'object' || Array.isArray(body)) return invalid('body', '请求体必须是 JSON 对象')
  if (typeof body.multi_campus !== 'boolean') invalid('multi_campus', 'multi_campus 必须为布尔值')
  if (body.status !== undefined && body.status !== 'enabled' && body.status !== 'disabled') invalid('status', 'status 取值非法')
  if (body.campuses !== undefined && !Array.isArray(body.campuses)) invalid('campuses', '多校区学校须提交校区，单校区新建不得提交非空校区')
  if (typeof body.name !== 'string' || !body.name.trim() || Array.from(body.name).length > 50) invalid('name', '名称长度须为 1–50 字符')
  if (body.multi_campus && (!body.campuses || !body.campuses.length)) invalid('campuses', '多校区学校须提交校区，单校区新建不得提交非空校区')
  if (!existing && !body.multi_campus && body.campuses?.length) invalid('campuses', '多校区学校须提交校区，单校区新建不得提交非空校区')
  const ids = new Set<number>()
  const names = new Set<string>()
  for (const [index, campus] of (body.campuses ?? []).entries()) {
    if (!campus || typeof campus.name !== 'string' || !campus.name.trim() || Array.from(campus.name).length > 64) invalid(`campuses[${index}].name`, '校区名称长度须为 1–64 字符')
    if (names.has(campus.name)) invalid('campuses', '校区名称不得重复')
    names.add(campus.name)
    if (campus.status !== undefined && campus.status !== 'enabled' && campus.status !== 'disabled') invalid(`campuses[${index}].status`, '校区状态取值非法')
    if (campus.id !== undefined) {
      if (!Number.isSafeInteger(campus.id) || campus.id < 1 || ids.has(campus.id) || !existing?.campuses.some((item) => item.id === campus.id)) invalid(`campuses[${index}].id`, '校区必须属于本校且不得重复')
      ids.add(campus.id)
    }
  }
  if (existing?.multi_campus && !body.multi_campus) {
    if (!body.merge_campus_id || !body.campuses?.some((campus) => campus.id === body.merge_campus_id)) invalid('merge_campus_id', '请选择本次提交的保留校区')
  } else if (body.merge_campus_id !== undefined) invalid('merge_campus_id', '请选择本次提交的保留校区')
  if (MOCK_SCHOOLS.some((item) => item.id !== existing?.id && item.name === body.name)) conflict('学校名称已存在')
}
export async function listSchools(): Promise<S['SchoolManageItem'][]> {
  requireAdmin()
  return MOCK_SCHOOLS.map(schoolItem)
}
export async function createSchool(body: S['SchoolUpsertInput']): Promise<S['SchoolManageItem']> {
  requireAdmin()
  checkSchool(body)
  const id = Math.max(0, ...MOCK_SCHOOLS.map((item) => item.id)) + 1
  let campusId = Math.max(0, ...MOCK_SCHOOLS.flatMap((item) => item.campuses.map((campus) => campus.id)))
  const school: MockSchool = { id, name: body.name, multi_campus: body.multi_campus, status: body.status ?? 'enabled',
    campuses: (body.campuses ?? []).map((campus) => ({ id: ++campusId, school_id: id, name: campus.name, status: campus.status ?? 'enabled' })) }
  MOCK_SCHOOLS.push(school)
  log('school', id, school.name, 'school_create')
  return schoolItem(school)
}
export async function updateSchool(id: number, body: S['SchoolUpsertInput']): Promise<S['SchoolManageItem']> {
  requireAdmin()
  const school = MOCK_SCHOOLS.find((item) => item.id === id)
  if (!school) return notFound()
  checkSchool(body, school)
  const sameCampuses = body.campuses === undefined || (body.campuses.length === school.campuses.length &&
    body.campuses.every((campus, index) => {
      const old = school.campuses[index]
      return old && campus.id === old.id && campus.name === old.name && (campus.status === undefined || campus.status === old.status)
    }))
  if (body.status === 'disabled' && school.status === 'disabled' && body.name === school.name &&
      body.multi_campus === school.multi_campus && sameCampuses) return conflict()
  const disablingMulti = school.multi_campus && !body.multi_campus
  const selected = new Set((body.campuses ?? []).flatMap((campus) => campus.id == null ? [] : [campus.id]))
  if (body.campuses && !disablingMulti) {
    for (const campus of school.campuses) {
      const bound = allProfiles().some((profile) => profile.campus?.id === campus.id) ||
        allMockProducts().some((product) => product.campusId === campus.id) ||
        mockAllApplications().some(({ application }) => application.campus?.id === campus.id)
      if (!selected.has(campus.id) && (bound || (!school.multi_campus && school.campuses.length === 1))) conflict('校区仍被引用')
    }
  }
  let campusId = Math.max(0, ...MOCK_SCHOOLS.flatMap((item) => item.campuses.map((campus) => campus.id)))
  const replacement = body.campuses?.map((campus) => {
    const old = school.campuses.find((item) => item.id === campus.id)
    return { id: old?.id ?? ++campusId, school_id: id, name: campus.name, status: campus.status ?? old?.status ?? 'enabled' as const }
  })
  const retained = disablingMulti ? replacement?.find((campus) => campus.id === body.merge_campus_id) : undefined
  school.name = body.name
  school.status = body.status ?? school.status
  school.multi_campus = body.multi_campus
  if (retained) school.campuses = [retained]
  else if (replacement) school.campuses = replacement
  for (const profile of allProfiles()) {
    if (profile.school?.id !== id) continue
    profile.school = schoolRef(id)
    if (retained && profile.campus && profile.campus.id !== retained.id) profile.campus = { id: retained.id, school_id: id, name: retained.name }
    else if (profile.campus) {
      const campus = school.campuses.find((item) => item.id === profile.campus?.id)
      if (campus) profile.campus = { id: campus.id, school_id: id, name: campus.name }
    }
    profile.display_name = displayNameOf(profile)
  }
  if (retained) {
    for (const product of allMockProducts()) if (product.schoolId === id && product.campusId != null) product.campusId = retained.id
  }
  for (const { application } of mockAllApplications()) {
    if (application.school.id !== id) continue
    application.school = schoolRef(id)
    if (application.campus) {
      const campus = retained ?? school.campuses.find((item) => item.id === application.campus?.id)
      if (campus) application.campus = { id: campus.id, school_id: id, name: campus.name }
    }
  }
  log('school', id, school.name, 'school_update')
  return schoolItem(school)
}

function categoryItem(category: (typeof MOCK_CATEGORIES)[number]): S['CategoryManageItem'] {
  return { ...category, ...categoryCounts(category.id) }
}
export async function listAdminCategories(): Promise<S['CategoryManageItem'][]> {
  requireAdmin()
  return MOCK_CATEGORIES.slice().sort((a, b) => a.sort_order - b.sort_order || a.id - b.id).map(categoryItem)
}
function checkCategory(body: S['CategoryUpsertInput'], id?: number): void {
  if (!body || typeof body !== 'object' || Array.isArray(body)) return invalid('body', '请求体必须是 JSON 对象')
  if (body.status !== undefined && body.status !== 'enabled' && body.status !== 'disabled') invalid('status', 'status 取值非法')
  if (typeof body.name !== 'string' || !body.name.trim() || Array.from(body.name).length > 50) invalid('name', '名称长度须为 1–50 字符')
  if (body.sort_order !== undefined && (!Number.isInteger(body.sort_order) || body.sort_order < 0)) invalid('sort_order', 'sort_order 必须为非负整数')
  if (MOCK_CATEGORIES.some((item) => item.name === body.name && item.id !== id)) conflict('分类名称已存在')
}
export async function createCategory(body: S['CategoryUpsertInput']): Promise<S['CategoryManageItem']> {
  requireAdmin(); checkCategory(body)
  const category = { id: Math.max(0, ...MOCK_CATEGORIES.map((item) => item.id)) + 1, name: body.name,
    sort_order: body.sort_order ?? 0, status: body.status ?? 'enabled' as const, created_at: nowIso() }
  MOCK_CATEGORIES.push(category)
  log('category', category.id, category.name, 'category_create')
  return categoryItem(category)
}
export async function updateCategory(id: number, body: S['CategoryUpsertInput']): Promise<S['CategoryManageItem']> {
  requireAdmin()
  const category = MOCK_CATEGORIES.find((item) => item.id === id)
  if (!category) return notFound()
  checkCategory(body, id)
  if (body.status === 'disabled' && category.status === 'disabled' && category.name === body.name &&
      (body.sort_order === undefined || category.sort_order === body.sort_order)) return conflict()
  category.name = body.name
  category.status = body.status ?? category.status
  category.sort_order = body.sort_order ?? category.sort_order
  log('category', id, category.name, 'category_update')
  return categoryItem(category)
}

export async function getStatsOverview(): Promise<S['StatsOverview']> {
  requireAdmin()
  const profiles = allProfiles()
  const products = allMockProducts().filter((product) => product.status !== 'deleted')
  const orders = allMockOrders()
  return { user_count: profiles.length, approved_count: profiles.filter((user) => user.auth_status === 'approved').length,
    pending_review_count: mockAllApplications().filter(({ application }) => application.status === 'pending').length,
    product_count: products.length, on_sale_count: products.filter((product) => product.status === 'on_sale').length,
    sold_count: products.filter((product) => product.status === 'sold').length, order_count: orders.length,
    gmv_total: orders.filter((order) => order.status === 'paid' || order.status === 'completed').reduce((sum, order) => sum + Math.round(order.amount * 100), 0) / 100,
    category_distribution: MOCK_CATEGORIES.map((category) => ({ category_id: category.id, category_name: category.name,
      product_count: categoryCounts(category.id).product_count })) }
}
export async function getStatsTrend(query: Query<'getAdminStatsTrend'>): Promise<S['StatsTrend']> {
  requireAdmin()
  const days = query.days ?? 7
  if (!Number.isInteger(days) || days < 1 || days > 30) return invalid('days', 'days 必须为 1–30 的整数')
  const nowChina = new Date(Date.now() + 8 * 60 * 60 * 1000)
  const start = Date.UTC(nowChina.getUTCFullYear(), nowChina.getUTCMonth(), nowChina.getUTCDate())
  const profiles = allProfiles()
  const products = allMockProducts()
  const orders = allMockOrders()
  const points = Array.from({ length: days }, (_, index) => {
    const date = new Date(start - (days - index - 1) * 86400000).toISOString().slice(0, 10)
    const onDate = (value: string): boolean => {
      const instant = Date.parse(value)
      return Number.isFinite(instant) && new Date(instant + 8 * 60 * 60 * 1000).toISOString().slice(0, 10) === date
    }
    const orderRows = orders.filter((order) => onDate(order.createdAt))
    return { date, new_users: profiles.filter((user) => onDate(user.created_at)).length,
      new_products: products.filter((product) => onDate(product.createdAt)).length,
      new_orders: orderRows.length, gmv: orderRows.filter((order) => order.status === 'paid' || order.status === 'completed').reduce((sum, order) => sum + Math.round(order.amount * 100), 0) / 100 }
  })
  return { days, points }
}
/** CSV 的引号、CRLF 与结束物理行号；无法解析的文件整体失败。 */
function parseCsv(source: string): Array<{ cells: string[]; row: number }> {
  const records: Array<{ cells: string[]; row: number }> = []
  let cells: string[] = []
  let value = ''
  let quoted = false
  let closed = false
  let row = 1
  for (let i = 0; i < source.length; i += 1) {
    const ch = source[i]
    if (quoted) {
      if (ch === '"') {
        if (source[i + 1] === '"') { value += '"'; i += 1 } else { quoted = false; closed = true }
      } else if (ch === '\r' || ch === '\n') {
        if (ch === '\r' && source[i + 1] === '\n') i += 1
        value += '\n'; row += 1
      } else value += ch
    } else if (ch === '"' && !value && !closed) quoted = true
    else if (ch === ',') { cells.push(value); value = ''; closed = false }
    else if (ch === '\r' || ch === '\n') {
      if (ch === '\r' && source[i + 1] === '\n') i += 1
      cells.push(value); records.push({ cells, row }); cells = []; value = ''; closed = false; row += 1
    } else if (ch === '"' || closed) throw new Error('invalid csv')
    else value += ch
  }
  if (quoted) throw new Error('invalid csv')
  if (cells.length || value || closed) { cells.push(value); records.push({ cells, row }) }
  return records
}

interface ImportRow { cells: string[]; row: number }

/** 仅 mock/可信本地样例。Worker 可终止，但不保证限制内存或解压资源。 */
function readMockWorkbook(file: File, signal?: AbortSignal): Promise<ImportRow[]> {
  if (!USE_MOCK || typeof Worker === 'undefined') {
    return Promise.reject(new ApiError(9004, '演示导入暂不可用', null, 503))
  }
  if (signal?.aborted) return Promise.reject(new DOMException('操作已取消', 'AbortError'))
  return new Promise((resolve, reject) => {
    let worker: Worker
    try {
      worker = new Worker(new URL('./schoolImport.worker.ts', import.meta.url), { type: 'module' })
    } catch {
      reject(new ApiError(9004, '演示导入暂不可用', null, 503))
      return
    }
    let settled = false
    const finish = (error?: unknown, records?: ImportRow[]) => {
      if (settled) return
      settled = true
      clearTimeout(timer)
      signal?.removeEventListener('abort', abort)
      worker.terminate()
      if (error !== undefined) reject(error)
      else resolve(records ?? [])
    }
    const abort = () => finish(new DOMException('操作已取消', 'AbortError'))
    const timer = setTimeout(() => finish(new ApiError(9004, '演示导入超时，请仅使用可信的小型样例', null, 503)), 15000)
    signal?.addEventListener('abort', abort, { once: true })
    worker.onmessage = (event: MessageEvent<unknown>) => {
      const data = event.data
      if (!data || typeof data !== 'object' || !('ok' in data)) {
        finish(new ApiError(9004, '演示导入暂不可用', null, 503))
      } else if (data.ok === false) {
        finish(new ApiError(6001, '导入文件无法解析', null, 422))
      } else if (data.ok === true && 'records' in data && Array.isArray(data.records) && data.records.every((item: unknown) =>
        !!item && typeof item === 'object' && 'row' in item && Number.isInteger(item.row) &&
        'cells' in item && Array.isArray(item.cells) && item.cells.every((cell: unknown) => typeof cell === 'string'))) {
        finish(undefined, data.records as ImportRow[])
      } else {
        finish(new ApiError(9004, '演示导入暂不可用', null, 503))
      }
    }
    worker.onerror = () => finish(new ApiError(9004, '演示导入暂不可用', null, 503))
    worker.onmessageerror = () => finish(new ApiError(9004, '演示导入暂不可用', null, 503))
    try { worker.postMessage(file) } catch { finish(new ApiError(9004, '演示导入暂不可用', null, 503)) }
  })
}

export async function importSchools(file: File, options?: { signal?: AbortSignal }): Promise<S['SchoolImportResult']> {
  requireAdmin()
  const identityVersion = useAuthStore.getState().identityVersion
  if (!file || typeof file.name !== 'string' || !/\.(csv|xlsx)$/i.test(file.name) || file.size > 2 * 1024 * 1024) {
    return invalid('file', '请选择不超过 2 MiB 的 csv 或 xlsx 文件')
  }
  if (options?.signal?.aborted) throw new DOMException('操作已取消', 'AbortError')
  let records: ImportRow[]
  try {
    if (/\.xlsx$/i.test(file.name)) records = await readMockWorkbook(file, options?.signal)
    else {
      const text = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer()).replace(/^\uFEFF/, '')
      records = parseCsv(text)
    }
  } catch (error) {
    if (error instanceof ApiError || (error instanceof DOMException && error.name === 'AbortError')) throw error
    throw new ApiError(6001, '导入文件无法解析', null, 422)
  }
  if (options?.signal?.aborted) throw new DOMException('操作已取消', 'AbortError')
  if (useAuthStore.getState().identityVersion !== identityVersion) throw new ApiError(-1, '请求已失效', null)
  requireAdmin()
  const [header, ...rest] = records
  if (!header || header.cells.length !== 3 || header.cells.join(',') !== '学校名称,是否多校区,校区名称') {
    throw new ApiError(6001, '导入文件无法解析', null, 422)
  }
  const rows = rest.filter(({ cells }) => cells.some((cell) => cell.trim() !== ''))
  if (!rows.length || rows.length > 1000 || records.reduce((sum, record) => sum + record.cells.length, 0) > 10000) {
    throw new ApiError(6001, '导入文件无法解析', null, 422)
  }
  const failures: S['SchoolImportResult']['failures'] = []
  const valid: Array<{ name: string; multi: boolean; campuses: string[] }> = []
  const names = new Set(MOCK_SCHOOLS.map((school) => school.name))
  for (const record of rows) {
    const [rawName = '', rawMulti = '', rawCampus = ''] = record.cells
    const name = rawName.trim()
    const flag = rawMulti.trim().toLowerCase()
    const multi = ['是', 'true', '1'].includes(flag)
    const single = ['否', 'false', '0', ''].includes(flag)
    const campuses = rawCampus.trim() ? rawCampus.split(/[;；]/u).map((part) => part.trim()) : []
    let reason = ''
    if (record.cells.length !== 3) reason = '列数不正确'
    else if (!name || name.length > 50) reason = '学校名称无效'
    else if (names.has(name)) reason = '学校名称已存在'
    else if (!multi && !single) reason = '是否多校区取值无效'
    else if ((multi && (!campuses.length || campuses.some((part) => !part || part.length > 64) || new Set(campuses).size !== campuses.length)) ||
      (single && campuses.length)) reason = '校区名称无效'
    if (reason) failures.push({ row: record.row, reason })
    else { names.add(name); valid.push({ name, multi, campuses }) }
  }
  let nextSchool = Math.max(0, ...MOCK_SCHOOLS.map((school) => school.id))
  let nextCampus = Math.max(0, ...MOCK_SCHOOLS.flatMap((school) => school.campuses.map((campus) => campus.id)))
  for (const entry of valid) {
    const id = ++nextSchool
    MOCK_SCHOOLS.push({ id, name: entry.name, multi_campus: entry.multi, status: 'enabled',
      campuses: entry.campuses.map((name) => ({ id: ++nextCampus, school_id: id, name, status: 'enabled' })) })
  }
  log('import', 0, '学校导入', 'import_schools')
  return { total_rows: rows.length, success_count: valid.length, failure_count: failures.length, failures }
}

export async function listAdminLogs(query: Query<'listAdminLogs'>): Promise<Paginated<S['AdminLogItem']>> {
  requireAdmin()
  if (query.target_type !== undefined && !['certification', 'user', 'product', 'school', 'category', 'import'].includes(query.target_type)) invalid('target_type', 'target_type 取值非法')
  if (query.operator_id !== undefined && (!Number.isSafeInteger(query.operator_id) || query.operator_id < 1)) invalid('operator_id', 'operator_id 必须为正整数')
  const selected = logs.filter((item) => (!query.target_type || item.target_type === query.target_type) &&
    (!query.operator_id || item.operator.id === query.operator_id))
    .sort((a, b) => b.created_at.localeCompare(a.created_at) || b.id - a.id)
  return pageOf(selected, query.page, query.page_size)
}
