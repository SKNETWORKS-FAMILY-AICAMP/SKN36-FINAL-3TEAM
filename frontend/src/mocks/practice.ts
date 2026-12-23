import type { Motion } from '../types/content'
import { levels, type AttemptList, type AttemptSummary, type Dashboard } from '../types/practice'

// TODO(TEMP): 예시 동작과 연습 기록. 콘텐츠 API를 연결하고 기본 설정을 실제 서버로 바꾸면 필요 없음
export const mockMotions: Motion[] = [
  { motionId: 'mat-001', name: 'The Hundred', apparatus: 'mat' },
  { motionId: 'mat-002', name: 'Roll Up', apparatus: 'mat' },
  { motionId: 'mat-003', name: 'Single Leg Stretch', apparatus: 'mat' },
  { motionId: 'reformer-001', name: 'Footwork', apparatus: 'reformer' },
  { motionId: 'reformer-002', name: 'Elephant', apparatus: 'reformer' },
  { motionId: 'reformer-003', name: 'Leg Circles', apparatus: 'reformer' },
]

const TIME_ZONE = 'Australia/Sydney'
const DAYS = 84
const countPattern = [2, 1, 1, 0, 1, 0, 3, 0, 0, 1, 4]

// en-CA는 날짜를 2026-12-22 모양으로 씁니다.
const toSydneyDate = new Intl.DateTimeFormat('en-CA', { timeZone: TIME_ZONE })

/**
 * 시드니 날짜에서 며칠 전의 날짜. 서머타임이 바뀌는 날은 24시간이 아니라서
 * 시각을 빼지 않고 달력 날짜로 계산합니다.
 */
function getSydneyDateBefore(now: number, days: number): string {
  const today = new Date(`${toSydneyDate.format(now)}T00:00:00Z`)
  today.setUTCDate(today.getUTCDate() - days)
  return today.toISOString().slice(0, 10)
}

/** 최신순. 날짜마다 정해진 횟수만큼 만듭니다. */
function createAttempts(now: number): AttemptSummary[] {
  const attempts: AttemptSummary[] = []
  for (let day = 0; day < DAYS; day += 1) {
    // UTC 02시는 서머타임과 상관없이 시드니에서 같은 날 낮입니다.
    const lastTime = day === 0 ? now : Date.parse(`${getSydneyDateBefore(now, day)}T02:00:00Z`)
    for (let turn = 0; turn < countPattern[day % countPattern.length]; turn += 1) {
      const index = attempts.length
      const status = ({ 2: 'deferred', 4: 'failed' } as const)[index] ?? 'completed'
      const saveOriginal = index % 3 !== 1
      attempts.push({
        attemptId: `sample-${index + 1}`,
        motionId: mockMotions[index % mockMotions.length].motionId,
        level: levels[(index + 1) % levels.length],
        status,
        overallScore: status === 'completed' ? 70 + ((index * 7 + 12) % 23) : null,
        saveOriginal,
        canPlay: saveOriginal && status === 'completed',
        createdAt: new Date(lastTime - turn * 1000).toISOString(),
      })
    }
  }
  return attempts
}

/** 없는 기록이거나 재생할 수 없으면 false */
export function canPlayMockAttempt(hasPractice: boolean, attemptId: string): boolean {
  const attempts = hasPractice ? createAttempts(Date.now()) : []
  return attempts.some((attempt) => attempt.attemptId === attemptId && attempt.canPlay)
}

export function getMockAttempts(hasPractice: boolean, page: number, pageSize: number): AttemptList {
  const attempts = hasPractice ? createAttempts(Date.now()) : []
  const start = (page - 1) * pageSize
  return { items: attempts.slice(start, start + pageSize), page, pageSize, total: attempts.length }
}

export function getMockDashboard(hasPractice: boolean, now = Date.now()): Dashboard {
  const attempts = hasPractice ? createAttempts(now) : []
  const scores = attempts.flatMap(({ overallScore }) => (overallScore === null ? [] : [overallScore]))
  const recentFive = scores.slice(0, 5)

  const counts = new Map<string, number>()
  for (const { createdAt } of attempts) {
    const date = toSydneyDate.format(new Date(createdAt))
    counts.set(date, (counts.get(date) ?? 0) + 1)
  }
  const activity = Array.from({ length: DAYS }, (_, index) => {
    const date = getSydneyDateBefore(now, DAYS - 1 - index)
    return { date, count: counts.get(date) ?? 0 }
  })
  const fromToday = activity.toReversed()
  if (fromToday[0].count === 0) fromToday.shift()
  const gap = fromToday.findIndex(({ count }) => count === 0)

  return {
    highestScore: scores.length > 0 ? Math.max(...scores) : null,
    latestScore: scores[0] ?? null,
    recentFiveAverage:
      recentFive.length > 0
        ? Math.round(recentFive.reduce((sum, score) => sum + score, 0) / recentFive.length)
        : null,
    recentFiveCount: recentFive.length,
    streakDays: gap === -1 ? fromToday.length : gap,
    timeZone: TIME_ZONE,
    activity,
    resume: attempts[0] ? { motionId: attempts[0].motionId, level: attempts[0].level } : null,
  }
}

/** 재생 확인용 1초짜리 소리 */
export function createMockAudioUrl(): string {
  const rate = 8000
  const bytes = new Uint8Array(44 + rate)
  const view = new DataView(bytes.buffer)
  const write = (offset: number, text: string) => bytes.set(new TextEncoder().encode(text), offset)
  write(0, 'RIFF')
  view.setUint32(4, 36 + rate, true)
  write(8, 'WAVEfmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, rate, true)
  view.setUint32(28, rate, true)
  view.setUint16(32, 1, true)
  view.setUint16(34, 8, true)
  write(36, 'data')
  view.setUint32(40, rate, true)
  for (let i = 0; i < rate; i += 1) {
    bytes[44 + i] = 128 + Math.round(30 * Math.sin((2 * Math.PI * 440 * i) / rate))
  }
  return `data:audio/wav;base64,${btoa(String.fromCharCode(...bytes))}`
}
