// @vitest-environment happy-dom
import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { MOCK_EMAIL_CODE, MOCK_PASSWORD } from '../mocks/deletion'
import { initialMockState, readMockState, updateMockState } from '../mocks/state'
import { field, openPage, submit, type, setupPageTest, waitForPath } from '../test/page'

// 실제 화면을 열고 눌러서 로그인, 언어, 탈퇴를 확인합니다. 응답은 Mock이므로 실제 서버의 처리는 따로 확인해야 합니다.

const words = {
  en: { my: 'My score', start: 'Get started' },
  ko: { my: '내 점수', start: '시작하기' },
  zh: { my: '我的分数', start: '开始使用' },
}
type Language = keyof typeof words

const agreed = { terms: 'v1', privacy: 'v1' }

async function signIn(username: string) {
  await openPage('/login')
  await waitFor(() => expect(field('username')).not.toBeNull())
  type('username', username)
  type('password', MOCK_PASSWORD)
  submit()
}

async function signOut(language: Language) {
  fireEvent.click(document.querySelector('[aria-controls="account-menu"]')!)
  fireEvent.click(await screen.findByRole('button', { name: { en: 'Sign out', ko: '로그아웃', zh: '退出登录' }[language] }))
  await waitForPath('/')
}

function chooseLanguage(language: Language) {
  fireEvent.change(document.querySelector('select')!, { target: { value: language } })
}

async function openDeletion() {
  await openPage('/settings/delete-account')
  return screen.findByRole('checkbox')
}

setupPageTest()

it('계정을 바꿔 로그인하면 그 회원의 언어가 나오고, 로그아웃과 새로고침 뒤에도 쓰던 언어가 남는다', async () => {
  const accounts = [['korean', 'ko'], ['student', 'en'], ['chinese', 'zh'], ['korean', 'ko']] as const
  for (const [username, language] of accounts) {
    await signIn(username)
    await screen.findByText(words[language].my)
    await openPage()
    await screen.findByText(words[language].my)
    await signOut(language)
    await screen.findByText(words[language].start)
    await openPage()
    await screen.findByText(words[language].start)
  }
})

it('바꾼 언어는 그 회원에게만 저장되고, 로그인 전에 고른 언어는 회원 설정을 바꾸지 않는다', async () => {
  await signIn('student')
  await screen.findByText(words.en.my)
  chooseLanguage('zh')
  await screen.findByText(words.zh.my)
  await waitFor(() => expect(readMockState().language).toBe('zh'))
  await signOut('zh')

  fireEvent.click(screen.getByRole('button', { name: 'English' }))
  await screen.findByText(words.en.start)
  await signIn('korean')
  await screen.findByText(words.ko.my)
  await signOut('ko')
  await signIn('student')
  await screen.findByText(words.zh.my)
})

it('비밀번호가 틀리거나 안내를 확인하지 않으면 탈퇴를 요청할 수 없다', async () => {
  updateMockState({ account: 'up', agreed })
  const understood = await openDeletion()
  // 버튼이 막혀 있어도 폼이 제출되는 경우입니다.
  type('proof', MOCK_PASSWORD)
  submit()
  await new Promise((resolve) => setTimeout(resolve, 20))
  expect(readMockState()).toMatchObject({ account: 'up', reauthenticatedAt: null, deletions: {} })

  fireEvent.click(understood)
  type('proof', 'wrong')
  submit()
  await waitFor(() => expect(field('proof').getAttribute('aria-invalid')).toBe('true'))
  expect(readMockState().deletions).toEqual({})
})

it('이메일 코드가 틀리면 탈퇴를 요청할 수 없고, 맞으면 요청된다', async () => {
  updateMockState({ account: 'google', username: 'google', agreed })
  const understood = await openDeletion()
  fireEvent.click(understood)
  fireEvent.click(screen.getByRole('button', { name: 'Email me a code' }))
  await waitFor(() => expect(field('proof')).not.toBeNull())
  type('proof', '000000')
  submit()
  await waitFor(() => expect(field('proof').getAttribute('aria-invalid')).toBe('true'))
  expect(readMockState().deletions).toEqual({})

  type('proof', MOCK_EMAIL_CODE)
  submit()
  await waitForPath('/')
  expect(readMockState().deletions).toHaveProperty('google')
})

it('이메일을 확인할 수 없게 된 회원은 코드 입력칸이 닫히고 기관 문의 안내를 본다', async () => {
  updateMockState({ account: 'google', username: 'google', agreed })
  fireEvent.click(await openDeletion())
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  try {
    fireEvent.click(screen.getByRole('button', { name: 'Email me a code' }))
    // 다시 보내기 버튼이 열리는 60초 뒤로 갑니다.
    for (let second = 0; second <= 61; second++) await act(() => vi.advanceTimersByTimeAsync(1000))
  } finally {
    vi.useRealTimers()
  }
  expect(field('proof')).not.toBeNull()

  const { ApiError } = await import('../services/api/client')
  const send = vi.spyOn(await import('../services/api/account'), 'sendDeletionCode')
  send.mockRejectedValueOnce(new ApiError('INVALID_STATE', 409))
  fireEvent.click(screen.getByRole('button', { name: 'Send again' }))
  await screen.findByText('We cannot send a code to this account. Contact United Pilates.')
  expect(field('proof')).toBeNull()
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Request deletion' }).disabled).toBe(true)
})

it('탈퇴를 요청하면 회원 화면이 막히고, 취소하면 원래 상태로 돌아온다', async () => {
  await signIn('korean')
  await screen.findByText(words.ko.my)
  const { agreed: agreedBefore, language, hasPractice } = readMockState()
  fireEvent.click(await openDeletion())
  type('proof', MOCK_PASSWORD)
  submit()
  await waitForPath('/')
  await openPage('/my')
  await waitForPath('/')

  await signIn('korean')
  await waitForPath('/account/deletion-pending')
  await openPage('/settings')
  await waitForPath('/account/deletion-pending')
  fireEvent.click(await screen.findByRole('button', { name: '탈퇴 취소' }))
  await screen.findByText(words.ko.my)
  expect(readMockState()).toMatchObject({ agreed: agreedBefore, language, hasPractice, deletions: {} })
})

it('약관에 동의하지 않은 회원은 약관 화면과 탈퇴 화면만 열 수 있다', async () => {
  await signIn('newstudent')
  await waitForPath('/signup/terms')
  for (const path of ['/my', '/settings', '/practice']) {
    await openPage(path)
    await waitForPath('/signup/terms')
  }

  fireEvent.click(await screen.findByRole('link', { name: 'Delete account' }))
  fireEvent.click(await screen.findByRole('checkbox'))
  type('proof', MOCK_PASSWORD)
  submit()
  await waitForPath('/')
  expect(readMockState().deletions).toHaveProperty('newstudent')

  // 취소하면 약관 동의부터 다시 확인합니다.
  await signIn('newstudent')
  fireEvent.click(await screen.findByRole('button', { name: 'Cancel deletion' }))
  await waitForPath('/signup/terms')
})

it('Google로 가입한 뒤 다시 로그인하면 같은 회원의 언어와 동의가 나온다', async () => {
  updateMockState({ ...initialMockState, googlePending: true })
  const { completeGoogleSignup, logout, saveLanguage, getSession } = {
    ...(await import('../services/api/auth')),
    ...(await import('../services/api/account')),
  }
  const consents = (['terms', 'privacy'] as const).map((kind) => ({ kind, version: 'v1', agreed: true as const }))
  const joined = await completeGoogleSignup('en', consents)
  await saveLanguage('ko')
  await logout()

  for (const button of ['이미 회원', '처음 온 사람']) {
    await openPage('/dev/google')
    const go = vi.spyOn(window.location, 'assign').mockImplementation(() => {})
    fireEvent.click(await screen.findByRole('button', { name: button }))
    expect(go).toHaveBeenCalledWith('/my')
    go.mockRestore()
    await openPage('/my')
    await screen.findByText(words.ko.my)
    expect((await getSession()).user).toEqual({ ...joined.user, language: 'ko' })
    await signOut('ko')
  }
})
