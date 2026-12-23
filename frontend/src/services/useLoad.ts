import { useCallback, useEffect, useState } from 'react'
import { getErrorCode } from './api/client'

type Result<T> = { source: () => Promise<T>; attempt: number; data?: T; errorCode: string | null }

export type Loaded<T> =
  | { status: 'loading'; reload: () => void }
  | { status: 'error'; code: string; reload: () => void }
  | { status: 'ready'; data: T; reload: () => void }

/**
 * 화면에 필요한 값을 불러옵니다. load는 화면 밖에 두거나 useCallback으로 감쌉니다.
 * 다시 불러온 뒤에 늦게 도착한 예전 응답은 버립니다.
 */
export function useLoad<T>(load: () => Promise<T>): Loaded<T> {
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState<Result<T> | null>(null)

  useEffect(() => {
    let active = true
    load().then(
      (data) => active && setResult({ source: load, attempt, data, errorCode: null }),
      (error: unknown) => active && setResult({ source: load, attempt, errorCode: getErrorCode(error) }),
    )
    return () => {
      active = false
    }
  }, [load, attempt])

  const reload = useCallback(() => setAttempt((now) => now + 1), [])

  if (result?.source !== load || result.attempt !== attempt) return { status: 'loading', reload }
  if (result.errorCode !== null) return { status: 'error', code: result.errorCode, reload }
  return { status: 'ready', data: result.data as T, reload }
}
