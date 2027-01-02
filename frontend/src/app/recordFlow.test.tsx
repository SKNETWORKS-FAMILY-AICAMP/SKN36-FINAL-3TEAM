// @vitest-environment happy-dom
import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { updateMockState } from '../mocks/state'
import type { AttemptAccepted, AttemptDetail } from '../types/practice'
import { openPage, setupPageTest } from '../test/page'

setupPageTest()

const click = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }))
const menu = () => screen.queryByRole('navigation', { name: 'Main menu' })

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'performance', 'Date'] })
})
afterEach(() => void vi.useRealTimers())

async function wait(seconds: number) {
  await act(() => vi.advanceTimersByTimeAsync(seconds * 1000))
}

async function open(path: string) {
  updateMockState({
    account: 'up', agreed: { terms: 'v1', privacy: 'v1', recording_ai: 'v1' }, hasPractice: true,
  })
  await openPage(path)
}

async function openRecorder(level = 'beginner') {
  await open(`/practice/record/mat-001?level=${level}`)
  fireEvent.click(await screen.findByRole('button', { name: 'Start recording' }))
  await screen.findByRole('timer')
}

it('고른 동작과 난이도로 녹음을 시작하고, 멈춘 시간은 세지 않는다', async () => {
  await openRecorder()
  screen.getByRole('heading', { name: 'The Hundred' })
  screen.getByText('Mat, Beginner')
  await screen.findByText('“Inhale for five counts, exhale for five counts.”')
  screen.getByText('Preview: your voice is not being recorded yet.')
  expect(menu()).toBeNull()
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Finish' }).disabled).toBe(true)

  click('Record')
  screen.getByText('Recording, up to 120 seconds')
  await wait(3)
  expect(screen.getByRole('timer').textContent).toBe('0:03')
  click('Pause')
  screen.getByText('Paused')
  await wait(10)
  expect(screen.getByRole('timer').textContent).toBe('0:03')
  click('Resume')
  await wait(62)
  expect(screen.getByRole('timer').textContent).toBe('1:05')

  click('Discard')
  screen.getByText('Discard this recording?')
  click('Keep')
  expect(screen.getByRole('timer').textContent).toBe('1:05')
  click('Discard')
  fireEvent.click(screen.getAllByRole('button', { name: 'Discard' })[0])
  expect(screen.getByRole('timer').textContent).toBe('0:00')
})

it('중급은 키워드만, 고급은 힌트 없이 보여 주고, 준비되지 않은 동작은 지어내지 않는다', async () => {
  await openRecorder('intermediate')
  await screen.findByText('five counts')
  expect(screen.queryByText(/Inhale for five counts, exhale/)).toBeNull()
  await openRecorder('advanced')
  await screen.findByText('No hints. Say it in your own words.')
  await open('/practice/record/mat-002?step=record')
  await screen.findByText('Not ready yet.')
})

it('120초가 되면 녹음을 끝내고 확인 화면을 보여 준다', async () => {
  await openRecorder()
  click('Record')
  await wait(119)
  expect(screen.getByRole('timer').textContent).toBe('1:59')
  await wait(2)
  await screen.findByRole('heading', { name: 'Listen before you send' })
  screen.getByText('Recording stopped at 120 seconds.')
  screen.getByText('2:00')
})

it('다른 탭으로 가면 일시정지하고, 녹음한 채로 뒤로 가면 먼저 묻는다', async () => {
  await openRecorder()
  click('Record')
  await wait(2)
  vi.spyOn(document, 'hidden', 'get').mockReturnValue(true)
  fireEvent(document, new Event('visibilitychange'))
  await screen.findByText('Paused')

  click('Back')
  await screen.findByText('Your recording will be lost.')
  click('Stay')
  expect(screen.getByRole('timer').textContent).toBe('0:02')
  click('Back')
  fireEvent.click(await screen.findByRole('button', { name: 'Leave' }))
  await screen.findByRole('button', { name: 'Start recording' })
  expect(menu()).not.toBeNull()
})

it('제출하면 분석 화면을 거쳐 서버가 보낸 결과를 예시라고 알리며 보여 준다', async () => {
  await openRecorder()
  click('Record')
  await wait(3)
  click('Finish')
  const submit = await screen.findByRole<HTMLButtonElement>('button', { name: 'Save & get feedback' })
  await waitFor(() => expect(submit.disabled).toBe(false))
  fireEvent.click(submit)
  await screen.findByText('Checking your cue…')
  expect(window.location.pathname).toMatch(/^\/practice\/feedback\//)
  expect(menu()).toBeNull()
  await wait(5)
  await screen.findByText('87%')
  screen.getByText('Sample result: this is not an AI evaluation of your cue.')
  screen.getByText('Cueing Completeness')
  screen.getByText(/^Amazing, .+!$/)
  expect(menu()).not.toBeNull()
  click('Practise again')
  await screen.findByRole('button', { name: 'Start recording' })
})

it.each([
  ['intermediate', 'We could not hear a key word'],
  ['advanced', 'Analysis failed'],
])('%s의 시험 결과는 점수 없이 안내한다', async (level, title) => {
  await openRecorder(level)
  click('Record')
  await wait(3)
  click('Finish')
  const submit = await screen.findByRole<HTMLButtonElement>('button', { name: 'Feedback only' })
  await waitFor(() => expect(submit.disabled).toBe(false))
  fireEvent.click(submit)
  await screen.findByText('Checking your cue…')
  await wait(5)
  await screen.findByRole('heading', { name: title })
  screen.getByText(/This recording is deleted at/)
  expect(screen.queryByText('AI score')).toBeNull()
  if (level !== 'advanced') return
  click('Analyse again')
  await screen.findByText('Checking your cue…')
  await wait(5)
  await screen.findByText('87%')
})

/** 첫 제출의 결과만 바꿉니다. 그 뒤에는 Mock이 그대로 처리합니다. */
async function failFirstSubmit(first: (send: () => Promise<AttemptAccepted>) => Promise<AttemptAccepted>) {
  const practice = await import('../services/api/practice')
  const send = practice.submitAttempt
  return vi.spyOn(practice, 'submitAttempt').mockImplementationOnce((attempt) => first(() => send(attempt)))
}

async function openReview() {
  await openRecorder()
  click('Record')
  await wait(3)
  click('Finish')
  await waitFor(() => expect(choice('Save & get feedback').disabled).toBe(false))
}

const choice = (name: string) => screen.getByRole<HTMLButtonElement>('button', { name })

it.each([
  ['응답이 끊기면', 'NETWORK_ERROR', 0],
  ['서버 오류면', 'TEMPORARILY_UNAVAILABLE', 503],
])('제출했는데 %s 같은 번호와 같은 저장 선택으로만 다시 보내 연습이 한 번만 생긴다', async (_, code, status) => {
  await openReview()
  const { ApiError } = await import('../services/api/client')
  const { getAttempts } = await import('../services/api/practice')
  const before = (await getAttempts(1, 20)).total
  // 서버에는 저장됐지만 화면은 결과를 모르는 경우입니다.
  const submit = await failFirstSubmit(async (send) => {
    await send()
    throw new ApiError(code, status)
  })

  click('Save & get feedback')
  await screen.findByText(/Send it again with the same choice/)
  expect(choice('Feedback only').disabled).toBe(true)
  click('Feedback only')
  expect(submit).toHaveBeenCalledTimes(1)

  click('Save & get feedback')
  await screen.findByText('Checking your cue…')
  expect(submit).toHaveBeenCalledTimes(2)
  const [first, second] = submit.mock.calls.map(([attempt]) => attempt)
  expect(second).toMatchObject({ requestKey: first.requestKey, saveOriginal: true })
  expect((await getAttempts(1, 20)).total).toBe(before + 1)
})

it('결과를 모르는 제출은 다시 보낸 것이 거절돼도 저장 선택을 바꿀 수 없고, 새로 녹음하면 풀린다', async () => {
  await openReview()
  const { ApiError } = await import('../services/api/client')
  const submit = await failFirstSubmit(() => Promise.reject(new ApiError('NETWORK_ERROR', 0)))
  submit.mockRejectedValueOnce(new ApiError('RATE_LIMITED', 429))
  click('Feedback only')
  await screen.findByText(/Send it again with the same choice/)
  click('Feedback only')
  await waitFor(() => expect(submit).toHaveBeenCalledTimes(2))
  await waitFor(() => expect(choice('Feedback only').disabled).toBe(false))
  expect(choice('Save & get feedback').disabled).toBe(true)

  click('Record again')
  click('Record')
  await wait(3)
  click('Finish')
  await waitFor(() => expect(choice('Save & get feedback').disabled).toBe(false))
  click('Save & get feedback')
  await screen.findByText('Checking your cue…')
  const keys = submit.mock.calls.map(([attempt]) => attempt.requestKey)
  expect(keys[1]).toBe(keys[0])
  expect(keys[2]).not.toBe(keys[0])
})

it('서버가 받지 않은 것이 분명하면 저장 선택을 바꿀 수 있고, 새 번호로 보낸다', async () => {
  await openReview()
  const { ApiError } = await import('../services/api/client')
  const submit = await failFirstSubmit(() => Promise.reject(new ApiError('RATE_LIMITED', 429)))
  click('Save & get feedback')
  await screen.findByRole('alert')
  expect(screen.queryByText(/same choice/)).toBeNull()
  click('Feedback only')
  await screen.findByText('Checking your cue…')
  const [first, second] = submit.mock.calls.map(([attempt]) => attempt)
  expect(second.saveOriginal).toBe(false)
  expect(second.requestKey).not.toBe(first.requestKey)
})

it('연습 기록에서 결과 화면으로 가고, 없는 기록은 찾을 수 없다고 알린다', async () => {
  await open('/my')
  await screen.findByRole('link', { name: /See all/ })
  expect(document.querySelectorAll('main a[href^="/practice/feedback/"]')).toHaveLength(2)
  await open('/my/history')
  fireEvent.click((await screen.findAllByRole('link', { name: 'The Hundred' }))[0])
  await screen.findByText('AI score')
  await open('/practice/feedback/nothing')
  await screen.findByText('We could not find this practice')
})

it('다시 분석할 수 없으면 버튼을 막고 서버가 보낸 이유를 보여 준다', async () => {
  const attempt: AttemptDetail = {
    attemptId: 'a', motionId: 'mat-001', level: 'beginner', createdAt: '2026-12-22T04:00:00Z', status: 'failed',
    rubricVersion: 'v0.5-test', runNo: 4, saveOriginal: true, canPlay: false, canRetry: false,
    retryBlockedReason: 'limit_reached', recordingExpiresAt: '2026-12-23T04:00:00Z', failureReason: 'ai_error',
  }
  vi.doMock('../services/api/practice', async (original) => ({
    ...(await original<typeof import('../services/api/practice')>()),
    getAttempt: () => Promise.resolve(attempt),
  }))
  try {
    await open('/practice/feedback/a')
    await screen.findByText('You have used all the tries. Please record again.')
    expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Analyse again' }).disabled).toBe(true)
    // 이미 지난 삭제 시각은 보여 주지 않습니다.
    expect(screen.queryByText(/This recording is deleted at/)).toBeNull()
  } finally {
    vi.doUnmock('../services/api/practice')
  }
})
