/**
 * 연습 기록에서 피드백 화면으로 갈 수 있는지. 지금은 피드백 화면이 "준비 중"이라 연결하지 않습니다.
 * TODO(INTEGRATION): router.tsx에 피드백 화면을 연결하면 true로 변경. 카드 링크, 화살표와 안내 문구가 함께 돌아옵니다.
 */
export const feedbackReady: boolean = false

export function getFeedbackPath(attemptId: string) {
  return `/practice/feedback/${encodeURIComponent(attemptId)}`
}
