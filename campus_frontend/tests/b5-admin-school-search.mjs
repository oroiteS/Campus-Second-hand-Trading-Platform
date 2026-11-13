// 学校管理本地搜索过滤纯函数回归测试：用本地 Vite 构建加载 schoolFilter.ts，在 Node 中直接断言。
// 不安装依赖：env -u NODE_OPTIONS node tests/b5-admin-school-search.mjs
// 不渲染组件/不加载 DOM：只证明过滤逻辑正确；浏览器里搜索框位置与深浅色观感由用户确认。
import assert from 'node:assert/strict'
import { mkdtemp, writeFile, realpath, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { dirname, join, resolve, sep } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { build } from 'vite'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const temp = await mkdtemp(join(tmpdir(), 'b5fe-school-filter-'))
const resolvedTemp = await realpath(temp)
const resolvedRoot = await realpath(tmpdir())
assert.ok(resolvedTemp.startsWith(resolvedRoot + sep + 'b5fe-school-filter-'))
try {
  await writeFile(join(temp, 'package.json'), '{"type":"module"}\n')
  const entry = join(temp, 'entry.js')
  await writeFile(entry, `export { filterSchools } from ${JSON.stringify(join(root, 'src/pages/admin/schoolFilter.ts'))};\n`)
  await build({
    configFile: false, root, logLevel: 'silent', publicDir: false,
    build: { outDir: temp, emptyOutDir: false, lib: { entry, formats: ['es'], fileName: 'schoolFilter' } },
  })
  const { filterSchools } = await import(pathToFileURL(join(temp, 'schoolFilter.js')).href)

  // 5 所样例学校：含中文/英文校名、单/多校区、启用/停用、英文校区名。
  const makeSchool = (id, name, campuses, status = 'enabled', multi = campuses.length > 1) => ({
    id, name, multi_campus: multi, status,
    campuses: campuses.map((c, i) => ({ id: id * 100 + i, name: c.name, status: 'enabled' })),
  })
  const schools = [
    makeSchool(1, 'int5A大学', [{ name: '主校区' }]),
    makeSchool(2, 'int5B大学', [{ name: '东校区' }, { name: '紫金港校区' }], 'disabled', true),
    makeSchool(3, '清华大学', [{ name: '清华园校区' }, { name: '深圳校区' }], 'enabled', true),
    makeSchool(4, 'Zhejiang University', [{ name: 'Yuquan Campus' }]),
    makeSchool(5, '北京大学', [{ name: '燕园校区' }], 'disabled'),
  ]
  const ids = (list) => list.map((s) => s.id)

  // 1) 空关键词 / 纯空白关键词 → 全部且顺序不变；空关键词原样返回、不复制。
  assert.strictEqual(filterSchools(schools, ''), schools, '空关键词应原样返回全量数组')
  assert.deepEqual(ids(filterSchools(schools, '')), [1, 2, 3, 4, 5], '空关键词顺序不变')
  assert.deepEqual(ids(filterSchools(schools, ' \t   ')), [1, 2, 3, 4, 5], '纯空白关键词 trim 后视为空')

  // 2) 学校名：大小写不敏感、前后空格、部分匹配。
  assert.deepEqual(ids(filterSchools(schools, 'int5a')), [1], '校名大小写不敏感（小写命中 int5A）')
  assert.deepEqual(ids(filterSchools(schools, 'INT5')), [1, 2], '校名大小写不敏感（大写命中两所）')
  assert.deepEqual(ids(filterSchools(schools, 'INT5B')), [2], '校名大小写不敏感（大写精确命中）')
  assert.deepEqual(ids(filterSchools(schools, '  清华  ')), [3], '关键词前后空格 trim')
  assert.deepEqual(ids(filterSchools(schools, '大学')), [1, 2, 3, 5], '部分匹配且不额外排序、保后端原序')

  // 3) 校区名匹配（用户「找不到学校在哪」的关键路径）。
  assert.deepEqual(ids(filterSchools(schools, '紫金港')), [2], '仅校区名可命中（校名 int5B大学不含紫金港）')
  assert.deepEqual(ids(filterSchools(schools, 'yuquan')), [4], '英文校区名小写命中（校名不含 yuquan）')
  assert.deepEqual(ids(filterSchools(schools, '燕园')), [5], '校区名命中停用学校')
  assert.deepEqual(ids(filterSchools(schools, '深圳')), [3], '校名不含但校区名含')

  // 4) 中文关键词（不分词）。
  assert.deepEqual(ids(filterSchools(schools, '清华')), [3], '中文校名命中')
  assert.deepEqual(ids(filterSchools(schools, '北京')), [5], '中文校名命中')

  // 5) 无匹配 → 空数组。
  assert.deepEqual(filterSchools(schools, '不存在的学校xyz'), [], '无匹配返回空数组')

  // 6) 不改变原数组、不重复、不丢 status/campuses 等字段。
  const before = JSON.stringify(schools)
  const campusHit = filterSchools(schools, '紫金港')
  assert.equal(JSON.stringify(schools), before, '过滤不得改动入参数组')
  assert.strictEqual(campusHit[0], schools[1], '返回元素为原对象引用，不复制')
  assert.deepEqual(Object.keys(campusHit[0]).sort(), ['campuses', 'id', 'multi_campus', 'name', 'status'], '字段一个不丢')
  assert.equal(campusHit[0].status, 'disabled', 'status 字段保留')
  assert.equal(campusHit[0].campuses.length, 2, 'campuses 数组原样保留')
  const many = filterSchools(schools, '大学')
  assert.equal(new Set(many.map((s) => s.id)).size, many.length, '结果无重复')
  assert.deepEqual(ids(many), [1, 2, 3, 5], '过滤后顺序与后端原序一致')

  // 7) 防御式判空：campuses 缺失 / 为 null / 元素缺 name 都不崩，仍可命中校名或有效校区名。
  const defensive = [
    { id: 90, name: '无校区字段大学', status: 'enabled', multi_campus: false },
    { id: 91, name: 'campuses为null大学', status: 'enabled', multi_campus: false, campuses: null },
    { id: 92, name: '元素缺name大学', status: 'disabled', multi_campus: true, campuses: [{ id: 1 }, null, { name: '有效校区' }] },
  ]
  assert.deepEqual(ids(filterSchools(defensive, '大学')), [90, 91, 92], '畸形 campuses 仍按校名命中且不崩')
  assert.deepEqual(ids(filterSchools(defensive, '有效校区')), [92], 'null/缺 name 元素跳过，有效校区名命中')

  // 8) 负控（变异）：证明「校区名匹配」与「校名匹配」断言不是恒真。
  // 退化实现 A：只按学校名 → 漏掉「仅校区名可匹配」样例；新实现应命中。
  const nameOnlyFilter = (list, kw) => {
    const q = kw.trim().toLowerCase()
    return q ? list.filter((s) => s.name.toLowerCase().includes(q)) : list
  }
  const campusOnlySample = makeSchool(80, '浙大城市学院', [{ name: '紫金港校区' }])
  assert.deepEqual(ids(nameOnlyFilter([campusOnlySample], '紫金港')), [], '旧口径（只按学校名）应漏掉仅校区名可匹配的学校')
  assert.deepEqual(ids(filterSchools([campusOnlySample], '紫金港')), [80], '新口径（校名/校区名）应命中')
  // 退化实现 B：只按校区名 → 漏掉「按学校名匹配但校区名不匹配」样例；新实现应命中。
  const campusOnlyFilter = (list, kw) => {
    const q = kw.trim().toLowerCase()
    return q ? list.filter((s) => (s.campuses || []).some((c) => c && typeof c.name === 'string' && c.name.toLowerCase().includes(q))) : list
  }
  const nameOnlySample = makeSchool(81, '复旦大学', [{ name: '邯郸路校区' }])
  assert.deepEqual(ids(campusOnlyFilter([nameOnlySample], '复旦')), [], '只按校区名的退化实现应漏掉仅校名可匹配的学校')
  assert.deepEqual(ids(filterSchools([nameOnlySample], '复旦')), [81], '新口径应命中')

  console.log('学校管理本地搜索纯函数：空/空白关键词、校名大小写/空格/部分匹配、校区名匹配、中文、无匹配、防御判空、不改动/不重复/不丢字段、双向变异负控测试通过。')
  console.log('说明：Vite 构建加载 schoolFilter.ts 后在 Node 直接断言；不渲染组件、不验证浏览器布局或深浅色观感。')
} finally {
  // 只清理由 mkdtemp 创建且已校验真实路径的独立临时目录。
  if (resolvedTemp.startsWith(resolvedRoot + sep + 'b5fe-school-filter-')) await rm(resolvedTemp, { recursive: true })
}
