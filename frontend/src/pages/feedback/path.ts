import { useMock } from '../../services/api/client'

/**
 * 결과 화면을 열 수 있는지. 지금 서버의 결과 조회는 개발용 시험 회원에게만 열려 있어 일반 회원은 404를 받으므로,
 * Mock에서만 기록에 링크를 달고 결과를 조회합니다.
 * TODO(INTEGRATION): 결과 조회 API를 일반 회원에게 열면 이 값과, 이 값을 쓰는 분기를 삭제
 */
export const feedbackOpen = useMock

export function getFeedbackPath(attemptId: string) {
  return `/practice/feedback/${encodeURIComponent(attemptId)}`
}
