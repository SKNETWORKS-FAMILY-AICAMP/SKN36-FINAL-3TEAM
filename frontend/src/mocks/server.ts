import sampleVideoUrl from './assets/playback-sample.mp4?url'
import sampleCaptionsUrl from './assets/playback-sample.vtt?url'
import type {
  ConsentAgreement,
  ConsentDocument,
  ConsentKind,
  ConsentStatus,
  MemberConsentKind,
  SessionInfo,
} from '../types/session'
import {
  canPlayMockAttempt,
  createMockAudioUrl,
  getMockAttempts,
  getMockDashboard,
  handleAttempt,
  mockMotions,
} from './practice'
import { daysAgo, handleDeletion, MOCK_PASSWORD, toDeletion } from './deletion'
import { fail, json, toPage } from './response'
import { MOCK_GOOGLE_USER, readMockState, signInMockMember, updateMockState, type MockState } from './state'

// api.md 3장과 같은 주소, 필드, 오류를 돌려주는 가짜 서버입니다. 실제 회원 정보는 쓰지 않습니다.

export const mockAccounts = [
  { id: 'student', result: '바로 마이페이지 (영어)' },
  { id: 'korean', result: '한국어로 저장된 회원' },
  { id: 'chinese', result: '중국어로 저장된 회원' },
  { id: 'newstudent', result: '첫 로그인이라 약관 동의' },
  { id: 'leaving', result: '탈퇴 중 화면' },
  { id: 'locked', result: '로그인 횟수 초과' },
]

const memberConsents: MemberConsentKind[] = ['terms', 'privacy']
const allConsents: ConsentKind[] = [...memberConsents, 'recording_ai']

function isRecordingConsentValid(state: MockState) {
  return state.agreed.recording_ai === state.consentVersion && !state.recordingWithdrawnAt
}

function toSession(state: MockState): SessionInfo {
  if (toDeletion(state)) {
    return { user: null, deletionPending: true, requiredConsents: [], recordingConsentValid: false }
  }
  return {
    user: {
      id: `mock-${state.username}`,
      displayName: 'Jamie',
      memberType: state.account === 'up' ? 'student' : 'general',
      loginMethod: state.account ?? 'up',
      language: state.language,
    },
    deletionPending: false,
    requiredConsents: memberConsents.filter((kind) => state.agreed[kind] !== state.consentVersion),
    recordingConsentValid: isRecordingConsentValid(state),
  }
}

function login(body: unknown) {
  const { username, password } = body as { username: string; password: string }
  if (username === 'locked') return fail(429, 'RATE_LIMITED')
  if (!mockAccounts.some(({ id }) => id === username) || password !== MOCK_PASSWORD) {
    return fail(401, 'INVALID_CREDENTIALS')
  }
  const { consentVersion: version, deletions, savedMembers, username: previous } = readMockState()
  if (username === 'leaving' && previous !== username && !savedMembers[username]) {
    updateMockState({ deletions: { ...deletions, [username]: daysAgo(2) } })
  }
  const isNew = username === 'newstudent'
  const languages: Record<string, MockState['language']> = { korean: 'ko', chinese: 'zh' }
  const signedIn = signInMockMember('up', username, {
    language: languages[username] ?? 'en',
    hasPractice: !isNew,
    agreed: isNew ? {} : { terms: version, privacy: version },
  })
  if (!signedIn) return fail(401, 'INVALID_CREDENTIALS')
  return json(200, toSession(readMockState()))
}

// TODO(TEMP): 가짜 약관 문구. 승인된 문구를 서버가 보내면 필요 없음
function currentConsents(language: string, onlyKind: string | null) {
  const { consentVersion } = readMockState()
  const items: ConsentDocument[] = allConsents
    .filter((kind) => !onlyKind || kind === onlyKind)
    .map((kind) => ({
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
  const state = readMockState()
  const agreed = { ...state.agreed }
  const agreedAt = { ...state.agreedAt }
  let { recordingWithdrawnAt } = state
  for (const { kind, version } of consents) {
    agreed[kind] = version
    agreedAt[kind] = new Date().toISOString()
    if (kind === 'recording_ai') recordingWithdrawnAt = null
  }
  updateMockState({ agreed, agreedAt, recordingWithdrawnAt })
}

function myConsents(state: MockState) {
  const items = allConsents.map((kind): ConsentStatus => {
    const agreedVersion = state.agreed[kind] ?? null
    const withdrawnAt = kind === 'recording_ai' ? state.recordingWithdrawnAt : null
    return {
      kind,
      valid: agreedVersion === state.consentVersion && !withdrawnAt,
      agreedVersion,
      currentVersion: state.consentVersion,
      agreedAt: agreedVersion && (state.agreedAt[kind] ?? daysAgo(4)),
      withdrawnAt,
    }
  })
  return json(200, { items })
}

async function handle(method: string, path: string, body: unknown): Promise<Response> {
  const state = readMockState()
  const url = new URL(path, 'http://mock')
  const { consents = [], language = 'en' } = (body ?? {}) as { consents?: ConsentAgreement[]; language?: MockState['language'] }

  switch (`${method} ${url.pathname}`) {
    case 'POST /auth/login':
      return login(body)
    case 'GET /consents/current':
      return currentConsents(url.searchParams.get('language') ?? 'en', url.searchParams.get('kind'))
    case 'GET /auth/google/signup':
      return json(200, state.googlePending
        ? { pending: true, displayName: 'Jamie', email: 'sample@example.com' }
        : { pending: false, displayName: null, email: null })
    // TODO(PENDING): Google 가입 API가 확정되면 맞춰서 수정
    case 'DELETE /auth/google/signup':
      updateMockState({ googlePending: false })
      return new Response(null, { status: 204 })
    case 'POST /auth/google/signup': {
      if (!state.googlePending) return fail(409, 'INVALID_STATE')
      const problem = checkAgreements(consents, memberConsents)
      if (problem) return problem
      if (!signInMockMember('google', MOCK_GOOGLE_USER, {})) return fail(409, 'INVALID_STATE')
      updateMockState({ language })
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
      updateMockState({ account: null, reauthenticatedAt: null, emailCode: null })
      return new Response(null, { status: 204 })
    // TODO(PENDING): 동의 여러 개를 한 번에 받는 형식이 확정되면 맞춰서 수정
    case 'POST /consents': {
      if (toDeletion(state)) return fail(403, 'ACCOUNT_DELETION_PENDING')
      const problem = checkAgreements(consents, [])
      if (problem) return problem
      agree(consents)
      return json(200, { items: [] })
    }
  }

  if (url.pathname.startsWith('/me/deletion')) {
    return handleDeletion(method, url.pathname, body, state) ?? json(200, toSession(readMockState()))
  }
  if (method === 'PATCH' && url.pathname === '/me/settings') {
    if (toDeletion(state)) return fail(403, 'ACCOUNT_DELETION_PENDING')
    updateMockState({ language })
    return json(200, toSession(readMockState()))
  }

  // 여기부터는 탈퇴 중이 아니고 약관에 동의한 회원만 쓸 수 있습니다.
  const session = toSession(state)
  if (session.deletionPending) return fail(403, 'ACCOUNT_DELETION_PENDING')
  if (session.requiredConsents.length > 0) return fail(403, 'CONSENT_REQUIRED')
  if (method === 'POST' && url.pathname === '/chat') {
    const question = (body as { question?: unknown } | null)?.question
    if (typeof question !== 'string' || !question.trim() || Array.from(question.trim()).length > 100) {
      return fail(400, 'VALIDATION_ERROR')
    }
    const manual = (body as { manual?: unknown }).manual
    if (manual !== 'mat' && manual !== 'reformer') return fail(400, 'VALIDATION_ERROR')
    if (/\bhundreds?\b|헌드레드/i.test(question) && /\b(?:set\s*up|starting position)\b|준비|시작\s*자세/i.test(question)) {
      return json(200, {
        answer: 'The sample note includes a preparation check for Hundreds.',
        sources: ['샘플 자료 · Hundreds · 준비 · p. 1'],
      })
    }
    // 되묻는 화면을 확인하는 예시
    const samples = [
      { motionId: 'reformer-001', name: 'Footwork (Parallel Heels)', apparatus: 'reformer' },
      { motionId: 'reformer-028', name: 'Footwork (Pilates V Position)', apparatus: 'reformer' },
    ]
    if (/\bleg exercises\b|하체 운동/i.test(question)) {
      return json(200, {
        code: 'MOTION_LIST', answer: 'List', sources: ['Sample notes · HIP & LEG WORK'], motionLinks: samples, total: 24,
      })
    }
    const chosen = samples.find(({ motionId }) => motionId === (body as { motionId?: unknown }).motionId)
    if (/\bhurts?\b|아파/i.test(question)) return json(200, { code: 'MEDICAL', answer: 'Medical', sources: [] })
    if (/\bhello\b|안녕/i.test(question)) return json(200, { code: 'OFF_TOPIC', answer: 'Off topic', sources: [] })
    if (chosen) return json(200, { answer: 'Sample answer.', sources: ['Sample notes · p. 1'], motionLinks: [chosen] })
    if (/\bfootwork\b|풋워크/i.test(question)) {
      return json(200, { code: 'CHOOSE_MOTION', answer: 'Which one?', sources: [], choices: samples })
    }
    return json(200, {
      code: 'NO_EVIDENCE',
      answer: 'I couldn’t find an answer in the approved materials. Please check with your instructor.',
      sources: [],
    })
  }
  if (method === 'POST' && url.pathname === '/me/consents/recording_ai/withdraw') {
    if (isRecordingConsentValid(state)) updateMockState({ recordingWithdrawnAt: new Date().toISOString() })
    return myConsents(readMockState())
  }
  const attempt = await handleAttempt(method, url.pathname, body, { ...state, canRecord: session.recordingConsentValid })
  if (attempt) return attempt
  if (url.pathname === '/me/inquiries' && state.username) {
    const byMember = state.inquiries ?? {}
    const items = byMember[state.username] ?? []
    if (method === 'POST') {
      const input = body as { body?: unknown } | null
      const message = typeof input?.body === 'string' ? input.body.trim() : ''
      if (!message || message.length > 2000) return fail(400, 'VALIDATION_ERROR')
      const item = { id: String(items.length + 1), body: message, createdAt: new Date().toISOString(), answer: null }
      updateMockState({ inquiries: { ...byMember, [state.username]: [item, ...items] } })
      return json(201, item)
    }
    if (method === 'GET') {
      return toPage(items, url.searchParams)
    }
  }

  if (method !== 'GET') return fail(404, 'NOT_FOUND')

  if (url.pathname === '/me/consents') return myConsents(state)

  if (url.pathname === '/me/dashboard') return json(200, getMockDashboard(state.hasPractice, Date.now(), state.username))
  if (url.pathname === '/faqs') {
    const language = url.searchParams.get('language') ?? state.language
    if (!['en', 'ko', 'zh'].includes(language)) return fail(400, 'VALIDATION_ERROR')
    const item = language === 'ko'
      ? { question: '연습 기록은 어디에서 확인하나요?', answer: '마이페이지에서 확인할 수 있습니다.' }
      : { question: 'Where can I find my practice history?', answer: 'Open My Page to see your practice history.' }
    return json(200, { items: [{ id: '1', ...item }] })
  }
  if (url.pathname === '/contents') {
    const query = (url.searchParams.get('q') ?? '').trim()
    if (query.length > 200) return fail(400, 'VALIDATION_ERROR')
    const keyword = query.toLowerCase()
    const items = mockMotions.filter(({ name, motionId }) =>
      name.toLowerCase().includes(keyword) || motionId.toLowerCase().includes(keyword),
    )
    return toPage(items, url.searchParams)
  }
  const motionId = url.pathname.match(/^\/contents\/([^/]+)$/)?.[1]
  if (motionId) {
    const motion = mockMotions.find((item) => encodeURIComponent(item.motionId) === motionId)
    if (!motion) return fail(404, 'NOT_FOUND')
    const source = import.meta.env.VITE_CONTENT_DEMO_SOURCE === 'true' && motion.motionId === 'reformer-001'
      ? { title: 'Synthetic Reformer Manual', edition: 'Demo v1', pageStart: 3, pageEnd: 4 }
      : undefined
    const sample = motion.motionId === 'reformer-001' ? {
      videoUrl: sampleVideoUrl,
      captionsUrl: sampleCaptionsUrl,
      englishScript: 'This is a sample for testing the video player.\nTurn captions off and on using the video controls.',
    } : { videoUrl: null }
    return json(200, { ...motion, ...sample, source })
  }
  if (url.pathname === '/practice/attempts') {
    const attempts = getMockAttempts(state.hasPractice, state.username)
    // 녹음 동의를 철회한 동안에는 전에 저장한 녹음도 들을 수 없습니다. (security.md 5장)
    const items = state.recordingWithdrawnAt ? attempts.map((item) => ({ ...item, canPlay: false })) : attempts
    return toPage(items, url.searchParams)
  }
  const recordingId = url.pathname.match(/^\/practice\/attempts\/([^/]+)\/recording-url$/)?.[1]
  if (recordingId) {
    // 없는 기록, 남의 기록, 재생할 수 없는 기록을 구분해 알려 주지 않습니다. (api.md 4장)
    if (state.recordingWithdrawnAt || !canPlayMockAttempt(state.hasPractice, decodeURIComponent(recordingId), state.username)) {
      return fail(404, 'NOT_FOUND')
    }
    const expiresAt = new Date(Date.now() + 5 * 60 * 1000).toISOString()
    return json(200, { url: createMockAudioUrl(), expiresAt })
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
