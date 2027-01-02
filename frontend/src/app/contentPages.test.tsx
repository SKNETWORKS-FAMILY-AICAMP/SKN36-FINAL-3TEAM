// @vitest-environment happy-dom
import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import { updateMockState } from '../mocks/state'
import { openPage, setupPageTest, waitForPath } from '../test/page'
import type { Motion } from '../types/content'

// 콘텐츠 목록, 상세, 검색의 이동과 상태를 확인합니다.

setupPageTest()
beforeEach(() => updateMockState({ account: 'up', agreed: { terms: 'v1', privacy: 'v1' } }))

function createMotions(count: number, apparatus: Motion['apparatus']): Motion[] {
  return Array.from({ length: count }, (_, index) => ({
    motionId: `${apparatus}-${index + 1}`, name: `${apparatus} ${index + 1}`, apparatus,
  }))
}

/** 동작이 많은 목록처럼 Mock에 없는 응답으로 화면을 엽니다. */
async function openWithMotions(path: string, load: () => Promise<Motion[]>) {
  await openPage('/help')
  const spy = vi.spyOn(await import('../services/api/content'), 'getMotions').mockImplementation(load)
  const { router } = await import('../app/router')
  await act(() => router.navigate(path))
  return spy
}

const names = () => [...document.querySelectorAll('main li strong')].map(({ textContent }) => textContent)

it('목록은 고른 기구의 동작만 보여 주고 상세와 연습으로 이어진다', async () => {
  await openPage('/content')
  await screen.findByText('The Hundred')
  expect(screen.queryByText('Footwork (Parallel Heels)')).toBeNull()

  fireEvent.click(screen.getByRole('button', { name: 'Reformer' }))
  fireEvent.click(await screen.findByRole('link', { name: /Footwork \(Parallel Heels\)/ }))
  await waitForPath('/content/reformer-001')
  fireEvent.click(await screen.findByRole('link', { name: 'Practise this movement' }))
  await waitForPath('/practice/record/reformer-001')
  expect(await screen.findAllByRole('radio')).toHaveLength(3)
})

it('목록을 12개씩 나누고, 상세에 다녀와도 기구와 쪽을 유지한다', async () => {
  await openWithMotions('/content', async () => [...createMotions(25, 'mat'), ...createMotions(12, 'reformer')])
  await screen.findByText('mat 1')
  expect(names()).toHaveLength(12)
  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Next' }))
  await waitFor(() => expect(names()).toEqual(['mat 25']))
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Next' }).disabled).toBe(true)

  fireEvent.click(screen.getByRole('link', { name: /mat 25/ }))
  await waitForPath('/content/mat-25')
  fireEvent.click(screen.getByRole('button', { name: 'Back' }))
  await waitForPath('/content')
  await waitFor(() => expect(names()).toEqual(['mat 25']))

  // 기구를 바꾸면 첫 쪽부터 보여 주고, 한 쪽이면 쪽 이동을 숨깁니다.
  fireEvent.click(screen.getByRole('button', { name: 'Reformer' }))
  await waitFor(() => expect(names()).toHaveLength(12))
  expect(names()[0]).toBe('reformer 1')
  expect(screen.queryByRole('navigation', { name: 'Pages' })).toBeNull()
})

it('주소의 쪽 번호가 잘못돼도 있는 쪽을 보여 준다', async () => {
  const load = async () => createMotions(13, 'mat')
  for (const [page, first] of [['99', 'mat 13'], ['-1', 'mat 1'], ['1.5', 'mat 1'], ['abc', 'mat 1'], ['', 'mat 1']]) {
    await openWithMotions(`/content?page=${page}`, load)
    await waitFor(() => expect(names()[0]).toBe(first))
  }
})

it('목록을 받지 못하면 다시 시도할 수 있고, 동작이 없으면 안내한다', async () => {
  const load = await openWithMotions('/content', () => Promise.reject(new Error()))
  const retry = await screen.findByRole('button', { name: 'Try again' })
  load.mockResolvedValue([])
  fireEvent.click(retry)
  await screen.findByText('No movements to show')
})

it('볼 수 없는 동작은 안내하고 목록으로 돌아갈 수 있다', async () => {
  await openPage('/content/private-001')
  await screen.findByRole('heading', { name: 'This movement is not available' })
  expect(screen.queryByRole('link', { name: 'Practise this movement' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'See all movements' }))
  await waitForPath('/content')
})

it('예전 영상 주소는 영상이 있는 상세로 보낸다', async () => {
  await openPage('/content/reformer-001/video')
  await waitForPath('/content/reformer-001')
  await waitFor(() => expect(document.querySelector('video')).toBeTruthy())
})

it('검색 결과가 없으면 콘텐츠 목록으로, 오류가 나면 다시 시도할 수 있다', async () => {
  await openPage('/search?q=no-matching-motion')
  await screen.findByText('No results for “no-matching-motion”')
  fireEvent.click(screen.getByRole('button', { name: 'See all movements' }))
  await waitForPath('/content')

  await openPage('/search?q=hundred')
  await screen.findByRole('link', { name: /The Hundred/ })
  updateMockState({ failure: 'server' })
  const { router } = await import('./router')
  await act(() => router.navigate('/search?q=roll'))
  const retry = await screen.findByRole('button', { name: 'Try again' })
  updateMockState({ failure: 'none' })
  fireEvent.click(retry)
  await screen.findByRole('link', { name: /Roll Up/ })
})

it('검색 결과도 12개씩 나누고, 새로 검색하면 첫 쪽부터 보여 준다', async () => {
  await openPage('/help')
  vi.spyOn(await import('../services/api/content'), 'searchMotions').mockResolvedValue(createMotions(13, 'mat'))
  const { router } = await import('./router')
  await act(() => router.navigate('/search?q=mat'))
  fireEvent.click(await screen.findByRole('button', { name: 'Next' }))
  await waitFor(() => expect(names()).toEqual(['mat 13']))

  const input = screen.getAllByRole<HTMLInputElement>('searchbox')[0]
  fireEvent.change(input, { target: { value: 'mat 1' } })
  fireEvent.submit(input.form!)
  await waitFor(() => expect(names()).toHaveLength(12))
  expect(window.location.search).toBe('?q=mat+1')
})

it('공백만 있거나 너무 긴 검색어는 서버에 보내지 않는다', async () => {
  await openPage('/search?q=hundred')
  await screen.findByRole('link', { name: /The Hundred/ })
  const search = vi.spyOn(await import('../services/api/content'), 'searchMotions')
  const input = screen.getAllByRole<HTMLInputElement>('searchbox')[0]
  expect(input.maxLength).toBe(200)
  fireEvent.change(input, { target: { value: '   ' } })
  fireEvent.submit(input.form!)
  expect(input.value).toBe('')
  expect(window.location.search).toBe('?q=hundred')

  const { router } = await import('./router')
  await act(() => router.navigate(`/search?q=${'a'.repeat(201)}`))
  await screen.findByText('Search terms can be up to 200 characters.')
  await act(() => router.navigate('/search?q=+++'))
  await screen.findByText('Check the spelling, or search by the English name of a movement.')
  expect(search).not.toHaveBeenCalled()
})

it('지우기 버튼은 검색어만 비우고 입력칸으로 돌아간다', async () => {
  await openPage('/search?q=hundred')
  await screen.findByRole('link', { name: /The Hundred/ })
  const input = screen.getAllByRole<HTMLInputElement>('searchbox')[0]
  fireEvent.click(screen.getAllByRole('button', { name: 'Clear search' })[0])
  expect(input.value).toBe('')
  expect(document.activeElement).toBe(input)
  expect(screen.getByRole('link', { name: /The Hundred/ })).toBeTruthy()
})
