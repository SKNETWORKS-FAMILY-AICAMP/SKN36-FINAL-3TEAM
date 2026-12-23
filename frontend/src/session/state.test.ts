import { describe, expect, it } from 'vitest'
import type { SessionInfo } from '../types/session'
import { getHomePath, toGuest, withoutRecordingConsent } from './state'

const info: SessionInfo = {
  user: { id: '1', displayName: 'Sample', memberType: 'student', loginMethod: 'up', language: 'en' },
  deletionPending: false,
  requiredConsents: [],
  recordingConsentValid: false,
}

describe('getHomePath', () => {
  it('확인 중이거나 확인하지 못했으면 이동하지 않는다', () => {
    expect(getHomePath({ status: 'loading' })).toBeNull()
    expect(getHomePath({ status: 'error', code: 'NETWORK_ERROR' })).toBeNull()
  })

  it('로그인, 탈퇴, 약관 순서로 확인한다', () => {
    expect(getHomePath({ status: 'guest', notice: null })).toBe('/')
    expect(
      getHomePath({ status: 'member', info: { ...info, deletionPending: true, requiredConsents: ['terms'] } }),
    ).toBe('/account/deletion-pending')
    expect(getHomePath({ status: 'member', info: { ...info, requiredConsents: ['privacy'] } })).toBe('/signup/terms')
    expect(getHomePath({ status: 'member', info })).toBe('/my')
  })
})

describe('toGuest', () => {
  it('이용 중에 끊겼을 때만 만료로 본다', () => {
    expect(toGuest({ status: 'loading' })).toEqual({ status: 'guest', notice: null })
    expect(toGuest({ status: 'member', info })).toEqual({ status: 'guest', notice: 'expired' })
  })

  it('만료 안내를 지우지 않는다', () => {
    const expired = { status: 'guest', notice: 'expired' } as const
    expect(toGuest(expired)).toBe(expired)
  })
})

it('동의를 철회하면 녹음만 막고, 로그인하지 않은 상태는 바꾸지 않는다', () => {
  const member = { status: 'member', info: { ...info, recordingConsentValid: true } } as const
  expect(withoutRecordingConsent(member)).toEqual({ status: 'member', info })
  const guest = { status: 'guest', notice: null } as const
  expect(withoutRecordingConsent(guest)).toBe(guest)
})
