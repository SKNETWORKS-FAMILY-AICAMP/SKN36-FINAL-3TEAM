import { Outlet, ScrollRestoration, useLocation } from 'react-router'
import LanguageSelect from '../components/LanguageSelect'
import styles from './PublicLayout.module.css'
import { useDocumentTitle } from './useRouteInfo'

/** 탈퇴 중, 없는 주소처럼 메뉴가 없는 화면 */
export default function PublicLayout() {
  useDocumentTitle()
  // 탈퇴 중 화면은 로그아웃 버튼과 같은 줄에 언어 선택을 둡니다.
  const isPending = useLocation().pathname === '/account/deletion-pending'

  return (
    <div className={styles.layout}>
      <header className={isPending ? styles.pendingHeader : styles.header}>
        <LanguageSelect />
      </header>
      <main className={isPending ? styles.pending : styles.main}>
        <Outlet />
      </main>
      <ScrollRestoration />
    </div>
  )
}
