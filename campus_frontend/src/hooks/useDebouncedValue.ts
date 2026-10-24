import { useEffect, useState } from 'react'

/**
 * 泛型 debounce：输入值停顿 delayMs 后才对外发布（默认 300ms）。
 * - 卸载清理定时器，无悬挂回调；
 * - 值快速连续变化时仅最后一次生效（消除「即输即查」请求放大，遗留 #4）。
 */
export function useDebouncedValue<T>(value: T, delayMs = 300): T {
  const [debounced, setDebounced] = useState(value)

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebounced(value)
    }, delayMs)
    return () => {
      window.clearTimeout(timer)
    }
  }, [value, delayMs])

  return debounced
}
