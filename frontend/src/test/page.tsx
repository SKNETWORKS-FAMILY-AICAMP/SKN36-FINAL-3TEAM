import { cleanup, fireEvent, render, waitFor } from '@testing-library/react'
import { RouterProvider } from 'react-router'
import { afterEach, beforeEach, expect, vi } from 'vitest'

// 실제 화면을 열고 누르는 테스트에서 같이 씁니다. 파일 맨 위에 @vitest-environment happy-dom을 적어야 합니다.

/** 테스트마다 Mock을 켜고 저장소를 비웁니다. */
export function setupPageTest() {
  beforeEach(() => {
    vi.stubEnv('VITE_USE_MOCK', 'true')
    localStorage.clear()
    sessionStorage.clear()
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllEnvs()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })
}

/** 주소를 직접 열거나 새로고침한 것과 같습니다. 브라우저 저장소에 남은 값만 이어집니다. */
export async function openPage(path = window.location.pathname) {
  cleanup()
  vi.resetModules()
  window.history.replaceState(null, '', path)
  const { router } = await import('../app/router')
  render(<RouterProvider router={router} />)
}

export function field(name: string) {
  return document.querySelector<HTMLInputElement>(`input[name="${name}"]`)!
}

export function type(name: string, value: string) {
  fireEvent.change(field(name), { target: { value } })
}

export function submit() {
  fireEvent.submit(document.querySelector('main form')!)
}

export async function waitForPath(path: string) {
  await waitFor(() => expect(window.location.pathname).toBe(path))
}
