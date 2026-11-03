// 本测试只验证单进程 mock 与接口消费者的数据边界，不替代真实后端/代理/浏览器验收。
// 不安装依赖：node tests/b5-order-privacy.mjs
import assert from 'node:assert/strict'
import { mkdtemp, realpath, rm, symlink, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { dirname, join, resolve, sep } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { build } from 'vite'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const temp = await mkdtemp(join(tmpdir(), 'b5fe-order-test-'))
const resolvedTemp = await realpath(temp)
const resolvedRoot = await realpath(tmpdir())
assert.ok(resolvedTemp.startsWith(resolvedRoot + sep + 'b5fe-order-test-'))
try {
  const entry = join(temp, 'entry.ts')
  await writeFile(entry, [
    `import ${JSON.stringify(join(root, 'src/api/mock/auth.ts'))}`,
    `export { mockCreateOrder, mockGetOrder, mockListOrders, mockPayIntent, mockPayStatus, mockCancelOrder, mockCompleteOrder, mockReviewOrder, allMockOrders, mockReadOrderCover, removeMockOrderCoverForTest } from ${JSON.stringify(join(root, 'src/api/mock/orders.ts'))}`,
    `export { allMockProducts, mockCreateProduct, mockUpdateProduct } from ${JSON.stringify(join(root, 'src/api/mock/products.ts'))}`,
    `export { mockUploadImage, mockPreviewUpload, setMockUploadStateForTest, findMockUpload } from ${JSON.stringify(join(root, 'src/api/mock/uploads.ts'))}`,
    `export { setMockAuthStatus, lookupProfileForPublic } from ${JSON.stringify(join(root, 'src/api/mock/users.ts'))}`,
    `export { useAuthStore } from ${JSON.stringify(join(root, 'src/stores/authStore.ts'))}`,
  ].join('\n'))
  await writeFile(join(temp, 'package.json'), '{"type":"module"}\n')
  await symlink(join(root, 'node_modules'), join(temp, 'node_modules'))
  await build({ configFile: false, root, logLevel: 'silent', publicDir: false,
    define: { 'import.meta.env.VITE_USE_MOCK': JSON.stringify('true') },
    build: { ssr: entry, outDir: temp, emptyOutDir: false },
  })
  const user = { id: 1002, username: 'student02', student_no: '2024010102', email: 'x@example.edu.cn', nickname: '小明', display_name: '小明', phone: null, avatar: null, school: { id: 1, name: '示例大学', multi_campus: true }, campus: { id: 1, school_id: 1, name: '东校区' }, role: 'student', auth_status: 'approved', status: 'active', credit_score: null, created_at: '2026-09-01T09:30:00+08:00' }
  const saved = JSON.stringify({ state: { token: 'mock-test-token', user, identityVersion: 1 }, version: 0 })
  globalThis.window = { localStorage: { getItem: (key) => key === 'campus-auth' ? saved : null, setItem() {}, removeItem() {} }, location: { pathname: '/orders', search: '', assign() {} }, alert() {} }
  globalThis.FileReader = class { result = 'data:image/png;base64,AA=='; readAsDataURL() { queueMicrotask(() => this.onload()) } }
  const api = await import(pathToFileURL(join(temp, 'entry.js')).href)
  const conflict = (error) => error.code === 9003 && error.status === 409 && error.message === '订单当前不可操作，请稍后刷新重试'
  const original = JSON.stringify(api.allMockOrders())
  for (const peerId of [3001, 3002, 3003]) api.setMockAuthStatus(peerId, 'unverified')
  for (const call of [() => api.mockPayIntent(1001), () => api.mockPayStatus(1001), () => api.mockCancelOrder(1001), () => api.mockCompleteOrder(1002), () => api.mockReviewOrder(1003, { rating: 5 })]) {
    await assert.rejects(call(), conflict)
  }
  assert.equal(JSON.stringify(api.allMockOrders()), original)
  for (const peerId of [3001, 3002, 3003]) api.setMockAuthStatus(peerId, 'approved')

  const product = api.allMockProducts().find((item) => item.status === 'on_sale' && item.sellerId !== user.id && item.schoolId === user.school.id && item.images.length)
  assert.ok(product)
  const count = api.allMockOrders().length
  for (const expected_price of [undefined, null, NaN, Infinity, -1, 0, 100000, 1.234]) {
    await assert.rejects(api.mockCreateOrder({ product_id: product.id, expected_price }), (error) => error.code === 9001 && error.status === 422)
  }
  assert.equal(api.allMockOrders().length, count)
  assert.equal(product.status, 'on_sale')
  await assert.rejects(api.mockCreateOrder({ product_id: product.id, expected_price: product.price + 1 }),
    (error) => error.code === 9003 && error.status === 409 && error.message === '商品价格已变化，请刷新后重新确认')
  assert.equal(product.status, 'on_sale')

  const created = await api.mockCreateOrder({ product_id: product.id, expected_price: product.price })
  assert.equal(created.viewer_role, 'buyer')
  assert.equal(created.product.snapshot_state, 'available')
  assert.ok(!('buyer' in created) && !('seller' in created))
  assert.ok(!('id' in created.product) && !('product_id' in created.product))
  const path = created.product.cover.url
  assert.match(path, /^\/api\/images\/order-covers\/[1-9][0-9]*$/)
  assert.equal(path, `/api/images/order-covers/${created.id}`)
  const bytes = await api.mockReadOrderCover(path)
  assert.match(bytes, /^data:image\//)
  const seed = await api.mockGetOrder(1001)
  assert.equal(seed.product.cover.url, '/api/images/order-covers/1001')
  const seedBytes = await api.mockReadOrderCover(seed.product.cover.url)
  assert.match(seedBytes, /^data:image\//)
  api.useAuthStore.getState().setAuth('seller-token', structuredClone(api.lookupProfileForPublic(3001)))
  assert.equal(await api.mockReadOrderCover(seed.product.cover.url), seedBytes)
  api.useAuthStore.getState().setAuth('student-token', user)
  const originalTitle = created.product.title
  product.title = '修改后的商品标题'
  product.images = [{ id: 999, url: 'data:image/png;base64,BBBB' }]
  product.status = 'deleted'
  const reloaded = await api.mockGetOrder(created.id)
  assert.equal(reloaded.product.title, originalTitle)
  assert.equal(await api.mockReadOrderCover(path), bytes)
  const old = await api.mockGetOrder(1002)
  assert.equal(old.product.snapshot_state, 'unavailable')
  assert.equal(old.product.cover, null)
  await assert.rejects(api.mockReadOrderCover('/api/images/order-covers/1002'), (error) => error.code === 9002 && error.status === 404)
  for (const invalid of ['/api/images/order-covers/0', `/api/images/order-covers/0${created.id}`, path + '?x=1', 'data:image/png;base64,AA==']) {
    await assert.rejects(api.mockReadOrderCover(invalid), (error) => error.code === 9002 && error.status === 404)
  }
  assert.equal((await api.mockListOrders({ role: 'bought' })).items.find((item) => item.id === created.id).viewer_role, 'buyer')

  // 普通图三态、业务关联、解绑再绑及同一上传跨资源复用。
  const imageFile = new File(['x'], 'test.png', { type: 'image/png' })
  const image = await api.mockUploadImage(imageFile, 'product')
  assert.equal(api.findMockUpload(image.id).state, 'unused')
  assert.equal(api.mockPreviewUpload(image.id).id, image.id)
  api.setMockUploadStateForTest(image.id, 'unknown')
  assert.throws(() => api.mockPreviewUpload(image.id), (error) => error.code === 9002 && error.status === 404)
  const body = { title: '图片复用测试', description: '测试', price: 12, original_price: null, category_id: 1, condition: 'good', campus_id: 1, image_ids: [image.id] }
  const chatImage = await api.mockUploadImage(imageFile, 'image_message')
  await assert.rejects(api.mockCreateProduct({ ...body, image_ids: [chatImage.id] }), (error) => error.code === 9001)
  await assert.rejects(api.mockCreateProduct({ ...body, image_ids: [image.id, image.id] }), (error) => error.code === 9001)
  const ownProduct = await api.mockCreateProduct(body)
  assert.equal(api.findMockUpload(image.id).state, 'consumed')
  assert.equal(api.mockPreviewUpload(image.id).id, image.id)
  const secondImage = await api.mockUploadImage(imageFile, 'product')
  await api.mockUpdateProduct(ownProduct.id, { ...body, image_ids: [secondImage.id] })
  assert.throws(() => api.mockPreviewUpload(image.id), (error) => error.code === 9002 && error.status === 404)
  await api.mockUpdateProduct(ownProduct.id, { ...body, image_ids: [image.id, secondImage.id] })
  assert.equal(api.mockPreviewUpload(image.id).id, image.id)
  const another = await api.mockCreateProduct({ ...body, title: '图片复用第二商品' })
  assert.equal(another.images[0].id, image.id)
  const otherSchool = structuredClone(api.lookupProfileForPublic(1009))
  api.useAuthStore.getState().setAuth('other-school-token', otherSchool)
  assert.throws(() => api.mockPreviewUpload(image.id), (error) => error.code === 9002 && error.status === 404)
  api.useAuthStore.getState().setAuth('student-token', user)

  const second = api.allMockProducts().find((item) => item.status === 'on_sale' && item.sellerId !== user.id && item.schoolId === user.school.id && item.images.length)
  assert.ok(second)
  const before = api.allMockOrders().length
  const pending = api.mockCreateOrder({ product_id: second.id, expected_price: second.price })
  api.useAuthStore.getState().setAuth('other-token', { ...user, id: 1009 })
  await assert.rejects(pending, (error) => error.code === -1)
  assert.equal(api.allMockOrders().length, before)
  assert.equal(second.status, 'on_sale')
  await assert.rejects(api.mockGetOrder(created.id), (error) => error.code === 9002 && error.status === 404)
  await assert.rejects(api.mockReadOrderCover(path), (error) => error.code === 9002 && error.status === 404)
  api.useAuthStore.getState().setAuth('student-token', user)
  const delayedCover = api.mockReadOrderCover(path)
  api.useAuthStore.getState().setAuth('other-token', { ...user, id: 1009 })
  api.useAuthStore.getState().setAuth('student-token', user)
  await assert.rejects(delayedCover, (error) => error.code === -1)
  api.setMockAuthStatus(user.id, 'unverified')
  await assert.rejects(api.mockReadOrderCover(path), (error) => error.code === 1004 && error.status === 403)
  api.setMockAuthStatus(user.id, 'approved')
  api.useAuthStore.getState().setAuth('student-token', user)
  api.removeMockOrderCoverForTest(created.id)
  await assert.rejects(api.mockReadOrderCover(path), (error) => error.code === 9002 && error.status === 404)
  assert.equal((await api.mockGetOrder(created.id)).product.cover.url, path)
  console.log('订单冲突/确认价/匿名快照、普通图三态/重绑/跨资源、切号与跨校防探测测试通过。')
  console.log('不覆盖真实后端并发/锁异常、浏览器未知结果或代理/Service Worker。')
} finally {
  if (resolvedTemp.startsWith(resolvedRoot + sep + 'b5fe-order-test-')) await rm(resolvedTemp, { recursive: true })
}
