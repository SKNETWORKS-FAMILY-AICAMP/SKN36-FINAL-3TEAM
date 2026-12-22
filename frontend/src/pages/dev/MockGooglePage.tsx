import Button from '../../components/Button'
import { readMockState, updateMockState } from '../../mocks/state'
import styles from './DevPage.module.css'

function go(path: string) {
  window.location.assign(path)
}

/** 개발용: 실제 Google 화면 대신 결과를 고릅니다. 이동 주소는 api.md의 콜백 결과와 같습니다. */
export default function MockGooglePage() {
  function chooseExistingMember() {
    const version = readMockState().consentVersion
    updateMockState({
      account: 'google',
      googlePending: false,
      deletionPending: false,
      agreed: { terms: version, privacy: version },
    })
    go('/my')
  }

  function chooseNewMember() {
    updateMockState({ account: null, googlePending: true, agreed: {} })
    go('/signup/terms')
  }

  return (
    <main className={styles.dev}>
      <h1>개발용 Google 로그인</h1>
      <p>실제 Google 화면이 아닙니다. 결과를 고르세요.</p>
      <div className={styles.row}>
        <Button onClick={chooseExistingMember}>이미 회원</Button>
        <Button onClick={chooseNewMember}>처음 온 사람</Button>
        <Button variant="secondary" onClick={() => go('/login?error=google')}>취소하거나 실패</Button>
      </div>
    </main>
  )
}
