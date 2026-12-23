import { useCallback } from 'react'
import { getErrorCode } from '../../src/services/api/client'
import type { Loaded } from '../../src/services/useLoad'
import { useAdminLoad } from './useAdminLoad'

export type Detail<T> = Loaded<T> | { status: 'notFound' }

/** 상세를 불러옵니다. 없는 번호는 연결 오류와 구분합니다. */
export function useDetail<T>(load: (automatic: boolean) => Promise<T>): Detail<T> {
  const loadOrNull = useCallback(
    (automatic: boolean) =>
      load(automatic).catch((error: unknown) => {
        if (getErrorCode(error) === 'NOT_FOUND') return null
        throw error
      }),
    [load],
  )
  const result = useAdminLoad(loadOrNull)
  if (result.status !== 'ready') return result
  return result.data === null ? { status: 'notFound' } : { ...result, data: result.data }
}
