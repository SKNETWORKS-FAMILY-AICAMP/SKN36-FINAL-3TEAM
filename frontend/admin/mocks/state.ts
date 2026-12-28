import type { AdminContent, AdminFaq, AdminInquiry } from '../adminApi'
import type { DeletionItem, MemberType } from '../types'

const DAY = 24 * 60 * 60 * 1000

export function daysAgo(days: number) {
  return new Date(Date.now() - days * DAY).toISOString()
}

type MockMember = {
  userId: string
  upId: string | null
  email: string | null
  memberType: MemberType
  joinedAt: string
  attemptCount: number
}

export type MockDeletion = {
  requestId: string
  userId: string
  requestedAt: string
  cancelled: boolean
  /** 삭제 처리를 시작한 시각들. 처음과 다시 처리한 때 */
  runs: string[]
  /** 처음 시작했을 때 삭제가 실패할 항목 */
  failsAt: DeletionItem['item'] | null
}

/** Mock 서버가 기억하는 값. 새로고침해도 남고, 탭을 닫으면 지워집니다. */
export type MockState = {
  step: 'guest' | 'otp' | 'admin'
  loggedInAt: number
  lastActiveAt: number
  otpFailures: number
  /** 이 시각까지 OTP를 받지 않음 */
  otpLockedUntil: number
  contents?: AdminContent[]
  faqs?: AdminFaq[]
  inquiries?: AdminInquiry[]
  deletions: MockDeletion[]
  failure: 'none' | 'server' | 'network'
}

function request(requestId: string, userId: string, days: number, change: Partial<MockDeletion> = {}): MockDeletion {
  return { requestId, userId, requestedAt: daysAgo(days), cancelled: false, runs: [], failsAt: null, ...change }
}

function createState(): MockState {
  return {
    step: 'guest',
    loggedInAt: 0,
    lastActiveAt: 0,
    otpFailures: 0,
    otpLockedUntil: 0,
    deletions: [
      request('1', '3', 8),
      request('2', '6', 9, { failsAt: 'recording' }),
      request('3', '9', 2),
      request('4', '12', 12, { runs: [daysAgo(3)] }),
      request('5', '15', 20, { cancelled: true }),
      request('6', '18', 10, { failsAt: 'inquiry' }),
    ],
    failure: 'none',
  }
}

// TODO(TEMP): 예시 회원과 탈퇴 요청. 개발 기본 설정을 실제 서버로 바꾸면 정리
export const mockMembers: MockMember[] = Array.from({ length: 45 }, (_, index) => {
  const number = index + 1
  const isStudent = number % 3 !== 0
  return {
    userId: String(number),
    upId: isStudent ? `UP-SAMPLE-${String(number).padStart(3, '0')}` : null,
    // UP 회원은 이메일이 없을 수 있습니다.
    email: isStudent && number % 2 === 0 ? null : `member${number}@example.com`,
    memberType: isStudent ? 'student' : 'general',
    joinedAt: new Date(Date.UTC(2026, 11, 1, number)).toISOString(),
    attemptCount: number % 7,
  }
})

const STORAGE_KEY = 'admin-mock-state'

export function readMockState(): MockState {
  const saved = sessionStorage.getItem(STORAGE_KEY)
  if (saved) return JSON.parse(saved) as MockState
  const state = createState()
  sessionStorage.setItem(STORAGE_KEY, JSON.stringify(state))
  return state
}

export function updateMockState(change: Partial<MockState>) {
  sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ ...readMockState(), ...change }))
}

export function resetMockState(change: Partial<MockState>) {
  sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ ...createState(), ...change }))
}
