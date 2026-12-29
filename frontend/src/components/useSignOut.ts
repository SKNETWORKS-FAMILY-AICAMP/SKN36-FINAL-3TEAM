import { useState } from 'react'
import { getErrorCode } from '../services/api/client'
import { askBeforeLeaving } from './useLeaveGuard'

/** 처리 중인 로그아웃이 있는지. 상단 메뉴와 설정의 버튼을 이어서 눌러도 한 번만 요청합니다. */
let running = false

/**
 * 로그아웃 버튼의 처리 중 상태와 오류. 쓰던 글이 있으면 먼저 묻습니다.
 * 성공하면 화면이 바뀌므로, 실패했을 때만 버튼을 다시 누를 수 있게 합니다.
 */
export function useSignOut(signOut: () => Promise<void>, onFail?: () => void) {
  const [signingOut, setSigningOut] = useState(false)
  const [errorCode, setErrorCode] = useState<string | null>(null)

  async function run() {
    if (running) return
    running = true
    setSigningOut(true)
    setErrorCode(null)
    try {
      await signOut()
    } catch (error) {
      setErrorCode(getErrorCode(error))
      setSigningOut(false)
      onFail?.()
    } finally {
      running = false
    }
  }

  return { signingOut, errorCode, startSignOut: () => askBeforeLeaving(() => void run()) }
}
