import type { AttemptList, Dashboard } from '../../types/practice'
import { request } from './client'

export function getDashboard() {
  return request<Dashboard>('GET', '/me/dashboard')
}

export function getAttempts(page: number, pageSize: number) {
  const query = new URLSearchParams({ page: String(page), pageSize: String(pageSize) })
  return request<AttemptList>('GET', `/practice/attempts?${query}`)
}

/** 주소는 곧 만료되므로 저장하지 않고 재생할 때마다 받습니다. */
export function getRecordingUrl(attemptId: string) {
  return request<{ url: string; expiresAt: string }>(
    'GET',
    `/practice/attempts/${encodeURIComponent(attemptId)}/recording-url`,
  )
}
