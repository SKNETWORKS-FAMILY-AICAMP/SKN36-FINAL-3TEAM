import Button from '../../components/Button'
import { hasMockMember, MOCK_GOOGLE_USER, readMockState, signInMockMember, updateMockState } from '../../mocks/state'
import styles from './DevPage.module.css'

function go(path: string) {
  window.location.assign(path)
}

/** 개발용: 실제 Google 화면 대신 결과를 고릅니다. 이동 주소는 api.md의 콜백 결과와 같습니다. */
export default function MockGooglePage() {
  function signIn() {
    const version = readMockState().consentVersion
    const signedIn = signInMockMember('google', MOCK_GOOGLE_USER, {
      hasPractice: true,
      agreed: { terms: version, privacy: version },
    })
    go(signedIn ? '/my' : '/login?error=google')
  }

  function chooseNewMember() {
    // 이미 가입했으면 실제 Google 로그인처럼 바로 로그인합니다.
    if (hasMockMember(MOCK_GOOGLE_USER)) return signIn()
    updateMockState({ account: null, googlePending: true })
    go('/signup/terms')
  }

  return (
    <main className={styles.dev}>
      <h1>개발용 Google 로그인</h1>
      <p>실제 Google 화면이 아닙니다. 결과를 고르세요.</p>
      <p>가짜 Google 계정은 하나입니다. 한 번 가입하면 두 버튼 모두 같은 회원으로 로그인합니다. 처음부터 다시 하려면 <code>/dev</code>에서 "로그아웃"을 누르세요.</p>
      <div className={styles.row}>
        <Button onClick={signIn}>이미 회원</Button>
        <Button onClick={chooseNewMember}>처음 온 사람</Button>
        <Button variant="secondary" onClick={() => go('/login?error=google')}>취소하거나 실패</Button>
        <Button variant="secondary" onClick={() => go('/login?error=google_unverified')}>인증 안 된 이메일</Button>
        <Button variant="secondary" onClick={() => go('/login?error=google_external')}>외부 이메일로 가입</Button>
      </div>
    </main>
  )
}
