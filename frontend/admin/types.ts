// docs/policies/api.md 7장의 응답 모양입니다.

export type AdminSession = {
  admin: { id: string; displayName: string }
  /** 활동해도 늘어나지 않는 최대 로그인 시각 */
  expiresAt: string
}

export type Page<T> = { items: T[]; page: number; pageSize: number; total: number }

export type MemberType = 'student' | 'general'

export type DeletionStatus = 'received' | 'processing' | 'partial_failed' | 'completed' | 'cancelled'

export type Member = {
  userId: string
  upId: string | null
  email: string | null
  memberType: MemberType | null
  joinedAt: string
  attemptCount: number
  highestScore: number | null
  latestScore: number | null
  recentFiveAverage: number | null
  deletionStatus: DeletionStatus | null
}

export type DeletionSummary = {
  requestId: string
  userId: string
  upId: string | null
  email: string | null
  status: DeletionStatus
  requestedAt: string
  /** 삭제를 시작할 수 있는 시각 */
  scheduledAt: string
  startedAt: string | null
  completedAt: string | null
  /** 7일이 지나 처리할 차례인지 */
  isDue: boolean
  /** 지금 삭제를 시작할 수 있는지. 삭제·보관 기준이 승인되기 전에는 서버가 항상 false를 보냅니다. */
  canStart: boolean
}

export type DeletionItem = {
  item: 'recording' | 'practice' | 'chat' | 'inquiry' | 'profile'
  status: 'pending' | 'success' | 'failed'
  tryCount: number
  processedAt: string | null
}

export type Deletion = DeletionSummary & { items: DeletionItem[] }
