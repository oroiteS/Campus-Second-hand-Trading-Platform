// mock/validator 单进程测试；非浏览器 UI、真实 HTTP、MySQL utf8mb4 或代理验收。
import assert from 'node:assert/strict'
import { mkdtemp, realpath, rm, symlink, writeFile } from 'node:fs/promises'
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
    `export { validateTitle } from ${JSON.stringify(join(root, 'src/utils/validators.ts'))}`,
    `export { allMockProducts, mockCreateProduct, mockUpdateProduct, mockGetProduct } from ${JSON.stringify(join(root, 'src/api/mock/products.ts'))}`,
    `export { allMockOrders, mockCreateOrder, mockGetOrder } from ${JSON.stringify(join(root, 'src/api/mock/orders.ts'))}`,
    `export { mockUploadImage, findMockUpload } from ${JSON.stringify(join(root, 'src/api/mock/uploads.ts'))}`,
    `export { lookupProfileForPublic } from ${JSON.stringify(join(root, 'src/api/mock/users.ts'))}`,
    `export { useAuthStore } from ${JSON.stringify(join(root, 'src/stores/authStore.ts'))}`,
  ].join('\n'))
  await writeFile(join(temp, 'package.json'), '{"type":"module"}\n')
  await symlink(join(root, 'node_modules'), join(temp, 'node_modules'))
  await build({ configFile: false, root, logLevel: 'silent', publicDir: false,
    // 仅测试构建内变异，验证 mock 校验断言可杀死缺陷；不触碰生产文件。
    plugins: process.env.B5_MUTATE_TITLE === '1' ? [{ name: 'test-title-mutant', enforce: 'pre', transform(code, id) {
      if (id === join(root, 'src/api/mock/products.ts')) {
        assert.ok(code.includes('const titleError = validateTitle(body.title)'))
        return code.replace('const titleError = validateTitle(body.title)', 'const titleError = null')
      }
    } }] : [],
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
    const final = await api.mockUpdateProduct(initial.id, { ...body, title: exact50 })
    api.useAuthStore.getState().setAuth('buyer-token', structuredClone(api.lookupProfileForPublic(3001)))
    const deal_place = ' 图书馆\nA ', buyer_remark = ' 请联系\n谢谢 '
    const order = await api.mockCreateOrder({ product_id: final.id, expected_price: final.price, deal_place, buyer_remark })
    assert.equal(order.product.title, exact50)
    assert.equal(order.deal_place, deal_place)
    assert.equal(order.buyer_remark, buyer_remark)
    const loaded = await api.mockGetOrder(order.id)
    assert.equal(loaded.product.title, exact50)
    assert.equal(loaded.deal_place, deal_place)
    assert.equal(loaded.buyer_remark, buyer_remark)
  } finally { globalThis.setTimeout = nativeTimeout }
  console.log('商品标题 validator/mock 创建编辑、订单快照原文测试通过；未覆盖 UI 和真实后端。')
} finally {
  if (resolvedTemp.startsWith(resolvedRoot + sep + 'b5fe-text-test-')) await rm(resolvedTemp, { recursive: true })
}
