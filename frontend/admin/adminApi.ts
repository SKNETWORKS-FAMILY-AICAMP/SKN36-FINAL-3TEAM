import { getErrorCode, request } from '../src/services/api/client'
import { markActive } from './session/activity'
import type { AdminSession, Deletion, DeletionStatus, DeletionSummary, Member, MemberType, Page } from './types'

// TODO(INTEGRATION): 관리자 API가 만들어지면 실제 서버에서 로그인, OTP, 권한, 탈퇴 처리 확인

export const PAGE_SIZE = 20

/**
 * automatic은 관리자가 누른 것이 아니라 화면이 스스로 보내는 요청입니다.
 * 서버가 이용 시간으로 치지 않게 표시해서 보냅니다. 조회할 때마다 부르는 쪽이 정합니다.
 */
async function send<T>(method: 'GET' | 'POST', path: string, body: unknown, automatic: boolean): Promise<T> {
  try {
    const data = await request<T>(method, path, body, { background: automatic })
    if (!automatic) markActive()
    return data
  } catch (error) {
    // 오류 응답도 서버에 닿았으면 이용한 것입니다.
    if (!automatic && getErrorCode(error) !== 'NETWORK_ERROR') markActive()
    throw error
  }
}

function get<T>(path: string, automatic: boolean) {
  return send<T>('GET', path, undefined, automatic)
}

function post<T>(path: string, body?: unknown) {
  return send<T>('POST', path, body, false)
}

export function login(email: string, password: string) {
  return post<{ otpRequired: boolean }>('/admin/auth/login', { email, password })
}

export function confirmOtp(code: string) {
  return post<AdminSession>('/admin/auth/otp', { code })
}

/** 로그인이 아직 유효한지 화면이 스스로 확인할 때만 씁니다. */
export function getSession() {
  return get<AdminSession>('/admin/auth/session', true)
}

export function logout() {
  return post<void>('/admin/auth/logout')
}

export type MemberFilter = { keyword: string; memberType: MemberType | null; page: number }

export function getMembers({ keyword, memberType, page }: MemberFilter, automatic: boolean) {
  const query = new URLSearchParams({ page: String(page), pageSize: String(PAGE_SIZE) })
  if (keyword) query.set('keyword', keyword)
  if (memberType) query.set('memberType', memberType)
  return get<Page<Member>>(`/admin/members?${query}`, automatic)
}

export function getMember(userId: string, automatic: boolean) {
  return get<Member>(`/admin/members/${encodeURIComponent(userId)}`, automatic)
}

export function getDeletions(status: DeletionStatus | null, page: number, automatic: boolean) {
  const query = new URLSearchParams({ page: String(page), pageSize: String(PAGE_SIZE) })
  if (status) query.set('status', status)
  return get<Page<DeletionSummary>>(`/admin/deletions?${query}`, automatic)
}

export function getDeletion(requestId: string, automatic: boolean) {
  return get<Deletion>(`/admin/deletions/${encodeURIComponent(requestId)}`, automatic)
}

export function runDeletion(requestId: string, action: 'start' | 'retry') {
  return post<Deletion>(`/admin/deletions/${encodeURIComponent(requestId)}/${action}`)
}
