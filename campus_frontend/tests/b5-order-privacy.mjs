// 本测试只验证单进程 mock 与接口消费者的数据边界，不替代真实后端/代理/浏览器验收。
// 不安装依赖：node tests/b5-order-privacy.mjs
import assert from 'node:assert/strict'
import { mkdtemp, readFile, realpath, rm, symlink, writeFile } from 'node:fs/promises'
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
    `export { setMockAuthStatus, setMockAccountStatus, lookupProfileForPublic, reviewsByUser, MOCK_ACCOUNTS, MOCK_SELLERS } from ${JSON.stringify(join(root, 'src/api/mock/users.ts'))}`,
    `export { useAuthStore } from ${JSON.stringify(join(root, 'src/stores/authStore.ts'))}`,
  ].join('\n'))
  await writeFile(join(temp, 'package.json'), '{"type":"module"}\n')
  await symlink(join(root, 'node_modules'), join(temp, 'node_modules'))
  await build({ configFile: false, root, logLevel: 'silent', publicDir: false,
    // 仅构建期变异 sold 前序，不修改源码。
    plugins: process.env.B5_MUTATE_SOLD === '1' ? [{ name: 'sold-precedence-mutant', enforce: 'pre', transform(code, id) {
      if (id === join(root, 'src/api/mock/orders.ts')) {
        const original = "if (product.status === 'sold') {"
        assert.ok(code.includes(original))
        return code.replace(original, "if (false && product.status === 'sold') {")
      }
    } }] : [],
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

  // 仅单进程 mock：不是真实 HTTP 或数据库；快照覆盖可观察的订单、商品、评价及信誉底值。
  const reviewSnapshot = () => JSON.stringify({ orders: api.allMockOrders(), products: api.allMockProducts(),
    reviews: [...api.reviewsByUser], accounts: api.MOCK_ACCOUNTS, sellers: api.MOCK_SELLERS })
  const envelope = (e) => ({ status: e.status, code: e.code, message: e.message, data: e.data })
  const checkBodyError = (e) => {
    assert.deepEqual({ status: e.status, code: e.code, message: e.message },
      { status: 422, code: 9001, message: '参数校验失败' })
    assert.ok(e.data && typeof e.data === 'object' && !Array.isArray(e.data))
    assert.deepEqual(Object.keys(e.data), ['fields'])
    assert.ok(e.data.fields && typeof e.data.fields === 'object' && !Array.isArray(e.data.fields))
    assert.deepEqual(Object.keys(e.data.fields), ['body'])
    assert.equal(typeof e.data.fields.body, 'string')
    assert.ok(e.data.fields.body.length > 0) // 未冻结逐字文案
    return true
  }
  for (const body of [undefined, null, [], [5], 0, 5, 'x', true]) {
    const before = reviewSnapshot()
    await assert.rejects(api.mockReviewOrder(1003, body), checkBodyError)
    assert.equal(reviewSnapshot(), before)
  }
  const beforeReviewErrors = reviewSnapshot()
  api.useAuthStore.getState().clearAuth()
  await assert.rejects(api.mockReviewOrder(1003, null), (e) => {
    assert.deepEqual(envelope(e), { status: undefined, code: 1001, message: '令牌缺失或无效', data: null }); return true
  })
  api.useAuthStore.getState().setAuth('student-token', user)
  const missingOrder = { status: 404, code: 9002, message: '订单不存在', data: null }
  const orderConflict = { status: 409, code: 9003, message: '订单当前不可操作，请稍后刷新重试', data: null }
  for (const [id, body, expected] of [
    [999999999, null, missingOrder], [1008, null, missingOrder], [1001, null, orderConflict],
    [1004, { rating: 5 }, orderConflict], [1005, { rating: 5 }, { status: 409, code: 4001, message: '评价期已过', data: null }],
  ]) await assert.rejects(api.mockReviewOrder(id, body), (e) => { assert.deepEqual(envelope(e), expected); return true })
  // 已评价和超窗检查仍在字段检查之后。
  for (const id of [1004, 1005]) await assert.rejects(api.mockReviewOrder(id, null), checkBodyError)
  await assert.rejects(api.mockReviewOrder(1003, {}), (e) => {
    assert.deepEqual(envelope(e), { status: 422, code: 9001, message: '参数校验失败', data: { fields: { rating: '评分须为 1–5 的整数' } } }); return true
  })
  assert.equal(reviewSnapshot(), beforeReviewErrors)
  api.setMockAuthStatus(3003, 'unverified')
  const beforeIneligible = reviewSnapshot()
  await assert.rejects(api.mockReviewOrder(1003, null), (e) => { assert.deepEqual(envelope(e), orderConflict); return true })
  assert.equal(reviewSnapshot(), beforeIneligible)
  api.setMockAuthStatus(3003, 'approved')
  // 合法对象可以正常评价；放在隔离种子订单，不改变 content:null 既有语义。
  const reviewed = await api.mockReviewOrder(1003, { rating: 5, content: '测试评价' })
  assert.equal(reviewed.rating, 5)
  assert.equal(reviewed.content, '测试评价')
  assert.equal(api.allMockOrders().find((order) => order.id === 1003).review.content, '测试评价')

  const product = api.allMockProducts().find((item) => item.status === 'on_sale' && item.sellerId !== user.id && item.schoolId === user.school.id && item.images.length)
  assert.ok(product)
  // 完整 body 的 JSON 边界与前序错误；body/ID 字段文案未逐字冻结，仅断言必要形状。
  // 仅能观察导出的商品/订单/上传状态，不声称覆盖私有封面 map、事件或文件系统。
  const fieldError = (field, value) => ({ status: 422, code: 9001, message: '参数校验失败', data: { fields: { [field]: value } } })
  const bodyError = { field: 'body' }
  const idError = { field: 'product_id' }
  const priceError = fieldError('expected_price', '请提供有效的确认价格')
  const cases = [
    ['undefined body', undefined, bodyError], ['null body', null, bodyError],
    ['array body', [], bodyError], ['string body', 'x', bodyError],
    ['unserializable body', { x: 1n }, bodyError],
    ['missing id', { expected_price: 1 }, idError],
    ...[undefined, null, NaN, Infinity, -Infinity, '1', true, [], {}].map((id, i) => [`invalid id ${i}`, { product_id: id }, idError]),
    ['missing product + missing price', { product_id: 999999999 }, { status: 404, code: 9002, message: '商品不存在', data: null }],
    ...[0, -1].flatMap((id) => [
      [`nonexistent integer id ${id}`, { product_id: id }, { status: 404, code: 9002, message: '商品不存在', data: null }],
      [`nonexistent integer id ${id} with price`, { product_id: id, expected_price: 12 }, { status: 404, code: 9002, message: '商品不存在', data: null }],
    ]),
    ['JSON toJSON overrides valid input', { product_id: product.id, expected_price: product.price, toJSON() { return { product_id: 999999999 } } }, { status: 404, code: 9002, message: '商品不存在', data: null }],
    ...[undefined, null, NaN, Infinity, -Infinity, '1', true, [], {}, 0, -1, 100000, 1.001].map((price, i) => [`invalid price ${i}`, { product_id: product.id, expected_price: price }, priceError]),
    ['price changed', { product_id: product.id, expected_price: product.price + 1 }, { status: 409, code: 9003, message: '商品价格已变化，请刷新后重新确认', data: null }],
  ]
  const own = api.allMockProducts().find((p) => p.status === 'on_sale' && p.sellerId === user.id && p.schoolId === user.school.id)
  const locked = api.allMockProducts().find((p) => p.status === 'trading' && p.schoolId === user.school.id)
  assert.ok(own && locked)
  cases.push(['own product + missing price', { product_id: own.id }, { status: 409, code: 9003, message: '不能购买自己发布的商品', data: null }])
  cases.push(['locked + missing price', { product_id: locked.id }, { status: 409, code: 3001, message: '商品已被锁定，请稍后重试', data: null }])
  const sold = api.allMockProducts().find((p) => p.status === 'sold' && p.schoolId === user.school.id)
  const offSale = api.allMockProducts().find((p) => p.status === 'off_sale' && p.schoolId === user.school.id)
  assert.ok(sold && offSale)
  // 基于已有商品复制一个异校 fixture，确保先于缺价而非因资源不存在得到 404。
  const foreign = { ...structuredClone(product), id: 999999998, schoolId: user.school.id + 1 }
  api.allMockProducts().push(foreign)
  cases.push(['foreign + missing price', { product_id: foreign.id }, { status: 404, code: 9002, message: '商品不存在', data: null }])
  cases.push(['sold + missing price', { product_id: sold.id }, { status: 409, code: 3001, message: '商品已售出，无法下单', data: null }])
  cases.push(['off_sale + missing price', { product_id: offSale.id }, { status: 409, code: 3001, message: '商品已下架，无法下单', data: null }])
  const fixtureUpload = await api.mockUploadImage(new File(['x'], 'order-state.png', { type: 'image/png' }), 'product')
  const snapshot = () => JSON.stringify({ products: api.allMockProducts(), orders: api.allMockOrders(), upload: api.findMockUpload(fixtureUpload.id) })
  const failures = []
  for (const [label, body, expected] of cases) {
    const beforeState = snapshot()
    try {
      let error
      try { await api.mockCreateOrder(body) } catch (caught) { error = caught }
      assert.ok(error, `${label}: expected rejection`)
      if (expected === bodyError || expected === idError) {
        assert.deepEqual({ status: error.status, code: error.code, message: error.message },
          { status: 422, code: 9001, message: '参数校验失败' }, label)
        assert.ok(error.data && typeof error.data === 'object' && !Array.isArray(error.data), label)
        assert.ok(error.data.fields && typeof error.data.fields === 'object' && !Array.isArray(error.data.fields), label)
        assert.equal(typeof error.data.fields[expected.field], 'string', label)
        assert.ok(error.data.fields[expected.field].length > 0, label)
      } else {
        assert.deepEqual({ status: error.status, code: error.code, message: error.message, data: error.data }, expected, label)
      }
    } catch (error) { failures.push(`${label}: ${error.message}`) }
    try { assert.ok(snapshot() === beforeState, `${label}: state changed`) }
    catch (error) { failures.push(error.message) }
  }
  // 收集失败直到文件末尾，继续执行成功快照及既有回归。
  const count = api.allMockOrders().length
  for (const expected_price of [undefined, null, NaN, Infinity, -1, 0, 100000, 1.234]) {
    await assert.rejects(api.mockCreateOrder({ product_id: product.id, expected_price }), (error) => error.code === 9001 && error.status === 422)
  }
  assert.equal(api.allMockOrders().length, count)
  assert.equal(product.status, 'on_sale')
  await assert.rejects(api.mockCreateOrder({ product_id: product.id, expected_price: product.price + 1 }),
    (error) => error.code === 9003 && error.status === 409 && error.message === '商品价格已变化，请刷新后重新确认')
  assert.equal(product.status, 'on_sale')

  const version = { amount: product.price, title: product.title, condition: product.condition, cover: product.images[0].url }
  const created = await api.mockCreateOrder({ product_id: product.id, expected_price: version.amount })
  assert.equal(created.amount, version.amount)
  assert.equal(created.product.title, version.title)
  assert.equal(created.product.condition, version.condition)
  assert.equal(await api.mockReadOrderCover(created.product.cover.url), version.cover)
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
  api.useAuthStore.getState().setAuth('admin-token', { ...user, id: 987654, role: 'admin' })
  await assert.rejects(api.mockReadOrderCover(path), (error) => error.code === 9002 && error.status === 404)
  api.useAuthStore.getState().setAuth('student-ban-token', user)
  api.setMockAccountStatus(user.id, 'banned')
  await assert.rejects(api.mockReadOrderCover(path), (error) => error.code === 2006 && error.status === 403)
  api.setMockAccountStatus(user.id, 'active')
  api.useAuthStore.getState().setAuth('student-logout-token', user)
  const beforeLogout = api.mockReadOrderCover(path)
  api.useAuthStore.getState().clearAuth()
  await assert.rejects(beforeLogout, (error) => error.code === -1)
  await assert.rejects(api.mockReadOrderCover(path), (error) => error.code === 1001)
  api.useAuthStore.getState().setAuth('student-token', user)
  api.removeMockOrderCoverForTest(created.id)
  await assert.rejects(api.mockReadOrderCover(path), (error) => error.code === 9002 && error.status === 404)
  assert.equal((await api.mockGetOrder(created.id)).product.cover.url, path)
  // 受控 hook 调度：分别延迟 effect 与图片响应，验证旧结果不可复活。
  const hookEntry = join(temp, 'cover-hook.ts')
  await writeFile(hookEntry, `export { useOrderCover } from ${JSON.stringify(join(root, 'src/api/orders.ts'))}; export { begin, flush } from 'cover-test-react'`)
  const virtual = {
    react: `let cursor=0, slots=[], pending=[];
      export function begin(){ cursor=0 }
      export function flush(){ const work=pending; pending=[]; for(const fn of work) fn() }
      export function useState(initial){ const i=cursor++; if(!(i in slots)) slots[i]=initial; return [slots[i], value=>{ slots[i]=value }] }
      const same=(a,b)=>a && a.length===b.length && a.every((x,i)=>Object.is(x,b[i]));
      export function useMemo(fn,deps){ const i=cursor++; if(!slots[i] || !same(slots[i].deps,deps)) slots[i]={deps,value:fn()}; return slots[i].value }
      export function useEffect(fn,deps){ const i=cursor++; const old=slots[i]; if(!old || !same(old.deps,deps)){ const next={deps,cleanup:null}; slots[i]=next; pending.push(()=>{ old?.cleanup?.(); next.cleanup=fn() }) } }`,
    auth: `export const useAuthStore = selector => selector(globalThis.__coverState); useAuthStore.getState=()=>globalThis.__coverState;`,
    config: `export const USE_MOCK=true;`,
    http: `export const http={};`,
    orders: `export const mockReadOrderCover=path=>new Promise((resolve,reject)=>globalThis.__coverRequests.push({path,resolve,reject}));
      export const mockCancelOrder=()=>{}, mockCompleteOrder=()=>{}, mockCreateOrder=()=>{}, mockGetOrder=()=>{}, mockListOrders=()=>{}, mockPayIntent=()=>{}, mockPayStatus=()=>{}, mockReviewOrder=()=>{};`,
  }
  const ids = { react: 'react', '../stores/authStore': 'auth', './config': 'config', './http': 'http', './mock/orders': 'orders' }
  await build({ configFile: false, root, logLevel: 'silent', publicDir: false,
    plugins: [{ name: 'cover-hook-test-doubles', enforce: 'pre', resolveId(source, importer) {
      if (importer?.includes('/src/api/orders.ts') && ids[source]) return `\0cover-${ids[source]}`
      if (source === 'cover-test-react') return '\0cover-react'
    }, load(id) { if (id.startsWith('\0cover-')) return virtual[id.slice(7)] } }],
    build: { ssr: hookEntry, outDir: join(temp, 'hook'), emptyOutDir: false },
  })
  const hook = await import(pathToFileURL(join(temp, 'hook/cover-hook.js')).href)
  const runner = hook
  globalThis.__coverRequests = []
  globalThis.__coverState = { token: 'A', identityVersion: 1, user }
  const renderCover = (p = path) => { runner.begin(); return hook.useOrderCover(created.id, p) }
  assert.deepEqual(renderCover(), { status: 'loading' }); runner.flush()
  assert.deepEqual(renderCover(), { status: 'loading' })
  globalThis.__coverRequests[0].resolve('data:image/png;base64,AAAA'); await Promise.resolve(); await Promise.resolve()
  assert.deepEqual(renderCover(), { status: 'ready', url: 'data:image/png;base64,AAAA' })
  globalThis.__coverState = { token: 'B', identityVersion: 2, user: { ...user, id: 1009 } }
  assert.deepEqual(renderCover(), { status: 'loading' }); runner.flush()
  const stale = globalThis.__coverRequests[1]
  globalThis.__coverState = { token: 'A', identityVersion: 3, user }
  assert.deepEqual(renderCover(), { status: 'loading' }); runner.flush()
  stale.resolve('data:image/png;base64,BBBB'); await Promise.resolve(); await Promise.resolve()
  assert.deepEqual(renderCover(), { status: 'loading' })
  globalThis.__coverRequests[2].reject(new Error('missing')); await Promise.resolve(); await Promise.resolve()
  assert.deepEqual(renderCover(), { status: 'unavailable' })
  globalThis.__coverState = { ...globalThis.__coverState, user: { ...user, auth_status: 'unverified' } }
  assert.deepEqual(renderCover(), { status: 'unavailable' }); runner.flush()
  globalThis.__coverState = { ...globalThis.__coverState, user: { ...user } }
  assert.deepEqual(renderCover(), { status: 'loading' }); runner.flush()
  assert.deepEqual(renderCover('/api/images/order-covers/1001'), { status: 'unavailable' }); runner.flush()
  globalThis.__coverRequests[3].resolve('data:image/png;base64,DDDD'); await Promise.resolve(); await Promise.resolve()
  assert.deepEqual(renderCover('/api/images/order-covers/1001'), { status: 'unavailable' })
  assert.deepEqual(renderCover(), { status: 'loading' }); runner.flush()
  globalThis.__coverRequests[4].resolve('data:image/png;base64,CCCC'); await Promise.resolve(); await Promise.resolve()
  assert.deepEqual(renderCover(), { status: 'ready', url: 'data:image/png;base64,CCCC' })
  globalThis.__coverState = { token: 'new-A', identityVersion: 4, user }
  assert.deepEqual(renderCover(), { status: 'loading' }); runner.flush()
  globalThis.__coverState = { token: null, identityVersion: 5, user: null }
  assert.deepEqual(renderCover(), { status: 'unavailable' }); runner.flush()
  globalThis.__coverRequests[5].resolve('data:image/png;base64,EEEE'); await Promise.resolve(); await Promise.resolve()
  assert.deepEqual(renderCover(), { status: 'unavailable' })
  // 静态核对两个消费者分支；不是浏览器渲染或图片加载事件测试。
  for (const page of ['OrderListPage.tsx', 'OrderDetailPage.tsx']) {
    const source = await readFile(join(root, 'src/pages/order', page), 'utf8')
    assert.match(source, /cover\.status === 'loading'[\s\S]*?封面加载中…[\s\S]*?cover\.status === 'ready'[\s\S]*?cover\.url[\s\S]*?历史封面不可用/)
    assert.match(source, /onError=\{\(\) => setCoverFailed\(true\)\}/)
  }
  // 链接名称来自可见子孙文本，避免 aria-label 隐藏角色及快照状态；装饰图不重复标题。
  const listSource = await readFile(join(root, 'src/pages/order/OrderListPage.tsx'), 'utf8')
  const card = listSource.slice(listSource.indexOf('function OrderCard('))
  assert.match(card, /<Link[\s\S]*?<\/Link>/)
  assert.doesNotMatch(card, /aria-label(?:ledby)?=/)
  assert.match(card, /<img[\s\S]*?alt=""/)
  assert.match(card, /历史封面不可用/)
  assert.match(card, /历史快照不可用/)
  assert.match(card, /本人角色：\{order\.viewer_role === 'buyer' \? '买家' : '卖家'\}/)
  // 同一 hook 的真实模式返回服务端路径，不触发 mock 桥或开放无效路径。
  globalThis.__coverState = { token: 'A', identityVersion: 6, user }
  virtual.config = 'export const USE_MOCK=false;'
  await build({ configFile: false, root, logLevel: 'silent', publicDir: false,
    plugins: [{ name: 'cover-real-test-doubles', enforce: 'pre', resolveId(source, importer) {
      if (importer?.includes('/src/api/orders.ts') && ids[source]) return `\0cover-${ids[source]}`
      if (source === 'cover-test-react') return '\0cover-react'
    }, load(id) { if (id.startsWith('\0cover-')) return virtual[id.slice(7)] } }],
    build: { ssr: hookEntry, outDir: join(temp, 'real-hook'), emptyOutDir: false },
  })
  const realHook = await import(pathToFileURL(join(temp, 'real-hook/cover-hook.js')).href)
  const countBeforeReal = globalThis.__coverRequests.length
  realHook.begin(); assert.deepEqual(realHook.useOrderCover(created.id, path), { status: 'ready', url: path }); realHook.flush()
  realHook.begin(); assert.deepEqual(realHook.useOrderCover(created.id, '/api/images/order-covers/1001'), { status: 'unavailable' }); realHook.flush()
  assert.equal(globalThis.__coverRequests.length, countBeforeReal)
  delete globalThis.__coverState; delete globalThis.__coverRequests
  console.log('订单其余检查完成；下面报告汇总的请求校验失败。')
  assert.deepEqual(failures, [], '订单 body/价格/前序校验及零写入')
  console.log('订单冲突/确认价/匿名快照、普通图三态/重绑/跨资源、切号与跨校防探测测试通过。')
  console.log('不覆盖真实后端并发/锁异常、浏览器未知结果或代理/Service Worker。')
} finally {
  if (resolvedTemp.startsWith(resolvedRoot + sep + 'b5fe-order-test-')) await rm(resolvedTemp, { recursive: true })
}
