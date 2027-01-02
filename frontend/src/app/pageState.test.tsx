// @vitest-environment happy-dom
import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { readMockState, updateMockState } from '../mocks/state'
import { openPage, setupPageTest, waitForPath } from '../test/page'
import type { Motion } from '../types/content'

// 연속으로 누르거나, 도중에 값이 바뀌거나, 오류가 났을 때 화면 상태를 확인합니다.

setupPageTest()

const agreed = { terms: 'v1', privacy: 'v1' }

async function agreeTo(title: string) {
  fireEvent.click(await screen.findByRole('button', { name: `Open ${title}` }))
  fireEvent.click(screen.getByRole('button', { name: 'Agree' }))
}

function checkedCount() {
  return screen.getAllByRole<HTMLInputElement>('checkbox').filter(({ checked }) => checked).length
}

it('1:1 문의를 등록하면 새로고침 후에도 내 목록에 표시한다', async () => {
  updateMockState({ account: 'up', agreed })
  await openPage('/my/inquiries')
  const field = await screen.findByRole('textbox', { name: 'Message' })
  const send = screen.getByRole<HTMLButtonElement>('button', { name: 'Send an inquiry' })
  fireEvent.change(field, { target: { value: '   ' } })
  expect(send.disabled).toBe(true)
  fireEvent.change(field, { target: { value: 'My test inquiry' } })
  fireEvent.click(send)
  await screen.findByText('My test inquiry')
  await openPage('/my/inquiries')
  await screen.findByText('My test inquiry')
})

it('Google 로그인 버튼을 연속으로 눌러도 한 번만 시작하고, 돌아오면 다시 누를 수 있다', async () => {
  await openPage('/login')
  const go = vi.spyOn(window.location, 'assign').mockImplementation(() => {})
  const button = await screen.findByRole<HTMLButtonElement>('button', { name: 'Continue with Google' })
  fireEvent.click(button)
  fireEvent.click(button)
  await waitFor(() => expect(go).toHaveBeenCalled())
  expect(go).toHaveBeenCalledTimes(1)
  expect(button.disabled).toBe(true)
  fireEvent(window, new Event('pageshow'))
  expect(button.disabled).toBe(false)
})

it('Google 가입을 그만두면 가입 대기 상태가 남지 않는다', async () => {
  updateMockState({ googlePending: true })
  await openPage('/signup/terms')
  await screen.findByRole('button', { name: 'Open Terms of use' })
  fireEvent.click(screen.getByRole('button', { name: 'Back' }))
  await waitForPath('/login')
  expect(readMockState().googlePending).toBe(false)
  await openPage('/signup/terms')
  await waitForPath('/login')
})

it('약관 화면의 언어가 바뀌면 동의를 다시 받고, 늦게 온 이전 언어의 문서는 쓰지 않는다', async () => {
  updateMockState({ account: 'up' })
  await openPage('/signup/terms')
  await agreeTo('Terms of use')
  expect(checkedCount()).toBe(1)

  // 중국어 문서보다 영어 문서가 늦게 오게 합니다.
  const auth = await import('../services/api/auth')
  const { changeLanguage } = await import('../i18n')
  const load = auth.getCurrentConsents
  const late: (() => void)[] = []
  vi.spyOn(auth, 'getCurrentConsents').mockImplementation(async (language, kind) => {
    const result = await load(language, kind)
    if (language === 'en') await new Promise<void>((resolve) => late.push(resolve))
    return result
  })
  await act(() => changeLanguage('ko'))
  await screen.findByRole('button', { name: '이용약관 열기' })
  expect(checkedCount()).toBe(0)
  await act(() => changeLanguage('en'))
  await waitFor(() => expect(late).toHaveLength(1))
  await act(() => changeLanguage('zh'))
  const open = await screen.findAllByRole('button', { name: /打开|查看/ })
  await act(async () => late.forEach((resolve) => resolve()))
  fireEvent.click(open[0])
  expect(document.querySelector('dialog')!.textContent).toContain(', zh]')
})

it('동의하는 사이에 약관이 바뀌면 처음부터 다시 받는다', async () => {
  updateMockState({ account: 'up' })
  await openPage('/signup/terms')
  await agreeTo('Terms of use')
  await agreeTo('Privacy notice')
  updateMockState({ consentVersion: 'v2' })
  fireEvent.click(screen.getByRole('button', { name: 'Agree & continue' }))
  await screen.findByText(/have been updated/)
  expect(checkedCount()).toBe(0)
  expect(readMockState().agreed).toEqual({})
})

it('주소의 난이도가 바뀌면 고른 난이도도 바뀐다', async () => {
  updateMockState({ account: 'up', agreed })
  await openPage('/practice/record/mat-001?level=advanced')
  const selected = () => document.querySelector<HTMLInputElement>('input[name="level"]:checked')?.value
  await waitFor(() => expect(selected()).toBe('advanced'))
  const { router } = await import('./router')
  await act(() => router.navigate('/practice/record/mat-001?level=intermediate'))
  expect(selected()).toBe('intermediate')
  fireEvent.click(document.querySelector('input[value="beginner"]')!)
  await waitFor(() => expect(selected()).toBe('beginner'))
  expect(window.location.search).toBe('?level=beginner')
  await act(() => router.navigate('/practice/record/mat-001?level=wrong'))
  expect(selected()).toBe('beginner')
})

it('녹음이 재생 도중에 끊기면 멈춤으로 돌아가고 다시 재생할 수 있다', async () => {
  const players: FakeAudio[] = []
  class FakeAudio {
    onended: (() => void) | null = null
    onerror: (() => void) | null = null
    src = ''
    play = vi.fn(async () => {})
    pause = vi.fn()
    removeAttribute = vi.fn()
    load = vi.fn()
    constructor() {
      players.push(this)
    }
  }
  vi.stubGlobal('Audio', FakeAudio)
  updateMockState({ account: 'up', agreed })
  await openPage('/my/history')
  const playButtons = () => screen.findAllByRole('button', { name: /^Play / })
  const count = (await playButtons()).length

  fireEvent.click((await playButtons())[0])
  const stop = await screen.findByRole('button', { name: /^Stop / })
  await waitFor(() => expect(stop.getAttribute('aria-busy')).toBeNull())
  act(() => players[0].onerror?.())
  expect(screen.queryByRole('button', { name: /^Stop / })).toBeNull()
  expect(await playButtons()).toHaveLength(count)
  expect(screen.getAllByRole('alert')).toHaveLength(1)

  fireEvent.click((await playButtons())[0])
  await screen.findByRole('button', { name: /^Stop / })
  expect(screen.queryByRole('alert')).toBeNull()
})

it('서버 오류와 연결 끊김을 다르게 안내한다', async () => {
  const serverText = 'Something went wrong on our side. Please try again later.'
  const networkText = 'Check your internet connection and try again.'
  updateMockState({ account: 'up', username: 'student', agreed, failure: 'server' })
  // 회원 상태를 확인하지 못한 화면과 약관 화면
  for (const path of ['/practice', '/signup/terms']) {
    updateMockState({ failure: 'server' })
    await openPage(path)
    await screen.findByText(serverText)
    expect(screen.queryByText(networkText)).toBeNull()
    updateMockState({ failure: 'network' })
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await screen.findByText(networkText)
    expect(screen.queryByText(serverText)).toBeNull()
  }
})

it('콘텐츠 API가 없거나 오류가 나도 마이페이지와 연습 기록은 보인다', async () => {
  updateMockState({ account: 'up', agreed })
  await openPage('/practice')
  const { ApiError } = await import('../services/api/client')
  const { router } = await import('./router')
  const load = vi.spyOn(await import('../services/api/content'), 'getMotions')

  for (const code of ['NOT_FOUND', 'SERVER_ERROR', 'NETWORK_ERROR']) {
    load.mockRejectedValue(new ApiError(code, 0))
    await act(() => router.navigate('/my'))
    // 이름 대신 동작 ID를 보여 주고, 확인하지 못한 동작으로는 이어서 할 수 없습니다.
    await screen.findByRole('heading', { name: /^(mat|reformer)-00\d$/ })
    const resume = screen.getByRole<HTMLButtonElement>('button', { name: /^Continue/ })
    expect(resume.disabled).toBe(true)
    screen.getByText(/couldn't load this movement/)
    expect(screen.getByText('Best')).toBeTruthy()
    expect(screen.queryByRole('alert')).toBeNull()
    await act(() => router.navigate('/my/history'))
    await screen.findByRole('heading', { name: 'Practice history' })
    expect(screen.getAllByText(/^(mat|reformer)-00\d$/)).toHaveLength(20)
    expect(screen.queryByRole('alert')).toBeNull()
  }
})

const pressedApparatus = () => screen.queryByRole('button', { pressed: true })?.textContent

it('연습 화면은 등록된 동작이 있는 기구를 먼저 보여 주고, 회원이 고른 기구는 유지한다', async () => {
  updateMockState({ account: 'up', agreed })
  await openPage('/settings')
  const { router } = await import('./router')
  const load = vi.spyOn(await import('../services/api/content'), 'getMotions')
  let finish = () => {}
  load.mockReturnValueOnce(
    new Promise((resolve) => {
      finish = () => resolve([{ motionId: 'reformer-001', name: 'Footwork', apparatus: 'reformer' }])
    }),
  )
  load.mockResolvedValue([{ motionId: 'reformer-001', name: 'Footwork', apparatus: 'reformer' }])

  // 받는 동안에는 기구를 정하지 않습니다.
  await act(() => router.navigate('/practice'))
  await screen.findByRole('status')
  expect(pressedApparatus()).toBeUndefined()
  await act(async () => finish())
  await screen.findByText('Footwork')
  expect(pressedApparatus()).toBe('Reformer')

  // 동작이 없는 기구를 골라도 다른 기구로 바꾸지 않습니다.
  fireEvent.click(screen.getByRole('button', { name: 'Mat' }))
  await screen.findByText('No movements to show')
  expect(pressedApparatus()).toBe('Mat')
  await act(() => router.navigate('/practice/record/reformer-001'))
  await screen.findByText('Footwork, whole movement')
  await act(() => router.navigate(-1))
  await screen.findByText('No movements to show')
  expect(pressedApparatus()).toBe('Mat')
})

it('두 기구에 모두 동작이 있거나 주소의 기구가 잘못되면 첫 기구를 보여 준다', async () => {
  updateMockState({ account: 'up', agreed })
  await openPage('/practice?apparatus=wrong')
  await screen.findByText('Roll Up')
  expect(pressedApparatus()).toBe('Mat')
})

it('연습 화면은 조회 실패와 등록된 동작이 없는 경우를 다르게 안내한다', async () => {
  updateMockState({ account: 'up', agreed })
  await openPage('/settings')
  const { ApiError } = await import('../services/api/client')
  const { router } = await import('./router')
  const load = vi.spyOn(await import('../services/api/content'), 'getMotions')
  for (const code of ['NOT_FOUND', 'SERVER_ERROR', 'NETWORK_ERROR']) {
    load.mockRejectedValueOnce(new ApiError(code, 0))
    await act(() => router.navigate('/practice'))
    await screen.findByRole('alert')
    expect(pressedApparatus()).toBeUndefined()
    expect(screen.queryByText('No movements to show')).toBeNull()

    load.mockResolvedValueOnce([])
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await screen.findByText('No movements to show')
    expect(screen.queryByRole('alert')).toBeNull()
    await act(() => router.navigate('/settings'))
  }
})

it('동작 목록이 늦게 오면 기록을 먼저 보여 주고 이름을 채운다', async () => {
  updateMockState({ account: 'up', agreed })
  await openPage('/practice')
  const { router } = await import('./router')
  let finish = () => {}
  const late = new Promise<Motion[]>((resolve) => {
    finish = () => resolve([{ motionId: 'mat-001', name: 'Late name', apparatus: 'mat' }])
  })
  vi.spyOn(await import('../services/api/content'), 'getMotions').mockReturnValue(late)
  await act(() => router.navigate('/my/history'))
  expect((await screen.findAllByText('mat-001')).length).toBeGreaterThan(0)
  await act(async () => finish())
  expect(screen.queryByText('mat-001')).toBeNull()
  expect(screen.getAllByText('Late name').length).toBeGreaterThan(0)
})

it('마이페이지와 연습 기록을 오갈 때 동작 목록을 1분 동안 다시 받지 않는다', async () => {
  updateMockState({ account: 'up', agreed })
  await openPage('/settings')
  const { router } = await import('./router')
  const load = vi.spyOn(await import('../services/api/content'), 'getMotions')
  const now = vi.spyOn(Date, 'now')
  const start = performance.timeOrigin + performance.now()
  now.mockReturnValue(start)
  await act(() => router.navigate('/my'))
  await screen.findByText('Best')
  await act(() => router.navigate('/my/history'))
  await screen.findByRole('heading', { name: 'Practice history' })
  expect(load).toHaveBeenCalledTimes(1)

  now.mockReturnValue(start + 61 * 1000)
  await act(() => router.navigate('/my'))
  await screen.findByText('Best')
  expect(load).toHaveBeenCalledTimes(2)
  now.mockRestore()
})

it('동작 목록을 받지 못하면 남기지 않고 다음 화면에서 다시 받는다', async () => {
  updateMockState({ account: 'up', agreed })
  await openPage('/settings')
  const { ApiError } = await import('../services/api/client')
  const { router } = await import('./router')
  const load = vi.spyOn(await import('../services/api/content'), 'getMotions')
  load.mockRejectedValueOnce(new ApiError('NETWORK_ERROR', 0))
  await act(() => router.navigate('/my'))
  await screen.findByText(/couldn't load this movement/)
  await act(() => router.navigate('/my/history'))
  await screen.findByRole('heading', { name: 'Practice history' })
  expect(load).toHaveBeenCalledTimes(2)
  await waitFor(() => expect(screen.queryByText(/^(mat|reformer)-00\d$/)).toBeNull())
})

it('동작 목록이 남아 있어도 로그인이 끝나면 회원 화면을 보여 주지 않는다', async () => {
  updateMockState({ account: 'up', agreed })
  await openPage('/my')
  await screen.findByText('Best')
  const { router } = await import('./router')
  updateMockState({ account: null })
  await act(() => router.navigate('/my/history'))
  await waitForPath('/')
  expect(screen.queryByRole('heading', { name: 'Practice history' })).toBeNull()
})

it('회원 기록을 불러오지 못하면 준비 중이 아니라 오류로 안내한다', async () => {
  updateMockState({ account: 'up', agreed })
  await openPage('/practice')
  const { ApiError } = await import('../services/api/client')
  const { router } = await import('./router')
  vi.spyOn(await import('../services/api/practice'), 'getDashboard').mockRejectedValue(
    new ApiError('SERVER_ERROR', 500),
  )
  await act(() => router.navigate('/my'))
  await screen.findByRole('alert')
})

it('연습 기록의 점수 요약은 조회 실패와 점수가 없는 경우를 구분하고, 실패하면 다시 불러온다', async () => {
  updateMockState({ account: 'up', agreed, hasPractice: true })
  await openPage('/practice')
  const { ApiError } = await import('../services/api/client')
  const { router } = await import('./router')
  const practice = await import('../services/api/practice')
  const ready = await practice.getDashboard()
  const load = vi.spyOn(practice, 'getDashboard')
  load.mockRejectedValueOnce(new ApiError('SERVER_ERROR', 500))
  load.mockResolvedValueOnce({ ...ready, latestScore: null, recentFiveAverage: null, highestScore: null })

  await act(() => router.navigate('/my/history'))
  expect((await screen.findByRole('alert')).textContent).toContain("couldn't load your scores")
  await screen.findByRole('heading', { name: 'Practice history' })

  fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
  await screen.findByText('No scores yet')
  expect(screen.queryByRole('alert')).toBeNull()
})

it('사이드 메뉴에서 현재 페이지는 한 곳에만 표시한다', async () => {
  updateMockState({ account: 'up', agreed })
  await openPage('/my')
  const { router } = await import('./router')
  for (const [path, name] of [
    ['/my', 'My page'],
    ['/my/history', 'Practice history'],
    ['/settings', 'Settings'],
    ['/help', 'Help & Q&A'],
    ['/content', 'Contents'],
  ]) {
    await act(() => router.navigate(path))
    await waitFor(() => {
      const current = document.querySelectorAll('nav [aria-current="page"]')
      expect([...current].map((link) => link.textContent)).toEqual([name])
    })
  }
})

it('Google 가입이 거절된 까닭을 세 언어로 안내하고, 모르는 값은 무시한다', async () => {
  const { changeLanguage } = await import('../i18n')
  for (const [language, unverified, external] of [
    ['en', /not verified/, /can't join with this email/],
    ['ko', /인증이 끝나지 않은/, /아직 가입할 수 없어요.*United Pilates/],
    ['zh', /尚未验证/, /无法使用此邮箱注册.*United Pilates/],
  ] as const) {
    await openPage('/login?error=google_unverified')
    await act(() => changeLanguage(language))
    expect((await screen.findByRole('alert')).textContent).toMatch(unverified)
    await openPage('/login?error=google_external')
    await act(() => changeLanguage(language))
    expect((await screen.findByRole('alert')).textContent).toMatch(external)
  }
  for (const value of ['toString', 'other', '']) {
    await openPage(`/login?error=${value}`)
    await screen.findByRole('button', { name: /Google/ })
    expect(screen.queryByRole('alert')).toBeNull()
  }
})

it('키워드 검색 결과에서 상세로 이동하며 일치 결과가 없으면 안내한다', async () => {
  updateMockState({ account: 'up', agreed })
  await openPage('/search?q=PARALLEL')
  const match = await screen.findByRole('link', { name: /Footwork \(Parallel Heels\)/ })
  fireEvent.click(match)
  await waitForPath('/content/reformer-001')

  await openPage('/search?q=no-matching-motion')
  await screen.findByText('No results for “no-matching-motion”')
})

it('도움말에서 FAQ 질문을 펼쳐 답변을 확인한다', async () => {
  updateMockState({ account: 'up', agreed })
  await openPage('/help')
  fireEvent.click(await screen.findByText('Where can I find my practice history?'))
  expect(screen.getByText('Open My Page to see your practice history.').closest('details')?.open).toBe(true)
})

it('콘텐츠 출처 유무와 관계없이 같은 동작의 연습 링크를 표시한다', async () => {
  updateMockState({ account: 'up', agreed })
  await openPage('/content/reformer-001')
  const practice = await screen.findByRole('link', { name: 'Practise this movement' })
  expect(practice.getAttribute('href')).toBe('/practice/record/reformer-001')
  expect(screen.queryByText(/Synthetic Reformer Manual/)).toBeNull()

  vi.stubEnv('VITE_CONTENT_DEMO_SOURCE', 'true')
  await openPage('/content/reformer-001')
  await screen.findByText('Reformer · Textbook source: Synthetic Reformer Manual · Demo v1 · Page(s) 3–4')
  const withSource = await screen.findByRole('link', { name: 'Practise this movement' })
  expect(withSource.getAttribute('href')).toBe('/practice/record/reformer-001')
})

it('영상 상세에서 자막과 영어 스크립트를 제공하고 재생 오류에도 연습 링크를 유지한다', async () => {
  updateMockState({ account: 'up', agreed })
  await openPage('/content/reformer-001')
  await screen.findByRole('heading', { name: 'English transcript' })
  const video = document.querySelector('video')!
  expect(video.controls).toBe(true)
  const captions = video.querySelector('track')!
  expect(captions.kind).toBe('captions')
  expect(captions.srclang).toBe('en')
  expect(captions.getAttribute('src')).toContain('playback-sample.vtt')
  expect(screen.getByText(/This is a sample for testing/).getAttribute('lang')).toBe('en')
  fireEvent.error(captions)
  expect(await screen.findByText('English captions could not be loaded.')).toBeTruthy()
  fireEvent.error(video)
  expect(await screen.findByText('This video could not be played.')).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Practise this movement' }).getAttribute('href')).toBe('/practice/record/reformer-001')

  await openPage('/content/mat-001')
  expect(await screen.findByText('There is no video for this movement yet.')).toBeTruthy()
  expect(screen.queryByRole('heading', { name: 'English transcript' })).toBeNull()
})
