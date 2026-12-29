// 회원의 녹음을 바로 멈춰야 할 때(로그아웃, 녹음 동의 철회, 탈퇴 요청) 부르는 곳입니다.
// 서버는 새 재생 요청을 막지만, 브라우저가 이미 받은 소리는 화면이 직접 멈추고 비워야 합니다.

const listeners = new Set<() => void>()

/** 녹음을 재생하는 화면이 씁니다. 돌려받은 함수를 부르면 더 듣지 않습니다. */
export function onStopSound(listener: () => void) {
  listeners.add(listener)
  return () => void listeners.delete(listener)
}

/** 이 탭에서 재생 중인 녹음을 모두 멈춥니다. */
export function stopSound() {
  listeners.forEach((listener) => listener())
}

/** 같은 브라우저의 다른 탭과 "회원 상태가 바뀌었다"는 신호만 주고받습니다. 회원 정보는 보내지 않습니다. */
export function connectTabs(onChange: () => void) {
  if (typeof BroadcastChannel === 'undefined') return { tell: () => {}, close: () => {} } // 오래된 브라우저
  const channel = new BroadcastChannel('session')
  channel.onmessage = onChange
  return { tell: () => channel.postMessage('changed'), close: () => channel.close() }
}
