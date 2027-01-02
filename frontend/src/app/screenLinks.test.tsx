// @vitest-environment happy-dom
import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { updateMockState } from '../mocks/state'
import { openPage, setupPageTest, waitForPath } from '../test/page'

// 한 화면에서 한 일이 다음 화면까지 이어지는 경우를 확인합니다.

setupPageTest()

const member = { account: 'up', agreed: { terms: 'v1', privacy: 'v1' } } as const

async function open(path: string) {
  updateMockState(member)
  await openPage(path)
  return (await import('./router')).router
}

it('본문으로 건너뛴 뒤에도 뒤로 가기가 맞고, 쓰던 글이 있으면 묻는다', async () => {
  const router = await open('/search?q=mat')
  await act(() => router.navigate('/my/inquiries'))
  const field = await screen.findByRole('textbox', { name: 'Message' })
  const count = window.history.length
  fireEvent.click(screen.getByRole('link', { name: 'Skip to content' }))
  expect(document.activeElement?.id).toBe('main')
  expect(window.location.hash).toBe('')
  expect(window.history.length).toBe(count)

  fireEvent.change(field, { target: { value: 'Draft' } })
  fireEvent.click(screen.getByRole('button', { name: 'Back' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Leave' }))
  await waitForPath('/search')
})

it('계정 메뉴를 연 채 뒤로 가면 메뉴를 닫는다', async () => {
  const router = await open('/content')
  await act(() => router.navigate('/my'))
  fireEvent.click(await screen.findByRole('button', { name: 'Account menu' }))
  expect(document.getElementById('account-menu')!.hidden).toBe(false)
  await act(() => router.navigate(-1))
  await waitForPath('/content')
  expect(document.getElementById('account-menu')!.hidden).toBe(true)
})

it('휴대폰에서 챗봇을 연 채 메뉴로 화면을 옮기면 챗봇을 닫고, 넓은 화면에서는 그대로 둔다', async () => {
  await open('/my')
  const chat = await screen.findByRole('button', { name: 'Ask AI' })
  const media = vi.spyOn(window, 'matchMedia')
  for (const [isMobile, link, path] of [[false, 'Contents', '/content'], [true, 'Practice', '/practice']] as const) {
    media.mockReturnValue({ matches: isMobile } as MediaQueryList)
    if (chat.getAttribute('aria-expanded') === 'false') fireEvent.click(chat)
    fireEvent.click(screen.getByRole('link', { name: link }))
    await waitForPath(path)
    expect(chat.getAttribute('aria-expanded')).toBe(String(!isMobile))
  }
})

it('Google 가입 대기가 끝난 뒤에 동의하면 이유를 알리고 로그인 화면으로 보낸다', async () => {
  updateMockState({ googlePending: true })
  await openPage('/signup/terms')
  for (const title of ['Terms of use', 'Privacy notice']) {
    fireEvent.click(await screen.findByRole('button', { name: `Open ${title}` }))
    fireEvent.click(screen.getByRole('button', { name: 'Agree' }))
  }
  updateMockState({ googlePending: false })
  fireEvent.click(screen.getByRole('button', { name: 'Agree & continue' }))
  await waitForPath('/login')
  await screen.findByRole('alert')
})

it('난이도나 기구를 골라도 보던 위치를 유지한다', async () => {
  const router = await open('/practice/record/mat-001')
  const advanced = await screen.findByRole('radio', { name: /Advanced/ })
  const scroll = vi.spyOn(window, 'scrollTo')
  fireEvent.click(advanced)
  await waitFor(() => expect(window.location.search).toBe('?level=advanced'))
  await act(() => router.navigate('/practice'))
  await screen.findByText('Roll Up')
  scroll.mockClear()
  fireEvent.click(screen.getByRole('button', { name: 'Reformer' }))
  await waitFor(() => expect(window.location.search).toBe('?apparatus=reformer'))
  expect(scroll).not.toHaveBeenCalled()
})

it('뒤로 가면 목록이 다시 길어진 뒤에 보던 위치로 옮기고, 그사이 회원이 움직이면 옮기지 않는다', async () => {
  let resize = () => {}
  vi.stubGlobal('ResizeObserver', class {
    constructor(callback: () => void) { resize = callback }
    observe() {}
    unobserve() {}
    disconnect() {}
  })
  const router = await open('/practice')
  await screen.findByText('Roll Up')
  const height = vi.spyOn(document.documentElement, 'scrollHeight', 'get')

  vi.spyOn(window, 'scrollY', 'get').mockReturnValue(900)
  for (const moved of [false, true]) {
    fireEvent.scroll(window)
    await act(() => router.navigate('/practice/record/mat-001'))
    await screen.findAllByRole('radio')
    height.mockReturnValue(100)
    const scroll = vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
    await act(() => router.navigate(-1))
    await screen.findByText('Roll Up')
    scroll.mockClear()
    resize()
    expect(scroll).not.toHaveBeenCalled()
    if (moved) fireEvent.wheel(window)
    height.mockReturnValue(5000)
    resize()
    expect(scroll.mock.calls).toEqual(moved ? [] : [[0, 900]])
  }
})

it('로그인과 탈퇴 진행 중 화면에서 바로 언어를 바꿀 수 있다', async () => {
  await openPage('/login')
  const choose = async (value: string) => fireEvent.change(await screen.findByRole('combobox'), { target: { value } })
  await choose('ko')
  await screen.findByRole('button', { name: '로그인' })

  updateMockState({ ...member, language: 'ko', deletions: { student: new Date().toISOString() } })
  await openPage('/my')
  await screen.findByRole('button', { name: '탈퇴 취소' })
  await choose('zh')
  await screen.findByRole('button', { name: '取消注销' })
})

it('하위 화면에도 통합검색과 프로필이 있고, 녹음과 분석 중에는 숨긴다', async () => {
  const router = await open('/settings')
  await screen.findByRole('button', { name: 'Account menu' })
  expect(screen.getByRole('search')).toBeTruthy()
  await act(() => router.navigate('/settings/delete-account'))
  await waitFor(() => expect(screen.queryByRole('button', { name: 'Account menu' })).toBeNull())
  expect(screen.queryByRole('search')).toBeNull()
})
