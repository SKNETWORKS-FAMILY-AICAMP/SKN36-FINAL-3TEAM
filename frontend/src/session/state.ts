import type { SessionInfo } from '../types/session'

export type GuestNotice = 'expired' | 'deletionRequested'

export type SessionState =
  | { status: 'loading' }
  /** 서버에 물어보지 못함. 로그인이 끊긴 것과 다름 */
  | { status: 'error'; code: string }
  /** notice: 시작·로그인 화면에 보여 줄 안내. expired는 이용 중에 로그인이 끊긴 경우 */
  | { status: 'guest'; notice: GuestNotice | null }
  | { status: 'member'; info: SessionInfo }

/** 회원 상태에 따라 먼저 가야 하는 화면. 순서는 frontend.md 2장을 따릅니다. */
export function getHomePath(state: SessionState): string | null {
  switch (state.status) {
    case 'loading':
    case 'error':
      return null
    case 'guest':
      return '/'
    case 'member':
      if (state.info.deletionPending) return '/account/deletion-pending'
      if (state.info.requiredConsents.length > 0) return '/signup/terms'
      return '/my'
  }
}

/** 로그인이 필요하다는 오류를 받았을 때의 다음 상태 */
export function toGuest(previous: SessionState): SessionState {
  if (previous.status === 'guest') return previous
  return { status: 'guest', notice: previous.status === 'member' ? 'expired' : null }
}

/** 녹음 동의를 철회하면 서버에 다시 묻기 전에 녹음부터 막습니다. */
export function withoutRecordingConsent(previous: SessionState): SessionState {
  if (previous.status !== 'member') return previous
  return { ...previous, info: { ...previous.info, recordingConsentValid: false } }
}
