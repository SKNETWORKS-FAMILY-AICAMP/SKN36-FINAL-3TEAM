// @vitest-environment happy-dom
import { fireEvent, render, screen } from '@testing-library/react'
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
