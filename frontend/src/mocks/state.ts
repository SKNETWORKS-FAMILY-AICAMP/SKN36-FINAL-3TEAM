import type { ConsentKind } from '../types/session'

/** Mock 서버가 기억하는 값. 새로고침해도 남고, 탭을 닫으면 지워집니다. */
export type MockState = {
  account: 'up' | 'google' | null
  googlePending: boolean
  deletionPending: boolean
  consentVersion: string
  agreed: Partial<Record<ConsentKind, string>>
  hasPractice: boolean
  /** 켜면 모든 요청이 실패합니다. */
  failure: 'none' | 'server' | 'network'
}

const STORAGE_KEY = 'mock-state'

export const initialMockState: MockState = {
  account: null,
  googlePending: false,
  deletionPending: false,
  consentVersion: 'v1',
  agreed: {},
  hasPractice: true,
  failure: 'none',
}

export function readMockState(): MockState {
  const saved = sessionStorage.getItem(STORAGE_KEY)
  return saved ? { ...initialMockState, ...(JSON.parse(saved) as Partial<MockState>) } : initialMockState
}

export function updateMockState(change: Partial<MockState>) {
  sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ ...readMockState(), ...change }))
}
