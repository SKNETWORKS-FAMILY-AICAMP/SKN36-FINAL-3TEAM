import type { ConsentKind } from '../types/session'

/** 계정마다 따로 기억하는 값 */
type MemberData = {
  language: 'en' | 'ko' | 'zh'
  agreed: Partial<Record<ConsentKind, string>>
  agreedAt: Partial<Record<ConsentKind, string>>
  recordingWithdrawnAt: string | null
  hasPractice: boolean
}

/** Mock 서버가 기억하는 값. 새로고침해도 남고, 탭을 닫으면 지워집니다. */
export type MockState = MemberData & {
  account: 'up' | 'google' | null
  inquiries?: Record<string, { id: string; body: string; createdAt: string; answer: string | null }[]>
  googlePending: boolean
  /** 지금, 또는 마지막으로 로그인한 계정 */
  username: string | null
  /** 다른 계정으로 바꿀 때 넣어 두는 이전 계정의 값 */
  savedMembers: Record<string, MemberData>
  /** 탈퇴를 요청한 계정과 요청 시각 */
  deletions: Record<string, string>
  /** 관리자가 삭제를 시작해 취소할 수 없는 계정 */
  startedDeletions: string[]
  /** 탈퇴하기 전 본인 확인을 마친 시각 */
  reauthenticatedAt: number | null
  /** 이메일 코드. 보내지 않았거나 이미 썼으면 null */
  emailCode: { sentAt: number; wrongCount: number } | null
  consentVersion: string
  /** 켜면 모든 요청이 실패합니다. */
  failure: 'none' | 'server' | 'network'
}

// TODO(TEMP): 계정별 언어, 동의, 탈퇴 상태를 브라우저에 저장. 기본 설정을 실제 서버로 바꾸면 삭제
const STORAGE_KEY = 'mock-state'

const newMember: MemberData = {
  language: 'en',
  agreed: {},
  agreedAt: {},
  recordingWithdrawnAt: null,
  hasPractice: false,
}

export const initialMockState: MockState = {
  ...newMember,
  account: null,
  googlePending: false,
  username: null,
  savedMembers: {},
  deletions: {},
  startedDeletions: [],
  reauthenticatedAt: null,
  emailCode: null,
  consentVersion: 'v1',
  hasPractice: true,
  failure: 'none',
}

export function readMockState(): MockState {
  const saved = sessionStorage.getItem(STORAGE_KEY)
  const state = saved
    ? { ...initialMockState, ...(JSON.parse(saved) as Partial<MockState>) }
    : initialMockState
  if (state.username || !state.account) return state
  return { ...state, username: state.account === 'google' ? MOCK_GOOGLE_USER : 'student' }
}

export function updateMockState(change: Partial<MockState>) {
  sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ ...readMockState(), ...change }))
}

/** 가짜 Google 계정은 하나입니다. 가입한 뒤 다시 로그인하면 같은 회원이 나옵니다. */
export const MOCK_GOOGLE_USER = 'google'

/** 이 계정으로 로그인하거나 가입한 적이 있는지 */
export function hasMockMember(username: string) {
  const state = readMockState()
  return state.username === username || username in state.savedMembers || state.startedDeletions.includes(username)
}

/**
 * 로그인하는 계정을 바꿉니다. 동의 이력 같은 값은 계정마다 남기고, 본인 확인 정보는 항상 지웁니다.
 * firstData는 이 계정으로 처음 로그인할 때만 씁니다.
 * 삭제를 시작한 계정은 로그인할 수 없어 false를 돌려줍니다. (security.md 7장)
 */
export function signInMockMember(account: 'up' | 'google', username: string, firstData: Partial<MemberData>): boolean {
  const state = readMockState()
  if (state.startedDeletions.includes(username)) return false
  const savedMembers = { ...state.savedMembers }
  if (state.username) {
    const { language, agreed, agreedAt, recordingWithdrawnAt, hasPractice } = state
    savedMembers[state.username] = { language, agreed, agreedAt, recordingWithdrawnAt, hasPractice }
  }
  updateMockState({
    ...(savedMembers[username] ?? { ...newMember, ...firstData }),
    account,
    username,
    savedMembers,
    googlePending: false,
    reauthenticatedAt: null,
    emailCode: null,
  })
  return true
}
