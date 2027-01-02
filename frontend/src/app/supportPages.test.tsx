// @vitest-environment happy-dom
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { readMockState, updateMockState } from '../mocks/state'
import { openPage, setupPageTest, waitForPath } from '../test/page'

// 도움말, 1:1 문의와 작성 중인 내용을 지키는 확인 창

setupPageTest()

const member = { account: 'up', username: 'student', agreed: { terms: 'v1', privacy: 'v1' } } as const

function inquiry(number: number, answer: string | null = null) {
  return { id: String(number), body: `Question ${number}`, createdAt: '2026-12-28T02:00:00Z', answer }
}

async function writeDraft() {
  const field = await screen.findByRole<HTMLTextAreaElement>('textbox', { name: 'Message' })
  fireEvent.change(field, { target: { value: 'Draft question' } })
  return field
}

function isAsking() {
  return document.querySelector('dialog[open]')?.textContent?.includes('Leave without saving?') ?? false
}

/** 새로고침하거나 탭을 닫을 때 브라우저가 물어보는지 */
function asksOnReload() {
  const event = new Event('beforeunload', { cancelable: true })
  window.dispatchEvent(event)
  return event.defaultPrevented
}

it('도움말에서 질문을 보고 1:1 문의로 갈 수 있다', async () => {
  updateMockState(member)
  await openPage('/help')
  await screen.findByText('Where can I find my practice history?')
  fireEvent.click(screen.getByRole('button', { name: 'Send an inquiry' }))
  await waitForPath('/my/inquiries')
})

it('도움말에 내 최근 문의 2건과 답변을 보여 주고, 더 있으면 전체 보기로 간다', async () => {
  updateMockState({
    ...member,
    inquiries: { student: [inquiry(3), inquiry(2), inquiry(1)] },
  })
  await openPage('/help')
  await waitFor(() => expect(screen.getAllByText(/^Question /)).toHaveLength(2))
  fireEvent.click(screen.getByRole('link', { name: 'See all' }))
  await waitForPath('/my/inquiries')
})

it('답변 대기와 완료를 구분하고, 20개가 넘으면 페이지를 넘긴다', async () => {
  updateMockState({
    ...member,
    inquiries: { student: [inquiry(21, 'Our reply'), ...Array.from({ length: 20 }, (_, index) => inquiry(20 - index))] },
  })
  await openPage('/my/inquiries')
  const answered = (await screen.findByText('Question 21')).closest('li')!
  expect(within(answered).getByText('Answered')).toBeTruthy()
  expect(within(answered).getByText('Our reply')).toBeTruthy()
  expect(within(screen.getByText('Question 20').closest('li')!).getByText('Awaiting a reply')).toBeTruthy()
  expect(screen.queryByText('Question 1')).toBeNull()

  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  await screen.findByText('Question 1')
  expect(screen.getByText('2 / 2')).toBeTruthy()
})

it('연결이 끊기면 이유를 알리고 쓴 글을 남긴다', async () => {
  updateMockState(member)
  await openPage('/my/inquiries')
  const field = await writeDraft()
  expect(screen.getByText('14 / 2000 characters')).toBeTruthy()
  await screen.findByText('No inquiries yet')
  updateMockState({ failure: 'network' })
  fireEvent.click(screen.getByRole('button', { name: 'Send an inquiry' }))
  await screen.findByText('Could not connect. Check your internet connection and try again.')
  expect(field.value).toBe('Draft question')
})

it('쓰던 글이 있으면 메뉴, 뒤로 가기, 새로고침 전에 묻고, 등록한 뒤에는 묻지 않는다', async () => {
  updateMockState(member)
  await openPage('/help')
  fireEvent.click(await screen.findByRole('button', { name: 'Send an inquiry' }))
  const field = await writeDraft()
  expect(asksOnReload()).toBe(true)

  act(() => window.history.back())
  await waitFor(() => expect(isAsking()).toBe(true))
  fireEvent.click(screen.getByRole('button', { name: 'Keep writing' }))
  await waitFor(() => expect(isAsking()).toBe(false))
  expect(window.location.pathname).toBe('/my/inquiries')
  expect(field.value).toBe('Draft question')

  fireEvent.click(screen.getByRole('link', { name: 'Practice' }))
  await waitFor(() => expect(isAsking()).toBe(true))
  fireEvent.click(screen.getByRole('button', { name: 'Leave' }))
  await waitForPath('/practice')

  await openPage('/my/inquiries')
  await writeDraft()
  fireEvent.click(screen.getByRole('button', { name: 'Send an inquiry' }))
  await screen.findByText('Inquiry sent. You can read the reply here.')
  await waitFor(() => expect(asksOnReload()).toBe(false))
  fireEvent.click(screen.getByRole('link', { name: 'Practice' }))
  await waitForPath('/practice')
})

it('쓰던 글이 있으면 로그아웃하기 전에 묻는다', async () => {
  updateMockState(member)
  await openPage('/my/inquiries')
  await writeDraft()
  fireEvent.click(screen.getByRole('button', { name: 'Account menu' }))
  fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))
  expect(isAsking()).toBe(true)
  expect(readMockState().account).toBe('up')
  fireEvent.click(screen.getByRole('button', { name: 'Leave' }))
  await waitForPath('/')
})

it('이용 중에 로그인이 끝나면 묻지 않고 첫 화면으로 보낸다', async () => {
  updateMockState(member)
  await openPage('/my/inquiries')
  await writeDraft()
  updateMockState({ account: null })
  fireEvent.click(screen.getByRole('button', { name: 'Send an inquiry' }))
  await waitForPath('/')
  await screen.findByText(/You have been signed out/)
  expect(isAsking()).toBe(false)
})

it('문의를 보내는 중에 나가려고 하면 묻고, 등록되면 결과를 보여 준다', async () => {
  updateMockState(member)
  await openPage('/my/inquiries')
  await writeDraft()
  let finish = () => {}
  vi.spyOn(await import('../services/api/support'), 'sendInquiry').mockReturnValue(new Promise((resolve) => {
    finish = () => resolve({ id: '1', body: 'Draft question', createdAt: '2026-12-29T00:00:00Z', answer: null })
  }))
  fireEvent.click(screen.getByRole('button', { name: 'Send an inquiry' }))
  fireEvent.click(screen.getByRole('link', { name: 'Practice' }))
  await screen.findByText('Still saving')
  await act(async () => finish())
  await screen.findByText('Inquiry sent. You can read the reply here.')
  await waitFor(() => expect(isAsking()).toBe(false))
  expect(window.location.pathname).toBe('/my/inquiries')
})

it('상단 메뉴의 로그아웃은 처리하는 동안 한 번만 요청하고, 실패한 이유를 알린다', async () => {
  updateMockState(member)
  await openPage('/help')
  const { ApiError } = await import('../services/api/client')
  let fail = () => {}
  const logout = vi.spyOn(await import('../services/api/auth'), 'logout').mockReturnValue(new Promise((_, reject) => {
    fail = () => reject(new ApiError('NETWORK_ERROR', 0))
  }))
  fireEvent.click(await screen.findByRole('button', { name: 'Account menu' }))
  const button = screen.getByRole<HTMLButtonElement>('button', { name: 'Sign out' })
  fireEvent.click(button)
  fireEvent.click(button)
  expect(button.disabled).toBe(true)
  expect(logout).toHaveBeenCalledTimes(1)
  await act(async () => fail())
  await screen.findByText('Could not connect. Check your internet connection and try again.')
  expect(button.disabled).toBe(false)
})

it('설정의 로그아웃을 겹쳐 눌러도 한 번만 요청한다', async () => {
  updateMockState(member)
  await openPage('/settings')
  const auth = await import('../services/api/auth')
  let finish = () => {}
  const logout = vi.spyOn(auth, 'logout').mockReturnValue(new Promise((resolve) => (finish = resolve)))
  const button = await screen.findByRole<HTMLButtonElement>('button', { name: /^Sign out/ })
  // 한 번의 act 안에서는 화면이 다시 그려지지 않아 아직 눌립니다.
  act(() => {
    button.click()
    button.click()
  })
  expect(logout).toHaveBeenCalledTimes(1)
  await act(async () => finish())
  await waitForPath('/')
})

it('쓰던 글을 두고 로그아웃하다 실패하면 이유와 글이 남고, 다시 로그아웃할 수 있다', async () => {
  updateMockState(member)
  await openPage('/my/inquiries')
  const field = await writeDraft()
  const signOut = async () => {
    const menu = screen.getByRole('button', { name: 'Account menu' })
    if (menu.getAttribute('aria-expanded') !== 'true') fireEvent.click(menu)
    fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))
    const leave = await screen.findByRole('button', { name: 'Leave' })
    fireEvent.pointerDown(leave)
    act(() => {
      leave.click()
      leave.click()
    })
  }
  const { ApiError } = await import('../services/api/client')
  const logout = vi.spyOn(await import('../services/api/auth'), 'logout').mockRejectedValueOnce(new ApiError('NETWORK_ERROR', 0))
  await signOut()
  const alert = await screen.findByText('Could not connect. Check your internet connection and try again.')
  expect(alert.closest('[hidden]')).toBeNull()
  expect(field.value).toBe('Draft question')
  expect(logout).toHaveBeenCalledTimes(1)

  await signOut()
  await waitForPath('/')
  expect(logout).toHaveBeenCalledTimes(2)
  expect(isAsking()).toBe(false)
})
