import { useState } from 'react'
import { Link } from 'react-router'
import Button from '../../components/Button'
import Checkbox from '../../components/Checkbox'
import LanguageSelect from '../../components/LanguageSelect'
import Modal from '../../components/Modal'
import { LoadingView, MessageView } from '../../components/StatusView'
import TextField from '../../components/TextField'
import { useMock } from '../../services/api/client'
import AttemptPanel from './AttemptPanel'
import MockSessionPanel from './MockSessionPanel'
import styles from './DevPage.module.css'

const screens = [
  '/', '/login', '/signup/terms', '/my', '/my/history', '/content', '/content/mat-001',
  '/content/mat-001/video', '/practice', '/practice/record/mat-001', '/practice/feedback/sample',
  '/search?q=hundred', '/settings', '/settings/delete-account', '/account/deletion-pending',
  '/help', '/no-such-page',
]

const colors = [
  'primary', 'button', 'secondary', 'accent', 'background', 'surface', 'text',
  'success', 'warning', 'error',
]

/** 개발용: 화면 주소와 공통 컴포넌트를 한곳에서 확인합니다. 한국어로만 씁니다. */
export default function DevPage() {
  const [modalOpen, setModalOpen] = useState(false)

  return (
    <main className={styles.dev}>
      <h1>개발용 확인 화면</h1>
      <LanguageSelect />

      <section>
        <h2>회원 상태 (Mock)</h2>
        <p>{useMock ? '지금은 Mock입니다. 로그인, 인증, 탈퇴가 실제로 처리되지 않습니다.' : '지금은 실제 백엔드에 연결합니다. 아래 Mock 설정은 쓰이지 않습니다.'}</p>
        <MockSessionPanel />
      </section>

      <section>
        <h2>녹음 제출과 결과</h2>
        <AttemptPanel />
      </section>

      <section>
        <h2>화면 주소</h2>
        <ul className={styles.screens}>
          {screens.map((path) => <li key={path}><Link to={path}>{path}</Link></li>)}
        </ul>
      </section>

      <section>
        <h2>색상</h2>
        <ul className={styles.colors}>
          {colors.map((name) => (
            <li key={name}>
              <span style={{ background: `var(--color-${name})` }} />
              {name}
            </li>
          ))}
        </ul>
      </section>

      <section>
        <h2>버튼</h2>
        <div className={styles.row}>
          <Button>기본</Button>
          <Button variant="secondary">보조</Button>
          <Button variant="danger">위험</Button>
          <Button disabled>비활성</Button>
          <Button loading>처리 중</Button>
        </div>
      </section>

      <section>
        <h2>입력칸과 체크박스</h2>
        <div className={styles.form}>
          <TextField label="기본" placeholder="입력해 보세요" />
          <TextField label="안내가 있는 칸" hint="발급받은 ID를 입력하세요." />
          <TextField label="오류가 있는 칸" defaultValue="abc" error="ID를 다시 확인해 주세요." />
          <Checkbox label="동의합니다" />
        </div>
      </section>

      <section>
        <h2>모달</h2>
        <Button variant="secondary" onClick={() => setModalOpen(true)}>모달 열기</Button>
        <Modal
          open={modalOpen}
          title="녹음을 삭제할까요?"
          onClose={() => setModalOpen(false)}
          actions={
            <>
              <Button variant="secondary" onClick={() => setModalOpen(false)}>취소</Button>
              <Button variant="danger" onClick={() => setModalOpen(false)}>삭제</Button>
            </>
          }
        >
          삭제한 녹음은 되돌릴 수 없어요.
        </Modal>
      </section>

      <section>
        <h2>로딩, 데이터 없음, 오류</h2>
        <div className={styles.states}>
          <LoadingView />
          <MessageView kind="empty" title="아직 연습 기록이 없어요" description="첫 큐잉을 녹음해 보세요." />
          <MessageView
            kind="error"
            title="기록을 불러오지 못했어요"
            description="인터넷 연결을 확인해 주세요."
            action={<Button variant="secondary">다시 시도</Button>}
          />
        </div>
      </section>
    </main>
  )
}
