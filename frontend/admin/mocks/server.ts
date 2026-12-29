import { fail, json } from '../../src/mocks/response'
import type { AdminContent, AdminFaq, AdminInquiry, FaqInput, MemberFilter } from '../adminApi'
import type { AdminSession, Deletion, DeletionItem, DeletionStatus, Member } from '../types'
import { mockMembers, readMockState, updateMockState, type MockDeletion, type MockState } from './state'

// api.md 7장과 같은 주소, 필드, 오류를 돌려주는 가짜 서버입니다. 실제 회원 정보는 쓰지 않습니다.

// TODO(TEMP): 개발용 관리자 계정과 OTP. 개발 기본 설정을 실제 서버로 바꾸면 삭제
export const MOCK_ADMIN_EMAIL = 'admin@example.com'
export const MOCK_PASSWORD = 'pilates123'
export const MOCK_OTP = '123456'

const MINUTE = 60 * 1000
const IDLE_LIMIT = 15 * MINUTE
const MAX_LOGIN = 4 * 60 * MINUTE
// TODO(PENDING): OTP 실패 횟수와 잠금 시간. 기준이 확정되면 서버와 맞춰서 수정 (5분 대기와 20번 잠금은 서버에만 있음)
const OTP_MAX_FAILURES = 5
const OTP_LOCK = 5 * MINUTE
const WAIT = 7 * 24 * 60 * MINUTE
/** 항목 하나를 지우는 데 걸리는 시간 */
const ITEM_TIME = 2000

const itemOrder: DeletionItem['item'][] = ['recording', 'practice', 'inquiry', 'profile']

/**
 * 처리를 시작한 뒤 흐른 시간으로 항목별 결과를 계산합니다. 앞 항목이 실패하면 뒤 항목은 기다리고,
 * 다시 처리할 때는 성공한 항목을 건너뜁니다.
 */
function getItems({ runs, failsAt }: MockDeletion, now: number): DeletionItem[] {
  if (runs.length === 0) return []
  const items = itemOrder.map((item): DeletionItem => ({ item, status: 'pending', tryCount: 0, processedAt: null }))
  runs.forEach((run, runIndex) => {
    let finishedAt = Date.parse(run)
    for (const item of items) {
      if (item.status === 'success') continue
      finishedAt += ITEM_TIME
      item.status = 'pending'
      if (now < finishedAt) break
      const isFailing = runIndex === 0 && item.item === failsAt
      item.status = isFailing ? 'failed' : 'success'
      item.tryCount += 1
      item.processedAt = new Date(finishedAt).toISOString()
      if (isFailing) break
    }
  })
  return items
}

function getStatus({ cancelled }: MockDeletion, items: DeletionItem[]): DeletionStatus {
  if (cancelled) return 'cancelled'
  if (items.length === 0) return 'received'
  if (items.some(({ status }) => status === 'failed')) return 'partial_failed'
  return items.every(({ status }) => status === 'success') ? 'completed' : 'processing'
}

function toDeletion(request: MockDeletion): Deletion {
  const now = Date.now()
  const items = getItems(request, now)
  const status = getStatus(request, items)
  const scheduledAt = Date.parse(request.requestedAt) + WAIT
  const isDue = status === 'received' && now >= scheduledAt
  const member = mockMembers.find(({ userId }) => userId === request.userId)
  // 회원 정보까지 지우면 누구인지 알 수 없습니다.
  const isErased = status === 'completed'
  return {
    requestId: request.requestId,
    userId: request.userId,
    upId: isErased ? null : (member?.upId ?? null),
    email: isErased ? null : (member?.email ?? null),
    status,
    requestedAt: request.requestedAt,
    scheduledAt: new Date(scheduledAt).toISOString(),
    startedAt: request.runs[0] ?? null,
    completedAt: isErased ? (items[items.length - 1].processedAt ?? null) : null,
    isDue,
    canStart: isDue, // 승인된 뒤의 화면을 확인할 수 있게 Mock에서는 시작할 수 있습니다.
    items,
  }
}

function getMembers({ deletions }: MockState): Member[] {
  return mockMembers.map((member, index) => {
    const request = deletions.find(({ userId }) => userId === member.userId)
    const deletion = request && toDeletion(request)
    const isErased = deletion?.status === 'completed'
    const hasScore = member.attemptCount > 0 && !isErased
    return {
      ...member,
      ...(isErased && { upId: null, email: null, attemptCount: 0 }),
      highestScore: hasScore ? 80 + (index % 15) : null,
      latestScore: hasScore ? 70 + (index % 15) : null,
      recentFiveAverage: hasScore ? 74 + (index % 15) : null,
      deletionStatus: deletion && deletion.status !== 'cancelled' ? deletion.status : null,
    }
  })
}

function toPage<T>(items: T[], page = 1, pageSize = 20) {
  return json(200, { items: items.slice((page - 1) * pageSize, page * pageSize), page, pageSize, total: items.length })
}

function toSession({ loggedInAt }: MockState): AdminSession {
  return { admin: { id: '1', displayName: 'Admin' }, expiresAt: new Date(loggedInAt + MAX_LOGIN).toISOString() }
}

function login(body: unknown) {
  const { email, password } = body as { email: string; password: string }
  // 회원 계정과 없는 계정을 구분해 알려 주지 않습니다.
  if (email.toLowerCase() !== MOCK_ADMIN_EMAIL || password !== MOCK_PASSWORD) return fail(401, 'INVALID_CREDENTIALS')
  updateMockState({ step: 'otp', loggedInAt: Date.now(), lastActiveAt: Date.now() })
  return json(200, { otpRequired: true })
}

function confirmOtp(body: unknown, { otpFailures, otpLockedUntil }: MockState) {
  const { code } = body as { code: string }
  // 다시 로그인해도 잠금과 실패 횟수는 그대로입니다.
  if (Date.now() < otpLockedUntil) return fail(429, 'RATE_LIMITED')
  if (code !== MOCK_OTP) {
    // 5번 틀리면 잠그고, 잠금이 풀리면 처음부터 다시 셉니다.
    const isLocked = otpFailures + 1 >= OTP_MAX_FAILURES
    updateMockState(isLocked ? { otpFailures: 0, otpLockedUntil: Date.now() + OTP_LOCK } : { otpFailures: otpFailures + 1 })
    return fail(401, 'INVALID_CREDENTIALS')
  }
  updateMockState({ step: 'admin', otpFailures: 0 })
  return json(200, toSession(readMockState()))
}

function runDeletion(request: MockDeletion, action: string, state: MockState) {
  const { status, canStart } = toDeletion(request)
  const refuse = (reason: string) => fail(409, 'INVALID_STATE', { reason })
  if (status === 'cancelled') return refuse('cancelled')
  if (action === 'retry' && status !== 'partial_failed') return refuse('nothing_to_retry')
  if (action === 'start' && status !== 'received') return refuse('already_started')
  if (action === 'start' && !canStart) return refuse('not_due')

  const next = { ...request, runs: [...request.runs, new Date().toISOString()] }
  updateMockState({ deletions: state.deletions.map((item) => (item === request ? next : item)) })
  return json(202, toDeletion(next))
}

function handle(method: string, path: string, body: unknown, background: boolean): Response {
  let state = readMockState()
  const url = new URL(path, 'http://mock')
  const route = `${method} ${url.pathname}`

  if (route === 'POST /admin/auth/login') return login(body)

  const now = Date.now()
  const isExpired = now - state.lastActiveAt >= IDLE_LIMIT || now - state.loggedInAt >= MAX_LOGIN
  if (state.step !== 'guest' && isExpired) {
    updateMockState({ step: 'guest' })
    state = readMockState()
  }
  if (state.step === 'guest') return fail(401, 'AUTH_REQUIRED')
  if (!background) updateMockState({ lastActiveAt: now })

  if (route === 'POST /admin/auth/logout') {
    updateMockState({ step: 'guest' })
    return new Response(null, { status: 204 })
  }
  if (state.step === 'otp') {
    return route === 'POST /admin/auth/otp' ? confirmOtp(body, state) : fail(403, 'OTP_REQUIRED')
  }

  const contents = state.contents ?? []
  if (route === 'GET /admin/contents') {
    const items = contents.toSorted((a, b) => a.motionId.localeCompare(b.motionId))
    return toPage(items, Number(url.searchParams.get('page') ?? 1), Number(url.searchParams.get('pageSize') ?? 20))
  }
  const motionId = method === 'PATCH' ? url.pathname.match(/^\/admin\/contents\/([a-z0-9-]+)$/)?.[1] : undefined
  if (route === 'POST /admin/contents' || motionId) {
    const existing = contents.find((item) => item.motionId === motionId)
    if (motionId && !existing) return fail(404, 'NOT_FOUND')
    const fields = (body ?? {}) as Partial<AdminContent>
    const content = {
      captionsUrl: '', englishScript: '', videoPublished: false, published: false,
      sourcePageStart: null, sourcePageEnd: null, sourcePublished: false, ...existing, ...fields,
    }
    const { sourcePageStart: start, sourcePageEnd: end } = content
    const validPage = (value: number | null) => value === null || (Number.isSafeInteger(value) && value >= 1)
    if (!content.motionId || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(content.motionId)
      || !content.name?.trim() || !['mat', 'reformer'].some((value) => value === content.apparatus)
      || !validPage(start) || !validPage(end) || (start !== null && end !== null && end < start)
      || (content.sourcePublished && !(content.textbookTitle?.trim() && content.textbookEdition?.trim() && start && end))
      || (content.videoPublished && !content.videoUrl?.trim())
      || (motionId && content.motionId !== motionId)) {
      return fail(400, 'VALIDATION_ERROR')
    }
    if (!motionId && contents.some((item) => item.motionId === content.motionId)) {
      return fail(409, 'CONTENT_ID_EXISTS')
    }
    updateMockState({ contents: [...contents.filter((item) => item.motionId !== content.motionId), content as AdminContent] })
    return json(motionId ? 200 : 201, content)
  }

  if (route === 'GET /admin/faqs') {
    const items = (state.faqs ?? []).toSorted((a, b) => a.sort_order - b.sort_order || Number(a.id) - Number(b.id))
    return json(200, { items })
  }
  const faqId = method === 'PATCH' ? url.pathname.match(/^\/admin\/faqs\/(\d+)$/)?.[1] : undefined
  if (route === 'POST /admin/faqs' || faqId) {
    const faqs = state.faqs ?? []
    const editing = faqs.find(({ id }) => id === faqId)
    if (faqId && !editing) return fail(404, 'NOT_FOUND')
    const values = { ...editing, ...(body as FaqInput) }
    if (!values.question_en?.trim() || !values.answer_en?.trim() ||
      Boolean(values.question_ko?.trim()) !== Boolean(values.answer_ko?.trim()) ||
      Boolean(values.question_zh?.trim()) !== Boolean(values.answer_zh?.trim())) {
      return fail(400, 'VALIDATION_ERROR')
    }
    const faq: AdminFaq = { ...values, id: faqId ?? String(faqs.length + 1) }
    updateMockState({ faqs: [...faqs.filter(({ id }) => id !== faq.id), faq] })
    return json(faqId ? 200 : 201, faq)
  }
  const inquiries: AdminInquiry[] = state.inquiries ?? [{
    id: '1', userId: '3', body: '연습 기록은 어디서 확인할 수 있나요?',
    createdAt: '2026-12-28T02:00:00Z', answer: null, answeredAt: null,
  }]
  if (route === 'GET /admin/overview') {
    const timeZone = 'Australia/Sydney'
    const date = new Intl.DateTimeFormat('sv-SE', { timeZone, dateStyle: 'short' }).format(now)
    return json(200, {
      date,
      timeZone,
      enabledMembers: mockMembers.length,
      membersJoinedToday: 0,
      practiceSubmissionsToday: 0,
      unansweredInquiries: inquiries.filter((inquiry) => !inquiry.answer && !inquiry.answeredAt).length,
    })
  }
  const inquiryPath = url.pathname.match(/^\/admin\/inquiries(?:\/(\d+)(\/reply)?)?$/)
  if (inquiryPath) {
    const [, id, reply] = inquiryPath
    if (!id && method === 'GET') {
      return toPage(inquiries, Number(url.searchParams.get('page') ?? 1), Number(url.searchParams.get('pageSize') ?? 20))
    }
    const inquiry = inquiries.find((item) => item.id === id)
    if (!inquiry) return fail(404, 'NOT_FOUND')
    if (method === 'GET' && !reply) return json(200, inquiry)
    if (method === 'POST' && reply) {
      const answer = (body as { answer?: unknown } | null)?.answer
      if (typeof answer !== 'string' || !answer.trim() || answer.trim().length > 2000) {
        return fail(400, 'VALIDATION_ERROR')
      }
      if (inquiry.answer || inquiry.answeredAt) return fail(409, 'INVALID_STATE')
      const updated = { ...inquiry, answer: answer.trim(), answeredAt: new Date().toISOString() }
      updateMockState({ inquiries: inquiries.map((item) => item.id === id ? updated : item) })
      return json(200, updated)
    }
    return fail(405, 'METHOD_NOT_ALLOWED')
  }
  if (route === 'GET /admin/auth/session') return json(200, toSession(state))
  if (route === 'POST /admin/members/search') {
    const search = body as Partial<MemberFilter & { pageSize: number }>
    const keyword = (search.keyword ?? '').toLowerCase()
    const { memberType } = search
    const members = getMembers(state).filter(
      (member) =>
        (!memberType || member.memberType === memberType) &&
        (!keyword || [member.email, member.upId].some((value) => value?.toLowerCase().includes(keyword))),
    )
    return toPage(members, search.page, search.pageSize)
  }
  if (route === 'GET /admin/deletions') {
    const status = url.searchParams.get('status')
    const deletions = state.deletions
      .map(toDeletion)
      .filter((deletion) => !status || deletion.status === status)
      .map(({ items: _items, ...summary }) => summary)
    return toPage(deletions, Number(url.searchParams.get('page') ?? 1), Number(url.searchParams.get('pageSize') ?? 20))
  }

  const [, , section, id, action] = url.pathname.split('/')
  if (route === `GET /admin/members/${id}`) {
    const member = getMembers(state).find(({ userId }) => userId === id)
    return member ? json(200, member) : fail(404, 'NOT_FOUND')
  }
  const deletion = section === 'deletions' && state.deletions.find(({ requestId }) => requestId === id)
  if (deletion && method === 'GET' && !action) return json(200, toDeletion(deletion))
  if (deletion && method === 'POST' && (action === 'start' || action === 'retry')) {
    return runDeletion(deletion, action, state)
  }
  return fail(404, 'NOT_FOUND')
}

export async function mockFetch(method: string, path: string, body: unknown, background = false): Promise<Response> {
  // 로딩 화면을 볼 수 있도록 조금 늦게 답합니다.
  if (import.meta.env.MODE !== 'test') await new Promise((resolve) => setTimeout(resolve, 300))

  const { failure } = readMockState()
  if (failure === 'network') throw new TypeError('Mock: network error')
  if (failure === 'server') return fail(500, 'SERVER_ERROR')
  return handle(method, path, body, background)
}
