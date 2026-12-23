// 관리자가 마지막으로 이용한 때. 서버의 15분 미사용과 같은 기준으로 셉니다.

const IDLE_LIMIT = 15 * 60 * 1000

/** 새로고침해도 이어서 셀 수 있게 이 탭에 시각만 남깁니다. */
const STORAGE_KEY = 'admin-last-active'

export function markActive() {
  sessionStorage.setItem(STORAGE_KEY, String(Date.now()))
}

/** 15분 미사용으로 로그인이 끝나는 시각 */
export function getIdleDeadline() {
  return Number(sessionStorage.getItem(STORAGE_KEY) ?? Date.now()) + IDLE_LIMIT
}
