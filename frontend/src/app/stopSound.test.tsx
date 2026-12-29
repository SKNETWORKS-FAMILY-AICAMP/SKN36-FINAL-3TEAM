// @vitest-environment happy-dom
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import { MOCK_PASSWORD } from '../mocks/deletion'
import { updateMockState } from '../mocks/state'
import { field, openPage, setupPageTest, submit, type, waitForPath } from '../test/page'

// 로그아웃과 동의 철회 때 재생 중인 녹음이 멈추고 비워지는지 확인합니다. 실제 소리는 브라우저에서 따로 확인합니다.

const agreed = { terms: 'v1', privacy: 'v1', recording_ai: 'v1' }
let sound: FakeAudio

class FakeAudio {
  src = ''
  playing = false
  onended: (() => void) | null = null
  onerror: (() => void) | null = null
  constructor() {
    sound = this // eslint-disable-line @typescript-eslint/no-this-alias
  }
  play() {
    this.playing = true
    return Promise.resolve()
  }
  pause() {
    this.playing = false
  }
  removeAttribute() {
    this.src = ''
  }
  load() {}
}

const playButtons = () => screen.queryAllByRole('button', { name: /^Play/ })

function otherTab() {
  const channel = new BroadcastChannel('session')
  channel.postMessage('changed')
  return channel
}

setupPageTest()

beforeEach(async () => {
  vi.stubGlobal('Audio', FakeAudio)
  updateMockState({ account: 'up', username: 'student', agreed, hasPractice: true })
  await openPage('/my/history')
  await waitFor(() => expect(playButtons().length).toBeGreaterThan(0))
  fireEvent.click(playButtons()[0])
  await waitFor(() => expect(sound?.playing && sound.src).toBeTruthy())
})

it('다른 탭에서 동의를 철회하면 소리가 멈추고 재생 버튼이 사라진다', async () => {
  updateMockState({ recordingWithdrawnAt: new Date().toISOString() })
  const tab = otherTab()
  await waitFor(() => expect(sound).toMatchObject({ playing: false, src: '' }))
  await screen.findAllByRole('listitem')
  await waitFor(() => expect(playButtons()).toEqual([]))
  tab.close()
})

it('다른 탭에서 로그아웃하면 소리가 멈추고 시작 화면으로 간다', async () => {
  updateMockState({ account: null, username: null })
  const tab = otherTab()
  await waitFor(() => expect(sound).toMatchObject({ playing: false, src: '' }))
  await waitForPath('/')
  tab.close()
})

it('다른 기기에서 철회했으면 이 탭으로 돌아왔을 때 멈춘다', async () => {
  updateMockState({ recordingWithdrawnAt: new Date().toISOString() })
  fireEvent(document, new Event('visibilitychange'))
  await waitFor(() => expect(sound).toMatchObject({ playing: false, src: '' }))
})

it('이 탭에서 로그아웃하면 멈추고 다른 탭에도 알린다', async () => {
  const heard = vi.fn()
  const tab = new BroadcastChannel('session')
  tab.onmessage = heard
  fireEvent.click(document.querySelector('[aria-controls="account-menu"]')!)
  fireEvent.click(await screen.findByRole('button', { name: 'Sign out' }))
  await waitForPath('/')
  expect(sound).toMatchObject({ playing: false, src: '' })
  await waitFor(() => expect(heard).toHaveBeenCalled())
  tab.close()
})

it('동의 철회와 탈퇴 요청도 다른 탭에 알린다', async () => {
  const heard = vi.fn()
  const tab = new BroadcastChannel('session')
  tab.onmessage = heard
  await openPage('/settings')
  fireEvent.click(await screen.findByRole('button', { name: 'Withdraw consent' }))
  fireEvent.click(screen.getAllByRole('button', { name: 'Withdraw consent' }).at(-1)!)
  await waitFor(() => expect(heard).toHaveBeenCalledTimes(1))

  await openPage('/settings/delete-account')
  fireEvent.click(await screen.findByRole('checkbox'))
  type('proof', MOCK_PASSWORD)
  expect(field('proof').value).toBe(MOCK_PASSWORD)
  submit()
  await waitForPath('/')
  await waitFor(() => expect(heard).toHaveBeenCalledTimes(2))
  tab.close()
})
