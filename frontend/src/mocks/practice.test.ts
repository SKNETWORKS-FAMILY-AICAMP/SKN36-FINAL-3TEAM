import { expect, it } from 'vitest'
import { getMockAttempts, getMockDashboard } from './practice'

it('점수는 완료된 기록만 쓰고, 잔디는 모든 제출을 센다', () => {
  const dashboard = getMockDashboard(true)
  const { items, total } = getMockAttempts(true, 1, 100)
  const scores = items.flatMap(({ overallScore }) => overallScore ?? [])
  expect(dashboard.latestScore).toBe(scores[0])
  expect(dashboard.highestScore).toBe(Math.max(...scores))
  expect(dashboard.recentFiveCount).toBe(5)
  expect(dashboard.activity).toHaveLength(84)
  expect(dashboard.activity.reduce((sum, { count }) => sum + count, 0)).toBe(total)
  expect(items.filter(({ status }) => status !== 'completed').every(({ canPlay }) => !canPlay)).toBe(true)
})

it('기록이 없으면 점수는 null이다', () => {
  expect(getMockDashboard(false)).toMatchObject({
    highestScore: null,
    latestScore: null,
    recentFiveAverage: null,
    recentFiveCount: 0,
    streakDays: 0,
    resume: null,
  })
})

it.each([
  // 2026년 시드니 서머타임: 4월 5일에 끝나고 10월 4일에 시작
  ['끝난 뒤 자정 무렵', '2026-04-20T14:10:00Z'],
  ['끝난 뒤 밤 11시', '2026-04-20T13:30:00Z'],
  ['시작한 뒤 자정 무렵', '2026-10-20T13:10:00Z'],
  ['시작한 뒤 밤 11시', '2026-10-20T12:30:00Z'],
  ['끝난 날', '2026-04-05T13:30:00Z'],
  ['시작한 날', '2026-10-04T12:30:00Z'],
])('서머타임이 %s에도 날짜가 겹치거나 빠지지 않는다', (_, now) => {
  const dates = getMockDashboard(true, Date.parse(now)).activity.map(({ date }) => date)
  expect(dates).toHaveLength(84)
  expect(dates.at(-1)).toBe(new Intl.DateTimeFormat('en-CA', { timeZone: 'Australia/Sydney' }).format(new Date(now)))
  const gaps = dates.slice(1).map((date, index) => Date.parse(date) - Date.parse(dates[index]))
  expect(new Set(gaps)).toEqual(new Set([24 * 60 * 60 * 1000]))
})
