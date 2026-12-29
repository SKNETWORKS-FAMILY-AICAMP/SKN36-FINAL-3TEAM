import { expect, it, vi } from 'vitest'
import { askQuestion } from './chat'
import { request } from './client'

vi.mock('./client', () => ({ request: vi.fn() }))

it('형식이 맞지 않는 출처와 동작 링크는 빼고 돌려준다', async () => {
  const link = { motionId: 'test-motion', name: 'Synthetic movement' }
  vi.mocked(request).mockResolvedValue({
    answer: 'Answer',
    sources: ['Synthetic notes · p. 2', null, 3],
    motionLinks: [
      link,
      null,
      { motionId: '../invalid', name: 'Invalid' },
      { motionId: 'a'.repeat(65), name: 'Too long' },
      { motionId: 'no-name', name: ' ' },
    ],
  })
  expect(await askQuestion('Question')).toEqual({
    answer: 'Answer',
    sources: ['Synthetic notes · p. 2'],
    motionLinks: [link],
    noEvidence: false,
  })
  expect(request).toHaveBeenCalledExactlyOnceWith('POST', '/chat', { question: 'Question' })
})

it('출처와 링크가 없으면 빈 목록이고, 답변이 없거나 비어 있으면 오류로 처리한다', async () => {
  vi.mocked(request).mockResolvedValue({ answer: 'Answer' })
  expect(await askQuestion('Question')).toEqual({ answer: 'Answer', sources: [], motionLinks: [], noEvidence: false })
  for (const answer of [undefined, null, '', ' \n\t\u3000 ']) {
    vi.mocked(request).mockResolvedValue({ answer, sources: ['Synthetic notes · p. 2'] })
    await expect(askQuestion('Question')).rejects.toThrow('Invalid chatbot response.')
  }
})

it('NO_EVIDENCE 코드가 있을 때만 근거 없음으로 본다', async () => {
  const answer = 'I couldn’t find an answer in the approved materials.'
  for (const [code, noEvidence] of [['NO_EVIDENCE', true], [undefined, false], [null, false], ['OTHER', false]]) {
    vi.mocked(request).mockResolvedValue({ code, answer, sources: [] })
    expect(await askQuestion('Question')).toMatchObject({ answer, noEvidence })
  }
})
