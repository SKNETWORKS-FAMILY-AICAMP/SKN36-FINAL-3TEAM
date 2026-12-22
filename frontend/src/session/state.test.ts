import { describe, expect, it } from 'vitest'
import type { SessionInfo } from '../types/session'
import { getHomePath, toGuest } from './state'

const info: SessionInfo = {
  user: { id: '1', displayName: 'Sample', memberType: 'student', loginMethod: 'up', language: 'en' },
  deletionPending: false,
  requiredConsents: [],
  recordingConsentValid: false,
}

describe('getHomePath', () => {
  it('확인 중이거나 확인하지 못했으면 이동하지 않는다', () => {
    expect(getHomePath({ status: 'loading' })).toBeNull()
    expect(getHomePath({ status: 'error' })).toBeNull()
  })

  it('로그인, 탈퇴, 약관 순서로 확인한다', () => {
    expect(getHomePath({ status: 'guest', expired: false })).toBe('/')
    expect(
      getHomePath({ status: 'member', info: { ...info, deletionPending: true, requiredConsents: ['terms'] } }),
    ).toBe('/account/deletion-pending')
    expect(getHomePath({ status: 'member', info: { ...info, requiredConsents: ['privacy'] } })).toBe('/signup/terms')
    expect(getHomePath({ status: 'member', info })).toBe('/my')
  })
})

describe('toGuest', () => {
  it('이용 중에 끊겼을 때만 만료로 본다', () => {
    expect(toGuest({ status: 'loading' })).toEqual({ status: 'guest', expired: false })
    expect(toGuest({ status: 'member', info })).toEqual({ status: 'guest', expired: true })
  })

  it('만료 안내를 지우지 않는다', () => {
    const expired = { status: 'guest', expired: true } as const
    expect(toGuest(expired)).toBe(expired)
  })
})
