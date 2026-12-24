import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { onApiError, request } from './client'

const fetchMock = vi.fn<typeof fetch>()

function respond(status: number, body: unknown) {
  return new Response(status === 204 ? null : JSON.stringify(body), { status })
}

beforeEach(() => {
  vi.stubGlobal('document', { cookie: 'csrftoken=old' })
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  fetchMock.mockReset()
  vi.unstubAllGlobals()
})

it('바꾸는 요청에 CSRF 토큰을 넣는다', async () => {
  fetchMock.mockResolvedValueOnce(respond(204, null))
  await expect(request('POST', '/auth/logout')).resolves.toBeUndefined()
  const [url, options] = fetchMock.mock.calls[0]
  expect(url).toBe('/api/v1/auth/logout')
  expect(options?.headers).toMatchObject({ 'X-CSRFToken': 'old' })
})

it('녹음 파일은 그대로, 나머지는 JSON으로 보낸다', async () => {
  fetchMock.mockImplementation(async () => respond(200, {}))
  const form = new FormData()
  await request('POST', '/practice/attempts', form)
  await request('POST', '/consents', { language: 'en' })
  await request('POST', '/auth/logout')
  const [sentForm, json, empty] = fetchMock.mock.calls.map(([, options]) => options)
  expect(sentForm?.body).toBe(form)
  expect(sentForm?.headers).toEqual({ Accept: 'application/json', 'X-CSRFToken': 'old' })
  expect(json?.body).toBe('{"language":"en"}')
  expect(json?.headers).toMatchObject({ 'Content-Type': 'application/json', 'X-CSRFToken': 'old' })
  expect(empty?.body).toBeUndefined()
  expect(empty?.headers).not.toHaveProperty('Content-Type')
})

it('화면이 스스로 보내는 요청을 구분한다', async () => {
  fetchMock.mockImplementation(async () => respond(200, {}))
  await request('GET', '/admin/auth/session', undefined, { background: true })
  await request('GET', '/admin/members')
  expect(fetchMock.mock.calls[0][1]?.headers).toMatchObject({ 'X-Background': '1' })
  expect(fetchMock.mock.calls[1][1]?.headers).not.toHaveProperty('X-Background')
})

it('CSRF 오류면 토큰을 새로 받아 한 번만 다시 보낸다', async () => {
  fetchMock
    .mockResolvedValueOnce(respond(403, { code: 'CSRF_FAILED' }))
    .mockImplementationOnce(async () => {
      document.cookie = 'csrftoken=new'
      return respond(204, null)
    })
    .mockResolvedValueOnce(respond(403, { code: 'CSRF_FAILED' }))

  await expect(request('POST', '/auth/logout')).rejects.toMatchObject({ code: 'CSRF_FAILED' })
  expect(fetchMock).toHaveBeenCalledTimes(3)
  expect(fetchMock.mock.calls[1][0]).toBe('/api/v1/auth/csrf')
  expect(fetchMock.mock.calls[2][1]?.headers).toMatchObject({ 'X-CSRFToken': 'new' })
})

it('같은 401도 code로 구분하고, 오류를 알려 준다', async () => {
  const listener = vi.fn()
  const stop = onApiError(listener)
  fetchMock.mockResolvedValueOnce(respond(401, { code: 'INVALID_CREDENTIALS' }))
  await expect(request('POST', '/auth/login', {})).rejects.toMatchObject({ code: 'INVALID_CREDENTIALS', status: 401 })
  expect(listener).toHaveBeenCalledWith('INVALID_CREDENTIALS', expect.any(Number))
  stop()
})

it('연결 실패와 형식이 다른 오류를 구분한다', async () => {
  fetchMock.mockRejectedValueOnce(new TypeError('failed'))
  await expect(request('GET', '/auth/session')).rejects.toMatchObject({ code: 'NETWORK_ERROR' })
  fetchMock.mockResolvedValueOnce(new Response('<html>', { status: 502 }))
  await expect(request('GET', '/auth/session')).rejects.toMatchObject({ code: 'SERVER_ERROR', status: 502 })
})
