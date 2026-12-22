import { useCallback, useEffect, useState } from 'react'

type Result<T> = { source: () => Promise<T>; attempt: number; data?: T; failed: boolean }

export type Loaded<T> =
  | { status: 'loading'; reload: () => void }
  | { status: 'error'; reload: () => void }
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
      (data) => active && setResult({ source: load, attempt, data, failed: false }),
      () => active && setResult({ source: load, attempt, failed: true }),
    )
    return () => {
      active = false
    }
  }, [load, attempt])

  const reload = useCallback(() => setAttempt((now) => now + 1), [])

  if (result?.source !== load || result.attempt !== attempt) return { status: 'loading', reload }
  if (result.failed) return { status: 'error', reload }
  return { status: 'ready', data: result.data as T, reload }
}
