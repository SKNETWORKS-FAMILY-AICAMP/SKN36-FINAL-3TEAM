import { expect, it } from 'vitest'
import { formatDate, formatScore, getSydneyHour } from './format'

const now = new Date('2026-12-22T12:00:00Z')

it('날짜를 시드니 기준으로 표시한다', () => {
  // 시드니는 서머타임이라 UTC보다 11시간 빠릅니다.
  expect(formatDate('2026-12-18T13:30:00Z', 'en', now)).toBe('Dec 19')
  expect(formatDate('2025-12-31T12:00:00Z', 'en', now)).toBe('Dec 31, 2025')
  expect(getSydneyHour(new Date('2026-12-22T13:00:00Z'))).toBe(0)
})

it('점수가 없으면 —로 표시한다', () => {
  expect(formatScore(null)).toBe('—')
  expect(formatScore(0)).toBe('0%')
})
