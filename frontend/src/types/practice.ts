// docs/policies/api.md 4장의 응답 모양입니다.

export const levels = ['beginner', 'intermediate', 'advanced'] as const
export type Level = (typeof levels)[number]

export type AttemptStatus = 'queued' | 'processing' | 'completed' | 'deferred' | 'failed'

export type Dashboard = {
  highestScore: number | null
  latestScore: number | null
  recentFiveAverage: number | null
  recentFiveCount: number
  streakDays: number
  timeZone: string
  /** 최근 12주. 0회인 날도 있고 날짜순 */
  activity: { date: string; count: number }[]
  resume: { motionId: string; level: Level } | null
}

export type AttemptSummary = {
  attemptId: string
  motionId: string
  level: Level
  status: AttemptStatus
  /** 완료되지 않았으면 null */
  overallScore: number | null
  saveOriginal: boolean
  canPlay: boolean
  createdAt: string
}

export type AttemptList = {
  items: AttemptSummary[]
  page: number
  pageSize: number
  total: number
}
