import type { Paginated } from '../../types'
import { ApiError } from '../http'

function invalid(field: 'page' | 'page_size', message: string): never {
  throw new ApiError(9001, '参数校验失败', { fields: { [field]: message } }, 422)
}

function parsePageField(value: unknown, field: 'page' | 'page_size'): number {
  const isPage = field === 'page'
  if (value === '' || value === undefined || value === null) return isPage ? 1 : 20
  const label = isPage ? '页码' : '每页条数'
  if (
    (typeof value !== 'number' && typeof value !== 'string') ||
    (typeof value === 'string' && !/^[+-]?\d+$/u.test(value.trim())) ||
    !Number.isInteger(Number(value))
  ) {
    return invalid(field, `${label}必须为整数`)
  }
  const number = Number(value)
  if (number < 1) return invalid(field, `${label}不得小于 1`)
  if (!isPage && number > 100) return invalid(field, '每页条数不得大于 100')
  return number
}

/** 校验分页参数并切片，超出末页时保留请求页码并返回空列表。 */
export function paginate<T>(items: T[], rawPage?: unknown, rawPageSize?: unknown): Paginated<T> {
  const page = parsePageField(rawPage, 'page')
  const pageSize = parsePageField(rawPageSize, 'page_size')
  const total = items.length
  const pages = Math.ceil(total / pageSize)
  const start = (page - 1) * pageSize
  return {
    items: items.slice(start, start + pageSize),
    page,
    page_size: pageSize,
    total,
    pages,
  }
}
