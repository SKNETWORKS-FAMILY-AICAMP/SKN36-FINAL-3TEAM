import type { AttemptAccepted, AttemptDetail, AttemptList, Dashboard, NewAttempt } from '../../types/practice'
import { request } from './client'

export function getDashboard() {
  return request<Dashboard>('GET', '/me/dashboard')
}

export function getAttempts(page: number, pageSize: number) {
  const query = new URLSearchParams({ page: String(page), pageSize: String(pageSize) })
  return request<AttemptList>('GET', `/practice/attempts?${query}`)
}

// TODO(PENDING): 아래 세 API는 api.md 5장이 확정되면 맞춰서 수정. 지금은 로컬 테스트 DB의 테스트 회원만 됨
/** 응답을 받지 못해 다시 보낼 때는 같은 requestKey를 씁니다. 그래야 연습이 두 번 생기지 않습니다. */
export function submitAttempt({ audio, motionId, level, saveOriginal, requestKey }: NewAttempt) {
  const form = new FormData()
  form.set('audio', audio, 'recording.wav')
  form.set('motionId', motionId)
  form.set('level', level)
  form.set('saveOriginal', String(saveOriginal))
  form.set('requestKey', requestKey)
  return request<AttemptAccepted>('POST', '/practice/attempts', form)
}

export function getAttempt(attemptId: string) {
  return request<AttemptDetail>('GET', `/practice/attempts/${encodeURIComponent(attemptId)}`)
}

/** runNo: 마지막으로 조회한 실행 번호 */
export function retryAttempt(attemptId: string, runNo: number) {
  return request<AttemptAccepted>('POST', `/practice/attempts/${encodeURIComponent(attemptId)}/retry`, { runNo })
}

/** 주소는 곧 만료되므로 저장하지 않고 재생할 때마다 받습니다. */
export function getRecordingUrl(attemptId: string) {
  return request<{ url: string; expiresAt: string }>(
    'GET',
    `/practice/attempts/${encodeURIComponent(attemptId)}/recording-url`,
  )
}
