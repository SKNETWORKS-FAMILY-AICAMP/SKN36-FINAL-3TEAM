import { createContext, useContext } from 'react'
import type { Language } from '../i18n'
import type { SessionInfo } from '../types/session'
import type { SessionState } from './state'

type SessionContextValue = {
  state: SessionState
  /** 서버에서 회원 상태를 다시 받습니다. */
  refresh: () => Promise<void>
  /** 로그인·가입 응답으로 받은 회원 상태를 넣습니다. */
  signIn: (info: SessionInfo) => void
  signOut: () => Promise<void>
  /** 녹음 동의를 철회한 직후에 부릅니다. */
  blockRecording: () => void
  /** 탈퇴를 요청해 서버가 이미 로그아웃한 뒤에 부릅니다. */
  endAfterDeletionRequest: () => void
  /** 화면 언어를 바꿉니다. 로그인한 회원은 서버에도 저장하고, 저장하지 못하면 되돌립니다. */
  setLanguage: (language: Language) => Promise<void>
}

export const SessionContext = createContext<SessionContextValue | null>(null)

export function useSession() {
  const value = useContext(SessionContext)
  if (!value) throw new Error('SessionProvider가 필요합니다.')
  return value
}
