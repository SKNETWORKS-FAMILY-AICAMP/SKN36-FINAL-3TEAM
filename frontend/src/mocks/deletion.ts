import type { DeletionStatus, EmailCode } from '../types/account'
import { fail, json } from './response'
import { updateMockState, type MockState } from './state'

// api.md 6장(탈퇴)과 같은 주소, 필드, 오류를 돌려줍니다. 이메일은 실제로 보내지 않습니다.

// TODO(TEMP): 개발용 비밀번호와 이메일 코드. 기본 설정을 실제 서버로 바꾸면 삭제
export const MOCK_PASSWORD = 'pilates123'
export const MOCK_EMAIL_CODE = '123456'

const DAY = 24 * 60 * 60 * 1000
const FIVE_MINUTES = 5 * 60 * 1000

export function daysAgo(days: number) {
  return new Date(Date.now() - days * DAY).toISOString()
}

function isStarted({ username, startedDeletions }: MockState) {
  return username !== null && startedDeletions.includes(username)
}

/** 탈퇴를 요청하지 않은 계정이면 null */
export function toDeletion(state: MockState): DeletionStatus | null {
  const requestedAt = state.username && state.deletions[state.username]
  if (!requestedAt) return null
  return {
    status: 'received',
    requestedAt,
    scheduledAt: new Date(Date.parse(requestedAt) + 7 * DAY).toISOString(),
    canCancel: !isStarted(state),
    language: state.language,
  }
}

function sendCode({ account, emailCode }: MockState) {
  if (account !== 'google') return fail(409, 'INVALID_STATE')
  if (emailCode && Date.now() - emailCode.sentAt < 60 * 1000) return fail(429, 'RATE_LIMITED')
  const sentAt = Date.now()
  updateMockState({ emailCode: { sentAt, wrongCount: 0 } })
  const expiresAt = new Date(sentAt + FIVE_MINUTES).toISOString()
  return json(202, { maskedEmail: 's***@example.com', expiresAt } satisfies EmailCode)
}

function reauthenticate(body: unknown, { account, emailCode }: MockState) {
  const { password, code } = (body ?? {}) as { password?: string; code?: string }
  if (account === 'up') {
    if (!password) return fail(400, 'VALIDATION_ERROR')
    if (password !== MOCK_PASSWORD) return fail(401, 'INVALID_CREDENTIALS')
  } else {
    if (!code) return fail(400, 'VALIDATION_ERROR')
    if (!emailCode || Date.now() - emailCode.sentAt > FIVE_MINUTES) return fail(401, 'INVALID_CREDENTIALS')
    if (emailCode.wrongCount >= 5) return fail(429, 'RATE_LIMITED')
    if (code !== MOCK_EMAIL_CODE) {
      updateMockState({ emailCode: { ...emailCode, wrongCount: emailCode.wrongCount + 1 } })
      return fail(401, 'INVALID_CREDENTIALS')
    }
  }
  const now = Date.now()
  updateMockState({ reauthenticatedAt: now, emailCode: null })
  return json(200, { reauthenticated: true, expiresAt: new Date(now + FIVE_MINUTES).toISOString() })
}

/** 탈퇴를 취소하면 null을 돌려주고, 회원 상태는 부른 쪽에서 응답합니다. */
export function handleDeletion(method: string, path: string, body: unknown, state: MockState): Response | null {
  const username = state.username ?? ''
  const deletion = toDeletion(state)
  const route = `${method} ${path}`

  if (route === 'GET /me/deletion') return json(200, deletion)
  if (route === 'POST /me/deletion/cancel') {
    if (isStarted(state)) return fail(409, 'DELETION_ALREADY_STARTED')
    const deletions = { ...state.deletions }
    delete deletions[username]
    updateMockState({ deletions })
    return null
  }

  if (deletion) return fail(403, 'ACCOUNT_DELETION_PENDING')
  if (route === 'POST /me/deletion/email-code') return sendCode(state)
  if (route === 'POST /me/deletion/reauth') return reauthenticate(body, state)
  if (route !== 'POST /me/deletion') return fail(404, 'NOT_FOUND')

  if (!state.reauthenticatedAt || Date.now() - state.reauthenticatedAt > FIVE_MINUTES) {
    return fail(403, 'REAUTH_REQUIRED')
  }
  const deletions = { ...state.deletions, [username]: new Date().toISOString() }
  const requested = toDeletion({ ...state, deletions })
  updateMockState({ deletions, account: null, reauthenticatedAt: null })
  return json(202, requested)
}
