import type { ImageRef } from '../types'
import { USE_MOCK } from './config'
import { http } from './http'
import { mockUploadImage } from './mock/uploads'

/** 上传用途：product 商品图（批次 2 起）/ image_message 聊天图（批次 4 起，契约 0.5.0） */
export type UploadPurpose = 'product' | 'image_message'

/** POST /api/uploads：通用图片上传（multipart/form-data：file + purpose） */
export function uploadImage(file: File, purpose: UploadPurpose): Promise<ImageRef> {
  if (USE_MOCK) {
    return mockUploadImage(file, purpose)
  }
  const formData = new FormData()
  formData.append('file', file)
  formData.append('purpose', purpose)
  return http.post<ImageRef>('/uploads', formData).then((res) => res.data)
}
