// 本测试覆盖 HTTP 拦截、身份代际和前端 in-flight 合并；不替代浏览器未知结果验收。
import assert from 'node:assert/strict'
import { mkdtemp, readFile, realpath, rm, symlink, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import net from 'node:net'
import { dirname, join, resolve, sep } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { AxiosError } from 'axios'
import React from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter, createMemoryRouter, RouterProvider } from 'react-router-dom'
import { JSDOM } from 'jsdom'
import { build } from 'vite'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
// 源码结构护栏，不模拟 React，不替代路由在途交错与浏览器验证。
const checkoutSource = await readFile(process.env.CHECKOUT_SOURCE || join(root, 'src/pages/order/OrderCheckoutPage.tsx'), 'utf8')
assert.match(checkoutSource, /<OrderCheckout key=\{`\$\{identityVersion\}:\$\{searchParams\.get\('productId'\)/)
assert.match(checkoutSource, /result\.id !== productId/)
const temp = await mkdtemp(join(tmpdir(), 'b5fe-checkout-test-'))
const resolvedTemp = await realpath(temp)
const resolvedRoot = await realpath(tmpdir())
assert.ok(resolvedTemp.startsWith(resolvedRoot + sep + 'b5fe-checkout-test-'))
try {
  const entry = join(temp, 'entry.ts')
  await writeFile(entry, [
    `export { http, ApiError } from ${JSON.stringify(join(root, 'src/api/http.ts'))}`,
    `export { extractFieldErrors } from ${JSON.stringify(join(root, 'src/utils/apiError.ts'))}`,
    `export { needsCheckoutValidationNotice } from ${JSON.stringify(join(root, 'src/pages/order/OrderCheckoutPage.tsx'))}`,
    `export { createOrderDetailLoader } from ${JSON.stringify(join(root, 'src/pages/order/OrderDetailPage.tsx'))}`,
    `export { createReviewRequestScope, reviewLoadReducer, needsReviewValidationNotice } from ${JSON.stringify(join(root, 'src/pages/order/OrderReviewPage.tsx'))}`,
    `export { OrderPayPage } from ${JSON.stringify(join(root, 'src/pages/order/OrderPayPage.tsx'))}`,
    `export { OrderCheckoutPage } from ${JSON.stringify(join(root, 'src/pages/order/OrderCheckoutPage.tsx'))}`,
    `export { OrderDetailPage } from ${JSON.stringify(join(root, 'src/pages/order/OrderDetailPage.tsx'))}`,
    `export { OrderReviewPage } from ${JSON.stringify(join(root, 'src/pages/order/OrderReviewPage.tsx'))}`,
    `export { payIntent } from ${JSON.stringify(join(root, 'src/api/orders.ts'))}`,
    `export { useAuthStore, setOrderCheckRequired, isOrderCheckRequired } from ${JSON.stringify(join(root, 'src/stores/authStore.ts'))}`,
  ].join('\n'))
  await writeFile(join(temp, 'package.json'), '{"type":"module"}\n')
  await symlink(join(root, 'node_modules'), join(temp, 'node_modules'))
  const originalNodeEnv = process.env.NODE_ENV
  await build({ configFile: false, root, logLevel: 'silent', publicDir: false, cacheDir: join(temp, 'vite-cache'),
    resolve: { preserveSymlinks: true },
    // 仅测试构建暴露内部函数，生产模块不增加导出或禁用 Fast Refresh 规则。
    plugins: [{ name: 'order-test-exports', enforce: 'pre', transform(code, id) {
      if (id === join(root, 'src/pages/order/OrderReviewPage.tsx')) return `${code}\nexport { createReviewRequestScope, reviewLoadReducer, needsReviewValidationNotice }\n`
      if (id === join(root, 'src/pages/order/OrderCheckoutPage.tsx')) {
        if (process.env.B5_MUTATE_CHECKOUT_KEY === '1') {
          const original = "<OrderCheckout key={`${identityVersion}:${searchParams.get('productId') ?? ''}`} />"
          assert.ok(code.includes(original), '变异目标未命中')
          code = code.replace(original, '<OrderCheckout />')
        }
        return `${code}\nexport { needsCheckoutValidationNotice }\n`
      }
      if (id === join(root, 'src/pages/order/OrderDetailPage.tsx')) return `${code}\nexport { createOrderDetailLoader }\n`
    } }],
    define: { 'import.meta.env.VITE_USE_MOCK': JSON.stringify('false') },
    build: { ssr: entry, outDir: temp, emptyOutDir: false },
  })
  if (originalNodeEnv === undefined) delete process.env.NODE_ENV
  else process.env.NODE_ENV = originalNodeEnv
  const user = { id: 1002, username: 'student02', student_no: '2024010102', email: 'x@example.edu.cn', nickname: '小明', display_name: '小明', phone: null, avatar: null, school: { id: 1, name: '示例大学', multi_campus: true }, campus: null, role: 'student', auth_status: 'approved', status: 'active', credit_score: null, created_at: '2026-09-01T09:30:00+08:00' }
  const saved = JSON.stringify({ state: { token: 'same-token', user, identityVersion: 1 }, version: 0 })
  const flags = new Map()
  let alerts = 0
  let redirects = 0
  globalThis.window = { localStorage: { getItem: (key) => key === 'campus-auth' ? saved : null, setItem() {}, removeItem() {} },
    sessionStorage: { getItem: (key) => flags.get(key) ?? null, setItem: (key, value) => flags.set(key, value), removeItem: (key) => flags.delete(key) },
    dispatchEvent() {}, location: { pathname: '/orders/checkout', search: '', assign() { redirects += 1 } }, alert() { alerts += 1 } }
  const { http, ApiError, extractFieldErrors, needsCheckoutValidationNotice, needsReviewValidationNotice, payIntent, useAuthStore, setOrderCheckRequired, isOrderCheckRequired, createOrderDetailLoader, createReviewRequestScope, reviewLoadReducer, OrderPayPage, OrderCheckoutPage, OrderDetailPage, OrderReviewPage } = await import(pathToFileURL(join(temp, 'entry.js')).href)
  // 真实客户端包装/提取与页面内判定函数；不模拟组件提交或 React 挂载。
  for (const [noticeNeeded, known, unknown] of [
    [needsCheckoutValidationNotice, 'deal_place', 'product_id'],
    [needsReviewValidationNotice, 'rating', 'body'],
  ]) {
    for (const [data, expected] of [
      [null, true], [{ fields: {} }, true], [{ fields: { [unknown]: '错误' } }, true],
      [{ fields: { [known]: '字段错误', [unknown]: '<img onerror=alert(1)>' } }, true],
      [{ fields: { [known]: '字段错误' } }, false], [{ fields: { [known]: '' } }, true],
      [{ fields: { [known]: '字段错误', [unknown]: 1 } }, true],
    ]) {
      const error = new ApiError(9001, '参数校验失败', data, 422)
      assert.equal(noticeNeeded(extractFieldErrors(error) ?? {}), expected)
    }
  }
  for (const key of ['expected_price', 'body']) assert.equal(needsCheckoutValidationNotice({ [key]: '错误' }), true)
  assert.equal(needsReviewValidationNotice({ content: '错误' }), false)
  assert.match(checkoutSource, /err\.status >= 500[\s\S]*?err\.code === 9001/)
  assert.match(checkoutSource, /needsCheckoutValidationNotice\(fields\).*setFormError/)
  const reviewSource = await readFile(join(root, 'src/pages/order/OrderReviewPage.tsx'), 'utf8')
  assert.match(reviewSource, /needsReviewValidationNotice\(fields\).*setFormError/)
  assert.match(reviewSource, /err\.status == null \|\| err\.status < 500/)
  assert.doesNotMatch(checkoutSource + reviewSource, /dangerouslySetInnerHTML/)
  const notice = '订单操作需双方满足订单所属学校的认证条件；条件满足且订单状态允许时可重试'
  // 真实页面入口的服务端渲染；SSR 不执行 effect，不能证明客户端支付各状态。
  for (const url of ['/orders/1/pay', '/orders/invalid/pay']) {
    const html = renderToStaticMarkup(React.createElement(MemoryRouter, { initialEntries: [url] }, React.createElement(OrderPayPage)))
    assert.ok(html.includes(notice))
  }
  let reviewState = { order: null, loading: true, notFound: false, error: null }
  reviewState = reviewLoadReducer(reviewState, { type: 'failure', error: '网络错误' })
  assert.equal(reviewState.error, '网络错误')
  reviewState = reviewLoadReducer(reviewState, { type: 'start' })
  assert.equal(reviewState.error, null)
  const reviewOrderData = { id: 1 }
  reviewState = reviewLoadReducer(reviewState, { type: 'success', order: reviewOrderData })
  assert.deepEqual(reviewState, { order: reviewOrderData, loading: false, notFound: false, error: null })
  reviewState = reviewLoadReducer(reviewState, { type: 'notFound' })
  assert.deepEqual(reviewState, { order: null, loading: false, notFound: true, error: null })
  reviewState = reviewLoadReducer(reviewState, { type: 'start' })
  reviewState = reviewLoadReducer(reviewState, { type: 'success', order: reviewOrderData })
  assert.equal(reviewState.notFound, false)
  reviewState = reviewLoadReducer(reviewState, { type: 'failure', error: '读取失败' })
  assert.equal(reviewState.order, null); assert.equal(reviewState.error, '读取失败')
  reviewState = reviewLoadReducer(reviewState, { type: 'invalidIdentity' })
  assert.deepEqual(reviewState, { order: null, loading: false, notFound: false, error: null })
  let reviewIdentity = 1
  const reviewScope = createReviewRequestScope(() => reviewIdentity)
  const firstRead = reviewScope.next()
  const latestRead = reviewScope.next()
  assert.equal(firstRead(), false); assert.equal(latestRead(), true)
  reviewIdentity = 2; assert.equal(latestRead(), false)
  reviewIdentity = 1; const unmountedRead = reviewScope.next(); reviewScope.invalidate(); assert.equal(unmountedRead(), false)
  const deferred = () => { let resolve, reject; const promise = new Promise((ok, fail) => { resolve = ok; reject = fail }); return { promise, resolve, reject } }
  // 使用页面的实际世代守卫与 reducer 控制回包顺序；不是 React 挂载测试。
  const scope = createReviewRequestScope(() => reviewIdentity)
  const readReview = (request) => {
    const current = scope.next()
    reviewState = reviewLoadReducer(reviewState, { type: 'start' })
    return request.promise.then((order) => { if (current()) reviewState = reviewLoadReducer(reviewState, { type: 'success', order }) },
      () => { if (current()) reviewState = reviewLoadReducer(reviewState, { type: 'failure', error: '请求失败' }) })
  }
  const oldReview = deferred(); const oldReviewRun = readReview(oldReview)
  const newReview = deferred(); const newReviewRun = readReview(newReview)
  newReview.reject(new Error('network')); await newReviewRun
  oldReview.resolve({ id: 99 }); await oldReviewRun
  assert.equal(reviewState.error, '请求失败'); assert.equal(reviewState.order, null)
  const retryReview = deferred(); const retryReviewRun = readReview(retryReview)
  retryReview.resolve(reviewOrderData); await retryReviewRun
  assert.equal(reviewState.order, reviewOrderData); assert.equal(reviewState.error, null)
  const staleReview = deferred(); const staleReviewRun = readReview(staleReview)
  reviewIdentity = 2; staleReview.resolve({ id: 99 }); await staleReviewRun
  assert.equal(reviewState.order, reviewOrderData)
  reviewIdentity = 1
  let identity = 1
  let pending
  const events = []
  const loader = createOrderDetailLoader(() => pending.promise, () => identity, () => events.push('start'), (value) => events.push(value), (error) => events.push(error.message), () => events.push('finish'))
  pending = deferred(); let run = loader.reload(); pending.reject(new Error('failed')); await run
  assert.deepEqual(events.splice(0), ['start', 'failed', 'finish'])
  pending = deferred(); run = loader.reload(); pending.resolve('success'); await run
  assert.deepEqual(events.splice(0), ['start', 'success', 'finish'])
  pending = deferred(); const oldDetail = loader.reload(); const previous = pending
  pending = deferred(); const newer = loader.reload(); pending.reject(new Error('404')); await newer
  previous.resolve('old-detail'); await oldDetail
  assert.deepEqual(events.splice(0), ['start', 'start', '404', 'finish'])
  pending = deferred(); run = loader.reload(); identity += 1; pending.resolve('old-user'); await run
  assert.deepEqual(events.splice(0), ['start'])
  identity -= 1; pending = deferred(); run = loader.reload(); loader.invalidate(); pending.resolve('unmounted'); await run
  assert.deepEqual(events.splice(0), ['start'])
  assert.equal(setOrderCheckRequired(true), true)
  assert.equal(isOrderCheckRequired(), true)
  assert.deepEqual([...flags.values()], ['1'])
  assert.equal(setOrderCheckRequired(false), true)
  assert.equal(isOrderCheckRequired(), false)
  for (const status of [422, 502]) {
    http.defaults.adapter = async (config) => {
      const response = { status, statusText: 'Error', headers: {}, config, data: { code: 9001, message: '参数校验失败', data: { fields: { product_id: '错误' } } } }
      throw new AxiosError(String(status), 'ERR_BAD_RESPONSE', config, {}, response)
    }
    for (let attempt = 0; attempt < 2; attempt += 1) {
      await assert.rejects(http.post('/orders', { product_id: 1, expected_price: 1 }), (error) => {
        assert.equal(error.status, status)
        assert.equal(error.code, 9001)
        assert.equal(needsCheckoutValidationNotice(extractFieldErrors(error) ?? {}), true)
        return true
      })
    }
    assert.equal(useAuthStore.getState().token, 'same-token')
  }
  for (const code of [1003, 1004, 2006]) {
    http.defaults.adapter = async (config) => {
      const response = { status: 502, statusText: 'Bad Gateway', headers: {}, config, data: { code, message: '伪身份错误', data: null } }
      throw new AxiosError('502', 'ERR_BAD_RESPONSE', config, {}, response)
    }
    await assert.rejects(http.post('/orders', { product_id: 1, expected_price: 1 }), (error) => error.status === 502 && error.code === code)
    assert.equal(useAuthStore.getState().token, 'same-token')
    assert.equal(alerts, 0)
    assert.equal(redirects, 0)
  }
  let rejectOld
  http.defaults.adapter = (config) => new Promise((_, reject) => {
    rejectOld = () => reject(new AxiosError('401', 'ERR_BAD_RESPONSE', config, {}, { status: 401, statusText: 'Unauthorized', headers: {}, config, data: { code: 1003, message: '登录已注销，请重新登录', data: null } }))
  })
  const stale = http.get('/orders')
  await new Promise((resolveTurn) => setImmediate(resolveTurn))
  useAuthStore.getState().setAuth('same-token', { ...user, id: 1009 })
  rejectOld()
  await assert.rejects(stale)
  assert.equal(useAuthStore.getState().user.id, 1009)
  assert.equal(useAuthStore.getState().token, 'same-token')
  assert.equal(alerts, 0)
  assert.equal(redirects, 0)

  const requests = []
  http.defaults.adapter = (config) => new Promise((resolveRequest, rejectRequest) => requests.push({ config, resolveRequest, rejectRequest }))
  const turn = () => new Promise((resolveTurn) => setImmediate(resolveTurn))
  const finish = (request) => request.resolveRequest({ status: 200, statusText: 'OK', headers: {}, config: request.config, data: { code: 0, message: 'ok', data: { order_id: 1 } } })
  const first = payIntent(1, 'wechat')
  assert.equal(first, payIntent(1, 'wechat'))
  await turn(); assert.equal(requests.length, 1); finish(requests.shift()); await first
  const failed = payIntent(1, 'wechat')
  await turn(); requests.shift().rejectRequest(new AxiosError('network', 'ERR_NETWORK')); await assert.rejects(failed)
  const retry = payIntent(1, 'wechat')
  assert.notEqual(retry, failed)
  await turn(); finish(requests.shift()); await retry
  const channel1 = payIntent(1, 'wechat')
  const channel2 = payIntent(1, 'alipay')
  assert.notEqual(channel1, channel2)
  await turn(); assert.equal(requests.length, 2); requests.splice(0).forEach(finish); await Promise.all([channel1, channel2])
  const old = payIntent(1, 'wechat')
  await turn(); useAuthStore.getState().setAuth('another-token', user)
  const fresh = payIntent(1, 'wechat')
  assert.notEqual(old, fresh)
  await turn(); assert.equal(requests.length, 2); requests.splice(0).forEach(finish); await Promise.all([old, fresh])
  const unmounted = payIntent(1, 'wechat')
  await turn(); const remounted = payIntent(1, 'wechat'); assert.equal(unmounted, remounted)
  finish(requests.shift()); await remounted
  const after = payIntent(1, 'wechat'); assert.notEqual(after, remounted)
  await turn(); finish(requests.shift()); await after
  // 以下是真实 React 页面 + hooks/store/HTTP 拦截器。仅 Axios adapter 为可控传输边界；绝不发网。
  const { createRoot } = await import('react-dom/client')
  const { act } = React
  const savedGlobals = new Map()
  const globals = ['window', 'document', 'navigator', 'Event', 'HTMLElement', 'Element', 'Node', 'SVGElement', 'getComputedStyle', 'MutationObserver', 'ShadowRoot', 'ResizeObserver', 'fetch', 'IS_REACT_ACT_ENVIRONMENT']
  for (const name of globals) savedGlobals.set(name, Object.getOwnPropertyDescriptor(globalThis, name))
  const install = (name, value) => Object.defineProperty(globalThis, name, { configurable: true, writable: true, value })
  const product = (id, price) => ({ id, price, title: `商品${id}`, status: 'on_sale', condition: 'good', seller: { id: 9, display_name: '卖家' }, cover: null, campus: null })
  const click = async (element) => { assert.ok(element, '必须找到操作元素'); await act(async () => { element.click(); await turn() }) }
  const button = (text) => [...document.querySelectorAll('button')].find((el) => el.textContent.replace(/\s/g, '').includes(text))
  const cases = async (url, exercise) => {
    const dom = new JSDOM('<!doctype html><html><body><div id="root"></div></body></html>', { url: 'http://localhost' + url })
    const w = dom.window
    for (const name of ['window', 'document', 'navigator', 'Event', 'HTMLElement', 'Element', 'Node', 'SVGElement', 'MutationObserver', 'ShadowRoot']) install(name, name === 'window' ? w : w[name])
    install('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} }) // jsdom 无布局
    install('fetch', () => { throw new Error('测试禁止网络 fetch') })
    w.fetch = globalThis.fetch
    w.XMLHttpRequest = class { constructor() { throw new Error('测试禁止网络 XHR') } }
    const connect = net.Socket.prototype.connect
    net.Socket.prototype.connect = function () { throw new Error('测试禁止网络 socket') }
    install('getComputedStyle', w.getComputedStyle.bind(w))
    install('IS_REACT_ACT_ENVIRONMENT', true)
    w.matchMedia = () => ({ matches: false, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} })
    w.alert = () => { throw new Error('unexpected identity alert') }
    const pendingRequests = []
    http.defaults.adapter = (config) => new Promise((resolveRequest, rejectRequest) => pendingRequests.push({ config, resolveRequest, rejectRequest }))
    const take = (method, path) => {
      const index = pendingRequests.findIndex((r) => r.config.method === method && r.config.url === path)
      assert.notEqual(index, -1, `缺请求 ${method} ${path}: ${pendingRequests.map((r) => r.config.url)}`)
      return pendingRequests.splice(index, 1)[0]
    }
    const ok = async (req, data) => { await act(async () => { req.resolveRequest({ status: 200, statusText: 'OK', headers: {}, config: req.config, data: { code: 0, message: 'ok', data } }); await turn() }) }
    const fail = async (req, status, code, message, data = null) => { await act(async () => { const response = status == null ? undefined : { status, statusText: 'Error', headers: {}, config: req.config, data: code == null ? 'bad gateway' : { code, message, data } }; req.rejectRequest(new AxiosError('fake transport', 'ERR_BAD_RESPONSE', req.config, {}, response)); await turn() }) }
    useAuthStore.getState().setAuth('case-token', user)
    const router = createMemoryRouter([
      { path: '/orders/checkout', element: React.createElement(OrderCheckoutPage) },
      { path: '/orders/:id', element: React.createElement(OrderDetailPage) },
      { path: '/orders/:id/review', element: React.createElement(OrderReviewPage) },
      { path: '*', element: React.createElement('p', null, '其他页面') },
    ], { initialEntries: [url] })
    const reactRoot = createRoot(w.document.getElementById('root'))
    try {
      await act(async () => { reactRoot.render(React.createElement(RouterProvider, { router })); await turn() })
      await exercise({ take, ok, fail, router, requests: pendingRequests })
    } finally {
      await act(async () => { reactRoot.unmount(); await turn() })
      router.dispose(); dom.window.close(); net.Socket.prototype.connect = connect
      for (const [name, descriptor] of savedGlobals) {
        if (descriptor) Object.defineProperty(globalThis, name, descriptor)
        else delete globalThis[name]
      }
    }
  }
  const checkFresh = (request, id) => { assert.equal(request.config.url, `/products/${id}`); assert.equal(request.config.params.fresh, 'true'); assert.match(request.config.headers['Cache-Control'], /no-store/) }
  // R1：A 已确认后才切 B；B 未决时尝试提交，不能再利用 A 的价格资格。
  await cases('/orders/checkout?productId=1', async ({ take, ok, router, requests }) => {
    const a = take('get', '/products/1'); checkFresh(a, 1)
    await ok(a, product(1, 11))
    assert.match(document.body.textContent, /商品1/)
    assert.equal(button('提交订单').disabled, false, 'A 必须确实处于可提交状态')
    await act(async () => { await router.navigate('/orders/checkout?productId=2'); await turn() })
    const b = take('get', '/products/2'); checkFresh(b, 2)
    const submit = button('提交订单')
    if (submit) await click(submit)
    assert.equal(requests.filter((r) => r.config.method === 'post').length, 0, 'B 未决时不得提交旧 A')
    assert.doesNotMatch(document.body.textContent, /商品1/, 'B 未决时不得展示旧 A')
    assert.ok(!submit || submit.disabled, 'B 未决时不得保有旧确认资格')
    await ok(b, product(2, 22))
    assert.match(document.body.textContent, /商品2/)
    assert.equal(button('提交订单').disabled, false)
    await click(button('提交订单'))
    const post = take('post', '/orders')
    assert.deepEqual(JSON.parse(post.config.data), { product_id: 2, expected_price: 22 })
    await ok(post, null)
    assert.match(document.body.textContent, /下单结果未确定/)
  })
  await cases('/orders/checkout?productId=1', async ({ take, ok, router, requests }) => {
    const a = take('get', '/products/1'); checkFresh(a, 1)
    await act(async () => { await router.navigate('/orders/checkout?productId=2'); await turn() })
    const b = take('get', '/products/2'); checkFresh(b, 2)
    assert.equal(button('提交订单'), undefined)
    await ok(b, product(2, 22)); assert.match(document.body.textContent, /商品2/)
    await ok(a, product(1, 11)); assert.doesNotMatch(document.body.textContent, /商品1/)
    assert.equal(button('提交订单').disabled, false)
    await click(button('提交订单'))
    const post = take('post', '/orders'); assert.deepEqual(JSON.parse(post.config.data), { product_id: 2, expected_price: 22 })
    assert.equal(requests.length, 0)
    await ok(post, null) // 畸形成功在页面显示 unknown，不视为提交成功
    assert.match(document.body.textContent, /下单结果未确定/)
  })
  await cases('/orders/checkout?productId=1', async ({ take, ok, fail, requests }) => {
    await ok(take('get', '/products/1'), product(1, 10))
    assert.equal(button('提交订单').disabled, false)
    await click(button('提交订单')); const post = take('post', '/orders')
    assert.equal(JSON.parse(post.config.data).expected_price, 10)
    await fail(post, 409, 9003, '商品价格已变化，请刷新后重新确认')
    assert.match(document.querySelector('[role="alert"]').textContent, /商品价格已变化/)
    assert.equal(button('提交订单').disabled, true); assert.equal(requests.length, 0)
    await click(button('刷新价格')); const failedRefresh = take('get', '/products/1'); checkFresh(failedRefresh, 1)
    await fail(failedRefresh, 500, 9005, '刷新失败')
    assert.match(document.body.textContent, /刷新失败/); assert.equal(button('提交订单').disabled, true); assert.equal(requests.length, 0)
    await click(button('刷新价格')); const refresh = take('get', '/products/1'); checkFresh(refresh, 1)
    assert.equal(button('提交订单').disabled, true)
    await ok(refresh, product(1, 12)); assert.match(document.body.textContent, /12\.00/); assert.equal(requests.length, 0)
    assert.equal(button('提交订单').disabled, false); await click(button('提交订单'))
    const again = take('post', '/orders'); assert.equal(JSON.parse(again.config.data).expected_price, 12)
    await fail(again, 422, 9001, '参数校验失败', null)
    assert.match(document.body.textContent, /提交信息有误/)
  })
  for (const [status, code] of [[503, 9004], [500, 9005], [502, 1003], [502, 1004], [502, 2006], [502, null], [null, null]]) {
    await cases('/orders/checkout?productId=1', async ({ take, ok, fail, requests }) => {
      await ok(take('get', '/products/1'), product(1, 10)); assert.equal(button('提交订单').disabled, false)
      await click(button('提交订单')); await fail(take('post', '/orders'), status, code, 'fake')
      assert.match(document.body.textContent, /下单结果未确定/); assert.equal(button('提交订单').disabled, true)
      await click(button('提交订单')); assert.equal(requests.length, 0); assert.equal(useAuthStore.getState().user.id, user.id)
    })
  }
  for (const fields of [undefined, {}, { product_id: '错误' }, { deal_place: '地点错误', product_id: '错误' }]) {
    await cases('/orders/checkout?productId=1', async ({ take, ok, fail }) => {
      await ok(take('get', '/products/1'), product(1, 10)); await click(button('提交订单'))
      await fail(take('post', '/orders'), 422, 9001, '参数校验失败', fields === undefined ? null : { fields })
      assert.match(document.body.textContent, /提交信息有误/)
      if (fields?.deal_place) assert.match(document.body.textContent, /地点错误/)
      assert.equal(button('提交订单').disabled, false)
    })
  }
  await cases('/orders/checkout?productId=1', async ({ take, ok, fail }) => {
    await ok(take('get', '/products/1'), product(1, 10)); await click(button('提交订单'))
    const oldPost = take('post', '/orders')
    await act(async () => { useAuthStore.getState().setAuth('new-token', { ...user, id: 1009 }); await turn() })
    const newRead = take('get', '/products/1')
    await fail(oldPost, 401, 1003, '登录已注销，请重新登录')
    assert.equal(useAuthStore.getState().user.id, 1009); assert.equal(useAuthStore.getState().token, 'new-token')
    await ok(newRead, product(1, 12))
    assert.match(document.body.textContent, /下单结果未确定/); assert.equal(button('提交订单').disabled, true)
  })
  const order = { id: 1, order_no: 'ORDER-001', viewer_role: 'buyer', status: 'completed', amount: 10,
    created_at: '2026-09-01T09:30:00+08:00', pay_deadline: null, deal_place: null, buyer_remark: null,
    product: { snapshot_state: 'unavailable', title: null, condition: null, cover: null }, payment: null, review: null, timeline: [] }
  for (const page of ['detail', 'review']) {
    const url = page === 'detail' ? '/orders/1' : '/orders/1/review'
    await cases(url, async ({ take, ok, fail }) => {
      await fail(take('get', '/orders/1'), 500, 9005, '读取失败')
      assert.match(document.querySelector('[role="alert"]').textContent, /读取失败/)
      await click(button('重试')); await ok(take('get', '/orders/1'), order)
      assert.match(document.body.textContent, /ORDER-001/); assert.doesNotMatch(document.body.textContent, /读取失败/)
      assert.match(document.body.textContent, /订单操作需双方满足/)
    })
  }
  for (const fields of [undefined, {}, { body: '错误' }, { content: '评价错误', body: '错误' }]) {
    await cases('/orders/1/review', async ({ take, ok, fail }) => {
      await ok(take('get', '/orders/1'), order)
      const star = document.querySelector('[role="radio"]'); assert.ok(star, '必须展示真实评分控件')
      await click(star); await click(button('提交评价'))
      const post = take('post', '/orders/1/review')
      assert.ok(JSON.parse(post.config.data).rating >= 1)
      await fail(post, 422, 9001, '参数校验失败', fields === undefined ? null : { fields })
      assert.match(document.body.textContent, /提交信息有误/)
      if (fields?.content) assert.match(document.body.textContent, /评价错误/)
      assert.equal(button('提交评价').disabled, false)
    })
  }
  console.log('真实 React/jsdom：确认页路由乱序、手动重确认、unknown、切号与 9001；详情/评价读取错误重试及评价 9001。adapter 为假传输。')
  console.log('订单 502 伪身份码、旧身份响应、中性标记及支付 in-flight 生命周期测试通过。')
  console.log('不声称服务端幂等、跨标签去重、真实浏览器或后端验收。')
} finally {
  if (resolvedTemp.startsWith(resolvedRoot + sep + 'b5fe-checkout-test-')) await rm(resolvedTemp, { recursive: true })
}
