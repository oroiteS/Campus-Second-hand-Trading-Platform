import type { CategoryRef } from '../../types'
import { delay } from '../../utils/delay'
import { requireVerifiedSession } from './users'

/**
 * GET /api/categories 契约同构 mock：全部启用分类，
 * 按 sort_order 升序、id 升序；不分页（全局分类量小）。
 * 本文件是分类数据的唯一持有处，products mock 引用同一常量做 9001 复验，
 * 避免两处漂移。
 */
export type MockCategory = CategoryRef & {
  status: 'enabled' | 'disabled'
  sort_order: number
  created_at: string
}

export const MOCK_CATEGORIES: MockCategory[] = [
  { id: 1, name: '数码电子', status: 'enabled', sort_order: 1, created_at: '2026-09-01T08:00:00+08:00' },
  { id: 2, name: '图书教材', status: 'enabled', sort_order: 2, created_at: '2026-09-01T08:00:00+08:00' },
  { id: 3, name: '生活用品', status: 'enabled', sort_order: 3, created_at: '2026-09-01T08:00:00+08:00' },
  { id: 4, name: '运动户外', status: 'enabled', sort_order: 4, created_at: '2026-09-01T08:00:00+08:00' },
  { id: 5, name: '服饰鞋包', status: 'enabled', sort_order: 5, created_at: '2026-09-01T08:00:00+08:00' },
  { id: 6, name: '其他', status: 'enabled', sort_order: 6, created_at: '2026-09-01T08:00:00+08:00' },
  { id: 7, name: '停用分类', status: 'disabled', sort_order: 7, created_at: '2026-09-01T08:00:00+08:00' },
]

export function mockListCategories(): Promise<CategoryRef[]> {
  return delay(250).then(() => {
    // 契约鉴权口径 verified（与商品域准入线一致）：未认证 → 403/1004 引导
    requireVerifiedSession()
    return MOCK_CATEGORIES.filter((category) => category.status === 'enabled')
      .slice().sort((a, b) => a.sort_order - b.sort_order || a.id - b.id)
      .map(({ id, name }) => ({ id, name }))
  })
}
