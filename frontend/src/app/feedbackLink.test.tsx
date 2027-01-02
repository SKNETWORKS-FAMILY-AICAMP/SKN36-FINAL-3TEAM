// @vitest-environment happy-dom
import { screen } from '@testing-library/react'
import { expect, it } from 'vitest'
import { updateMockState } from '../mocks/state'
import { openPage, setupPageTest } from '../test/page'

setupPageTest()

const getFeedbackLinks = () => document.querySelectorAll('main a[href^="/practice/feedback/"]').length

async function openWithRecords(path: string) {
  updateMockState({ account: 'up', agreed: { terms: 'v1', privacy: 'v1' }, hasPractice: true })
  await openPage(path)
}

it('피드백 화면이 없는 동안에는 기록에 피드백 링크를 두지 않는다', async () => {
  await openWithRecords('/my')
  await screen.findByRole('link', { name: /See all/ })
  expect(getFeedbackLinks()).toBe(0)

  await openWithRecords('/my/history')
  await screen.findAllByRole('button', { name: /^Play recording/ })
  expect(getFeedbackLinks()).toBe(0)
})
