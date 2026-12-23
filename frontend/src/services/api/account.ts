import type { DeletionStatus, EmailCode } from '../../types/account'
import type { ConsentStatus, SessionInfo } from '../../types/session'
import { request } from './client'

// TODO(INTEGRATION): Google 로그인과 이메일 발송을 연결하면 Google 회원의 탈퇴 코드를 실제로 확인

export function saveLanguage(language: string) {
  return request<SessionInfo>('PATCH', '/me/settings', { language })
}

export function getMyConsents() {
  return request<{ items: ConsentStatus[] }>('GET', '/me/consents')
}

export function withdrawRecordingConsent() {
  return request<{ items: ConsentStatus[] }>('POST', '/me/consents/recording_ai/withdraw')
}

/** Google 회원에게 6자리 코드를 이메일로 보냅니다. 주소는 서버가 정합니다. */
export function sendDeletionCode() {
  return request<EmailCode>('POST', '/me/deletion/email-code')
}

/** UP 회원은 password, Google 회원은 code를 보냅니다. */
export function confirmIdentity(proof: { password: string } | { code: string }) {
  return request<{ reauthenticated: boolean; expiresAt: string }>('POST', '/me/deletion/reauth', proof)
}

export function requestDeletion() {
  return request<DeletionStatus>('POST', '/me/deletion')
}

/** 탈퇴 요청이 없으면 null */
export function getDeletion() {
  return request<DeletionStatus | null>('GET', '/me/deletion')
}

export function cancelDeletion() {
  return request<SessionInfo>('POST', '/me/deletion/cancel')
}
