// @vitest-environment happy-dom
import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { MOCK_PASSWORD } from '../mocks/deletion'
import { signInMockMember, updateMockState } from '../mocks/state'
import { openPage, setupPageTest, submit, type, waitForPath } from '../test/page'

// 새로고침 없이 회원이 바뀌는 경우입니다. 이전 회원의 질문, 답변, 쓰던 글이 남으면 안 됩니다.

const question = 'What is the setup for Hundreds?'
const answer = 'The sample note includes a preparation check for Hundreds.'
const agreed = { terms: 'v1', privacy: 'v1' } as const

setupPageTest()

const input = () => document.querySelector<HTMLTextAreaElement>('#chatbot-question')!
const launcher = () => document.querySelector<HTMLButtonElement>('[aria-controls="ringring-chat-panel"]')!

function returnToTab() {
  act(() => void document.dispatchEvent(new Event('visibilitychange')))
}

function send() {
  fireEvent.click(launcher())
  fireEvent.click(document.querySelector<HTMLButtonElement>('#ringring-chat-panel [role="group"] button')!)
  fireEvent.change(input(), { target: { value: question } })
  fireEvent.keyDown(input(), { key: 'Enter' })
}

async function openWithConversation() {
  updateMockState({ account: 'up', username: 'student', agreed })
  await openPage('/my')
  await waitFor(() => expect(launcher()).not.toBeNull())
  send()
  await screen.findByText(answer)
  fireEvent.change(input(), { target: { value: 'Private draft' } })
}

function expectNothingLeft() {
  expect(screen.queryByText(answer)).toBeNull()
  expect(document.body.textContent).not.toContain(question)
  const stored = JSON.stringify([{ ...localStorage }, { ...sessionStorage }])
  for (const text of [question, answer, 'Private draft']) expect(stored).not.toContain(text)
}

async function expectEmptyChat() {
  await waitFor(() => expect(launcher()).not.toBeNull())
  expectNothingLeft()
  expect(launcher().getAttribute('aria-expanded')).toBe('false')
  expect(input().value).toBe('')
}

it('로그아웃하면 대화가 사라지고 다음 회원은 빈 챗봇으로 시작한다', async () => {
  await openWithConversation()
  fireEvent.click(document.querySelector('[aria-controls="account-menu"]')!)
  fireEvent.click(await screen.findByRole('button', { name: 'Sign out' }))
  await waitForPath('/')
  expect(launcher()).toBeNull()
  expectNothingLeft()

  // 같은 탭에서 새로고침 없이 다른 계정으로 로그인
  fireEvent.click(screen.getByText('Get started'))
  await waitForPath('/login')
  type('username', 'newstudent')
  type('password', MOCK_PASSWORD)
  submit()
  await waitForPath('/signup/terms')
  expectNothingLeft()
  updateMockState({ agreed })
  returnToTab()
  await expectEmptyChat()
})

it('로그인이 만료되면 대화가 사라진다', async () => {
  await openWithConversation()
  updateMockState({ account: null })
  fireEvent.keyDown(input(), { key: 'Enter' })
  await waitForPath('/')
  expect(launcher()).toBeNull()
  expectNothingLeft()
})

it('이 탭을 그대로 둔 채 다른 계정으로 바뀌면 빈 챗봇으로 시작한다', async () => {
  await openWithConversation()
  signInMockMember('up', 'another', { agreed })
  returnToTab()
  await waitFor(() => expect(screen.queryByText(answer)).toBeNull())
  await expectEmptyChat()
})

it('답을 기다리는 동안 계정이 바뀌면 늦게 온 답을 보여 주지 않는다', async () => {
  updateMockState({ account: 'up', username: 'student', agreed })
  await openPage('/my')
  await waitFor(() => expect(launcher()).not.toBeNull())
  const server = await import('../mocks/server')
  const original = server.mockFetch
  let answerLate = () => {}
  vi.spyOn(server, 'mockFetch').mockImplementation(async (method, path, body) => {
    if (path !== '/chat') return original(method, path, body)
    const response = await original(method, path, body)
    await new Promise<void>((resolve) => { answerLate = resolve })
    return response
  })
  send()
  await screen.findByText('Finding an answer…')
  const before = input()

  signInMockMember('up', 'another', { agreed })
  returnToTab()
  await waitFor(() => expect(input()).not.toBe(before))
  await act(async () => answerLate())
  expectNothingLeft()
  expect(input().value).toBe('')
})
