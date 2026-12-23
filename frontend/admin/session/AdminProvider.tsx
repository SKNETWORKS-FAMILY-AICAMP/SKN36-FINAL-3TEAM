import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useLocation } from 'react-router'
import { getErrorCode, onApiError } from '../../src/services/api/client'
import { getSession, logout } from '../adminApi'
import { getIdleDeadline } from './activity'
import { AdminContext } from './context'
import { afterError, type AdminState } from './state'

const CHECK_INTERVAL = 60 * 1000

/** 관리자 로그인 상태. 화면을 안내하는 역할만 하고, 실제 권한은 요청마다 서버가 확인합니다. */
export default function AdminProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AdminState>({ status: 'loading' })
  const [firstLocation] = useState(useLocation())

  // 로그인하거나 로그아웃한 시각. 그 전에 보낸 요청의 응답이 늦게 오면 쓰지 않습니다.
  const changedAt = useRef(0)

  const change = useCallback((next: AdminState) => {
    changedAt.current = performance.now()
    setState(next)
  }, [])

  /** 로그인이 유효한지 확인합니다. 자동으로 보내므로 이용 시간이 늘어나지 않습니다. */
  const check = useCallback((isPastDeadline = false) => {
    const startedAt = performance.now()
    return getSession().then(
      (session) => {
        if (startedAt >= changedAt.current) setState({ status: 'admin', session })
      },
      (error: unknown) => {
        // 로그인, OTP, 권한 오류는 아래 onApiError가 먼저 처리합니다.
        if (startedAt < changedAt.current) return
        // 잠깐 끊긴 것이면 그대로 두지만, 로그인이 끝날 시각이 지났으면 회원 정보를 숨깁니다.
        setState((previous) =>
          previous.status === 'loading' || (isPastDeadline && previous.status === 'admin')
            ? { status: 'error', code: getErrorCode(error) }
            : previous,
        )
      },
    )
  }, [])

  useEffect(() => {
    const stopListening = onApiError((code, startedAt) => {
      if (startedAt >= changedAt.current) setState((previous) => afterError(previous, code))
    })
    void check()
    return stopListening
  }, [check])

  // 15분 미사용이나 4시간이 지나 서버에서 로그아웃되면, 회원 정보가 화면에 남지 않게 합니다.
  const isAdmin = state.status === 'admin'
  useEffect(() => {
    if (!isAdmin) return
    const checkInBackground = () => {
      if (document.visibilityState === 'visible') void check()
    }
    const timer = setInterval(checkInBackground, CHECK_INTERVAL)
    document.addEventListener('visibilitychange', checkInBackground)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', checkInBackground)
    }
  }, [isAdmin, check])

  // 15분 미사용이나 4시간이 되는 바로 그때 서버에 확인합니다. 그사이 이용했으면 시각을 다시 계산합니다.
  const isSignedIn = isAdmin || state.status === 'otp'
  const expiresAt = state.status === 'admin' ? Date.parse(state.session.expiresAt) : Infinity
  useEffect(() => {
    if (!isSignedIn) return
    let timer: ReturnType<typeof setTimeout>
    const getDeadline = () => Math.min(getIdleDeadline(), expiresAt)
    function wait() {
      timer = setTimeout(() => {
        if (Date.now() < getDeadline()) wait()
        else void check(true)
      }, Math.max(0, getDeadline() - Date.now()))
    }
    wait()
    return () => clearTimeout(timer)
  }, [isSignedIn, expiresAt, check])

  const value = useMemo(
    () => ({
      state,
      firstLocation,
      refresh: () => {
        setState({ status: 'loading' })
        return check()
      },
      waitForOtp: () => change({ status: 'otp' }),
      signIn: (session: Extract<AdminState, { status: 'admin' }>['session']) => change({ status: 'admin', session }),
      signOut: async () => {
        try {
          await logout()
        } catch (error) {
          if (getErrorCode(error) !== 'AUTH_REQUIRED') throw error
        }
        change({ status: 'guest', notice: null })
      },
    }),
    [state, firstLocation, check, change],
  )

  return <AdminContext value={value}>{children}</AdminContext>
}
