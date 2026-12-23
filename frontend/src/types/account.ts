// docs/policies/api.md 6장의 응답 모양입니다.

export type EmailCode = { maskedEmail: string; expiresAt: string }

export type DeletionStatus = {
  status: string
  requestedAt: string
  /** 삭제를 시작할 수 있는 시각. 삭제가 끝나는 시각이 아님 */
  scheduledAt: string
  canCancel: boolean
  language: 'en' | 'ko' | 'zh'
}
