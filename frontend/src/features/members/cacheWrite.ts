import type { QueryClient } from '@tanstack/vue-query'

/** 详情缓存的写入标记：最近一次写入的时间与到那时为止的写入次数（查询还不存在时都是 0）。 */
export interface CacheWrite { at: number; count: number }

/** 详情缓存最近一次写入的标记（查询还不存在时按 0）：请求发出前记一次，返回后比较。 */
export function cacheWriteMark(queryClient: QueryClient, key: readonly unknown[]): CacheWrite {
  const state = queryClient.getQueryState(key)
  return { at: state?.dataUpdatedAt ?? 0, count: state?.dataUpdateCount ?? 0 }
}

/**
 * 缓存在请求发出后有没有被写过：写入时间与写入次数只要有一个变了就是。两者都只在成功写入缓存时变化，
 * 任一变化都说明期间有别的写入，两个标记完全相同才是没被写过。同一毫秒里的第二次写入（时间相同）
 * 多数由次数显出来，系统时钟回拨后的写入（时间变小、次数变大）与缓存被清空后重建的取数（时间变新、
 * 次数重置）多数由另一个标记显出来；两个标记恰好都相同的写入认不出来——重建后的首次写入如果与快照的
 * 时间、次数都相同（例如同一毫秒里的第 1 次写入），会被当成没被写过，后果是详情缓存短暂留着较旧的值，
 * 直到下次刷新。把没被写成被写过则只是多读一次或改用失效，都是保守方向。
 */
export function writtenSince(mark: CacheWrite, snapshot: CacheWrite): boolean {
  return mark.at !== snapshot.at || mark.count !== snapshot.count
}
