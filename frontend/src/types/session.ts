// docs/policies/api.md 3장의 응답 모양입니다.

export type MemberConsentKind = 'terms' | 'privacy'
export type ConsentKind = MemberConsentKind | 'recording_ai'

export type SessionInfo = {
  /** 탈퇴 중이면 null */
  user: {
    id: string
    displayName: string
    memberType: 'student' | 'general'
    loginMethod: 'up' | 'google'
    language: 'en' | 'ko' | 'zh'
  } | null
  deletionPending: boolean
  requiredConsents: MemberConsentKind[]
  recordingConsentValid: boolean
}

export type GoogleSignup = {
  pending: boolean
  displayName: string | null
  email: string | null
}

export type ConsentDocument = {
  kind: ConsentKind
  version: string
  language: string
  content: string
}

export type ConsentAgreement = { kind: ConsentKind; version: string; agreed: true }
