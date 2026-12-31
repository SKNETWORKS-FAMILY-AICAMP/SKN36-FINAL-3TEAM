// @vitest-environment happy-dom
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { updateMockState } from '../../mocks/state'
import { openPage, setupPageTest } from '../../test/page'

setupPageTest()

async function ask(value: string) {
  const field = screen.getByRole<HTMLTextAreaElement>('textbox', { name: 'Question' })
  fireEvent.change(field, { target: { value } })
  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
  return field
}

it('회원 Mock에서 출처가 있는 답변과 근거 없음 안내를 표시한다', async () => {
  updateMockState({ account: 'up', agreed: { terms: 'v1', privacy: 'v1' } })
  await openPage('/my')
  fireEvent.click(await screen.findByRole('button', { name: 'Ask AI' }))

  await ask('What is the setup for Hundreds?')
  await screen.findByText('샘플 자료 · Hundreds · 준비 · p. 1', { exact: false })
  await ask('What is the weather today?')
  await screen.findByText('I couldn’t find an answer', { exact: false })
  expect(screen.getAllByText('Source')).toHaveLength(1)
})

it('정식 회원 API로 요청하고 모델 오류 시 질문을 보존한다', async () => {
  vi.stubEnv('VITE_USE_MOCK', 'false')
  vi.resetModules()
  const fetch = vi.fn(async () => new Response(
    JSON.stringify({ code: 'TEMPORARILY_UNAVAILABLE' }), { status: 503 },
  ))
  vi.stubGlobal('fetch', fetch)
  document.cookie = 'csrftoken=chat-test-token'
  try {
    await import('../../i18n')
    const { default: Chatbot } = await import('./Chatbot')
    render(<Chatbot />)
    fireEvent.click(screen.getByRole('button', { name: 'Ask AI' }))
    const field = await ask('  Hundreds setup  ')

    await screen.findByText('This service is not available right now. Please try again later.')
    expect(field.value).toBe('  Hundreds setup  ')
    expect(fetch).toHaveBeenCalledExactlyOnceWith('/api/v1/chat', expect.objectContaining({
      method: 'POST',
      credentials: 'same-origin',
      headers: expect.objectContaining({ 'X-CSRFToken': 'chat-test-token' }),
      body: JSON.stringify({ question: 'Hundreds setup' }),
    }))
  } finally {
    document.cookie = 'csrftoken=; Max-Age=0'
  }
})

it('공백을 제외한 질문이 100자를 넘으면 전송하지 않는다', async () => {
  await import('../../i18n')
  const { default: Chatbot } = await import('./Chatbot')
  render(<Chatbot />)
  fireEvent.click(screen.getByRole('button', { name: 'Ask AI' }))
  const field = screen.getByRole('textbox', { name: 'Question' })
  const button = screen.getByRole<HTMLButtonElement>('button', { name: 'Send' })
  fireEvent.change(field, { target: { value: ` ${'🙂'.repeat(100)} ` } })
  expect(button.disabled).toBe(false)
  fireEvent.change(field, { target: { value: '🙂'.repeat(101) } })
  expect(button.disabled).toBe(true)
})

it('정식 API의 출처와 유효한 동작 상세 링크를 표시한다', async () => {
  vi.stubEnv('VITE_USE_MOCK', 'false')
  vi.resetModules()
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({
    answer: 'The notes describe a check.',
    sources: ['Synthetic notes · p. 2'],
    motionLinks: [
      { motionId: 'test-motion', name: 'Synthetic movement' },
      { motionId: '../invalid', name: 'Invalid movement' },
    ],
  }))))
  await import('../../i18n')
  const { default: Chatbot } = await import('./Chatbot')
  const { MemoryRouter } = await import('react-router')
  render(<MemoryRouter><Chatbot /></MemoryRouter>)
  fireEvent.click(screen.getByRole('button', { name: 'Ask AI' }))

  await ask('Synthetic check')
  await screen.findByText('Synthetic notes · p. 2', { exact: false })
  expect((await screen.findByRole('link', { name: 'Synthetic movement' })).getAttribute('href'))
    .toBe('/content/test-motion')
  expect(screen.queryByRole('link', { name: 'Invalid movement' })).toBeNull()
})

type Reply = { resolve: (response: Response) => void; reject: (cause: Error) => void }

/** 답할 때를 테스트가 정하는 가짜 서버로 챗봇을 엽니다. */
async function openWithServer(language: 'en' | 'ko' | 'zh' = 'en') {
  vi.stubEnv('VITE_USE_MOCK', 'false')
  vi.resetModules()
  document.cookie = 'csrftoken=chat-test-token'
  const replies: Reply[] = []
  const fetch = vi.fn(() => new Promise<Response>((resolve, reject) => replies.push({ resolve, reject })))
  vi.stubGlobal('fetch', fetch)
  const { default: i18n } = await import('i18next')
  await import('../../i18n')
  await i18n.changeLanguage(language)
  const { default: Chatbot } = await import('./Chatbot')
  const { MemoryRouter } = await import('react-router')
  render(<MemoryRouter><Chatbot /></MemoryRouter>)
  fireEvent.click(screen.getByRole('button', { name: i18n.t('chat.open') }))
  return { fetch, replies, i18n }
}

const reply = (status: number, body: unknown) => new Response(JSON.stringify(body), { status })

it('답변을 기다리는 동안에는 Enter와 버튼을 겹쳐 눌러도 한 번만 보낸다', async () => {
  const { fetch, replies } = await openWithServer()
  const input = screen.getByRole<HTMLTextAreaElement>('textbox', { name: 'Question' })
  const send = screen.getByRole<HTMLButtonElement>('button', { name: 'Send' })
  fireEvent.change(input, { target: { value: 'Synthetic check' } })
  // 화면이 다시 그려지기 전에 이어서 누른 경우
  act(() => {
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    send.click()
  })
  await screen.findByText('Finding an answer…')
  fireEvent.keyDown(input, { key: 'Enter' })
  expect(send.disabled).toBe(true)
  expect(input.readOnly).toBe(true)
  await waitFor(() => expect(fetch).toHaveBeenCalledOnce())

  replies[0].resolve(reply(200, { answer: 'First answer', sources: [] }))
  await screen.findByText('First answer')
  expect(input.value).toBe('')
  await ask('Second check')
  await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2))
})

it('Shift+Enter와 한글·중국어를 조합하는 중의 Enter로는 보내지 않는다', async () => {
  const { fetch } = await openWithServer()
  const input = screen.getByRole('textbox', { name: 'Question' })
  fireEvent.change(input, { target: { value: '헌드레드 준비' } })
  fireEvent.keyDown(input, { key: 'Enter', shiftKey: true })
  fireEvent.keyDown(input, { key: 'Enter', isComposing: true })
  expect(screen.queryByText('Finding an answer…')).toBeNull()
  expect(fetch).not.toHaveBeenCalled()
})

it.each([
  ['연결 끊김', (r: Reply) => r.reject(new TypeError('offline')), 'Could not connect.'],
  ['사용량 초과', (r: Reply) => r.resolve(reply(429, { code: 'RATE_LIMITED' })), 'Too many attempts.'],
  ['서버 오류', (r: Reply) => r.resolve(new Response('<html>', { status: 502 })), 'Something went wrong.'],
  ['빈 답변', (r: Reply) => r.resolve(reply(200, { answer: '  \n ', sources: [] })), 'Something went wrong.'],
  ['답변이 없는 응답', (r: Reply) => r.resolve(reply(200, { sources: [] })), 'Something went wrong.'],
])('%s 뒤에 질문을 남기고 다시 보낼 수 있다', async (_name, fail, message) => {
  const { replies } = await openWithServer()
  const input = await ask('Synthetic check')
  await waitFor(() => expect(replies).toHaveLength(1))
  fail(replies[0])
  const alert = await screen.findByRole('alert')
  expect(alert.textContent).toContain(message)
  expect(input.value).toBe('Synthetic check')

  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
  await waitFor(() => expect(replies).toHaveLength(2))
  replies[1].resolve(reply(200, { answer: 'Retried answer', sources: [] }))
  await screen.findByText('Retried answer')
  expect(screen.queryByRole('alert')).toBeNull()
})

it('언어를 바꾸면 화면 문구와 오류만 바뀌고 답변과 출처는 그대로다', async () => {
  const { replies, i18n } = await openWithServer('ko')
  const input = screen.getByRole('textbox', { name: '질문' })
  fireEvent.change(input, { target: { value: '준비' } })
  fireEvent.click(screen.getByRole('button', { name: '보내기' }))
  await waitFor(() => expect(replies).toHaveLength(1))
  replies[0].resolve(reply(200, { answer: 'Server answer', sources: ['Synthetic notes · p. 2'] }))
  await screen.findByText('Server answer')
  screen.getByText('출처')

  fireEvent.change(input, { target: { value: '다시' } })
  fireEvent.click(screen.getByRole('button', { name: '보내기' }))
  await waitFor(() => expect(replies).toHaveLength(2))
  replies[1].resolve(reply(503, { code: 'TEMPORARILY_UNAVAILABLE' }))
  await screen.findByText(i18n.t('error.TEMPORARILY_UNAVAILABLE'))

  await act(() => i18n.changeLanguage('zh'))
  screen.getByText('出处')
  screen.getByText(i18n.t('error.TEMPORARILY_UNAVAILABLE'))
  screen.getByText('Server answer')
  screen.getByText('Synthetic notes · p. 2')
})

it('Esc로 닫으면 초점이 챗봇 버튼으로 돌아가고 쓰던 질문과 대화가 남는다', async () => {
  const { replies } = await openWithServer()
  await ask('Synthetic check')
  await waitFor(() => expect(replies).toHaveLength(1))
  replies[0].resolve(reply(200, { answer: 'Kept answer', sources: [] }))
  await screen.findByText('Kept answer')
  const input = screen.getByRole<HTMLTextAreaElement>('textbox', { name: 'Question' })
  fireEvent.change(input, { target: { value: 'Draft' } })

  fireEvent.keyDown(input, { key: 'Escape' })
  const launcher = screen.getByRole('button', { name: 'Ask AI' })
  expect(launcher.getAttribute('aria-expanded')).toBe('false')
  expect(document.activeElement).toBe(launcher)

  fireEvent.click(launcher)
  screen.getByText('Kept answer')
  expect(input.value).toBe('Draft')
  expect(document.activeElement).toBe(input)
})

it.each([
  ['모바일에서는 닫혀 상세 화면이 보인다', 390, 'false'],
  ['넓은 화면에서는 열린 채로 남는다', 1280, 'true'],
])('동작 링크를 누르면 %s', async (_name, width, expanded) => {
  vi.stubGlobal('matchMedia', () => ({ matches: width <= 599 }))
  const { replies } = await openWithServer()
  await ask('Synthetic check')
  await waitFor(() => expect(replies).toHaveLength(1))
  replies[0].resolve(reply(200, {
    answer: 'Answer', sources: [], motionLinks: [{ motionId: 'test-motion', name: 'Synthetic movement' }],
  }))
  fireEvent.click(await screen.findByRole('link', { name: 'Synthetic movement' }))
  expect(document.querySelector('[aria-controls]')?.getAttribute('aria-expanded')).toBe(expanded)
})

const noEvidence = {
  en: 'I couldn’t find an answer in the approved materials. Please check with your instructor.',
  ko: '승인된 교재에서 답을 찾지 못했어요. 강사에게 확인해 주세요.',
  zh: '在已批准的教材中没有找到答案，请向教练确认。',
}

it('근거가 없으면 서버 문장 대신 회원 언어로 안내하고, 언어를 바꾸면 안내도 바뀐다', async () => {
  const { replies, i18n } = await openWithServer('ko')
  const input = screen.getByRole('textbox', { name: '질문' })
  fireEvent.change(input, { target: { value: '날씨' } })
  fireEvent.keyDown(input, { key: 'Enter' })
  await waitFor(() => expect(replies).toHaveLength(1))
  replies[0].resolve(reply(200, { code: 'NO_EVIDENCE', answer: 'Server fallback', sources: [] }))
  await screen.findByText(noEvidence.ko)

  for (const language of ['zh', 'en', 'ko'] as const) {
    await act(() => i18n.changeLanguage(language))
    screen.getByText(noEvidence[language])
    expect(screen.queryByText('Server fallback')).toBeNull()
  }
})

it.each([
  ['en', 'Check the starting position.'],
  ['ko', '시작 자세를 확인하세요.'],
  ['zh', '请确认起始姿势。'],
] as const)('출처가 비어 있어도 코드가 없으면 %s 답변을 그대로 보여 준다', async (answerLanguage, answer) => {
  // 회원 언어와 답변 언어가 다른 경우
  const { replies } = await openWithServer(answerLanguage === 'ko' ? 'zh' : 'ko')
  const input = document.querySelector<HTMLTextAreaElement>('#chatbot-question')!
  fireEvent.change(input, { target: { value: 'Question' } })
  fireEvent.keyDown(input, { key: 'Enter' })
  await waitFor(() => expect(replies).toHaveLength(1))
  replies[0].resolve(reply(200, { answer, sources: [] }))
  await screen.findByText(answer)
  for (const text of Object.values(noEvidence)) expect(screen.queryByText(text)).toBeNull()
})

it('되물은 동작을 고르면 같은 질문을 그 동작으로 다시 보내고, 이어서 묻는 질문에도 동작을 함께 보낸다', async () => {
  const { fetch, replies } = await openWithServer()
  const body = (index: number) =>
    JSON.parse((fetch.mock.calls[index] as unknown as [string, RequestInit])[1].body as string)
  await ask('Common mistake?')
  await waitFor(() => expect(replies).toHaveLength(1))
  replies[0].resolve(reply(200, { code: 'ASK_MOTION', answer: 'Server fallback', sources: [], choices: [] }))
  await screen.findByText('Which exercise would you like to know about?', { exact: false })

  await ask('Sample')
  await waitFor(() => expect(replies).toHaveLength(2))
  expect(body(1)).toEqual({ question: 'Sample', previousQuestion: 'Common mistake?' })
  replies[1].resolve(reply(200, {
    code: 'CHOOSE_MOTION', answer: 'Server fallback', sources: [],
    choices: [
      { motionId: 'mat-001', name: 'Sample one', apparatus: 'mat' },
      { motionId: 'reformer-001', name: 'Sample two', apparatus: 'reformer' },
    ],
  }))
  fireEvent.click(await screen.findByRole('button', { name: 'Sample two (Reformer)' }))
  await waitFor(() => expect(replies).toHaveLength(3))
  expect(body(2)).toEqual({ question: 'Sample', previousQuestion: 'Common mistake?', motionId: 'reformer-001' })
  replies[2].resolve(reply(200, {
    answer: 'Answer', sources: [], motionLinks: [{ motionId: 'reformer-001', name: 'Sample two' }],
  }))
  await screen.findByText('Answer')
  expect(screen.queryByText('Server fallback')).toBeNull()

  await ask('And breathing?')
  await waitFor(() => expect(replies).toHaveLength(4))
  expect(body(3)).toEqual({ question: 'And breathing?', motionId: 'reformer-001' })
})

it('동작만 물으면 주제를 고르고, 목록을 물으면 동작 링크와 전체 수를 보여 준다', async () => {
  const { fetch, replies } = await openWithServer()
  await ask('Sample')
  await waitFor(() => expect(replies).toHaveLength(1))
  const choices = [{ motionId: 'mat-001', name: 'Sample', apparatus: 'mat' }]
  replies[0].resolve(reply(200, { code: 'CHOOSE_TOPIC', answer: 'Which?', sources: [], choices }))
  fireEvent.click(await screen.findByRole('button', { name: 'Caution' }))
  await waitFor(() => expect(replies).toHaveLength(2))
  expect(fetch).toHaveBeenLastCalledWith('/api/v1/chat', expect.objectContaining({
    body: JSON.stringify({ question: 'Caution', motionId: 'mat-001' }),
  }))
  replies[1].resolve(reply(200, {
    code: 'MOTION_LIST', answer: 'List', sources: ['Synthetic notes · FIRST PART'], motionLinks: choices, total: 12,
  }))
  await screen.findByText('Here are 1 of the 12 exercises in the textbook.')
  expect(screen.getByRole('link', { name: 'Sample' }).getAttribute('href')).toBe('/content/mat-001')
})
