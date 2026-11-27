import http from './http'

export const authApi = {
  register: data => http.post('/auth/register', data),
  login: data => http.post('/auth/login', data),
  logout: () => http.post('/auth/logout'),
  refresh: () => http.post('/auth/refresh')
}

export const userApi = {
  me: () => http.get('/users/me'),
  updateMe: data => http.put('/users/me', data),
  certify: data => http.post('/users/me/certification', data),
  profile: id => http.get(`/users/${id}`),
  creditRecords: params => http.get('/users/me/credit/records', { params }),
  reviews: (id, params) => http.get(`/users/${id}/reviews`, { params })
}

export const productApi = {
  list: params => http.get('/products', { params }),
  detail: id => http.get(`/products/${id}`),
  create: data => http.post('/products', data),
  update: (id, data) => http.put(`/products/${id}`, data),
  off: id => http.post(`/products/${id}/off`),
  on: id => http.post(`/products/${id}/on`)
}

export const favoriteApi = {
  add: productId => http.post('/favorites', { product_id: productId }),
  remove: productId => http.delete(`/favorites/${productId}`),
  list: params => http.get('/favorites', { params })
}

export const conversationApi = {
  create: data => http.post('/conversations', data),
  list: () => http.get('/conversations'),
  messages: (id, params) => http.get(`/conversations/${id}/messages`, { params }),
  send: (id, content) => http.post(`/conversations/${id}/messages`, { content }),
  read: id => http.post(`/conversations/${id}/read`)
}

export const orderApi = {
  create: productId => http.post('/orders', { product_id: productId }),
  pay: no => http.post(`/orders/${no}/pay`),
  ship: no => http.post(`/orders/${no}/ship`),
  confirm: no => http.post(`/orders/${no}/confirm`),
  cancel: no => http.post(`/orders/${no}/cancel`),
  refundApply: (no, reason) => http.post(`/orders/${no}/refund/apply`, { reason }),
  refundDecide: (no, approve, reply) => http.post(`/orders/${no}/refund/decide`, { approve, reply }),
  dispute: (no, reason, evidence_files) => http.post(`/orders/${no}/dispute`, { reason, evidence_files }),
  review: (no, data) => http.post(`/credit/orders/${no}/review`, data),
  list: params => http.get('/orders', { params }),
  detail: no => http.get(`/orders/${no}`)
}

export const wantbuyApi = {
  list: params => http.get('/wantbuys', { params }),
  detail: id => http.get(`/wantbuys/${id}`),
  create: data => http.post('/wantbuys', data),
  offer: (id, data) => http.post(`/wantbuys/${id}/offers`, data),
  updateOffer: (id, offerId, data) => http.put(`/wantbuys/${id}/offers/${offerId}`, data),
  acceptOffer: (id, offerId) => http.post(`/wantbuys/${id}/offers/${offerId}/accept`),
  close: id => http.delete(`/wantbuys/${id}`)
}

export const notificationApi = {
  list: params => http.get('/notifications', { params }),
  read: ids => http.post('/notifications/read', { ids })
}

export const fileApi = {
  upload: file => {
    const form = new FormData()
    form.append('file', file)
    return http.post('/files', form, { headers: { 'Content-Type': 'multipart/form-data' } })
  }
}

export const metaApi = {
  enums: () => http.get('/meta/enums')
}

export const adminApi = {
  products: params => http.get('/admin/products', { params }),
  reviewProduct: (id, decision, reject_reason) => http.post(`/admin/products/${id}/review`, { decision, reject_reason }),
  users: params => http.get('/admin/users', { params }),
  userDetail: id => http.get(`/admin/users/${id}`),
  userStatus: (id, action, reason) => http.post(`/admin/users/${id}/status`, { action, reason }),
  disputes: params => http.get('/admin/disputes', { params }),
  disputeDetail: id => http.get(`/admin/disputes/${id}`),
  arbitrate: (id, decision, comment) => http.post(`/admin/disputes/${id}/arbitrate`, { decision, comment }),
  stats: params => http.get('/admin/stats', { params }),
  auditLogs: params => http.get('/admin/audit-logs', { params })
}