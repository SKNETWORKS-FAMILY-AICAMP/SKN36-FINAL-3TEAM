import { expect, it } from 'vitest'
import { afterError, getHomePath, type AdminState } from './state'

const admin: AdminState = {
  status: 'admin',
  session: { admin: { id: '1', displayName: 'Admin' }, expiresAt: '2026-12-22T08:00:00Z' },
}

it('OTP를 통과해야 회원 화면을 연다', () => {
  expect(getHomePath({ status: 'loading' })).toBeNull()
  expect(getHomePath({ status: 'guest', notice: null })).toBe('/login')
  expect(getHomePath({ status: 'otp' })).toBe('/login/otp')
  expect(getHomePath(admin)).toBe('/dashboard')
})

it('오류 코드에 따라 접근을 막는다', () => {
  expect(afterError(admin, 'AUTH_REQUIRED')).toEqual({ status: 'guest', notice: 'expired' })
  expect(afterError({ status: 'loading' }, 'AUTH_REQUIRED')).toEqual({ status: 'guest', notice: null })
  expect(afterError(admin, 'OTP_REQUIRED')).toEqual({ status: 'otp' })
  expect(afterError(admin, 'FORBIDDEN')).toEqual({ status: 'guest', notice: 'forbidden' })
  expect(afterError(admin, 'NETWORK_ERROR')).toBe(admin)
})
