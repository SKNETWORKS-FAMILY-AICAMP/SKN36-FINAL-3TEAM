import { beforeEach, expect, it, vi } from 'vitest'
import { MOCK_PASSWORD, mockFetch } from './server'
import { updateMockState } from './state'

async function send(method: string, path: string, body?: unknown) {
  const response = await mockFetch(method, path, body)
  return { status: response.status, body: response.status === 204 ? null : await response.json() }
}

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
