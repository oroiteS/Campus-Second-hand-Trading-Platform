// node tests/b6-page-states.mjs
import './_env.mjs'
import assert from 'node:assert/strict'
import { mkdtemp, rm, symlink, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { AxiosError } from 'axios'
import { JSDOM, VirtualConsole } from 'jsdom'
import React, { act } from 'react'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { build } from 'vite'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const temp = await mkdtemp(join(tmpdir(), 'b6fe-page-states-'))
const routes = [
  ['/', 'home/HomePage'],
  ['/search', 'product/SearchPage'],
  ['/products', 'product/ProductListPage'],
  ['/my/products', 'product/MyProductsPage'],
  ['/my/favorites', 'product/MyFavoritesPage'],
  ['/orders', 'order/OrderListPage'],
  ['/chat', 'chat/ConversationListPage'],
  ['/chat/:id', 'chat/ChatWindowPage'],
  ['/users/:id', 'user/UserProfilePage'],
  ['/profile', 'account/ProfilePage'],
  ['/certification', 'account/CertificationPage'],
  ['/products/:id/edit', 'product/ProductPublishPage'],
  ['/login', 'auth/LoginPage'],
  ['/admin/certifications', 'admin/CertificationQueuePage'],
  ['/admin/users', 'admin/UserManagePage'],
  ['/admin/products', 'admin/ProductDisposePage'],
  ['/admin/schools', 'admin/SchoolManagePage'],
  ['/admin/categories', 'admin/CategoryManagePage'],
  ['/admin/stats', 'admin/StatsPage'],
  ['/admin/logs', 'admin/AdminLogPage'],
]
const page = { items: [], page: 1, page_size: 20, total: 0, pages: 0 }
const school = { id: 1, name: '示例大学', multi_campus: false }
const user = {
  id: 1002, username: 'student02', student_no: '2024010102', email: 'x@example.edu.cn',
  nickname: '小明', display_name: '小明', phone: null, avatar: null, school, campus: null,
  role: 'student', auth_status: 'approved', status: 'active', credit_score: null,
  created_at: '2026-09-01T09:30:00+08:00',
}
const admin = { ...user, id: 1001, role: 'admin', school: null }
const product = { id: 42, title: '机械键盘', condition: 'good', status: 'on_sale', price: 50, cover: null, campus: null, favorite_count: 0 }
const products = { ...page, items: [product], total: 1, pages: 1 }
const overview = {
  user_count: 0, approved_count: 0, pending_review_count: 0, product_count: 0,
  on_sale_count: 0, sold_count: 0, order_count: 0, gmv_total: 0, category_distribution: [],
}
const responses = new Map([
  ['/categories', []], ['/schools', []], ['/admin/schools', []], ['/admin/categories', []],
  ['/recommendations/home', { items: [] }], ['/products/search', page], ['/products', page],
  ['/products/mine', page], ['/favorites/mine', page], ['/orders', page], ['/conversations', page],
  ['/conversations/42/messages', { ...page, can_write: true }], ['/certification/applications/mine', []],
  ['/users/42', { ...user, id: 42, on_sale_count: 0, review_stats: { count: 0, average: null, distribution: {} } }], ['/users/42/reviews', page], ['/users/me', user],
  ['/admin/certifications', page], ['/admin/users', page], ['/admin/products', page],
  ['/admin/logs', page], ['/admin/stats/overview', overview], ['/admin/stats/trend', { days: 7, points: [] }],
])

const diagnostics = []
const jsdomConsole = new VirtualConsole()
jsdomConsole.on('jsdomError', (error) => diagnostics.push(error.message))
const dom = new JSDOM('<div id="root"></div>', {
  url: 'http://localhost/',
  pretendToBeVisual: true,
  virtualConsole: jsdomConsole,
})
const { window } = dom
// jsdom lacks pseudo-element layout, which antd probes for scrollbar sizing.
const getComputedStyle = window.getComputedStyle.bind(window)
window.getComputedStyle = (element) => getComputedStyle(element)
// antd Select schedules work with MessageChannel and leaves its Node ports open.
const NativeMessageChannel = globalThis.MessageChannel
const messageChannels = []
class TestMessageChannel extends NativeMessageChannel {
  constructor() {
    super()
    messageChannels.push(this)
  }
}
const globals = {
  window,
  document: window.document,
  navigator: window.navigator,
  getComputedStyle: window.getComputedStyle.bind(window),
  MessageChannel: TestMessageChannel,
  ResizeObserver: class { observe() {} unobserve() {} disconnect() {} },
  IS_REACT_ACT_ENVIRONMENT: true,
}
for (const name of ['Element', 'Event', 'HTMLElement', 'Node', 'ShadowRoot', 'SVGElement', 'MutationObserver']) {
  globals[name] = window[name]
}
for (const [name, value] of Object.entries(globals)) {
  Object.defineProperty(globalThis, name, { configurable: true, writable: true, value })
}
window.matchMedia = () => ({ matches: false, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} })

try {
  const entry = join(temp, 'entry.ts')
  const exports = routes.map(([, path]) => {
    const name = path.split('/').at(-1)
    const binding = ['StatsPage', 'SchoolManagePage', 'CategoryManagePage'].includes(name) ? 'default as ' + name : name
    return 'export { ' + binding + ' } from ' + JSON.stringify(join(root, 'src/pages', path + '.tsx'))
  })
  await writeFile(entry, [
    ...exports,
    'export { http } from ' + JSON.stringify(join(root, 'src/api/http.ts')),
    'export { useAuthStore } from ' + JSON.stringify(join(root, 'src/stores/authStore.ts')),
    'export { mockLogin, mockResetPassword, mockLogout } from ' + JSON.stringify(join(root, 'src/api/mock/auth.ts')),
    'export { mockGetHomeFeed } from ' + JSON.stringify(join(root, 'src/api/mock/recommendations.ts')),
    'export { allMockProducts, mockSearchProducts } from ' + JSON.stringify(join(root, 'src/api/mock/products.ts')),
    'export { mockCreateConversation, mockListConversations, mockListMessages, mockMarkRead } from ' + JSON.stringify(join(root, 'src/api/mock/conversations.ts')),
    'export { mockGetMe, mockListUserReviews, setMockAuthStatus } from ' + JSON.stringify(join(root, 'src/api/mock/users.ts')),
    'export { mockGetHealth } from ' + JSON.stringify(join(root, 'src/api/mock/system.ts')),
    'export { getHomeFeed } from ' + JSON.stringify(join(root, 'src/api/recommendations.ts')),
    'export { searchProducts } from ' + JSON.stringify(join(root, 'src/api/products.ts')),
    'export { getHealth } from ' + JSON.stringify(join(root, 'src/api/system.ts')),
  ].join('\n'))
  await writeFile(join(temp, 'package.json'), '{"type":"module"}\n')
  await symlink(join(root, 'node_modules'), join(temp, 'node_modules'))
  await build({
    configFile: false, root, logLevel: 'silent', publicDir: false,
    resolve: { preserveSymlinks: true },
    define: { 'import.meta.env.VITE_USE_MOCK': JSON.stringify('false') },
    build: { ssr: entry, outDir: temp, emptyOutDir: false },
  })
  const ui = await import(pathToFileURL(join(temp, 'entry.js')).href)
  const { createRoot } = await import('react-dom/client')
  const { App, ConfigProvider } = await import('antd')
  const locale = (await import('antd/lib/locale/zh_CN.js')).default.default
  const { http, useAuthStore } = ui
  const routeConfig = routes.map(([path, component]) => ({
    path,
    element: React.createElement(ui[component.split('/').at(-1)]),
  }))
  routeConfig.push({ path: '/products/:id', element: React.createElement('p', null, '已进入商品详情路由') })

  const container = document.querySelector('#root')
  const banner = () => container.querySelector('.degraded-banner[role="status"]')
  const button = (text) => [...document.querySelectorAll('button')].find((element) => element.textContent.replace(/\s/g, '') === text)
  const click = (element) => {
    assert.ok(element, '应存在可操作控件')
    return act(async () => { element.click() })
  }
  const originalWarn = console.warn
  const originalError = console.error
  console.warn = (...args) => diagnostics.push(args.join(' '))
  console.error = (...args) => diagnostics.push(args.join(' '))

  async function render(url, exercise, { identity = user, overrides = {} } = {}) {
    const unexpected = []
    http.defaults.adapter = async (config) => {
      const data = await (Object.hasOwn(overrides, config.url) ? overrides[config.url] : responses.get(config.url))
      if (data === undefined) {
        unexpected.push(config.url)
        throw new Error('Unexpected HTTP request: ' + config.url)
      }
      const response = { status: 200, statusText: 'OK', headers: {}, config, data: { code: 0, message: 'ok', data } }
      if (data instanceof Error) {
        response.status = 503
        response.data = { code: 9004, message: data.message, data: null }
        throw new AxiosError(data.message, 'ERR_BAD_RESPONSE', config, {}, response)
      }
      return response
    }
    if (identity) useAuthStore.getState().setAuth('test-token', identity)
    else useAuthStore.getState().clearAuth()
    const router = createMemoryRouter(routeConfig, { initialEntries: [url] })
    const reactRoot = createRoot(container)
    try {
      await act(async () => {
        reactRoot.render(React.createElement(ConfigProvider, { locale },
          React.createElement(App, { component: false }, React.createElement(RouterProvider, { router }))))
      })
      await exercise()
      assert.deepEqual(unexpected, [], url)
      assert.doesNotMatch(container.textContent, /\b(?:undefined|null)\b/, url)
      assert.deepEqual(diagnostics.splice(0), [], url)
    } finally {
      await act(async () => reactRoot.unmount())
      router.dispose()
    }
  }

  try {
    for (const degraded of [true, false, undefined]) {
      await render('/', async () => {
        assert.equal(banner()?.querySelector('p').textContent, degraded ? '向量服务暂不可用，已降级为随机推荐' : undefined)
        const link = container.querySelector('ul[aria-label="推荐商品列表"] a[href="/products/42"]')
        assert.ok(link)
        if (degraded) {
          assert.ok(banner().compareDocumentPosition(container.querySelector('form')) & Node.DOCUMENT_POSITION_FOLLOWING)
          link.focus()
          assert.equal(document.activeElement, link)
          await click(link)
          assert.match(container.textContent, /已进入商品详情路由/)
        }
      }, { overrides: { '/recommendations/home': { items: [product], degraded, degraded_reason: '向量服务暂不可用，已降级为随机推荐' } } })

      await render('/search?q=键盘', async () => {
        assert.equal(banner()?.querySelector('p').textContent, degraded ? '语义搜索暂不可用，已按商品标题进行关键词匹配' : undefined)
        const filter = container.querySelector('#product-search-category')
        assert.ok(filter && !filter.disabled)
        await act(async () => { filter.focus() })
        assert.equal(document.activeElement, filter)
        const link = container.querySelector('ul[aria-label="搜索结果列表"] a[href="/products/42"]')
        await click(link)
        assert.match(container.textContent, /已进入商品详情路由/)
      }, { overrides: { '/products/search': { ...products, degraded, degraded_reason: ' ' } } })
    }

    for (const [url, copy, href] of [
      ['/', '本校暂无推荐商品', '/publish'],
      ['/products', '没有符合筛选条件的在售商品'],
      ['/search?q=无匹配', '没有找到相关商品'],
      ['/my/products', '还没有发布过商品', '/publish'],
      ['/my/favorites', '还没有收藏任何商品', '/products'],
      ['/orders', '还没有买过商品', '/products'],
      ['/chat', '暂无会话', '/products'],
      ['/chat/42', '还没有聊天记录'],
      ['/users/42', '还没有收到评价'],
      ['/admin/certifications', '暂无待审核申请'],
      ['/admin/users', '没有符合条件的用户'],
      ['/admin/products', '没有符合条件的商品'],
      ['/admin/schools', '暂无学校'],
      ['/admin/categories', '暂无分类'],
      ['/admin/stats', '暂无分类分布数据'],
      ['/admin/logs', '暂无操作日志'],
    ]) {
      await render(url, () => {
        assert.ok(container.textContent.includes(copy), copy)
        assert.equal(container.querySelectorAll('[role="alert"]').length, 0)
        if (href) assert.ok(container.querySelector('.state-view--empty a[href="' + href + '"]'))
        if (url === '/') assert.equal(banner(), null, '普通成功空结果只显示空态')
        if (url === '/chat/42') {
          assert.ok(container.querySelector('textarea#chat-window-input'))
          assert.doesNotMatch(container.textContent, /可以先打个招呼/)
          assert.match(container.textContent, /当前暂不可发送，请刷新后重试/)
          assert.ok(button('发送').disabled)
        }
        if (url === '/admin/stats') {
          assert.match(container.textContent, /所选时段暂无趋势数据/)
          assert.equal(container.querySelectorAll('div[role="img"]').length, 0)
        }
      }, { identity: url.startsWith('/admin') ? admin : user })
    }

    await render('/', () => assert.match(container.textContent, /管理员账号无个性化推荐/), { identity: admin })
    await render('/', () => {
      assert.match(banner().textContent, /个性化推荐暂不可用，已为你展示随机推荐商品/)
      assert.ok(container.querySelector('a[href="/products/42"]'))
    }, { overrides: { '/recommendations/home': { items: [product], degraded: true } } })

    const homeUrl = '/recommendations/home'
    const emptyReason = '本次画像存储不可用'
    await render('/', () => {
      assert.match(container.querySelector('.state-view--empty').textContent, /本校暂无推荐商品/)
      assert.equal(banner()?.querySelector('p').textContent, emptyReason)
    }, { overrides: { [homeUrl]: { items: [], degraded: true, degraded_reason: emptyReason } } })

    const oldReason = '旧推荐已降级'
    const homeOverrides = { [homeUrl]: { items: [product], degraded: true, degraded_reason: oldReason } }
    const recommendationLink = () => container.querySelector('ul[aria-label="推荐商品列表"] a[href="/products/42"]')
    await render('/', async () => {
      assert.equal(banner()?.querySelector('p').textContent, oldReason)
      const refresh = Promise.withResolvers()
      homeOverrides[homeUrl] = refresh.promise
      await click(button('换一批'))
      assert.ok(recommendationLink())
      assert.equal(banner()?.querySelector('p').textContent, oldReason)

      await act(async () => { refresh.resolve(new Error('换批暂不可用')) })
      assert.match(container.querySelector('[role="alert"]').textContent, /换批暂不可用/)
      assert.equal(banner(), null)
      const retry = Promise.withResolvers()
      homeOverrides[homeUrl] = retry.promise
      await click(button('重试'))
      assert.ok(container.querySelector('.state-view--loading[aria-busy="true"]'))
      assert.equal(recommendationLink(), null)
      assert.equal(banner(), null)
      assert.doesNotMatch(container.textContent, /旧推荐已降级/)

      await act(async () => { retry.resolve({ items: [product] }) })
      assert.ok(recommendationLink())
      assert.equal(banner(), null)
    }, { overrides: homeOverrides })

    await render('/my/products', async () => {
      await click(button('删除'))
      assert.match(document.querySelector('[role="dialog"]').textContent, /确认删除商品/)
      await click(button('取消'))
    }, { overrides: { '/products/mine': products } })
    const overrides = { '/products/search': new Error('搜索暂不可用') }
    await render('/search?q=键盘', async () => {
      assert.match(container.querySelector('[role="alert"]').textContent, /搜索暂不可用/)
      assert.doesNotMatch(container.textContent, /没有找到相关商品/)
      overrides['/products/search'] = { ...page, degraded: true, degraded_reason: '已切换到标题匹配' }
      await click(button('重试'))
      assert.equal(banner()?.querySelector('p').textContent, '已切换到标题匹配')
      assert.match(container.textContent, /没有找到相关商品/)
    }, { overrides })

    for (const degraded of [true, false]) {
      await render('/profile', async () => {
        await click(button('退出登录'))
        assert.equal(useAuthStore.getState().token, null)
        assert.ok(container.querySelector('h1').textContent.includes('登录'))
        const notices = [...document.querySelectorAll('[role="status"]')].map((node) => node.textContent)
        assert.equal(notices.some((notice) => notice.includes('令牌将在到期后自动失效')), degraded)
      }, { overrides: { '/auth/logout': degraded ? { degraded: true } : {} } })
    }

    const target = { ...user, product_count: 0, order_count: 0 }
    const cases = [
      ['/admin/users', '没有符合条件的用户', '小明', { ...page, items: [target], total: 1, pages: 1 }],
      ['/admin/products', '没有符合条件的商品', '机械键盘', { ...products, items: [{ ...product, seller: user, school }] }],
      ['/admin/logs', '暂无操作日志', '测试管理日志', { ...page, items: [{ id: 1, operator: admin, target_type: 'user', target_label: '测试管理日志', action: 'ban', created_at: user.created_at }], total: 1, pages: 1 }],
      ['/admin/categories', '暂无分类', '示例分类', [{ id: 1, name: '示例分类', status: 'enabled', sort_order: 0, on_sale_count: 0, product_count: 0 }], []],
      ['/admin/schools', '暂无学校', '示例大学', [{ ...school, status: 'enabled', campuses: [] }], []],
    ]
    for (const [url, emptyCopy, rowCopy, populated, emptyResult = page] of cases) {
      const persistent = Array.isArray(emptyResult)
      for (const result of [emptyResult, populated]) {
        const first = Promise.withResolvers()
        const second = Promise.withResolvers()
        const listOverrides = { [url]: first.promise }
        const failure = '列表服务暂不可用'
        const hasEmptyCopy = () => container.textContent.includes(emptyCopy)
        await render(url, async () => {
          assert.equal(hasEmptyCopy(), false, '首次请求待定时隐藏空态')
          assert.ok(container.querySelector('[aria-busy="true"]'))
          await act(async () => { first.resolve(new Error(failure)) })
          const alert = container.querySelector('[role="alert"]')
          assert.ok(alert?.textContent.includes(failure))
          assert.equal(hasEmptyCopy(), false, '读取失败时隐藏空态')
          if (persistent) assert.equal(alert.querySelector('.ant-alert-close-icon'), null)

          listOverrides[url] = second.promise
          const retry = () => button(persistent ? '重试加载' : '重试')
          await click(retry())
          assert.equal(hasEmptyCopy(), false, '重试待定时隐藏空态')
          if (persistent) {
            assert.ok(container.textContent.includes(failure), '重试期间保留读取错误')
            assert.ok(retry())
          }
          await act(async () => { second.resolve(result) })
          assert.equal(hasEmptyCopy(), result === emptyResult)
          assert.equal(container.textContent.includes(rowCopy), result === populated)
          assert.equal(container.querySelector('[role="alert"]'), null)
          assert.equal(retry(), undefined)
        }, { identity: admin, overrides: listOverrides })
      }
    }

    for (const [identity, title] of [
      [{ ...user, auth_status: 'pending' }, '认证审核中'],
      [user, '已通过校园认证'],
      [{ ...user, auth_status: 'rejected' }, '认证被驳回'],
      [{ ...admin, auth_status: 'unverified' }, '管理员账号无需校园认证'],
    ]) {
      await render('/certification', () => {
        assert.equal(container.querySelector('.ant-alert-title')?.textContent, title)
      }, { identity })
    }
    await render('/products/42/edit', () => {
      assert.equal(container.querySelector('.ant-alert-title')?.textContent, '当前状态不可编辑')
    }, { overrides: { '/products/42': { ...product, seller: user, status: 'sold', description: '测试商品', images: [] } } })

    const targetList = (row) => ({ ...page, items: [row], total: 1, pages: 1 })
    const userListUrl = '/admin/users'
    const userStatusUrl = userListUrl + '/1002/status'
    const revokeUrl = userListUrl + '/1002/certification/revoke'
    const userOverrides = { [userListUrl]: targetList(target) }
    await render('/admin/users', async () => {
      for (const [label, endpoint, confirm, updated] of [
        ['封禁', userStatusUrl, '确定', { ...target, status: 'banned' }],
        ['解封', userStatusUrl, '确定', target],
        ['撤销认证', revokeUrl, '确认撤销', { ...target, auth_status: 'unverified' }],
      ]) {
        userOverrides[endpoint] = { ...updated, degraded: true }
        await click(button(label))
        await click(button(confirm))
        assert.equal(banner()?.querySelector('p').textContent, '用户状态已更新，部分关联服务暂不可用', label)
        assert.ok(container.querySelector('input#user-keyword:not(:disabled)'))

        if (endpoint === revokeUrl) {
          const reason = '认证已撤销，聊天会话断开服务暂不可用'
          userOverrides[endpoint] = { ...updated, degraded: true, degraded_reason: reason }
          await click(button(label))
          await click(button(confirm))
          assert.equal(banner()?.querySelector('p').textContent, reason)
        }

        userOverrides[endpoint] = updated
        userOverrides[userListUrl] = targetList(updated)
        await click(button(label))
        await click(button(confirm))
        assert.equal(banner(), null, label)
      }
    }, { identity: admin, overrides: userOverrides })
  } finally {
    console.warn = originalWarn
    console.error = originalError
  }

  const degradedHealth = {
    status: 'degraded',
    checked_at: '2026-09-01T09:30:00+08:00',
    services: {
      mysql: { status: 'up', latency_ms: 3, error: null },
      mongodb: { status: 'up', latency_ms: 5, error: null },
      redis: { status: 'up', latency_ms: 1, error: null },
      chroma: { status: 'down', latency_ms: null, error: '连接超时' },
    },
    embedding: { mode: 'cloud', model: 'qwen3.7-text-embedding-flash', dim: 1024, status: 'up' },
  }
  const timeoutResponses = {
    '/recommendations/home': { items: [], degraded: true },
    '/products/search': { ...page, degraded: true },
    '/health': degradedHealth,
  }
  http.defaults.adapter = async (config) => {
    assert.equal(config.timeout, 15_000, config.url)
    assert.ok(Object.hasOwn(timeoutResponses, config.url), config.url)
    const result = timeoutResponses[config.url]
    return { status: 200, statusText: 'OK', headers: {}, config, data: { code: 0, message: 'ok', data: result } }
  }
  const [feedResult, searchResult, healthResult] = await Promise.all([ui.getHomeFeed(), ui.searchProducts('键盘', {}), ui.getHealth()])
  assert.equal(feedResult.degraded, true)
  assert.equal(searchResult.degraded, true)
  assert.deepEqual(healthResult, degradedHealth)

  const invalidLogout = { status: 401, code: 1001, message: '未登录或令牌无效，请重新登录', data: null }
  const revokedToken = { status: 401, code: 1003, message: '登录已注销，请重新登录', data: null }
  useAuthStore.getState().clearAuth()
  await assert.rejects(ui.mockLogout(), invalidLogout)
  useAuthStore.getState().setAuth('invalid-token', user)
  await assert.rejects(ui.mockLogout(), invalidLogout)
  const originalSession = await ui.mockLogin({ account: 'student02', password: 'Pass1234' })
  useAuthStore.getState().setAuth(originalSession.access_token, originalSession.user)
  const restoredUi = await import(pathToFileURL(join(temp, 'entry.js')).href + '?restored-session')
  assert.equal(restoredUi.useAuthStore.getState().token, originalSession.access_token)
  assert.deepEqual(await restoredUi.mockLogout(), {})
  await assert.rejects(ui.mockLogout(), revokedToken)
  await assert.rejects(ui.mockGetMe({ callerHandlesIdentityErrors: true }), revokedToken)

  const session = await ui.mockLogin({ account: 'student02', password: 'Pass1234' })
  useAuthStore.getState().setAuth(session.access_token, session.user)
  const initial = await ui.mockGetHomeFeed()
  assert.equal(initial.degraded, undefined)
  for (let refresh = 1; refresh <= 3; refresh += 1) {
    const result = await ui.mockGetHomeFeed(true)
    assert.ok(result.items.length > 0)
    assert.equal(result.degraded, refresh === 3 ? true : undefined)
    if (refresh === 3) assert.ok(result.degraded_reason)
  }
  const title = initial.items[0].title
  const normalSearch = await ui.mockSearchProducts(title, {})
  const degradedSearch = await ui.mockSearchProducts('降级' + title, {})
  assert.equal(normalSearch.degraded, undefined)
  assert.equal(degradedSearch.degraded, true)
  assert.ok(degradedSearch.degraded_reason)
  assert.ok(degradedSearch.items.length > 0)
  assert.ok(degradedSearch.items.every((item) => item.title.includes(title)))

  const listEndpoints = [
    (page, page_size) => ui.mockSearchProducts(title, { page, page_size }),
    ui.mockListConversations,
    (page, size) => ui.mockListMessages(501, page, size),
    (page, size) => ui.mockListUserReviews(3002, page, size),
  ]
  await Promise.all(listEndpoints.map(async (list) => {
    const first = await list(1, 100)
    assert.ok(first.total > 0)
    const last = await list(first.total, 1)
    assert.equal(last.items.length, 1)
    assert.equal(last.pages, first.total)
    const beyond = await list(first.total + 1, 1)
    assert.equal(beyond.page, first.total + 1)
    assert.equal(beyond.pages, first.total)
    assert.deepEqual(beyond.items, [])
    await Promise.all([
      ...[0, -1, 1.5].map((page) => assert.rejects(list(page, 20), {
        status: 422, code: 9001,
      })),
      ...[0, -1, 101, 1.5].map((size) => assert.rejects(list(1, size), {
        status: 422, code: 9001,
      })),
    ])
  }))
  const empty = await ui.mockSearchProducts('无此测试商品', { page: 2 })
  assert.deepEqual(empty, { ...page, page: 2 })

  await Promise.all([
    assert.rejects(ui.mockSearchProducts(' ', {}), { status: 422, code: 9001 }),
    assert.rejects(ui.mockCreateConversation(session.user.id), { status: 422, code: 9001 }),
    assert.rejects(ui.mockCreateConversation(999999), { status: 404, code: 9002 }),
    assert.rejects(ui.mockMarkRead(501, 999999), { status: 422, code: 9001 }),
    assert.rejects(ui.mockListUserReviews(9001), { status: 404, code: 9002 }),
  ])

  const match = '召回上限回归样例'
  const pool = ui.allMockProducts()
  const matching = Array.from({ length: 65 }, (_, index) => ({
    ...pool[0], id: 100_000 + index, title: match, status: 'on_sale',
    createdAt: new Date(Date.UTC(2026, 0, 1, 0, 0, index)).toISOString(),
  }))
  pool.push(...matching)
  try {
    const last = await ui.mockSearchProducts(match, { page: 3 })
    assert.equal(last.total, 60)
    assert.equal(last.pages, 3)
    assert.deepEqual(last.items.map(({ id }) => id), matching.slice(-60).reverse().slice(40).map(({ id }) => id))
    assert.equal((await ui.mockSearchProducts('降级' + match, {})).total, 65)
  } finally {
    pool.splice(-matching.length)
  }

  assert.deepEqual(await ui.mockLogout(), {})
  await assert.rejects(ui.mockLogout(), revokedToken)

  const adminSession = await ui.mockLogin({ account: 'admin01', password: 'Pass1234' })
  ui.setMockAuthStatus(adminSession.user.id, 'unverified')
  useAuthStore.getState().setAuth(adminSession.access_token, { ...adminSession.user, auth_status: 'unverified' })
  assert.deepEqual(await ui.mockGetHomeFeed(), { items: [] })
  assert.ok((await ui.mockSearchProducts(title, {})).items.length > 0)
  await assert.rejects(ui.mockListConversations(), { status: 409, code: 9003 })

  const started = Date.now()
  const health = await ui.mockGetHealth()
  assert.match(health.checked_at, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+08:00$/)
  assert.ok(Date.parse(health.checked_at) >= started - 999)
  assert.ok(Date.parse(health.checked_at) <= Date.now())

  for (const username of ['student02', 'unknown_user']) {
    await assert.rejects(ui.mockResetPassword({
      username, reset_channel: 'student_no', reset_value: '0000000000', new_password: 'Next1234',
    }), { status: 422, code: 2004, message: '重置凭证不匹配', data: null })
  }
  console.log('页面状态、降级提示及请求预算、mock 分页、搜索上限、登录和鉴权语义验证通过。')
} finally {
  for (const { port1, port2 } of messageChannels) {
    port1.close()
    port2.close()
  }
  globalThis.MessageChannel = NativeMessageChannel
  window.close()
  await rm(temp, { recursive: true, force: true })
}
