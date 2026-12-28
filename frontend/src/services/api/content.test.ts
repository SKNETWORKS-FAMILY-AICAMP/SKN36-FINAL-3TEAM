import { beforeEach, expect, it, vi } from 'vitest'
import { ApiError, request } from './client'
import { getMotions, searchMotions } from './content'

vi.mock('./client', async (load) => ({ ...(await load<typeof import('./client')>()), request: vi.fn() }))

beforeEach(() => {
  vi.unstubAllEnvs()
  vi.mocked(request).mockRejectedValue(new ApiError('NOT_FOUND', 404))
})

it('테스트 동작은 직접 켠 개발 환경에서만 보인다', async () => {
  await expect(getMotions()).rejects.toThrow('NOT_FOUND')
  vi.stubEnv('VITE_USE_TEST_MOTION', 'true')
  expect(await getMotions()).toMatchObject([{ motionId: 'reformer-001' }])
  vi.stubEnv('DEV', false)
  await expect(getMotions()).rejects.toThrow('NOT_FOUND')
})

it('콘텐츠 API가 있으면 테스트 동작을 섞지 않고, 다른 오류는 숨기지 않는다', async () => {
  vi.stubEnv('VITE_USE_TEST_MOTION', 'true')
  vi.mocked(request).mockRejectedValue(new ApiError('SERVER_ERROR', 500))
  await expect(getMotions()).rejects.toThrow('SERVER_ERROR')
  vi.mocked(request).mockResolvedValue({ items: [], pageSize: 20, total: 0 })
  expect(await getMotions()).toEqual([])
})

it('목록과 검색 모두 첫 페이지 다음의 동작까지 불러온다', async () => {
  const first = { motionId: 'mat-001', name: 'Mat Demo', apparatus: 'mat' }
  const second = { motionId: 'mat-002', name: 'Mat Sample', apparatus: 'mat' }
  vi.mocked(request).mockResolvedValueOnce({ items: [first], pageSize: 1, total: 2 })
    .mockResolvedValueOnce({ items: [second], pageSize: 1, total: 2 })
  await expect(getMotions()).resolves.toEqual([first, second])
  expect(request).toHaveBeenLastCalledWith('GET', '/contents?page=2')

  vi.mocked(request).mockResolvedValueOnce({ items: [first], pageSize: 1, total: 2 })
    .mockResolvedValueOnce({ items: [second], pageSize: 1, total: 2 })
  await expect(searchMotions('Mat')).resolves.toEqual([first, second])
  expect(request).toHaveBeenLastCalledWith('GET', '/contents?q=Mat&pageSize=100&page=2')
})
