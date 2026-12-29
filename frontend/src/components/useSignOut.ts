import { useState } from 'react'
import { getErrorCode } from '../services/api/client'
import { askBeforeLeaving } from './useLeaveGuard'

/**
 * 로그아웃 버튼의 처리 중 상태와 오류. 쓰던 글이 있으면 먼저 묻습니다.
 * 성공하면 화면이 바뀌므로, 실패했을 때만 버튼을 다시 누를 수 있게 합니다.
 */
export function useSignOut(signOut: () => Promise<void>) {
  const [signingOut, setSigningOut] = useState(false)
  const [errorCode, setErrorCode] = useState<string | null>(null)

  async function run() {
    setSigningOut(true)
    setErrorCode(null)
    try {
      await signOut()
    } catch (error) {
      setErrorCode(getErrorCode(error))
      setSigningOut(false)
    }
  }

  return { signingOut, errorCode, startSignOut: () => askBeforeLeaving(() => void run()) }
}
