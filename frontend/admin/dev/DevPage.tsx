import Button from '../../src/components/Button'
import styles from '../../src/pages/dev/DevPage.module.css'
import { useMock } from '../../src/services/api/client'
import { MOCK_ADMIN_EMAIL, MOCK_OTP, MOCK_PASSWORD } from '../mocks/server'
import { resetMockState, updateMockState, type MockState } from '../mocks/state'
import { markActive } from '../session/activity'

/** 개발용: 로그인하지 않고 관리자 상태를 바로 바꿉니다. */
export default function DevPage() {
  // 바꾼 상태로 앱을 처음부터 다시 엽니다.
  function open(change: Partial<MockState>) {
    const now = Date.now()
    resetMockState({ loggedInAt: now, lastActiveAt: now, ...change })
    markActive()
    window.location.assign('/')
  }

  function expire() {
    updateMockState({ step: 'admin', lastActiveAt: 0 })
    window.location.assign('/')
  }

  if (!useMock) return <main className={styles.dev}><p>실제 백엔드에 연결되어 있어 Mock 상태를 쓰지 않습니다.</p></main>
  return (
    <main className={styles.dev}>
      <h1>관리자 웹 개발용 확인 화면</h1>
      <p>
        테스트 계정 <code>{MOCK_ADMIN_EMAIL}</code>, 비밀번호 <code>{MOCK_PASSWORD}</code>, OTP <code>{MOCK_OTP}</code>
      </p>
      <div className={styles.row}>
        <Button onClick={() => open({ step: 'admin' })}>로그인됨</Button>
        <Button variant="secondary" onClick={() => open({ step: 'otp' })}>OTP 입력 전</Button>
        <Button variant="secondary" onClick={() => open({ step: 'guest' })}>로그아웃</Button>
        <Button variant="secondary" onClick={expire}>15분 미사용</Button>
        <Button variant="secondary" onClick={() => open({ step: 'admin', failure: 'server' })}>서버 오류</Button>
        <Button variant="secondary" onClick={() => open({ step: 'admin', failure: 'network' })}>연결 끊김</Button>
      </div>
      <p>누르면 회원과 탈퇴 요청이 처음 상태로 돌아갑니다. "15분 미사용"은 그대로 둡니다.</p>
    </main>
  )
}
