import { useCallback, useEffect, useState } from 'react'
import { getErrorCode } from '../../services/api/client'
import { getAttempt, retryAttempt } from '../../services/api/practice'
import type { AttemptDetail } from '../../types/practice'

/** 처음 10번은 2초마다, 그 뒤에는 5초마다 묻습니다. TODO(PENDING): 조회 간격이 확정되면 맞춰서 수정 */
function getDelay(count: number) {
  return count < 10 ? 2000 : 5000
}

export function isWaiting({ status }: AttemptDetail) {
  return status === 'queued' || status === 'processing'
}

/** 연습 결과. 분석이 끝날 때까지 다시 조회합니다. 상태는 서버가 보낸 값만 씁니다. */
export function useAttempt(attemptId: string) {
  const [attempt, setAttempt] = useState<AttemptDetail | null>(null)
  const [errorCode, setErrorCode] = useState('')
  const [turn, setTurn] = useState(0)
  const [isRetrying, setIsRetrying] = useState(false)
  const [retryErrorCode, setRetryErrorCode] = useState('')

  useEffect(() => {
    let active = true
    let timer: ReturnType<typeof setTimeout> | undefined

    async function check(count: number) {
      try {
        const next = await getAttempt(attemptId)
        if (!active) return
        setAttempt(next)
        setErrorCode('')
        setIsRetrying(false)
        if (isWaiting(next)) timer = setTimeout(() => void check(count + 1), getDelay(count))
      } catch (error) {
        if (!active) return
        setErrorCode(getErrorCode(error))
        setIsRetrying(false)
      }
    }
    void check(0)
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [attemptId, turn])

  const reload = useCallback(() => {
    setErrorCode('')
    setTurn((now) => now + 1)
  }, [])

  /** 실패한 연습을 다시 분석합니다. 가능한지는 서버가 정합니다. */
  async function retry({ runNo }: AttemptDetail) {
    setIsRetrying(true)
    setRetryErrorCode('')
    try {
      await retryAttempt(attemptId, runNo)
    } catch (error) {
      setRetryErrorCode(getErrorCode(error))
    }
    // 거절됐어도 서버의 지금 상태와 이유를 다시 보여 줍니다.
    reload()
  }

  return { attempt, errorCode, reload, retry, isRetrying, retryErrorCode }
}
