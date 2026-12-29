// @vitest-environment happy-dom
import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { readMockState, updateMockState } from '../mocks/state'
import { openPage, setupPageTest, waitForPath } from '../test/page'

// 가입 약관과 녹음 동의를 저장하는 동안의 오류, 버전 변경, 중복 제출

setupPageTest()

const agreed = { terms: 'v1', privacy: 'v1' }
const networkText = 'Could not connect. Check your internet connection and try again.'

const screens = [
  { name: '가입 약관', path: '/signup/terms', before: {}, open: ['Open Terms of use', 'Open Privacy notice'], submit: 'Agree & continue', next: '/my' },
  { name: '녹음 동의', path: '/practice/record/mat-001?step=record', before: agreed, open: [/Read the full/], submit: 'Agree & start', next: '/practice/record/mat-001' },
]

/** 문서를 모두 읽고 동의한 뒤의 제출 버튼 */
async function agreeToAll({ open, submit }: (typeof screens)[number]) {
  for (const name of open) {
    fireEvent.click(await screen.findByRole('button', { name }))
    fireEvent.click(screen.getByRole('button', { name: 'Agree' }))
  }
  return screen.getByRole<HTMLButtonElement>('button', { name: submit })
}

function checkedCount() {
  return screen.getAllByRole<HTMLInputElement>('checkbox').filter(({ checked }) => checked).length
}

it.each(screens)('$name: 동의하는 사이에 문서가 바뀌면 체크를 지우고 다시 읽게 한다', async (page) => {
  updateMockState({ account: 'up', agreed: page.before })
  await openPage(page.path)
  const button = await agreeToAll(page)
  expect(button.disabled).toBe(false)
  updateMockState({ consentVersion: 'v2' })
  fireEvent.click(button)
  await screen.findByText(/have been updated/)
  expect(checkedCount()).toBe(0)
  expect(screen.getByRole<HTMLButtonElement>('button', { name: page.submit }).disabled).toBe(true)
  expect(readMockState().agreed).toEqual(page.before)

  // 체크만 눌러서는 동의되지 않고 새 문서가 먼저 열립니다.
  fireEvent.click(screen.getAllByRole('checkbox')[0])
  expect(checkedCount()).toBe(0)
  expect(document.querySelector('dialog[open]')!.textContent).toContain('v2')
})

it.each(screens)('$name: 저장하지 못하면 이유를 알리고 체크를 남긴다', async (page) => {
  updateMockState({ account: 'up', agreed: page.before })
  await openPage(page.path)
  const button = await agreeToAll(page)
  const { ApiError } = await import('../services/api/client')
  vi.spyOn(await import('../services/api/auth'), 'saveConsents').mockRejectedValueOnce(new ApiError('NETWORK_ERROR', 0))
  fireEvent.click(button)
  await screen.findByText(networkText)
  expect(checkedCount()).toBe(page.open.length)
  expect(readMockState().agreed).toEqual(page.before)
  fireEvent.click(button)
  await waitFor(() => expect(screen.queryByRole('button', { name: page.submit })).toBeNull())
  await waitForPath(page.next)
})

it.each(screens)('$name: 저장한 뒤 회원 상태를 받지 못하면 넘어가지 않고, 다시 누르면 이어진다', async (page) => {
  updateMockState({ account: 'up', agreed: page.before })
  await openPage(page.path)
  const button = await agreeToAll(page)
  const { ApiError } = await import('../services/api/client')
  vi.spyOn(await import('../services/api/auth'), 'getSession').mockRejectedValueOnce(new ApiError('NETWORK_ERROR', 0))
  fireEvent.click(button)
  await screen.findByText(networkText)
  expect(Object.keys(readMockState().agreed)).toHaveLength(Object.keys(page.before).length + page.open.length)
  expect(button.disabled).toBe(false)
  fireEvent.click(button)
  await waitFor(() => expect(screen.queryByRole('button', { name: page.submit })).toBeNull())
  await waitForPath(page.next)
})

it.each(screens)('$name: 버튼이 비활성화되기 전에 겹쳐 눌러도 한 번만 저장한다', async (page) => {
  updateMockState({ account: 'up', agreed: page.before })
  await openPage(page.path)
  const button = await agreeToAll(page)
  const save = vi.spyOn(await import('../services/api/auth'), 'saveConsents')
  await act(async () => {
    button.click()
    button.click()
  })
  expect(save).toHaveBeenCalledTimes(1)
  await waitFor(() => expect(screen.queryByRole('button', { name: page.submit })).toBeNull())
})
