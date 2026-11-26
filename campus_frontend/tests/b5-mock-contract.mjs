// 本测试使用本地 Vite 构建真实 Worker，并在 Node 中模拟消息传递；不是浏览器或恶意文件安全验收。
// 不安装依赖：node tests/b5-mock-contract.mjs
import assert from 'node:assert/strict'
import { mkdtemp, writeFile, readdir, realpath, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { dirname, join, resolve, sep } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { build } from 'vite'

// 只生成测试用 STORE ZIP，不解析不可信文件，也不是 XLSX 安全防护。
function crc32(bytes) {
  let c = 0xffffffff
  for (const b of bytes) {
    c ^= b
    for (let i = 0; i < 8; i += 1) c = (c >>> 1) ^ (0xedb88320 & -(c & 1))
  }
  return (c ^ 0xffffffff) >>> 0
}
function zip(entries) {
  const local = []
  const central = []
  let offset = 0
  for (const [name, content] of entries) {
    const filename = Buffer.from(name)
    const data = Buffer.from(content)
    const crc = crc32(data)
    const head = Buffer.alloc(30)
    head.writeUInt32LE(0x04034b50, 0); head.writeUInt16LE(20, 4); head.writeUInt16LE(0x800, 6)
    head.writeUInt32LE(crc, 14); head.writeUInt32LE(data.length, 18); head.writeUInt32LE(data.length, 22); head.writeUInt16LE(filename.length, 26)
    const cd = Buffer.alloc(46)
    cd.writeUInt32LE(0x02014b50, 0); cd.writeUInt16LE(20, 4); cd.writeUInt16LE(20, 6); cd.writeUInt16LE(0x800, 8)
    cd.writeUInt32LE(crc, 16); cd.writeUInt32LE(data.length, 20); cd.writeUInt32LE(data.length, 24); cd.writeUInt16LE(filename.length, 28); cd.writeUInt32LE(offset, 42)
    local.push(head, filename, data); central.push(cd, filename)
    offset += head.length + filename.length + data.length
  }
  const directory = Buffer.concat(central)
  const end = Buffer.alloc(22)
  end.writeUInt32LE(0x06054b50, 0); end.writeUInt16LE(entries.length, 8); end.writeUInt16LE(entries.length, 10)
  end.writeUInt32LE(directory.length, 12); end.writeUInt32LE(offset, 16)
  return Buffer.concat([...local, directory, end])
}
function escape(value) { return String(value).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;') }
function worksheet(rows) {
  const body = rows.map(([number, cells]) => `<row r="${number}">${cells.map((value, i) => value == null ? '' : `<c r="${String.fromCharCode(65 + i)}${number}" t="inlineStr"><is><t xml:space="preserve">${escape(value)}</t></is></c>`).join('')}</row>`).join('')
  return `<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>${body}</sheetData></worksheet>`
}
function workbook(rows) {
  const main = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
  const rel = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
  const pkg = 'http://schemas.openxmlformats.org/package/2006/relationships'
  return zip([
    ['[Content_Types].xml', '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/></Types>'],
    ['_rels/.rels', `<?xml version="1.0"?><Relationships xmlns="${pkg}"><Relationship Id="rId1" Type="${rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>`],
    ['xl/workbook.xml', `<?xml version="1.0"?><workbook xmlns="${main}" xmlns:r="${rel}"><sheets><sheet name="首表" sheetId="1" r:id="rId1"/><sheet name="忽略" sheetId="2" r:id="rId2"/></sheets></workbook>`],
    ['xl/_rels/workbook.xml.rels', `<?xml version="1.0"?><Relationships xmlns="${pkg}"><Relationship Id="rId1" Type="${rel}/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="${rel}/worksheet" Target="worksheets/sheet2.xml"/></Relationships>`],
    ['xl/worksheets/sheet1.xml', worksheet(rows)],
    ['xl/worksheets/sheet2.xml', worksheet([[1, ['错误表头']]])],
  ])
}

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const temp = await mkdtemp(join(tmpdir(), 'b5fe-mock-test-'))
const resolvedTemp = await realpath(temp)
const resolvedRoot = await realpath(tmpdir())
assert.ok(resolvedTemp.startsWith(resolvedRoot + sep + 'b5fe-mock-test-'))
try {
  await writeFile(join(temp, 'package.json'), '{"type":"module"}\n')
  const entry = join(temp, 'entry.js')
  await writeFile(entry, `export * from ${JSON.stringify(join(root, 'src/api/mock/admin.ts'))};\nexport { mockUploadImage, findMockUpload } from ${JSON.stringify(join(root, 'src/api/mock/uploads.ts'))};\nexport { useAuthStore } from ${JSON.stringify(join(root, 'src/stores/authStore.ts'))};\nexport { MOCK_ACCOUNTS } from ${JSON.stringify(join(root, 'src/api/mock/users.ts'))};\n`)
  await build({ configFile: false, root, logLevel: 'silent', publicDir: false,
    define: { 'import.meta.env.VITE_USE_MOCK': JSON.stringify('true') },
    build: { outDir: temp, emptyOutDir: false, lib: { entry, formats: ['es'], fileName: 'admin' } },
  })
  const asset = (await readdir(join(temp, 'assets'))).find((name) => name.startsWith('schoolImport.worker-') && name.endsWith('.js'))
  assert.ok(asset, '缺少实际 Worker 构建产物')
  const admin = { id: 9001, username: 'admin01', student_no: '9001001', email: 'admin@example.edu.cn', nickname: '管理员', display_name: '管理员', phone: null, avatar: null, school: null, campus: null, role: 'admin', auth_status: 'approved', status: 'active', credit_score: null, created_at: '2026-09-01T08:00:00+08:00' }
  const saved = JSON.stringify({ state: { token: 'mock-test-token', user: admin, identityVersion: 1 }, version: 0 })
  globalThis.window = { localStorage: { getItem: (key) => key === 'campus-auth' ? saved : null, setItem() {}, removeItem() {} }, location: { pathname: '/admin', assign() {} }, alert() {} }
  let workerListener
  let active
  let mode = 'normal'
  let terminated = 0
  globalThis.self = globalThis
  globalThis.addEventListener = (name, handler) => { if (name === 'message') workerListener = handler }
  globalThis.postMessage = (data) => { if (active && !active.dead) active.onmessage?.({ data }) }
  await import(pathToFileURL(join(temp, 'assets', asset)).href)
  globalThis.Worker = class {
    dead = false
    constructor() { if (mode === 'construct-error') throw new Error('worker unavailable') }
    postMessage(file) { if (mode === 'hang') return; active = this; queueMicrotask(() => workerListener({ data: file }).catch(() => this.onerror?.({}))) }
    terminate() { this.dead = true; terminated += 1 }
  }
  const api = await import(pathToFileURL(join(temp, 'admin.js')).href)
  const errorIs = (status, code, message, data) => (error) => {
    assert.deepEqual({ status: error.status, code: error.code, message: error.message, data: error.data }, { status, code, message, data })
    return true
  }
  const fieldError = (field, message) => errorIs(422, 9001, '参数校验失败', { fields: { [field]: message } })
  // 仅 Node 中直接调用受保护 mock；不代表路由守卫允许普通游客到达该路径。
  const authenticatedSchools = await api.listSchools()
  const redirects = []
  window.location.assign = (path) => redirects.push(path)
  window.location.pathname = '/login'
  api.useAuthStore.setState({ token: null, user: null })
  await assert.rejects(api.listSchools(), errorIs(401, 1001, '未登录或令牌无效，请重新登录', null))
  assert.equal(api.useAuthStore.getState().token, null)
  assert.equal(api.useAuthStore.getState().user, null)
  assert.deepEqual(redirects, [])
  window.location.pathname = '/admin'
  api.useAuthStore.setState({ token: 'stale-token-without-user', user: null })
  await assert.rejects(api.createSchool({ name: '', multi_campus: false }), errorIs(401, 1001, '未登录或令牌无效，请重新登录', null))
  assert.equal(api.useAuthStore.getState().token, null)
  assert.equal(api.useAuthStore.getState().user, null)
  assert.deepEqual(redirects, ['/login'])
  api.useAuthStore.setState({ token: 'mock-test-token', user: admin })
  assert.deepEqual(await api.listSchools(), authenticatedSchools)
  const schoolsBefore = await api.listSchools()
  const multi = schoolsBefore.find((school) => school.multi_campus && school.campuses.length)
  const other = schoolsBefore.find((school) => school.id !== multi?.id)
  assert.ok(multi && other)
  const unchanged = JSON.stringify(schoolsBefore)
  const baseSchool = { name: other.name, multi_campus: true, campuses: [] }
  await assert.rejects(api.updateSchool(multi.id, baseSchool), fieldError('campuses', '多校区学校须提交校区，单校区新建不得提交非空校区'))
  await assert.rejects(api.updateSchool(multi.id, { ...baseSchool, campuses: [{ id: 999999, name: 'X' }] }), fieldError('campuses[0].id', '校区必须属于本校且不得重复'))
  await assert.rejects(api.updateSchool(multi.id, { ...baseSchool, campuses: [{ id: multi.campuses[0].id, name: 'X' }, { id: multi.campuses[0].id, name: 'Y' }] }), fieldError('campuses[1].id', '校区必须属于本校且不得重复'))
  await assert.rejects(api.updateSchool(multi.id, { ...baseSchool, campuses: [{ id: multi.campuses[0].id, name: '' }] }), fieldError('campuses[0].name', '校区名称长度须为 1–64 字符'))
  await assert.rejects(api.updateSchool(multi.id, { ...baseSchool, campuses: [{ id: multi.campuses[0].id, name: 'X', status: 'bad' }] }), fieldError('campuses[0].status', '校区状态取值非法'))
  await assert.rejects(api.updateSchool(multi.id, { name: other.name, multi_campus: false, campuses: [{ id: multi.campuses[0].id, name: 'X' }] }), fieldError('merge_campus_id', '请选择本次提交的保留校区'))
  await assert.rejects(api.updateSchool(999999, baseSchool), errorIs(404, 9002, '资源不存在', null))
  await assert.rejects(api.updateSchool(multi.id, { name: other.name, multi_campus: true, campuses: multi.campuses }), errorIs(409, 9003, '学校名称已存在', null))
  assert.equal(JSON.stringify(await api.listSchools()), unchanged)
  for (const [query, field, message] of [
    [{ page: 'x' }, 'page', '页码必须为整数'], [{ page: 0 }, 'page', '页码不得小于 1'],
    [{ page_size: 'x' }, 'page_size', '每页条数必须为整数'], [{ page_size: 0 }, 'page_size', '每页条数不得小于 1'],
    [{ page_size: 101 }, 'page_size', '每页条数不得大于 100'],
  ]) await assert.rejects(api.listAdminUsers(query), fieldError(field, message))
  assert.equal((await api.listAdminUsers({ page: '', page_size: '' })).page, 1)
  assert.equal((await api.listAdminUsers({ page: '2', page_size: '1' })).page_size, 1)
  const goodImage = new File(['test'], 'good.png', { type: 'image/png' })
  for (const [purpose, message] of [['product', '管理员无交易能力，不能上传商品图片'], ['image_message', '管理员无交易能力，不能上传聊天图片']]) {
    await assert.rejects(api.mockUploadImage(goodImage, purpose), errorIs(409, 9003, message, null))
  }
  const student = api.MOCK_ACCOUNTS.find((account) => account.profile.role === 'student' && account.profile.auth_status === 'approved' && account.profile.status === 'active')
  assert.ok(student)
  api.useAuthStore.setState({ user: { ...student.profile }, token: 'mock-test-token' })
  await assert.rejects(api.mockUploadImage(goodImage, 'bad'), fieldError('purpose', '上传用途无效，仅支持 product / image_message'))
  await assert.rejects(api.mockUploadImage(new File(['x'], 'bad.txt', { type: 'text/plain' }), 'product'), fieldError('file', '图片仅支持 jpg / png / webp 格式'))
  globalThis.FileReader = class { readAsDataURL() { this.result = 'data:image/png;base64,dGVzdA=='; this.onload() } }
  const uploaded = await api.mockUploadImage(goodImage, 'product')
  assert.equal(uploaded.id, 90001, '错误上传不得消耗 ID 或写注册表')
  assert.ok(api.findMockUpload(uploaded.id))
  api.useAuthStore.setState({ user: admin, token: 'mock-test-token' })
  const csv = await api.importSchools(new File(['\ufeff学校名称,是否多校区,校区名称\nCSV测试校,否,\n示例大学,否,'], 'test.csv'))
  assert.equal(csv.success_count, 1)
  assert.deepEqual(csv.failures.map((failure) => failure.row), [3])
  const beforeBadCsv = (await api.listSchools()).length
  await assert.rejects(api.importSchools(new File(['"学校名称,是否多校区,校区名称"\n错误,否,'], 'bad.csv')), (error) => error.code === 6001)
  assert.equal((await api.listSchools()).length, beforeBadCsv)
  const header = ['学校名称', '是否多校区', '校区名称']
  const file = (rows) => new File([workbook(rows)], 'test.xlsx')
  const mixed = await api.importSchools(file([[1, header], [2, ['示例大学', '否']], [4, ['新多校区校', '是', '东校区;西校区']], [5, ['坏学校', '错误']]]))
  assert.equal(mixed.success_count, 1)
  assert.deepEqual(mixed.failures.map((failure) => failure.row), [2, 5])
  assert.ok((await api.listSchools()).some((school) => school.name === '新多校区校' && school.campuses.length === 2))
  const rows = (count) => [[1, header], ...Array.from({ length: count }, (_, i) => [i + 2, [`测试大学${i}`, '否']])]
  const thousand = await api.importSchools(file(rows(1000)))
  assert.equal(thousand.success_count, 1000)
  const count = (await api.listSchools()).length
  await assert.rejects(api.importSchools(file(rows(1001))), (error) => error.code === 6001 && error.status === 422)
  await assert.rejects(api.importSchools(file([[1, ['错误表头']], [2, ['测试']]])), (error) => error.code === 6001)
  await assert.rejects(api.importSchools(new File(['损坏文件'], 'bad.xlsx')), (error) => error.code === 6001)
  assert.equal((await api.listSchools()).length, count)
  mode = 'hang'
  const controller = new AbortController()
  const pending = api.importSchools(file([[1, header], [2, ['不落库', '否']]]), { signal: controller.signal })
  const before = terminated
  controller.abort()
  await assert.rejects(pending, (error) => error.name === 'AbortError')
  assert.equal(terminated, before + 1)
  assert.equal((await api.listSchools()).length, count)
  const nativeSetTimeout = globalThis.setTimeout
  try {
    globalThis.setTimeout = (callback, ms, ...args) => nativeSetTimeout(callback, ms === 15000 ? 0 : ms, ...args)
    const beforeTimeout = terminated
    await assert.rejects(api.importSchools(file([[1, header], [2, ['不落库', '否']]])), (error) => error.code === 9004 && error.status === 503)
    assert.equal(terminated, beforeTimeout + 1)
    assert.equal((await api.listSchools()).length, count)
  } finally { globalThis.setTimeout = nativeSetTimeout }
  mode = 'construct-error'
  await assert.rejects(api.importSchools(file([[1, header], [2, ['不落库', '否']]])), (error) => error.code === 9004 && error.status === 503)

  const reason = '😀'.repeat(200)
  const tooLong = '😀'.repeat(201)
  const pendingCert = (await api.listCertifications({})).items[0]
  assert.ok(pendingCert)
  const beforeCert = JSON.stringify(await api.listCertifications({}))
  await assert.rejects(api.reviewCertification(pendingCert.id, { action: 'reject', reason: tooLong }), fieldError('reason', '请填写原因（1–200 字符）'))
  await assert.rejects(api.reviewCertification(999999, { action: 'reject', reason: '' }), fieldError('reason', '请填写原因（1–200 字符）'))
  assert.equal(JSON.stringify(await api.listCertifications({})), beforeCert)
  assert.equal((await api.reviewCertification(pendingCert.id, { action: 'reject', reason })).reject_reason, reason)
  const products = (await api.listAdminProducts({ status: 'on_sale', page_size: 100 })).items.filter((product) => product.active_order_count === 0)
  assert.ok(products.length >= 2)
  const beforeProducts = JSON.stringify(await api.listAdminProducts({ page_size: 100 }))
  await assert.rejects(api.takedownProduct(products[0].id, { action: 'force_off', reason: tooLong }), fieldError('reason', '请填写原因（1–200 字符）'))
  await assert.rejects(api.takedownProduct(999999, { action: 'force_off', reason: '' }), fieldError('reason', '请填写原因（1–200 字符）'))
  await assert.rejects(api.deleteAdminProduct(products[1].id, { reason: tooLong }), fieldError('reason', '请填写原因（1–200 字符）'))
  assert.equal(JSON.stringify(await api.listAdminProducts({ page_size: 100 })), beforeProducts)
  await api.takedownProduct(products[0].id, { action: 'force_off', reason })
  await api.takedownProduct(products[0].id, { action: 'restore', reason: '' })
  assert.equal((await api.deleteAdminProduct(products[1].id, { reason })).deleted, true)
  console.log('CSV/XLSX mock：首表/行号/部分成功/共享状态/1000-1001/坏文件/取消/超时、原因码点边界测试通过。')
  console.log('注意：Worker 消息由 Node 模拟；不验证真实浏览器，也不验证 ZIP 炸弹、内存或 XML 实体安全。')
} finally {
  // 只清理由 mkdtemp 创建且已校验真实路径的独立临时目录。
  if (resolvedTemp.startsWith(resolvedRoot + sep + 'b5fe-mock-test-')) await rm(resolvedTemp, { recursive: true })
}
