import type { AdminSession } from '../types'

export type GuestNotice = 'expired' | 'forbidden'

export type AdminState =
  | { status: 'loading' }
  | { status: 'error'; code: string }
  | { status: 'guest'; notice: GuestNotice | null }
  /** 비밀번호만 통과함. OTP를 입력하기 전에는 다른 화면을 열 수 없음 */
  | { status: 'otp' }
  | { status: 'admin'; session: AdminSession }

/** 지금 상태에서 열어야 하는 첫 화면 */
export function getHomePath({ status }: AdminState) {
  if (status === 'guest') return '/login'
  if (status === 'otp') return '/login/otp'
  return status === 'admin' ? '/dashboard' : null
}

/** 서버의 오류 코드에 따라 접근을 막습니다. 그 밖의 오류는 상태를 바꾸지 않습니다. */
export function afterError(previous: AdminState, code: string): AdminState {
  switch (code) {
    case 'AUTH_REQUIRED': {
      if (previous.status === 'guest') return previous
      const wasUsing = previous.status === 'admin' || previous.status === 'otp'
      return { status: 'guest', notice: wasUsing ? 'expired' : null }
    }
    case 'OTP_REQUIRED':
      return { status: 'otp' }
    case 'FORBIDDEN':
      return { status: 'guest', notice: 'forbidden' }
    default:
      return previous
  }
}
