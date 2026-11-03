import type { ImageRef, UserProfile } from '../../types'
import { delay } from '../../utils/delay'
import { validateUploadFile } from '../../utils/validators'
import { ApiError } from '../http'
import { readFileAsDataUrl, svgDataUrl } from './imageData'
import { requireVerifiedSession } from './users'

/**
 * POST /api/uploads 契约同构 mock。
 *
 * - 五件套校验中的「扩展名 + MIME + 大小」由 validateUploadFile 客户端预检同源模拟，
 *   魔数嗅探与哈希改名属服务端行为，mock 以 FileReader 读取内容转 data URI 等价演示；
 * - 上传记录（id / ownerId / purpose / url）登记在内存注册表，供发布/编辑校验
 *   `image_ids`「须为本人 purpose=product 上传」与聊天发送
 *   `image_id`「须为本人 purpose=image_message 上传」（9001 复演）；
 * - purpose 契约 0.5.0 起扩展 image_message（聊天图，批次 4 兑现），同一套五件套校验；
 * - mock 模式 ImageRef.url 一律为本地 data URI（任务卡图源铁律，零外网依赖）。
 */

/** 上传用途（契约 0.5.0 uploads purpose enum） */
export type MockUploadPurpose = 'product' | 'image_message'

/** 上传记录：id、归属人与用途；url 为本地 data URI（mock 图源口径） */
export interface MockUpload {
  id: number
  ownerId: number
  purpose: MockUploadPurpose
  state: 'unused' | 'consumed' | 'unknown'
  url: string
}

const UPLOADS: MockUpload[] = []
type AssociationResolver = (id: number, viewer: UserProfile) => boolean
const associationResolvers: Record<MockUploadPurpose, AssociationResolver | null> = { product: null, image_message: null }

/** 单向注入关联授权查询，避免 uploads 与业务池互相 import。 */
export function registerMockUploadResolver(purpose: MockUploadPurpose, resolver: AssociationResolver): void {
  associationResolvers[purpose] = resolver
}

/** 模拟单独读取权限；data URI 一旦交付浏览器不能撤销，不能替代真实图片鉴权。 */
export function mockPreviewUpload(id: number): ImageRef {
  const viewer = requireVerifiedSession()
  const upload = UPLOADS.find((item) => item.id === id)
  if (!upload) throw new ApiError(9002, '图片不存在', null, 404)
  const unusedOwner = upload.state === 'unused' && upload.ownerId === viewer.id
  const associated = associationResolvers[upload.purpose]?.(id, viewer) === true
  if (!unusedOwner && !associated) throw new ApiError(9002, '图片不存在', null, 404)
  return { id: upload.id, url: upload.url }
}

/** 只供 mock 确定性测试构造历史未知态。 */
export function setMockUploadStateForTest(id: number, state: MockUpload['state']): void {
  const upload = UPLOADS.find((item) => item.id === id)
  if (!upload) throw new ApiError(9002, '图片不存在', null, 404)
  upload.state = state
}

let nextUploadIdSeed = 90_001

/** 读文件内容为 data URI（mock 图源）；读取失败回退占位 SVG */
function fileToDataUrl(file: File): Promise<string> {
  return readFileAsDataUrl(file, fallbackPlaceholder)
}

/** 兜底占位图（中性灰 SVG data URI，与商品池占位策略一致） */
function fallbackPlaceholder(): string {
  return svgDataUrl({
    width: 600,
    height: 450,
    fill: '#495057',
    lines: ['mock 上传占位图'],
    fontSize: 28,
  })
}

/** 管理员拒绝文案按用途区分（契约 409 两个 example 逐字一致） */
function adminUploadMessage(purpose: MockUploadPurpose): string {
  return purpose === 'product'
    ? '管理员无交易能力，不能上传商品图片'
    : '管理员无交易能力，不能上传聊天图片'
}

export function mockUploadImage(
  file: File,
  purpose: MockUploadPurpose,
): Promise<ImageRef> {
  return delay(600).then(async () => {
    const user = requireVerifiedSession()
    if (user.role === 'admin') {
      // 契约：管理员上传一律 409/9003（商品图与聊天图同口径）
      throw new ApiError(9003, adminUploadMessage(purpose), null, 409)
    }
    if (purpose !== 'product' && purpose !== 'image_message') {
      throw new ApiError(9001, '参数校验失败', {
        fields: { purpose: '上传用途无效，仅支持 product / image_message' },
      }, 422)
    }
    const fileError = validateUploadFile(file, '图片')
    if (fileError) {
      throw new ApiError(9001, '参数校验失败', { fields: { file: fileError } }, 422)
    }
    const id = nextUploadIdSeed++
    const url = await fileToDataUrl(file)
    UPLOADS.push({ id, ownerId: user.id, purpose, state: 'unused', url })
    return { id, url }
  })
}

/** 绑定成功后登记使用；不得以旧图状态代替 owner/purpose 或目标资源写权限。 */
export function markMockUploadConsumed(id: number, ownerId: number, purpose: MockUploadPurpose): void {
  const upload = UPLOADS.find((item) => item.id === id && item.ownerId === ownerId && item.purpose === purpose)
  if (upload) upload.state = 'consumed'
}

/** 查找上传记录（发布/编辑 image_ids 校验与聊天 image_id 校验消费） */
export function findMockUpload(id: number): MockUpload | undefined {
  return UPLOADS.find((item) => item.id === id)
}

/** image_ids 归属校验：须为该用户本人 purpose=product 上传（契约 1170：商品图仅限商品发布引用） */
export function isOwnedUpload(id: number, ownerId: number): boolean {
  return UPLOADS.some(
    (item) => item.id === id && item.ownerId === ownerId && item.purpose === 'product',
  )
}

/** 聊天图片引用校验：须为该用户本人 purpose=image_message 上传（WS message:send 9001 复演） */
export function isOwnedChatImage(id: number, ownerId: number): boolean {
  return UPLOADS.some(
    (item) => item.id === id && item.ownerId === ownerId && item.purpose === 'image_message',
  )
}
