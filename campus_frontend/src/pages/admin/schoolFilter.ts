import type { components } from '../../api/types'

type School = components['schemas']['SchoolManageItem']

/**
 * 学校管理页的本地搜索过滤（纯函数，不依赖 antd / React / DOM，便于直接单测）。
 *
 * 契约（docs/api/openapi.yaml:5406）：GET /admin/schools「无业务 query；全量含停用
 * 及校区，不分页」。因此搜索只能落在 listSchools() 一次性返回的全量数组上：
 * 不传 query、不分页、不截断，且用 Array.prototype.filter 保持后端原序（不额外排序）。
 *
 * 口径：关键词 trim() 后大小写不敏感（toLowerCase），命中学校名 name 或任一校区名
 * campuses[].name 即保留；关键词为空/纯空白时返回全部。中文不分词。
 * campuses 按类型是必填数组，这里仍做防御式判空（null / 非数组 / 元素缺 name）。
 * 返回元素为原对象引用：不改动入参、不复制、不丢 status / campuses 等字段。
 */
export function filterSchools(schools: School[], keyword: string): School[] {
  const q = keyword.trim().toLowerCase()
  if (q === '') return schools
  return schools.filter((school) => {
    if (typeof school.name === 'string' && school.name.toLowerCase().includes(q)) return true
    const campuses: unknown = school.campuses
    if (!Array.isArray(campuses)) return false
    return campuses.some((campus) => {
      if (campus == null || typeof campus !== 'object') return false
      const name = (campus as { name?: unknown }).name
      return typeof name === 'string' && name.toLowerCase().includes(q)
    })
  })
}
