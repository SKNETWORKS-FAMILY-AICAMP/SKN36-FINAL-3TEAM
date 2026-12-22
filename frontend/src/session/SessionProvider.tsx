import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { getSession, logout } from '../services/api/auth'
import { getErrorCode, onApiError } from '../services/api/client'
import type { SessionInfo } from '../types/session'
import { SessionContext } from './context'
import { toGuest, type SessionState } from './state'

export default function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<SessionState>({ status: 'loading' })

  const refresh = useCallback(
    () =>
      getSession().then(
        (info) => setState({ status: 'member', info }),
        (error: unknown) => {
          // 로그인이 필요한 경우는 아래 onApiError에서 처리합니다.
          if (getErrorCode(error) === 'AUTH_REQUIRED') return
          // 이용 중에 잠깐 연결이 끊겨도 로그아웃하지 않습니다.
          setState((previous) => (previous.status === 'member' ? previous : { status: 'error' }))
        },
      ),
    [],
  )

  useEffect(() => {
    const stopListening = onApiError((code) => {
      if (code === 'AUTH_REQUIRED') setState(toGuest)
      if (code === 'ACCOUNT_DELETION_PENDING' || code === 'CONSENT_REQUIRED') void refresh()
    })
    void refresh()
    return stopListening
  }, [refresh])

  // 다른 탭이나 앱에 있다가 돌아오면 로그인이 아직 유효한지 다시 확인합니다.
  const isMember = state.status === 'member'
  useEffect(() => {
    if (!isMember) return
    function checkOnReturn() {
      if (document.visibilityState === 'visible') void refresh()
    }
    document.addEventListener('visibilitychange', checkOnReturn)
    return () => document.removeEventListener('visibilitychange', checkOnReturn)
  }, [isMember, refresh])

  const value = useMemo(
    () => ({
      state,
      refresh: async () => {
        setState((previous) => (previous.status === 'error' ? { status: 'loading' } : previous))
        await refresh()
      },
      signIn: (info: SessionInfo) => setState({ status: 'member', info }),
      signOut: async () => {
        try {
          await logout()
        } catch (error) {
          if (getErrorCode(error) !== 'AUTH_REQUIRED') throw error
        }
        setState({ status: 'guest', expired: false })
      },
    }),
    [state, refresh],
  )

  return <SessionContext value={value}>{children}</SessionContext>
}
