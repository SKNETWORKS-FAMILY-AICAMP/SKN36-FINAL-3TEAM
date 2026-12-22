import { createContext, useContext } from 'react'
import type { SessionInfo } from '../types/session'
import type { SessionState } from './state'

type SessionContextValue = {
  state: SessionState
  /** 서버에서 회원 상태를 다시 받습니다. */
  refresh: () => Promise<void>
  /** 로그인·가입 응답으로 받은 회원 상태를 넣습니다. */
  signIn: (info: SessionInfo) => void
  signOut: () => Promise<void>
}

export const SessionContext = createContext<SessionContextValue | null>(null)

export function useSession() {
  const value = useContext(SessionContext)
  if (!value) throw new Error('SessionProvider가 필요합니다.')
  return value
}
