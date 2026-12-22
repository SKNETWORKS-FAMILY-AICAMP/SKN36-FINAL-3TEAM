import type { ConsentAgreement, ConsentDocument, MemberConsentKind, SessionInfo } from '../types/session'
import { readMockState, updateMockState, type MockState } from './state'

// api.md 3장과 같은 주소, 필드, 오류를 돌려주는 가짜 서버입니다. 실제 회원 정보는 쓰지 않습니다.

export const MOCK_PASSWORD = 'pilates123'
export const mockAccounts = [
  { id: 'student', result: '바로 마이페이지' },
  { id: 'newstudent', result: '첫 로그인이라 약관 동의' },
  { id: 'leaving', result: '탈퇴 중 화면' },
  { id: 'locked', result: '로그인 횟수 초과' },
]

const memberConsents: MemberConsentKind[] = ['terms', 'privacy']

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status })
}

function fail(status: number, code: string, details: unknown = null) {
  return json(status, { code, message: `Mock: ${code}`, details })
}

function toSession(state: MockState): SessionInfo {
  if (state.deletionPending) {
    return { user: null, deletionPending: true, requiredConsents: [], recordingConsentValid: false }
  }
  return {
    user: {
      id: '12',
      displayName: 'Jamie',
      memberType: state.account === 'up' ? 'student' : 'general',
      loginMethod: state.account ?? 'up',
      language: 'en',
    },
    deletionPending: false,
    requiredConsents: memberConsents.filter((kind) => state.agreed[kind] !== state.consentVersion),
    recordingConsentValid: false,
  }
}

function login(body: unknown) {
  const { username, password } = body as { username: string; password: string }
  if (username === 'locked') return fail(429, 'RATE_LIMITED')
  if (!mockAccounts.some(({ id }) => id === username) || password !== MOCK_PASSWORD) {
    return fail(401, 'INVALID_CREDENTIALS')
  }
  const version = readMockState().consentVersion
  updateMockState({
    account: 'up',
    googlePending: false,
    deletionPending: username === 'leaving',
    agreed: username === 'newstudent' ? {} : { terms: version, privacy: version },
  })
  return json(200, toSession(readMockState()))
}

// TODO(TEMP): 가짜 약관 문구. 승인된 문구를 서버가 보내면 필요 없음
function currentConsents(language: string) {
  const { consentVersion } = readMockState()
  const items: ConsentDocument[] = memberConsents.map((kind) => ({
    kind,
    version: consentVersion,
    language,
    content: `[Sample ${kind}, ${consentVersion}, ${language}]\n\nThis is placeholder text for development. The approved document will appear here.`,
  }))
  return json(200, { items })
}

/** 문제가 있으면 오류 응답을, 없으면 null을 돌려줍니다. */
function checkAgreements(consents: ConsentAgreement[], required: MemberConsentKind[]) {
  if (required.some((kind) => !consents.some((consent) => consent.kind === kind))) {
    return fail(400, 'VALIDATION_ERROR', { consents: 'required' })
  }
  const { consentVersion } = readMockState()
  if (consents.some(({ version }) => version !== consentVersion)) {
    return fail(409, 'CONSENT_VERSION_CHANGED')
  }
  return null
}

function agree(consents: ConsentAgreement[]) {
  const agreed = { ...readMockState().agreed }
  for (const { kind, version } of consents) {
    if (kind !== 'recording_ai') agreed[kind] = version
  }
  updateMockState({ agreed })
}

function handle(method: string, path: string, body: unknown): Response {
  const state = readMockState()
  const url = new URL(path, 'http://mock')
  const { consents = [] } = (body ?? {}) as { consents?: ConsentAgreement[] }

  switch (`${method} ${url.pathname}`) {
    case 'POST /auth/login':
      return login(body)
    case 'GET /consents/current':
      return currentConsents(url.searchParams.get('language') ?? 'en')
    case 'GET /auth/google/signup':
      return json(200, state.googlePending
        ? { pending: true, displayName: 'Jamie', email: 'sample@example.com' }
        : { pending: false, displayName: null, email: null })
    case 'POST /auth/google/signup': {
      if (!state.googlePending) return fail(409, 'INVALID_STATE')
      const problem = checkAgreements(consents, memberConsents)
      if (problem) return problem
      updateMockState({ account: 'google', googlePending: false, deletionPending: false })
      agree(consents)
      return json(201, toSession(readMockState()))
    }
  }

  // 여기부터는 로그인이 필요합니다.
  if (!state.account) return fail(401, 'AUTH_REQUIRED')

  switch (`${method} ${url.pathname}`) {
    case 'GET /auth/session':
      return json(200, toSession(state))
    case 'POST /auth/logout':
      updateMockState({ account: null, deletionPending: false })
      return new Response(null, { status: 204 })
    // TODO(PENDING): 동의 여러 개를 한 번에 받는 형식이 확정되면 맞춰서 수정
    case 'POST /consents': {
      if (state.deletionPending) return fail(403, 'ACCOUNT_DELETION_PENDING')
      const problem = checkAgreements(consents, [])
      if (problem) return problem
      agree(consents)
      return json(200, { items: [] })
    }
  }
  return fail(404, 'NOT_FOUND')
}

export async function mockFetch(method: string, path: string, body: unknown): Promise<Response> {
  // 로딩 화면을 볼 수 있도록 조금 늦게 답합니다.
  if (import.meta.env.MODE !== 'test') await new Promise((resolve) => setTimeout(resolve, 300))

  const { failure } = readMockState()
  if (failure === 'network') throw new TypeError('Mock: network error')
  if (failure === 'server') return fail(500, 'SERVER_ERROR')
  return handle(method, path, body)
}
