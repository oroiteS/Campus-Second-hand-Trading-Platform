import type { AuthApplication, CampusRef, UserSummary } from '../../types'
import { delay } from '../../utils/delay'
import { validateRealName, validateUploadFile } from '../../utils/validators'
import { ApiError } from '../http'
import type { CertificationSubmitForm } from '../certification'
import { MOCK_ACCOUNTS, nextImageId, nowIso, requireMockCurrentUser } from './users'
import { MOCK_SCHOOLS } from './schools'
import { svgDataUrl } from './imageData'

const CARD_PLACEHOLDER = svgDataUrl({ width: 480, height: 300, fill: '#55708d', lines: ['学生证占位'], fontSize: 30 })

/**
 * mock 认证申请历史（按用户 id 存储，unshift 插入即 created_at 倒序）。
 * 预置：student02 一条 approved（历史徽章演示）、student03 一条 rejected
 * （含 reject_reason，供认证状态页演示驳回展示与重提）。
 */
const APPLICATIONS_BY_USER = new Map<number, AuthApplication[]>()
const APPLICATION_REVIEWERS = new Map<number, UserSummary>()
export function getMockApplicationReviewer(id: number): UserSummary | null {
  return APPLICATION_REVIEWERS.get(id) ?? null
}
export function setMockApplicationReviewer(id: number, reviewer: UserSummary): void {
  APPLICATION_REVIEWERS.set(id, { ...reviewer })
}

function seedApplications(): void {
  // 种子仅兜底无记录用户：已有记录（可能含用户刚提交的申请）时跳过，避免补种覆盖。
  const student02 = MOCK_ACCOUNTS.find((account) => account.profile.id === 1002)
  const student03 = MOCK_ACCOUNTS.find((account) => account.profile.id === 1003)
  const student04 = MOCK_ACCOUNTS.find((account) => account.profile.id === 1004)
  const student05 = MOCK_ACCOUNTS.find((account) => account.profile.id === 1005)
  if (student05 && !APPLICATIONS_BY_USER.has(student05.profile.id)) {
    APPLICATIONS_BY_USER.set(student05.profile.id, [{ id: 10, school: { id: 1, name: '示例大学', multi_campus: true },
      campus: { id: 2, school_id: 1, name: '西校区' }, student_no: student05.profile.student_no, real_name: '林同学',
      student_card: { id: 33, url: CARD_PLACEHOLDER }, status: 'pending', reject_reason: null,
      reviewed_at: null, created_at: '2026-10-29T09:35:00+08:00' }])
  }
  if (student04 && !APPLICATIONS_BY_USER.has(student04.profile.id)) {
    APPLICATIONS_BY_USER.set(student04.profile.id, [{ id: 9, school: { id: 1, name: '示例大学', multi_campus: true },
      campus: { id: 1, school_id: 1, name: '东校区' }, student_no: student04.profile.student_no, real_name: '周同学',
      student_card: { id: 32, url: CARD_PLACEHOLDER }, status: 'pending', reject_reason: null,
      reviewed_at: null, created_at: '2026-10-29T09:30:00+08:00' }])
  }
  if (student02 && !APPLICATIONS_BY_USER.has(student02.profile.id)) {
    APPLICATIONS_BY_USER.set(student02.profile.id, [
      {
        id: 5,
        school: { id: 1, name: '示例大学', multi_campus: true },
        campus: { id: 1, school_id: 1, name: '东校区' },
        student_no: student02.profile.student_no,
        real_name: '李明',
        student_card: { id: 21, url: CARD_PLACEHOLDER },
        status: 'approved',
        reject_reason: null,
        reviewed_at: '2026-09-10T10:00:00+08:00',
        created_at: '2026-09-09T14:00:00+08:00',
      },
    ])
  }
  if (student03 && !APPLICATIONS_BY_USER.has(student03.profile.id)) {
    APPLICATIONS_BY_USER.set(student03.profile.id, [
      {
        id: 8,
        school: { id: 1, name: '示例大学', multi_campus: true },
        campus: { id: 2, school_id: 1, name: '西校区' },
        student_no: student03.profile.student_no,
        real_name: '王华',
        student_card: { id: 31, url: CARD_PLACEHOLDER },
        status: 'rejected',
        reject_reason: '学生证照片模糊，无法核对学号',
        reviewed_at: '2026-10-19T10:00:00+08:00',
        created_at: '2026-10-19T09:30:00+08:00',
      },
    ])
  }
}

/**
 * 惰性种子：种子依赖 MOCK_ACCOUNTS（由懒加载的 mock/auth 在模块顶层填充）。
 * 若在模块加载时立即执行，深链/刷新直进 /certification 时 certification chunk
 * 先于 auth chunk 求值，会拿到空账号表，student02/03 预置历史静默丢失。
 * 改为首次 mock 调用时执行 ensureSeed()；但 mock/auth 与 mock/certification
 * 在 chunk 依赖图中无边，惰性调用不改变 auth chunk 的加载时机——仅当账号表
 * 已填充（auth chunk 已加载）时种子才会成功。空表时不置 flag 直接返回，
 * 留待 auth chunk 加载后的后续 mock 调用补种。
 */
let applicationSeeded = false

function ensureSeed(): void {
  // 账号表为空说明 mock/auth chunk 尚未加载，此时种子必然白跑；
  // 不消耗 applicationSeeded，避免深链直进 /certification 后永远不再补种。
  if (MOCK_ACCOUNTS.length === 0) return
  if (applicationSeeded) return
  applicationSeeded = true
  seedApplications()
}

/** 管理 mock 读取同一申请池；申请对象为权威引用，不能另存影子副本。 */
export function mockAllApplications(): Array<{ userId: number; application: AuthApplication }> {
  ensureSeed()
  return Array.from(APPLICATIONS_BY_USER, ([userId, applications]) =>
    applications.map((application) => ({ userId, application }))).flat()
}

let nextApplicationIdSeed = 20

function nextApplicationId(): number {
  nextApplicationIdSeed += 1
  return nextApplicationIdSeed
}

/**
 * POST /api/certification/applications：
 * 9003（pending/approved 重复提交、管理员提交）→ 9001 字段级
 * （学校/校区/姓名/学号一致/文件）→ 成功置用户 auth_status = pending。
 */
export function mockSubmitApplication(form: CertificationSubmitForm): Promise<AuthApplication> {
  return delay(600).then(() => {
    ensureSeed()
    const user = requireMockCurrentUser()
    if (user.role === 'admin') {
      throw new ApiError(9003, '管理员账号无需校园认证', null, 409)
    }
    if (user.auth_status === 'pending' || user.auth_status === 'approved') {
      throw new ApiError(9003, '当前状态不允许提交认证申请', null, 409)
    }
    const fields: Record<string, string> = {}
    const school = MOCK_SCHOOLS.find((item) => item.id === form.school_id && item.status === 'enabled')
    let campusRef: CampusRef | null = null
    if (!school) {
      fields.school_id = '学校不存在或已停用'
    } else if (school.multi_campus) {
      const campus =
        form.campus_id == null
          ? undefined
          : school.campuses.find((item) => item.id === form.campus_id && item.status === 'enabled')
      if (form.campus_id == null) {
        fields.campus_id = '多校区学校必须选择校区'
      } else if (!campus) {
        fields.campus_id = '所选校区不存在或已停用'
      } else {
        campusRef = { id: campus.id, school_id: campus.school_id, name: campus.name }
      }
    } else if (form.campus_id != null) {
      fields.campus_id = '单校区学校须省略校区'
    }
    const realNameError = validateRealName(form.real_name)
    if (realNameError) fields.real_name = realNameError
    if (form.student_no !== user.student_no) {
      fields.student_no = '学号须与注册学号完全一致'
    }
    const fileError = validateUploadFile(form.file, '学生证照片')
    if (fileError) fields.file = fileError
    if (Object.keys(fields).length > 0) {
      throw new ApiError(9001, '参数校验失败', { fields }, 422)
    }
    if (!school) {
      // 上面 fields 已含 school_id 错误，此处仅为类型收窄
      throw new ApiError(9001, '参数校验失败', { fields }, 422)
    }
    const imageId = nextImageId()
    const application: AuthApplication = {
      id: nextApplicationId(),
      school: { id: school.id, name: school.name, multi_campus: school.multi_campus },
      campus: campusRef,
      student_no: form.student_no,
      real_name: form.real_name,
      student_card: { id: imageId, url: CARD_PLACEHOLDER },
      status: 'pending',
      reject_reason: null,
      reviewed_at: null,
      created_at: nowIso(),
    }
    user.auth_status = 'pending'
    const account = MOCK_ACCOUNTS.find((item) => item.profile.id === user.id)
    if (account) account.profile.auth_status = 'pending'
    const history = APPLICATIONS_BY_USER.get(user.id) ?? []
    history.unshift(application)
    APPLICATIONS_BY_USER.set(user.id, history)
    return structuredClone(application)
  })
}

/** GET /api/certification/applications/mine：当前用户全部申请，created_at 倒序，不分页 */
export function mockGetMyApplications(): Promise<AuthApplication[]> {
  return delay(350).then(() => {
    ensureSeed()
    const user = requireMockCurrentUser()
    const history = APPLICATIONS_BY_USER.get(user.id) ?? []
    return structuredClone(history)
  })
}
