import { Outlet, ScrollRestoration } from 'react-router'
import LanguageSelect from '../components/LanguageSelect'
import styles from './PublicLayout.module.css'
import { useDocumentTitle } from './useRouteInfo'

/** 시작·로그인·약관·탈퇴 중처럼 메뉴가 없는 화면 */
export default function PublicLayout() {
  useDocumentTitle()

  return (
    <div className={styles.layout}>
      <header className={styles.header}>
        <LanguageSelect />
      </header>
      <main className={styles.main}>
        <Outlet />
      </main>
      <ScrollRestoration />
    </div>
  )
}
