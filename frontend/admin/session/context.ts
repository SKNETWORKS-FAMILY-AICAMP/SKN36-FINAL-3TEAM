import { createContext, useContext } from 'react'
import type { Location } from 'react-router'
import type { AdminSession } from '../types'
import type { AdminState } from './state'

type AdminContextValue = {
  state: AdminState
  /** 사이트를 열거나 새로고침했을 때의 첫 위치 */
  firstLocation: Location
  refresh: () => Promise<void>
  /** 비밀번호를 통과한 뒤 */
  waitForOtp: () => void
  /** OTP를 통과한 뒤 */
  signIn: (session: AdminSession) => void
  signOut: () => Promise<void>
}

export const AdminContext = createContext<AdminContextValue | null>(null)

export function useAdmin() {
  const value = useContext(AdminContext)
  if (!value) throw new Error('AdminProvider가 필요합니다.')
  return value
}
