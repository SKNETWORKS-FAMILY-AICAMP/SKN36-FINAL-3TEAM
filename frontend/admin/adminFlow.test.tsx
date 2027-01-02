// @vitest-environment happy-dom
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { RouterProvider } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { MOCK_ADMIN_EMAIL, MOCK_OTP, MOCK_PASSWORD, mockFetch } from './mocks/server'
import { readMockState, resetMockState, updateMockState } from './mocks/state'

// 실제 화면을 열고 눌러서 확인합니다. 응답은 Mock이므로 실제 서버의 권한과 만료는 따로 확인해야 합니다.

const MINUTE = 60 * 1000
const server = vi.fn(mockFetch)

/** 주소를 직접 열거나 새로고침한 것과 같습니다. */
async function openPage(path = window.location.pathname) {
  cleanup()
  vi.resetModules()
  window.history.replaceState(null, '', path)
  const { default: i18n } = await import('../src/i18n')
  await i18n.changeLanguage('ko')
  const { setMockFetch } = await import('../src/services/api/client')
  setMockFetch(server)
  const { router } = await import('./router')
  render(<RouterProvider router={router} />)
}

function type(name: string, value: string) {
  fireEvent.change(document.querySelector(`input[name="${name}"]`)!, { target: { value } })
}

function press(element: HTMLElement) {
  fireEvent.click(element)
}

async function pressButton(name: string | RegExp) {
  press(await screen.findByRole('button', { name }))
}

async function wait(time: number) {
  await act(() => vi.advanceTimersByTimeAsync(time))
}

async function signIn() {
  await openPage('/login')
  await screen.findByRole('button', { name: '다음' })
  type('email', MOCK_ADMIN_EMAIL)
  type('password', MOCK_PASSWORD)
  await pressButton('다음')
  await screen.findByRole('button', { name: '관리자 로그인' })
  type('code', MOCK_OTP)
  await pressButton('관리자 로그인')
  await openMembers()
}

/** 로그인하면 운영 현황이 먼저 나옵니다. 메뉴를 눌러 회원 목록으로 갑니다. */
async function openMembers() {
  await screen.findByRole('heading', { name: '운영 현황' })
  await screen.findByText('활성 회원 계정')
  press(screen.getByRole('link', { name: '회원' }))
  await screen.findByRole('heading', { name: '회원 관리' })
  await screen.findByText('45명')
}

beforeEach(() => {
  vi.stubEnv('VITE_USE_MOCK', 'true')
  sessionStorage.clear()
  server.mockReset()
  server.mockImplementation(mockFetch)
  vi.useFakeTimers({ shouldAdvanceTime: true })
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

it('쓰지 않으면 15분이 되는 때 로그아웃되고 회원 정보가 사라진다', async () => {
  await signIn()
  await wait(14.9 * MINUTE)
  expect(screen.getByText('45명')).toBeTruthy()
  await wait(0.2 * MINUTE)
  await screen.findByText('로그인이 끝났어요. 다시 로그인해 주세요.')
  expect(document.body.textContent).not.toContain('example.com')
})

it('자동 조회와 새로고침으로는 이용 시간이 늘어나지 않고, 직접 누르면 늘어난다', async () => {
  await signIn()
  const { lastActiveAt } = readMockState()
  await wait(10 * MINUTE)
  await openPage()
  await screen.findByText('45명')
  await wait(2 * MINUTE)
  expect(readMockState().lastActiveAt).toBe(lastActiveAt)

  await pressButton('다음')
  await screen.findByText('2 / 3')
  expect(readMockState().lastActiveAt).toBeGreaterThan(lastActiveAt + 11 * MINUTE)
  await wait(14 * MINUTE)
  expect(window.location.pathname).toBe('/members')
})

it('이용하던 중에도 요청마다 자동인지 직접 누른 것인지 구분한다', async () => {
  /** 마지막 조회를 화면이 스스로 보냈는지 */
  const isLastAutomatic = (path: string) => server.mock.calls.findLast(([, url]) => url.startsWith(path))?.[3]
  await signIn()
  press(screen.getByRole('link', { name: '탈퇴 요청' }))
  await screen.findByText('6건')
  expect(isLastAutomatic('/admin/deletions?')).toBe(false)
  press(screen.getByRole('link', { name: 'member3@example.com' }))
  await pressButton('삭제 시작')
  press(screen.getByRole('checkbox'))
  press(screen.getAllByRole('button', { name: '삭제 시작' }).at(-1)!)
  await screen.findByText(/삭제하고 있어요/)
  expect(isLastAutomatic('/admin/deletions/1')).toBe(false)
  const { lastActiveAt } = readMockState()
  await wait(3500)
  expect(isLastAutomatic('/admin/deletions/1')).toBe(true)
  expect(readMockState().lastActiveAt).toBe(lastActiveAt)

  // 새로고침한 화면에서 아무 곳이나 눌러도 조회는 자동으로 칩니다.
  updateMockState({ failure: 'server' })
  void openPage('/members')
  await waitFor(() => expect(server.mock.calls.at(-1)?.[1]).toBe('/admin/auth/session'))
  fireEvent.pointerDown(document.body)
  fireEvent.keyDown(document.body, { key: 'Tab' })
  updateMockState({ failure: 'none' })
  await pressButton('다시 시도')
  await screen.findByText('45명')
  expect(isLastAutomatic('/admin/members')).toBe(true)

  // 첫 화면으로 뒤로 가기를 한 것은 직접 누른 것입니다.
  press(screen.getByRole('link', { name: 'member1@example.com' }))
  await screen.findByText('가입일')
  act(() => window.history.back())
  await screen.findByText('45명')
  expect(isLastAutomatic('/admin/members/search')).toBe(false)
})

it('운영 현황에서 응답받은 집계와 AI 사용량 상태를 표시한다', async () => {
  await signIn()
  await openPage('/dashboard')
  await screen.findByText('시드니 기준', { exact: false })
  expect(screen.getByText('활성 회원 계정').closest('dt')!.nextElementSibling?.textContent).toBe('45명')
  expect(screen.getByText('오늘 신규 가입').nextElementSibling?.textContent).toBe('0명')
  expect(screen.getByText('오늘 연습 제출').nextElementSibling?.textContent).toBe('0건')
  expect(screen.getByText('미답변 문의').closest('dt')!.nextElementSibling?.textContent).toBe('1건')
  expect(screen.getByText('AI/API 사용량·비용은 집계 준비 중이에요.')).toBeTruthy()
})

it('다른 화면을 새로고침한 뒤 메뉴를 누르면 직접 이용한 것으로 친다', async () => {
  await signIn()
  await openPage('/dashboard')
  press((await screen.findAllByRole('link', { name: '회원' }))[0])
  await screen.findByText('45명')
  expect(server.mock.calls.at(-1)?.[3]).toBe(false)
})

it('불러오지 못해 다시 시도를 누르면 직접 이용한 것으로 친다', async () => {
  await signIn()
  server.mockImplementation(async (method, path, ...rest) =>
    path.startsWith('/admin/members') ? new Response('{}', { status: 500 }) : mockFetch(method, path, ...rest))
  await openPage('/members')
  const retry = await screen.findByRole('button', { name: '다시 시도' })
  expect(server.mock.calls.at(-1)?.[3]).toBe(true)
  server.mockImplementation(mockFetch)
  press(retry)
  await screen.findByText('45명')
  expect(server.mock.calls.at(-1)?.[3]).toBe(false)
})

it('계속 이용해도 로그인한 지 4시간이 되는 때 로그아웃된다', async () => {
  const now = Date.now()
  resetMockState({ step: 'admin', loggedInAt: now - 239 * MINUTE, lastActiveAt: now })
  await openPage('/members')
  await screen.findByText('45명')
  await wait(0.9 * MINUTE)
  expect(screen.getByText('45명')).toBeTruthy()
  await wait(0.2 * MINUTE)
  await screen.findByText('로그인이 끝났어요. 다시 로그인해 주세요.')
})

it('잠깐 연결이 끊기면 그대로 두고, 끝날 시각이 지났는데 확인하지 못하면 정보를 숨긴다', async () => {
  await signIn()
  updateMockState({ failure: 'network' })
  await wait(5 * MINUTE)
  expect(screen.getByText('45명')).toBeTruthy()
  await wait(10.1 * MINUTE)
  await screen.findByRole('button', { name: '다시 시도' })
  expect(document.body.textContent).not.toContain('example.com')
  expect(window.location.pathname).toBe('/members')

  updateMockState({ failure: 'none' })
  await pressButton('다시 시도')
  await screen.findByRole('button', { name: '다음' })
  expect(window.location.pathname).toBe('/login')
})

it('서버 오류와 연결 끊김을 다르게 안내한다', async () => {
  await signIn()
  updateMockState({ failure: 'server' })
  await openPage('/members')
  await screen.findByText('서버에 문제가 생겼어요. 잠시 뒤 다시 시도해 주세요.')
  expect(document.body.textContent).not.toContain('인터넷')
  updateMockState({ failure: 'network' })
  await pressButton('다시 시도')
  await screen.findByText('인터넷 연결을 확인하고 다시 시도해 주세요.')

  // 로그인 확인은 되고 목록만 실패한 경우
  updateMockState({ failure: 'none' })
  server.mockImplementation(async (method, path, ...rest) =>
    path.startsWith('/admin/members') ? new Response('{}', { status: 500 }) : mockFetch(method, path, ...rest))
  await pressButton('다시 시도')
  await screen.findByRole('heading', { name: '회원 관리' })
  await screen.findByText('서버에 문제가 생겼어요. 잠시 뒤 다시 시도해 주세요.')
})

it('로그인, OTP, 삭제 시작을 연속으로 눌러도 한 번만 요청한다', async () => {
  const count = (path: string) => server.mock.calls.filter(([method, url]) => method === 'POST' && url === path).length
  await openPage('/login')
  const next = await screen.findByRole('button', { name: '다음' })
  type('email', MOCK_ADMIN_EMAIL)
  type('password', MOCK_PASSWORD)
  press(next)
  press(next)
  const confirm = await screen.findByRole('button', { name: '관리자 로그인' })
  type('code', MOCK_OTP)
  press(confirm)
  press(confirm)
  await screen.findByText('45명')
  await openPage('/deletions/1')
  await pressButton('삭제 시작')
  press(screen.getByRole('checkbox'))
  const start = screen.getAllByRole('button', { name: '삭제 시작' }).at(-1)!
  press(start)
  press(start)
  await screen.findByText(/삭제하고 있어요/)
  expect(['/admin/auth/login', '/admin/auth/otp', '/admin/deletions/1/start'].map(count)).toEqual([1, 1, 1])
})

it('버튼이 막히기 전에 로그인과 OTP를 두 번 제출해도 한 번만 요청한다', async () => {
  const count = (path: string) => server.mock.calls.filter(([, url]) => url === path).length
  // 화면이 다시 그려지기 전에 연달아 제출합니다.
  const submitTwice = () => act(() => {
    const form = document.querySelector('form')!
    for (let turn = 0; turn < 2; turn += 1) form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
  })
  await openPage('/login')
  await screen.findByRole('button', { name: '다음' })
  type('email', MOCK_ADMIN_EMAIL)
  type('password', 'wrong')
  submitTwice()
  await screen.findByText('이메일이나 비밀번호가 맞지 않아요.')
  expect(count('/admin/auth/login')).toBe(1)
  // 틀린 뒤에는 다시 제출할 수 있습니다.
  type('password', MOCK_PASSWORD)
  submitTwice()
  await screen.findByRole('button', { name: '관리자 로그인' })
  expect(count('/admin/auth/login')).toBe(2)
  type('code', MOCK_OTP)
  submitTwice()
  await screen.findByText('45명')
  expect(count('/admin/auth/otp')).toBe(1)
})

it('진행 상태를 조회하지 못하면 알리고, 다시 조회할 수 있다', async () => {
  await signIn()
  await openPage('/deletions/1')
  await pressButton('삭제 시작')
  press(screen.getByRole('checkbox'))
  press(screen.getAllByRole('button', { name: '삭제 시작' }).at(-1)!)
  await screen.findByText(/삭제하고 있어요/)
  updateMockState({ failure: 'network' })
  await wait(3500)
  await screen.findByText(/지금 상태를 확인하지 못했어요/)

  updateMockState({ failure: 'none' })
  await pressButton('상태 다시 조회')
  await waitFor(() => expect(screen.queryByText(/지금 상태를 확인하지 못했어요/)).toBeNull())
  await wait(9000)
  expect(screen.getAllByText('내부 삭제 완료').length).toBeGreaterThan(0)
})

it('실제 서버에 연결하면 개발 환경에서도 삭제를 요청할 수 없다', async () => {
  resetMockState({ step: 'admin', loggedInAt: Date.now(), lastActiveAt: Date.now() })
  vi.stubEnv('VITE_USE_MOCK', 'false')
  // 실제 서버 대신 같은 응답을 돌려줍니다.
  const network = vi.fn((url: string, init?: RequestInit) => mockFetch(init?.method ?? 'GET', url.replace('/api/v1', ''), undefined))
  vi.stubGlobal('fetch', network)
  for (const [path, name] of [['/deletions/1', '삭제 시작'], ['/deletions/2', '삭제 시작']]) {
    await openPage(path)
    const button = await screen.findByRole<HTMLButtonElement>('button', { name })
    expect(button.disabled).toBe(true)
    expect(screen.getByText('삭제·보관 기준이 승인되기 전에는 처리할 수 없어요.')).toBeTruthy()
    press(button)
  }
  expect(server).not.toHaveBeenCalled()
  expect(network.mock.calls.filter(([, init]) => init?.method === 'POST')).toEqual([])
})

it('검색어를 주소에 남기지 않고, 다른 관리자로 바뀌면 이전 검색어를 쓰지 않는다', async () => {
  await signIn()
  type('keyword', 'member45@')
  await pressButton('검색')
  await screen.findByText('1명')
  expect(server.mock.calls.at(-1)?.slice(0, 3)).toEqual([
    'POST', '/admin/members/search', { keyword: 'member45@', memberType: null, page: 1, pageSize: 20 },
  ])
  expect(server.mock.calls.map(([, url]) => url).join() + window.location.href).not.toContain('member45')

  // 같은 화면을 다른 관리자가 다시 연 것과 같습니다.
  server.mockImplementation(async (method, path, ...rest) =>
    path === '/admin/auth/session'
      ? Response.json({ admin: { id: '2', displayName: 'Other' }, expiresAt: new Date(Date.now() + 60 * MINUTE).toISOString() })
      : mockFetch(method, path, ...rest))
  const saved: unknown = window.history.state
  cleanup()
  vi.resetModules()
  window.history.replaceState(saved, '', '/members')
  const { setMockFetch } = await import('../src/services/api/client')
  setMockFetch(server)
  const { router } = await import('./router')
  render(<RouterProvider router={router} />)
  await screen.findByText('45명')
  expect(document.querySelector<HTMLInputElement>('input[name="keyword"]')!.value).toBe('')
})

it('삭제 처리 버튼을 눌러도 서버가 승인 전이라고 거절하면 그대로 안내한다', async () => {
  await signIn()
  server.mockImplementation(async (method, path, ...rest) =>
    path.endsWith('/start')
      ? Response.json({ code: 'INVALID_STATE', message: '', details: { reason: 'not_approved' } }, { status: 409 })
      : mockFetch(method, path, ...rest))
  await openPage('/deletions/1')
  await pressButton('삭제 시작')
  press(screen.getByRole('checkbox'))
  press(screen.getAllByRole('button', { name: '삭제 시작' }).at(-1)!)
  await screen.findByText('삭제·보관 기준이 승인되기 전에는 처리할 수 없어요.')
  expect(screen.queryByText(/삭제하고 있어요/)).toBeNull()
})

it('7일이 지났어도 서버가 시작할 수 없다고 하면 처리할 요청으로만 표시하고 버튼은 막는다', async () => {
  await signIn()
  server.mockImplementation(async (method, path, ...rest) => {
    const response = await mockFetch(method, path, ...rest)
    if (!path.startsWith('/admin/deletions/1')) return response
    return Response.json({ ...(await response.json()), canStart: false })
  })
  await openPage('/deletions/1')
  const button = await screen.findByRole<HTMLButtonElement>('button', { name: '삭제 시작' })
  expect(button.disabled).toBe(true)
  expect(screen.queryByText(/7일이 지나야/)).toBeNull()
})

it('문의 상세에서 답변을 한 번 등록하고 새로고침 후 다시 조회한다', async () => {
  await signIn()
  press(screen.getByRole('link', { name: /^문의$/ }))
  await screen.findByText('답변 대기')
  press(await screen.findByRole('link', { name: '문의 #1' }))
  const field = await screen.findByRole('textbox', { name: '답변 내용' })
  fireEvent.change(field, { target: { value: '마이페이지에서 확인할 수 있어요.' } })
  const submit = screen.getByRole('button', { name: '답변 등록' })
  press(submit)
  expect(server.mock.calls.some(([, path]) => path.endsWith('/reply'))).toBe(false)
  const confirm = screen.getByRole('button', { name: '등록' })
  press(confirm)
  press(confirm)
  await screen.findByRole('heading', { name: '답변 완료' })
  expect(server.mock.calls.filter(([method, path]) => method === 'POST' && path === '/admin/inquiries/1/reply')).toHaveLength(1)

  await openPage('/inquiries/1')
  await screen.findByText('마이페이지에서 확인할 수 있어요.')
  expect(screen.queryByRole('button', { name: '답변 등록' })).toBeNull()
})

it('콘텐츠를 등록한 뒤 다시 열어 수정하고 FAQ로 이동할 수 있다', async () => {
  await signIn()
  await openPage('/contents')
  await screen.findByText('등록된 콘텐츠가 없어요')
  type('motionId', 'mat-001')
  type('name', 'Sample Mat')
  await pressButton('저장')
  await screen.findByText('콘텐츠를 저장했어요.')

  await openPage('/contents')
  await pressButton(/^Sample Mat ?mat-001/)
  const id = screen.getByLabelText<HTMLInputElement>('동작 ID')
  expect(id.readOnly).toBe(true)
  expect(id.value).toBe('mat-001')
  type('name', 'Sample Mat Updated')
  const publish = screen.getByRole<HTMLInputElement>('checkbox', { name: '회원 목록과 검색에 공개' })
  expect(publish.checked).toBe(false)
  press(publish)
  await pressButton('저장')
  await screen.findByRole('button', { name: /^Sample Mat Updated ?mat-001/ })
  await openPage('/contents')
  await pressButton(/^Sample Mat Updated ?mat-001/)
  expect(screen.getByRole<HTMLInputElement>('checkbox', { name: '회원 목록과 검색에 공개' }).checked).toBe(true)

  press(screen.getByRole('link', { name: 'FAQ' }))
  await screen.findByRole('heading', { name: 'FAQ 관리' })
})

it('교재 출처를 저장하고 잘못된 쪽수 범위를 거절한다', async () => {
  await signIn()
  await openPage('/contents')
  await screen.findByText('등록된 콘텐츠가 없어요')
  type('motionId', 'mat-source')
  type('name', 'Source sample')
  type('textbookTitle', 'Synthetic notes')
  type('textbookEdition', 'Demo')
  type('sourcePageStart', '7')
  type('sourcePageEnd', '6')
  press(screen.getByRole('checkbox', { name: '공개 동작 상세에 교재 출처 표시' }))
  await pressButton('저장')
  await screen.findByText('끝 쪽수는 시작 쪽수보다 작을 수 없어요.')
  expect(server.mock.calls.some(([method, path]) => method === 'POST' && path === '/admin/contents')).toBe(false)

  type('sourcePageEnd', '7')
  await pressButton('저장')
  await screen.findByText('콘텐츠를 저장했어요.')
  await openPage('/contents')
  await pressButton(/Source sample/)
  expect(screen.getByRole('checkbox', { name: '공개 동작 상세에 교재 출처 표시' })).toHaveProperty('checked', true)
  expect(screen.getByLabelText('시작 쪽수')).toHaveProperty('value', '7')
  expect(screen.getByLabelText('끝 쪽수')).toHaveProperty('value', '7')
})

it('현황에서는 자세히 볼 화면이 있는 숫자만 연결한다', async () => {
  await signIn()
  await openPage('/dashboard')
  await screen.findByText('활성 회원 계정')
  expect(screen.getByRole('link', { name: '전체 회원 보기' }).getAttribute('href')).toBe('/members')
  expect(screen.queryByRole('link', { name: /오늘/ })).toBeNull()
  press(screen.getByRole('link', { name: '전체 문의 보기' }))
  await screen.findByRole('heading', { name: '문의 관리' })
})

const content = {
  motionId: 'mat-001', name: 'First', apparatus: 'mat' as const, textbookTitle: '', textbookEdition: '',
  sourcePageStart: null, sourcePageEnd: null, sourcePublished: false, cueing: '',
  videoUrl: '', captionsUrl: '', englishScript: '', published: true, videoPublished: false,
}

it('콘텐츠를 고치던 중에 다른 항목이나 화면으로 가려고 하면 묻는다', async () => {
  await signIn()
  updateMockState({ contents: [content, { ...content, motionId: 'reformer-001', name: 'Second', apparatus: 'reformer', published: false }] })
  await openPage('/contents')
  const first = await screen.findByRole('button', { name: /First/ })
  const second = screen.getByRole('button', { name: /Second/ })
  expect(first.textContent).toContain('Mat공개')
  expect(second.textContent).toContain('Reformer비공개')
  const name = () => document.querySelector<HTMLInputElement>('input[name="name"]')!.value
  const isAsking = () => document.querySelector('dialog[open]') !== null

  // 고치지 않았으면 바로 바뀌고, 입력 영역으로 옮깁니다.
  press(first)
  expect(name()).toBe('First')
  expect(first.getAttribute('aria-current')).toBe('true')
  expect(document.activeElement?.textContent).toBe('콘텐츠 수정')

  type('name', 'Changed')
  press(second)
  expect(isAsking()).toBe(true)
  await pressButton('계속 작성')
  expect(name()).toBe('Changed')
  press(screen.getByRole('link', { name: '문의' }))
  await waitFor(() => expect(isAsking()).toBe(true))
  await pressButton('계속 작성')
  expect(window.location.pathname).toBe('/contents')

  press(second)
  await pressButton('나가기')
  expect(name()).toBe('Second')
  expect(isAsking()).toBe(false)
  press(screen.getByRole('link', { name: '문의' }))
  await screen.findByRole('heading', { name: '문의 관리' })
})

it('FAQ 목록에 없는 번역을 표시하고, 저장하면 이동할 때 묻지 않는다', async () => {
  await signIn()
  updateMockState({ faqs: [{
    id: '1', question_en: 'How?', answer_en: 'Like this.', question_ko: '어떻게요?', answer_ko: '이렇게요.',
    question_zh: '', answer_zh: '', sort_order: 1,
  }] })
  await openPage('/contents/faqs')
  const item = await screen.findByRole('button', { name: /How/ })
  expect(item.textContent).toContain('중국어 번역 없음')
  expect(item.textContent).not.toContain('한국어 번역 없음')
  press(item)
  type('question_en', 'How now?')
  await pressButton('저장')
  await screen.findByText('FAQ를 저장했어요.')
  press(screen.getByRole('link', { name: '동작·큐잉' }))
  await screen.findByRole('heading', { name: '콘텐츠 관리' })
})

it('쓰던 답변이 있어도 로그인이 끝나면 묻지 않고 로그인 화면으로 보낸다', async () => {
  await signIn()
  await openPage('/inquiries/1')
  fireEvent.change(await screen.findByRole('textbox', { name: '답변 내용' }), { target: { value: '쓰던 답변' } })
  await wait(15.1 * MINUTE)
  await screen.findByText('로그인이 끝났어요. 다시 로그인해 주세요.')
  expect(window.location.pathname).toBe('/login')
  expect(document.body.textContent).not.toContain('쓰던 답변')
})

/** 저장 요청의 응답을 원하는 때에 보냅니다. */
function holdSave() {
  let release = () => {}
  const held = new Promise<void>((resolve) => { release = resolve })
  server.mockImplementation(async (method, ...rest) => {
    const response = await mockFetch(method, ...rest)
    if (method !== 'GET') await held
    return response
  })
  return () => act(async () => release())
}

const faq = { id: '1', question_en: 'How?', answer_en: 'So', question_ko: '', answer_ko: '', question_zh: '', answer_zh: '', sort_order: 0 }

const asksOnReload = () => !window.dispatchEvent(new Event('beforeunload', { cancelable: true }))
const dialogTitle = () => document.querySelector('dialog[open] h2')?.textContent

it('저장하는 중에 나가려고 하면 묻고, 저장이 끝나면 화면에 남아 결과를 보여 준다', async () => {
  await signIn()
  updateMockState({ faqs: [faq] })
  await openPage('/contents/faqs')
  press(await screen.findByRole('button', { name: /How/ }))
  // 고치지 않고 저장해도 결과가 나올 때까지는 묻습니다.
  const release = holdSave()
  await pressButton('저장')
  expect(asksOnReload()).toBe(true)
  press(screen.getByRole('link', { name: '문의' }))
  await waitFor(() => expect(dialogTitle()).toBe('아직 저장하고 있어요'))
  await pressButton('기다리기')
  await waitFor(() => expect(dialogTitle()).toBeUndefined())
  press(screen.getByRole('button', { name: '로그아웃' }))
  expect(dialogTitle()).toBe('아직 저장하고 있어요')

  await release()
  await screen.findByText('FAQ를 저장했어요.')
  await waitFor(() => expect(dialogTitle()).toBeUndefined())
  expect(window.location.pathname).toBe('/contents/faqs')
  expect(asksOnReload()).toBe(false)
  press(screen.getByRole('link', { name: '문의' }))
  await screen.findByRole('heading', { name: '문의 관리' })
})

it('저장하는 중에 이동 확인 창이 떠 있어도 저장에 실패하면 쓴 내용과 오류를 보여 준다', async () => {
  await signIn()
  await openPage('/contents/faqs')
  await screen.findByText('등록된 FAQ가 없어요')
  type('question_en', 'How?')
  fireEvent.change(screen.getByRole('textbox', { name: '영어 답변' }), { target: { value: 'Like this.' } })
  let fail = () => {}
  server.mockImplementation((method, ...rest) => method === 'GET'
    ? mockFetch(method, ...rest)
    : new Promise((_, reject) => { fail = () => reject(new TypeError()) }))
  await pressButton('저장')
  press(screen.getByRole('link', { name: '문의' }))
  await waitFor(() => expect(dialogTitle()).toBe('아직 저장하고 있어요'))
  await act(async () => fail())
  await screen.findByText(/저장됐는지 확인하지 못했어요/)
  await waitFor(() => expect(dialogTitle()).toBeUndefined())
  expect(document.querySelector<HTMLInputElement>('input[name="question_en"]')!.value).toBe('How?')
  press(screen.getByRole('link', { name: '문의' }))
  await waitFor(() => expect(dialogTitle()).toBe('저장하지 않고 나갈까요?'))
})

it('답변을 등록하는 중에 뒤로 가면 묻고, 등록되면 결과를 보여 준다', async () => {
  await signIn()
  press(screen.getByRole('link', { name: '문의' }))
  press(await screen.findByRole('link', { name: '문의 #1' }))
  fireEvent.change(await screen.findByRole('textbox', { name: '답변 내용' }), { target: { value: '답변' } })
  await pressButton('답변 등록')
  const release = holdSave()
  await pressButton('등록')
  act(() => window.history.back())
  await screen.findByText('아직 저장하고 있어요')
  await release()
  await screen.findByRole('heading', { name: '답변 완료' })
  await waitFor(() => expect(dialogTitle()).toBeUndefined())
  expect(window.location.pathname).toBe('/inquiries/1')
})

it('저장하는 중에 로그인이 끝나면 묻지 않고 로그인 화면으로 보낸다', async () => {
  await signIn()
  updateMockState({ contents: [content] })
  await openPage('/contents')
  press(await screen.findByRole('button', { name: /First/ }))
  type('name', 'Changed')
  const release = holdSave()
  await pressButton('저장')
  await wait(17 * MINUTE)
  await screen.findByText('로그인이 끝났어요. 다시 로그인해 주세요.')
  await release()
  expect(window.location.pathname).toBe('/login')
  expect(asksOnReload()).toBe(false)
})

/** 콘텐츠와 FAQ가 같은 저장 과정(useEditor)을 쓰므로 두 화면을 똑같이 확인합니다. */
const editors = [
  {
    screenName: '콘텐츠', path: '/contents', empty: '등록된 콘텐츠가 없어요', saved: '콘텐츠를 저장했어요.', item: /^Sample/,
    nameField: 'name',
    fill: () => {
      type('motionId', 'mat-001')
      type('name', 'Sample')
    },
  },
  {
    screenName: 'FAQ', path: '/contents/faqs', empty: '등록된 FAQ가 없어요', saved: 'FAQ를 저장했어요.', item: /^Sample/,
    nameField: 'question_en',
    fill: () => {
      type('question_en', 'Sample')
      fireEvent.change(screen.getByRole('textbox', { name: '영어 답변' }), { target: { value: 'Answer' } })
    },
  },
]
const countSaves = () => server.mock.calls.filter(([method]) => method === 'POST').length

it.each(editors)('$screenName: 버튼이 막히기 전에 두 번 저장해도 한 번만 요청하고, 목록에 바로 보인다', async ({ path, empty, saved, item, fill }) => {
  await signIn()
  await openPage(path)
  await screen.findByText(empty)
  fill()
  const before = countSaves()
  const form = screen.getByRole('button', { name: '저장' }).closest('form')!
  act(() => {
    fireEvent.submit(form)
    fireEvent.submit(form)
  })
  await screen.findByText(saved)
  await screen.findByRole('button', { name: item })
  expect(countSaves()).toBe(before + 1)
})

it.each(editors)('$screenName: 저장에 실패하면 쓴 내용을 두고, 다시 저장할 수 있다', async ({ path, empty, saved, item, nameField, fill }) => {
  await signIn()
  await openPage(path)
  await screen.findByText(empty)
  fill()
  updateMockState({ failure: 'server' })
  await pressButton('저장')
  await screen.findByText(/저장됐는지 확인하지 못했어요/)
  expect(document.querySelector<HTMLInputElement>(`input[name="${nameField}"]`)!.value).toBe('Sample')
  expect(asksOnReload()).toBe(true)

  updateMockState({ failure: 'none' })
  // 콘텐츠 화면은 목록도 불러오지 못했으면 목록을 다시 불러온 뒤에 저장합니다.
  const retry = screen.queryByRole('button', { name: '다시 시도' })
  if (retry) press(retry)
  await waitFor(() => expect(screen.getByRole<HTMLButtonElement>('button', { name: '저장' }).disabled).toBe(false))
  await pressButton('저장')
  await screen.findByText(saved)
  await screen.findByRole('button', { name: item })
  expect(screen.queryByRole('alert')).toBeNull()
  expect(asksOnReload()).toBe(false)
})

it.each(editors)('$screenName: 저장된 뒤 응답이 끊기면 목록을 다시 불러와 저장된 항목을 보여 준다', async ({ path, empty, item, nameField, fill }) => {
  await signIn()
  await openPage(path)
  await screen.findByText(empty)
  fill()
  server.mockImplementation(async (method, ...rest) => {
    const response = await mockFetch(method, ...rest)
    if (method !== 'GET') throw new TypeError('connection lost')
    return response
  })
  await pressButton('저장')
  await screen.findByText(/저장됐는지 확인하지 못했어요/)
  await screen.findByRole('button', { name: item })
  expect(document.querySelector<HTMLInputElement>(`input[name="${nameField}"]`)!.value).toBe('Sample')
})

it('목록을 불러오지 못하면 콘텐츠는 저장을 막고, FAQ는 저장할 수 있다', async () => {
  await signIn()
  server.mockImplementation((method, path, ...rest) =>
    method === 'GET' && /contents|faqs/.test(path) ? Promise.reject(new TypeError()) : mockFetch(method, path, ...rest))
  await openPage('/contents')
  await screen.findByRole('button', { name: '다시 시도' })
  expect(screen.getByRole<HTMLButtonElement>('button', { name: '저장' }).disabled).toBe(true)
  await openPage('/contents/faqs')
  await screen.findByRole('button', { name: '다시 시도' })
  expect(screen.getByRole<HTMLButtonElement>('button', { name: '저장' }).disabled).toBe(false)
})

it('콘텐츠와 FAQ는 서로 다른 입력 조건과 오류 문구를 쓴다', async () => {
  await signIn()
  updateMockState({ contents: [content] })
  await openPage('/contents')
  await screen.findByRole('button', { name: /First/ })
  type('motionId', content.motionId)
  type('name', 'Same id')
  const before = countSaves()
  press(screen.getByRole('checkbox', { name: /영상·자막·스크립트 표시/ }))
  await pressButton('저장')
  await screen.findByText('영상을 공개하려면 영상 URL을 입력해 주세요.')
  press(screen.getByRole('checkbox', { name: '공개 동작 상세에 교재 출처 표시' }))
  await pressButton('저장')
  await screen.findByText(/출처를 공개하려면/)
  expect(countSaves()).toBe(before)
  press(screen.getByRole('checkbox', { name: /영상·자막·스크립트 표시/ }))
  press(screen.getByRole('checkbox', { name: '공개 동작 상세에 교재 출처 표시' }))
  await pressButton('저장')
  await screen.findByText(/이미 등록된 동작 ID예요/)

  await openPage('/contents/faqs')
  await screen.findByText('등록된 FAQ가 없어요')
  editors[1].fill()
  type('question_ko', '질문만')
  await pressButton('저장')
  await screen.findByText(/번역을 추가할 때도 질문과 답변을 함께/)
  expect(countSaves()).toBe(before + 1)
})

const sentChanges = () => server.mock.calls.filter(([method]) => method === 'PATCH').map(([, , body]) => body)

it('콘텐츠를 수정하면 바뀐 항목만 보내, 다른 화면에서 고친 항목을 덮어쓰지 않는다', async () => {
  await signIn()
  // 화면이 바꾸는 줄바꿈과 앞뒤 공백은 고친 것이 아닙니다.
  updateMockState({ contents: [{ ...content, englishScript: ' Inhale.\r\nExhale. ', sourcePageStart: 3, sourcePageEnd: 4 }] })
  await openPage('/contents')
  await pressButton(/First/)
  type('textbookTitle', 'Mine')
  type('sourcePageEnd', '')
  press(screen.getByRole('checkbox', { name: '회원 목록과 검색에 공개' }))
  updateMockState({ contents: [{ ...readMockState().contents![0], cueing: 'From another tab' }] })
  await pressButton('저장')
  await screen.findByText('콘텐츠를 저장했어요.')
  expect(sentChanges()).toEqual([{ textbookTitle: 'Mine', sourcePageEnd: null, published: false }])
  expect(readMockState().contents![0]).toMatchObject({ cueing: 'From another tab', textbookTitle: 'Mine' })
  expect(screen.getByLabelText<HTMLTextAreaElement>('큐잉 문구').value).toBe('From another tab')
})

it('바뀐 내용이 없으면 콘텐츠를 보내지 않는다', async () => {
  await signIn()
  updateMockState({ contents: [content] })
  await openPage('/contents')
  await pressButton(/First/)
  type('name', 'Changed')
  type('name', 'First')
  await pressButton('저장')
  await screen.findByText('바뀐 내용이 없어요.')
  expect(sentChanges()).toEqual([])
})

it('저장됐는지 모르는 항목은 원래 값으로 되돌려도 다시 보낸다', async () => {
  await signIn()
  updateMockState({ contents: [content] })
  await openPage('/contents')
  await pressButton(/First/)
  server.mockImplementation(async (method, ...rest) => {
    const response = await mockFetch(method, ...rest)
    if (method !== 'GET') throw new TypeError('connection lost')
    return response
  })
  type('name', 'Changed')
  await pressButton('저장')
  await screen.findByText(/저장됐는지 확인하지 못했어요/)
  server.mockImplementation(mockFetch)
  type('name', 'First')
  await pressButton('저장')
  await screen.findByText('콘텐츠를 저장했어요.')
  expect(readMockState().contents![0].name).toBe('First')
})

/** 다음 저장 한 번을 응답 없이 끝냅니다. reached가 true이면 서버에는 저장됩니다. */
function loseSave(reached: boolean) {
  server.mockImplementation(async (method, ...rest) => {
    if (method === 'GET') return mockFetch(method, ...rest)
    server.mockImplementation(mockFetch)
    if (reached) await mockFetch(method, ...rest)
    throw new TypeError('connection lost')
  })
}

const elsewhere = (changes: object) =>
  updateMockState({ contents: [{ ...readMockState().contents![0], ...changes }] })

async function saveWithoutAnswer(reached: boolean) {
  await signIn()
  updateMockState({ contents: [content] })
  await openPage('/contents')
  await pressButton(/First/)
  loseSave(reached)
  type('name', 'Mine')
  await pressButton('저장')
  await screen.findByText(/저장됐는지 확인하지 못했어요/)
}

it.each([true, false])('응답이 끊긴 뒤 다른 곳에서 같은 항목이 바뀌면 다시 저장해도 덮어쓰지 않는다 (저장됨: %s)', async (reached) => {
  await saveWithoutAnswer(reached)
  elsewhere({ name: 'Theirs' })
  const sent = sentChanges().length
  await pressButton('저장')
  await screen.findByText(/그 사이에 다른 곳에서 바뀐 항목이 있어요/)
  expect(sentChanges().length).toBe(sent)
  expect(readMockState().contents![0].name).toBe('Theirs')
})

it('저장되지 않은 것을 확인하면 다시 보내고, 다른 항목의 변경은 그대로 둔다', async () => {
  await saveWithoutAnswer(false)
  elsewhere({ cueing: 'Theirs' })
  await pressButton('저장')
  await screen.findByText('콘텐츠를 저장했어요.')
  expect(sentChanges().at(-1)).toEqual({ name: 'Mine' })
  expect(readMockState().contents![0]).toMatchObject({ name: 'Mine', cueing: 'Theirs' })
})

it('저장이 이미 반영됐으면 다시 보내지 않는다', async () => {
  await saveWithoutAnswer(true)
  await screen.findByRole('button', { name: /Mine/ })
  const sent = sentChanges().length
  await pressButton('저장')
  await screen.findByText('콘텐츠를 저장했어요.')
  expect(sentChanges().length).toBe(sent)
})

it('서버가 저장하지 못했다고 알리면 저장 실패로, 확인하지 못했다고 알리면 미확인으로 보여 준다', async () => {
  await signIn()
  updateMockState({ contents: [content] })
  await openPage('/contents')
  await pressButton(/First/)
  const answer = (details: unknown) => server.mockImplementation(async (method, ...rest) =>
    method === 'GET' ? mockFetch(method, ...rest)
      : new Response(JSON.stringify({ code: 'TEMPORARILY_UNAVAILABLE', details }), { status: 503 }))
  type('name', 'Mine')
  answer(null)
  await pressButton('저장')
  await screen.findByText('지금은 이용할 수 없어요. 잠시 뒤 다시 시도해 주세요.')
  answer({ save: 'unconfirmed' })
  await pressButton('저장')
  await screen.findByText(/저장됐는지 확인하지 못했어요/)
})

it.each(['끊김', '500', '목록에 없음'])('저장 미확인 뒤 최신 내용을 읽지 못하면 수정 요청을 보내지 않는다 (%s)', async (kind) => {
  await saveWithoutAnswer(false)
  await screen.findByRole('button', { name: /First/ })
  if (kind === '목록에 없음') updateMockState({ contents: [] })
  else server.mockImplementation(async (method, ...rest) => {
    if (method !== 'GET') return mockFetch(method, ...rest)
    if (kind === '끊김') throw new TypeError('connection lost')
    return new Response('{}', { status: 500 })
  })
  const sent = sentChanges().length
  await pressButton('저장')
  await screen.findByText(/최신 내용을 불러오지 못해 저장하지 않았어요/)
  expect(sentChanges().length).toBe(sent)
})

it('다시 저장할 때 새로 고친 항목도 그 사이에 바뀌었으면 보내지 않는다', async () => {
  await saveWithoutAnswer(false)
  elsewhere({ cueing: 'Theirs' })
  fireEvent.change(document.querySelector('textarea[name="cueing"]')!, { target: { value: 'Mine too' } })
  const sent = sentChanges().length
  await pressButton('저장')
  await screen.findByText(/그 사이에 다른 곳에서 바뀐 항목이 있어요/)
  expect(sentChanges().length).toBe(sent)
  expect(readMockState().contents![0].cueing).toBe('Theirs')
})

it('두 번 보낸 값 중 먼저 보낸 값이 반영돼 있어도 내 값으로 본다', async () => {
  await saveWithoutAnswer(false)
  loseSave(false)
  type('name', 'Mine 2')
  await pressButton('저장')
  await screen.findByText(/저장됐는지 확인하지 못했어요/)
  elsewhere({ name: 'Mine' }) // 첫 요청이 늦게 반영된 경우
  await pressButton('저장')
  await screen.findByText('콘텐츠를 저장했어요.')
  expect(readMockState().contents![0].name).toBe('Mine 2')
})

it('값이 없는(null) 글자 항목은 고치지 않았으면 보내지 않는다', async () => {
  await signIn()
  const empty = { textbookTitle: null, textbookEdition: null, cueing: null, videoUrl: null, captionsUrl: null, englishScript: null }
  updateMockState({ contents: [{ ...content, ...empty } as unknown as typeof content] })
  await openPage('/contents')
  await pressButton(/First/)
  type('name', 'Mine')
  await pressButton('저장')
  await screen.findByText('콘텐츠를 저장했어요.')
  expect(sentChanges().at(-1)).toEqual({ name: 'Mine' })
})

it('문의에서 그 회원의 상세로 갔다가 보던 문의로 돌아온다', async () => {
  await signIn()
  press(screen.getByRole('link', { name: /^문의$/ }))
  press(await screen.findByRole('link', { name: '문의 #1' }))
  press(await screen.findByRole('link', { name: '3' }))
  await screen.findByRole('heading', { name: 'member3@example.com' })
  expect(window.location.pathname).toBe('/members/3')
  expect(screen.queryByRole('button', { name: '목록으로' })).toBeNull()
  await pressButton('이전 화면으로')
  await screen.findByText('연습 기록은 어디서 확인할 수 있나요?')
  expect(window.location.pathname).toBe('/inquiries/1')
})

it('없는 번호의 상세를 열면 안내를 화면 제목 하나로 보여 준다', async () => {
  await signIn()
  for (const path of ['/members/none', '/deletions/none', '/inquiries/99']) {
    await openPage(path)
    await screen.findByRole('heading', { level: 1, name: /정보를 찾을 수 없어요$/ })
    expect(document.querySelectorAll('h1')).toHaveLength(1)
  }
})

it('보던 쪽의 항목이 모두 없어졌으면 비었다고 하지 않고 첫 쪽으로 가게 한다', async () => {
  await signIn()
  await openPage('/deletions?status=received&page=2')
  await screen.findByText('이 쪽에는 남은 항목이 없어요')
  expect(screen.queryByText('탈퇴 요청이 없어요')).toBeNull()
  await pressButton('첫 쪽으로')
  await screen.findByRole('link', { name: 'member3@example.com' })
  expect(window.location.search).toBe('?status=received&page=1')
})
