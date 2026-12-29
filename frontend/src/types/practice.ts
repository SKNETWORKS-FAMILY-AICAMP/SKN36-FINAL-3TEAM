// docs/policies/api.md 4장과 5장의 모양입니다. 5장은 아직 확정되지 않았습니다.

import type { Page } from './page'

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

export type AttemptList = Page<AttemptSummary>

/** 평가 기준 v0.5-test의 항목. 서버의 backend/practice/rubric.py와 같습니다. 예전 기록에는 다른 항목이 있을 수 있습니다. */
export const criterionKeys = ['completeness', 'accuracy', 'structure', 'teaching', 'naturalness'] as const
export type CriterionKey = (typeof criterionKeys)[number]

/** 녹음 최대 길이(초). 서버의 backend/practice/audio.py와 같습니다. 정확히 이 길이까지 받습니다. */
export const MAX_RECORDING_SECONDS = 120

export type NewAttempt = {
  /** 16kHz, 모노, 16비트 PCM WAV. 120초, 12MiB(12,582,912바이트)까지 */
  audio: Blob
  motionId: string
  level: Level
  saveOriginal: boolean
  /** 화면이 제출마다 만드는 고유 번호 */
  requestKey: string
}

export type AttemptAccepted = { attemptId: string; status: AttemptStatus }

/** 상태에 해당하지 않는 값은 오지 않습니다. */
export type AttemptDetail = {
  attemptId: string
  motionId: string
  level: Level
  createdAt: string
  status: AttemptStatus
  rubricVersion: string
  runNo: number
  saveOriginal: boolean
  canPlay: boolean
  canRetry: boolean
  retryBlockedReason: string | null
  recordingExpiresAt: string | null
  overallScore?: number
  criteria?: { key: string; score: number; reason: string }[]
  correction?: string
  failureReason?: string
}
