// TODO(INTEGRATION): 녹음 담당의 마이크 녹음과 평가 담당의 STT·AI 평가를 연결하면 각각 true로 변경.
// 둘 다 연결하면 이 파일과 PreviewNotice를 삭제합니다.

/** false면 마이크를 켜지 않고 화면과 시간만 움직입니다. */
export const recorderConnected: boolean = false
/** false면 서버가 보낸 결과도 시험용입니다. 실제 평가처럼 보이지 않게 안내를 붙입니다. */
export const evaluationConnected: boolean = false
