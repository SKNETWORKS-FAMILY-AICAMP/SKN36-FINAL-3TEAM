export const API_BASE = '/api/v1'

// TODO(INTEGRATION): 실제 Google 로그인을 확인하고 콘텐츠 API가 만들어지면 .env.development의 VITE_USE_MOCK을 false로 바꾸고 확인
// 운영 빌드에서는 설정과 상관없이 항상 실제 서버를 씁니다.
export const useMock = import.meta.env.DEV && import.meta.env.VITE_USE_MOCK === 'true'

type Method = 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE'

/** 화면은 HTTP 숫자가 아니라 code로 상황을 구분합니다. (api.md 1장) */
export class ApiError extends Error {
  readonly code: string
  readonly status: number
  readonly details: unknown

  constructor(code: string, status: number, details: unknown = null) {
    super(code)
    this.name = 'ApiError'
    this.code = code
    this.status = status
    this.details = details
  }
}

export function getErrorCode(error: unknown): string {
  return error instanceof ApiError ? error.code : 'SERVER_ERROR'
}

/** startedAt: 요청을 보낸 시각(performance.now) */
type ErrorListener = (code: string, startedAt: number) => void
const errorListeners = new Set<ErrorListener>()

/** 어느 화면에서 나온 오류든 한곳에서 로그인 상태를 처리할 수 있게 알려 줍니다. */
export function onApiError(listener: ErrorListener) {
  errorListeners.add(listener)
  return () => {
    errorListeners.delete(listener)
  }
}

function readCsrfToken() {
  return document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/)?.[1]
}

/** 로그인하면 토큰이 바뀌므로 저장하지 않고 쓸 때마다 읽습니다. */
export async function getCsrfToken(renew = false): Promise<string> {
  if (renew || !readCsrfToken()) {
    await fetch(`${API_BASE}/auth/csrf`, { credentials: 'same-origin' })
  }
  return readCsrfToken() ?? ''
}

type MockFetch = (method: Method, path: string, body: unknown, background: boolean) => Promise<Response>
let customMock: MockFetch | null = null

/** 관리자 웹처럼 다른 가짜 서버를 쓸 때 부릅니다. */
export function setMockFetch(mock: MockFetch) {
  customMock = mock
}

type RequestOptions = {
  /** 회원이나 관리자가 누른 것이 아니라 화면이 스스로 보내는 요청. 서버가 이용 시간으로 치지 않습니다. */
  background?: boolean
}

async function send(method: Method, path: string, body: unknown, renewCsrf: boolean, background: boolean) {
  if (useMock) {
    const mock: MockFetch = customMock ?? (await import('../../mocks/server')).mockFetch
    return mock(method, path, body, background)
  }

  const headers: Record<string, string> = { Accept: 'application/json' }
  if (background) headers['X-Background'] = '1'
  // 녹음 파일(FormData)은 그대로 보냅니다. Content-Type은 브라우저가 구분 값과 함께 넣습니다.
  const isForm = body instanceof FormData
  if (body !== undefined && !isForm) headers['Content-Type'] = 'application/json'
  if (method !== 'GET') headers['X-CSRFToken'] = await getCsrfToken(renewCsrf)

  return fetch(`${API_BASE}${path}`, {
    method,
    headers,
    credentials: 'same-origin',
    body: body === undefined || isForm ? body : JSON.stringify(body),
  })
}

async function toApiError(response: Response) {
  const data: unknown = await response.json().catch(() => null)
  const { code, details } = (data ?? {}) as { code?: unknown; details?: unknown }
  return new ApiError(typeof code === 'string' ? code : 'SERVER_ERROR', response.status, details)
}

export async function request<T>(
  method: Method,
  path: string,
  body?: unknown,
  { background = false }: RequestOptions = {},
): Promise<T> {
  const startedAt = performance.now()
  try {
    let response = await send(method, path, body, false, background)
    let error = response.ok ? null : await toApiError(response)

    if (error?.code === 'CSRF_FAILED') {
      response = await send(method, path, body, true, background)
      error = response.ok ? null : await toApiError(response)
    }

    if (error) throw error
    return (response.status === 204 ? undefined : await response.json()) as T
  } catch (cause) {
    // 서버에 연결하지 못했거나 응답을 읽지 못한 경우
    const error = cause instanceof ApiError ? cause : new ApiError('NETWORK_ERROR', 0)
    errorListeners.forEach((listener) => listener(error.code, startedAt))
    throw error
  }
}
