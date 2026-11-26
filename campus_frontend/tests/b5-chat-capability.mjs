// 包含共享可读资格、隔离 mock SID 与真实聊天页面的 jsdom 测试；不替代真实浏览器或 Socket.IO 验收。
// 本地 Node 支持 TypeScript 类型剥离时：node tests/b5-chat-capability.mjs
// 首个 import 固定 NODE_ENV 默认值：未设置 NODE_ENV 时固定为 development；显式设置仍被尊重（详见 _env.mjs）。
import './_env.mjs'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { mkdtemp, mkdir, realpath, rm, symlink, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import net from 'node:net'
import { dirname, join, resolve, sep } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { build } from 'vite'
import React from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { createConversationListCoordinator, recheckUnknownConversation, useChatUnreadStore as store } from '../src/stores/chatUnreadStore.ts'

const nextTurn = () => new Promise((resolve) => setImmediate(resolve))
function deferred() {
  let resolve
  let reject
  const promise = new Promise((ok, fail) => { resolve = ok; reject = fail })
  return { promise, resolve, reject }
}
// 页面实际消费的协调器：验证状态本体，不只检查 UI 遮罩。
function listItem(id, peer) {
  return { id, peer: { id: peer, display_name: `用户${peer}`, nickname: `用户${peer}`, avatar: null }, unread_count: 2, last_message: null, created_at: '2026-01-01T00:00:00Z' }
}
const page2 = (items) => ({ items, page: 2, page_size: 20, pages: 2, total: 40 })
const msg = (id, peer, message) => ({ conversation_id: id, sender_id: peer, message_id: message, content_type: 'text', content: `消息${message}`, image: null, created_at: '2026-01-01T00:00:00Z' })
// unknown→授权也改变 B 世代：旧列表的 B 不能在授权后继续复用。
store.getState().reset(); store.getState().authorize(1)
const authorizationCoordinator = createConversationListCoordinator()
const unknownRead = authorizationCoordinator.begin(store.getState())
authorizationCoordinator.resolve(unknownRead, page2([listItem(1, 11), listItem(2, 12)]), store.getState())
authorizationCoordinator.message(msg(1, 11, 90), store.getState())
authorizationCoordinator.observe(11, true, 9, store.getState())
store.getState().authorize(2); authorizationCoordinator.reconcile(store.getState())
assert.deepEqual(authorizationCoordinator.view().data.items.map((x) => x.id), [1])
assert.ok(authorizationCoordinator.view().live[1]); assert.ok(authorizationCoordinator.view().presence[1])
assert.equal(authorizationCoordinator.message(msg(2, 12, 91), store.getState()), false)
const newerRequest = authorizationCoordinator.begin(store.getState())
const newestRequest = authorizationCoordinator.begin(store.getState())
assert.equal(authorizationCoordinator.resolve(newestRequest, page2([listItem(1, 11), listItem(2, 12)]), store.getState()), true)
assert.equal(authorizationCoordinator.resolve(newerRequest, page2([listItem(1, 11)]), store.getState()), false)
assert.deepEqual(authorizationCoordinator.view().data.items.map((x) => x.id), [1, 2])

// 与页面相同的真实 store 订阅接线：deny 同步从协调器内存剔除目标。
store.getState().reset(); store.getState().authorize(1); store.getState().authorize(2)
const subscribedCoordinator = createConversationListCoordinator()
const subscribedTicket = subscribedCoordinator.begin(store.getState())
subscribedCoordinator.resolve(subscribedTicket, page2([listItem(1, 11), listItem(2, 12)]), store.getState())
subscribedCoordinator.message(msg(2, 12, 92), store.getState())
subscribedCoordinator.observe(12, true, 10, store.getState())
const unsubscribeCoordinator = store.subscribe((state, previous) => {
  if (state.readableRevision !== previous.readableRevision) subscribedCoordinator.reconcile(state)
})
store.getState().deny(2)
assert.deepEqual(subscribedCoordinator.view().data.items.map((x) => x.id), [1])
assert.equal(subscribedCoordinator.view().live[2], undefined)
assert.equal(subscribedCoordinator.view().presence[2], undefined)
unsubscribeCoordinator()

for (const [a, b] of [[1, 2], [2, 1]]) {
  for (const order of ['deny-before-response', 'response-before-deny']) {
    store.getState().reset()
    store.getState().authorize(a); store.getState().authorize(b)
    store.getState().addOne(a); store.getState().addOne(b)
    const coordinator = createConversationListCoordinator()
    const initial = coordinator.begin(store.getState())
    assert.equal(coordinator.resolve(initial, page2([listItem(a, a + 10), listItem(b, b + 10)]), store.getState()), true)
    coordinator.message(msg(a, a + 10, 100), store.getState())
    coordinator.message(msg(b, b + 10, 101), store.getState())
    coordinator.observe(a + 10, true, 10, store.getState())
    coordinator.observe(b + 10, true, 11, store.getState())
    const old = coordinator.begin(store.getState())
    if (order === 'response-before-deny') coordinator.resolve(old, page2([listItem(a, a + 10), listItem(b, b + 10)]), store.getState())
    store.getState().deny(b)
    coordinator.reconcile(store.getState())
    let view = coordinator.view()
    assert.equal(view.data.page, 2)
    assert.deepEqual(view.data.items.map((x) => x.id), [a])
    assert.ok(view.live[a]); assert.equal(view.live[b], undefined)
    assert.ok(view.presence[a]); assert.equal(view.presence[b], undefined)
    assert.equal(store.getState().counts[b], undefined)
    assert.equal(store.getState().counts[a], 1)
    assert.equal(coordinator.message(msg(b, b + 10, 102), store.getState()), false)
    coordinator.observe(b + 10, false, 12, store.getState())
    assert.equal(coordinator.view().presence[b], undefined)
    store.getState().authorize(b)
    coordinator.reconcile(store.getState())
    if (order === 'deny-before-response') coordinator.resolve(old, page2([listItem(a, a + 10), listItem(b, b + 10)]), store.getState())
    view = coordinator.view()
    assert.deepEqual(view.data.items.map((x) => x.id), [a])
    assert.ok(view.live[a]); assert.equal(view.live[b], undefined)
    assert.ok(view.presence[a]); assert.equal(view.presence[b], undefined)
    // 新世代请求失败不得恢复旧 B；后续成功的权威请求才允许 B 列表项回来。
    const failed = coordinator.begin(store.getState())
    assert.equal(coordinator.fail(failed, store.getState()), true)
    assert.deepEqual(coordinator.view().data.items.map((x) => x.id), [a])
    const fresh = coordinator.begin(store.getState())
    assert.equal(coordinator.resolve(fresh, page2([listItem(a, a + 10), listItem(b, b + 10)]), store.getState()), true)
    view = coordinator.view()
    assert.deepEqual(view.data.items.map((x) => x.id), [a, b])
    assert.ok(view.live[a]); assert.equal(view.live[b], undefined)
    assert.ok(view.presence[a]); assert.equal(view.presence[b], undefined)
    const beforeDisconnect = coordinator.begin(store.getState())
    store.getState().suspend(); coordinator.reconcile(store.getState())
    assert.equal(coordinator.resolve(beforeDisconnect, page2([listItem(a, a + 10)]), store.getState()), false)
    assert.equal(coordinator.view().data, null)
    assert.deepEqual(coordinator.view().live, {})
    assert.deepEqual(coordinator.view().presence, {})
    const beforeSwitch = coordinator.begin(store.getState())
    store.getState().reset(); coordinator.reconcile(store.getState())
    assert.equal(coordinator.resolve(beforeSwitch, page2([listItem(a, a + 10)]), store.getState()), false)
  }
}

// 模拟布局在请求开始时捕获 revision；旧 GET 返回后按同一门禁丢弃并重拉。
async function applySnapshot(request, retry) {
  const revision = store.getState().revision
  const counts = await request.promise
  if (!store.getState().applySnapshot(revision, counts)) retry()
}
store.getState().reset()
store.getState().authorize(91)
const readableBeforeIncrement = store.getState().readableRevision
assert.equal(typeof readableBeforeIncrement, 'number')
store.getState().addOne(91)
assert.equal(store.getState().readableRevision, readableBeforeIncrement)
store.getState().clearOne(91)
assert.equal(store.getState().readableRevision, readableBeforeIncrement)
let retryCount = 0
let oldGet = deferred()
let pendingSnapshot = applySnapshot(oldGet, () => { retryCount += 1 })
store.getState().addOne(91)
oldGet.resolve({})
await pendingSnapshot
assert.equal(store.getState().counts[91], 1)
assert.equal(retryCount, 1)
oldGet = deferred()
pendingSnapshot = applySnapshot(oldGet, () => { retryCount += 1 })
store.getState().clearOne(91)
oldGet.resolve({ 91: 1 })
await pendingSnapshot
assert.equal(store.getState().counts[91], undefined)
assert.equal(retryCount, 2)
// 清零时本地为空，旧服务端快照仍可能包含未读。
oldGet = deferred()
pendingSnapshot = applySnapshot(oldGet, () => { retryCount += 1 })
store.getState().clearOne(91)
oldGet.resolve({ 91: 2 })
await pendingSnapshot
assert.equal(store.getState().counts[91], undefined)
assert.equal(retryCount, 3)
const stableRevision = store.getState().revision
store.getState().authorize(91)
store.getState().addOne(999) // 未授权事件不能改变状态或打断全量请求
assert.equal(store.getState().revision, stableRevision)
assert.equal(store.getState().applySnapshot(stableRevision, { 91: 3 }), true)
assert.equal(store.getState().revision, stableRevision)
assert.equal(store.getState().counts[91], 3)
const beforeDeny = store.getState().revision
store.getState().deny(91)
assert.equal(store.getState().applySnapshot(beforeDeny, { 91: 3 }), false)
const beforeReset = store.getState().revision
store.getState().reset()
assert.equal(store.getState().applySnapshot(beforeReset, { 91: 3 }), false)
assert.deepEqual(store.getState().counts, {})

let current = true
let callbacks = 0
let reads = 0
function check(id, result) {
  recheckUnknownConversation(id, () => { reads += 1; return result.promise }, () => current, () => { callbacks += 1 })
}

// 未知会话 A 重查在途，B 的计数变化不能丢弃 A 的合法结果；成功回调触发权威未读重拉。
for (const operation of ['addOne', 'clearOne']) {
  store.getState().reset()
  store.getState().authorize(2)
  const history = deferred()
  let reloads = 0
  let attempts = 0
  recheckUnknownConversation(1, () => { attempts += 1; return history.promise }, () => true, () => { reloads += 1 })
  await nextTurn()
  store.getState()[operation](2)
  history.resolve('readable')
  await nextTurn()
  assert.equal(store.getState().readable[1], true)
  assert.equal(reloads, 1)
  assert.equal(attempts, 1)
  const revision = store.getState().revision
  assert.equal(store.getState().applySnapshot(revision, { 1: 3 }), true)
  assert.equal(store.getState().counts[1], 3)
}

// A/B 不同会话的授权与拒绝必须隔离；同时在途的合法结果各自落地。
for (const outcome of ['readable', 'not-found']) {
  store.getState().reset()
  const a = deferred(), b = deferred()
  const refreshed = []
  let attempts = 0
  recheckUnknownConversation(101, () => { attempts += 1; return a.promise }, () => true, () => refreshed.push(101))
  recheckUnknownConversation(102, () => { attempts += 1; return b.promise }, () => true, () => refreshed.push(102))
  await nextTurn()
  b.resolve(outcome)
  await nextTurn()
  a.resolve('readable')
  await nextTurn()
  assert.equal(store.getState().readable[101], true)
  assert.equal(store.getState().readable[102], outcome === 'readable')
  assert.deepEqual(refreshed, outcome === 'readable' ? [102, 101] : [101])
  assert.equal(attempts, 2)
}

// 断线清除 A 旧票据；旧响应不能覆盖新票据或删除其去重登记。
store.getState().reset()
const beforeDisconnect = deferred(), afterReconnect = deferred()
let reconnectReads = 0, reconnectRefreshes = 0
recheckUnknownConversation(103, () => beforeDisconnect.promise, () => true, () => { throw new Error('旧连接不得授权') })
await nextTurn()
store.getState().suspend()
recheckUnknownConversation(103, () => { reconnectReads += 1; return afterReconnect.promise }, () => true, () => { reconnectRefreshes += 1 })
await nextTurn()
beforeDisconnect.resolve('readable')
await nextTurn()
recheckUnknownConversation(103, () => { reconnectReads += 1; return Promise.resolve('readable') }, () => true, () => {})
await nextTurn()
assert.equal(reconnectReads, 1)
assert.equal(store.getState().readable[103], undefined)
afterReconnect.resolve('readable')
await nextTurn()
assert.equal(store.getState().readable[103], true)
assert.equal(reconnectRefreshes, 1)

// 未知事件只触发一次重查；404 确证后在途旧 200 和迟到事件均不复活。
store.getState().reset()
let result = deferred()
check(10, result)
check(10, result)
await nextTurn()
assert.equal(reads, 1)
store.getState().deny(10)
result.resolve('readable')
await nextTurn()
assert.equal(store.getState().readable[10], false)
store.getState().addOne(10)
assert.equal(store.getState().counts[10], undefined)
check(10, deferred())
await nextTurn()
assert.equal(reads, 1)
assert.equal(callbacks, 0)

// 新世代历史 200 可恢复；迟到的旧 404 不得覆盖新授权。
store.getState().reset()
result = deferred()
check(11, result)
await nextTurn()
store.getState().authorize(11)
result.resolve('not-found')
await nextTurn()
assert.equal(store.getState().readable[11], true)

// 404 为关闭；网络失败为未知，后续可重新检查。
store.getState().reset()
result = deferred()
check(12, result)
result.resolve('not-found')
await nextTurn()
assert.equal(store.getState().readable[12], false)
store.getState().reset()
result = deferred()
check(13, result)
result.reject(new Error('network'))
await nextTurn()
assert.equal(store.getState().readable[13], undefined)
result = deferred()
check(13, result)
result.resolve('readable')
await nextTurn()
assert.equal(store.getState().readable[13], true)

// 断线/切身份后旧结果无效；清空前已确认的未读不在断线后保留。
store.getState().addOne(13)
assert.equal(store.getState().counts[13], 1)
result = deferred()
check(14, result)
await nextTurn()
store.getState().suspend()
result.resolve('readable')
await nextTurn()
assert.equal(store.getState().readable[14], undefined)
assert.equal(store.getState().counts[13], undefined)
store.getState().reset()
result = deferred()
check(15, result)
current = false
result.resolve('readable')
await nextTurn()
assert.equal(store.getState().readable[15], undefined)

// 两个独立构建上下文模拟同一用户的两个 SID；不把单 Map 覆盖视为多连接。
const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
// 可将已安装依赖目录以只读方式提供给新 worktree；不向共享 node_modules 写缓存。
const dependencies = process.env.B5_NODE_MODULES ?? join(root, 'node_modules')
const temp = await mkdtemp(join(tmpdir(), 'b5fe-chat-test-'))
const resolvedTemp = await realpath(temp)
const resolvedRoot = await realpath(tmpdir())
assert.ok(resolvedTemp.startsWith(resolvedRoot + sep + 'b5fe-chat-test-'))
// Node ESM 不解析 dayjs 插件无扩展名子路径；仅测试 bundle 的外部模块标识规范化。
const dayjsPlugin = {
  name: 'node-dayjs-plugin-extension', enforce: 'pre',
  resolveId(id) {
    if (id.startsWith('dayjs/plugin/') && !id.endsWith('.js')) return { id: `${id}.js`, external: true }
  },
}
const externalDependency = (id) => /^[^./\0]/.test(id) && !id.startsWith('dayjs/plugin/')
const contexts = []
let bootstrapDOM
const originalFetch = Object.getOwnPropertyDescriptor(globalThis, 'fetch')
const originalXHR = Object.getOwnPropertyDescriptor(globalThis, 'XMLHttpRequest')
const originalConnect = net.Socket.prototype.connect
const blockedIO = { fetch: 0, socket: 0, xhr: 0 }
const blockedFetch = async () => { blockedIO.fetch += 1; throw new Error('测试禁止网络 fetch') }
function guardWindowIO(w) {
  const originalOpen = w.XMLHttpRequest.prototype.open
  const windowFetch = Object.getOwnPropertyDescriptor(w, 'fetch')
  w.XMLHttpRequest.prototype.open = function () { blockedIO.xhr += 1; throw new Error('测试禁止网络 XMLHttpRequest') }
  Object.defineProperty(w, 'fetch', { configurable: true, writable: true, value: blockedFetch })
  return () => {
    w.XMLHttpRequest.prototype.open = originalOpen
    if (windowFetch) Object.defineProperty(w, 'fetch', windowFetch)
    else delete w.fetch
  }
}
let restoreBootstrapIO
try {
  globalThis.fetch = blockedFetch
  net.Socket.prototype.connect = function () { blockedIO.socket += 1; throw new Error('测试禁止网络 Socket.connect') }
  // React DOM 的特性探测发生在首次加载 antd 时；先提供 DOM，避免被前面的 SSR 测试固定成无 DOM 环境。
  const { JSDOM: BootstrapDOM } = await import('jsdom')
  bootstrapDOM = new BootstrapDOM('<!doctype html><html><body></body></html>', { url: 'http://localhost/' })
  restoreBootstrapIO = guardWindowIO(bootstrapDOM.window)
  await assert.rejects(globalThis.fetch('http://example.invalid'), /测试禁止网络 fetch/)
  assert.throws(() => new net.Socket().connect({ host: '127.0.0.1', port: 1 }), /测试禁止网络 Socket.connect/)
  assert.throws(() => new bootstrapDOM.window.XMLHttpRequest().open('GET', 'http://example.invalid'), /测试禁止网络 XMLHttpRequest/)
  assert.deepEqual(blockedIO, { fetch: 1, socket: 1, xhr: 1 }, '禁网护栏负控全部生效，含本机连接')
  globalThis.window = bootstrapDOM.window
  globalThis.document = bootstrapDOM.window.document
  globalThis.XMLHttpRequest = bootstrapDOM.window.XMLHttpRequest
  globalThis.getComputedStyle = bootstrapDOM.window.getComputedStyle.bind(bootstrapDOM.window)
  // SSR 运行真实列表组件；测试适配器注入分页数据和既有 presence 状态并捕获子元素 key。
  // 不执行 effect，不证明已挂载客户端中的事件、翻页或 presence 交互。
  const listDir = join(temp, 'list-consumer')
  await mkdir(listDir)
  const listEntry = join(listDir, 'entry.ts')
  await writeFile(listEntry, [
    `export { ConversationListPage } from ${JSON.stringify(join(root, 'src/pages/chat/ConversationListPage.tsx'))}`,
    `export { useChatUnreadStore, createConversationListCoordinator } from ${JSON.stringify(join(root, 'src/stores/chatUnreadStore.ts'))}`,
  ].join('\n'))
  await writeFile(join(listDir, 'package.json'), '{"type":"module"}\n')
  await symlink(dependencies, join(listDir, 'node_modules'))
  await build({ configFile: false, root, cacheDir: join(temp, 'vite-cache'), logLevel: 'silent', publicDir: false,
    plugins: [dayjsPlugin, { name: 'list-consumer-store-adapters', enforce: 'pre',
      resolveId(id) { if (id === 'virtual:list-auth' || id === 'virtual:list-unread' || id === 'virtual:list-query') return '\0' + id },
      load(id) {
        if (id === '\0virtual:list-auth') return `export const useAuthPhase = () => 'student'; export const useAuthStore = selector => selector({identityVersion: globalThis.__listTestIdentity, user: { id: 5 }});`
        if (id === '\0virtual:list-query') return `export const useQueryList = () => ({data: globalThis.__listTestData, loading: false, fetching: false, error: null, retry() {}});`
        if (id === '\0virtual:list-unread') return `import { useChatUnreadStore as real } from ${JSON.stringify(join(root, 'src/stores/chatUnreadStore.ts'))}; export const useChatUnreadStore = Object.assign(selector => selector(real.getState()), {getState: real.getState, subscribe: real.subscribe}); export const createConversationListCoordinator = () => globalThis.__listTestCoordinator;`
      },
      transform(code, id) {
        if (id !== join(root, 'src/pages/chat/ConversationListPage.tsx')) return
        const source = process.env.B5_LIST_BASELINE ? readFileSync(process.env.B5_LIST_BASELINE, 'utf8') : code
        return source.replace("'../../stores/authStore'", "'virtual:list-auth'")
          .replace("'../../stores/chatUnreadStore'", "'virtual:list-unread'")
          .replace("'../../hooks/useQueryList'", "'virtual:list-query'")
          .replace('const [page, setPage] = useState(1)', 'const [page, setPage] = useState(globalThis.__listTestPage)')
          .replace('revision: number }>>({})', 'revision: number }>>(globalThis.__listTestPresence)')
      },
    }],
    build: { ssr: listEntry, outDir: listDir, emptyOutDir: false, rolldownOptions: { external: (id) => externalDependency(id) && !id.startsWith('virtual:') } },
  })
  const list = await import(pathToFileURL(join(listDir, 'entry.js')).href)
  globalThis.__listTestIdentity = 1
  let renderedElement
  function CaptureList() { renderedElement = list.ConversationListPage(); return null }
  function listKey() {
    renderToStaticMarkup(React.createElement(MemoryRouter, null, React.createElement(CaptureList)))
    return renderedElement.key
  }
  const listStore = list.useChatUnreadStore
  listStore.getState().reset()
  listStore.getState().authorize(91)
  listStore.getState().authorize(92)
  globalThis.__listTestPage = 2
  globalThis.__listTestData = { items: [
    { id: 91, peer: { id: 7, display_name: '对端示例', nickname: '示例', avatar: null }, unread_count: 0, last_message: null, created_at: '2026-01-01T00:00:00Z' },
    { id: 92, peer: { id: 8, display_name: '对端乙', nickname: '乙', avatar: null }, unread_count: 1, last_message: null, created_at: '2026-01-01T00:00:00Z' },
  ], page: 2, pages: 2, total: 40, page_size: 20 }
  globalThis.__listTestPresence = { 7: { online: true, observedAt: 1767225600000, revision: listStore.getState().readableRevision } }
  globalThis.__listTestCoordinator = list.createConversationListCoordinator()
  const initialListTicket = globalThis.__listTestCoordinator.begin(listStore.getState())
  globalThis.__listTestCoordinator.resolve(initialListTicket, globalThis.__listTestData, listStore.getState())
  globalThis.__listTestCoordinator.observe(7, true, 1767225600000, listStore.getState())
  globalThis.__listTestCoordinator.observe(8, false, 1767225600000, listStore.getState())
  globalThis.__listTestCoordinator.message(msg(91, 7, 150), listStore.getState())
  function listHtml() { return renderToStaticMarkup(React.createElement(MemoryRouter, null, React.createElement(list.ConversationListPage))) }
  function assertVisibleSecondPage() {
    const html = listHtml()
    assert.ok(html.includes('第 2 / 2 页'))
    assert.ok(html.includes('对端示例'))
    assert.ok(html.includes('最近收到在线信号'))
    assert.ok(html.includes('消息150'))
  }
  const initialKey = listKey()
  if (process.env.B5_LIST_BASELINE) {
    // 指定旧组件时单独验证：B 失权不应改变 A 所在列表的真实 React key。
    listStore.getState().deny(92)
    assert.equal(listKey(), initialKey)
  }
  assertVisibleSecondPage()
  listStore.getState().addOne(91)
  assert.equal(listKey(), initialKey)
  assertVisibleSecondPage()
  listStore.getState().clearOne(91)
  assert.equal(listKey(), initialKey)
  assertVisibleSecondPage()
  listStore.getState().deny(92)
  const denyKey = listKey()
  assert.equal(denyKey, initialKey)
  assertVisibleSecondPage()
  assert.ok(!listHtml().includes('对端乙'))
  listStore.getState().authorize(92)
  assert.equal(listKey(), initialKey)
  assertVisibleSecondPage()
  assert.ok(!listHtml().includes('对端乙'))
  const refreshedList = globalThis.__listTestCoordinator.begin(listStore.getState())
  globalThis.__listTestCoordinator.resolve(refreshedList, globalThis.__listTestData, listStore.getState())
  assert.ok(listHtml().includes('对端乙'))
  assert.ok(!listHtml().includes('最近收到离线信号'))
  assertVisibleSecondPage()
  listStore.getState().deny(91)
  const deniedHtml = listHtml()
  assert.ok(!deniedHtml.includes('对端示例'))
  assert.ok(!deniedHtml.includes('最近收到在线信号'))
  globalThis.__listTestIdentity = 2
  assert.notEqual(listKey(), denyKey)
  delete globalThis.__listTestIdentity
  delete globalThis.__listTestPage
  delete globalThis.__listTestData
  delete globalThis.__listTestPresence
  delete globalThis.__listTestCoordinator

  const entryText = [
    `import ${JSON.stringify(join(root, 'src/api/mock/auth.ts'))}`,
    `export { connectSocket, disconnectSocket, onSocketEvent, emitSocketEvent, WS_EVENTS } from ${JSON.stringify(join(root, 'src/api/socket.ts'))}`,
    `export { mockUploadImage, mockPreviewUpload } from ${JSON.stringify(join(root, 'src/api/mock/uploads.ts'))}`,
    `export { createMockPresenceProbe } from ${JSON.stringify(join(root, 'src/api/mock/socket.ts'))}`,
    `export { findMockConversation, mockListMessages, mockMarkRead } from ${JSON.stringify(join(root, 'src/api/mock/conversations.ts'))}`,
    `export { setMockAuthStatus } from ${JSON.stringify(join(root, 'src/api/mock/users.ts'))}`,
    `export { useAuthStore } from ${JSON.stringify(join(root, 'src/stores/authStore.ts'))}`,
  ].join('\n')
  const user = { id: 1002, username: 'student02', student_no: '2024010102', email: 'x@example.edu.cn', nickname: '小明', display_name: '小明', phone: null, avatar: null, school: { id: 1, name: '示例大学', multi_campus: true }, campus: { id: 1, school_id: 1, name: '东校区' }, role: 'student', auth_status: 'approved', status: 'active', credit_score: null, created_at: '2026-09-01T09:30:00+08:00' }
  const saved = JSON.stringify({ state: { token: 'mock-test-token', user, identityVersion: 1 }, version: 0 })
  globalThis.window = { localStorage: { getItem: (key) => key === 'campus-auth' ? saved : null, setItem() {}, removeItem() {} }, location: { pathname: '/chat', search: '', assign() {} }, alert() {} }
  for (const name of ['sid-a', 'sid-b']) {
    const dir = join(temp, name)
    await mkdir(dir)
    const entry = join(dir, 'entry.ts')
    await writeFile(entry, entryText)
    await writeFile(join(dir, 'package.json'), '{"type":"module"}\n')
    await symlink(dependencies, join(dir, 'node_modules'))
    await build({ configFile: false, root, cacheDir: join(temp, 'vite-cache'), logLevel: 'silent', publicDir: false,
      define: { 'import.meta.env.VITE_USE_MOCK': JSON.stringify('true') },
      plugins: [dayjsPlugin],
      build: { ssr: entry, outDir: dir, emptyOutDir: false, rolldownOptions: { external: externalDependency } },
    })
    const ctx = await import(pathToFileURL(join(dir, 'entry.js')).href)
    ctx.connectSocket('mock-test-token')
    contexts.push(ctx)
  }
  const [a, b] = contexts
  const receivedA = []
  const receivedB = []
  const offA = a.onSocketEvent(a.WS_EVENTS.PRESENCE, (payload) => receivedA.push(payload))
  const offB = b.onSocketEvent(b.WS_EVENTS.PRESENCE, (payload) => receivedB.push(payload))
  const convA = a.findMockConversation(501)
  const convB = b.findMockConversation(501)
  assert.ok(convA && convB)
  // 第一阶段：提交前 pending/suspended/invalidated/断线分别 fail closed。
  let probe = a.createMockPresenceProbe(3001, true)
  convA.historyAuditState = 'pending'
  assert.equal(probe.submit(), false)
  const otherConv = a.findMockConversation(502)
  assert.ok(otherConv)
  otherConv.historyAuditState = 'verified'
  const allowedOther = a.createMockPresenceProbe(3004, true)
  assert.equal(allowedOther.submit(), true)
  assert.equal(allowedOther.deliver(), true)
  receivedA.length = 0
  convA.historyAuditState = 'verified'
  probe = a.createMockPresenceProbe(3001, true)
  a.setMockAuthStatus(3001, 'unverified')
  assert.equal(probe.submit(), false)
  a.setMockAuthStatus(3001, 'approved')
  probe = a.createMockPresenceProbe(3001, true)
  convA.invalidated = true
  assert.equal(probe.submit(), false)
  convA.invalidated = false
  // 另一隔离连接和会话不被错误屏蔽。
  let other = b.createMockPresenceProbe(3001, true)
  assert.equal(other.submit(), true)
  assert.equal(other.deliver(), true)
  assert.equal(receivedB.length, 1)
  // 第二阶段：verified 已提交，再转 pending，合法迟到帧仍可交付。
  probe = a.createMockPresenceProbe(3001, false)
  assert.equal(probe.submit(), true)
  convA.historyAuditState = 'pending'
  assert.equal(probe.deliver(), true)
  assert.deepEqual(receivedA, [{ user_id: 3001, online: false }])
  convA.historyAuditState = 'verified'
  // 提交后切号/断线，不得向旧身份或旧连接交付。
  probe = a.createMockPresenceProbe(3001, true)
  assert.equal(probe.submit(), true)
  a.useAuthStore.getState().setAuth('new-token', { ...user, id: 1009 })
  assert.equal(probe.deliver(), false)
  other = b.createMockPresenceProbe(3001, false)
  assert.equal(other.submit(), true)
  const notYetSubmitted = b.createMockPresenceProbe(3001, true)
  b.disconnectSocket()
  assert.equal(notYetSubmitted.submit(), false)
  assert.equal(other.deliver(), false)
  assert.equal(receivedB.length, 1)
  offA(); offB()

  // 聊天图片关联仅在可读会话有效，pending 禁写但保留读资格。
  a.useAuthStore.getState().setAuth('again-token', user)
  a.connectSocket('again-token')
  globalThis.FileReader = class { result = 'data:image/png;base64,AA=='; readAsDataURL() { queueMicrotask(() => this.onload()) } }
  const image = await a.mockUploadImage(new File(['x'], 'test.png', { type: 'image/png' }), 'image_message')
  const errors = []
  const offErrors = a.onSocketEvent(a.WS_EVENTS.ERROR, (error) => errors.push(error))
  convA.historyAuditState = 'pending'
  const readonlyHistory = await a.mockListMessages(501, 1, 20)
  assert.equal(readonlyHistory.can_write, false)
  assert.ok(readonlyHistory.items.length > 0)
  await assert.rejects(a.mockMarkRead(501), (error) => error.code === 9003 && error.status === 409)
  a.emitSocketEvent(a.WS_EVENTS.SEND, { client_msg_id: 'pending-image', conversation_id: 501, content_type: 'image', content: null, image_id: image.id })
  await new Promise((resolveWait) => setTimeout(resolveWait, 350))
  assert.equal(errors.at(-1)?.code, 9003)
  convA.historyAuditState = 'verified'
  a.emitSocketEvent(a.WS_EVENTS.SEND, { client_msg_id: 'verified-image', conversation_id: 501, content_type: 'image', content: null, image_id: image.id })
  assert.equal(a.mockPreviewUpload(image.id).id, image.id)
  a.setMockAuthStatus(3001, 'unverified')
  assert.throws(() => a.mockPreviewUpload(image.id), (error) => error.code === 9002 && error.status === 404)
  offErrors()
  console.log('聊天资格交错、两隔离 mock SID 的 presence 双阶段与聊天图关联测试通过；不替代真实浏览器与 Socket.IO。')

  // 真实页面及真实 socket 封装：仅替换 Socket.IO 传输及 axios adapter 的 I/O 边界。
  const domDir = join(temp, 'dom-consumer')
  await mkdir(domDir)
  await writeFile(join(domDir, 'package.json'), '{"type":"module"}\n')
  await symlink(dependencies, join(domDir, 'node_modules'))
  const domEntry = join(domDir, 'entry.ts')
  await writeFile(domEntry, [
    `export { ChatWindowPage } from ${JSON.stringify(join(root, 'src/pages/chat/ChatWindowPage.tsx'))}`,
    `export { useAuthStore } from ${JSON.stringify(join(root, 'src/stores/authStore.ts'))}`,
    `export { http } from ${JSON.stringify(join(root, 'src/api/http.ts'))}`,
    `export { connectSocket, disconnectSocket, canRetrySocketIdentity } from ${JSON.stringify(join(root, 'src/api/socket.ts'))}`,
  ].join('\n'))
  await build({ configFile: false, root, cacheDir: join(temp, 'dom-cache'), logLevel: 'silent', publicDir: false,
    define: { 'import.meta.env.VITE_USE_MOCK': JSON.stringify('false') },
    plugins: [dayjsPlugin, { name: 'transport-boundary', enforce: 'pre',
      resolveId(id) { if (id === 'socket.io-client') return '\0fake-socket-transport' },
      load(id) { if (id === '\0fake-socket-transport') return 'export function io(...args) { return globalThis.__b5Transport(...args) }' },
    }],
    build: { ssr: domEntry, outDir: domDir, emptyOutDir: false, rolldownOptions: { external: (id) => externalDependency(id) && id !== 'socket.io-client' } },
  })

  // 第 5 组构建上下文:完整 UserLayout + ConversationListPage + ChatWindowPage(真实挂载执行页面 effect,
  // 非 SSR 取元素);仅替换 Socket.IO 传输与 axios adapter 的 I/O 边界,其余全部走真实实现。
  const layoutDir = join(temp, 'layout-consumer')
  await mkdir(layoutDir)
  await writeFile(join(layoutDir, 'package.json'), '{"type":"module"}\n')
  await symlink(dependencies, join(layoutDir, 'node_modules'))
  const layoutEntry = join(layoutDir, 'entry.ts')
  await writeFile(layoutEntry, [
    `export { UserLayout } from ${JSON.stringify(join(root, 'src/layouts/UserLayout.tsx'))}`,
    `export { ConversationListPage } from ${JSON.stringify(join(root, 'src/pages/chat/ConversationListPage.tsx'))}`,
    `export { ChatWindowPage } from ${JSON.stringify(join(root, 'src/pages/chat/ChatWindowPage.tsx'))}`,
    `export { useAuthStore } from ${JSON.stringify(join(root, 'src/stores/authStore.ts'))}`,
    `export { useChatUnreadStore } from ${JSON.stringify(join(root, 'src/stores/chatUnreadStore.ts'))}`,
    `export { http } from ${JSON.stringify(join(root, 'src/api/http.ts'))}`,
    `export { connectSocket, disconnectSocket, isSocketConnected, canRetrySocketIdentity } from ${JSON.stringify(join(root, 'src/api/socket.ts'))}`,
  ].join('\n'))
  await build({ configFile: false, root, cacheDir: join(temp, 'layout-cache'), logLevel: 'silent', publicDir: false,
    define: { 'import.meta.env.VITE_USE_MOCK': JSON.stringify('false') },
    plugins: [dayjsPlugin, { name: 'layout-transport-boundary', enforce: 'pre',
      resolveId(id) { if (id === 'socket.io-client') return '\0fake-socket-transport' },
      load(id) { if (id === '\0fake-socket-transport') return 'export function io(...args) { return globalThis.__b5Transport(...args) }' },
    }],
    build: { ssr: layoutEntry, outDir: layoutDir, emptyOutDir: false, rolldownOptions: { external: (id) => externalDependency(id) && id !== 'socket.io-client' } },
  })

  // 5c 窗口页用独立构建产物:同 bundle 不同 query 的模块会经共享 chunk 共享 authStore/socket/http
  // 单例(initSocketLifecycle 的 subscribe 与 lifecycleStarted 跨场景存活),独立产物目录保证场景隔离。
  const windowDir = join(temp, 'window-consumer')
  await mkdir(windowDir)
  await writeFile(join(windowDir, 'package.json'), '{"type":"module"}\n')
  await symlink(dependencies, join(windowDir, 'node_modules'))
  const windowEntry = join(windowDir, 'entry.ts')
  await writeFile(windowEntry, [
    `export { UserLayout } from ${JSON.stringify(join(root, 'src/layouts/UserLayout.tsx'))}`,
    `export { ConversationListPage } from ${JSON.stringify(join(root, 'src/pages/chat/ConversationListPage.tsx'))}`,
    `export { ChatWindowPage } from ${JSON.stringify(join(root, 'src/pages/chat/ChatWindowPage.tsx'))}`,
    `export { useAuthStore } from ${JSON.stringify(join(root, 'src/stores/authStore.ts'))}`,
    `export { useChatUnreadStore } from ${JSON.stringify(join(root, 'src/stores/chatUnreadStore.ts'))}`,
    `export { http } from ${JSON.stringify(join(root, 'src/api/http.ts'))}`,
    `export { connectSocket, disconnectSocket, isSocketConnected, canRetrySocketIdentity } from ${JSON.stringify(join(root, 'src/api/socket.ts'))}`,
  ].join('\n'))
  await build({ configFile: false, root, cacheDir: join(temp, 'window-cache'), logLevel: 'silent', publicDir: false,
    define: { 'import.meta.env.VITE_USE_MOCK': JSON.stringify('false') },
    plugins: [dayjsPlugin, { name: 'window-transport-boundary', enforce: 'pre',
      resolveId(id) { if (id === 'socket.io-client') return '\0fake-socket-transport' },
      load(id) { if (id === '\0fake-socket-transport') return 'export function io(...args) { return globalThis.__b5Transport(...args) }' },
    }],
    build: { ssr: windowEntry, outDir: windowDir, emptyOutDir: false, rolldownOptions: { external: (id) => externalDependency(id) && id !== 'socket.io-client' } },
  })

  // 第 4 组构建上下文:mock DEV 造场桥。USE_MOCK=true 走 api/mock 回环;同时把 import.meta.env.DEV
  // 固定为 true 使 connectMockSocket 安装 window.__b5mock(仅测试构建内 define,不改生产源码)。
  // mockGetMe 的调用计数经 transform 注入(探测次数断言),不触碰 src 文件本体。
  const bridgeDir = join(temp, 'mock-bridge')
  await mkdir(bridgeDir)
  await writeFile(join(bridgeDir, 'package.json'), '{"type":"module"}\n')
  await symlink(dependencies, join(bridgeDir, 'node_modules'))
  const bridgeEntry = join(bridgeDir, 'entry.ts')
  await writeFile(bridgeEntry, [
    `import ${JSON.stringify(join(root, 'src/api/mock/auth.ts'))}`,
    `export { useAuthStore } from ${JSON.stringify(join(root, 'src/stores/authStore.ts'))}`,
    `export { connectSocket, disconnectSocket, onSocketConnect, onSocketDisconnect, isSocketConnected, canRetrySocketIdentity } from ${JSON.stringify(join(root, 'src/api/socket.ts'))}`,
    `export { blocklistMockCurrentToken, setMockAccountStatus, setMockAuthStatus } from ${JSON.stringify(join(root, 'src/api/mock/users.ts'))}`,
    `export { serverDisconnect } from ${JSON.stringify(join(root, 'src/api/mock/socket.ts'))}`,
  ].join('\n'))
  await build({ configFile: false, root, cacheDir: join(temp, 'bridge-cache'), logLevel: 'silent', publicDir: false,
    define: { 'import.meta.env.VITE_USE_MOCK': JSON.stringify('true'), 'import.meta.env.DEV': JSON.stringify(true) },
    plugins: [dayjsPlugin, { name: 'bridge-probe-counter', enforce: 'pre',
      transform(code, id) {
        if (id !== join(root, 'src/api/mock/users.ts')) return
        return code.replace(
          'export function mockGetMe(options?: { callerHandlesIdentityErrors?: boolean }): Promise<UserProfile> {',
          'export function mockGetMe(options?: { callerHandlesIdentityErrors?: boolean }): Promise<UserProfile> {\n  globalThis.__b5ProbeCount = (globalThis.__b5ProbeCount ?? 0) + 1',
        )
      },
    }],
    build: { ssr: bridgeEntry, outDir: bridgeDir, emptyOutDir: false, rolldownOptions: { external: externalDependency } },
  })
  // Vite 的生产构建可能改写 NODE_ENV；确保 React 与延迟加载的 renderer 使用同一开发版本。
  process.env.NODE_ENV = 'development'
  const { JSDOM } = await import('jsdom')
  const { act } = React
  const { Routes, Route } = await import('react-router-dom')
  const globalNames = ['window', 'document', 'navigator', 'HTMLElement', 'Element', 'Node', 'getComputedStyle', 'MutationObserver', 'ShadowRoot', 'SVGElement', 'XMLHttpRequest', 'IS_REACT_ACT_ENVIRONMENT', '__b5Transport']
  const savedGlobals = new Map(globalNames.map((key) => [key, Object.getOwnPropertyDescriptor(globalThis, key)]))
  try {
    for (const canWrite of [true, false]) {
      const dom = new JSDOM('<!doctype html><html><body><div id="root"></div></body></html>', { url: 'http://localhost/chat/501' })
      const w = dom.window
      const restoreWindowIO = guardWindowIO(w)
      for (const key of ['window', 'document', 'navigator', 'HTMLElement', 'Element', 'Node', 'MutationObserver', 'ShadowRoot', 'SVGElement', 'XMLHttpRequest']) {
        Object.defineProperty(globalThis, key, { configurable: true, writable: true, value: key === 'window' ? w : w[key] })
      }
      globalThis.getComputedStyle = w.getComputedStyle.bind(w)
      globalThis.IS_REACT_ACT_ENVIRONMENT = true
      w.matchMedia = () => ({ matches: false, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {}, dispatchEvent() { return false } })
      const listeners = new Map(), emissions = [], histories = []
      const transport = {
        on(event, handler) { if (!listeners.has(event)) listeners.set(event, new Set()); listeners.get(event).add(handler); return this },
        off(event, handler) { listeners.get(event)?.delete(handler); return this },
        emit(event, payload) { emissions.push({ event, payload }); return this },
        removeAllListeners() { listeners.clear(); return this },
        disconnect() { return this },
        deliver(event, payload) { const handlers = [...(listeners.get(event) ?? [])]; for (const handler of handlers) handler(payload); return handlers.length },
      }
      globalThis.__b5Transport = () => transport
      const { createRoot } = await import('react-dom/client')
      const app = await import(pathToFileURL(join(domDir, 'entry.js')).href + `?case=${canWrite}`)
      app.useAuthStore.getState().setAuth('isolated-token', user)
      const requests = [], consumedResponses = []
      const responseObserver = app.http.interceptors.response.use((response) => { consumedResponses.push(response.config); return response })
      app.http.defaults.adapter = (config) => {
        requests.push(`${config.method} ${config.url}`)
        const response = (data) => ({ data: { code: 0, message: 'ok', data }, status: 200, statusText: 'OK', headers: {}, config })
        if (config.url === '/conversations/501/messages') {
          const pending = deferred()
          histories.push({ ...pending, response, config })
          return pending.promise
        }
        if (config.url === '/conversations') return Promise.resolve(response({ items: [], page: 1, pages: 1, total: 0, page_size: 100 }))
        throw new Error(`unexpected HTTP request: ${config.method} ${config.url}`)
      }
      app.connectSocket('isolated-token')
      assert.equal(transport.deliver('connect'), 1)
      const reactRoot = createRoot(w.document.getElementById('root'))
      try {
        await act(async () => { reactRoot.render(React.createElement(MemoryRouter, { initialEntries: ['/chat/501'] }, React.createElement(Routes, null, React.createElement(Route, { path: '/chat/:id', element: React.createElement(app.ChatWindowPage) })))); await nextTurn() })
        assert.equal(histories.length, 1, 'H1 发出')
        assert.deepEqual(emissions.filter((item) => item.event === 'conversation:join').map((item) => item.payload), [{ conversation_id: 501 }])
        assert.ok(w.document.body.textContent.includes('消息'), '真实页面已挂载')
        await act(async () => { assert.equal(transport.deliver('message:error', { code: 9003, message: '拒绝', conversation_id: 501 }), 1); await nextTurn() })
        assert.equal(histories.length, 2, '匹配的 JOIN 错误已处理并触发 H2')
        assert.deepEqual(requests.filter((request) => request === 'get /conversations/501/messages'), ['get /conversations/501/messages', 'get /conversations/501/messages'])
        const page = (value) => ({ items: [], page: 1, page_size: 20, pages: 1, total: 0, can_write: value })
        let h1Delivered = false
        histories[0].promise.then(() => { h1Delivered = true })
        await act(async () => { histories[0].resolve(histories[0].response(page(true))); await nextTurn() })
        assert.equal(h1Delivered, true, '旧 H1 adapter promise 已结算')
        assert.ok(consumedResponses.includes(histories[0].config), '旧 H1 已通过真实 axios 响应拦截链')
        assert.equal(w.document.querySelector('textarea'), null, '旧 H1 已回包但没有恢复可写页面')
        assert.equal(emissions.filter((item) => item.event === 'message:send').length, 0)
        await act(async () => { histories[1].resolve(histories[1].response(page(canWrite))); await nextTurn() })
        const textarea = w.document.querySelector('textarea')
        assert.ok(textarea, 'H2 完成后真实输入框可见')
        const emptyStatus = w.document.querySelector('.chat-window > [role="status"]')
        assert.equal(emptyStatus?.textContent, canWrite ? '还没有聊天记录，可以先打个招呼' : '还没有聊天记录')
        assert.equal(w.document.body.textContent.includes('当前暂不可发送，请刷新后重试'), !canWrite)
        const setter = Object.getOwnPropertyDescriptor(w.HTMLTextAreaElement.prototype, 'value').set
        await act(async () => { setter.call(textarea, '确定性交错消息'); textarea.dispatchEvent(new w.Event('input', { bubbles: true })); await nextTurn() })
        const send = w.document.querySelector('button.chat-window__send')
        assert.ok(send)
        assert.equal(send.disabled, !canWrite)
        await act(async () => { send.click(); await nextTurn() })
        const sent = emissions.filter((item) => item.event === 'message:send')
        assert.equal(sent.length, canWrite ? 1 : 0)
        if (canWrite) { assert.equal(sent[0].payload.content, '确定性交错消息'); assert.equal(sent[0].payload.conversation_id, 501); assert.ok(w.document.body.textContent.includes('确定性交错消息')) }
      } finally {
        try {
          await act(async () => { reactRoot.unmount(); await nextTurn() })
          assert.equal(listeners.get('message:error')?.size ?? 0, 0)
        } finally {
          app.disconnectSocket()
          app.http.interceptors.response.eject(responseObserver)
          restoreWindowIO()
          dom.window.close()
        }
      }
    }

    // H0 真实发送 → 用户刷新 H1 → 同 client_msg_id 的写拒绝 → 旧 H1 → 新 H2。
    // 已读资格存在时 9003 不自动重拉；H2 使用页面按钮，断线用真实 connect 回调。
    for (const scenario of ['true', 'false', 'duplicate', 'disconnect', 'switch-user']) {
      const dom = new JSDOM('<!doctype html><html><body><div id="root"></div></body></html>', { url: 'http://localhost/chat/501' })
      const w = dom.window
      const restoreWindowIO = guardWindowIO(w)
      for (const key of ['window', 'document', 'navigator', 'HTMLElement', 'Element', 'Node', 'MutationObserver', 'ShadowRoot', 'SVGElement', 'XMLHttpRequest']) {
        Object.defineProperty(globalThis, key, { configurable: true, writable: true, value: key === 'window' ? w : w[key] })
      }
      globalThis.getComputedStyle = w.getComputedStyle.bind(w)
      globalThis.IS_REACT_ACT_ENVIRONMENT = true
      w.matchMedia = () => ({ matches: false, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {}, dispatchEvent() { return false } })
      const transports = [], emissions = [], histories = [], timeline = [], consumed = []
      globalThis.__b5Transport = () => {
        const listeners = new Map()
        const socket = {
          listeners,
          on(event, handler) { if (!listeners.has(event)) listeners.set(event, new Set()); listeners.get(event).add(handler); return this },
          off(event, handler) { listeners.get(event)?.delete(handler); return this },
          emit(event, payload) { emissions.push({ event, payload }); timeline.push(event); return this },
          removeAllListeners() { listeners.clear(); return this },
          disconnect() { return this },
          deliver(event, payload) { const handlers = [...(listeners.get(event) ?? [])]; timeline.push(`in:${event}`); for (const handler of handlers) handler(payload); return handlers.length },
        }
        transports.push(socket)
        return socket
      }
      const { createRoot } = await import('react-dom/client')
      const app = await import(pathToFileURL(join(domDir, 'entry.js')).href + `?send-case=${scenario}`)
      app.useAuthStore.getState().setAuth('send-token', user)
      const observer = app.http.interceptors.response.use((response) => { consumed.push(response.config); return response })
      app.http.defaults.adapter = (config) => {
        const response = (data) => ({ data: { code: 0, message: 'ok', data }, status: 200, statusText: 'OK', headers: {}, config })
        if (config.url === '/conversations/501/messages') {
          const pending = deferred()
          histories.push({ ...pending, response, config })
          timeline.push(`H${histories.length - 1}`)
          return pending.promise
        }
        if (config.url === '/conversations') return Promise.resolve(response({ items: [], page: 1, pages: 1, total: 0, page_size: 100 }))
        throw new Error(`unexpected HTTP request: ${config.method} ${config.url}`)
      }
      app.connectSocket('send-token')
      const oldSocket = transports[0]
      assert.equal(oldSocket.deliver('connect'), 1)
      const reactRoot = createRoot(w.document.getElementById('root'))
      const page = (canWrite, items = []) => ({ items, page: 1, page_size: 20, pages: 1, total: items.length, can_write: canWrite })
      const sent = () => emissions.filter((item) => item.event === 'message:send')
      const refresh = () => [...w.document.querySelectorAll('button')].find((button) => button.textContent.replace(/\s/g, '') === '刷新会话')
      const input = async (text) => {
        const textarea = w.document.querySelector('textarea')
        assert.ok(textarea)
        const setter = Object.getOwnPropertyDescriptor(w.HTMLTextAreaElement.prototype, 'value').set
        await act(async () => { setter.call(textarea, text); textarea.dispatchEvent(new w.Event('input', { bubbles: true })); await nextTurn() })
      }
      try {
        await act(async () => { reactRoot.render(React.createElement(MemoryRouter, { initialEntries: ['/chat/501'] }, React.createElement(Routes, null, React.createElement(Route, { path: '/chat/:id', element: React.createElement(app.ChatWindowPage) })))); await nextTurn() })
        assert.equal(histories.length, 1, '初始 H0 已发出')
        await act(async () => { histories[0].resolve(histories[0].response(page(true))); await nextTurn() })
        await input('首次真实发送')
        assert.equal(w.document.querySelector('button.chat-window__send').disabled, false, 'H0 可发送正控')
        await act(async () => { w.document.querySelector('button.chat-window__send').click(); await nextTurn() })
        assert.equal(sent().length, 1)
        const payload = sent()[0].payload
        assert.equal(payload.content, '首次真实发送')
        assert.equal(payload.conversation_id, 501)
        assert.ok(payload.client_msg_id)
        assert.ok(w.document.body.textContent.includes('首次真实发送'))
        assert.ok(refresh())
        await act(async () => { refresh().click(); await nextTurn() })
        assert.equal(histories.length, 2, '用户刷新已发出 H1')
        const rejection = { code: 9003, message: '写入被拒绝', conversation_id: 501, client_msg_id: payload.client_msg_id }
        await act(async () => { assert.equal(oldSocket.deliver('message:error', rejection), 1); await nextTurn() })
        assert.equal(histories.length, 2, '已可读时写拒绝不会自动发出 H2')
        assert.ok(w.document.body.textContent.includes('当前暂不可发送'))
        assert.ok(w.document.body.textContent.includes('发送结果待确认'))
        await input('不得自动发送')
        assert.equal(w.document.querySelector('button.chat-window__send').disabled, true)
        if (scenario === 'duplicate') {
          await act(async () => { assert.equal(oldSocket.deliver('message:error', rejection), 1); await nextTurn() })
          assert.equal(sent().length, 1, '重复拒绝不得重发')
        }
        if (scenario === 'disconnect' || scenario === 'switch-user') {
          await act(async () => { app.disconnectSocket(); await nextTurn() })
          assert.equal(oldSocket.deliver('message:error', rejection), 0, '旧连接监听已移除')
        }
        if (scenario === 'switch-user') {
          await act(async () => { app.useAuthStore.getState().setAuth('new-user-token', { ...user, id: 1010 }); await nextTurn() })
          assert.equal(histories.length, 3, '新身份重新挂载并发出自己的历史')
          assert.ok(!w.document.body.textContent.includes('首次真实发送'), '新身份不展示旧消息')
        }
        const staleMessage = { id: 777, sender_id: 1002, content_type: 'text', content: '旧 H1 不得出现', image: null, created_at: '2026-01-01T00:00:00Z', read_at: null }
        await act(async () => { histories[1].resolve(histories[1].response(page(true, [staleMessage]))); await nextTurn() })
        assert.ok(consumed.includes(histories[1].config), '旧 H1 经过真实 axios 响应链')
        assert.ok(!w.document.body.textContent.includes('旧 H1 不得出现'))
        assert.equal(sent().length, 1, '错误、断线或旧响应均不触发自动重发')
        if (scenario === 'disconnect' || scenario === 'switch-user') {
          if (scenario === 'switch-user') {
            await act(async () => { app.connectSocket('new-user-token'); assert.equal(transports[1].deliver('connect'), 1); await nextTurn() })
            assert.equal(histories.length, 4, '新身份连接触发新世代历史')
            await act(async () => { histories[2].resolve(histories[2].response(page(true, [staleMessage]))); await nextTurn() })
            assert.ok(consumed.includes(histories[2].config))
            assert.ok(!w.document.body.textContent.includes('旧 H1 不得出现'))
          } else {
            await act(async () => { app.connectSocket('send-token'); assert.equal(transports[1].deliver('connect'), 1); await nextTurn() })
            assert.equal(histories.length, 3, '真实重连回调发出 H2')
          }
        } else {
          assert.ok(refresh(), '写拒绝后页面提供刷新按钮')
          await act(async () => { refresh().click(); await nextTurn() })
          assert.equal(histories.length, 3, '用户刷新发出 H2')
        }
        const latest = histories.at(-1)
        await act(async () => { latest.resolve(latest.response(page(scenario !== 'false'))); await nextTurn() })
        assert.equal(sent().length, 1, 'H2 不得重发旧乐观消息')
        await input('人工再次发送')
        const send = w.document.querySelector('button.chat-window__send')
        assert.equal(send.disabled, scenario === 'false')
        await act(async () => { send.click(); await nextTurn() })
        assert.equal(sent().length, scenario === 'false' ? 1 : 2)
        if (scenario !== 'false') assert.equal(sent()[1].payload.content, '人工再次发送')
        assert.ok(timeline.indexOf('H0') < timeline.indexOf('message:send'))
        assert.ok(timeline.indexOf('message:send') < timeline.indexOf('H1'))
        assert.ok(timeline.indexOf('H1') < timeline.indexOf('in:message:error'))
        assert.ok(timeline.indexOf('in:message:error') < timeline.indexOf('H2'))
      } finally {
        try {
          await act(async () => { reactRoot.unmount(); await nextTurn() })
          for (const socket of transports) assert.equal(socket.listeners.get('message:error')?.size ?? 0, 0)
        } finally {
          app.disconnectSocket()
          app.http.interceptors.response.eject(observer)
          restoreWindowIO()
          dom.window.close()
        }
      }
    }
    console.log('真实页面 SEND 9003 与旧历史交错：新 true/false、重复拒绝、断线和切号通过。')

    // ---- R8 第 1 组缺口扩展:READ 9003 交错 / H2 失败畸形 / 上传中能力撤回 / 四分支断连 / 完整列表布局联动 ----
    // 公共小工具:新场景独立 JSDOM + fake socket 工厂 + act 内确定性等待。
    const historyPage = (canWrite, items = [], pages = 1) => ({ items, page: 1, page_size: 20, pages, total: items.length, can_write: canWrite })
    const historyMessage = (id, senderId, content) => ({ id, conversation_id: 501, sender_id: senderId, content_type: 'text', content, image: null, created_at: '2026-01-01T00:00:00Z', read_at: null })
    const makeSocket = (emissions) => {
      const listeners = new Map()
      return {
        listeners,
        on(event, handler) { if (!listeners.has(event)) listeners.set(event, new Set()); listeners.get(event).add(handler); return this },
        off(event, handler) { listeners.get(event)?.delete(handler); return this },
        emit(event, payload) { emissions.push({ event, payload }); return this },
        removeAllListeners() { listeners.clear(); return this },
        disconnect() { return this },
        deliver(event, payload) { const handlers = [...(listeners.get(event) ?? [])]; for (const handler of handlers) handler(payload); return handlers.length },
      }
    }
    async function openChatDom(url) {
      const dom = new JSDOM('<!doctype html><html><body><div id="root"></div></body></html>', { url })
      const w = dom.window
      const restoreWindowIO = guardWindowIO(w)
      for (const key of ['window', 'document', 'navigator', 'HTMLElement', 'Element', 'Node', 'MutationObserver', 'ShadowRoot', 'SVGElement', 'XMLHttpRequest']) {
        Object.defineProperty(globalThis, key, { configurable: true, writable: true, value: key === 'window' ? w : w[key] })
      }
      globalThis.getComputedStyle = w.getComputedStyle.bind(w)
      globalThis.IS_REACT_ACT_ENVIRONMENT = true
      w.matchMedia = () => ({ matches: false, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {}, dispatchEvent() { return false } })
      const alerts = []
      w.alert = (message) => alerts.push(String(message))
      if (!w.requestAnimationFrame) w.requestAnimationFrame = (cb) => setTimeout(() => cb(Date.now()), 0)
      return { dom, w, alerts, restoreWindowIO }
    }
    async function waitForInAct(act, label, check, tries = 300) {
      for (let i = 0; i < tries; i += 1) {
        if (check()) return
        await act(async () => { await new Promise((resolveWait) => setTimeout(resolveWait, 10)) })
      }
      assert.ok(check(), label)
    }
    async function typeInto(act, w, text) {
      const textarea = w.document.querySelector('textarea')
      assert.ok(textarea, '真实输入框存在')
      const setter = Object.getOwnPropertyDescriptor(w.HTMLTextAreaElement.prototype, 'value').set
      await act(async () => { setter.call(textarea, text); textarea.dispatchEvent(new w.Event('input', { bubbles: true })); await nextTurn() })
    }
    const findButton = (w, label) => [...w.document.querySelectorAll('button')].find((button) => button.textContent.replace(/\s/g, '') === label)

    // ---- 第 1 组:READ 9003 交错——H1(true) 先发 → 当前会话已读上报 REST 9003 先到 → 旧 H1 晚到 ----
    {
      const { dom, w, restoreWindowIO } = await openChatDom('http://localhost/chat/501')
      const emissions = [], histories = [], reads = []
      const socket = makeSocket(emissions)
      globalThis.__b5Transport = () => socket
      const app = await import(pathToFileURL(join(domDir, 'entry.js')).href + '?read-case=1')
      app.useAuthStore.getState().setAuth('read-token', user)
      app.http.defaults.adapter = (config) => {
        const ok = (data) => ({ data: { code: 0, message: 'ok', data }, status: 200, statusText: 'OK', headers: {}, config })
        if (config.url === '/conversations/501/messages') {
          const pending = deferred()
          histories.push({ ...pending, ok, config })
          return pending.promise
        }
        if (config.method === 'post' && config.url === '/conversations/501/read') {
          const pending = deferred()
          reads.push({ ...pending, config })
          return pending.promise
        }
        if (config.url === '/conversations') return Promise.resolve(ok({ items: [], page: 1, pages: 1, total: 0, page_size: 100 }))
        throw new Error(`unexpected HTTP request: ${config.method} ${config.url}`)
      }
      app.connectSocket('read-token')
      assert.equal(socket.deliver('connect'), 1)
      const { createRoot } = await import('react-dom/client')
      const reactRoot = createRoot(w.document.getElementById('root'))
      try {
        await act(async () => { reactRoot.render(React.createElement(MemoryRouter, { initialEntries: ['/chat/501'] }, React.createElement(Routes, null, React.createElement(Route, { path: '/chat/:id', element: React.createElement(app.ChatWindowPage) })))); await nextTurn() })
        assert.equal(histories.length, 1, '初始 H0 已发出')
        await act(async () => { histories[0].resolve(histories[0].ok(historyPage(true, [historyMessage(7001, 3001, '窗口消息一'), historyMessage(7002, 3001, '窗口消息二')], 2))); await nextTurn() })
        assert.equal(reads.length, 1, 'can_write=true 且窗口非空 → 已读上报已发出')
        assert.equal(emissions.filter((item) => item.event === 'message:send').length, 0)
        await typeInto(act, w, 'READ9003乐观消息')
        await act(async () => { w.document.querySelector('button.chat-window__send').click(); await nextTurn() })
        assert.equal(emissions.filter((item) => item.event === 'message:send').length, 1, '乐观发送 1 条')
        const optimisticId = emissions.find((item) => item.event === 'message:send').payload.client_msg_id
        assert.ok(optimisticId)
        assert.ok(findButton(w, '加载更早消息'), 'pages=2 → 提供加载更早入口')
        // H1 = 「加载更早消息」的历史请求:拒绝前发出、不递增世代,构成「旧 H1 晚到」的被测对象
        await act(async () => { findButton(w, '加载更早消息').click(); await nextTurn() })
        assert.equal(histories.length, 2, '旧 H1(更早分页历史)已发出且悬挂')
        // 当前会话已读上报收到通用写拒绝 9003(REST 409/9003,契约 ErrorEnvelope 含 data 键,真实拦截链)先到
        await act(async () => { reads[0].resolve({ data: { code: 9003, message: '会话当前不可操作，请稍后刷新重试', data: null }, status: 409, statusText: 'Conflict', headers: {}, config: reads[0].config }); await nextTurn() })
        await typeInto(act, w, '资格必须保持关闭')
        assert.equal(w.document.querySelector('button.chat-window__send').disabled, true, '拒绝到达即递增能力世代并清写资格')
        assert.ok(w.document.body.textContent.includes('当前暂不可发送，请刷新后重试'), '中性提示可见')
        assert.ok(w.document.body.textContent.includes('发送结果待确认，请手动核对'), '旧乐观消息转 failed')
        assert.ok(!w.document.body.textContent.includes('发送中…'), '不再展示 pending 态')
        assert.equal(emissions.filter((item) => item.event === 'message:send').length, 1)
        // 旧 H1(true) 晚到:不得恢复资格,也不得渲染被丢弃响应的内容
        await act(async () => { histories[1].resolve(histories[1].ok(historyPage(true, [historyMessage(6999, 3001, '更早的历史消息')], 2))); await nextTurn() })
        assert.ok(!w.document.body.textContent.includes('更早的历史消息'), '旧 H1 响应被整体丢弃')
        assert.equal(w.document.querySelector('button.chat-window__send').disabled, true, '旧 H1 不能恢复资格')
        const pageText = w.document.body.textContent
        for (const forbidden of ['待核验', '封禁', '注销', '对端', '离线', '认证']) {
          assert.ok(!pageText.includes(forbidden), `不得据 9003 推断 pending/对端状态:页面出现「${forbidden}」`)
        }
        // 仅新世代 H2(用户手动刷新)权威成功且 can_write=true + 门禁满足才启用
        assert.ok(findButton(w, '刷新会话'))
        await act(async () => { findButton(w, '刷新会话').click(); await nextTurn() })
        assert.equal(histories.length, 3, '用户刷新发出新世代 H2')
        await act(async () => { histories[2].resolve(histories[2].ok(historyPage(true, [historyMessage(7001, 3001, '窗口消息一'), historyMessage(7002, 3001, '窗口消息二')], 1))); await nextTurn() })
        assert.ok(w.document.querySelector('textarea'))
        await typeInto(act, w, '新世代恢复发送')
        assert.equal(w.document.querySelector('button.chat-window__send').disabled, false, '仅新世代 H2 权威成功且门禁满足才启用')
        assert.ok(!w.document.body.textContent.includes('当前暂不可发送，请刷新后重试'), '中性提示随权威恢复清除')
        await act(async () => { w.document.querySelector('button.chat-window__send').click(); await nextTurn() })
        const sent = emissions.filter((item) => item.event === 'message:send')
        assert.equal(sent.length, 2, '旧乐观消息不自动重发,仅有人工新发送')
        assert.equal(sent[1].payload.content, '新世代恢复发送')
        assert.notEqual(sent[1].payload.client_msg_id, optimisticId, '重发是新 client_msg_id,不复活旧乐观消息')
      } finally {
        try {
          await act(async () => { reactRoot.unmount(); await nextTurn() })
          assert.equal(socket.listeners.get('message:error')?.size ?? 0, 0)
        } finally {
          app.disconnectSocket()
          restoreWindowIO()
          dom.window.close()
        }
      }
    }
    console.log('第 1 组 READ 9003 交错:拒绝先到递增世代清资格、旧 H1 晚到不恢复、仅新世代 H2 权威启用。')

    // ---- 第 2 组:新世代 H2 失败/畸形响应分支——保持禁用、中性提示、无假恢复 ----
    for (const mode of ['http-500', 'network-error', 'missing-data', 'missing-can-write', 'non-bool-can-write']) {
      const { dom, w, restoreWindowIO } = await openChatDom('http://localhost/chat/501')
      const emissions = [], histories = []
      const socket = makeSocket(emissions)
      globalThis.__b5Transport = () => socket
      const app = await import(pathToFileURL(join(domDir, 'entry.js')).href + `?h2-case=${mode}`)
      app.useAuthStore.getState().setAuth('h2-token', user)
      app.http.defaults.adapter = (config) => {
        const ok = (data) => ({ data: { code: 0, message: 'ok', data }, status: 200, statusText: 'OK', headers: {}, config })
        if (config.url === '/conversations/501/messages') {
          const pending = deferred()
          histories.push({ ...pending, ok, config })
          return pending.promise
        }
        if (config.url === '/conversations') return Promise.resolve(ok({ items: [], page: 1, pages: 1, total: 0, page_size: 100 }))
        throw new Error(`unexpected HTTP request: ${config.method} ${config.url}`)
      }
      // 拦截器在请求发起时快照,须在挂载前注册全程响应记录
      const consumed = []
      const consumedObserver = app.http.interceptors.response.use((response) => { consumed.push(response.config); return response })
      app.connectSocket('h2-token')
      assert.equal(socket.deliver('connect'), 1)
      const { createRoot } = await import('react-dom/client')
      const reactRoot = createRoot(w.document.getElementById('root'))
      try {
        await act(async () => { reactRoot.render(React.createElement(MemoryRouter, { initialEntries: ['/chat/501'] }, React.createElement(Routes, null, React.createElement(Route, { path: '/chat/:id', element: React.createElement(app.ChatWindowPage) })))); await nextTurn() })
        await act(async () => { histories[0].resolve(histories[0].ok(historyPage(true, [historyMessage(7101, 3001, '基线消息')]))); await nextTurn() })
        assert.ok(w.document.querySelector('textarea'), 'H0 成功 → 基线可写')
        await act(async () => { findButton(w, '刷新会话').click(); await nextTurn() })
        assert.equal(histories.length, 2, '手动刷新发出新世代 H2')
        if (mode === 'http-500') {
          await act(async () => { histories[1].resolve({ data: { code: 5000, message: '服务端异常', data: null }, status: 500, statusText: 'Server Error', headers: {}, config: histories[1].config }); await nextTurn() })
        } else if (mode === 'network-error') {
          await act(async () => { histories[1].reject(new Error('网络故障注入')); await nextTurn() })
        } else if (mode === 'missing-data') {
          // 畸形 envelope:缺 data 键 → 非 envelope 经真实拦截链原样返回 → 页面按无效数据拒绝(fail closed)
          await act(async () => { histories[1].resolve({ data: { code: 0, message: 'ok' }, status: 200, statusText: 'OK', headers: {}, config: histories[1].config }); await nextTurn() })
          assert.ok(consumed.includes(histories[1].config), '畸形 200 响应经真实 axios 拦截链')
        } else if (mode === 'missing-can-write') {
          await act(async () => { histories[1].resolve(histories[1].ok({ items: [historyMessage(7101, 3001, '基线消息')], page: 1, page_size: 20, pages: 1, total: 1 })); await nextTurn() })
        } else {
          await act(async () => { histories[1].resolve(histories[1].ok({ ...historyPage(false, [historyMessage(7101, 3001, '基线消息')]), can_write: 'yes' })); await nextTurn() })
        }
        if (mode === 'missing-can-write' || mode === 'non-bool-can-write') {
          assert.ok(w.document.querySelector('textarea'), 'can_write 缺失/非 boolean 时数据仍可渲染')
          await typeInto(act, w, 'can_write 异常保持禁用')
          assert.equal(w.document.querySelector('button.chat-window__send').disabled, true, `${mode} → 保持禁用`)
          assert.ok(w.document.body.textContent.includes('当前暂不可发送，请刷新后重试'), `${mode} → 中性提示`)
          assert.equal(w.document.querySelector('.state-view--error'), null, `${mode} → 非错误态(无假恢复也无误报)`)
        } else {
          const expectedError = { 'http-500': '服务端异常', 'network-error': '消息加载失败，请稍后重试', 'missing-data': '消息加载失败，请稍后重试' }
          assert.ok(w.document.querySelector('.state-view--error'), `${mode} → 错误态可见`)
          assert.ok(w.document.body.textContent.includes(expectedError[mode]), `${mode} → 错误文案:${expectedError[mode]}`)
          assert.equal(w.document.querySelector('textarea'), null, `${mode} → 错误态不渲染输入区(无假恢复)`)
          const retry = findButton(w, '重试')
          assert.ok(retry, `${mode} → 错误态提供重试入口`)
          await act(async () => { retry.click(); await nextTurn() })
          assert.equal(histories.length, 3, '重试发出新的权威历史请求')
          await act(async () => { histories[2].resolve(histories[2].ok(historyPage(true, [historyMessage(7101, 3001, '基线消息')]))); await nextTurn() })
          await typeInto(act, w, '重试成功恢复')
          assert.equal(w.document.querySelector('button.chat-window__send').disabled, false, `${mode} → 仅新权威成功才恢复`)
        }
      } finally {
        try {
          await act(async () => { reactRoot.unmount(); await nextTurn() })
          assert.equal(socket.listeners.get('message:error')?.size ?? 0, 0)
        } finally {
          app.http.interceptors.response.eject(consumedObserver)
          app.disconnectSocket()
          restoreWindowIO()
          dom.window.close()
        }
      }
    }
    // 组合 A:多次写拒绝 + 两个在途历史响应乱序 + 畸形 envelope——旧世代响应全部丢弃,最终错误态
    {
      const { dom, w, restoreWindowIO } = await openChatDom('http://localhost/chat/501')
      const emissions = [], histories = [], requests = []
      const socket = makeSocket(emissions)
      globalThis.__b5Transport = () => socket
      const app = await import(pathToFileURL(join(domDir, 'entry.js')).href + '?h2-case=combo-error')
      app.useAuthStore.getState().setAuth('h2-combo-token', user)
      app.http.defaults.adapter = (config) => {
        const ok = (data) => ({ data: { code: 0, message: 'ok', data }, status: 200, statusText: 'OK', headers: {}, config })
        requests.push(`${config.method} ${config.url}`)
        if (config.url === '/conversations/501/messages') {
          const pending = deferred()
          histories.push({ ...pending, ok, config })
          return pending.promise
        }
        if (config.url === '/conversations') return Promise.resolve(ok({ items: [], page: 1, pages: 1, total: 0, page_size: 100 }))
        throw new Error(`unexpected HTTP request: ${config.method} ${config.url}`)
      }
      app.connectSocket('h2-combo-token')
      assert.equal(socket.deliver('connect'), 1)
      const { createRoot } = await import('react-dom/client')
      const reactRoot = createRoot(w.document.getElementById('root'))
      try {
        await act(async () => { reactRoot.render(React.createElement(MemoryRouter, { initialEntries: ['/chat/501'] }, React.createElement(Routes, null, React.createElement(Route, { path: '/chat/:id', element: React.createElement(app.ChatWindowPage) })))); await nextTurn() })
        assert.equal(histories.length, 1, 'H0 悬挂中')
        // 多次错误:两次 JOIN/发送通用写拒绝 9003,各自触发一次新世代补拉(读资格未立时)
        await act(async () => { assert.equal(socket.deliver('message:error', { code: 9003, message: '拒绝一', conversation_id: 501 }), 1); await nextTurn() })
        await act(async () => { assert.equal(socket.deliver('message:error', { code: 9003, message: '拒绝二', conversation_id: 501 }), 1); await nextTurn() })
        assert.equal(histories.length, 3, '多次错误各触发一次新世代历史请求(H0+H1+H2)')
        // 乱序:H2(新世代)先回畸形缺 data,H1(旧世代 true)后回
        await act(async () => { histories[2].resolve({ data: { code: 0, message: 'ok' }, status: 200, statusText: 'OK', headers: {}, config: histories[2].config }); await nextTurn() })
        assert.ok(w.document.querySelector('.state-view--error'), '畸形 H2 → 错误态')
        await act(async () => { histories[1].resolve(histories[1].ok(historyPage(true, [historyMessage(7110, 3001, '乱序旧响应内容')]))); await nextTurn() })
        assert.ok(!w.document.body.textContent.includes('乱序旧响应内容'), '旧世代 H1 响应被丢弃')
        assert.ok(w.document.querySelector('.state-view--error'), '乱序回包不覆盖错误态')
        assert.equal(emissions.filter((item) => item.event === 'message:send').length, 0, '错误/畸形不触发自动重发')
        assert.equal(requests.filter((item) => item === 'get /conversations/501/messages').length, 3)
      } finally {
        try {
          await act(async () => { reactRoot.unmount(); await nextTurn() })
          assert.equal(socket.listeners.get('message:error')?.size ?? 0, 0)
        } finally {
          app.disconnectSocket()
          restoreWindowIO()
          dom.window.close()
        }
      }
    }
    // 组合 B:服务端主动断连('io server disconnect')→ HTTP 权威探测仅 1 次 → 受控重连一次;
    // 断线后所有旧世代历史响应(H0/H1)全部丢弃,仅重连后新世代 H2 可恢复。与第 4 组 mock 造场
    // 共用同一 disconnectedNow 入口,两侧断言行为对齐(reason、canRetrySocketIdentity、探测/重连次数)。
    {
      const { dom, w, alerts, restoreWindowIO } = await openChatDom('http://localhost/chat/501')
      const emissions = [], histories = [], requests = [], transports = []
      globalThis.__b5Transport = () => { const socket = makeSocket(emissions); transports.push(socket); return socket }
      const app = await import(pathToFileURL(join(domDir, 'entry.js')).href + '?h2-case=combo-disconnect')
      app.useAuthStore.getState().setAuth('combo-dc-token', user)
      app.http.defaults.adapter = (config) => {
        const ok = (data) => ({ data: { code: 0, message: 'ok', data }, status: 200, statusText: 'OK', headers: {}, config })
        requests.push(`${config.method} ${config.url}`)
        if (config.url === '/conversations/501/messages') {
          const pending = deferred()
          histories.push({ ...pending, ok, config })
          return pending.promise
        }
        if (config.method === 'get' && config.url === '/users/me') {
          const pending = deferred()
          probeRequests.push({ ...pending, ok, config })
          return pending.promise
        }
        if (config.method === 'post' && config.url === '/conversations/501/read') {
          return Promise.resolve(ok({ conversation_id: 501, unread_count: 0, last_read_message_id: 1 }))
        }
        if (config.url === '/conversations') return Promise.resolve(ok({ items: [], page: 1, pages: 1, total: 0, page_size: 100 }))
        throw new Error(`unexpected HTTP request: ${config.method} ${config.url}`)
      }
      const probeRequests = []
      app.connectSocket('combo-dc-token')
      assert.equal(transports.length, 1)
      assert.equal(transports[0].deliver('connect'), 1)
      const { createRoot } = await import('react-dom/client')
      const reactRoot = createRoot(w.document.getElementById('root'))
      try {
        await act(async () => { reactRoot.render(React.createElement(MemoryRouter, { initialEntries: ['/chat/501'] }, React.createElement(Routes, null, React.createElement(Route, { path: '/chat/:id', element: React.createElement(app.ChatWindowPage) })))); await nextTurn() })
        assert.equal(histories.length, 1, 'H0 悬挂')
        await act(async () => { histories[0].resolve(histories[0].ok(historyPage(true, [], 1))); await nextTurn() })
        // 服务端主动断连(此刻无在途刷新,composer 可见):真实 disconnect 事件触发身份探测
        await act(async () => { assert.equal(transports[0].deliver('disconnect', 'io server disconnect'), 1); await nextTurn() })
        assert.ok(w.document.body.textContent.includes('连接已中断，正在等待恢复'), '断连中性提示')
        assert.equal(app.canRetrySocketIdentity(), true, 'io server disconnect 后身份探测闸门开启')
        await waitForInAct(act, '探测请求已发出', () => probeRequests.length >= 1)
        assert.equal(requests.filter((item) => item === 'get /users/me').length, 1, 'HTTP 权威探测仅 1 次')
        // 探测成功 → 受控重连恰一次;重连回调发出新世代 H2
        await act(async () => { probeRequests[0].resolve(probeRequests[0].ok({ ...user })); await nextTurn() })
        await waitForInAct(act, '受控重连已完成', () => transports.length === 2)
        assert.equal(transports.length, 2, '④语义:探测成功后仅受控重连一次')
        assert.equal(requests.filter((item) => item === 'get /users/me').length, 1, '仍仅探测 1 次,无重复探测')
        assert.deepEqual(alerts, [], '探测成功无错误提示')
        await act(async () => { transports[1].deliver('connect'); await nextTurn() })
        assert.equal(histories.length, 2, '重连回调发出新世代 H2')
        // 第二段断连(io client disconnect,无探测):H2 在途断开 → 响应按旧世代丢弃
        await act(async () => { app.disconnectSocket(); await nextTurn() })
        assert.equal(transports[1].deliver('message:error', { code: 9003, message: '拒绝', conversation_id: 501 }), 0, '断连后旧 transport 监听已拆')
        await act(async () => { histories[1].resolve(histories[1].ok(historyPage(true, [historyMessage(7151, 3001, '断线旧响应B')]))); await nextTurn() })
        assert.ok(!w.document.body.textContent.includes('断线旧响应B'), '在途世代响应在断开后被丢弃')
        // 手动重连 → connect 回调新世代 H3 → 权威恢复
        await act(async () => { app.connectSocket('combo-dc-token'); transports[2].deliver('connect'); await nextTurn() })
        assert.equal(histories.length, 3, '重连回调发出新世代 H3')
        await act(async () => { histories[2].resolve(histories[2].ok(historyPage(true, [historyMessage(7152, 3001, '重连恢复消息')]))); await nextTurn() })
        assert.ok(w.document.body.textContent.includes('重连恢复消息'), '新世代权威响应恢复内容')
        await typeInto(act, w, '重连后可写')
        assert.equal(w.document.querySelector('button.chat-window__send').disabled, false, '重连后新世代恢复可写')
        assert.ok(!w.document.body.textContent.includes('当前暂不可发送，请刷新后重试'), '恢复后中性提示清除')
        await act(async () => { await new Promise((resolveWait) => setTimeout(resolveWait, 50)) })
        assert.equal(requests.filter((item) => item === 'get /users/me').length, 1, '观察窗内无重复探测')
        assert.equal(transports.length, 3, 'io server 断连受控重连一次 + 人工重连一次,无自动重复重连')
      } finally {
        try {
          await act(async () => { reactRoot.unmount(); await nextTurn() })
          for (const socket of transports) assert.equal(socket.listeners.get('message:error')?.size ?? 0, 0)
        } finally {
          app.disconnectSocket()
          restoreWindowIO()
          dom.window.close()
        }
      }
    }
    console.log('第 2 组 H2 失败/畸形:HTTP 500、网络错、缺 data、缺 can_write、非 boolean 及多次错误+乱序、断线探测重连组合均 fail closed。')

    // ---- 第 3 组:图片上传进行中发生能力撤回(9003 / 断线 / 切号)——上传完成不得自动发送 ----
    for (const scenario of ['reject-9003', 'disconnect', 'switch-user']) {
      const { dom, w, alerts, restoreWindowIO } = await openChatDom('http://localhost/chat/501')
      const emissions = [], histories = [], uploads = []
      const socket = makeSocket(emissions)
      globalThis.__b5Transport = () => socket
      const app = await import(pathToFileURL(join(domDir, 'entry.js')).href + `?upload-case=${scenario}`)
      app.useAuthStore.getState().setAuth('upload-token', user)
      app.http.defaults.adapter = (config) => {
        const ok = (data) => ({ data: { code: 0, message: 'ok', data }, status: 200, statusText: 'OK', headers: {}, config })
        if (config.url === '/conversations/501/messages') {
          const pending = deferred()
          histories.push({ ...pending, ok, config })
          return pending.promise
        }
        if (config.method === 'post' && config.url === '/uploads') {
          const pending = deferred()
          uploads.push({ ...pending, ok, config })
          return pending.promise
        }
        if (config.url === '/conversations') return Promise.resolve(ok({ items: [], page: 1, pages: 1, total: 0, page_size: 100 }))
        throw new Error(`unexpected HTTP request: ${config.method} ${config.url}`)
      }
      app.connectSocket('upload-token')
      assert.equal(socket.deliver('connect'), 1)
      const { createRoot } = await import('react-dom/client')
      const reactRoot = createRoot(w.document.getElementById('root'))
      try {
        await act(async () => { reactRoot.render(React.createElement(MemoryRouter, { initialEntries: ['/chat/501'] }, React.createElement(Routes, null, React.createElement(Route, { path: '/chat/:id', element: React.createElement(app.ChatWindowPage) })))); await nextTurn() })
        await act(async () => { histories[0].resolve(histories[0].ok(historyPage(true, [historyMessage(7301, 3001, '基线消息')]))); await nextTurn() })
        await typeInto(act, w, '上传前乐观消息')
        await act(async () => { w.document.querySelector('button.chat-window__send').click(); await nextTurn() })
        assert.equal(emissions.filter((item) => item.event === 'message:send').length, 1, '基线乐观消息已发出')
        // 触发真实图片上传(悬挂)
        const fileInput = w.document.querySelector('input[type="file"]')
        assert.ok(fileInput, '图片选择入口存在')
        const file = new w.File(['x'], 'test.png', { type: 'image/png' })
        Object.defineProperty(fileInput, 'files', { configurable: true, value: { 0: file, length: 1 } })
        await act(async () => { fileInput.dispatchEvent(new w.Event('change', { bubbles: true })); await nextTurn() })
        assert.equal(uploads.length, 1, '图片上传已发出且悬挂')
        assert.ok(findButton(w, '图片').className.includes('ant-btn-loading'), '上传进行中入口处于 loading 态(antd loading 不设 disabled 属性)')
        if (scenario === 'reject-9003') {
          const clientId = emissions.find((item) => item.event === 'message:send').payload.client_msg_id
          await act(async () => { assert.equal(socket.deliver('message:error', { code: 9003, message: '会话当前不可操作，请稍后刷新重试', conversation_id: 501, client_msg_id: clientId }), 1); await nextTurn() })
          assert.ok(w.document.body.textContent.includes('发送结果待确认，请手动核对'), '能力撤回把乐观消息转 failed')
        } else if (scenario === 'disconnect') {
          await act(async () => { app.disconnectSocket(); await nextTurn() })
          assert.ok(w.document.body.textContent.includes('连接已中断，正在等待恢复'), '断线中性提示')
        } else {
          await act(async () => { findButton(w, '刷新会话').click(); await nextTurn() })
          assert.equal(histories.length, 2, '切号前旧世代 H1 悬挂')
          await act(async () => { app.useAuthStore.getState().setAuth('switched-upload-token', { ...user, id: 1010 }); await nextTurn() })
          assert.equal(histories.length, 3, '切号后新身份重挂载并发自己的历史')
        }
        // 上传完成:门禁(世代/资格/连接)拦截,不得自动发送
        await act(async () => { uploads[0].resolve(uploads[0].ok({ id: 88, url: 'data:image/png;base64,AA==' })); await nextTurn() })
        assert.equal(emissions.filter((item) => item.event === 'message:send').length, 1, `${scenario} → 上传完成后不自动发送`)
        if (scenario !== 'switch-user') {
          assert.equal(findButton(w, '图片').disabled, true, `${scenario} → 上传完成后入口保持禁用`)
          assert.ok(w.document.body.textContent.includes('当前暂不可发送，请刷新后重试'), `${scenario} → 中性提示`)
        } else {
          // 旧世代 H1(带旧消息)晚到:旧组件已卸载,响应被丢弃
          await act(async () => { histories[1].resolve(histories[1].ok(historyPage(true, [historyMessage(7301, 3001, '基线消息')]))); await nextTurn() })
          assert.ok(!w.document.body.textContent.includes('基线消息'), '切号后旧世代响应与新身份页面隔离')
          await act(async () => { histories[2].resolve(histories[2].ok(historyPage(true, [historyMessage(7400, 1010, '新身份消息')]))); await nextTurn() })
          assert.ok(w.document.body.textContent.includes('新身份消息'), '新身份权威历史可见')
          assert.equal(emissions.filter((item) => item.event === 'message:send').length, 1, '切号后旧乐观消息不自动重发')
        }
        assert.deepEqual(alerts, [], '能力撤回路径无 alert 类身份推断')
      } finally {
        try {
          await act(async () => { reactRoot.unmount(); await nextTurn() })
          assert.equal(socket.listeners.get('message:error')?.size ?? 0, 0)
        } finally {
          app.disconnectSocket()
          restoreWindowIO()
          dom.window.close()
        }
      }
    }
    console.log('第 3 组上传中能力撤回:9003/断线/切号下上传完成均不自动发送、入口禁用有中性提示、旧乐观消息不重发。')

    // ---- 第 5 组:完整 ConversationListPage + UserLayout 真实挂载联动(执行页面 effect,非 SSR 取元素)----
    const conversationItem = (id, peerId, peerName, unread, lastContent) => ({
      id,
      peer: { id: peerId, display_name: peerName, nickname: peerName, avatar: null },
      unread_count: unread,
      last_message: lastContent == null ? null : { message_id: id * 10 + unread, sender_id: peerId, content_type: 'text', content: lastContent, image: null, created_at: '2026-01-01T00:00:00Z' },
      created_at: '2026-01-01T00:00:00Z',
    })
    const conversationsPageOf = (items) => ({ items, page: 1, page_size: 100, pages: 1, total: items.length })
    const layoutRoutes = (app, initialPath) => React.createElement(MemoryRouter, { initialEntries: [initialPath] },
      React.createElement(Routes, null,
        React.createElement(Route, { element: React.createElement(app.UserLayout) },
          React.createElement(Route, { path: '/chat', element: React.createElement(app.ConversationListPage) }),
          React.createElement(Route, { path: '/chat/:id', element: React.createElement(app.ChatWindowPage) }))))
    // 5a + 5b:列表页断连漏消息 → 重连拉全量;人工刷新(重挂载)与窗口恢复(visibilitychange)。
    {
      const { dom, w, alerts, restoreWindowIO } = await openChatDom('http://localhost/chat')
      const emissions = [], transports = [], convFetches = []
      globalThis.__b5Transport = () => { const socket = makeSocket(emissions); transports.push(socket); return socket }
      const app = await import(pathToFileURL(join(layoutDir, 'entry.js')).href + '?layout-case=list')
      const { createRoot } = await import('react-dom/client')
      app.useChatUnreadStore.getState().reset()
      app.useAuthStore.getState().setAuth('layout-token', user)
      app.disconnectSocket()
      let conversationsData = conversationsPageOf([conversationItem(91, 3001, '对端甲', 2, '历史摘要一'), conversationItem(92, 3004, '对端乙', 0, null)])
      app.http.defaults.adapter = (config) => {
        const ok = (data) => ({ data: { code: 0, message: 'ok', data }, status: 200, statusText: 'OK', headers: {}, config })
        if (config.url === '/conversations') { convFetches.push(config.params?.page_size); return Promise.resolve(ok(conversationsData)) }
        throw new Error(`unexpected HTTP request: ${config.method} ${config.url}`)
      }
      // 连接由挂载时的 initSocketLifecycle 建立(UserLayout 真实生命周期),setup 不手动建连
      const reactRoot = createRoot(w.document.getElementById('root'))
      let remountedRoot = null
      try {
        await act(async () => { reactRoot.render(layoutRoutes(app, '/chat')); await nextTurn() })
        await act(async () => { transports[0].deliver('connect'); await nextTurn() })
        await waitForInAct(act, '列表初始可见', () => w.document.body.textContent.includes('对端甲'))
        // 挂载:列表 effect + layout 全量 + reset 使 lifecycleEpoch 变化引起列表重挂载 = 3 次;
        // connect 事件:layout refresh + 列表 clearLive/retry = 2 次
        assert.equal(convFetches.length, 5, `挂载 3 次 + connect 2 次全量拉取,实际 ${convFetches.length}`)
        assert.ok(convFetches.every((size) => size === 100 || size === 20), 'layout 用近似全量页容量,列表用 20')
        assert.equal(w.document.querySelector('.user-layout__badge')?.textContent, '2', '未读角标来自全量聚合')
        assert.ok(w.document.body.textContent.includes('历史摘要一'))
        // 服务端主动断开(io client disconnect):真实 disconnect 分发入口驱动布局与列表
        await act(async () => { app.disconnectSocket(); await nextTurn() })
        assert.equal(w.document.querySelector('.user-layout__badge'), null, '断开即清空未读(suspend),非假同步')
        // 断连后 suspend 使 lifecycleEpoch 变化,列表页整体重挂载并重新全量拉取(HTTP 维持,非 socket 假同步)
        await waitForInAct(act, '断开后列表重挂载拉取完成', () => convFetches.length >= 6)
        assert.ok(w.document.body.textContent.includes('对端甲'), '断连期间列表 UI 由 HTTP 全量维持')
        // 漏消息:断连后 socket 监听已拆,服务端帧丢失(漏帧不计入任何状态)
        assert.equal(transports[0].deliver('message:new', { conversation_id: 91, sender_id: 3001, message_id: 9100, content: '断连漏帧', content_type: 'text', image: null, created_at: '2026-01-01T00:00:00Z' }), 0, '断连帧丢失')
        assert.ok(!w.document.body.textContent.includes('断连漏帧'), '漏帧不出现也不计数')
        // 重连:layout refresh + 列表 clearLive/retry → 拉到断连期间的服务端状态变化
        conversationsData = conversationsPageOf([conversationItem(91, 3001, '对端甲', 3, '漏掉的消息九'), conversationItem(92, 3004, '对端乙', 0, null)])
        await act(async () => { app.connectSocket('layout-token'); transports[1].deliver('connect'); await nextTurn() })
        await waitForInAct(act, '重连后角标恢复', () => w.document.querySelector('.user-layout__badge')?.textContent === '3')
        assert.ok(w.document.body.textContent.includes('漏掉的消息九'), '重连后列表摘要刷新为漏掉的消息')
        assert.ok(convFetches.length >= 8, `重连触发 layout refresh + 列表 retry 两次全量,实际 ${convFetches.length}`)
        assert.deepEqual(alerts, [], '列表页联动全程无 alert')
        // 5b-1 人工刷新 = 整页重挂载:layout 未读全量 + 列表 effect 重新执行
        const beforeRemount = convFetches.length
        await act(async () => { reactRoot.unmount(); await nextTurn() })
        remountedRoot = createRoot(w.document.getElementById('root'))
        await act(async () => { remountedRoot.render(layoutRoutes(app, '/chat')); await nextTurn() })
        await waitForInAct(act, '重挂载后列表可见', () => w.document.body.textContent.includes('对端甲'))
        assert.equal(w.document.querySelector('.user-layout__badge')?.textContent, '3', '重挂载后角标恢复')
        assert.equal(convFetches.length - beforeRemount, 3, '重挂载执行 layout 全量 + 列表 effect + reset 重挂载列表三次拉取')
        // 5b-2 窗口恢复(visibilitychange):列表 clearLive+retry 与 layout refresh
        Object.defineProperty(w.document, 'visibilityState', { configurable: true, get: () => 'visible' })
        const beforeVisible = convFetches.length
        await act(async () => { w.document.dispatchEvent(new w.Event('visibilitychange')); await nextTurn() })
        await waitForInAct(act, '窗口恢复重拉完成', () => convFetches.length - beforeVisible >= 2)
        assert.equal(convFetches.length - beforeVisible, 2, 'visibilitychange 触发列表 retry + layout refresh')
        assert.ok(w.document.body.textContent.includes('漏掉的消息九'), '窗口恢复后列表数据保持可见')
      } finally {
        try {
          if (remountedRoot) await act(async () => { remountedRoot.unmount(); await nextTurn() })
        } finally {
          app.disconnectSocket()
          restoreWindowIO()
          dom.window.close()
        }
      }
    }
    console.log('第 5a/5b 组完整列表页+布局联动:断连漏帧、重连拉列表/未读刷新 UI、重挂载与 visibilitychange 均触发全量。')

    // 5c:窗口页断连漏消息重连拉历史/能力 + 跨会话未读隔离 + 切号清理与旧世代丢弃
    {
      const { dom, w, alerts, restoreWindowIO } = await openChatDom('http://localhost/chat/501')
      const emissions = [], transports = [], convFetches = [], histories = [], reads = []
      globalThis.__b5Transport = () => { const socket = makeSocket(emissions); transports.push(socket); return socket }
      const app = await import(pathToFileURL(join(windowDir, 'entry.js')).href)
      const { createRoot } = await import('react-dom/client')
      app.useChatUnreadStore.getState().reset()
      app.useAuthStore.getState().setAuth('window-token', user)
      app.disconnectSocket()
      let conversationsData = conversationsPageOf([conversationItem(501, 3001, '对端甲', 2, '窗口前摘要'), conversationItem(502, 3004, '对端乙', 3, null)])
      app.http.defaults.adapter = (config) => {
        const ok = (data) => ({ data: { code: 0, message: 'ok', data }, status: 200, statusText: 'OK', headers: {}, config })
        if (config.url === '/conversations') { convFetches.push(config.params?.page_size); return Promise.resolve(ok(conversationsData)) }
        if (config.url === '/conversations/501/messages') {
          const pending = deferred()
          histories.push({ ...pending, ok, config })
          return pending.promise
        }
        if (config.url === '/conversations/502/messages') return Promise.resolve(ok(historyPage(true, [], 1)))
        if (config.method === 'post' && config.url === '/conversations/501/read') {
          const pending = deferred()
          reads.push({ ...pending, config })
          return pending.promise
        }
        throw new Error(`unexpected HTTP request: ${config.method} ${config.url}`)
      }
      // 连接由挂载时的 initSocketLifecycle 建立(UserLayout 真实生命周期),setup 不手动建连
      const reactRoot = createRoot(w.document.getElementById('root'))
      try {
        await act(async () => { reactRoot.render(layoutRoutes(app, '/chat/501')); await nextTurn() })
        assert.ok(histories.length >= 1, '窗口页挂载即拉历史')
        await act(async () => { histories[0].resolve(histories[0].ok(historyPage(true, [historyMessage(7201, 3001, '窗口基线消息')]))); await nextTurn() })
        await waitForInAct(act, '布局未读全量已聚合', () => w.document.querySelector('.user-layout__badge')?.textContent === '5')
        assert.ok(w.document.querySelector('textarea'), '窗口基线可写')
        // connect 事件 → onConnect(JOIN + refreshHistory)与 layout refresh
        await act(async () => { transports[0].deliver('connect'); await nextTurn() })
        assert.ok(histories.length >= 2, 'connect 触发新世代历史刷新')
        await act(async () => { histories.at(-1).resolve(histories.at(-1).ok(historyPage(true, [historyMessage(7201, 3001, '窗口基线消息')]))); await nextTurn() })
        assert.equal(reads.length, 1, '可读且可写 → 已读上报已发出')
        await act(async () => { reads[0].resolve(reads[0].config && { data: { code: 0, message: 'ok', data: { conversation_id: 501, unread_count: 0, last_read_message_id: 7201 } }, status: 200, statusText: 'OK', headers: {}, config: reads[0].config }); await nextTurn() })
        await waitForInAct(act, '501 已读清零', () => w.document.querySelector('.user-layout__badge')?.textContent === '3')
        // 断连漏帧:监听已拆,对端新消息丢失;UI 保持断开提示与禁写
        await act(async () => { app.disconnectSocket(); await nextTurn() })
        assert.ok(w.document.body.textContent.includes('连接已中断，正在等待恢复'), '窗口断连中性提示')
        assert.equal(w.document.querySelector('.user-layout__badge'), null, '断开清空未读')
        assert.equal(transports[0].deliver('message:new', { conversation_id: 501, sender_id: 3001, message_id: 7299, content: '断线漏掉的消息', content_type: 'text', image: null, created_at: '2026-01-01T00:00:00Z' }), 0, '断连帧丢失')
        // 重连 → 新世代历史含漏掉消息 → 可见 + 可写恢复
        await act(async () => { app.connectSocket('window-token'); transports[1].deliver('connect'); await nextTurn() })
        assert.ok(histories.length >= 3, '重连触发历史刷新')
        await act(async () => { histories.at(-1).resolve(histories.at(-1).ok(historyPage(true, [historyMessage(7300, 3001, '断线漏掉的消息'), historyMessage(7201, 3001, '窗口基线消息')]))); await nextTurn() })
        await waitForInAct(act, '漏掉的消息经权威历史补偿可见', () => w.document.body.textContent.includes('断线漏掉的消息'))
        await typeInto(act, w, '重连恢复发送')
        assert.equal(w.document.querySelector('button.chat-window__send').disabled, false, '重连后能力恢复')
        // 跨会话隔离:502 未知 → 权威重查授权(authorize)而非盲加未读
        await act(async () => { assert.ok(transports[1].deliver('message:new', { conversation_id: 502, sender_id: 3004, message_id: 9200, content: '乙会话帧一', content_type: 'text', image: null, created_at: '2026-01-01T00:00:00Z' }) >= 1); await nextTurn() })
        await waitForInAct(act, '502 经权威重查授权', () => app.useChatUnreadStore.getState().readable[502] === true)
        assert.equal(w.document.querySelector('.user-layout__badge')?.textContent, '5', '授权后由全量对账恢复(501:2+502:3)')
        // 502 已授权 → NEW 增量 +1
        await act(async () => { assert.ok(transports[1].deliver('message:new', { conversation_id: 502, sender_id: 3004, message_id: 9201, content: '乙会话帧二', content_type: 'text', image: null, created_at: '2026-01-01T00:00:00Z' }) >= 1); await nextTurn() })
        assert.equal(w.document.querySelector('.user-layout__badge')?.textContent, '6', '502 增量 +1')
        // 窗口内 NEW(501):气泡可见 + 布局 +1,随后窗口已读上报清零 501 而 502 计数保留(隔离)
        await act(async () => { assert.ok(transports[1].deliver('message:new', { conversation_id: 501, sender_id: 3001, message_id: 7301, content: '窗口新消息', content_type: 'text', image: null, created_at: '2026-01-01T00:00:00Z' }) >= 1); await nextTurn() })
        assert.ok(w.document.body.textContent.includes('窗口新消息'), '窗口内新消息实时可见')
        assert.ok(reads.length >= 2, '窗口 NEW 触发已读上报(重连后 H2 与 NEW 各一次)')
        await act(async () => { reads.at(-1).resolve({ data: { code: 0, message: 'ok', data: { conversation_id: 501, unread_count: 0, last_read_message_id: 7301 } }, status: 200, statusText: 'OK', headers: {}, config: reads.at(-1).config }); await nextTurn() })
        await waitForInAct(act, '501 清零后 502 计数保留', () => w.document.querySelector('.user-layout__badge')?.textContent === '4')
        // 窗口恢复:visibilitychange 走与重连/人工刷新同一权威 refreshHistory 路径
        Object.defineProperty(w.document, 'visibilityState', { configurable: true, get: () => 'visible' })
        const beforeVisible5c = histories.length
        await act(async () => { w.document.dispatchEvent(new w.Event('visibilitychange')); await nextTurn() })
        assert.ok(histories.length >= beforeVisible5c + 1, '窗口页 visibilitychange 触发权威历史刷新')
        await act(async () => { histories.at(-1).resolve(histories.at(-1).ok(historyPage(true, [historyMessage(7300, 3001, '断线漏掉的消息'), historyMessage(7201, 3001, '窗口基线消息')]))); await nextTurn() })
        assert.ok(w.document.body.textContent.includes('断线漏掉的消息'), '窗口恢复后权威内容保持可见')
        // 切号:旧世代响应丢弃、未读清理、新身份独立挂载
        await act(async () => { findButton(w, '刷新会话').click(); await nextTurn() })
        assert.ok(histories.length >= 4, '切号前旧世代 H 悬挂')
        conversationsData = conversationsPageOf([conversationItem(501, 3001, '对端甲', 0, null), conversationItem(502, 3004, '对端乙', 0, null)])
        await act(async () => { app.useAuthStore.getState().setAuth('switched-window-token', { ...user, id: 1010 }); await nextTurn() })
        assert.ok(histories.length >= 5, '切号后新身份重挂载拉自己的历史')
        await act(async () => { histories[histories.length - 2].resolve(histories[histories.length - 2].ok(historyPage(true, [historyMessage(7201, 3001, '窗口基线消息')]))); await nextTurn() })
        assert.ok(!w.document.body.textContent.includes('窗口基线消息'), '切号后旧世代响应被丢弃(旧组件已卸载)')
        await act(async () => { histories.at(-1).resolve(histories.at(-1).ok(historyPage(true, []))); await nextTurn() })
        await waitForInAct(act, '切号后新身份空会话可见', () => w.document.body.textContent.includes('还没有聊天记录'))
        assert.equal(w.document.querySelector('.user-layout__badge'), null, '切号后未读清理(reset + 新身份全量为 0)')
        assert.ok(!w.document.body.textContent.includes('断线漏掉的消息'), '旧身份消息不泄露给新身份')
        assert.deepEqual(alerts, [], '窗口页联动全程无 alert')
      } finally {
        try {
          await act(async () => { reactRoot.unmount(); await nextTurn() })
        } finally {
          app.disconnectSocket()
          restoreWindowIO()
          dom.window.close()
        }
      }
    }
    console.log('第 5c 组完整窗口页+布局联动:断连漏帧重连补偿、跨会话未读隔离与权威重查、切号清理与旧世代丢弃。')
  } finally {
    for (const [key, descriptor] of savedGlobals) { if (descriptor) Object.defineProperty(globalThis, key, descriptor); else delete globalThis[key] }
  }

  // ---- 第 4 组:服务端主动断连四分支造场(学生登录态 + mock DEV 造场桥 window.__b5mock)----
  // ①blocklistCurrentToken→401/1003 ②ban→403/2006 ③setAuthStatus unverified→200+未认证(1004 语义)
  // ④无账号变动→200+正常受控重连一次。mock 主动断连经 registerMockDisconnectListener 注入的
  // disconnectedNow 分发,与真实 socket.on('disconnect') 共用同一入口;第 2 组组合 B 已断言真实路径
  // 的 reason/闸门/探测/重连行为,本组断言 mock 路径行为逐项对齐。
  {
    const savedWindowDescriptor = Object.getOwnPropertyDescriptor(globalThis, 'window')
    const bridgeAlerts = [], bridgeAssigns = [], disconnectReasons = []
    let connectCount = 0
    const waitFor = async (label, check, timeoutMs = 5000) => {
      const deadline = Date.now() + timeoutMs
      while (Date.now() < deadline) {
        if (check()) return
        await new Promise((resolveWait) => setTimeout(resolveWait, 10))
      }
      assert.ok(check(), label)
    }
    globalThis.window = {
      localStorage: { getItem: (key) => key === 'campus-auth' ? saved : null, setItem() {}, removeItem() {} },
      location: { pathname: '/chat', search: '', assign: (url) => bridgeAssigns.push(url) },
      alert: (message) => bridgeAlerts.push(String(message)),
    }
    let bridge
    try {
      // 不带 query 导入:devBridge chunk 反向 import "../entry.js"(裸 URL),带 query 会产生
      // 两份模块实例(两份 mock connections Map),serverDisconnect 将操作不到已登记连接。
      bridge = await import(pathToFileURL(join(bridgeDir, 'entry.js')).href)
      const offDisconnect = bridge.onSocketDisconnect((reason) => disconnectReasons.push(reason))
      const offConnect = bridge.onSocketConnect(() => { connectCount += 1 })
      // 每个分支独立开场景:账号状态归位 → 新令牌登录 → 建连 → 清零计数
      const freshBranch = async (token) => {
        bridge.setMockAuthStatus(1002, 'approved')
        bridge.setMockAccountStatus(1002, 'active')
        bridge.disconnectSocket()
        bridge.useAuthStore.getState().setAuth(token, user)
        bridge.connectSocket(token)
        assert.equal(bridge.isSocketConnected(), true, `${token} 建连成功`)
        await waitFor('DEV 造场桥已安装', () => typeof globalThis.window.__b5mock === 'object')
        // 建连与桥安装完成后清零,使分支断言只度量本分支触发的探测/断连/重连/引导
        globalThis.__b5ProbeCount = 0
        bridgeAlerts.length = 0
        bridgeAssigns.length = 0
        disconnectReasons.length = 0
        connectCount = 0
      }
      const assertStaysDisconnected = (label) => {
        assert.equal(connectCount, 0, `${label} 失败保持断开,无受控重连`)
        assert.equal(bridge.isSocketConnected(), false, `${label} 保持断开`)
      }

      // 分支①:blocklistCurrentToken → 探测 401/1003 → 令牌失效处理(清令牌+提示+跳登录)
      await freshBranch('bridge-token-1')
      globalThis.window.__b5mock.blocklistCurrentToken()
      assert.equal(bridge.serverDisconnect(424242), false, '未登记 userId 断连返回 false')
      assert.deepEqual(disconnectReasons, [], '未登记连接不触发断连分发')
      assert.equal(bridge.serverDisconnect(1002), true, '断开的是目标 userId 对应连接')
      assert.deepEqual(disconnectReasons, ['io server disconnect'], 'socket 断连真实分发(非布尔翻转),reason 与真实路径一致')
      assert.equal(bridge.canRetrySocketIdentity(), true, '①断开后身份探测闸门开启')
      await waitFor('①探测+引导完成', () => globalThis.__b5ProbeCount >= 1 && bridgeAssigns.length > 0)
      assert.equal(globalThis.__b5ProbeCount, 1, '①HTTP 权威探测仅 1 次')
      assert.deepEqual(bridgeAlerts, ['登录已注销，请重新登录'], '①提示文案与 1003 一一对应')
      assert.deepEqual(bridgeAssigns, ['/login'], '①无重复跳转')
      assert.equal(bridge.useAuthStore.getState().token, null, '①令牌已清')
      assertStaysDisconnected('①')
      assert.equal(bridge.serverDisconnect(1002), false, '①连接已注销,重复断连返回 false')
      await new Promise((resolveWait) => setTimeout(resolveWait, 400))
      assert.equal(globalThis.__b5ProbeCount, 1, '①观察窗内无重复自动探测')
      assertStaysDisconnected('①')

      // 分支②:ban(me.id) → 探测 403/2006 → 封禁处理
      await freshBranch('bridge-token-2')
      globalThis.window.__b5mock.ban(1002)
      assert.equal(globalThis.window.__b5mock.serverDisconnect(1002), true)
      assert.deepEqual(disconnectReasons, ['io server disconnect'])
      await waitFor('②探测+引导完成', () => globalThis.__b5ProbeCount >= 1 && bridgeAssigns.length > 0)
      assert.equal(globalThis.__b5ProbeCount, 1, '②HTTP 权威探测仅 1 次')
      assert.deepEqual(bridgeAlerts, ['账号已被封禁'], '②提示文案与 2006 一一对应')
      assert.deepEqual(bridgeAssigns, ['/login'], '②无重复跳转')
      assert.equal(bridge.useAuthStore.getState().token, null, '②令牌已清')
      assertStaysDisconnected('②')

      // 分支③:setAuthStatus(me.id,'unverified') → 探测 200+未认证 → 1004 语义引导认证
      await freshBranch('bridge-token-3')
      globalThis.window.__b5mock.setAuthStatus(1002, 'unverified')
      assert.equal(globalThis.window.__b5mock.serverDisconnect(1002), true)
      assert.deepEqual(disconnectReasons, ['io server disconnect'])
      await waitFor('③探测+引导完成', () => globalThis.__b5ProbeCount >= 1 && bridgeAssigns.length > 0)
      assert.equal(globalThis.__b5ProbeCount, 1, '③HTTP 权威探测仅 1 次')
      assert.deepEqual(bridgeAlerts, ['请先完成校园认证'], '③提示文案与 1004 一一对应')
      assert.equal(bridgeAssigns.length, 1, '③无重复跳转')
      assert.ok(bridgeAssigns[0].startsWith('/certification?from='), '③引导认证页并携带回跳参数')
      assertStaysDisconnected('③')

      // 分支④:无账号变动 → 探测 200+approved → 受控重连恰好一次
      await freshBranch('bridge-token-4')
      assert.equal(globalThis.window.__b5mock.serverDisconnect(1002), true)
      assert.deepEqual(disconnectReasons, ['io server disconnect'])
      assert.equal(bridge.canRetrySocketIdentity(), true)
      await waitFor('④受控重连', () => connectCount >= 1)
      assert.equal(globalThis.__b5ProbeCount, 1, '④HTTP 权威探测仅 1 次')
      assert.equal(connectCount, 1, '④仅重连一次')
      assert.equal(bridge.isSocketConnected(), true, '④重连后在线')
      assert.deepEqual(bridgeAlerts, [], '④无错误提示')
      assert.deepEqual(bridgeAssigns, [], '④无跳转')
      assert.equal(bridge.canRetrySocketIdentity(), false, '④重连后身份探测闸门复位')
      await new Promise((resolveWait) => setTimeout(resolveWait, 400))
      assert.equal(globalThis.__b5ProbeCount, 1, '④观察窗内无重复探测')
      assert.equal(connectCount, 1, '④观察窗内无重复重连')
      offDisconnect()
      offConnect()
      console.log('第 4 组四分支断连造场:①1003 ②2006 ③1004 语义 ④受控重连一次;未登记断连 false、探测各 1 次、无重复跳转/双提示。')
    } finally {
      bridge?.disconnectSocket()
      if (savedWindowDescriptor) Object.defineProperty(globalThis, 'window', savedWindowDescriptor)
      else delete globalThis.window
    }
  }

  assert.deepEqual(blockedIO, { fetch: 1, socket: 1, xhr: 1 }, '除主动负控外不得有网络调用')
  console.log('真实 ChatWindowPage JOIN 9003 / H1 迟到 / H2 true 与 false 的 jsdom 确定性交错通过；全局禁网护栏负控通过。')
} finally {
  try {
    for (const ctx of contexts) ctx.disconnectSocket()
    restoreBootstrapIO?.()
    bootstrapDOM?.window.close()
  } finally {
    net.Socket.prototype.connect = originalConnect
    if (originalFetch) Object.defineProperty(globalThis, 'fetch', originalFetch)
    else delete globalThis.fetch
    if (originalXHR) Object.defineProperty(globalThis, 'XMLHttpRequest', originalXHR)
    else delete globalThis.XMLHttpRequest
    if (resolvedTemp.startsWith(resolvedRoot + sep + 'b5fe-chat-test-')) await rm(resolvedTemp, { recursive: true })
  }
}
