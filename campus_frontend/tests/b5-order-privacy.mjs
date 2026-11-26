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
    `export { allMockProducts, mockCreateProduct, mockUpdateProduct, tradingBuyerOf, favoritesOfUser, setTradingBuyer } from ${JSON.stringify(join(root, 'src/api/mock/products.ts'))}`,
    `export { mockUploadImage, mockPreviewUpload, setMockUploadStateForTest, findMockUpload } from ${JSON.stringify(join(root, 'src/api/mock/uploads.ts'))}`,
    `export { setMockAuthStatus, setMockAccountStatus, blocklistMockCurrentToken, lookupProfileForPublic, reviewsByUser, MOCK_ACCOUNTS, MOCK_SELLERS } from ${JSON.stringify(join(root, 'src/api/mock/users.ts'))}`,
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
    assert.deepEqual(envelope(e), { status: 401, code: 1001, message: '未登录或令牌无效，请重新登录', data: null }); return true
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

  // ---- 资源前序组合负例矩阵 + 全关联状态零写（R8 E 节第 3 组的 Node 可补余项） ----
  // 契约 0.6.0 POST /orders 校验链（openapi /orders post description）：认证/准入 →
  // body/product_id 类型 → 资源（不存在/deleted/异校 404/9002）→ 非 on_sale 409/3001
  // → 自购 409/9003，均先于字段错误；随后字段 422/9001 → 变价 409/9003。验收
  // 05-管理界面 §确认价格与 fresh 状态机：确认价须取 fresh 权威响应的 price 数值，
  // mock 无 fresh 参数，本矩阵以商品现价动态代入该确认值；1.000/1.23e0 等合法
  // Decimal 形态在 Node number 输入面经 JSON 往返只能按舍入值断言（raw token
  // 不可观测，非整数分拒绝是真实后端口径，见 1.0000000000000001 用例注释）。
  // 每个负例断言完整 ErrorEnvelope（status/code/message/data）与全关联零写。
  const wideSnapshot = () => JSON.stringify({
    products: api.allMockProducts(),
    orders: api.allMockOrders(),
    reviews: [...api.reviewsByUser],
    accounts: api.MOCK_ACCOUNTS,
    sellers: api.MOCK_SELLERS,
    // 库存类关联态：trading 买方映射与收藏记录是商品对象外的独立存储，单独投影；
    // 上传 fixture 态一并采集（负例不得触碰任何共享存储）。
    tradingBuyers: api.allMockProducts().map((p) => `${p.id}=${api.tradingBuyerOf(p.id)}`),
    favorites: [...api.favoritesOfUser(user.id)],
    upload: api.findMockUpload(fixtureUpload.id),
  })

  // 商品定位素材：现价避开 1 / 1.23 / 0.01，保证「合法 Decimal 形态但非现价」
  // 落在变价 9003 而非意外与确认值相等（池内种子价格均 ≥ 5，防御性过滤）。
  const myProduct = api.allMockProducts().find((p) => p.status === 'on_sale' &&
    p.sellerId !== user.id && p.schoolId === user.school.id && p.images.length && ![1, 1.23, 0.01].includes(p.price))
  assert.ok(myProduct, '矩阵需要一件他人本校在售商品')
  const ownTrading = api.allMockProducts().find((p) => p.status === 'trading' && p.sellerId === user.id)
  assert.ok(ownTrading, '矩阵需要一件本人 trading 商品（非在售先于自购的素材）')
  // 自购素材映射基线重置：既有 cases 的自购负例在偷写变异场景下会先行写入 own.id 的
  // trading 映射，污染矩阵快照基线；重置为零并健全性断言，保证矩阵零写对比从干净
  // 基线出发（正常实现该值恒 null：on_sale 商品无种子映射，负例不得建立映射）。
  api.setTradingBuyer(own.id, null)
  assert.equal(api.tradingBuyerOf(own.id), null, '自购素材 trading 映射基线应可重置为 null')

  // 会话与准入前序组：认证/准入先于 body 解析与一切资源/字段检查（契约 401/1001·1003、
  // 403/1004·2006、409/9003 管理员文案）；handleTokenInvalid/handleBannedUser 与
  // certification 探测的引导副作用在既有用例已验证为引导登录，不计入业务零写快照。
  const legalBody = () => ({ product_id: myProduct.id, expected_price: myProduct.price })
  const adminUser = { ...user, id: 987654, role: 'admin' }
  const sessionMatrix = [
    ['未登录 + 全非法 body（认证先于一切字段/资源检查）', 'anon', { product_id: 'x' },
      { status: 401, code: 1001, message: '未登录或令牌无效，请重新登录', data: null }],
    ['未登录 + 完全合法 body（认证先于资源/字段校验且零写）', 'anon', legalBody(),
      { status: 401, code: 1001, message: '未登录或令牌无效，请重新登录', data: null }],
    ['令牌入黑名单 + 合法 body', 'blocked', legalBody(),
      { status: 401, code: 1003, message: '登录已注销，请重新登录', data: null }],
    ['管理员 + 全非法 body（准入先于字段校验）', 'admin', { product_id: 'x' },
      { status: 409, code: 9003, message: '管理员无交易能力，不能下单', data: null }],
    ['管理员 + 合法 body', 'admin', legalBody(),
      { status: 409, code: 9003, message: '管理员无交易能力，不能下单', data: null }],
    ['未认证学生 + 合法 body', 'unverified', legalBody(),
      { status: 403, code: 1004, message: '请先完成校园认证', data: null }],
    ['封禁账号 + 合法 body', 'banned', legalBody(),
      { status: 403, code: 2006, message: '账号已被封禁', data: null }],
  ]
  for (const [label, session, body, expected] of sessionMatrix) {
    try {
      // 造场动作先于快照窗口：状态切换本身写入账号仓库（setMockAuthStatus 联动重算
      // display_name、setMockAccountStatus 写 status），零写窗口只覆盖校验链调用。
      if (session === 'anon') api.useAuthStore.getState().clearAuth()
      if (session === 'blocked') {
        api.useAuthStore.getState().setAuth('block-me-token', user)
        api.blocklistMockCurrentToken()
      }
      if (session === 'admin') api.useAuthStore.getState().setAuth('admin-matrix-token', adminUser)
      if (session === 'unverified') {
        api.useAuthStore.getState().setAuth('student-token', user)
        api.setMockAuthStatus(user.id, 'unverified')
      }
      if (session === 'banned') {
        api.useAuthStore.getState().setAuth('student-token', user)
        api.setMockAccountStatus(user.id, 'banned')
      }
      const before = wideSnapshot()
      let error
      try { await api.mockCreateOrder(body) } catch (caught) { error = caught }
      assert.ok(error, `${label}: expected rejection`)
      assert.deepEqual({ status: error.status, code: error.code, message: error.message, data: error.data }, expected, label)
      assert.ok(wideSnapshot() === before, `${label}: 零写入被违反`)
    } catch (error) { failures.push(`${label}: ${error.message}`) }
    finally {
      // 无条件恢复基线会话；进黑名单的令牌此后不再复用
      api.setMockAuthStatus(user.id, 'approved')
      api.setMockAccountStatus(user.id, 'active')
      api.useAuthStore.getState().setAuth('student-token', user)
    }
  }

  const product404 = { status: 404, code: 9002, message: '商品不存在', data: null }
  const ownError = { status: 409, code: 9003, message: '不能购买自己发布的商品', data: null }
  const priceChanged = { status: 409, code: 9003, message: '商品价格已变化，请刷新后重新确认', data: null }
  const lockedError = { status: 409, code: 3001, message: '商品已被锁定，请稍后重试', data: null }
  const soldError = { status: 409, code: 3001, message: '商品已售出，无法下单', data: null }
  const offSaleError = { status: 409, code: 3001, message: '商品已下架，无法下单', data: null }
  const priceField = { status: 422, code: 9001, message: '参数校验失败',
    data: { fields: { expected_price: '请提供有效的确认价格' } } }
  // 前序组合矩阵：expected 为字符串标记时仅断言 9001 + fields 单键形状
  //（product_id / deal_place / buyer_remark 文案契约未逐字冻结，expected_price 文案逐字）。
  const orderMatrix = [
    // product_id 类型分岔：非整数 → 422 字段；合法整数不存在 → 404/9002
    ['非整数 id（同值字符串）+ 合法价', { product_id: String(myProduct.id), expected_price: myProduct.price }, 'idField'],
    ['非整数 id（1.5）+ 合法价', { product_id: 1.5, expected_price: myProduct.price }, 'idField'],
    ['合法整数不存在 + 缺确认价（资源 404/9002 先于字段 422）', { product_id: 999999997 }, product404],
    ['合法整数不存在 + 确认价类型错误（仍先于字段校验）', { product_id: 999999997, expected_price: 'x' }, product404],
    ['deleted 商品 + 确认价错误数值', { product_id: product.id, expected_price: 1 }, product404],
    ['异校商品 + 确认价错误数值', { product_id: foreign.id, expected_price: 1 }, product404],
    ['异校商品 + 确认价等于其现价（异校先于变价比对）', { product_id: foreign.id, expected_price: foreign.price }, product404],
    ['他人 trading + 确认价类型错误（状态先于字段 422）', { product_id: locked.id, expected_price: 'x' }, lockedError],
    ['他人 sold + 确认价等于现价（状态先于变价比对）', { product_id: sold.id, expected_price: sold.price }, soldError],
    ['他人 off_sale + 确认价 null', { product_id: offSale.id, expected_price: null }, offSaleError],
    ['本人 trading + 缺确认价（非在售先于自购）', { product_id: ownTrading.id }, lockedError],
    ['自购 on_sale + 确认价等于现价（自购先于变价比对）', { product_id: own.id, expected_price: own.price }, ownError],
    ['自购 on_sale + 确认价类型错误（自购先于字段 422）', { product_id: own.id, expected_price: true }, ownError],
    ['自购 on_sale + 确认价 null（自购先于字段 422）', { product_id: own.id, expected_price: null }, ownError],
    // 合法商品（on_sale/他人/本校）× 确认价形态与字段组合
    ['合法商品 + 1.000（合法整数分形态，非现价 → 变价）', { product_id: myProduct.id, expected_price: 1.000 }, priceChanged],
    ['合法商品 + 1.23e0（指数形态合法，非现价 → 变价）', { product_id: myProduct.id, expected_price: 1.23e0 }, priceChanged],
    // mock 表达力边界（未判定为契约缺陷）：契约按原始 JSON token 应拒绝
    // 1.0000000000000001（非整数分 422），mock 的 OrderCreateInput 输入面是
    // number，JSON 往返已舍入为 1，Node 口径无法观测 raw token，只能按实际
    // 行为断言变价 9003；非整数分拒绝是真实后端权威口径，浏览器/联调移交。
    ['合法商品 + 1.0000000000000001（JSON 往返舍入为 1 → 变价）', { product_id: myProduct.id, expected_price: 1.0000000000000001 }, priceChanged],
    ['合法商品 + 0.0100000000000000001（舍入 0.01，合法非现价 → 变价）', { product_id: myProduct.id, expected_price: 0.0100000000000000001 }, priceChanged],
    ['合法商品 + NaN（JSON 序列化为 null）', { product_id: myProduct.id, expected_price: NaN }, priceField],
    ['合法商品 + 数字字符串', { product_id: myProduct.id, expected_price: String(myProduct.price) }, priceField],
    ['合法商品 + false', { product_id: myProduct.id, expected_price: false }, priceField],
    ['合法商品 + 正确价 + deal_place 51 码点', { product_id: myProduct.id, expected_price: myProduct.price, deal_place: '东'.repeat(51) }, 'placeField'],
    ['合法商品 + 正确价 + buyer_remark 201 码点', { product_id: myProduct.id, expected_price: myProduct.price, buyer_remark: '言'.repeat(201) }, 'remarkField'],
    ['合法商品 + 正确价 + deal_place 非字符串', { product_id: myProduct.id, expected_price: myProduct.price, deal_place: 7 }, 'placeField'],
  ]
  for (const [label, body, expected] of orderMatrix) {
    const before = wideSnapshot()
    try {
      let error
      try { await api.mockCreateOrder(body) } catch (caught) { error = caught }
      assert.ok(error, `${label}: expected rejection`)
      if (typeof expected === 'string') {
        assert.deepEqual({ status: error.status, code: error.code, message: error.message },
          { status: 422, code: 9001, message: '参数校验失败' }, label)
        assert.ok(error.data && typeof error.data === 'object' && !Array.isArray(error.data), label)
        assert.deepEqual(Object.keys(error.data), ['fields'], label)
        const [field] = Object.keys(error.data.fields)
        assert.equal(typeof error.data.fields[field], 'string', label)
        assert.ok(error.data.fields[field].length > 0, label)
        if (expected === priceField) assert.equal(error.data.fields[field], '请提供有效的确认价格', label)
      } else {
        assert.deepEqual({ status: error.status, code: error.code, message: error.message, data: error.data }, expected, label)
      }
    } catch (error) { failures.push(`${label}: ${error.message}`) }
    try { assert.ok(wideSnapshot() === before, `${label}: 零写入被违反`) }
    catch (error) { failures.push(`${label}: ${error.message}`) }
  }

  // 评价入口前序组合：状态/防探测先于字段与一单一评检查，负例零写。
  const reviewMatrix = [
    ['取消单 + 合法评价 body（状态先序零写）', 1006, { rating: 5, content: '前序组合测试' }, orderConflict],
    ['关闭单 + 合法评价 body', 1007, { rating: 3 }, orderConflict],
    ['pending 单 + 非法 rating（状态先于字段 422）', 1001, { rating: 'x' }, orderConflict],
    ['卖家视角订单 + 合法 body（防探测先于 body 校验）', 1008, { rating: 4 }, missingOrder],
  ]
  for (const [label, id, body, expected] of reviewMatrix) {
    const before = wideSnapshot()
    try {
      await assert.rejects(api.mockReviewOrder(id, body), (e) => { assert.deepEqual(envelope(e), expected, label); return true }, label)
      assert.ok(wideSnapshot() === before, `${label}: 零写入被违反`)
    } catch (error) { failures.push(`${label}: ${error.message}`) }
  }
  // 主体矩阵断言先于变异探测段：磁盘级变异（自检时在隔离副本改 src）下，
  // 翻红位置直接落在本断言（failures 含具体用例 label），不被探测段交互遮蔽。
  assert.deepEqual(failures, [], '资源前序组合矩阵 envelope/零写（含会话、评价入口）')
  console.log('资源前序组合负例矩阵、全关联零写断言通过。')

  // ---- 变异负控：构建期 transform 改隔离副本（磁盘 src 零改动，即零还原动作） ----
  // ①前序对调：字段校验挪到资源检查之前 → 期望 404/9002 的组合用例必须翻红；
  // ②偷写：自购负例分支写入 trading 买方映射 → 零写快照必须翻红。
  const mutantEntry = join(temp, 'mutant-entry.ts')
  await writeFile(mutantEntry, [
    `export { mockCreateOrder } from ${JSON.stringify(join(root, 'src/api/mock/orders.ts'))}`,
    `export { allMockProducts, tradingBuyerOf } from ${JSON.stringify(join(root, 'src/api/mock/products.ts'))}`,
    `export { useAuthStore } from ${JSON.stringify(join(root, 'src/stores/authStore.ts'))}`,
  ].join('\n'))
  const mutantPlugin = (kind) => ({ name: `order-mutant-${kind}`, enforce: 'pre', transform(code, id) {
    if (id !== join(root, 'src/api/mock/orders.ts')) return null
    if (kind === 'precedence') {
      const call = 'validateOrderInput(body)'
      const anchor = 'const product = findProduct(body.product_id)'
      assert.ok(code.includes(call) && code.includes(anchor), '变异①锚点缺失')
      return code.replace(call, 'void 0').replace(anchor, `${call}\n    ${anchor}`)
    }
    const anchor = 'if (product.sellerId === user.id) {'
    assert.ok(code.includes(anchor), '变异②锚点缺失')
    return code.replace(anchor, `${anchor} setTradingBuyer(product.id, user.id);`)
  } })
  const buildMutant = async (kind, outDir) => {
    await build({ configFile: false, root, logLevel: 'silent', publicDir: false,
      plugins: [mutantPlugin(kind)], define: { 'import.meta.env.VITE_USE_MOCK': JSON.stringify('true') },
      build: { ssr: mutantEntry, outDir, emptyOutDir: false } })
    return import(pathToFileURL(join(outDir, 'mutant-entry.js')).href)
  }
  // 变异①翻红论证：矩阵「合法整数不存在 + 缺确认价」期望 404/9002；字段校验前移后
  // 同一调用返回 422/9001 expected_price → 该矩阵用例的 envelope 断言必翻红。
  const precedenceApi = await buildMutant('precedence', join(temp, 'mutant-precedence'))
  precedenceApi.useAuthStore.getState().setAuth('mutant-token', user)
  const precedenceError = await precedenceApi.mockCreateOrder({ product_id: 999999997 }).then(() => null, (e) => e)
  assert.ok(precedenceError, '变异①应仍拒绝下单')
  assert.deepEqual({ status: precedenceError.status, code: precedenceError.code, message: precedenceError.message },
    { status: 422, code: 9001, message: '参数校验失败' }, '变异①字段校验已前移（正常口径为 404/9002）')
  assert.deepEqual(precedenceError.data, { fields: { expected_price: '请提供有效的确认价格' } },
    '变异①422 应落在 expected_price（矩阵期望 9002 的用例在此变异下翻红）')
  // 变异②翻红论证：零写快照含 tradingBuyers 投影；自购分支偷写后同形快照必变化，
  // 正常实现（同一矩阵刚跑过）该投影保持不变。
  const writeApi = await buildMutant('negative-write', join(temp, 'mutant-write'))
  writeApi.useAuthStore.getState().setAuth('mutant-token', user)
  const ownMutant = writeApi.allMockProducts().find((p) => p.status === 'on_sale' && p.sellerId === user.id)
  assert.ok(ownMutant, '变异②自购 fixture 缺失')
  const mutantSnapshot = () => JSON.stringify({
    products: writeApi.allMockProducts(),
    tradingBuyers: writeApi.allMockProducts().map((p) => `${p.id}=${writeApi.tradingBuyerOf(p.id)}`),
  })
  const beforeWrite = mutantSnapshot()
  await assert.rejects(writeApi.mockCreateOrder({ product_id: ownMutant.id }),
    (e) => e.code === 9003 && e.status === 409 && e.message === '不能购买自己发布的商品',
    '变异②自购 envelope 应保持不变')
  assert.notEqual(mutantSnapshot(), beforeWrite, '变异②偷写应被零写快照捕捉（正常实现必须零变化）')
  assert.equal(api.tradingBuyerOf(own.id), null, '正常实例自购负例零写（trading 映射点对点复核）')
  console.log('两个变异负控均按预期翻红论证通过。')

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
