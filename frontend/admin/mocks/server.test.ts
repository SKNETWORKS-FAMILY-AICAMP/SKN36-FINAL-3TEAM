import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { MOCK_ADMIN_EMAIL, MOCK_OTP, MOCK_PASSWORD, mockFetch } from './server'

const MINUTE = 60 * 1000

async function send(method: string, path: string, body?: unknown, background = false) {
  const response = await mockFetch(method, `/admin${path}`, body, background)
  return { status: response.status, body: response.status === 204 ? null : await response.json() }
}

function search(body: unknown = {}) {
  return send('POST', '/members/search', body)
}

async function signIn() {
  await send('POST', '/auth/login', { email: MOCK_ADMIN_EMAIL, password: MOCK_PASSWORD })
  await send('POST', '/auth/otp', { code: MOCK_OTP })
}

beforeEach(() => {
  const items = new Map<string, string>()
  vi.stubGlobal('sessionStorage', {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => items.set(key, value),
  })
  vi.useFakeTimers({ now: new Date('2026-12-23T00:00:00Z'), toFake: ['Date'] })
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it('비밀번호와 OTP를 모두 통과해야 회원 정보를 준다', async () => {
  expect((await search()).body.code).toBe('AUTH_REQUIRED')
  const member = await send('POST', '/auth/login', { email: 'member1@example.com', password: MOCK_PASSWORD })
  expect(member).toMatchObject({ status: 401, body: { code: 'INVALID_CREDENTIALS' } })

  await send('POST', '/auth/login', { email: MOCK_ADMIN_EMAIL, password: MOCK_PASSWORD })
  for (const path of ['/auth/session', '/members/1', '/deletions']) {
    expect(await send('GET', path)).toMatchObject({ status: 403, body: { code: 'OTP_REQUIRED' } })
  }
  expect((await send('POST', '/deletions/1/start')).body.code).toBe('OTP_REQUIRED')
  expect((await search()).body.code).toBe('OTP_REQUIRED')
  await send('POST', '/auth/otp', { code: MOCK_OTP })
  expect((await search()).status).toBe(200)
  await send('POST', '/auth/logout')
  expect((await search()).status).toBe(401)
})

it('OTP를 5번 틀리면 다시 로그인해도 막고, 5분 뒤에 풀린다', async () => {
  const login = { email: MOCK_ADMIN_EMAIL, password: MOCK_PASSWORD }
  await send('POST', '/auth/login', login)
  for (let i = 0; i < 5; i += 1) await send('POST', '/auth/otp', { code: '000000' })
  await send('POST', '/auth/login', login)
  expect((await send('POST', '/auth/otp', { code: MOCK_OTP })).body.code).toBe('RATE_LIMITED')
  vi.advanceTimersByTime(5 * MINUTE - 1)
  expect((await send('POST', '/auth/otp', { code: MOCK_OTP })).body.code).toBe('RATE_LIMITED')
  vi.advanceTimersByTime(1)
  // 잠금이 풀리면 실패 횟수도 처음부터 셉니다.
  expect((await send('POST', '/auth/otp', { code: '000000' })).body.code).toBe('INVALID_CREDENTIALS')
  expect((await send('POST', '/auth/otp', { code: MOCK_OTP })).status).toBe(200)
})

it('자동 요청만 이어지면 15분, 계속 써도 4시간 뒤에 로그아웃된다', async () => {
  await signIn()
  vi.advanceTimersByTime(14 * MINUTE)
  expect((await send('GET', '/auth/session', undefined, true)).status).toBe(200)
  vi.advanceTimersByTime(MINUTE)
  expect((await send('GET', '/auth/session', undefined, true)).body.code).toBe('AUTH_REQUIRED')

  await signIn()
  for (let i = 0; i < 23; i += 1) {
    vi.advanceTimersByTime(10 * MINUTE)
    expect((await search()).status).toBe(200)
  }
  vi.advanceTimersByTime(10 * MINUTE)
  // 4시간이 되는 바로 그때 끝납니다.
  expect((await search()).body.code).toBe('AUTH_REQUIRED')
})

it('이메일과 UP ID로 찾고 회원 유형으로 거른다', async () => {
  await signIn()
  expect((await search({ keyword: 'MEMBER45@' })).body).toMatchObject({ total: 1, items: [{ upId: null }] })
  const byUpId = (await search({ keyword: 'sample-002' })).body
  expect(byUpId.items).toMatchObject([{ userId: '2', email: null }])
  expect((await search({ memberType: 'general', page: 1, pageSize: 20 })).body.total).toBe(15)
  expect((await send('GET', '/members/999')).status).toBe(404)
})

it('7일이 지난 요청만 한 번 시작하고, 실패하면 완료로 표시하지 않는다', async () => {
  await signIn()
  const getReason = async (path: string) => (await send('POST', path)).body.details.reason
  expect(await getReason('/deletions/3/start')).toBe('not_due')
  expect(await getReason('/deletions/5/start')).toBe('cancelled')
  expect(await getReason('/deletions/4/start')).toBe('already_started')
  expect(await getReason('/deletions/4/retry')).toBe('nothing_to_retry')

  expect(await send('POST', '/deletions/2/start')).toMatchObject({ status: 202, body: { status: 'processing' } })
  expect(await getReason('/deletions/2/start')).toBe('already_started')
  vi.advanceTimersByTime(MINUTE)
  const failed = (await send('GET', '/deletions/2')).body
  expect(failed).toMatchObject({ status: 'partial_failed', completedAt: null })
  expect(failed.items.map((item: { status: string }) => item.status)).toEqual(['failed', 'pending', 'pending', 'pending'])

  await send('POST', '/deletions/2/retry')
  vi.advanceTimersByTime(MINUTE)
  expect((await send('GET', '/deletions/2')).body).toMatchObject({ status: 'completed', email: null })
})

it('다시 처리할 때 이미 성공한 항목은 건너뛴다', async () => {
  await signIn()
  await send('POST', '/deletions/6/start')
  vi.advanceTimersByTime(MINUTE)
  const failed = (await send('GET', '/deletions/6')).body
  expect(failed.status).toBe('partial_failed')
  expect(failed.items.map((item: { status: string }) => item.status)).toEqual(['success', 'success', 'failed', 'pending'])

  await send('POST', '/deletions/6/retry')
  vi.advanceTimersByTime(MINUTE)
  const done = (await send('GET', '/deletions/6')).body
  expect(done.status).toBe('completed')
  expect(done.items.slice(0, 2)).toEqual(failed.items.slice(0, 2))
  expect(done.items.map((item: { tryCount: number }) => item.tryCount)).toEqual([1, 1, 2, 1])
})

it('목록은 실제 서버와 같은 쪽 번호 규칙으로 답한다', async () => {
  await signIn()
  const getPage = {
    members: (page: unknown, pageSize: unknown) => search({ page, pageSize }),
    deletions: (page: unknown, pageSize: unknown) => send('GET', `/deletions?page=${page}&pageSize=${pageSize}`),
    contents: (page: unknown, pageSize: unknown) => send('GET', `/contents?page=${page}&pageSize=${pageSize}`),
    inquiries: (page: unknown, pageSize: unknown) => send('GET', `/inquiries?page=${page}&pageSize=${pageSize}`),
  }
  for (const get of Object.values(getPage)) {
    expect(await get(9, 100)).toMatchObject({ status: 200, body: { items: [], page: 9, pageSize: 100 } })
    expect(await get(0, 20)).toMatchObject({ status: 400, body: { code: 'VALIDATION_ERROR', details: { page: 'min_value' } } })
    expect(await get('a', 101)).toMatchObject({ status: 400, body: { details: { page: 'invalid', pageSize: 'max_value' } } })
  }
  const { body } = await getPage.members(2, 40)
  expect(body).toMatchObject({ page: 2, pageSize: 40, total: 45 })
  expect(body.items).toHaveLength(5)
})
