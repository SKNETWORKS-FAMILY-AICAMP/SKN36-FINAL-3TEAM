import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import i18n, { changeLanguage, type Language } from '../i18n'
import { saveLanguage } from '../services/api/account'
import { getSession, logout } from '../services/api/auth'
import { getErrorCode, onApiError } from '../services/api/client'
import type { SessionInfo } from '../types/session'
import { SessionContext } from './context'
import { toGuest, withoutRecordingConsent, type SessionState } from './state'
import { connectTabs, stopSound } from './stopSound'

export default function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<SessionState>({ status: 'loading' })

  // 로그인, 로그아웃, 동의 철회처럼 상태가 바뀐 시각. 그 전에 보낸 요청의 응답이 늦게 오면 쓰지 않습니다.
  const changedAt = useRef(0)

  const change = useCallback((next: SessionState) => {
    changedAt.current = performance.now()
    setState(next)
  }, [])

  const refresh = useCallback(() => {
    const startedAt = performance.now()
    return getSession().then(
      (info) => {
        if (startedAt >= changedAt.current) setState({ status: 'member', info })
      },
      (error: unknown) => {
        // 로그인이 필요한 경우는 아래 onApiError에서 처리합니다.
        if (getErrorCode(error) === 'AUTH_REQUIRED' || startedAt < changedAt.current) return
        // 이용 중에 잠깐 연결이 끊겨도 로그아웃하지 않습니다.
        setState((previous) => (previous.status === 'member' ? previous : { status: 'error', code: getErrorCode(error) }))
      },
    )
  }, [])

  useEffect(() => {
    const stopListening = onApiError((code, startedAt) => {
      if (startedAt < changedAt.current) return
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

  // 다른 탭에서 로그아웃이나 철회를 하면, 이 탭으로 돌아오지 않아도 소리를 바로 멈추고 서버에 다시 묻습니다.
  const tabs = useRef<ReturnType<typeof connectTabs> | null>(null)
  useEffect(() => {
    tabs.current = connectTabs(() => {
      stopSound()
      void refresh()
    })
    return () => tabs.current?.close()
  }, [refresh])

  // 이 탭의 로그아웃과 철회, 돌아왔을 때 알게 된 다른 기기의 철회
  const canRecord = state.status === 'member' && state.info.recordingConsentValid
  useEffect(() => (canRecord ? stopSound : undefined), [canRecord])

  const user = state.status === 'member' ? state.info.user : null
  const userId = user?.id
  const accountLanguage = user?.language

  // 지금 로그인한 회원. 응답이 오기 전에 회원이 바뀌었는지 확인할 때 씁니다.
  const currentUserId = useRef<string | undefined>(undefined)
  useEffect(() => {
    currentUserId.current = userId
  }, [userId])

  const setLanguage = useCallback(
    async (language: Language) => {
      const previous = i18n.language as Language
      await changeLanguage(language)
      if (!userId) return
      try {
        await saveLanguage(language)
      } catch (error) {
        if (currentUserId.current === userId) await changeLanguage(previous)
        throw error
      }
      if (currentUserId.current === userId) await refresh()
    },
    [userId, refresh],
  )

  // 로그인하면 그 회원의 언어로 바꿉니다. 로그아웃하면 마지막에 쓰던 언어를 그대로 둡니다.
  // 로그인 전에 고른 언어는 회원 설정에 저장하지 않습니다.
  useEffect(() => {
    if (accountLanguage) void changeLanguage(accountLanguage)
  }, [userId, accountLanguage])

  const value = useMemo(
    () => ({
      state,
      refresh: async () => {
        setState((previous) => (previous.status === 'error' ? { status: 'loading' } : previous))
        await refresh()
      },
      signIn: (info: SessionInfo) => change({ status: 'member', info }),
      signOut: async () => {
        try {
          await logout()
        } catch (error) {
          if (getErrorCode(error) !== 'AUTH_REQUIRED') throw error
        }
        change({ status: 'guest', notice: null })
        tabs.current?.tell()
      },
      blockRecording: () => {
        changedAt.current = performance.now()
        setState(withoutRecordingConsent)
        tabs.current?.tell()
      },
      endAfterDeletionRequest: () => {
        change({ status: 'guest', notice: 'deletionRequested' })
        tabs.current?.tell()
      },
      setLanguage,
    }),
    [state, refresh, change, setLanguage],
  )

  return <SessionContext value={value}>{children}</SessionContext>
}
