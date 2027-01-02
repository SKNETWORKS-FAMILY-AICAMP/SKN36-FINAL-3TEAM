// @vitest-environment happy-dom
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import type { AttemptSummary, Dashboard } from '../types/practice'
import { openPage, setupPageTest, waitForPath } from '../test/page'

// Mock을 끈 실제 환경. 결과 조회 API는 아직 일반 회원에게 열려 있지 않아 404를 보냅니다.

setupPageTest()

const attempt: AttemptSummary = {
  attemptId: 'attempt-1', motionId: 'mat-001', level: 'beginner', createdAt: '2027-01-02T00:00:00Z',
  status: 'completed', overallScore: 75, saveOriginal: true, canPlay: true,
}
const dashboard: Dashboard = {
  latestScore: 75, recentFiveAverage: 75, recentFiveCount: 1, highestScore: 75, streakDays: 0, timeZone: 'Australia/Sydney',
  activity: [], resume: null,
}
const answers: Record<string, unknown> = {
  '/auth/session': {
    user: { id: '1', displayName: 'Mina', memberType: 'student', loginMethod: 'up', language: 'en' },
    deletionPending: false, requiredConsents: [], recordingConsentValid: true,
  },
  '/me/dashboard': dashboard,
  '/contents': { items: [{ motionId: 'mat-001', name: 'The Hundred', apparatus: 'mat' }], page: 1, pageSize: 20, total: 1 },
  '/practice/attempts': { items: [attempt], page: 1, pageSize: 20, total: 1 },
  '/practice/attempts/attempt-1/recording-url': { url: 'https://example.invalid/a.wav', expiresAt: '2027-01-02T01:00:00Z' },
}

let requests: string[]

beforeEach(() => {
  vi.stubEnv('VITE_USE_MOCK', 'false')
  requests = []
  vi.stubGlobal('fetch', vi.fn(async (input: string) => {
    const path = new URL(input, 'http://localhost').pathname.replace('/api/v1', '')
    requests.push(path)
    const body = answers[path]
    return new Response(JSON.stringify(body ?? { code: 'NOT_FOUND' }), {
      status: body ? 200 : 404, headers: { 'Content-Type': 'application/json' },
    })
  }))
})

it('마이페이지와 연습 기록은 그대로 보여 주고, 결과 화면으로 가는 링크는 달지 않는다', async () => {
  const play = vi.fn(async () => {})
  vi.stubGlobal('Audio', class { play = play; pause() {} load() {} removeAttribute() {} })
  for (const path of ['/my', '/my/history']) {
    await openPage(path)
    await screen.findAllByText('The Hundred')
    expect(document.querySelector('a[href*="/practice/feedback/"]')).toBeNull()
  }
  fireEvent.click(await screen.findByRole('button', { name: 'Play recording of The Hundred' }))
  await waitFor(() => expect(play).toHaveBeenCalled())
  expect(requests).toContain('/practice/attempts/attempt-1/recording-url')
  expect(requests).not.toContain('/practice/attempts/attempt-1')
})

it('결과 주소를 직접 열면 조회하지 않고 연습 기록으로 안내한다', async () => {
  await openPage('/practice/feedback/attempt-1')
  fireEvent.click(await screen.findByRole('button', { name: 'Practice history' }))
  await waitForPath('/my/history')
  expect(requests).not.toContain('/practice/attempts/attempt-1')
})
