// mock/validator 单进程测试；非浏览器 UI、真实 HTTP、MySQL utf8mb4 或代理验收。
import assert from 'node:assert/strict'
import { mkdtemp, readFile, realpath, rm, symlink, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { dirname, join, resolve, sep } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { build } from 'vite'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const temp = await mkdtemp(join(tmpdir(), 'b5fe-text-test-'))
const resolvedTemp = await realpath(temp), resolvedRoot = await realpath(tmpdir())
assert.ok(resolvedTemp.startsWith(resolvedRoot + sep + 'b5fe-text-test-'))
try {
  const entry = join(temp, 'entry.ts')
  await writeFile(entry, [
    `import ${JSON.stringify(join(root, 'src/api/mock/auth.ts'))}`,
    `export { validateTitle, validateDealPlaceOptional, validateBuyerRemarkOptional, validateReviewContentOptional } from ${JSON.stringify(join(root, 'src/utils/validators.ts'))}`,
    `export { allMockProducts, mockCreateProduct, mockUpdateProduct, mockGetProduct } from ${JSON.stringify(join(root, 'src/api/mock/products.ts'))}`,
    `export { allMockOrders, mockCreateOrder, mockGetOrder, mockReviewOrder } from ${JSON.stringify(join(root, 'src/api/mock/orders.ts'))}`,
    `export { mockUploadImage, findMockUpload } from ${JSON.stringify(join(root, 'src/api/mock/uploads.ts'))}`,
    `export { lookupProfileForPublic, reviewsByUser, reviewsOfUser, MOCK_ACCOUNTS, MOCK_SELLERS } from ${JSON.stringify(join(root, 'src/api/mock/users.ts'))}`,
    `export { useAuthStore } from ${JSON.stringify(join(root, 'src/stores/authStore.ts'))}`,
  ].join('\n'))
  await writeFile(join(temp, 'package.json'), '{"type":"module"}\n')
  await symlink(join(root, 'node_modules'), join(temp, 'node_modules'))
  await build({ configFile: false, root, logLevel: 'silent', publicDir: false,
    // 仅测试构建内变异，验证 mock 校验断言可杀死缺陷；不触碰生产文件。
    plugins: [{ name: 'test-mutants', enforce: 'pre', transform(code, id) {
      if (process.env.B5_MUTATE_TITLE === '1' && id === join(root, 'src/api/mock/products.ts')) {
        assert.ok(code.includes('const titleError = validateTitle(body.title)'))
        return code.replace('const titleError = validateTitle(body.title)', 'const titleError = null')
      }
      if (process.env.B5_MUTATE_REVIEW === '1' && id === join(root, 'src/api/mock/orders.ts')) {
        const original = "content: body.content != null && body.content !== '' ? body.content : null"
        assert.ok(code.includes(original))
        return code.replace(original, "content: body.content != null && body.content !== '' ? body.content.trim() : null")
      }
    } }],
    define: { 'import.meta.env.VITE_USE_MOCK': JSON.stringify('true') },
    build: { ssr: entry, outDir: temp, emptyOutDir: false } })
  const user = { id: 1002, username: 'student02', student_no: '2024010102', email: 'x@example.edu.cn', nickname: '小明', display_name: '小明', phone: null, avatar: null, school: { id: 1, name: '示例大学', multi_campus: true }, campus: { id: 1, school_id: 1, name: '东校区' }, role: 'student', auth_status: 'approved', status: 'active', credit_score: null, created_at: '2026-09-01T09:30:00+08:00' }
  const saved = JSON.stringify({ state: { token: 'mock-test-token', user, identityVersion: 1 }, version: 0 })
  globalThis.window = { localStorage: { getItem: (key) => key === 'campus-auth' ? saved : null, setItem() {}, removeItem() {} }, location: { pathname: '/products', search: '', assign() {} }, alert() {} }
  globalThis.FileReader = class { result = 'data:image/png;base64,AA=='; readAsDataURL() { queueMicrotask(() => this.onload()) } }
  const api = await import(pathToFileURL(join(temp, 'entry.js')).href)
  const image = await api.mockUploadImage(new File(['x'], 'test.png', { type: 'image/png' }), 'product')
  const body = { title: '初始标题', description: '正文', price: 12, original_price: null, category_id: 1, condition: 'good', campus_id: 1, image_ids: [image.id] }
  const initial = await api.mockCreateProduct(body)
  const state = () => JSON.stringify({ products: api.allMockProducts(), orders: api.allMockOrders(), upload: api.findMockUpload(image.id) })
  const whitespace = [9,10,11,12,13,28,29,30,31,32,0x85,0xa0,0x1680,...Array.from({length:11}, (_,i)=>0x2000+i),0x2028,0x2029,0x202f,0x205f,0x3000]
  const invalids = [
    ...whitespace.map((cp) => [String.fromCodePoint(cp), '请输入标题']),
    [whitespace.map((cp) => String.fromCodePoint(cp)).join(''), '请输入标题'],
    ['', '请输入标题'], [' '.repeat(50), '请输入标题'],
    [' '.concat('😀'.repeat(48), 'e\u0301'), '标题长度不得超过 50 个字符'],
    ['\ud800', '标题包含无效字符'], ['\udfff', '标题包含无效字符'],
    [JSON.parse('"\\ud800"'), '标题包含无效字符'], [JSON.parse('"\\udfff"'), '标题包含无效字符'],
    ['a\ud800b', '标题包含无效字符'], ['a\udc00b', '标题包含无效字符'],
  ]
  // 加速 mock 人工延迟；只影响本进程，不改变业务代码。
  const nativeTimeout = globalThis.setTimeout
  globalThis.setTimeout = (fn, _ms, ...args) => nativeTimeout(fn, 0, ...args)
  try {
    for (const [title, message] of invalids) {
      assert.equal(api.validateTitle(title), message, JSON.stringify(title))
      for (const operation of ['create', 'update']) {
        const before = state()
        const call = operation === 'create' ? api.mockCreateProduct({ ...body, title }) : api.mockUpdateProduct(initial.id, { ...body, title })
        await assert.rejects(call, (error) => {
          assert.deepEqual({ status: error.status, code: error.code, message: error.message, data: error.data },
            { status: 422, code: 9001, message: '参数校验失败', data: { fields: { title: message } } })
          return true
        }, `${operation} ${JSON.stringify(title)}`)
        assert.equal(state(), before, `${operation} must not write state`)
      }
    }
    const exact50 = ' \n' + '😀'.repeat(45) + 'e\u0301' + ' '
    assert.equal(Array.from(exact50).length, 50)
    const valid = ['\ufeff', '\u0085x\u001c', 'e\u0301', '😀', exact50, '<script> &amp; javascript: 13800138000']
    for (const title of valid) {
      assert.equal(api.validateTitle(title), null)
      const created = await api.mockCreateProduct({ ...body, title })
      assert.equal(created.title, title)
      const updated = await api.mockUpdateProduct(initial.id, { ...body, title })
      assert.equal(updated.title, title)
      assert.equal((await api.mockGetProduct(initial.id)).title, title)
    }
    // 码点边界含非 BMP 和组合字符（组合符单独计数），不规范化原文。
    const values = (n) => '😀'.repeat(n - 3) + 'e\u0301中'
    for (const [validator, limit, message] of [
      [api.validateDealPlaceOptional, 50, '交易地点不得超过 50 字符'],
      [api.validateBuyerRemarkOptional, 200, '买家备注不得超过 200 字符'],
      [api.validateReviewContentOptional, 500, '评价内容不得超过 500 字符'],
    ]) {
      assert.equal(Array.from(values(limit)).length, limit)
      assert.equal(validator(values(limit)), null)
      assert.equal(validator(values(limit + 1)), message)
    }
    const snapshot = () => JSON.stringify({ orders: api.allMockOrders(), products: api.allMockProducts(), reviews: [...api.reviewsByUser], accounts: api.MOCK_ACCOUNTS, sellers: api.MOCK_SELLERS, upload: api.findMockUpload(image.id) })
    const rejectField = async (call, field, message) => {
      const before = snapshot()
      await assert.rejects(call(), (error) => {
        assert.deepEqual({ status: error.status, code: error.code, message: error.message, data: error.data },
          { status: 422, code: 9001, message: '参数校验失败', data: { fields: { [field]: message } } })
        return true
      })
      assert.equal(snapshot(), before, `${field}: observable state must not change`)
    }
    for (const content of [42, [], {}]) {
      await rejectField(() => api.mockReviewOrder(1003, { rating: 5, content }), 'content', '评价内容须为字符串')
    }
    await rejectField(() => api.mockReviewOrder(1003, { rating: 5, content: values(501) }), 'content', '评价内容不得超过 500 字符')
    const reviewText = values(500)
    const review = await api.mockReviewOrder(1003, { rating: 5, content: reviewText })
    assert.equal(review.content, reviewText)
    assert.equal((await api.mockGetOrder(1003)).review.content, reviewText)
    assert.equal(api.reviewsByUser.get(3003).at(-1).content, reviewText)

    const orderGood = [
      ['deal_place', 'x'.repeat(50)], ['buyer_remark', 'x'.repeat(200)],
      ['deal_place', '😀'.repeat(25) + 'a'], ['buyer_remark', '😀'.repeat(100) + 'a'],
      ['deal_place', '😀'.repeat(50)], ['buyer_remark', '😀'.repeat(200)],
      ['deal_place', ' \n\u0085😀e\u0301<script> '], ['buyer_remark', ' \n\u001c😀e\u0301 &amp; '],
      ['deal_place', ' \n\u0085'], ['buyer_remark', ' \n\u001c'],
    ]
    // 每次成功下单都会锁定商品；为每个有效场景创建独立的合法商品。
    const orderGoodProducts = []
    for (const [index] of orderGood.entries()) {
      orderGoodProducts.push(await api.mockCreateProduct({ ...body, title: `交易文本测试商品${index}` }))
    }
    const final = await api.mockUpdateProduct(initial.id, { ...body, title: exact50 })
    api.useAuthStore.getState().setAuth('buyer-token', structuredClone(api.lookupProfileForPublic(3001)))
    const orderBase = { product_id: final.id, expected_price: final.price }
    await rejectField(() => api.mockCreateOrder({ ...orderBase, deal_place: values(51) }), 'deal_place', '交易地点不得超过 50 字符')
    await rejectField(() => api.mockCreateOrder({ ...orderBase, buyer_remark: values(201) }), 'buyer_remark', '买家备注不得超过 200 字符')
    const deal_place = values(50), buyer_remark = values(200)
    const order = await api.mockCreateOrder({ product_id: final.id, expected_price: final.price, deal_place, buyer_remark })
    assert.equal(order.product.title, exact50)
    assert.equal(order.deal_place, deal_place)
    assert.equal(order.buyer_remark, buyer_remark)
    const loaded = await api.mockGetOrder(order.id)
    assert.equal(loaded.product.title, exact50)
    assert.equal(loaded.deal_place, deal_place)
    assert.equal(loaded.buyer_remark, buyer_remark)

    // 其余字段按各自 maxLength / 类型，不套用标题判空或 surrogate 规则。
    // OpenAPI maxLength 以 Unicode 码点计；分别测试 BMP 和非 BMP 临界值。
    const failures = []
    const visibleState = () => JSON.stringify({ products: api.allMockProducts(), orders: api.allMockOrders(),
      upload: api.findMockUpload(image.id), reviews: api.reviewsOfUser(user.id),
      seller: api.lookupProfileForPublic(user.id) })
    const errors = (field, value) => ({ status: 422, code: 9001, message: '参数校验失败', data: { fields: { [field]: value } } })
    const describe = (value) => typeof value === 'string' ? `${JSON.stringify(value.slice(0, 12))} (码点 ${Array.from(value).length})` : JSON.stringify(value)
    const check = async (label, fn) => { try { await fn() } catch (e) { failures.push(`${label}: ${e.message}`) } }
    const captureError = async (call, expected) => {
      let error
      try { await call() } catch (e) { error = e }
      assert.ok(error, 'expected validation error')
      assert.deepEqual({ status: error.status, code: error.code, message: error.message, data: error.data }, expected)
    }
    const available = () => api.allMockProducts().find((p) => p.sellerId === user.id && p.status === 'on_sale' && p.images.length)
    const orderBad = [
      ['deal_place', 'x'.repeat(51), '交易地点不得超过 50 字符'],
      ['buyer_remark', 'x'.repeat(201), '买家备注不得超过 200 字符'],
      ['deal_place', '😀'.repeat(51), '交易地点不得超过 50 字符'],
      ['buyer_remark', '😀'.repeat(201), '买家备注不得超过 200 字符'],
      ['deal_place', 123, '交易地点不得超过 50 字符'],
      ['buyer_remark', {}, '买家备注不得超过 200 字符'],
    ]
    for (const [field, value, message] of orderBad) await check(`invalid ${field} ${describe(value)}`, async () => {
      const p = available(); assert.ok(p)
      const before = visibleState()
      try { await captureError(() => api.mockCreateOrder({ product_id: p.id, expected_price: p.price, [field]: value }), errors(field, message)) }
      finally { if (visibleState() !== before) failures.push(`${field}: rejected input changed observable state`) }
    })
    for (const [index, [field, value]] of orderGood.entries()) await check(`valid ${field} ${describe(value)}`, async () => {
      const p = orderGoodProducts[index]; assert.ok(p)
      const result = await api.mockCreateOrder({ product_id: p.id, expected_price: p.price, [field]: value })
      assert.equal(result[field], value)
      assert.equal((await api.mockGetOrder(result.id))[field], value)
    })

    // 每例复制既有合法 completed 订单 fixture；真实 POST 与详情读取仍走 mock。
    api.useAuthStore.getState().setAuth('original-buyer-token', user)
    const template = api.allMockOrders().find((o) => o.id === 1003)
    assert.ok(template)
    let reviewId = 50000
    const reviewFixture = () => {
      const item = structuredClone(template)
      Object.assign(item, { id: reviewId++, review: null, completedAt: new Date().toISOString() })
      api.allMockOrders().push(item)
      return item
    }
    const reviewState = (item) => JSON.stringify({ products: api.allMockProducts(), orders: api.allMockOrders(),
      upload: api.findMockUpload(image.id), reviews: api.reviewsOfUser(item.sellerId),
      seller: api.lookupProfileForPublic(item.sellerId) })
    for (const content of ['x'.repeat(501), '😀'.repeat(501), 123, {}, []]) await check(`invalid review ${describe(content)}`, async () => {
      const item = reviewFixture(), before = reviewState(item)
      try { await captureError(() => api.mockReviewOrder(item.id, { rating: 5, content }), errors('content', typeof content === 'string' ? '评价内容不得超过 500 字符' : '评价内容须为字符串')) }
      finally { if (reviewState(item) !== before) failures.push(`review ${JSON.stringify(content)}: rejected input changed observable state`) }
    })
    for (const content of [' \n😀e\u0301<script> ', '\u0085\u001c', 'x'.repeat(500), '😀'.repeat(250) + 'a', '😀'.repeat(500)]) {
      await check(`valid review ${describe(content)}`, async () => {
        const item = reviewFixture()
        const review = await api.mockReviewOrder(item.id, { rating: 5, content })
        assert.equal(review.content, content)
        assert.equal((await api.mockGetOrder(item.id)).review.content, content)
        assert.equal(api.reviewsOfUser(item.sellerId).find((r) => r.order_id === item.id)?.content, content)
      })
    }
    assert.deepEqual(failures, [], '交易文字字段与评价错误')
  } finally { globalThis.setTimeout = nativeTimeout }
  // 静态检查输入控件和计数，不冒充浏览器交互测试。
  const reviewPage = await readFile(join(root, 'src/pages/order/OrderReviewPage.tsx'), 'utf8')
  const reviewControl = reviewPage.match(/<Input\.TextArea[\s\S]*?\/>/)?.[0]
  assert.ok(reviewControl)
  assert.doesNotMatch(reviewControl, /maxLength|showCount/)
  assert.match(reviewPage, /Array\.from\(content\)\.length/)
  assert.match(reviewPage, /validateReviewContentOptional\(content\)/)
  const checkoutPage = await readFile(join(root, 'src/pages/order/OrderCheckoutPage.tsx'), 'utf8')
  for (const name of ['dealPlace', 'buyerRemark']) assert.ok(checkoutPage.includes(`Array.from(${name}).length`))
  console.log('商品标题与交易文本 validator/mock 边界及原文测试通过；页面仅静态检查，未覆盖浏览器和真实后端。')
} finally {
  if (resolvedTemp.startsWith(resolvedRoot + sep + 'b5fe-text-test-')) await rm(resolvedTemp, { recursive: true })
}
