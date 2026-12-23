import { useNavigate } from 'react-router'
import Button from '../../components/Button'
import i18n, { type Language } from '../../i18n'
import { daysAgo, MOCK_EMAIL_CODE, MOCK_PASSWORD } from '../../mocks/deletion'
import { mockAccounts } from '../../mocks/server'
import { initialMockState, readMockState, updateMockState, type MockState } from '../../mocks/state'
import { useMock } from '../../services/api/client'
import { useSession } from '../../session/context'
import styles from './DevPage.module.css'

/** 개발용: 로그인하지 않고 회원 상태를 바로 바꿉니다. */
export default function MockSessionPanel() {
  const navigate = useNavigate()
  const { refresh } = useSession()

  if (!useMock) return <p>실제 백엔드에 연결되어 있어 Mock 회원 상태를 쓰지 않습니다.</p>

  // 바꾼 상태로 앱을 처음부터 다시 엽니다. 회원의 언어는 지금 이 화면에서 고른 언어로 정합니다.
  function open(change: Partial<MockState>, path: string) {
    updateMockState({ ...initialMockState, language: i18n.language as Language, ...change })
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
      <p>Google 회원이 탈퇴할 때 쓰는 이메일 코드는 <code>{MOCK_EMAIL_CODE}</code>입니다. 이메일은 실제로 보내지 않습니다.</p>
      <div className={styles.row}>
        <Button onClick={() => open({ account: 'up', agreed }, '/my')}>로그인됨</Button>
        <Button variant="secondary" onClick={() => open({ account: 'up', agreed, hasPractice: false }, '/my')}>연습 기록 없음</Button>
        <Button variant="secondary" onClick={() => open({}, '/')}>로그아웃</Button>
        <Button variant="secondary" onClick={() => open({ account: 'up' }, '/my')}>약관 동의 전</Button>
        <Button variant="secondary" onClick={() => open({ googlePending: true }, '/signup/terms')}>Google 가입 중</Button>
        <Button variant="secondary" onClick={() => open({ account: 'google', username: 'google', agreed }, '/my')}>Google 회원</Button>
        <Button variant="secondary" onClick={() => open({ account: 'up', agreed, deletions: { student: daysAgo(1) } }, '/my')}>탈퇴 중</Button>
        <Button variant="secondary" onClick={() => open({ account: 'up', agreed, deletions: { student: daysAgo(8) } }, '/my')}>탈퇴 요청 후 7일 지남</Button>
        <Button variant="secondary" onClick={() => open({ account: 'up', agreed, deletions: { student: daysAgo(8) }, startedDeletions: ['student'] }, '/my')}>삭제 시작됨</Button>
        <Button variant="secondary" onClick={() => open({ deletions: { google: daysAgo(8) }, startedDeletions: ['google'] }, '/login')}>삭제 시작된 Google 회원</Button>
        <Button variant="secondary" onClick={() => void expire()}>이용 중 로그인 만료</Button>
        <Button variant="secondary" onClick={changeTerms}>약관 새 버전</Button>
        <Button variant="secondary" onClick={() => open({ failure: 'server' }, '/')}>서버 오류</Button>
        <Button variant="secondary" onClick={() => open({ failure: 'network' }, '/')}>연결 끊김</Button>
      </div>
      <p>오류를 켰으면 이 화면(<code>/dev</code>)에서 다른 상태를 눌러 끕니다.</p>
    </>
  )
}
