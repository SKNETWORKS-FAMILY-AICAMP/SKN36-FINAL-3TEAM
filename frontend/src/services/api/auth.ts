import type {
  ConsentAgreement,
  ConsentDocument,
  ConsentKind,
  GoogleSignup,
  SessionInfo,
} from '../../types/session'
import { API_BASE, getCsrfToken, request, useMock } from './client'

export function getSession() {
  return request<SessionInfo>('GET', '/auth/session')
}

export function login(username: string, password: string) {
  return request<SessionInfo>('POST', '/auth/login', { username, password })
}

export function logout() {
  return request<void>('POST', '/auth/logout')
}

// TODO(INTEGRATION): Google 로그인 서버가 만들어지면 주소와 필드를 맞추고 실제 계정으로 확인
/** Google 화면으로 이동해야 해서 fetch가 아니라 폼으로 보냅니다. */
export async function startGoogleLogin() {
  if (useMock) {
    window.location.assign('/dev/google')
    return
  }

  const form = document.createElement('form')
  form.method = 'post'
  form.action = `${API_BASE}/auth/google/start`
  const fields = { csrfmiddlewaretoken: await getCsrfToken(), next: '/my' }
  for (const [name, value] of Object.entries(fields)) {
    const input = document.createElement('input')
    input.type = 'hidden'
    input.name = name
    input.value = value
    form.append(input)
  }
  document.body.append(form)
  form.submit()
}

export function getGoogleSignup() {
  return request<GoogleSignup>('GET', '/auth/google/signup')
}

export function completeGoogleSignup(language: string, consents: ConsentAgreement[]) {
  return request<SessionInfo>('POST', '/auth/google/signup', { language, consents })
}

// TODO(PENDING): 가입 대기를 지우는 임시 주소. Google 가입 API가 확정되면 맞춰서 수정
export function cancelGoogleSignup() {
  return request<void>('DELETE', '/auth/google/signup')
}

export function getCurrentConsents(language: string, kind?: ConsentKind) {
  const query = new URLSearchParams({ language })
  if (kind) query.set('kind', kind)
  return request<{ items: ConsentDocument[] }>('GET', `/consents/current?${query}`)
}

// TODO(PENDING): 동의 여러 개를 한 번에 보내는 임시 형식. api.md의 POST /consents가 확정되면 맞춰서 수정
export function saveConsents(language: string, consents: ConsentAgreement[]) {
  return request<unknown>('POST', '/consents', { language, consents })
}
