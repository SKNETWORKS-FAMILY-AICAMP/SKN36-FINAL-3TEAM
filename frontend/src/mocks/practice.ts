import type { CueHint, Motion } from '../types/content'
import {
  criterionKeys,
  levels,
  MAX_RECORDING_SECONDS,
  type AttemptDetail,
  type AttemptSummary,
  type Dashboard,
} from '../types/practice'
import { fail, json } from './response'

// TODO(TEMP): 예시 동작과 연습 기록. 콘텐츠 API를 연결하고 기본 설정을 실제 서버로 바꾸면 필요 없음
export const mockMotions: Motion[] = [
  { motionId: 'mat-001', name: 'The Hundred', apparatus: 'mat' },
  { motionId: 'mat-002', name: 'Roll Up', apparatus: 'mat' },
  { motionId: 'mat-003', name: 'Single Leg Stretch', apparatus: 'mat' },
  { motionId: 'reformer-001', name: 'Footwork (Parallel Heels)', apparatus: 'reformer' },
  // 아래 둘은 서버에 아직 없는 테스트 전용 동작
  { motionId: 'reformer-002', name: 'Hundreds (test only)', apparatus: 'reformer' },
  { motionId: 'reformer-003', name: 'Leg Circles (test only)', apparatus: 'reformer' },
]

/** 화면 시안의 예시 문장. 승인된 교재 문장이 아님 */
export const mockCueHints: Record<string, CueHint> = {
  'mat-001': { sentence: 'Inhale for five counts, exhale for five counts.', keywords: ['inhale', 'exhale', 'five counts'] },
}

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

type Submitted = Pick<AttemptSummary, 'attemptId' | 'motionId' | 'level' | 'saveOriginal' | 'createdAt'> & {
  owner: string
  requestKey: string
  audio: Blob
  runNo: number
  queuedAt: number
}

const MAX_BYTES = 12 * 1024 * 1024
/** 최대 길이의 WAV 크기: 머리말 44바이트 + 1초에 32,000바이트(16kHz, 모노, 16비트) */
const MAX_LENGTH_BYTES = 44 + MAX_RECORDING_SECONDS * 32_000
const DAY = 24 * 60 * 60 * 1000
const RESULTS = { beginner: 'completed', intermediate: 'deferred', advanced: 'failed' } as const
const SCORES = { completeness: 80, accuracy: 100, structure: 85, teaching: 70, naturalness: 100 }

/** 화면에서 제출한 연습, 최신순. 새로고침하면 사라집니다. */
const submitted: Submitted[] = []

/** 1초 기다리고 2초 분석합니다. 초급은 완료, 중급은 판정 보류, 고급은 실패로 끝나고, 다시 분석하면 완료됩니다. */
function getStatus({ level, runNo, queuedAt }: Submitted, now: number) {
  if (now - queuedAt < 1000) return 'queued'
  if (now - queuedAt < 3000) return 'processing'
  return runNo > 1 ? 'completed' : RESULTS[level]
}

function getAttempts(hasPractice: boolean, now: number, owner: string | null): AttemptSummary[] {
  const mine = submitted.filter((item) => item.owner === owner).map((item): AttemptSummary => {
    const { attemptId, motionId, level, saveOriginal, createdAt } = item
    const status = getStatus(item, now)
    const completed = status === 'completed'
    return {
      attemptId, motionId, level, status, overallScore: completed ? 87 : null, saveOriginal,
      canPlay: saveOriginal && completed, createdAt,
    }
  })
  return [...mine, ...(hasPractice ? createAttempts(now) : [])]
}

function getDetail(attempt: AttemptSummary, now: number): AttemptDetail {
  const { overallScore, ...rest } = attempt
  const mine = submitted.find(({ attemptId }) => attemptId === attempt.attemptId)
  const { status } = rest
  const ended = status === 'deferred' || status === 'failed'
  const expiresAt = (mine ? mine.queuedAt + 3000 : Date.parse(rest.createdAt)) + DAY
  const waiting = status === 'queued' || status === 'processing'
  const expired = status === 'failed' && expiresAt <= now
  return {
    ...rest,
    rubricVersion: 'v0.5-test',
    runNo: mine?.runNo ?? 1,
    canRetry: status === 'failed' && !expired,
    retryBlockedReason: waiting ? 'in_progress' : expired ? 'recording_expired' : null,
    recordingExpiresAt: ended ? new Date(expiresAt).toISOString() : null,
    ...(overallScore !== null && {
      overallScore,
      // 예시 기록은 모든 항목을 종합 점수와 같게 합니다. 그래야 가중합도 맞습니다.
      criteria: criterionKeys.map((key) => ({
        key,
        score: mine ? SCORES[key] : overallScore,
        reason: `Sample reason for ${key}.`,
      })),
      correction: 'Exhale as you press the carriage out, keeping a slight bend in your knees.',
    }),
    ...(status === 'failed' && { failureReason: 'ai_error' }),
  }
}

/** 서버가 녹음을 지웠을 때: 피드백만 고르고 완료됐거나, 실패·보류한 지 24시간이 지남 */
function isDeleted(item: Submitted, now: number) {
  const status = getStatus(item, now)
  if (status === 'completed') return !item.saveOriginal
  return (status === 'deferred' || status === 'failed') && now >= item.queuedAt + 3000 + DAY
}

/** 크기가 같은 두 녹음의 소리가 같은지 */
async function isSameAudio(first: Blob, second: Blob) {
  const [a, b] = await Promise.all([first, second].map(async (audio) => new Uint8Array(await audio.arrayBuffer())))
  return a.every((byte, index) => byte === b[index])
}

// TODO(PENDING): api.md 5장이 확정되면 맞춰서 수정. 녹음의 형식은 실제 서버만 확인하고, 길이는 크기로 계산함
async function submit(form: FormData, owner: string, canRecord: boolean) {
  const [audio, motionId, level, saveOriginal, requestKey] =
    ['audio', 'motionId', 'level', 'saveOriginal', 'requestKey'].map((name) => form.get(name))
  const knownLevel = levels.find((item) => item === level)
  const known = mockMotions.some((motion) => motion.motionId === motionId)
  if (!(audio instanceof Blob) || !known || !knownLevel || !requestKey) return fail(400, 'VALIDATION_ERROR')
  const values = { motionId: String(motionId), level: knownLevel, saveOriginal: saveOriginal === 'true' }
  const same = submitted.find((item) => item.owner === owner && item.requestKey === requestKey)
  if (same) {
    const sameValues =
      same.motionId === values.motionId && same.level === values.level && same.saveOriginal === values.saveOriginal
    if (!sameValues || same.audio.size !== audio.size) return fail(409, 'INVALID_STATE')
    if (isDeleted(same, Date.now())) {
      return fail(409, 'INVALID_STATE', { reason: 'recording_unavailable', attemptId: same.attemptId })
    }
    if (!(await isSameAudio(same.audio, audio))) return fail(409, 'INVALID_STATE')
    return json(202, { attemptId: same.attemptId, status: getStatus(same, Date.now()) })
  }
  if (!canRecord) return fail(403, 'RECORDING_CONSENT_REQUIRED')
  if (audio.size > MAX_BYTES) return fail(413, 'FILE_TOO_LARGE')
  if (audio.size > MAX_LENGTH_BYTES) return fail(422, 'AUDIO_TOO_LONG')
  const now = Date.now()
  const attemptId = crypto.randomUUID()
  submitted.unshift({
    ...values, attemptId, owner, requestKey: String(requestKey), audio, runNo: 1, queuedAt: now,
    createdAt: new Date(now).toISOString(),
  })
  return json(202, { attemptId, status: 'queued' })
}

type Member = { username: string | null; hasPractice: boolean; canRecord: boolean; recordingWithdrawnAt: string | null }

/** 녹음 제출, 결과 조회, 다시 분석. 다른 주소면 null */
export async function handleAttempt(
  method: string,
  path: string,
  body: unknown,
  member: Member,
): Promise<Response | null> {
  const owner = member.username ?? ''
  if (method === 'POST' && path === '/practice/attempts') {
    return body instanceof FormData ? submit(body, owner, member.canRecord) : fail(415, 'UNSUPPORTED_MEDIA_TYPE')
  }
  const [, id, retry] = path.match(/^\/practice\/attempts\/([^/]+)(\/retry)?$/) ?? []
  if (!id || method !== (retry ? 'POST' : 'GET')) return null

  const now = Date.now()
  const attempt = getAttempts(member.hasPractice, now, owner).find((item) => item.attemptId === decodeURIComponent(id))
  if (!attempt) return fail(404, 'NOT_FOUND')
  const detail = getDetail(attempt, now)
  if (!retry) return json(200, { ...detail, canPlay: detail.canPlay && !member.recordingWithdrawnAt })

  const { runNo } = (body ?? {}) as { runNo?: unknown }
  if (!Number.isInteger(runNo) || Number(runNo) < 1 || Number(runNo) > detail.runNo) {
    return fail(400, 'VALIDATION_ERROR', { runNo: 'invalid' })
  }
  if (runNo === detail.runNo) {
    if (!detail.canRetry) return fail(409, 'RETRY_NOT_AVAILABLE')
    if (!member.canRecord) return fail(403, 'RECORDING_CONSENT_REQUIRED')
    const mine = submitted.find((item) => item.attemptId === attempt.attemptId)
    if (mine) Object.assign(mine, { runNo: mine.runNo + 1, queuedAt: now })
    return json(202, { attemptId: attempt.attemptId, status: 'queued' })
  }
  return json(202, { attemptId: attempt.attemptId, status: attempt.status })
}

/** 없는 기록이거나 재생할 수 없으면 false */
export function canPlayMockAttempt(hasPractice: boolean, attemptId: string, owner: string | null = null): boolean {
  return getAttempts(hasPractice, Date.now(), owner).some((attempt) => attempt.attemptId === attemptId && attempt.canPlay)
}

export function getMockAttempts(hasPractice: boolean, owner: string | null = null) {
  return getAttempts(hasPractice, Date.now(), owner)
}

export function getMockDashboard(hasPractice: boolean, now = Date.now(), owner: string | null = null): Dashboard {
  const attempts = getAttempts(hasPractice, now, owner)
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

/** 재생과 제출 확인용 1초짜리 소리. 서버가 받는 형식(16kHz, 모노, 16비트)입니다. */
export function createMockAudioUrl(): string {
  const rate = 16_000
  const bytes = new Uint8Array(44 + rate * 2)
  const view = new DataView(bytes.buffer)
  const write = (offset: number, text: string) => bytes.set(new TextEncoder().encode(text), offset)
  write(0, 'RIFF')
  view.setUint32(4, 36 + rate * 2, true)
  write(8, 'WAVEfmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, rate, true)
  view.setUint32(28, rate * 2, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  write(36, 'data')
  view.setUint32(40, rate * 2, true)
  for (let i = 0; i < rate; i += 1) {
    view.setInt16(44 + i * 2, Math.round(7500 * Math.sin((2 * Math.PI * 440 * i) / rate)), true)
  }
  return `data:audio/wav;base64,${btoa(String.fromCharCode(...bytes))}`
}
