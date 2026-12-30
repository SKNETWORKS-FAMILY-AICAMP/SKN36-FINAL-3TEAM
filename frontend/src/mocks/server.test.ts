import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { MOCK_EMAIL_CODE, MOCK_PASSWORD } from './deletion'
import { mockFetch } from './server'
import { readMockState, signInMockMember, updateMockState } from './state'

async function send(method: string, path: string, body?: unknown) {
  const response = await mockFetch(method, path, body)
  return { status: response.status, body: response.status === 204 ? null : await response.json() }
}

/** backend/practice/tests.py의 test_wrong_page와 같은 값. 마지막 줄은 같은 이름을 두 번 보낸 경우 */
const wrongPages = [
  ['page=0', { page: 'min_value' }],
  ['page=a', { page: 'invalid' }],
  ['page=1.5', { page: 'invalid' }],
  ['page=99999999999999999999', { page: 'max_value' }],
  ['pageSize=0', { pageSize: 'min_value' }],
  ['pageSize=101', { pageSize: 'max_value' }],
  ['page=0&pageSize=101', { page: 'min_value', pageSize: 'max_value' }],
  ['page=2&page=0', { page: 'min_value' }],
] as const

function agree(version: string) {
  return ['terms', 'privacy'].map((kind) => ({ kind, version, agreed: true }))
}

beforeEach(() => {
  const items = new Map<string, string>()
  vi.stubGlobal('sessionStorage', {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => items.set(key, value),
  })
})

afterEach(() => {
  vi.useRealTimers()
})

it('첫 로그인은 약관에 동의해야 끝난다', async () => {
  const login = await send('POST', '/auth/login', { username: 'newstudent', password: MOCK_PASSWORD })
  expect(login.body.requiredConsents).toEqual(['terms', 'privacy'])
  await send('POST', '/consents', { language: 'en', consents: agree('v1') })
  expect((await send('GET', '/auth/session')).body.requiredConsents).toEqual([])
})

it('틀린 비밀번호와 로그인하지 않은 상태를 구분한다', async () => {
  const wrong = await send('POST', '/auth/login', { username: 'student', password: 'x' })
  expect(wrong).toMatchObject({ status: 401, body: { code: 'INVALID_CREDENTIALS' } })
  expect(await send('GET', '/auth/session')).toMatchObject({ status: 401, body: { code: 'AUTH_REQUIRED' } })
})

it('Google 가입은 대기 중일 때만, 지금 버전에 동의해야 된다', async () => {
  const body = { language: 'en', consents: agree('v1') }
  expect((await send('POST', '/auth/google/signup', body)).body.code).toBe('INVALID_STATE')
  updateMockState({ googlePending: true, consentVersion: 'v2' })
  expect((await send('POST', '/auth/google/signup', body)).body.code).toBe('CONSENT_VERSION_CHANGED')
  const done = await send('POST', '/auth/google/signup', { language: 'en', consents: agree('v2') })
  expect(done).toMatchObject({ status: 201, body: { user: { loginMethod: 'google' }, requiredConsents: [] } })
})

it('녹음 주소는 재생할 수 있는 내 기록에만 준다', async () => {
  updateMockState({ account: 'up', agreed: { terms: 'v1', privacy: 'v1' } })
  const { items } = (await send('GET', '/practice/attempts?page=1&pageSize=20')).body
  const find = (canPlay: boolean) => items.find((item: { canPlay: boolean }) => item.canPlay === canPlay).attemptId
  const getUrl = (id: string) => send('GET', `/practice/attempts/${id}/recording-url`)

  expect((await getUrl(find(true))).status).toBe(200)
  expect(await getUrl(find(false))).toMatchObject({ status: 404, body: { code: 'NOT_FOUND' } })
  expect(await getUrl('no-such-attempt')).toMatchObject({ status: 404, body: { code: 'NOT_FOUND' } })
  updateMockState({ account: null })
  expect((await getUrl(find(true))).body.code).toBe('AUTH_REQUIRED')
})

const agreed = { terms: 'v1', privacy: 'v1' }

it('녹음 동의를 철회하면 날짜는 남고 동의는 무효가 된다', async () => {
  updateMockState({ account: 'up', agreed: { ...agreed, recording_ai: 'v1' } })
  expect((await send('GET', '/auth/session')).body.recordingConsentValid).toBe(true)
  const { items } = (await send('POST', '/me/consents/recording_ai/withdraw')).body
  expect(items[2]).toMatchObject({ kind: 'recording_ai', valid: false, agreedVersion: 'v1' })
  expect(items[2].withdrawnAt).not.toBeNull()
  expect((await send('GET', '/auth/session')).body.recordingConsentValid).toBe(false)
})

it('녹음 동의를 철회한 동안에는 저장한 녹음을 들을 수 없고, 다시 동의하면 들을 수 있다', async () => {
  updateMockState({ account: 'up', agreed: { ...agreed, recording_ai: 'v1' } })
  const getItems = async () => (await send('GET', '/practice/attempts?page=1&pageSize=20')).body.items as { attemptId: string; canPlay: boolean }[]
  const { attemptId } = (await getItems()).find(({ canPlay }) => canPlay)!
  const url = `/practice/attempts/${attemptId}/recording-url`

  await send('POST', '/me/consents/recording_ai/withdraw')
  expect((await getItems()).some(({ canPlay }) => canPlay)).toBe(false)
  expect((await send('GET', url)).status).toBe(404)
  expect((await send('GET', `/practice/attempts/${attemptId}`)).body.canPlay).toBe(false)

  await send('POST', '/consents', { language: 'en', consents: [{ kind: 'recording_ai', version: 'v1', agreed: true }] })
  expect((await getItems()).some(({ canPlay }) => canPlay)).toBe(true)
  expect((await send('GET', url)).status).toBe(200)
})

it('탈퇴는 본인 확인을 해야 요청할 수 있고, 다시 로그인하면 취소만 할 수 있다', async () => {
  updateMockState({ account: 'up', agreed })
  expect(await send('POST', '/me/deletion')).toMatchObject({ status: 403, body: { code: 'REAUTH_REQUIRED' } })
  expect((await send('POST', '/me/deletion/reauth', { password: 'x' })).body.code).toBe('INVALID_CREDENTIALS')
  await send('POST', '/me/deletion/reauth', { password: MOCK_PASSWORD })
  const { requestedAt, scheduledAt } = (await send('POST', '/me/deletion')).body
  expect(Date.parse(scheduledAt) - Date.parse(requestedAt)).toBe(7 * 24 * 60 * 60 * 1000)
  expect((await send('GET', '/auth/session')).body.code).toBe('AUTH_REQUIRED')

  const login = await send('POST', '/auth/login', { username: 'student', password: MOCK_PASSWORD })
  expect(login.body).toMatchObject({ user: null, deletionPending: true })
  expect((await send('GET', '/me/dashboard')).body.code).toBe('ACCOUNT_DELETION_PENDING')
  expect((await send('POST', '/me/deletion/cancel')).body).toMatchObject({ deletionPending: false })
  expect((await send('GET', '/me/deletion')).body).toBeNull()
})

it('이메일 코드는 Google 회원만 받고 5번 틀리면 새로 받아야 한다', async () => {
  updateMockState({ account: 'up', agreed })
  expect((await send('POST', '/me/deletion/email-code')).body.code).toBe('INVALID_STATE')
  updateMockState({ account: 'google', username: 'google' })
  expect((await send('POST', '/me/deletion/email-code')).status).toBe(202)
  expect((await send('POST', '/me/deletion/email-code')).body.code).toBe('RATE_LIMITED')
  for (let i = 0; i < 5; i += 1) await send('POST', '/me/deletion/reauth', { code: '000000' })
  const locked = await send('POST', '/me/deletion/reauth', { code: MOCK_EMAIL_CODE })
  expect(locked.body.code).toBe('RATE_LIMITED')
})

function signIn(username: string) {
  return send('POST', '/auth/login', { username, password: MOCK_PASSWORD })
}

it('다시 로그인해도 동의와 철회 이력이 계정마다 남는다', async () => {
  await signIn('student')
  await send('POST', '/consents', { language: 'en', consents: [{ kind: 'recording_ai', version: 'v1', agreed: true }] })
  await send('POST', '/me/consents/recording_ai/withdraw')
  const before = (await send('GET', '/me/consents')).body
  await send('POST', '/auth/logout')

  const other = await signIn('newstudent')
  expect(other.body.requiredConsents).toEqual(['terms', 'privacy'])
  await send('POST', '/consents', { language: 'en', consents: agree('v1') })
  expect((await send('GET', '/me/consents')).body.items[2].agreedAt).toBeNull()

  await signIn('student')
  expect((await send('GET', '/me/consents')).body.items[2]).toEqual(before.items[2])
  expect((await signIn('newstudent')).body.requiredConsents).toEqual([])
})

it('본인 확인은 다른 계정이나 다시 로그인한 뒤에 쓸 수 없다', async () => {
  for (const next of ['newstudent', 'student']) {
    await signIn('student')
    await send('POST', '/me/deletion/reauth', { password: MOCK_PASSWORD })
    // 로그아웃하지 않고 로그인이 끊긴 경우도 같습니다.
    updateMockState({ account: null })
    await signIn(next)
    expect((await send('POST', '/me/deletion')).body.code).toBe('REAUTH_REQUIRED')
  }
})

it('언어는 고른 계정에만 저장한다', async () => {
  await signIn('student')
  await send('PATCH', '/me/settings', { language: 'zh' })
  expect((await signIn('newstudent')).body.user.language).toBe('en')
  expect((await signIn('student')).body.user.language).toBe('zh')
  expect((await signIn('korean')).body.user.language).toBe('ko')
  expect((await signIn('chinese')).body.user.language).toBe('zh')
})

it('삭제를 시작했으면 탈퇴를 취소하거나 다시 로그인할 수 없다', async () => {
  await signIn('leaving')
  expect((await send('GET', '/me/deletion')).body.canCancel).toBe(true)
  updateMockState({ startedDeletions: ['leaving'] })
  expect(await send('POST', '/me/deletion/cancel')).toMatchObject({
    status: 409,
    body: { code: 'DELETION_ALREADY_STARTED' },
  })
  expect((await send('GET', '/me/deletion')).body.canCancel).toBe(false)
  expect((await signIn('leaving')).status).toBe(401)
})

it('삭제를 시작한 Google 회원도 다시 로그인하거나 가입할 수 없다', async () => {
  updateMockState({ startedDeletions: ['google'], googlePending: true })
  expect(signInMockMember('google', 'google', { agreed })).toBe(false)
  const signup = await send('POST', '/auth/google/signup', { language: 'en', consents: agree('v1') })
  expect(signup.body.code).toBe('INVALID_STATE')
  expect(readMockState().account).toBeNull()
})

function record(requestKey: string, level = 'beginner', audio = new Blob(['x'])) {
  const form = new FormData()
  Object.entries({ motionId: 'reformer-001', level, saveOriginal: 'true', requestKey }).forEach(([key, value]) => form.set(key, value))
  form.set('audio', audio)
  return send('POST', '/practice/attempts', form)
}

it('녹음을 제출하면 분석을 거쳐 난이도에 맞는 결과가 나온다', async () => {
  vi.useFakeTimers({ toFake: ['Date'] })
  await signIn('student')
  expect((await record('a')).body.code).toBe('RECORDING_CONSENT_REQUIRED')
  await send('POST', '/consents', { language: 'en', consents: [{ kind: 'recording_ai', version: 'v1', agreed: true }] })

  const { status, body } = await record('a')
  expect([status, body.status]).toEqual([202, 'queued'])
  const read = async (id: string) => (await send('GET', `/practice/attempts/${id}`)).body
  expect(await read(body.attemptId)).toMatchObject({ status: 'queued', canRetry: false, retryBlockedReason: 'in_progress' })
  expect((await record('a')).body.attemptId).toBe(body.attemptId)
  expect((await record('a', 'advanced')).body.code).toBe('INVALID_STATE')
  // 크기가 같아도 소리가 다르면 다른 제출이다.
  for (const other of ['y', 'xx']) {
    expect(await record('a', 'beginner', new Blob([other]))).toMatchObject({ status: 409, body: { code: 'INVALID_STATE' } })
  }

  const deferred = (await record('b', 'intermediate')).body.attemptId
  const failed = (await record('c', 'advanced')).body.attemptId
  vi.setSystemTime(Date.now() + 3000)
  const done = await read(body.attemptId)
  expect(done).toMatchObject({ status: 'completed', rubricVersion: 'v0.5-test', overallScore: 87, canPlay: true })
  expect(done.criteria.map(({ key }: { key: string }) => key)).toEqual(['completeness', 'accuracy', 'structure', 'teaching', 'naturalness'])
  expect(await read(deferred)).toMatchObject({ status: 'deferred', canRetry: false })
  expect(await read(deferred)).not.toHaveProperty('overallScore')
  expect(await read(failed)).toMatchObject({ status: 'failed', failureReason: 'ai_error', canRetry: true })

  const retry = (id: string, runNo: number) => send('POST', `/practice/attempts/${id}/retry`, { runNo })
  expect((await retry(deferred, 1)).body.code).toBe('RETRY_NOT_AVAILABLE')
  expect((await retry(failed, 2)).body.code).toBe('VALIDATION_ERROR')
  expect((await retry(failed, 1)).status).toBe(202)
  expect((await retry(failed, 1)).status).toBe(202)
  expect(await read(failed)).toMatchObject({ status: 'queued', runNo: 2 })

  await signIn('korean')
  expect(await read(failed)).toMatchObject({ code: 'NOT_FOUND' })
})

it('녹음은 정확히 120초까지 받고, 한 샘플이라도 넘으면 거절한다', async () => {
  await signIn('student')
  await send('POST', '/consents', { language: 'en', consents: [{ kind: 'recording_ai', version: 'v1', agreed: true }] })
  const longest = 44 + 120 * 32_000
  for (const seconds of [60, 119, 120]) {
    const audio = new Blob([new Uint8Array(44 + seconds * 32_000)])
    expect((await record(`${seconds}`, 'beginner', audio)).status).toBe(202)
  }
  expect(await record('too-long', 'beginner', new Blob([new Uint8Array(longest + 2)]))).toMatchObject({
    status: 422,
    body: { code: 'AUDIO_TOO_LONG' },
  })
})

it('처음 녹음이 지워졌으면 같은 번호를 받지 않고 기존 기록을 알려 준다', async () => {
  vi.useFakeTimers({ toFake: ['Date'] })
  await signIn('student')
  await send('POST', '/consents', { language: 'en', consents: [{ kind: 'recording_ai', version: 'v1', agreed: true }] })
  const { attemptId } = (await record('gone', 'intermediate')).body
  vi.setSystemTime(Date.now() + 3000)
  expect((await record('gone', 'intermediate')).body).toEqual({ attemptId, status: 'deferred' })
  vi.setSystemTime(Date.now() + 24 * 60 * 60 * 1000)
  expect(await record('gone', 'intermediate')).toMatchObject({
    status: 409,
    body: { code: 'INVALID_STATE', details: { reason: 'recording_unavailable', attemptId } },
  })
  expect((await record('gone', 'intermediate', new Blob(['longer']))).body.details).toBeNull()
  expect((await send('GET', `/practice/attempts/${attemptId}`)).body.status).toBe('deferred')
})

it('예시 기록의 상세는 목록과 같은 점수를 보여 준다', async () => {
  updateMockState({ account: 'up', agreed })
  const { items } = (await send('GET', '/practice/attempts?page=1&pageSize=20')).body
  for (const item of items) {
    const { body } = await send('GET', `/practice/attempts/${item.attemptId}`)
    expect(body.status).toBe(item.status)
    expect(body.overallScore ?? null).toBe(item.overallScore)
  }
})

it.each(['/practice/attempts', '/me/inquiries', '/contents'])('%s: 실제 서버와 같은 쪽 번호 규칙으로 답한다', async (path) => {
  // 예시 기록의 시각이 요청할 때마다 달라지지 않게 멈춥니다.
  vi.useFakeTimers({ toFake: ['Date'] })
  const inquiries = Array.from({ length: 5 }, (_, index) => ({ id: String(index + 1), body: 'Q', createdAt: '2026-12-01T00:00:00Z', answer: null }))
  updateMockState({ account: 'up', username: 'student', agreed: { terms: 'v1', privacy: 'v1' }, inquiries: { student: inquiries } })
  const all = (await send('GET', path)).body
  expect(all).toMatchObject({ page: 1, pageSize: 20 })
  expect(all.total).toBeGreaterThanOrEqual(5)
  expect((await send('GET', `${path}?page=2&pageSize=2`)).body)
    .toEqual({ items: all.items.slice(2, 4), page: 2, pageSize: 2, total: all.total })
  expect((await send('GET', `${path}?page=&pageSize=`)).body).toEqual(all)
  // 같은 이름이 여러 번 있으면 마지막 값만 쓰고, 그 값이 비어 있으면 기본값을 씁니다.
  expect((await send('GET', `${path}?page=1&page=2&pageSize=5&pageSize=2`)).body).toMatchObject({ page: 2, pageSize: 2 })
  expect((await send('GET', `${path}?page=a&page=&pageSize=5&pageSize=`)).body).toEqual(all)
  expect(await send('GET', `${path}?page=1000000`))
    .toEqual({ status: 200, body: { items: [], page: 1_000_000, pageSize: 20, total: all.total } })
  for (const [query, details] of wrongPages) {
    expect(await send('GET', `${path}?${query}`)).toMatchObject({ status: 400, body: { code: 'VALIDATION_ERROR', details } })
  }
})
