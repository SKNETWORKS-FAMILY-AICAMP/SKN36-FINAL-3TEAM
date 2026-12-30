import { getErrorCode, request } from '../src/services/api/client'
import type { Page } from '../src/types/page'
import { markActive } from './session/activity'
import type { AdminSession, Deletion, DeletionStatus, DeletionSummary, Member, MemberType } from './types'

const PAGE_SIZE = 20

/**
 * automatic은 관리자가 누른 것이 아니라 화면이 스스로 보내는 요청입니다.
 * 서버가 이용 시간으로 치지 않게 표시해서 보냅니다. 조회할 때마다 부르는 쪽이 정합니다.
 */
async function send<T>(method: 'GET' | 'POST' | 'PATCH', path: string, body: unknown, automatic: boolean): Promise<T> {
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
  // 이메일과 UP ID가 주소와 접속 로그에 남지 않게 본문으로 보냅니다.
  const body = { keyword, memberType, page, pageSize: PAGE_SIZE }
  return send<Page<Member>>('POST', '/admin/members/search', body, automatic)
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

export type FaqInput = {
  question_en: string
  answer_en: string
  question_ko: string
  answer_ko: string
  question_zh: string
  answer_zh: string
  sort_order: number
}
export type AdminFaq = FaqInput & { id: string }

export function getFaqs(automatic: boolean) {
  return get<{ items: AdminFaq[] }>('/admin/faqs', automatic)
}

export function saveFaq(faq: FaqInput, id: string | null) {
  return id === null
    ? post<AdminFaq>('/admin/faqs', faq)
    : send<AdminFaq>('PATCH', `/admin/faqs/${encodeURIComponent(id)}`, faq, false)
}

export type AdminInquiry = {
  id: string
  userId: string
  body: string
  createdAt: string
  answer: string | null
  answeredAt: string | null
}

export function getInquiries(page: number, automatic: boolean) {
  return get<Page<AdminInquiry>>(`/admin/inquiries?page=${page}&pageSize=${PAGE_SIZE}`, automatic)
}

export function getInquiry(id: string, automatic: boolean) {
  return get<AdminInquiry>(`/admin/inquiries/${encodeURIComponent(id)}`, automatic)
}

export function replyToInquiry(id: string, answer: string) {
  return post<AdminInquiry>(`/admin/inquiries/${encodeURIComponent(id)}/reply`, { answer })
}

export type AdminContent = {
  motionId: string
  name: string
  apparatus: 'mat' | 'reformer'
  textbookTitle: string
  textbookEdition: string
  sourcePageStart: number | null
  sourcePageEnd: number | null
  sourcePublished: boolean
  cueing: string
  videoUrl: string
  captionsUrl: string
  englishScript: string
  published: boolean
  videoPublished: boolean
}

export function getContents(page: number, automatic: boolean) {
  return get<Page<AdminContent>>(`/admin/contents?page=${page}&pageSize=${PAGE_SIZE}`, automatic)
}

export function createContent(content: AdminContent) {
  return post<AdminContent>('/admin/contents', content)
}

/** 바뀐 항목만 보냅니다. 보내지 않은 항목은 서버의 값이 그대로 남습니다. */
export function updateContent(motionId: string, changes: Partial<AdminContent>) {
  return send<AdminContent>('PATCH', `/admin/contents/${encodeURIComponent(motionId)}`, changes, false)
}


export type AdminOverview = {
  date: string
  timeZone: string
  enabledMembers: number
  membersJoinedToday: number
  practiceSubmissionsToday: number
  unansweredInquiries: number
}

export function getOverview(automatic: boolean) {
  return get<AdminOverview>('/admin/overview', automatic)
}
