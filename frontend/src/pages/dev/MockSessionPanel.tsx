import { useNavigate } from 'react-router'
import Button from '../../components/Button'
import { MOCK_PASSWORD, mockAccounts } from '../../mocks/server'
import { initialMockState, readMockState, updateMockState, type MockState } from '../../mocks/state'
import { useMock } from '../../services/api/client'
import { useSession } from '../../session/context'
import styles from './DevPage.module.css'

/** 개발용: 로그인하지 않고 회원 상태를 바로 바꿉니다. */
export default function MockSessionPanel() {
  const navigate = useNavigate()
  const { refresh } = useSession()

  if (!useMock) return <p>실제 백엔드에 연결되어 있어 Mock 회원 상태를 쓰지 않습니다.</p>

  // 바꾼 상태로 앱을 처음부터 다시 엽니다.
  function open(change: Partial<MockState>, path: string) {
    updateMockState({ ...initialMockState, ...change })
    window.location.assign(path)
  }

  async function expire() {
    updateMockState({ account: null })
    await refresh()
    await navigate('/my')
  }

  function changeTerms() {
    updateMockState({ consentVersion: `v${Number(readMockState().consentVersion.slice(1)) + 1}` })
  }

  const agreed = { terms: 'v1', privacy: 'v1' }

  return (
    <>
      <p>테스트 계정의 비밀번호는 모두 <code>{MOCK_PASSWORD}</code>입니다.</p>
      <ul>
        {mockAccounts.map(({ id, result }) => <li key={id}><code>{id}</code>: {result}</li>)}
      </ul>
      <div className={styles.row}>
        <Button onClick={() => open({ account: 'up', agreed }, '/my')}>로그인됨</Button>
        <Button variant="secondary" onClick={() => open({ account: 'up', agreed, hasPractice: false }, '/my')}>연습 기록 없음</Button>
        <Button variant="secondary" onClick={() => open({}, '/')}>로그아웃</Button>
        <Button variant="secondary" onClick={() => open({ account: 'up' }, '/my')}>약관 동의 전</Button>
        <Button variant="secondary" onClick={() => open({ googlePending: true }, '/signup/terms')}>Google 가입 중</Button>
        <Button variant="secondary" onClick={() => open({ account: 'up', deletionPending: true }, '/my')}>탈퇴 중</Button>
        <Button variant="secondary" onClick={() => void expire()}>이용 중 로그인 만료</Button>
        <Button variant="secondary" onClick={changeTerms}>약관 새 버전</Button>
        <Button variant="secondary" onClick={() => open({ failure: 'server' }, '/')}>서버 오류</Button>
        <Button variant="secondary" onClick={() => open({ failure: 'network' }, '/')}>연결 끊김</Button>
      </div>
      <p>오류를 켰으면 이 화면(<code>/dev</code>)에서 다른 상태를 눌러 끕니다.</p>
    </>
  )
}
