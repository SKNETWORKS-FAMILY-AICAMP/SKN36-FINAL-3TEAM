import type { Loaded } from '../../src/services/useLoad'
import { useAdminLoad } from './useAdminLoad'

export type Detail<T> = Loaded<T> | { status: 'notFound' }

/** 상세를 불러옵니다. 없는 번호는 연결 오류와 구분합니다. */
export function useDetail<T>(load: (automatic: boolean) => Promise<T>): Detail<T> {
  const result = useAdminLoad(load)
  return result.status === 'error' && result.code === 'NOT_FOUND' ? { status: 'notFound' } : result
}
