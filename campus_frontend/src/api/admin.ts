import type { components, operations } from './types'
import { USE_MOCK } from './config'
import { http } from './http'
import * as mock from './mock/admin'

type S = components['schemas']
type Query<K extends 'listAdminCertifications' | 'listAdminUsers' | 'listAdminProducts' | 'getAdminStatsTrend' | 'listAdminLogs'> = NonNullable<operations[K]['parameters']['query']>
type Page<T> = Omit<S['PaginatedData'], 'items'> & { items: T[] }
type RevokedUser = NonNullable<operations['revokeAdminUserCertification']['responses'][200]['content']['application/json']['data']>

export function listCertifications(query: Query<'listAdminCertifications'>): Promise<Page<S['CertificationAdminItem']>> {
  return USE_MOCK ? mock.listCertifications(query) : http.get('/admin/certifications', { params: query }).then(r => r.data)
}
export function reviewCertification(id: number, body: S['CertificationReviewInput']): Promise<S['CertificationAdminItem']> {
  return USE_MOCK ? mock.reviewCertification(id, body) : http.post(`/admin/certifications/${id}/review`, body).then(r => r.data)
}
export function listAdminUsers(query: Query<'listAdminUsers'>): Promise<Page<S['AdminUserItem']>> {
  return USE_MOCK ? mock.listAdminUsers(query) : http.get('/admin/users', { params: query }).then(r => r.data)
}
export function setUserStatus(id: number, body: S['UserStatusInput']): Promise<NonNullable<operations['setAdminUserStatus']['responses'][200]['content']['application/json']['data']>> {
  return USE_MOCK ? mock.setUserStatus(id, body) : http.patch(`/admin/users/${id}/status`, body).then(r => r.data)
}
export function revokeCertification(id: number): Promise<RevokedUser> {
  return USE_MOCK ? mock.revokeCertification(id) : http.post(`/admin/users/${id}/certification/revoke`).then(r => r.data)
}
export function listAdminProducts(query: Query<'listAdminProducts'>): Promise<Page<S['AdminProductItem']>> {
  return USE_MOCK ? mock.listAdminProducts(query) : http.get('/admin/products', { params: query }).then(r => r.data)
}
export function takedownProduct(id: number, body: S['TakedownInput']): Promise<S['AdminProductItem']> {
  return USE_MOCK ? mock.takedownProduct(id, body) : http.post(`/admin/products/${id}/takedown`, body).then(r => r.data)
}
export function deleteAdminProduct(id: number, body: S['AdminProductDeleteInput']): Promise<S['AdminDeletedResult']> {
  return USE_MOCK ? mock.deleteAdminProduct(id, body) : http.delete(`/admin/products/${id}`, { data: body }).then(r => r.data)
}
export function listSchools(): Promise<S['SchoolManageItem'][]> {
  return USE_MOCK ? mock.listSchools() : http.get('/admin/schools').then(r => r.data)
}
export function createSchool(body: S['SchoolUpsertInput']): Promise<S['SchoolManageItem']> {
  return USE_MOCK ? mock.createSchool(body) : http.post('/admin/schools', body).then(r => r.data)
}
export function updateSchool(id: number, body: S['SchoolUpsertInput']): Promise<S['SchoolManageItem']> {
  return USE_MOCK ? mock.updateSchool(id, body) : http.put(`/admin/schools/${id}`, body).then(r => r.data)
}
/** 中止只停止客户端等待；请求发出后的服务端结果可能未知，不能自动重试。 */
export function importSchools(file: File, options?: { signal?: AbortSignal }): Promise<S['SchoolImportResult']> {
  if (USE_MOCK) return mock.importSchools(file, options)
  const form = new FormData()
  form.append('file', file)
  return http.post('/admin/schools/import', form, { signal: options?.signal }).then(r => r.data)
}
export function listAdminCategories(): Promise<S['CategoryManageItem'][]> {
  return USE_MOCK ? mock.listAdminCategories() : http.get('/admin/categories').then(r => r.data)
}
export function createCategory(body: S['CategoryUpsertInput']): Promise<S['CategoryManageItem']> {
  return USE_MOCK ? mock.createCategory(body) : http.post('/admin/categories', body).then(r => r.data)
}
export function updateCategory(id: number, body: S['CategoryUpsertInput']): Promise<S['CategoryManageItem']> {
  return USE_MOCK ? mock.updateCategory(id, body) : http.put(`/admin/categories/${id}`, body).then(r => r.data)
}
export function getStatsOverview(): Promise<S['StatsOverview']> {
  return USE_MOCK ? mock.getStatsOverview() : http.get('/admin/stats/overview').then(r => r.data)
}
export function getStatsTrend(query: Query<'getAdminStatsTrend'>): Promise<S['StatsTrend']> {
  return USE_MOCK ? mock.getStatsTrend(query) : http.get('/admin/stats/trend', { params: query }).then(r => r.data)
}
export function listAdminLogs(query: Query<'listAdminLogs'>): Promise<Page<S['AdminLogItem']>> {
  return USE_MOCK ? mock.listAdminLogs(query) : http.get('/admin/logs', { params: query }).then(r => r.data)
}
