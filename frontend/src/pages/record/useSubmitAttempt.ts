import { useRef, useState } from 'react'
import { ApiError, getErrorCode } from '../../services/api/client'
import { submitAttempt } from '../../services/api/practice'
import { useSession } from '../../session/context'
import type { NewAttempt } from '../../types/practice'

type Options = Pick<NewAttempt, 'motionId' | 'level'> & { onAccepted: (attemptId: string) => void }

export type Submission = ReturnType<typeof useSubmitAttempt>

/** 처음 보낸 녹음이 지워져 비교할 수 없으면 서버가 기존 기록의 번호를 알려 줍니다. (api.md 5장) */
function getExistingAttemptId(error: unknown) {
  const details = error instanceof ApiError ? (error.details as { reason?: unknown; attemptId?: unknown } | null) : null
  return details?.reason === 'recording_unavailable' && typeof details.attemptId === 'string' ? details.attemptId : null
}

/**
 * 서버가 받지 않은 것이 분명한지. 응답을 받지 못했거나 서버 오류면 이미 저장됐을 수 있습니다.
 * 409는 같은 번호의 연습이 이미 있다는 뜻입니다.
 */
function isRefused(error: unknown) {
  return error instanceof ApiError && error.status >= 400 && error.status < 500 && ![408, 409].includes(error.status)
}

/**
 * 녹음 제출. 결과를 모르면 같은 번호와 같은 저장 선택으로만 다시 보내서, 연습이 두 번 생기지 않게 합니다.
 * 새로 녹음하면 reset으로 처음부터 시작합니다.
 */
export function useSubmitAttempt({ motionId, level, onAccepted }: Options) {
  const { refresh } = useSession()
  const [isSending, setIsSending] = useState(false)
  const [errorCode, setErrorCode] = useState('')
  /** 결과를 모르는 제출의 저장 선택. 이 값이 있으면 다른 선택으로 보낼 수 없습니다. */
  const [lockedChoice, setLockedChoice] = useState<boolean | null>(null)
  const sendingRef = useRef(false)
  const requestRef = useRef<{ saveOriginal: boolean; requestKey: string } | null>(null)

  async function submit(audio: Blob, saveOriginal: boolean) {
    if (sendingRef.current || (lockedChoice !== null && lockedChoice !== saveOriginal)) return
    sendingRef.current = true
    setIsSending(true)
    setErrorCode('')
    // 서버가 거절한 뒤에 저장 선택을 바꾸면 다른 제출입니다.
    if (requestRef.current?.saveOriginal !== saveOriginal) {
      requestRef.current = { saveOriginal, requestKey: crypto.randomUUID() }
    }
    try {
      const { attemptId } = await submitAttempt({ audio, motionId, level, ...requestRef.current })
      onAccepted(attemptId)
    } catch (error) {
      const existing = getExistingAttemptId(error)
      if (existing) {
        onAccepted(existing)
      } else {
        const code = getErrorCode(error)
        // 한 번이라도 결과를 몰랐으면, 다시 보낸 것이 거절돼도 선택을 바꿀 수 없습니다.
        if (!isRefused(error)) setLockedChoice(saveOriginal)
        setErrorCode(code)
        // 다른 곳에서 철회했거나 문구가 바뀌었습니다. 회원 상태를 다시 받으면 동의 화면이 나옵니다.
        if (code === 'RECORDING_CONSENT_REQUIRED') await refresh()
      }
    } finally {
      sendingRef.current = false
      setIsSending(false)
    }
  }

  function reset() {
    requestRef.current = null
    setErrorCode('')
    setLockedChoice(null)
  }

  return { isSending, errorCode, lockedChoice, submit, reset }
}
