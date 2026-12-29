import { useRef, useState } from 'react'
import { getErrorCode } from '../services/api/client'

/**
 * 가입 약관과 녹음 동의의 저장 상태와 오류. 저장이 끝날 때까지 다시 부르면 무시합니다.
 * 읽는 사이에 문서가 바뀌었으면 onVersionChanged를 부릅니다. 화면은 새 문서로 처음부터 다시 받아야 합니다.
 */
export function useConsentSubmit(save: () => Promise<void>, onVersionChanged: () => void) {
  const running = useRef(false)
  const [submitting, setSubmitting] = useState(false)
  const [errorCode, setErrorCode] = useState<string | null>(null)

  async function submit() {
    if (running.current) return
    running.current = true
    setSubmitting(true)
    setErrorCode(null)
    try {
      await save()
    } catch (error) {
      const code = getErrorCode(error)
      if (code === 'CONSENT_VERSION_CHANGED') onVersionChanged()
      else setErrorCode(code)
    } finally {
      running.current = false
      setSubmitting(false)
    }
  }

  return { submitting, errorCode, submit }
}
