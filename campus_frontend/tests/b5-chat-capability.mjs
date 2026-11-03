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
    `export { connectSocket, disconnectSocket } from ${JSON.stringify(join(root, 'src/api/socket.ts'))}`,
  ].join('\n'))
  await build({ configFile: false, root, cacheDir: join(temp, 'dom-cache'), logLevel: 'silent', publicDir: false,
    define: { 'import.meta.env.VITE_USE_MOCK': JSON.stringify('false') },
    plugins: [dayjsPlugin, { name: 'transport-boundary', enforce: 'pre',
      resolveId(id) { if (id === 'socket.io-client') return '\0fake-socket-transport' },
      load(id) { if (id === '\0fake-socket-transport') return 'export function io(...args) { return globalThis.__b5Transport(...args) }' },
    }],
    build: { ssr: domEntry, outDir: domDir, emptyOutDir: false, rolldownOptions: { external: (id) => externalDependency(id) && id !== 'socket.io-client' } },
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
  } finally {
    for (const [key, descriptor] of savedGlobals) { if (descriptor) Object.defineProperty(globalThis, key, descriptor); else delete globalThis[key] }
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
