// @vitest-environment happy-dom
import { act, cleanup, renderHook } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { ApiError } from '../services/api/client'
import { useConsentSubmit } from './useConsentSubmit'

afterEach(cleanup)

it('저장에 실패하면 이유를 알리고, 다시 부르면 저장한다', async () => {
  const save = vi.fn<() => Promise<void>>()
    .mockRejectedValueOnce(new ApiError('NETWORK_ERROR', 0))
    .mockRejectedValueOnce(new Error('unexpected'))
    .mockResolvedValue()
  const { result } = renderHook(() => useConsentSubmit(save, () => {}))
  for (const errorCode of ['NETWORK_ERROR', 'SERVER_ERROR', null]) {
    await act(() => result.current.submit())
    expect(result.current).toMatchObject({ submitting: false, errorCode })
  }
  expect(save).toHaveBeenCalledTimes(3)
})

it('오류를 처리하다가 예외가 나도 잠금이 풀려 다시 저장할 수 있다', async () => {
  const save = vi.fn<() => Promise<void>>()
    .mockRejectedValueOnce(new ApiError('CONSENT_VERSION_CHANGED', 409))
    .mockResolvedValue()
  const failure = new Error('문서를 다시 불러오지 못함')
  const { result } = renderHook(() => useConsentSubmit(save, () => { throw failure }))
  await act(() => expect(result.current.submit()).rejects.toBe(failure))
  expect(result.current.submitting).toBe(false)
  await act(() => result.current.submit())
  expect(save).toHaveBeenCalledTimes(2)
  expect(result.current).toMatchObject({ submitting: false, errorCode: null })
})
