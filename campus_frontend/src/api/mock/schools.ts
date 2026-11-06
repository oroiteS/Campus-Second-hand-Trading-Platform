import type { CampusRef, SchoolWithCampuses } from '../../types'

export type MockSchoolStatus = 'enabled' | 'disabled'
export type MockSchool = Omit<SchoolWithCampuses, 'campuses'> & {
  status: MockSchoolStatus
  campuses: Array<CampusRef & { status: MockSchoolStatus }>
}
import { delay } from '../../utils/delay'

/**
 * GET /api/schools 契约同构 mock：仅启用状态的学校与校区，
 * 按名称排序，不分页。结构与 openapi.yaml SchoolWithCampuses 逐字段一致。
 */
export const MOCK_SCHOOLS: MockSchool[] = [
  {
    id: 1,
    name: '示例大学',
    status: 'enabled',
    multi_campus: true,
    campuses: [
      { id: 1, school_id: 1, name: '东校区', status: 'enabled' },
      { id: 2, school_id: 1, name: '西校区', status: 'enabled' },
    ],
  },
  {
    id: 2,
    name: '示例学院',
    status: 'enabled',
    multi_campus: false,
    campuses: [{ id: 3, school_id: 2, name: '主校区', status: 'enabled' }],
  },
  { id: 3, name: '停用示例学校', status: 'disabled', multi_campus: true,
    campuses: [{ id: 4, school_id: 3, name: '主校区', status: 'enabled' },
      { id: 5, school_id: 3, name: '分校区', status: 'enabled' }] },
]

export function mockListSchools(): Promise<SchoolWithCampuses[]> {
  return delay(350).then(() =>
    MOCK_SCHOOLS.filter((school) => school.status === 'enabled').map((school) => ({
      id: school.id, name: school.name, multi_campus: school.multi_campus,
      campuses: school.campuses.filter((campus) => campus.status === 'enabled')
        .map(({ id, school_id, name }) => ({ id, school_id, name })),
    })).sort((a, b) => a.name.localeCompare(b.name)),
  )
}
