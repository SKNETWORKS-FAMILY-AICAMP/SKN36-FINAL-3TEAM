// @vitest-environment happy-dom
import { screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { updateMockState } from '../mocks/state'
import { openPage, setupPageTest } from '../test/page'

setupPageTest()

afterEach(() => {
  vi.doUnmock('../pages/my/feedback')
})

const getFeedbackLinks = () => document.querySelectorAll('main a[href^="/practice/feedback/"]').length

async function openWithRecords(path: string) {
  updateMockState({ account: 'up', agreed: { terms: 'v1', privacy: 'v1' }, hasPractice: true })
  await openPage(path)
}

it('피드백 화면이 없는 동안에는 기록에 링크와 피드백 안내를 두지 않는다', async () => {
  await openWithRecords('/my')
  await screen.findByRole('link', { name: /See all/ })
  expect(getFeedbackLinks()).toBe(0)

  await openWithRecords('/my/history')
  await screen.findByText('Your practices, newest first.')
  expect(getFeedbackLinks()).toBe(0)
  expect(screen.getAllByRole('button', { name: /^Play recording/ }).length).toBeGreaterThan(0)
})

it('값 하나를 켜면 두 화면의 링크와 안내가 돌아온다', async () => {
  vi.doMock('../pages/my/feedback', async (original) => ({
    ...(await original<typeof import('../pages/my/feedback')>()),
    feedbackReady: true,
  }))
  await openWithRecords('/my')
  await screen.findByRole('link', { name: /See all/ })
  expect(getFeedbackLinks()).toBe(3)

  await openWithRecords('/my/history')
  await screen.findByText('Select a record to review transcript and feedback.')
  expect(getFeedbackLinks()).toBeGreaterThan(3)
})
