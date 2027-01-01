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
  expect(await askQuestion('Question', 'mat')).toEqual({
    answer: 'Answer',
    sources: ['Synthetic notes · p. 2'],
    motionLinks: [link],
    choices: [],
  })
  expect(request).toHaveBeenCalledExactlyOnceWith('POST', '/chat', { question: 'Question', manual: 'mat' })
})

it('출처와 링크가 없으면 빈 목록이고, 답변이 없거나 비어 있으면 오류로 처리한다', async () => {
  vi.mocked(request).mockResolvedValue({ answer: 'Answer' })
  expect(await askQuestion('Question', 'mat')).toEqual({ answer: 'Answer', sources: [], motionLinks: [], choices: [] })
  for (const answer of [undefined, null, '', ' \n\t\u3000 ']) {
    vi.mocked(request).mockResolvedValue({ answer, sources: ['Synthetic notes · p. 2'] })
    await expect(askQuestion('Question', 'mat')).rejects.toThrow('Invalid chatbot response.')
  }
})

it('아는 코드가 있을 때만 안내로 본다', async () => {
  const answer = 'I couldn’t find an answer in the approved materials.'
  for (const [code, guide] of [
    ['NO_EVIDENCE', 'noEvidence'], ['OFF_TOPIC', 'offTopic'], ['MEDICAL', 'medical'], ['CLARIFY'], [undefined], [null], ['OTHER'], ['toString'],
  ]) {
    vi.mocked(request).mockResolvedValue({ code, answer, sources: [] })
    expect(await askQuestion('Question', 'mat')).toMatchObject({ answer, guide })
  }
})

it('교재와 앞의 대화를 함께 보내고 고를 동작을 돌려준다', async () => {
  const choice = { motionId: 'mat-001', name: 'Synthetic movement', apparatus: 'mat' }
  vi.mocked(request).mockClear()
  vi.mocked(request).mockResolvedValue({
    code: 'CHOOSE_MOTION', answer: 'Which?', sources: [], choices: [choice, { motionId: '../invalid', name: 'Invalid' }],
  })
  const context = { motionId: 'mat-001', history: [{ question: 'A', answer: 'B' }] }
  expect(await askQuestion('Sample', 'mat', context)).toMatchObject({ guide: 'chooseMotion', choices: [choice] })
  expect(request).toHaveBeenCalledExactlyOnceWith('POST', '/chat', { question: 'Sample', manual: 'mat', ...context })
})
